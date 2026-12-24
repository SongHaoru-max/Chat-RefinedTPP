#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Branch02_P2 - Refined-TPP whole-proteome PQE analysis
======================================================

G2-style reference implementation for whole-proteome Refined-TPP data with
three biological replicates encoded within each TMT6plex condition.

Core design
-----------
1. Protein Group is retained as PEAKS protein-inference context only.
2. Protein Quantitative Entity (PQE) is the non-redundant protein-level
   quantitative/statistical unit. Accession rows within one Protein Group are
   collapsed only when their complete raw reporter-ion profiles are numerically
   equivalent.
3. Downstream analysis requires complete positive reporter quantification in
   every TMT channel of every condition.
4. Refined-TPP biological-replicate Rm pairs are fixed as:
      BR1 = TMT129 / TMT126
      BR2 = TMT130 / TMT127
      BR3 = TMT131 / TMT128
5. Vehicle is explicitly selected as the biological normalization anchor.
   Vehicle BR medians define one common reference T. Every condition x BR panel
   has its own correction factor CF_{c,r} = T / median(Rm_{c,r}), so all panels
   are aligned to the same Vehicle-derived reference while retaining
   panel-specific systematic-error correction.
6. Biological-replicate CV is computed from RAW Rm within each condition.
   A PQE must pass the CV threshold in every condition before inference.
7. For each treatment condition, DeltaRm is adjusted-Rm(treatment) minus the
   matched adjusted-Rm(Vehicle) within the same biological replicate.
8. For each treatment-vs-Vehicle contrast, assess the distribution of mean
   DeltaRm across CV-passing PQEs and export the normality summary, histogram
   with KDE, Q-Q plot, and P-P plot. These are diagnostic outputs.
9. Fit adjusted Rm jointly across conditions using limma with condition and
   matched biological-replicate block as fixed effects. For each treatment,
   test its difference from Vehicle with a two-sided moderated t-test.
10. Final significance requires:
      - all three replicate DeltaRm values have the same sign;
      - abs(mean DeltaRm) > 0.10;
      - selected significance metric (BH-FDR by default, otherwise raw p) < 0.05.

Run this script in a local IDE with an interactive console. Enter the PEAKS
protein CSV path and follow the prompts. R with the Bioconductor limma package
is required for significance analysis. Rscript must be on PATH, or RSCRIPT
can point to the full path of the Rscript executable.

This file intentionally follows the G2 local-script style: explicit stage
messages, stable output directories, method metadata, machine-friendly derived
column names, and auditable intermediate/final tables.
"""

import json
import os
import re
import subprocess
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.api as sm
from matplotlib_venn import venn2, venn3
from scipy import stats
from statsmodels.stats.multitest import multipletests

try:
    from upsetplot import UpSet, from_contents
except ImportError:
    UpSet = None
    from_contents = None


plt.rcParams.update({"figure.dpi": 300})

PIPELINE_NAME = "Branch02_P2"
PIPELINE_VERSION = "refined-6.1-pqe-vehicleanchor-limma-samedirection-skew2-kurt7"
REQUIRED_TMT_CHANNELS = (126, 127, 128, 129, 130, 131)
BIOREP_LABELS = ("BR1", "BR2", "BR3")
BIOREP_REPORTER_PAIRS = {
    "BR1": (129, 126),
    "BR2": (130, 127),
    "BR3": (131, 128),
}

DEFAULT_BIO_CV_QC_CUTOFF = 0.40
BIO_CV_PREVIEW_CANDIDATES = (0.30, 0.35, 0.40, 0.45, 0.50)
DEFAULT_DELTA_RM_THRESHOLD = 0.10
NORMALITY_ALPHA_DEFAULT = 0.05
NORMALITY_MAX_ABS_SKEW = 2.0
NORMALITY_MAX_ABS_EXCESS_KURTOSIS = 7.0

PROTEIN_QUANT_PROFILE_RTOL = 1e-8
PROTEIN_QUANT_PROFILE_ATOL = 1e-12
PROTEIN_GROUP_CANDIDATES = ("Protein Group", "ProteinGroup", "Protein_Group")
ACCESSION_CANDIDATES = ("Accession", "Protein Accession")

METHOD_FORMULAS = {
    "pqe_definition": (
        "Within one PEAKS Protein Group, accession rows with numerically equivalent "
        "complete raw reporter profiles form one Protein Quantitative Entity (PQE)."
    ),
    "pqe_rm_br1": "Rm^PQE_{q,c,BR1} = I^PQE_{q,c,129} / I^PQE_{q,c,126}",
    "pqe_rm_br2": "Rm^PQE_{q,c,BR2} = I^PQE_{q,c,130} / I^PQE_{q,c,127}",
    "pqe_rm_br3": "Rm^PQE_{q,c,BR3} = I^PQE_{q,c,131} / I^PQE_{q,c,128}",
    "vehicle_panel_median": "M^V_r = median_q(Rm^PQE_{q,Vehicle,r})",
    "vehicle_reference": "T = exp(median_r(log(M^V_r)))",
    "condition_panel_median": "M_{c,r} = median_q(Rm^PQE_{q,c,r})",
    "normalization_factor": "CF_{c,r} = T / M_{c,r}",
    "adjusted_rm": "adjusted_Rm_{q,c,r} = raw_Rm_{q,c,r} * CF_{c,r}",
    "raw_rm_cv": "CV_{q,c} = SD_r(raw_Rm_{q,c,r}) / mean_r(raw_Rm_{q,c,r})",
    "delta_rm_replicate": (
        "DeltaRm_{q,c,r} = adjusted_Rm_{q,c,r} - adjusted_Rm_{q,Vehicle,r}"
    ),
    "mean_delta_rm": "mean_DeltaRm_{q,c} = mean_r(DeltaRm_{q,c,r})",
    "normality_population": (
        "For each treatment c: D_c = {mean_DeltaRm_{q,c} : q passes global raw-Rm CV QC}"
    ),
    "large_sample_normality_rule": (
        "For n>300 mean-DeltaRm values: approximately normal only if "
        "abs(skewness)<2 and abs(excess_kurtosis)<7."
    ),
    "normality_role": "Descriptive diagnostic for the mean-DeltaRm population.",
    "limma_design": "adjusted_Rm ~ 0 + condition + matched biological-replicate block",
    "limma_inference": (
        "One joint lmFit, treatment-vs-Vehicle contrasts, and two-sided moderated "
        "t-tests using eBayes(trend=FALSE, robust=FALSE)."
    ),
    "final_significance": (
        "same-sign DeltaRm in BR1/BR2/BR3 AND abs(mean_DeltaRm)>0.10 AND "
        "selected p/FDR metric<0.05"
    ),
    "multiple_testing_unit": "one hypothesis per PQE within each treatment-vs-Vehicle contrast",
}


# -----------------------------------------------------------------------------
# General helpers
# -----------------------------------------------------------------------------
def stage(message):
    """Print a consistent G2-style stage message."""
    print(f"\n[{PIPELINE_NAME}] {message}")


def normalize_path(path):
    return os.path.normpath(os.path.abspath(str(path).strip().strip('"').strip("'")))


def write_json(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def prompt_yes_no(prompt, default=True):
    while True:
        raw = input(prompt).strip().upper()
        if raw == "":
            return bool(default)
        if raw in {"Y", "YES"}:
            return True
        if raw in {"N", "NO"}:
            return False
        print("Please answer YES or NO.")


def prompt_float(prompt, default, min_value=None):
    while True:
        raw = input(prompt).strip()
        if raw == "":
            return float(default)
        try:
            value = float(raw)
        except ValueError:
            print("Please enter a numeric value.")
            continue
        if not np.isfinite(value):
            print("Please enter a finite numeric value.")
            continue
        if min_value is not None and value <= min_value:
            print(f"Value must be > {min_value}.")
            continue
        return float(value)


def build_output_dirs(work_dir):
    """Create the stable G2-style output hierarchy."""
    root = os.path.join(work_dir, f"{PIPELINE_NAME}_output")
    tables = os.path.join(root, "tables")
    figures = os.path.join(root, "figures")
    metadata = os.path.join(root, "metadata")
    intermediate = os.path.join(root, "intermediate")
    for path in (root, tables, figures, metadata, intermediate):
        os.makedirs(path, exist_ok=True)
    return root, tables, figures, metadata, intermediate


def make_safe_key(text):
    key = re.sub(r"[^0-9A-Za-z]+", "_", str(text).strip()).strip("_")
    return key if key else "Condition"


def canonical_group_id(value):
    if pd.isna(value):
        return ""
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)) and np.isfinite(value) and float(value).is_integer():
        return str(int(value))
    text = str(value).strip()
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return text


def canonical_protein_id(value):
    if pd.isna(value):
        return ""
    text = str(value).strip()
    if not text:
        return ""
    text = text.split(";")[0].strip()
    if "|" in text:
        parts = [p.strip() for p in text.split("|") if p.strip()]
        if len(parts) >= 2 and parts[0].lower() in {
            "sp", "tr", "up", "ref", "gb", "emb", "dbj", "gi"
        }:
            text = parts[1]
        elif parts:
            text = parts[0]
    return text.split()[0].strip()


def resolve_column(df, candidates, label, required=True):
    for candidate in candidates:
        if candidate in df.columns:
            return candidate
    if required:
        raise KeyError(f"Required {label} column not found. Expected one of: {list(candidates)}")
    return None


def ensure_numeric_columns(df, columns, label):
    out = df.copy()
    for col in columns:
        try:
            out[col] = pd.to_numeric(out[col], errors="raise")
        except Exception as exc:
            raise ValueError(f"Non-numeric values detected in {label} column '{col}': {exc}") from exc
    return out


def reporter_quantified_mask(df, columns):
    values = df[columns]
    return values.notna() & np.isfinite(values) & values.gt(0)


# -----------------------------------------------------------------------------
# Reporter-column and condition mapping
# -----------------------------------------------------------------------------
def reporter_channel_from_col(colname):
    matches = re.findall(r"(?<!\d)(126|127|128|129|130|131)(?!\d)", str(colname))
    unique = sorted(set(int(x) for x in matches))
    return unique[0] if len(unique) == 1 else None


def detect_sample_channel_map(df):
    """Detect Sample N raw reporter columns and map them explicitly by channel."""
    sample_pattern = re.compile(r"Sample\s*(\d+)", flags=re.I)
    sample_map = defaultdict(dict)

    for col in df.columns:
        col_text = str(col)
        col_lower = col_text.lower()
        if "ratio" in col_lower or "profile" in col_lower:
            continue

        sample_match = sample_pattern.search(col_text)
        channel = reporter_channel_from_col(col_text)
        if not sample_match or channel is None:
            continue

        sample_idx = int(sample_match.group(1))
        if channel in sample_map[sample_idx]:
            raise ValueError(
                f"Duplicate reporter channel {channel} for Sample {sample_idx}: "
                f"'{sample_map[sample_idx][channel]}' and '{col}'"
            )
        sample_map[sample_idx][channel] = col

    if not sample_map:
        return [], {}

    expected = set(REQUIRED_TMT_CHANNELS)
    for sample_idx, channel_map in sample_map.items():
        observed = set(channel_map)
        missing = sorted(expected - observed)
        extra = sorted(observed - expected)
        if missing or extra:
            raise ValueError(
                f"Sample {sample_idx} reporter-channel mapping is incomplete. "
                f"Missing={missing}, unexpected={extra}. Expected exactly TMT126-131."
            )

    return sorted(sample_map), sample_map


def infer_condition_name(sample_idx, channel_map):
    """Infer a friendly default condition name from a PEAKS reporter header."""
    example_col = str(channel_map[REQUIRED_TMT_CHANNELS[0]])
    pattern = re.compile(
        rf"Sample\s*{sample_idx}\s*[-_:]?\s*(.*?)\s*TMT\s*6?\s*[-_]?\s*126",
        flags=re.I,
    )
    match = pattern.search(example_col)
    if match:
        name = match.group(1).strip(" -_:")
        if name:
            return name
    return f"Condition_{sample_idx}"


def rename_sample_channels(df, sample_order, sample_channel_map, condition_defs):
    if len(sample_order) != len(condition_defs):
        raise ValueError("Sample-order and condition-definition lengths do not match.")

    rename_map = {}
    condition_block_cols = {}
    condition_channel_cols = {}

    for sample_idx, cond in zip(sample_order, condition_defs):
        key = cond["key"]
        condition_block_cols[key] = []
        condition_channel_cols[key] = {}
        for channel in REQUIRED_TMT_CHANNELS:
            old = sample_channel_map[sample_idx][channel]
            new = f"{key} TMT-{channel}"
            rename_map[old] = new
            condition_block_cols[key].append(new)
            condition_channel_cols[key][channel] = new

    out = df.rename(columns=rename_map).copy()
    return out, condition_block_cols, condition_channel_cols, rename_map


def define_conditions(sample_order, sample_channel_map):
    condition_defs = []
    used_keys = set()

    for sample_idx in sample_order:
        inferred = infer_condition_name(sample_idx, sample_channel_map[sample_idx])
        raw = input(
            f"Please enter condition name for Sample {sample_idx} "
            f"(default='{inferred}'): "
        ).strip()
        display_name = raw if raw else inferred
        if not display_name:
            raise ValueError("Condition names cannot be empty.")

        base_key = make_safe_key(display_name)
        key = base_key
        suffix = 2
        while key in used_keys:
            key = f"{base_key}_{suffix}"
            suffix += 1
        used_keys.add(key)

        condition_defs.append(
            {
                "sample_idx": int(sample_idx),
                "name": display_name,
                "key": key,
            }
        )

    return condition_defs


def pick_vehicle_key(condition_defs):
    print("Condition mapping:")
    for cond in condition_defs:
        print(f"  Sample {cond['sample_idx']}: {cond['name']} [{cond['key']}]")

    detected = next(
        (
            c["key"]
            for c in condition_defs
            if c["name"].strip().lower() in {"vehicle", "control"}
            or c["key"].strip().lower() in {"vehicle", "control"}
        ),
        None,
    )

    default_text = f" (default='{detected}')" if detected else ""
    raw = input(
        "Enter Vehicle/control condition name or key used as the biological normalization anchor"
        f"{default_text}: "
    ).strip()

    if raw == "" and detected:
        return detected

    query = raw.lower()
    for cond in condition_defs:
        if cond["name"].strip().lower() == query or cond["key"].strip().lower() == query:
            return cond["key"]

    raise ValueError("Specified Vehicle/control condition was not found in the condition mapping.")


# -----------------------------------------------------------------------------
# PQE construction
# -----------------------------------------------------------------------------
def reporter_profiles_equivalent(profile_a, profile_b):
    return bool(
        np.allclose(
            np.asarray(profile_a, dtype=float),
            np.asarray(profile_b, dtype=float),
            rtol=PROTEIN_QUANT_PROFILE_RTOL,
            atol=PROTEIN_QUANT_PROFILE_ATOL,
            equal_nan=True,
        )
    )


def build_protein_quantitative_entities(df, group_col, accession_col, reporter_cols):
    """Build non-redundant G2-style Protein Quantitative Entities (PQEs)."""
    pqe_rows = []
    membership_rows = []
    pqe_counter = 1

    for group_id, group in df.groupby(group_col, dropna=False, sort=False):
        clusters = []

        for row_index, row in group.iterrows():
            profile = row[reporter_cols].to_numpy(dtype=float)
            matched_cluster = None

            for cluster in clusters:
                if all(
                    reporter_profiles_equivalent(profile, existing_profile)
                    for existing_profile in cluster["profiles"]
                ):
                    matched_cluster = cluster
                    break

            if matched_cluster is None:
                matched_cluster = {"indices": [], "profiles": []}
                clusters.append(matched_cluster)

            matched_cluster["indices"].append(row_index)
            matched_cluster["profiles"].append(profile)

        n_group_pqes = len(clusters)

        for cluster in clusters:
            subset = df.loc[cluster["indices"]].copy()
            pqe_id = f"PQE{pqe_counter:06d}"
            member_accessions = sorted(set(str(x) for x in subset["uniprot_id"] if str(x)))

            representative = subset.iloc[0].copy()
            representative["protein_quantitative_entity_id"] = pqe_id
            representative["representative_uniprot_id"] = str(representative["uniprot_id"])
            representative["pqe_member_accessions"] = ";".join(member_accessions)
            representative["pqe_member_accession_count"] = len(member_accessions)
            representative["protein_group_pqe_count"] = n_group_pqes
            pqe_rows.append(representative)

            for source_row_index, source_row in subset.iterrows():
                membership_rows.append(
                    {
                        "source_row_index": int(source_row_index),
                        "protein_quantitative_entity_id": pqe_id,
                        "protein_group_id": canonical_group_id(group_id),
                        "uniprot_id": str(source_row["uniprot_id"]),
                        "accession_raw": str(source_row[accession_col]),
                    }
                )

            pqe_counter += 1

    return pd.DataFrame(pqe_rows).reset_index(drop=True), pd.DataFrame(membership_rows)


def detect_unique_col(df):
    candidates = ("#Unique", "#Unique Peptides", "Unique")
    return next((c for c in candidates if c in df.columns), None)


# -----------------------------------------------------------------------------
# Rm, normalization, CV, and statistical helpers
# -----------------------------------------------------------------------------
def compute_vehicle_anchored_panel_normalization(metrics_df, condition_defs, vehicle_key):
    """
    Compute one common Vehicle-derived target T and one CF per condition x BioRep.

    Vehicle defines the reference; each panel contributes its own median so its
    own panel-specific systematic scaling error can be corrected to that target.
    """
    vehicle_medians = {}
    for br in BIOREP_LABELS:
        col = f"raw_rm__{vehicle_key}__{br}"
        med = float(metrics_df[col].replace([np.inf, -np.inf], np.nan).dropna().median())
        vehicle_medians[br] = med

    vehicle_values = np.array([vehicle_medians[br] for br in BIOREP_LABELS], dtype=float)
    if np.any(~np.isfinite(vehicle_values)) or np.any(vehicle_values <= 0):
        raise ValueError(f"Invalid Vehicle replicate medians: {vehicle_medians}")

    target = float(np.exp(np.median(np.log(vehicle_values))))
    normalization_rows = []
    factors = {}

    for cond in condition_defs:
        key = cond["key"]
        factors[key] = {}
        for br in BIOREP_LABELS:
            raw_col = f"raw_rm__{key}__{br}"
            panel_median = float(
                metrics_df[raw_col].replace([np.inf, -np.inf], np.nan).dropna().median()
            )
            if (not np.isfinite(panel_median)) or panel_median <= 0:
                raise ValueError(
                    f"Invalid panel Rm median for condition={cond['name']}, {br}: {panel_median}"
                )

            cf = float(target / panel_median)
            adjusted_col = f"adjusted_rm__{key}__{br}"
            metrics_df[adjusted_col] = metrics_df[raw_col] * cf
            factors[key][br] = cf

            adjusted_median = float(
                metrics_df[adjusted_col].replace([np.inf, -np.inf], np.nan).dropna().median()
            )
            normalization_rows.append(
                {
                    "condition_name": cond["name"],
                    "condition_key": key,
                    "biological_replicate": br,
                    "panel_raw_rm_median": panel_median,
                    "vehicle_raw_rm_median_same_biorep": vehicle_medians[br],
                    "vehicle_derived_reference_rm": target,
                    "correction_factor": cf,
                    "panel_adjusted_rm_median": adjusted_median,
                }
            )

    return target, vehicle_medians, factors, pd.DataFrame(normalization_rows)


def compute_raw_rm_cv(metrics_df, condition_defs):
    cv_by_condition = {}
    for cond in condition_defs:
        key = cond["key"]
        cols = [f"raw_rm__{key}__{br}" for br in BIOREP_LABELS]
        values = metrics_df[cols].to_numpy(dtype=float)
        valid_n = np.isfinite(values).sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            cv = np.nanstd(values, axis=1, ddof=1) / np.nanmean(values, axis=1)
        cv = np.where(valid_n == len(BIOREP_LABELS), cv, np.nan)
        cv = np.where(np.isfinite(cv), cv, np.nan)
        series = pd.Series(cv, index=metrics_df.index, name=f"raw_rm_cv__{key}")
        metrics_df[series.name] = series
        cv_by_condition[key] = series
    return cv_by_condition


def summarize_global_cv_pass(cv_by_condition, condition_defs, cutoff_values):
    if not cv_by_condition:
        return pd.DataFrame()
    index = next(iter(cv_by_condition.values())).index
    rows = []
    for cutoff in cutoff_values:
        mask = pd.Series(True, index=index, dtype=bool)
        for cond in condition_defs:
            cv = cv_by_condition[cond["key"]]
            mask &= np.isfinite(cv) & (cv <= cutoff)
        rows.append(
            {
                "cv_cutoff": float(cutoff),
                "global_pass_count": int(mask.sum()),
                "total_pqe_count": int(len(mask)),
                "global_pass_percent": float(100.0 * mask.sum() / max(len(mask), 1)),
            }
        )
    return pd.DataFrame(rows)


def build_global_cv_mask(metrics_df, condition_defs, cv_by_condition, cv_cutoff):
    rows = []
    global_mask = pd.Series(True, index=metrics_df.index, dtype=bool)

    for cond in condition_defs:
        key = cond["key"]
        cv = cv_by_condition[key].reindex(metrics_df.index)
        mask = np.isfinite(cv) & (cv <= cv_cutoff)
        mask = pd.Series(mask, index=metrics_df.index).fillna(False)
        metrics_df[f"raw_rm_cv_qc_pass__{key}"] = mask
        global_mask &= mask
        rows.append(
            {
                "condition_name": cond["name"],
                "condition_key": key,
                "cv_cutoff": float(cv_cutoff),
                "pass_count": int(mask.sum()),
                "total_count": int(len(mask)),
                "pass_percent": float(100.0 * mask.sum() / max(len(mask), 1)),
                "median_raw_rm_cv": float(np.nanmedian(cv.values)),
            }
        )

    metrics_df["global_raw_rm_cv_qc_pass"] = global_mask
    global_summary = pd.DataFrame(
        [
            {
                "mask": "global_raw_rm_cv_qc_all_conditions",
                "cv_cutoff": float(cv_cutoff),
                "pass_count": int(global_mask.sum()),
                "total_count": int(len(global_mask)),
                "pass_percent": float(100.0 * global_mask.sum() / max(len(global_mask), 1)),
            }
        ]
    )
    return pd.DataFrame(rows), global_mask, global_summary


def assess_distribution_normality(values, alpha=0.05):
    """Assess the mean-DeltaRm distribution using the original G2 rules."""
    vals = np.asarray(values, dtype=float)
    vals = vals[np.isfinite(vals)]
    n = int(vals.size)

    if n < 8:
        return False, f"n={n} (<8): insufficient data, treated as NOT normal", "insufficient_n", n

    if n <= 50:
        stat, pval = stats.shapiro(vals)
        is_normal = bool(pval >= alpha)
        summary = (
            f"Shapiro-Wilk: W={stat:.4f}, p={pval:.4g}"
            + (" -> approximately normal" if is_normal else " -> NOT normal")
        )
        return is_normal, summary, "shapiro", n

    if n <= 300:
        mean_val = np.mean(vals)
        std_val = np.std(vals, ddof=1)
        if (not np.isfinite(std_val)) or std_val <= 0:
            return False, f"KS skipped (std={std_val:.4g}), treated as NOT normal", "ks_invalid_std", n
        stat, pval = stats.kstest(vals, "norm", args=(mean_val, std_val))
        is_normal = bool(pval >= alpha)
        summary = (
            f"Kolmogorov-Smirnov: D={stat:.4f}, p={pval:.4g}"
            + (" -> approximately normal" if is_normal else " -> NOT normal")
        )
        return is_normal, summary, "ks", n

    skew_val = stats.skew(vals)
    kurt_val = stats.kurtosis(vals, fisher=True)
    is_normal = bool(
        abs(skew_val) < NORMALITY_MAX_ABS_SKEW
        and abs(kurt_val) < NORMALITY_MAX_ABS_EXCESS_KURTOSIS
    )
    summary = (
        f"Large sample ({n}): skew={skew_val:.2f}, excess_kurtosis={kurt_val:.2f}; "
        f"rule=|skew|<{NORMALITY_MAX_ABS_SKEW:g} and "
        f"|excess_kurtosis|<{NORMALITY_MAX_ABS_EXCESS_KURTOSIS:g}"
        + (" -> approximately normal" if is_normal else " -> NOT normal")
    )
    return is_normal, summary, "skew_kurtosis_rule", n


def adjust_pvalues(pvalues, apply_bh):
    pvalues = np.asarray(pvalues, dtype=float)
    pvalues = np.where(np.isfinite(pvalues), pvalues, 1.0)
    if apply_bh:
        _, adjusted, _, _ = multipletests(pvalues, method="fdr_bh")
        return adjusted, "FDR_BH"
    return pvalues.copy(), "p_value"


def same_direction(delta_mat):
    delta_mat = np.asarray(delta_mat, dtype=float)
    return np.all(delta_mat > 0, axis=1) | np.all(delta_mat < 0, axis=1)


# -----------------------------------------------------------------------------
# Plotting helpers
# -----------------------------------------------------------------------------
def plot_quantification_overlap(per_condition_sets, condition_defs, figures_dir):
    names = [c["name"] for c in condition_defs]
    sets = [per_condition_sets[c["key"]] for c in condition_defs]
    n = len(names)
    if n < 2:
        return None

    if n <= 3:
        plt.figure(figsize=(6, 6))
        if n == 2:
            venn2(sets, set_labels=names)
        else:
            venn3(sets, set_labels=names)
        plt.title("Quantified Protein Quantitative Entities (PQEs)")
        outfile = os.path.join(figures_dir, "01_pqe_quantification_overlap.tiff")
        plt.savefig(outfile, dpi=300, format="tiff", bbox_inches="tight")
        plt.close()
        return outfile

    if from_contents is None or UpSet is None:
        print("Warning: upsetplot is unavailable; >3-condition overlap plot skipped.")
        return None

    contents = {c["name"]: per_condition_sets[c["key"]] for c in condition_defs}
    upset_data = from_contents(contents)
    plt.figure(figsize=(8, 6))
    UpSet(upset_data, show_counts=True).plot()
    outfile = os.path.join(figures_dir, "01_pqe_quantification_overlap_upset.tiff")
    plt.savefig(outfile, dpi=300, format="tiff", bbox_inches="tight")
    plt.close()
    return outfile


def plot_cv_distributions(metrics_df, condition_defs, figures_dir, cv_cutoff):
    files = []
    for cond in condition_defs:
        key = cond["key"]
        col = f"raw_rm_cv__{key}"
        values = (
            metrics_df[col]
            .replace([np.inf, -np.inf], np.nan)
            .dropna()
            .sort_values(ascending=False)
            .reset_index(drop=True)
        )
        if values.empty:
            continue

        rank = np.arange(1, len(values) + 1)
        prop30 = float((values <= 0.30).mean() * 100.0)
        prop40 = float((values <= 0.40).mean() * 100.0)
        propcut = float((values <= cv_cutoff).mean() * 100.0)

        plt.figure(figsize=(6, 4))
        plt.scatter(rank, values.values, s=20, alpha=0.72)
        plt.axhline(cv_cutoff, linestyle="--", linewidth=1)
        plt.xlabel("PQEs sorted by raw-Rm CV (high to low)")
        plt.ylabel("BioRep CV of raw Rm")
        plt.title(f"Raw-Rm CV distribution - {cond['name']}")
        ytop = max(float(values.max()) * 1.05, cv_cutoff + 0.08, 0.5)
        plt.ylim(0, ytop)
        plt.text(0.61 * len(values), min(0.305, ytop * 0.92), f"<=30%: {prop30:.1f}%", fontsize=9)
        plt.text(0.61 * len(values), min(0.405, ytop * 0.92), f"<=40%: {prop40:.1f}%", fontsize=9)
        if not np.isclose(cv_cutoff, 0.30) and not np.isclose(cv_cutoff, 0.40):
            plt.text(
                0.61 * len(values),
                min(cv_cutoff + 0.01, ytop * 0.92),
                f"<={cv_cutoff*100:.0f}%: {propcut:.1f}%",
                fontsize=9,
            )
        plt.tight_layout()
        outfile = os.path.join(figures_dir, f"02_raw_rm_cv_distribution_{key}.tiff")
        plt.savefig(outfile, dpi=300, format="tiff")
        plt.close()
        files.append(outfile)
    return files


def plot_mean_delta_normality(series, cond, figures_dir):
    arr = pd.Series(series).replace([np.inf, -np.inf], np.nan).dropna().astype(float)
    if arr.empty:
        return []

    key = cond["key"]
    files = []

    plt.figure(figsize=(6, 4))
    plt.hist(arr.values, bins=30, density=True, alpha=0.72)
    try:
        arr.plot(kind="kde", linewidth=1.5)
    except Exception:
        pass
    plt.xlabel("Mean DeltaRm across biological replicates")
    plt.ylabel("Density")
    plt.title(f"Mean DeltaRm distribution - {cond['name']}")
    plt.tight_layout()
    outfile = os.path.join(figures_dir, f"03_mean_delta_rm_hist_kde_{key}.tiff")
    plt.savefig(outfile, dpi=300, format="tiff")
    plt.close()
    files.append(outfile)

    plt.figure(figsize=(6, 4))
    sm.qqplot(arr.values, line="s", ax=plt.gca())
    plt.title(f"Mean DeltaRm Q-Q plot - {cond['name']}")
    plt.tight_layout()
    outfile = os.path.join(figures_dir, f"04_mean_delta_rm_qqplot_{key}.tiff")
    plt.savefig(outfile, dpi=300, format="tiff")
    plt.close()
    files.append(outfile)

    plt.figure(figsize=(6, 4))
    sm.ProbPlot(arr.values).ppplot(line="45", ax=plt.gca())
    plt.title(f"Mean DeltaRm P-P plot - {cond['name']}")
    plt.tight_layout()
    outfile = os.path.join(figures_dir, f"05_mean_delta_rm_ppplot_{key}.tiff")
    plt.savefig(outfile, dpi=300, format="tiff")
    plt.close()
    files.append(outfile)

    return files


def plot_volcano(result_df, cond, figures_dir, significance_label, delta_threshold):
    plot_df = result_df[["mean_delta_rm", "significance_value", "significant"]].copy()
    plot_df = plot_df.replace([np.inf, -np.inf], np.nan).dropna()
    if plot_df.empty:
        return None

    plot_df["neglog10stat"] = -np.log10(np.clip(plot_df["significance_value"].values, 1e-300, None))
    up = plot_df["significant"] & (plot_df["mean_delta_rm"] > 0)
    down = plot_df["significant"] & (plot_df["mean_delta_rm"] < 0)
    other = ~(up | down)

    plt.figure(figsize=(6.2, 5))
    plt.scatter(plot_df.loc[other, "mean_delta_rm"], plot_df.loc[other, "neglog10stat"], s=14, alpha=0.60, label="Other")
    plt.scatter(plot_df.loc[up, "mean_delta_rm"], plot_df.loc[up, "neglog10stat"], s=18, alpha=0.85, label="Up significant")
    plt.scatter(plot_df.loc[down, "mean_delta_rm"], plot_df.loc[down, "neglog10stat"], s=18, alpha=0.85, label="Down significant")
    plt.axvline(delta_threshold, linestyle="--", linewidth=1)
    plt.axvline(-delta_threshold, linestyle="--", linewidth=1)
    plt.axhline(-np.log10(0.05), linestyle="--", linewidth=1)
    plt.xlabel("Mean DeltaRm across biological replicates")
    plt.ylabel(f"-log10({significance_label})")
    plt.title(f"PQE differential volcano - {cond['name']}")
    plt.legend(frameon=False, fontsize=8)
    plt.tight_layout()
    outfile = os.path.join(figures_dir, f"06_pqe_volcano_{cond['key']}.tiff")
    plt.savefig(outfile, dpi=300, format="tiff")
    plt.close()
    return outfile


# -----------------------------------------------------------------------------
# Normality diagnostics and limma inference
# -----------------------------------------------------------------------------
def evaluate_mean_delta_normality(metrics_df, exp_conditions, figures_dir, alpha):
    rows = []
    all_normal = True

    for cond in exp_conditions:
        key = cond["key"]
        col = f"mean_delta_rm__{key}"
        values = metrics_df[col].replace([np.inf, -np.inf], np.nan).dropna().astype(float)
        plot_mean_delta_normality(values, cond, figures_dir)
        is_normal, summary, method, n = assess_distribution_normality(values.values, alpha=alpha)
        rows.append(
            {
                "condition_name": cond["name"],
                "condition_key": key,
                "variable": "mean_delta_rm_across_biological_replicates",
                "population": "PQEs passing global raw-Rm CV QC",
                "n": int(n),
                "method": method,
                "alpha": float(alpha),
                "summary": summary,
                "is_normal": bool(is_normal),
            }
        )
        print(f"{cond['name']}: {summary}")
        if not is_normal:
            all_normal = False

    return all_normal, pd.DataFrame(rows)


def fit_treatment_vs_vehicle_limma(metrics_df, exp_conditions, vehicle_key):
    """Fit a joint paired model and return moderated tests for Vehicle contrasts."""
    condition_keys = [cond["key"] for cond in exp_conditions] + [vehicle_key]
    columns = [
        f"adjusted_rm__{key}__{br}"
        for key in condition_keys
        for br in BIOREP_LABELS
    ]

    r_code = """
suppressPackageStartupMessages(library(limma))

args <- commandArgs(trailingOnly = TRUE)
condition_count <- as.integer(args[1])
data <- read.csv("adjusted_rm.csv", check.names = FALSE,
                 colClasses = c("character", rep("numeric", 3L * condition_count)))
pqe_id <- data[[1L]]
y <- as.matrix(data[-1L])
rownames(y) <- pqe_id

condition <- factor(rep(seq_len(condition_count), each = 3L))
block <- factor(rep(seq_len(3L), times = condition_count))
design <- model.matrix(~ 0 + condition + block)
treatments <- seq_len(condition_count - 1L)
basis <- diag(ncol(design))
contrasts <- basis[, treatments, drop = FALSE] -
    basis[, rep(condition_count, length(treatments)), drop = FALSE]

fit <- lmFit(y, design)
fit <- contrasts.fit(fit, contrasts)
fit <- eBayes(fit, trend = FALSE, robust = FALSE)

results <- lapply(treatments, function(i) {
    data.frame(
        protein_quantitative_entity_id = pqe_id,
        treatment_index = i,
        t_statistic = fit$t[, i],
        p_value = fit$p.value[, i]
    )
})
write.csv(do.call(rbind, results), "limma_estimates.csv", row.names = FALSE)
"""
    rscript = os.environ.get("RSCRIPT") or "Rscript"
    if os.path.dirname(rscript):
        rscript = os.path.abspath(os.path.expanduser(rscript))

    with tempfile.TemporaryDirectory(prefix="p2_limma_") as directory:
        temp_dir = Path(directory)
        metrics_df[columns].to_csv(temp_dir / "adjusted_rm.csv")
        (temp_dir / "fit_limma.R").write_text(r_code, encoding="utf-8")
        try:
            subprocess.run(
                [rscript, "--vanilla", "fit_limma.R", str(len(condition_keys))],
                cwd=temp_dir,
                check=True,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                "Rscript was not found. Add Rscript to PATH or set RSCRIPT to its full path."
            ) from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                "The limma fit failed. Check the R message above and verify that "
                "the selected R installation has the Bioconductor limma package."
            ) from exc

        return pd.read_csv(
            temp_dir / "limma_estimates.csv",
            dtype={"protein_quantitative_entity_id": str},
        )


def run_limma_analysis(
    metrics_df,
    exp_conditions,
    vehicle_key,
    apply_bh,
    delta_threshold,
):
    estimates = fit_treatment_vs_vehicle_limma(metrics_df, exp_conditions, vehicle_key)
    results = {}

    for treatment_index, cond in enumerate(exp_conditions, start=1):
        key = cond["key"]
        fit = estimates.loc[estimates["treatment_index"] == treatment_index]
        fit = fit.set_index("protein_quantitative_entity_id", verify_integrity=True)
        if set(fit.index) != set(metrics_df.index):
            raise ValueError(f"limma PQE IDs do not match the input for {key}.")
        fit = fit.reindex(metrics_df.index)
        pvals = fit["p_value"].to_numpy(dtype=float)
        tstats = fit["t_statistic"].to_numpy(dtype=float)
        if not (np.isfinite(pvals).all() and np.isfinite(tstats).all()):
            raise ValueError(f"limma returned non-finite statistics for {key}.")
        significance_values, significance_label = adjust_pvalues(pvals, apply_bh=apply_bh)
        delta_cols = [f"delta_rm__{key}__{br}" for br in BIOREP_LABELS]
        delta_mat = metrics_df[delta_cols].to_numpy(dtype=float)
        mean_delta = metrics_df[f"mean_delta_rm__{key}"].to_numpy(dtype=float)
        pass_direction = same_direction(delta_mat)
        pass_effect = np.isfinite(mean_delta) & (np.abs(mean_delta) > delta_threshold)
        pass_stat = np.isfinite(significance_values) & (significance_values < 0.05)

        work = pd.DataFrame(index=metrics_df.index)
        work["analysis_method"] = "limma_joint_paired"
        work["inference_scope"] = "matched_bioreplicates_with_empirical_bayes_across_pqes"
        work["condition_name"] = cond["name"]
        work["condition_key"] = key
        work["vehicle_key"] = vehicle_key
        work["mean_delta_rm"] = mean_delta
        for br, col in zip(BIOREP_LABELS, delta_cols):
            work[f"delta_rm_{br.lower()}"] = metrics_df[col]
        work["t_statistic"] = tstats
        work["n_pairs_used"] = len(BIOREP_LABELS)
        work["p_value"] = pvals
        if apply_bh:
            work["FDR_BH"] = significance_values
        work["significance_metric"] = significance_label
        work["significance_value"] = significance_values
        work["same_direction_across_bioreps"] = pass_direction
        work["abs_mean_delta_rm_gt_threshold"] = pass_effect
        work["significant"] = pass_direction & pass_effect & pass_stat
        work["direction"] = np.where(
            work["significant"] & (work["mean_delta_rm"] > 0),
            "up",
            np.where(work["significant"] & (work["mean_delta_rm"] < 0), "down", "not_significant"),
        )
        work["delta_rm_sd_across_bioreps"] = np.nanstd(delta_mat, axis=1, ddof=1)
        results[key] = work

    return results


# -----------------------------------------------------------------------------
# Main workflow
# -----------------------------------------------------------------------------
stage("Stage 1/6 - Protein quantitative evidence / PQE construction and completeness QC")

file_path = normalize_path(input("Please provide path of TMT quantification protein CSV file: ").strip())
if not os.path.exists(file_path):
    raise FileNotFoundError(file_path)

work_dir = os.path.dirname(file_path)
os.chdir(work_dir)
output_root, tables_dir, figures_dir, metadata_dir, intermediate_dir = build_output_dirs(work_dir)

df_raw = pd.read_csv(file_path)
protein_group_col = resolve_column(df_raw, PROTEIN_GROUP_CANDIDATES, "Protein Group")
accession_col = resolve_column(df_raw, ACCESSION_CANDIDATES, "protein Accession")

df_raw = df_raw.copy()
df_raw["protein_group_id"] = df_raw[protein_group_col].apply(canonical_group_id)
df_raw["uniprot_id"] = df_raw[accession_col].apply(canonical_protein_id)
if (df_raw["protein_group_id"] == "").any():
    raise ValueError("Empty Protein Group identifiers detected in protein CSV.")
if (df_raw["uniprot_id"] == "").any():
    raise ValueError("Empty/invalid Accession identifiers detected in protein CSV.")

sample_order, sample_channel_map = detect_sample_channel_map(df_raw)
if not sample_order:
    raise ValueError(
        "Could not detect PEAKS Sample N reporter columns. "
        "P2 requires explicit Sample N and TMT126-131 raw reporter headers."
    )

condition_defs = define_conditions(sample_order, sample_channel_map)
df_raw, condition_block_cols, condition_channel_cols, protein_col_map = rename_sample_channels(
    df_raw,
    sample_order,
    sample_channel_map,
    condition_defs,
)

all_reporter_cols = [c for cond in condition_defs for c in condition_block_cols[cond["key"]]]
df_raw = ensure_numeric_columns(df_raw, all_reporter_cols, "protein reporter intensity")

pqe_df_all, pqe_member_map = build_protein_quantitative_entities(
    df_raw,
    group_col="protein_group_id",
    accession_col=accession_col,
    reporter_cols=all_reporter_cols,
)
if pqe_df_all.empty:
    raise ValueError("No Protein Quantitative Entities could be constructed from protein CSV.")

pqe_member_map.to_csv(
    os.path.join(tables_dir, "00_protein_quantitative_entity_member_map.csv"),
    index=False,
)
protein_group_pqe_summary = (
    pqe_member_map.groupby("protein_group_id")
    .agg(
        member_accession_count=("uniprot_id", "nunique"),
        protein_quantitative_entity_count=("protein_quantitative_entity_id", "nunique"),
    )
    .reset_index()
)
protein_group_pqe_summary.to_csv(
    os.path.join(tables_dir, "00b_protein_group_pqe_summary.csv"),
    index=False,
)

unique_col = detect_unique_col(df_raw)
min_unique_peptides = None
if unique_col is not None:
    df_raw[unique_col] = pd.to_numeric(df_raw[unique_col], errors="raise")
    raw_min_unique = input(
        "Minimum number of unique peptides required per PEAKS accession row "
        "before PQE eligibility (default=1; use 0 to disable): "
    ).strip()
    min_unique_peptides = 1 if raw_min_unique == "" else int(raw_min_unique)
    if min_unique_peptides < 0:
        raise ValueError("Minimum unique-peptide count cannot be negative.")
    unique_pass = df_raw[unique_col] >= min_unique_peptides
else:
    unique_pass = pd.Series(True, index=df_raw.index)
    print("No unique peptide column detected; unique-peptide eligibility filtering skipped.")

eligible_source_indices = set(df_raw.index[unique_pass].astype(int))
eligible_pqe_ids = set(
    pqe_member_map.loc[
        pqe_member_map["source_row_index"].isin(eligible_source_indices),
        "protein_quantitative_entity_id",
    ].astype(str)
)
pqe_df = pqe_df_all.loc[
    pqe_df_all["protein_quantitative_entity_id"].astype(str).isin(eligible_pqe_ids)
].copy()
if pqe_df.empty:
    raise ValueError("No PQEs remain after unique-peptide eligibility filtering.")

print(f"Raw PEAKS protein rows: {len(df_raw)}")
print(f"Unique PEAKS Protein Groups: {df_raw['protein_group_id'].nunique()}")
print(f"PQEs before unique-peptide filtering: {len(pqe_df_all)}")
print(f"PQEs after unique-peptide filtering: {len(pqe_df)}")
print(
    "Protein Groups containing >1 distinct quantitative profile: "
    f"{int((protein_group_pqe_summary['protein_quantitative_entity_count'] > 1).sum())}"
)

per_condition_sets = {}
completeness_rows = []
strict_mask = pd.Series(True, index=pqe_df.index, dtype=bool)

for cond in condition_defs:
    key = cond["key"]
    cols = condition_block_cols[key]
    quantified_any = reporter_quantified_mask(pqe_df, cols).any(axis=1)
    complete = reporter_quantified_mask(pqe_df, cols).all(axis=1)
    per_condition_sets[key] = set(
        pqe_df.loc[quantified_any, "protein_quantitative_entity_id"].astype(str)
    )
    strict_mask &= complete
    completeness_rows.append(
        {
            "condition_name": cond["name"],
            "condition_key": key,
            "pqe_quantified_any_channel_count": int(quantified_any.sum()),
            "pqe_complete_all_six_channels_count": int(complete.sum()),
            "total_eligible_pqe_count": int(len(pqe_df)),
        }
    )

plot_quantification_overlap(per_condition_sets, condition_defs, figures_dir)

pqe_complete = pqe_df.loc[strict_mask].copy()
if pqe_complete.empty:
    raise ValueError("No PQEs have complete positive quantification in all channels of all conditions.")

pd.DataFrame(completeness_rows).to_csv(
    os.path.join(tables_dir, "01_condition_quantification_completeness_summary.csv"),
    index=False,
)
pqe_complete.to_csv(
    os.path.join(tables_dir, "02_all_conditions_pqes_complete_quantification.csv"),
    index=False,
)
print(
    "Strict all-condition/all-channel completeness retained "
    f"{len(pqe_complete)} / {len(pqe_df)} eligible PQEs."
)

vehicle_key = pick_vehicle_key(condition_defs)
exp_conditions = [c for c in condition_defs if c["key"] != vehicle_key]
if not exp_conditions:
    raise ValueError("At least one non-Vehicle treatment condition is required.")

# -------------------------------------------------------------------------
stage("Stage 2/6 - PQE Rm calculation and Vehicle-anchored panel normalization")
# -------------------------------------------------------------------------
metrics = pd.DataFrame(index=pqe_complete["protein_quantitative_entity_id"].astype(str))
metrics.index.name = "protein_quantitative_entity_id"
annotation_cols = [
    "protein_group_id",
    "representative_uniprot_id",
    "pqe_member_accessions",
    "pqe_member_accession_count",
    "protein_group_pqe_count",
]
for col in annotation_cols:
    if col in pqe_complete.columns:
        metrics[col] = pqe_complete.set_index("protein_quantitative_entity_id")[col].reindex(metrics.index)

for cond in condition_defs:
    key = cond["key"]
    channel_map = condition_channel_cols[key]
    indexed = pqe_complete.set_index("protein_quantitative_entity_id")
    for br in BIOREP_LABELS:
        numerator, denominator = BIOREP_REPORTER_PAIRS[br]
        raw_rm = indexed[channel_map[numerator]] / indexed[channel_map[denominator]]
        metrics[f"raw_rm__{key}__{br}"] = raw_rm.replace([np.inf, -np.inf], np.nan).reindex(metrics.index)

if metrics.filter(like="raw_rm__").isna().any().any():
    raise ValueError("Unexpected non-finite raw Rm after strict complete positive reporter filtering.")

vehicle_reference, vehicle_medians, normalization_factors, normalization_df = (
    compute_vehicle_anchored_panel_normalization(metrics, condition_defs, vehicle_key)
)

for cond in exp_conditions:
    key = cond["key"]
    delta_cols = []
    for br in BIOREP_LABELS:
        delta_col = f"delta_rm__{key}__{br}"
        metrics[delta_col] = (
            metrics[f"adjusted_rm__{key}__{br}"]
            - metrics[f"adjusted_rm__{vehicle_key}__{br}"]
        )
        delta_cols.append(delta_col)
    metrics[f"mean_delta_rm__{key}"] = metrics[delta_cols].mean(axis=1)

normalization_df.to_csv(
    os.path.join(tables_dir, "03_rm_normalization_factors.csv"),
    index=False,
)
metrics.reset_index().to_csv(
    os.path.join(tables_dir, "04_pqe_rm_and_adjusted_rm_all_conditions.csv"),
    index=False,
)
print(f"Vehicle condition: {vehicle_key}")
print(f"Vehicle-derived common Rm reference T = {vehicle_reference:.6g}")

# -------------------------------------------------------------------------
stage("Stage 3/6 - Raw-Rm biological-replicate CV QC")
# -------------------------------------------------------------------------
cv_by_condition = compute_raw_rm_cv(metrics, condition_defs)
cv_preview = summarize_global_cv_pass(
    cv_by_condition,
    condition_defs,
    BIO_CV_PREVIEW_CANDIDATES,
)
cv_preview.to_csv(
    os.path.join(tables_dir, "05_raw_rm_cv_cutoff_preview.csv"),
    index=False,
)
plot_cv_distributions(metrics, condition_defs, figures_dir, DEFAULT_BIO_CV_QC_CUTOFF)

print("\nGlobal raw-Rm CV-QC preview:")
print(cv_preview.to_string(index=False))
input("CV-QC preview generated. Review the table/plots, then press Enter to set the final CV cutoff: ")

cv_cutoff = prompt_float(
    f"Enter final biological-replicate raw-Rm CV cutoff (default={DEFAULT_BIO_CV_QC_CUTOFF}): ",
    default=DEFAULT_BIO_CV_QC_CUTOFF,
    min_value=0.0,
)
if cv_cutoff > 1:
    cv_cutoff = cv_cutoff / 100.0
print(f"Using final raw-Rm CV threshold = {cv_cutoff:.3f} ({cv_cutoff*100:.1f}%)")

apply_bh = prompt_yes_no(
    "Apply Benjamini-Hochberg multiple-testing correction? (YES/NO, default=YES): ",
    default=True,
)
print("Multiple-testing mode:", "BH-FDR" if apply_bh else "raw p-values (no BH correction)")

cv_summary, global_cv_mask, global_cv_summary = build_global_cv_mask(
    metrics,
    condition_defs,
    cv_by_condition,
    cv_cutoff,
)
cv_summary.to_csv(
    os.path.join(tables_dir, "06_raw_rm_cv_qc_summary_by_condition.csv"),
    index=False,
)
global_cv_summary.to_csv(
    os.path.join(tables_dir, "06b_global_raw_rm_cv_qc_summary.csv"),
    index=False,
)
plot_cv_distributions(metrics, condition_defs, figures_dir, cv_cutoff)

metrics.reset_index().to_csv(
    os.path.join(tables_dir, "07_pqe_full_metrics_before_global_cv_subset.csv"),
    index=False,
)
analysis_metrics = metrics.loc[global_cv_mask].copy()
if analysis_metrics.empty:
    raise ValueError("No PQEs passed raw-Rm CV QC in all conditions.")
analysis_metrics.reset_index().to_csv(
    os.path.join(
        tables_dir,
        f"08_pqes_global_raw_rm_cv_pass_{int(round(cv_cutoff*100))}pct.csv",
    ),
    index=False,
)
print(
    f"Global raw-Rm CV QC retained {len(analysis_metrics)} / {len(metrics)} complete PQEs."
)

# -------------------------------------------------------------------------
stage("Stage 4/6 - Treatment-wise mean DeltaRm population normality assessment")
# -------------------------------------------------------------------------
all_normal, normality_df = evaluate_mean_delta_normality(
    analysis_metrics,
    exp_conditions,
    figures_dir,
    alpha=NORMALITY_ALPHA_DEFAULT,
)
normality_df.to_csv(
    os.path.join(tables_dir, "09_mean_delta_rm_population_normality_summary.csv"),
    index=False,
)

# -------------------------------------------------------------------------
stage("Stage 5/6 - Paired limma significance analysis versus Vehicle")
# -------------------------------------------------------------------------
delta_threshold = DEFAULT_DELTA_RM_THRESHOLD
significance_label = "FDR_BH" if apply_bh else "p_value"
analysis_mode = "limma_joint_paired"
result_by_condition = run_limma_analysis(
    analysis_metrics,
    exp_conditions,
    vehicle_key,
    apply_bh=apply_bh,
    delta_threshold=delta_threshold,
)

long_results = []
for cond in exp_conditions:
    key = cond["key"]
    result = result_by_condition[key].copy()
    result.index.name = "protein_quantitative_entity_id"

    annotation = analysis_metrics[annotation_cols].copy()
    result = annotation.join(result, how="right")
    result.reset_index().to_csv(
        os.path.join(tables_dir, f"11_pqe_significance_{key}.csv"),
        index=False,
    )
    plot_volcano(result, cond, figures_dir, significance_label, delta_threshold)

    long_results.append(result.reset_index())

all_contrasts = pd.concat(long_results, ignore_index=True, sort=False)
all_contrasts.to_csv(
    os.path.join(tables_dir, "12_pqe_all_treatment_vs_vehicle_contrasts.csv"),
    index=False,
)
differential = all_contrasts.loc[all_contrasts["significant"].astype(bool)].copy()
differential.to_csv(
    os.path.join(tables_dir, "13_differential_pqes.csv"),
    index=False,
)

# Wide, auditable PQE result table.
full_wide = analysis_metrics.copy()
full_wide["analysis_mode_global"] = analysis_mode
for cond in exp_conditions:
    key = cond["key"]
    result = result_by_condition[key]
    for col in result.columns:
        full_wide[f"STAT__{key}__{col}"] = result[col].reindex(full_wide.index)
full_wide.reset_index().to_csv(
    os.path.join(tables_dir, "14_pqe_full_results_wide.csv"),
    index=False,
)

significance_summary_rows = []
for cond in exp_conditions:
    key = cond["key"]
    result = result_by_condition[key]
    sig = result["significant"].astype(bool)
    significance_summary_rows.append(
        {
            "condition_name": cond["name"],
            "condition_key": key,
            "vehicle_key": vehicle_key,
            "analysis_mode": analysis_mode,
            "tested_pqe_count": int(len(result)),
            "significant_pqe_count": int(sig.sum()),
            "significant_up_count": int((sig & (result["mean_delta_rm"] > 0)).sum()),
            "significant_down_count": int((sig & (result["mean_delta_rm"] < 0)).sum()),
            "delta_rm_threshold": float(delta_threshold),
            "significance_metric": significance_label,
            "significance_cutoff": 0.05,
        }
    )
significance_summary = pd.DataFrame(significance_summary_rows)
significance_summary.to_csv(
    os.path.join(tables_dir, "15_significance_summary.csv"),
    index=False,
)

# -------------------------------------------------------------------------
stage("Stage 6/6 - Run metadata and completion summary")
# -------------------------------------------------------------------------
run_metadata = {
    "pipeline_name": PIPELINE_NAME,
    "pipeline_version": PIPELINE_VERSION,
    "run_timestamp": datetime.now().isoformat(timespec="seconds"),
    "input_file": file_path,
    "output_root": output_root,
    "protein_group_column": protein_group_col,
    "accession_column": accession_col,
    "unique_peptide_column": unique_col,
    "minimum_unique_peptides_per_source_accession_row": min_unique_peptides,
    "condition_definitions": condition_defs,
    "vehicle_key": vehicle_key,
    "reporter_pairs": {k: list(v) for k, v in BIOREP_REPORTER_PAIRS.items()},
    "vehicle_replicate_raw_rm_medians": {k: float(v) for k, v in vehicle_medians.items()},
    "vehicle_derived_reference_rm": float(vehicle_reference),
    "normalization_factors": {
        c: {br: float(v) for br, v in by_br.items()}
        for c, by_br in normalization_factors.items()
    },
    "raw_rm_cv_cutoff": float(cv_cutoff),
    "apply_bh": bool(apply_bh),
    "delta_rm_threshold": float(delta_threshold),
    "normality_alpha": float(NORMALITY_ALPHA_DEFAULT),
    "all_treatment_mean_delta_populations_normal": bool(all_normal),
    "analysis_mode": analysis_mode,
    "method_formulas": METHOD_FORMULAS,
    "counts": {
        "raw_protein_rows": int(len(df_raw)),
        "protein_groups": int(df_raw["protein_group_id"].nunique()),
        "pqe_before_unique_filter": int(len(pqe_df_all)),
        "pqe_after_unique_filter": int(len(pqe_df)),
        "pqe_complete_all_conditions_all_channels": int(len(pqe_complete)),
        "pqe_global_raw_rm_cv_pass": int(len(analysis_metrics)),
        "differential_pqe_contrast_rows": int(len(differential)),
        "differential_unique_pqes": int(differential["protein_quantitative_entity_id"].nunique())
        if not differential.empty
        else 0,
    },
}
write_json(run_metadata, os.path.join(metadata_dir, "run_metadata.json"))
write_json(METHOD_FORMULAS, os.path.join(metadata_dir, "method_formulas.json"))

completion_summary = pd.DataFrame(
    [
        {
            "pipeline_name": PIPELINE_NAME,
            "pipeline_version": PIPELINE_VERSION,
            "vehicle_key": vehicle_key,
            "analysis_mode": analysis_mode,
            "raw_rm_cv_cutoff": float(cv_cutoff),
            "multiple_testing": "BH-FDR" if apply_bh else "raw p-value",
            "delta_rm_threshold": float(delta_threshold),
            "pqe_complete_all_conditions_all_channels": int(len(pqe_complete)),
            "pqe_global_raw_rm_cv_pass": int(len(analysis_metrics)),
            "differential_contrast_rows": int(len(differential)),
            "differential_unique_pqes": int(differential["protein_quantitative_entity_id"].nunique())
            if not differential.empty
            else 0,
        }
    ]
)
completion_summary.to_csv(
    os.path.join(tables_dir, "16_run_completion_summary.csv"),
    index=False,
)

print("\nP2 Refined-TPP PQE analysis completed successfully.")
print(f"Output root: {output_root}")
print(f"Analysis mode: {analysis_mode}")
print(
    "Final significance rule: same-sign DeltaRm across BR1/BR2/BR3 + "
    f"abs(mean DeltaRm)>{delta_threshold:.2f} + {significance_label}<0.05"
)

