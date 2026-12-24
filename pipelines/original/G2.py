# -*- coding: utf-8 -*-
"""
Branch06_G2 - Local reference implementation
-----------------------------------------------
Full TMT proteome and N-glycosite quantification QC / DeltaRm pipeline with PQE-aware protein references.

This reference version is intentionally kept as a directly executable local
Python script. It does NOT depend on an Agent or JSON input. The main goals of
this revision are:
1. keep the original scientific workflow recognizable;
2. make parameter semantics and statistical rules explicit;
3. standardize output organization and naming;
4. make later JSON / Agent integration straightforward;
5. standardize PEAKS Protein Group/PQE/shared-evidence semantics before statistical
   analysis;
6. construct N-glycopeptide evidence site-first: detect N(+0.98), map each accession
   to FASTA, validate N-X-S/T, and only then collapse accession-expanded quantitative
   representations;
7. distinguish an explicitly multi-modified peptide from unresolved site ambiguity.
   When one uniquely mapped peptide occurrence contains two or more validated
   N(+0.98) N-X-S/T sites, it is annotated as multi_site_same_peptide rather than
   ambiguous_candidate_sites;
8. fit a paired limma model of normalized Rm after joint CV QC, with one
   right-tailed contrast per Site Group (SG > matched PQE).

Requires Rscript on PATH or the RSCRIPT environment variable set to its full
path, and Bioconductor limma installed in that R environment. In R, run
install.packages("BiocManager") if needed, then BiocManager::install("limma").
Run this file in your IDE and answer the prompts as in the G2 final script.

Important definitions in this refined version
-----------------------------------------------
- Protein Group: PEAKS protein-inference/grouping context. Protein Group is
  NOT assumed to have one unique reporter profile and is not used as a cross-file
  identifier between the protein and glycopeptide exports.
- Protein Quantitative Entity (PQE): the non-redundant protein-level quantitative
  unit. Within one protein-table Protein Group, accession rows with numerically
  equivalent raw reporter-ion profiles belong to one PQE; meaningfully different
  reporter profiles form separate PQEs. Each PQE contributes one Rm profile and
  one weight to replicate-median normalization.
- Shared peptide/site evidence: for G2 site analysis, raw peptide rows are first
  screened for N(+0.98), mapped accession-by-accession to FASTA, and validated for
  canonical N-X-S/T. Only valid site-mapping rows are then collapsed when they
  represent the same quantitative measurement. All valid accession/site candidates
  are retained as biological annotations.
- All-peptide quantitative evidence: a separate non-redundant collapse of the full
  enriched peptide table is retained for QC/intensity-denominator purposes only; it
  does not define the site-analysis population.
- Cross-file linkage: peptide/site evidence is linked to protein quantification by
  canonical UniProt accession, never by Protein Group number from the peptide CSV.
- N-glycopeptide detection: an N residue is considered deamidated when one of
  its attached modification annotations contains a mass shift around +0.98 Da.
  Other modifications attached to the same N are allowed.
- Rm normalization: replicate-specific multiplicative median normalization.
  Each unique complete control PQE contributes exactly once to M_i. The same
  PQE-derived correction factors are applied to PQE and Site-Group Rm.
- Site Group: one site-level quantitative/statistical unit defined by one exact
  candidate accession:site assignment set. Candidate annotations do not multiply
  quantitative weight. A peptide carrying two or more explicitly localized, validated
  N(+0.98) sites in one unique peptide occurrence remains one quantitative/statistical
  unit and is annotated as multi_site_same_peptide, not as unresolved ambiguity.
- Site-assignment annotation: mapping_status=unique denotes one validated site;
  multi_site_same_peptide denotes multiple explicitly modified sites in one uniquely
  mapped peptide occurrence; ambiguous_candidate_sites denotes unresolved site mapping;
  multi_site_with_candidate_ambiguity denotes an explicit multi-site peptide whose
  accession/occurrence mapping is additionally ambiguous.
- Protein reference eligibility: candidate accessions are mapped to protein-table
  PQEs. Canonical DeltaRm is calculated only when every candidate accession has a
  protein reference and all candidates resolve to exactly one complete control PQE.
- CV QC: CV is calculated from RAW Rm values, before normalization, separately
  for PQEs and Site Groups.
- DeltaRm: for Site Group s with unique matched PQE q(s), replicate i uses
  DeltaRm_{s,i} = Rm^SG_{s,i,norm} - Rm^PQE_{q(s),i,norm}. The effect-size
  threshold is applied to mean_i(DeltaRm_{s,i}), not to every replicate
  separately.
- Replicate direction rule: all three biological-replicate DeltaRm values must be > 0 for a significant call; the 0.1 effect-size threshold is still applied only to mean DeltaRm.
- BH correction: user-selectable. If enabled, multiple-testing correction is
  applied across Site Groups, not candidate accession:site annotation rows.
- Normality summaries describe the population only. Empirical Bayes moderation
  uses all jointly CV-qualified Site Groups before direction or effect filtering.
"""

import os
import subprocess
import tempfile
from pathlib import Path
import re
import json
from datetime import datetime
import pandas as pd
import numpy as np
import seaborn as sns
from scipy import stats
import matplotlib.pyplot as plt
from statsmodels.stats.multitest import multipletests
from collections import defaultdict
from matplotlib_venn import venn2, venn3
try:
    from upsetplot import from_contents, UpSet
except ImportError:
    from_contents = None
    UpSet = None
import statsmodels.api as sm


plt.rcParams.update({'figure.dpi':300})

PIPELINE_NAME = "Branch06_G2"
PIPELINE_VERSION = "refined-5.2-pqe-sitefirst-multisite-limma-right-samedirection"
DELTA_RM_THRESHOLD_DEFAULT = 0.10
NORMALITY_ALPHA_DEFAULT = 0.05
NORMALITY_MAX_ABS_SKEW = 2.0
NORMALITY_MAX_ABS_EXCESS_KURTOSIS = 7.0
REQUIRED_TMT_CHANNELS = (126, 127, 128, 129, 130, 131)

PROTEIN_QUANT_PROFILE_RTOL = 1e-8
PROTEIN_QUANT_PROFILE_ATOL = 1e-12
PROTEIN_GROUP_CANDIDATES = ("Protein Group", "ProteinGroup", "Protein_Group")
ACCESSION_CANDIDATES = ("Accession", "Protein Accession")
PEPTIDE_CANDIDATES = ("Peptide", "Peptide Sequence", "Sequence")

# Formal PQE/SG notation recorded in run metadata and mirrored by exported column names.
# PG = PEAKS Protein Group inference context; PQE = protein quantitative unit;
# SG = Site Group quantitative/statistical unit.
METHOD_FORMULAS = {
    "protein_pqe_rm_rep1": "Rm^PQE_{q,1} = I^PQE_{q,129} / I^PQE_{q,126}",
    "protein_pqe_rm_rep2": "Rm^PQE_{q,2} = I^PQE_{q,130} / I^PQE_{q,127}",
    "protein_pqe_rm_rep3": "Rm^PQE_{q,3} = I^PQE_{q,131} / I^PQE_{q,128}",
    "normalization_median": "M_i = median_q(Rm^PQE_{q,i}) over unique complete control PQEs",
    "normalization_reference": "T = exp(median_i(log(M_i)))",
    "normalization_factor": "CF_i = T / M_i",
    "protein_pqe_rm_normalized": "Rm^PQE_{q,i,norm} = Rm^PQE_{q,i} * CF_i",
    "site_group_intensity": "I^SG_{s,c} = sum_{e in E_s} I_{e,c}; each peptide_evidence_id contributes once",
    "site_group_rm_rep1": "Rm^SG_{s,1} = I^SG_{s,129} / I^SG_{s,126}",
    "site_group_rm_rep2": "Rm^SG_{s,2} = I^SG_{s,130} / I^SG_{s,127}",
    "site_group_rm_rep3": "Rm^SG_{s,3} = I^SG_{s,131} / I^SG_{s,128}",
    "site_group_rm_normalized": "Rm^SG_{s,i,norm} = Rm^SG_{s,i} * CF_i",
    "protein_pqe_cv": "CV^PQE_q = SD_i(Rm^PQE_{q,i}) / mean_i(Rm^PQE_{q,i}) using raw Rm",
    "site_group_cv": "CV^SG_s = SD_i(Rm^SG_{s,i}) / mean_i(Rm^SG_{s,i}) using raw Rm",
    "delta_rm_replicate": "DeltaRm_{s,i} = Rm^SG_{s,i,norm} - Rm^PQE_{q(s),i,norm}",
    "delta_rm_mean": "mean_DeltaRm_s = mean_i(DeltaRm_{s,i})",
    "normality_population": "D = {mean_DeltaRm_s : s in CV-qualified Site Groups}",
    "large_sample_normality_rule": "For n>300 mean-DeltaRm values: approximately normal only if abs(skewness)<2 and abs(excess_kurtosis)<7.",
    "normality_role": "descriptive QC only",
    "statistical_model": "limma lmFit(~0 + kind + block), contrast SG - matched PQE, eBayes(trend=FALSE, robust=FALSE)",
    "p_value": "P(T >= moderated t) using limma df.total, H1: SG > matched PQE",
    "multiple_testing_unit": "one hypothesis per jointly CV-qualified Site Group before direction or effect filtering",
}



def stage(message):
    """Print a consistent stage message for local execution."""
    print(f"\n[Branch06_G2] {message}")


def prompt_yes_no(prompt, default=True):
    """Read a YES/NO option while preserving simple local-script usage."""
    raw = input(prompt).strip().upper()
    if raw == "":
        return bool(default)
    if raw in {"Y", "YES"}:
        return True
    if raw in {"N", "NO"}:
        return False
    raise ValueError("Please answer YES or NO.")


def build_output_dirs(work_dir):
    """Create a stable output layout instead of scattering files in cwd."""
    root = os.path.join(work_dir, "Branch06_G2_limma_output")
    tables = os.path.join(root, "tables")
    figures = os.path.join(root, "figures")
    metadata = os.path.join(root, "metadata")
    intermediate = os.path.join(root, "intermediate")
    for path in (root, tables, figures, metadata, intermediate):
        os.makedirs(path, exist_ok=True)
    return root, tables, figures, metadata, intermediate


def write_json(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def contains_target_mass_shift(modifications, target=0.98, tolerance=0.01):
    """
    Return True when any modification annotation contains a numeric mass shift
    close to +0.98 Da. This is deliberately more tolerant than exact string
    matching, so forms such as '(+42.01)(+0.98)' or 'Deamidated(+0.984)' can be
    recognized when the +0.98-like value is attached to the N residue.
    """
    for mod in modifications:
        for token in re.findall(r"[+-]?\d+(?:\.\d+)?", str(mod)):
            try:
                value = float(token)
            except ValueError:
                continue
            if abs(value - target) <= tolerance:
                return True
    return False


def compute_replicate_median_normalization(df, rm_cols):
    """
    Compute multiplicative factors that align replicate-specific Rm medians.

    For replicate i:
        M_i = median_q(Rm^PQE_{q,i} across unique complete control PQEs)
        reference = exp(median(log(M_i)))
        CF_i = reference / M_i
        Rm^PQE_{q,i,norm} = Rm^PQE_{q,i} * CF_i

    With three positive replicate medians, the log-median reference is
    numerically the middle replicate median, but the log-space formulation makes
    the multiplicative interpretation explicit.
    """
    medians = df[rm_cols].median().astype(float)
    if (medians <= 0).any() or (~np.isfinite(medians)).any():
        raise ValueError(f"Invalid Rm medians for normalization: {medians.to_dict()}")
    reference = float(np.exp(np.median(np.log(medians.values))))
    factors = reference / medians
    return medians, reference, factors


def coefficient_of_variation_from_raw_rm(df, rm_cols):
    """CV of raw Rm across biological replicates; normalization is not used."""
    mean_rm = df[rm_cols].mean(axis=1)
    sd_rm = df[rm_cols].std(axis=1, ddof=1)
    return sd_rm / mean_rm


def adjust_pvalues(pvalues, apply_bh):
    """Return the significance metric and its label (BH-FDR or raw p-value)."""
    pvalues = np.asarray(pvalues, dtype=float)
    if apply_bh:
        _, adjusted, _, _ = multipletests(pvalues, method="fdr_bh")
        return adjusted, "fdr_bh"
    return pvalues.copy(), "p_value"


PROTEIN_EXPORT_RENAME = {
    "Rm1": "protein_pqe_rm_rep1_raw",
    "Rm2": "protein_pqe_rm_rep2_raw",
    "Rm3": "protein_pqe_rm_rep3_raw",
    "Rm1_normalized": "protein_pqe_rm_rep1_norm",
    "Rm2_normalized": "protein_pqe_rm_rep2_norm",
    "Rm3_normalized": "protein_pqe_rm_rep3_norm",
    "mean_Rm_pqe_norm": "protein_pqe_rm_norm_mean",
    "CV_Rm_pqe_filtered": "protein_pqe_rm_raw_cv",
    "CV_Rm_pqe": "protein_pqe_rm_raw_cv",
}

SITE_EXPORT_RENAME = {
    "Rm_sg1": "site_group_rm_rep1_raw",
    "Rm_sg2": "site_group_rm_rep2_raw",
    "Rm_sg3": "site_group_rm_rep3_raw",
    "CV_Rm_sg_complete": "site_group_rm_raw_cv",
    "CV_Rm_sg_filtered": "site_group_rm_raw_cv",
    "Rm_sg1_norm": "site_group_rm_rep1_norm",
    "Rm_sg2_norm": "site_group_rm_rep2_norm",
    "Rm_sg3_norm": "site_group_rm_rep3_norm",
    "mean_Rm_sg_norm": "site_group_rm_norm_mean",
    "mean_Rm_pqe_norm": "matched_pqe_rm_norm_mean",
    "Rm_pqe1_norm_ref": "matched_pqe_rm_rep1_norm",
    "Rm_pqe2_norm_ref": "matched_pqe_rm_rep2_norm",
    "Rm_pqe3_norm_ref": "matched_pqe_rm_rep3_norm",
    "ΔRm_rep1": "delta_rm_rep1",
    "ΔRm_rep2": "delta_rm_rep2",
    "ΔRm_rep3": "delta_rm_rep3",
    "ΔRm": "delta_rm_mean",
    "Matched_PQE_CV": "matched_pqe_rm_raw_cv",
    "Rep_CV": "representative_raw_rm_cv",
}



def export_csv(df, path, rename_map=None, columns=None):
    """
    Export a table with stable machine-friendly derived-column names while
    keeping the internal dataframe close to the original implementation.
    """
    out = df.copy() if columns is None else df.loc[:, columns].copy()
    if rename_map:
        out = out.rename(columns=rename_map)
    duplicated = out.columns[out.columns.duplicated()].tolist()
    if duplicated:
        raise ValueError(f"Duplicate export columns after renaming: {duplicated}")
    out.to_csv(path, index=False)


# ------------------------------
# Helper functions
# ------------------------------

def normalize_path(path):
    return os.path.normpath(os.path.abspath(path))

def canonical_protein_id(value):
    if pd.isna(value):
        return ''
    text = str(value).strip()
    if not text:
        return ''

    text = text.split(';')[0].strip()
    if '|' in text:
        parts = [p.strip() for p in text.split('|') if p.strip()]
        if len(parts) >= 2 and parts[0].lower() in {'sp', 'tr', 'up', 'ref', 'gb', 'emb', 'dbj', 'gi'}:
            text = parts[1]
        elif parts:
            text = parts[0]

    text = text.split()[0].strip()
    return text

def canonical_group_id(value):
    """Normalize PEAKS Protein Group identifiers to stable strings."""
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


def resolve_column(df, candidates, label, required=True):
    """Resolve one semantic column without mixing Protein Group and Accession roles."""
    for candidate in candidates:
        if candidate in df.columns:
            return candidate
    if required:
        raise KeyError(
            f"Required {label} column not found. Expected one of: {list(candidates)}"
        )
    return None


def reporter_channel_from_col(colname):
    """Return reporter channel number 126..131 when uniquely encoded in a column name."""
    matches = re.findall(r"(?<!\d)(126|127|128|129|130|131)(?!\d)", str(colname))
    unique = sorted(set(int(x) for x in matches))
    if len(unique) == 1:
        return unique[0]
    return None


def detect_sample_channel_map(df):
    """
    Detect Sample N reporter columns and map them explicitly by reporter channel.

    This deliberately does not infer channel identity from column position.
    """
    sample_pattern = re.compile(r"Sample\s*(\d+)", flags=re.I)
    sample_map = defaultdict(dict)
    for col in df.columns:
        col_text = str(col)
        col_lower = col_text.lower()

        # PEAKS peptide exports can contain both raw reporter intensities and
        # derived ratio columns carrying the same Sample/TMT channel tokens.
        # G2 requires raw reporter measurements, so ratio/profile columns are
        # explicitly excluded from reporter-channel detection.
        if "ratio" in col_lower or "profile" in col_lower:
            continue

        sample_match = sample_pattern.search(col_text)
        channel = reporter_channel_from_col(col_text)
        if not sample_match or channel is None:
            continue
        sample_idx = int(sample_match.group(1))
        if channel in sample_map[sample_idx]:
            raise ValueError(
                f"Duplicate reporter channel {channel} detected for Sample {sample_idx}: "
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
                f"Missing={missing}, unexpected={extra}. "
                "Expected exactly TMT 126, 127, 128, 129, 130, 131."
            )

    return sorted(sample_map), sample_map


def rename_sample_channels(df, sample_order, sample_channel_map, sample_names):
    """Rename sample reporter columns and return both ordered lists and channel maps."""
    if len(sample_order) != len(sample_names):
        raise ValueError("Sample-order and sample-name lengths do not match.")

    if any(not str(name).strip() for name in sample_names):
        raise ValueError("Sample names cannot be empty.")

    if len(set(sample_names)) != len(sample_names):
        raise ValueError("Sample names must be unique.")

    invalid_names = [
        str(name)
        for name in sample_names
        if "/" in str(name) or "\\" in str(name)
    ]
    if invalid_names:
        raise ValueError(
            "Sample names must not contain path separators '/' or '\\': "
            + ", ".join(invalid_names)
        )

    rename_map = {}
    sample_block_cols = {}
    sample_channel_cols = {}
    for sample_idx, sample_name in zip(sample_order, sample_names):
        sample_block_cols[sample_name] = []
        sample_channel_cols[sample_name] = {}
        for channel in REQUIRED_TMT_CHANNELS:
            old = sample_channel_map[sample_idx][channel]
            new = f"{sample_name} TMT-{channel}"
            rename_map[old] = new
            sample_block_cols[sample_name].append(new)
            sample_channel_cols[sample_name][channel] = new

    df = df.rename(columns=rename_map).copy()
    return df, sample_block_cols, sample_channel_cols, rename_map


def ensure_numeric_columns(df, columns, label):
    """Fail early when reporter-intensity columns contain non-numeric values."""
    out = df.copy()
    for col in columns:
        try:
            out[col] = pd.to_numeric(out[col], errors="raise")
        except Exception as exc:
            raise ValueError(f"Non-numeric values detected in {label} column '{col}': {exc}") from exc
    return out

def reporter_quantified_mask(df, columns):
    """
    Return a boolean dataframe indicating reporter intensities that are
    actually quantified.

    A reporter value is considered quantified only when it is observed
    (not NaN) and non-zero.
    """
    values = df[columns]
    return values.notna() & values.ne(0)

def reporter_profiles_equivalent(profile_a, profile_b):
    """Return True only for numerically equivalent raw reporter-ion profiles."""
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
    """
    Build non-redundant Protein Quantitative Entities (PQEs).

    PQEs are defined *within* each PEAKS protein-table Protein Group. Accession
    rows are merged only when their raw reporter profiles are numerically
    equivalent under a deliberately strict tolerance. Distinct profiles inside
    one Protein Group remain distinct PQEs.

    The clustering uses complete-link equivalence: a new row joins an existing
    PQE only when it is equivalent to every reporter profile already assigned to
    that PQE. This avoids chain-merging near-but-distinct profiles.
    """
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
            member_accessions = sorted(
                set(str(x) for x in subset["uniprot_id"] if str(x))
            )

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

    pqe_df = pd.DataFrame(pqe_rows).reset_index(drop=True)
    membership_df = pd.DataFrame(membership_rows)
    return pqe_df, membership_df



def iter_peptide_quantitative_measurement_groups(df, peptide_col, reporter_cols):
    """
    Yield non-redundant measurement groups from accession-expanded peptide rows.

    Rows are grouped by modified peptide and the complete raw reporter profile.
    When PEAKS measurement provenance is available (Source File, Scan, #Feature),
    distinct provenance records remain distinct even when peptide sequence and
    reporter profile happen to coincide.

    This helper does not decide whether a row contains a valid N-glycosite. It is
    used in two separate contexts:
      1. full enriched-peptide collapse for QC only;
      2. collapse *after* N(+0.98)/FASTA/N-X-S/T validation for site analysis.
    """
    for modified_peptide, peptide_group in df.groupby(peptide_col, dropna=False, sort=False):
        profile_groups = peptide_group.groupby(reporter_cols, dropna=False, sort=False)
        for profile_values, profile_group in profile_groups:
            if not isinstance(profile_values, tuple):
                profile_values = (profile_values,)

            provenance_cols = [
                c for c in ["Source File", "Scan", "#Feature"] if c in profile_group.columns
            ]
            if provenance_cols:
                evidence_subgroups = profile_group.groupby(
                    provenance_cols, dropna=False, sort=False
                )
            else:
                evidence_subgroups = [(None, profile_group)]

            for _, evidence_group in evidence_subgroups:
                yield str(modified_peptide), profile_values, evidence_group


def resolve_candidate_pqe_reference(candidate_accessions, accession_to_pqes, pqe_to_group):
    """
    Resolve candidate biological accessions to protein-table PQEs.

    A canonical reference exists only when every candidate accession is present
    in the protein quantification table and the union of their PQE assignments
    contains exactly one PQE.
    """
    candidate_accessions = sorted(set(str(x) for x in candidate_accessions if str(x)))
    candidate_pqes = set()
    missing_accessions = []

    for accession in candidate_accessions:
        pqes = accession_to_pqes.get(accession, set())
        if not pqes:
            missing_accessions.append(accession)
            continue
        candidate_pqes.update(pqes)

    candidate_pqes = sorted(candidate_pqes)
    candidate_groups = sorted(
        set(str(pqe_to_group[pqe]) for pqe in candidate_pqes if pqe in pqe_to_group)
    )

    if missing_accessions:
        status = "missing_all_pqe_references" if not candidate_pqes else "incomplete_missing_pqe_reference"
        canonical_pqe = ""
    elif len(candidate_pqes) == 1:
        status = "unique_pqe"
        canonical_pqe = candidate_pqes[0]
    elif len(candidate_pqes) > 1:
        status = "ambiguous_multiple_pqes"
        canonical_pqe = ""
    else:
        status = "missing_all_pqe_references"
        canonical_pqe = ""

    return {
        "protein_reference_status": status,
        "canonical_pqe_id": canonical_pqe,
        "candidate_pqes": ";".join(candidate_pqes),
        "candidate_pqe_count": len(candidate_pqes),
        "candidate_protein_groups": ";".join(candidate_groups),
        "candidate_protein_group_count": len(candidate_groups),
        "unmatched_protein_reference_accessions": ";".join(sorted(missing_accessions)),
    }


def find_all_occurrences(sequence, peptide):
    """Return every start index where peptide occurs in sequence."""
    starts = []
    start = 0
    while True:
        idx = sequence.find(peptide, start)
        if idx < 0:
            break
        starts.append(idx)
        start = idx + 1
    return starts


def parse_site_label(label):
    """Parse a canonical site label such as 'P36507:N123'."""
    accession, site_text = str(label).rsplit(":N", 1)
    return accession, int(site_text)


def build_site_motif(prot_dict, site_label, half_len):
    accession, site_pos = parse_site_label(site_label)
    sequence = prot_dict.get(accession, "")
    center = site_pos - 1
    chars = []
    for idx in range(center - half_len, center + half_len + 1):
        chars.append(sequence[idx] if 0 <= idx < len(sequence) else "-")
    return "".join(chars)


def classify_raw_site_mapping(valid_occurrence_site_sets):
    """
    Classify one accession-expanded peptide row after FASTA/sequon validation.

    A row is an explicit multi-site peptide only when exactly one peptide occurrence
    in that accession yields two or more validated N(+0.98) sites. Multiple valid
    peptide occurrences are treated as mapping ambiguity even if the modified peptide
    itself contains more than one modified N.
    """
    valid_sets = [
        sorted(set(site_labels))
        for site_labels in valid_occurrence_site_sets
        if site_labels
    ]
    if len(valid_sets) != 1:
        return "ambiguous_candidate_sites"
    if len(valid_sets[0]) == 1:
        return "unique"
    return "multi_site_same_peptide"


def classify_collapsed_site_evidence(evidence_group, candidate_sites, candidate_accessions):
    """
    Classify a non-redundant N-glycopeptide quantitative evidence unit.

    `multi_site_same_peptide` is reserved for a quantitatively non-redundant
    measurement whose valid candidates come from one accession and whose source
    row(s) all show one unique peptide occurrence containing multiple explicit
    validated N(+0.98) sites. If an explicit multi-site peptide is also compatible
    with multiple accessions/occurrences, retain that fact as
    `multi_site_with_candidate_ambiguity`.
    """
    candidate_sites = sorted(set(str(x) for x in candidate_sites if str(x)))
    candidate_accessions = sorted(set(str(x) for x in candidate_accessions if str(x)))
    if len(candidate_sites) == 1:
        return "unique"

    row_statuses = set(
        str(x) for x in evidence_group["_row_mapping_status"].dropna().astype(str) if str(x)
    )
    has_explicit_multisite = "multi_site_same_peptide" in row_statuses
    has_mapping_ambiguity = "ambiguous_candidate_sites" in row_statuses

    if (
        len(candidate_accessions) == 1
        and row_statuses == {"multi_site_same_peptide"}
    ):
        return "multi_site_same_peptide"

    if has_explicit_multisite:
        return "multi_site_with_candidate_ambiguity"

    if has_mapping_ambiguity or len(candidate_sites) > 1:
        return "ambiguous_candidate_sites"

    return "unique"


def classify_site_group_mapping_status(site_labels, supporting_statuses):
    """Summarize peptide-evidence mapping semantics at Site-Group level."""
    site_labels = [str(x) for x in site_labels if str(x)]
    statuses = set(str(x) for x in supporting_statuses if str(x))
    if len(site_labels) == 1:
        return "unique"
    if statuses == {"multi_site_same_peptide"}:
        return "multi_site_same_peptide"
    if statuses & {"multi_site_same_peptide", "multi_site_with_candidate_ambiguity"}:
        return "multi_site_with_candidate_ambiguity"
    return "ambiguous_candidate_sites"


def parse_peptide(peptide):
    """
    Strip modification annotations and return zero-based N positions carrying +0.98-like mass shifts.

    Malformed unmatched parentheses raise a clear error instead of risking a non-advancing loop.
    """
    peptide = str(peptide)
    n_positions = []
    bare_seq = ""
    i = 0
    while i < len(peptide):
        if peptide[i] == "N":
            mods = []
            j = i + 1
            while j < len(peptide) and peptide[j] == "(":
                k = peptide.find(")", j)
                if k == -1:
                    raise ValueError(f"Malformed peptide modification annotation: {peptide}")
                mods.append(peptide[j + 1:k])
                j = k + 1
            if contains_target_mass_shift(mods, target=0.98, tolerance=0.01):
                n_positions.append(len(bare_seq))
            bare_seq += "N"
            i = j
        elif peptide[i] == "(":
            k = peptide.find(")", i)
            if k == -1:
                raise ValueError(f"Malformed peptide modification annotation: {peptide}")
            i = k + 1
        else:
            bare_seq += peptide[i]
            i += 1
    return bare_seq, n_positions

def check_limma_runtime():
    """Check R and an actual moderated fit before processing large CSV/FASTA files."""
    rscript = os.environ.get("RSCRIPT") or "Rscript"
    if os.path.dirname(rscript):
        rscript = os.path.abspath(os.path.expanduser(rscript))
    code = """
suppressPackageStartupMessages(library(limma))
d <- matrix(c(1,2,3, 1,2,4, 4,1,3, 1,3,4), ncol=3, byrow=TRUE)
fit <- eBayes(lmFit(d, matrix(1, nrow=3, ncol=1)))
stopifnot(all(is.finite(fit$t)), all(fit$df.total > 0))
cat(as.character(getRversion()), as.character(packageVersion("limma")), sep="|")
"""
    try:
        probe = subprocess.run([rscript, "--vanilla", "-e", code], check=True,
                               capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(
            "Cannot start Rscript. Install R and set RSCRIPT to the full Rscript executable path "
            "or add its directory to PATH. Restart the IDE or platform."
        ) from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace").strip()[-400:]
        raise RuntimeError(
            "Rscript started but the limma check failed. In the same R installation run "
            "BiocManager::install('limma'). R message: " + detail
        ) from exc
    versions = probe.stdout.decode("utf-8", errors="replace").strip().split("|")
    if len(versions) != 2:
        raise RuntimeError("Could not determine the R and limma versions. Check RSCRIPT.")
    return {"r_version": versions[0], "limma_version": versions[1]}


def fit_site_groups_limma(frame):
    """One row per jointly CV-qualified Site Group, including all directions."""
    cols = [f"Rm_sg{i}_norm" for i in range(1, 4)] + [
        f"Rm_pqe{i}_norm_ref" for i in range(1, 4)
    ]
    ids = frame["site_group_id"]
    if ids.isna().any() or ids.astype(str).duplicated().any() or frame.empty:
        raise ValueError("G2 limma requires a nonempty set of unique Site Group IDs.")
    matrix = frame[cols].to_numpy(dtype=float)
    if not np.isfinite(matrix).all():
        raise ValueError("G2 limma requires three finite normalized SG/PQE pairs per Site Group.")

    # Explicit levels fix the sign of the SG minus matched PQE contrast.
    # Use the upper tail of the signed moderated t, including negative effects.
    r_code = """
if (!requireNamespace("limma", quietly = TRUE))
    stop("Install limma in this R installation with BiocManager::install('limma').")
suppressPackageStartupMessages(library(limma))
x <- read.csv("normalized_rm.csv", check.names=FALSE,
              colClasses=c("character", rep("numeric", 6L)))
y <- as.matrix(x[-1L])
rownames(y) <- x[[1L]]
kind <- factor(rep(c("SG", "PQE"), each=3L), levels=c("SG", "PQE"))
block <- factor(rep(1:3, times=2L))
design <- model.matrix(~ 0 + kind + block)
contrast <- makeContrasts(SG_minus_PQE=kindSG-kindPQE, levels=design)
fit <- contrasts.fit(lmFit(y, design), contrast)
fit <- eBayes(fit, trend=FALSE, robust=FALSE)
t_mod <- fit$t[,1L]
p_right <- pt(t_mod, df=fit$df.total, lower.tail=FALSE)
out <- data.frame(site_group_id=rownames(y),
                  limma_coefficient=fit$coefficients[,1L],
                  limma_moderated_t=t_mod, limma_df_total=fit$df.total,
                  p_value=p_right)
write.csv(out, "estimates.csv", row.names=FALSE)
writeLines(c(as.character(getRversion()), as.character(packageVersion("limma"))),
           "versions.txt")
"""
    rscript = os.environ.get("RSCRIPT") or "Rscript"
    if os.path.dirname(rscript):
        rscript = os.path.abspath(os.path.expanduser(rscript))
    with tempfile.TemporaryDirectory(prefix="g2_limma_") as directory:
        temp_dir = Path(directory)
        frame[["site_group_id", *cols]].to_csv(temp_dir / "normalized_rm.csv", index=False)
        (temp_dir / "fit_limma.R").write_text(r_code, encoding="utf-8")
        try:
            subprocess.run([rscript, "--vanilla", "fit_limma.R"], cwd=temp_dir, check=True)
        except FileNotFoundError as exc:
            raise RuntimeError("Rscript was not found. Add it to PATH or set RSCRIPT to its full path.") from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError("G2 limma fit failed. Check the R error above and verify the limma installation.") from exc
        estimates = pd.read_csv(temp_dir / "estimates.csv", dtype={"site_group_id": str},
                                float_precision="round_trip").set_index("site_group_id", verify_integrity=True)
        r_version, limma_version = (temp_dir / "versions.txt").read_text(encoding="utf-8").splitlines()
    if set(estimates.index) != set(ids.astype(str)):
        raise ValueError("limma Site Group IDs do not match the G2 input.")
    estimates = estimates.reindex(ids.astype(str)).reset_index(drop=True)
    if (not np.isfinite(estimates.to_numpy(dtype=float)).all()
            or not estimates["p_value"].between(0, 1).all()
            or (estimates["limma_df_total"] <= 0).any()):
        raise ValueError("Invalid limma output. Check the three pairs and residual variation.")
    if not np.allclose(estimates["limma_coefficient"], frame["ΔRm"], rtol=1e-9, atol=1e-12):
        raise ValueError("SG minus PQE contrast does not match the paired mean DeltaRm.")
    return estimates, r_version, limma_version


def assess_distribution_normality(values, alpha=0.05):
    """Assess normality with a sample-size-adaptive strategy."""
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
        if (not np.isfinite(std_val)) or (std_val <= 0):
            return False, f"Kolmogorov-Smirnov skipped (std={std_val:.4g}), treated as NOT normal", "ks_invalid_std", n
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


# 9) Function to convert p-values to significance stars
def pval_to_stars(p):
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


# ------------------------------
# 1. TMT Protein Quantification QC
# ------------------------------
if __name__ == "__main__":
    print("Checking Rscript and Bioconductor limma...", check_limma_runtime())

stage("Stage 1/10 - Protein quantitative evidence / PQE QC")
file = os.path.abspath(normalize_path(input("Please provide path of TMT quantification protein CSV file: ").strip()))
if not os.path.exists(file):
    raise FileNotFoundError(file)

work_dir = os.path.dirname(file)
os.chdir(work_dir)
output_root, tables_dir, figures_dir, metadata_dir, intermediate_dir = build_output_dirs(work_dir)

df_raw = pd.read_csv(file)
protein_group_col = resolve_column(df_raw, PROTEIN_GROUP_CANDIDATES, "Protein Group")
accession_col = resolve_column(df_raw, ACCESSION_CANDIDATES, "protein Accession")

df_raw = df_raw.copy()
df_raw["protein_group_id"] = df_raw[protein_group_col].apply(canonical_group_id)
df_raw["uniprot_id"] = df_raw[accession_col].apply(canonical_protein_id)
if (df_raw["protein_group_id"] == "").any():
    raise ValueError("Empty Protein Group identifiers detected in protein CSV.")
if (df_raw["uniprot_id"] == "").any():
    raise ValueError("Empty/invalid Accession identifiers detected in protein CSV.")

sample_order, protein_sample_channel_map = detect_sample_channel_map(df_raw)
if not sample_order:
    raise ValueError(
        "Could not detect PEAKS Sample N reporter columns in the protein CSV. "
        "For deterministic G2 analysis, columns must explicitly encode Sample N and TMT 126-131; "
        "positional fallback grouping has been removed."
    )

sample_names = [
    input(f"Please enter name for Sample {s} (use 'control' for control group): ").strip()
    for s in sample_order
]
if any(not name for name in sample_names):
    raise ValueError("Sample names cannot be empty.")

df_raw, sample_block_cols, sample_channel_cols, protein_col_map = rename_sample_channels(
    df_raw, sample_order, protein_sample_channel_map, sample_names
)
all_reporter_cols = [c for cols in sample_block_cols.values() for c in cols]
df_raw = ensure_numeric_columns(df_raw, all_reporter_cols, "protein reporter intensity")

# Build non-redundant Protein Quantitative Entities (PQEs) before normalization.
# Protein Group remains an inference/grouping context; distinct quantitative
# profiles inside one Protein Group are never forced into one reference.
pqe_df_all, protein_pqe_member_map = build_protein_quantitative_entities(
    df_raw,
    group_col="protein_group_id",
    accession_col=accession_col,
    reporter_cols=all_reporter_cols,
)
if pqe_df_all.empty:
    raise ValueError("No Protein Quantitative Entities could be constructed from protein CSV.")

protein_pqe_member_map.to_csv(
    os.path.join(tables_dir, "00_protein_quantitative_entity_member_map.csv"), index=False
)

protein_group_pqe_summary = (
    protein_pqe_member_map.groupby("protein_group_id")
    .agg(
        member_accession_count=("uniprot_id", "nunique"),
        protein_quantitative_entity_count=("protein_quantitative_entity_id", "nunique"),
    )
    .reset_index()
)
protein_group_pqe_summary.to_csv(
    os.path.join(tables_dir, "00b_protein_group_pqe_summary.csv"), index=False
)

# The optional unique-peptide threshold is evaluated on source accession rows.
# A PQE is retained when at least one member row passes; all compatible member
# accessions remain annotations of that retained quantitative entity.
unique_col_candidates = ["#Unique", "#Unique Peptides", "Unique"]
# PEAKS versions export both '#Unique' and '# Unique'. Normalize only
# header lookup keys; retain the original column name and data values.
unique_header_lookup = {
    re.sub(r"\s+", "", str(c)).casefold(): c for c in df_raw.columns
}
unique_col = next(
    (unique_header_lookup[re.sub(r"\s+", "", candidate).casefold()]
     for candidate in unique_col_candidates
     if re.sub(r"\s+", "", candidate).casefold() in unique_header_lookup),
    None,
)
min_unique_peptides = None
if unique_col:
    print(f"Unique peptide count column detected: {unique_col!r}")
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
    print("No unique peptide column detected; unique-peptide filtering skipped.")

eligible_source_indices = set(df_raw.index[unique_pass].astype(int))
eligible_pqe_ids = set(
    protein_pqe_member_map.loc[
        protein_pqe_member_map["source_row_index"].isin(eligible_source_indices),
        "protein_quantitative_entity_id",
    ].astype(str)
)

df = pqe_df_all.loc[
    pqe_df_all["protein_quantitative_entity_id"].astype(str).isin(eligible_pqe_ids)
].copy()
if df.empty:
    raise ValueError("No Protein Quantitative Entities remain after the unique-peptide filter.")

print(f"Raw PEAKS protein rows: {len(df_raw)}")
print(f"Unique PEAKS Protein Groups represented: {df_raw['protein_group_id'].nunique()}")
print(f"Protein Quantitative Entities before unique-peptide filtering: {len(pqe_df_all)}")
print(f"Protein Quantitative Entities after unique-peptide filtering: {len(df)}")
print(f"Unique member UniProt accessions: {protein_pqe_member_map['uniprot_id'].nunique()}")
print(
    "Protein Groups containing >1 distinct quantitative profile: "
    f"{int((protein_group_pqe_summary['protein_quantitative_entity_count'] > 1).sum())}"
)

# Quantified overview uses PQE counts, not accession-row or Protein-Group counts.
quantified_any = reporter_quantified_mask(df, all_reporter_cols).any(axis=1)
print(f"PQEs quantified in any reporter channel: {int(quantified_any.sum())}")

per_sample_sets = {}
for sample in sample_names:
    cols = sample_block_cols[sample]
    sample_quantified_any = reporter_quantified_mask(df, cols).any(axis=1)
    per_sample_sets[sample] = set(
        df.loc[sample_quantified_any, "protein_quantitative_entity_id"].astype(str)
    )

num_samples = len(sample_names)
if num_samples > 1:
    if num_samples <= 3:
        plt.figure(figsize=(6, 6))
        if num_samples == 2:
            venn2([per_sample_sets[s] for s in sample_names], set_labels=sample_names)
        else:
            venn3([per_sample_sets[s] for s in sample_names], set_labels=sample_names)
        plt.title("Quantified Protein Quantitative Entities (PQEs)")
        plt.savefig(os.path.join(figures_dir, "01_pqe_quantification_overlap.tiff"), dpi=300)
        plt.close()
    else:
        if from_contents is None or UpSet is None:
            raise ImportError(
                "upsetplot is required when more than three samples are present. "
                "Install it with: pip install upsetplot"
            )
        upset_data = from_contents(per_sample_sets)
        plt.figure(figsize=(8, 6))
        UpSet(upset_data, show_counts=True).plot()
        plt.savefig(os.path.join(figures_dir, "01_pqe_quantification_overlap_upset.tiff"), dpi=300)
        plt.close()

strict_mask = pd.Series(True, index=df.index, dtype=bool)
for sample in sample_names:
    sample_complete = reporter_quantified_mask(df, sample_block_cols[sample]).all(axis=1)
    strict_mask &= sample_complete

df_strict = df.loc[strict_mask].copy()

for sample in sample_names:
    sample_complete = reporter_quantified_mask(df, sample_block_cols[sample]).all(axis=1)
    n_complete = int(sample_complete.sum())
    print(f"Sample {sample}: {n_complete} PQEs fully quantified in all six channels")

control_sample = next(
    (s for s in sample_names if "control" in s.lower()),
    sample_names[0],
)
control_cols = sample_block_cols[control_sample]
control_complete_mask = reporter_quantified_mask(df, control_cols).all(axis=1)
df_control_complete = df.loc[control_complete_mask].copy()

df_control_complete.to_csv(
    os.path.join(tables_dir, "01_control_pqes_complete_quantification.csv"), index=False
)
df_strict.to_csv(
    os.path.join(tables_dir, "02_all_samples_pqes_complete_quantification.csv"), index=False
)
print("TMT Protein Quantitative Entity QC completed.")

# ------------------------------
# 2. Rm calculation & normalization of control PQEs
# ------------------------------
stage("Stage 2/10 - PQE Rm calculation and replicate-median normalization")
print("TMT pairing (high/low): rep1=129/126; rep2=130/127; rep3=131/128")
ctrl_channel_cols = sample_channel_cols[control_sample]
ch126 = ctrl_channel_cols[126]
ch127 = ctrl_channel_cols[127]
ch128 = ctrl_channel_cols[128]
ch129 = ctrl_channel_cols[129]
ch130 = ctrl_channel_cols[130]
ch131 = ctrl_channel_cols[131]

df_control_complete["Rm1"] = df_control_complete[ch129] / df_control_complete[ch126]
df_control_complete["Rm2"] = df_control_complete[ch130] / df_control_complete[ch127]
df_control_complete["Rm3"] = df_control_complete[ch131] / df_control_complete[ch128]

# Each unique complete control PQE contributes one vote to the replicate median.
medians, rm_reference_median, CF = compute_replicate_median_normalization(
    df_control_complete, ["Rm1", "Rm2", "Rm3"]
)
for col in ["Rm1", "Rm2", "Rm3"]:
    df_control_complete[f"{col}_normalized"] = df_control_complete[col] * CF[col]

cf_df = pd.DataFrame({
    "Replicate": ["Rm1", "Rm2", "Rm3"],
    "Raw_Rm_Median": medians.values,
    "Reference_Rm_Median": [rm_reference_median] * 3,
    "Correction_Factor": CF.values,
    "Protein_Quantitative_Unit": ["Protein Quantitative Entity (PQE)"] * 3,
})
cf_df.to_csv(os.path.join(tables_dir, "03_rm_normalization_factors.csv"), index=False)
export_csv(
    df_control_complete,
    os.path.join(tables_dir, "04_control_pqes_with_rm.csv"),
    PROTEIN_EXPORT_RENAME,
)
print("Rm normalization completed using unique complete control PQEs.")

# ------------------------------
# 3. N-glycopeptide analysis
# ------------------------------
stage("Stage 3/10 - N-glycopeptide evidence collapse and sequence/site mapping")
peptide_csv_file = normalize_path(input("Enter path of TMT quantification peptide CSV file: ").strip())
fasta_file = normalize_path(input("Enter path to UniProt fasta file: ").strip())
if not os.path.exists(peptide_csv_file):
    raise FileNotFoundError(peptide_csv_file)
if not os.path.exists(fasta_file):
    raise FileNotFoundError(fasta_file)

fasta_csv_file = os.path.join(intermediate_dir, "uniprot_fasta_parsed.csv")
with open(fasta_file, "r", encoding="utf-8") as f, open(fasta_csv_file, "w", newline="", encoding="utf-8") as csvfile:
    import csv
    writer = csv.writer(csvfile)
    writer.writerow(["Accession", "Protein Name", "Sequence"])
    accession = ""
    protein_name = ""
    seq_lines = []
    for line in f:
        line = line.strip()
        if line.startswith(">"):
            if accession:
                writer.writerow([accession, protein_name, "".join(seq_lines)])
            header = line[1:].strip()
            token = header.split()[0] if header else ""
            accession = canonical_protein_id(token) if token else ""
            parts = [p.strip() for p in token.split("|")] if "|" in token else []
            if len(parts) >= 3:
                protein_name = parts[2]
            else:
                tokens = header.split()
                protein_name = " ".join(tokens[1:]).strip() if len(tokens) > 1 else ""
            seq_lines = []
        else:
            seq_lines.append(line)
    if accession:
        writer.writerow([accession, protein_name, "".join(seq_lines)])
print(f"Fasta converted to CSV: {fasta_csv_file}")

pep_df = pd.read_csv(peptide_csv_file)
prot_df = pd.read_csv(fasta_csv_file)
pep_accession_col = resolve_column(pep_df, ACCESSION_CANDIDATES, "peptide Accession")
pep_peptide_col = resolve_column(pep_df, PEPTIDE_CANDIDATES, "peptide sequence")
pep_group_col = resolve_column(pep_df, PROTEIN_GROUP_CANDIDATES, "peptide Protein Group", required=False)
pep_df = pep_df.copy()
pep_df["uniprot_id"] = pep_df[pep_accession_col].apply(canonical_protein_id)
if (pep_df["uniprot_id"] == "").any():
    raise ValueError("Empty/invalid Accession identifiers detected in peptide CSV.")

# Peptide-table Protein Group identifiers are retained only as source provenance.
# They are NOT assumed to match Protein Group identifiers in the protein CSV.
if pep_group_col is not None:
    pep_df["peptide_source_protein_group_id"] = pep_df[pep_group_col].apply(canonical_group_id)
    empty_group_mask = pep_df["peptide_source_protein_group_id"].eq("")
    if empty_group_mask.any():
        n_empty = int(empty_group_mask.sum())
        raise ValueError(
            f"Empty Protein Group identifiers detected in peptide CSV ({n_empty} row(s)). "
            "When present, the peptide Protein Group column is retained as provenance and must be complete."
        )
else:
    pep_df["peptide_source_protein_group_id"] = ""

pep_sample_order, peptide_sample_channel_map = detect_sample_channel_map(pep_df)
if not pep_sample_order:
    raise ValueError(
        "Could not detect Sample N / TMT126-131 reporter columns in peptide CSV. "
        "Expected explicit PEAKS-style sample/channel names."
    )
peptide_sample_names = [
    input(f"Enter new name for Sample {sn} in peptide table: ").strip()
    for sn in pep_sample_order
]
if any(not name for name in peptide_sample_names):
    raise ValueError("Peptide sample names cannot be empty.")
pep_df, peptide_sample_block_cols, peptide_sample_channel_cols, peptide_col_map = rename_sample_channels(
    pep_df, pep_sample_order, peptide_sample_channel_map, peptide_sample_names
)
renamed_intensity_cols = [c for cols in peptide_sample_block_cols.values() for c in cols]
pep_df = ensure_numeric_columns(pep_df, renamed_intensity_cols, "peptide reporter intensity")
prot_dict = dict(zip(prot_df["Accession"].astype(str), prot_df["Sequence"].astype(str)))

# Protein-table accession -> PQE linkage. An accession can in principle map to
# more than one PQE; downstream reference resolution therefore uses sets.
accession_to_pqes = (
    protein_pqe_member_map.groupby("uniprot_id")["protein_quantitative_entity_id"]
    .apply(lambda s: set(str(x) for x in s))
    .to_dict()
)
pqe_to_group = (
    pqe_df_all.set_index("protein_quantitative_entity_id")["protein_group_id"]
    .astype(str)
    .to_dict()
)

# -------------------------------------------------------------------------
# Stage 3A - All-peptide non-redundant quantitative evidence (QC only)
# -------------------------------------------------------------------------
# The enriched peptide export contains many peptides that are not target
# N-glycosite evidence. We still collapse the complete table once for QC and for
# the denominator of the N-glycopeptide intensity-composition plot, but this
# population is NOT used to define Site Groups or protein-reference eligibility.
all_peptide_evidence_rows = []
all_evidence_counter = 1
for modified_peptide, profile_values, evidence_group in iter_peptide_quantitative_measurement_groups(
    pep_df,
    pep_peptide_col,
    renamed_intensity_cols,
):
    candidate_accessions = sorted(
        set(str(x) for x in evidence_group["uniprot_id"] if str(x))
    )
    source_groups = sorted(
        set(
            str(x)
            for x in evidence_group["peptide_source_protein_group_id"]
            if str(x)
        )
    )

    evidence_row = {
        "all_peptide_evidence_id": f"APE{all_evidence_counter:06d}",
        "modified_peptide": modified_peptide,
        "candidate_accessions": ";".join(candidate_accessions),
        "candidate_accession_count": len(candidate_accessions),
        "peptide_source_protein_groups": ";".join(source_groups),
        "peptide_source_protein_group_count": len(source_groups),
    }
    if "Source File" in evidence_group.columns:
        evidence_row["source_files"] = ";".join(
            sorted(set(evidence_group["Source File"].astype(str)))
        )
    if "Scan" in evidence_group.columns:
        evidence_row["scans"] = ";".join(
            sorted(set(evidence_group["Scan"].astype(str)))
        )
    if "#Feature" in evidence_group.columns:
        evidence_row["feature_ids"] = ";".join(
            sorted(set(evidence_group["#Feature"].astype(str)))
        )

    for col, value in zip(renamed_intensity_cols, profile_values):
        evidence_row[col] = value
    if "AScore" in evidence_group.columns:
        ascore_values = pd.to_numeric(evidence_group["AScore"], errors="coerce")
        evidence_row["AScore"] = (
            float(ascore_values.max()) if ascore_values.notna().any() else np.nan
        )

    all_peptide_evidence_rows.append(evidence_row)
    all_evidence_counter += 1

all_peptide_evidence_df = pd.DataFrame(all_peptide_evidence_rows)
if all_peptide_evidence_df.empty:
    raise ValueError("No peptide quantitative evidence could be constructed from peptide CSV.")

all_peptide_evidence_df.to_csv(
    os.path.join(intermediate_dir, "all_peptide_quantitative_evidence_qc.csv"),
    index=False,
)

# -------------------------------------------------------------------------
# Stage 3B - SITE-FIRST N-glycosite row identification and FASTA validation
# -------------------------------------------------------------------------
# Biological site validity is established before quantitative evidence collapse.
# Each accession-expanded raw row is independently checked for:
#   1. N carrying a +0.98-like modification;
#   2. peptide occurrence in that accession's FASTA sequence;
#   3. canonical N-X-S/T, X != P, at the mapped modified N.
# Only valid accession:site mapping rows proceed to G2 site-evidence collapse.
site_mapping_rows = []
n_plus_098_candidate_rows = 0

for source_row_index, row in pep_df.iterrows():
    peptide = str(row[pep_peptide_col])
    stripped_seq, n_pos_list = parse_peptide(peptide)
    if not n_pos_list:
        continue

    n_plus_098_candidate_rows += 1
    uni_id = str(row["uniprot_id"])
    prot_seq = prot_dict.get(uni_id)
    if not prot_seq:
        continue

    candidate_sites_for_row = set()
    valid_occurrence_site_sets = []
    starts = find_all_occurrences(prot_seq, stripped_seq)
    for start_idx in starts:
        occurrence_sites = set()
        for n_pos in n_pos_list:
            prot_n_pos = start_idx + n_pos
            if prot_n_pos + 2 >= len(prot_seq):
                continue
            x_residue = prot_seq[prot_n_pos + 1]
            st_residue = prot_seq[prot_n_pos + 2]
            if x_residue != "P" and st_residue in {"S", "T"}:
                site_label = f"{uni_id}:N{prot_n_pos + 1}"
                occurrence_sites.add(site_label)
                candidate_sites_for_row.add(site_label)
        if occurrence_sites:
            valid_occurrence_site_sets.append(sorted(occurrence_sites))

    if not candidate_sites_for_row:
        continue

    row_mapping_status = classify_raw_site_mapping(valid_occurrence_site_sets)

    mapped_row = row.copy()
    mapped_row["_source_row_index"] = int(source_row_index)
    mapped_row["_modified_peptide"] = peptide
    mapped_row["_stripped_sequence"] = stripped_seq
    mapped_row["_modified_n_positions_in_peptide"] = ";".join(
        str(x + 1) for x in n_pos_list
    )
    mapped_row["_candidate_sites_for_row"] = ";".join(
        sorted(candidate_sites_for_row)
    )
    mapped_row["_valid_peptide_occurrence_count"] = int(len(valid_occurrence_site_sets))
    mapped_row["_valid_site_count_for_row"] = int(len(candidate_sites_for_row))
    mapped_row["_row_mapping_status"] = row_mapping_status
    site_mapping_rows.append(mapped_row)

valid_site_mapping_df = pd.DataFrame(site_mapping_rows)
if valid_site_mapping_df.empty:
    raise ValueError(
        "No accession-level N-glycosite mapping rows remained after +0.98 parsing, "
        "FASTA mapping, and N-X-S/T validation."
    )

valid_site_mapping_df.to_csv(
    os.path.join(intermediate_dir, "valid_n_glycosite_accession_mapping_rows.csv"),
    index=False,
)

# -------------------------------------------------------------------------
# Stage 3C - Collapse only VALID site-mapping rows into non-redundant evidence
# -------------------------------------------------------------------------
# Accession-expanded rows are collapsed only after site validity has been
# established. Quantitative weight remains one per underlying measurement, while
# all valid accession:site candidates supported by that measurement are retained.
nglyco_evidence_rows = []
evidence_counter = 1

for modified_peptide, profile_values, evidence_group in iter_peptide_quantitative_measurement_groups(
    valid_site_mapping_df,
    pep_peptide_col,
    renamed_intensity_cols,
):
    candidate_site_assignments = sorted(
        set(
            site_label
            for value in evidence_group["_candidate_sites_for_row"].astype(str)
            for site_label in value.split(";")
            if site_label
        )
    )
    if not candidate_site_assignments:
        continue

    valid_accessions = sorted(
        set(parse_site_label(site_label)[0] for site_label in candidate_site_assignments)
    )
    source_groups = sorted(
        set(
            str(x)
            for x in evidence_group["peptide_source_protein_group_id"]
            if str(x)
        )
    )
    reference_info = resolve_candidate_pqe_reference(
        valid_accessions,
        accession_to_pqes=accession_to_pqes,
        pqe_to_group=pqe_to_group,
    )

    stripped_sequences = sorted(
        set(str(x) for x in evidence_group["_stripped_sequence"] if str(x))
    )
    if len(stripped_sequences) != 1:
        raise ValueError(
            "One quantitative N-glycopeptide measurement unexpectedly contains "
            f"multiple stripped sequences: {stripped_sequences}"
        )
    modified_n_positions = sorted(
        set(
            token
            for value in evidence_group["_modified_n_positions_in_peptide"].astype(str)
            for token in value.split(";")
            if token
        ),
        key=lambda x: int(x),
    )

    out_row = {
        "peptide_evidence_id": f"PE{evidence_counter:06d}",
        "candidate_accessions": ";".join(valid_accessions),
        "candidate_accession_count": len(valid_accessions),
        "candidate_sites": ";".join(candidate_site_assignments),
        "candidate_site_count": len(candidate_site_assignments),
        "mapping_status": classify_collapsed_site_evidence(
            evidence_group,
            candidate_site_assignments,
            valid_accessions,
        ),
        "modified_peptide": modified_peptide,
        "stripped_sequence": stripped_sequences[0],
        "modified_n_positions_in_peptide": ";".join(modified_n_positions),
        "explicit_modified_n_count": len(modified_n_positions),
        "peptide_source_protein_groups": ";".join(source_groups),
        "peptide_source_protein_group_count": len(source_groups),
        "source_accession_row_count": int(len(evidence_group)),
        **reference_info,
    }

    if "Source File" in evidence_group.columns:
        out_row["source_files"] = ";".join(
            sorted(set(evidence_group["Source File"].astype(str)))
        )
    if "Scan" in evidence_group.columns:
        out_row["scans"] = ";".join(
            sorted(set(evidence_group["Scan"].astype(str)))
        )
    if "#Feature" in evidence_group.columns:
        out_row["feature_ids"] = ";".join(
            sorted(set(evidence_group["#Feature"].astype(str)))
        )

    for col, value in zip(renamed_intensity_cols, profile_values):
        out_row[col] = value
    if "AScore" in evidence_group.columns:
        ascore_values = pd.to_numeric(evidence_group["AScore"], errors="coerce")
        out_row["AScore"] = (
            float(ascore_values.max()) if ascore_values.notna().any() else np.nan
        )

    nglyco_evidence_rows.append(out_row)
    evidence_counter += 1

results_df = pd.DataFrame(nglyco_evidence_rows)
if results_df.empty:
    raise ValueError(
        "No non-redundant N-glycopeptide evidence remained after site-first mapping "
        "and quantitative-evidence collapse."
    )

output_csv_file = os.path.join(tables_dir, "05_n_glycopeptide_evidence_with_intensity.csv")
results_df.to_csv(output_csv_file, index=False)
print(f"N-glycopeptide evidence table saved: {output_csv_file}")
print(f"Raw enriched peptide rows: {len(pep_df)}")
print(
    "All-peptide non-redundant quantitative evidence units (QC only): "
    f"{len(all_peptide_evidence_df)}"
)
print(f"N(+0.98) candidate accession rows: {n_plus_098_candidate_rows}")
print(f"Valid N-glycosite accession-mapping rows: {len(valid_site_mapping_df)}")
print(f"Non-redundant valid N-glycopeptide evidence units: {len(results_df)}")
for status, count in results_df["protein_reference_status"].value_counts(dropna=False).items():
    print(f"Protein-reference status [{status}]: {count}")

# Intensity composition deliberately combines two populations:
# - numerator: non-redundant VALID N-glycopeptide evidence;
# - denominator: non-redundant ALL-peptide quantitative evidence from the enriched
#   peptide table (QC only, not the G2 site-analysis population).
glyco_intensity = results_df[renamed_intensity_cols].sum().values
total_intensity = all_peptide_evidence_df[renamed_intensity_cols].sum().values
non_glyco_intensity = np.maximum(total_intensity - glyco_intensity, 0)
ratios = np.divide(
    glyco_intensity,
    total_intensity,
    out=np.zeros_like(glyco_intensity, dtype=float),
    where=total_intensity != 0,
)
fig, ax = plt.subplots(figsize=(10, 6))
x = np.arange(len(renamed_intensity_cols))
ax.bar(x, glyco_intensity, width=0.6, color="#E63946", label="Valid N-glycopeptide evidence")
ax.bar(x, non_glyco_intensity, bottom=glyco_intensity, width=0.6, color="#457B9D", label="Other peptide evidence")
for i, ratio in enumerate(ratios):
    ax.text(
        x[i],
        glyco_intensity[i] / 2 if glyco_intensity[i] else 0,
        f"{ratio:.2f}",
        ha="center",
        va="center",
        color="white",
        fontsize=10,
        fontweight="bold",
    )
ax.set_xticks(x)
ax.set_xticklabels(renamed_intensity_cols, rotation=45, ha="right")
ax.set_ylabel("Total Intensity")
ax.set_title("Intensity Composition of Valid N-glycopeptide Quantitative Evidence")
ax.legend()
plt.tight_layout()
fig.savefig(os.path.join(figures_dir, "02_n_glycopeptide_intensity_composition.tiff"), dpi=300, format="tiff")
plt.close(fig)

# ----------------------------
# 4. Site Groups
# ----------------------------
stage("Stage 4/10 - Site Group aggregation, PQE-reference resolution, and completeness QC")
motif_len = int(input("Enter total motif window length (odd number, e.g., 7, 9, 11): ").strip())
if motif_len <= 0 or motif_len % 2 == 0:
    raise ValueError("Motif window length must be a positive odd number.")
half_len = motif_len // 2

site_results = []
site_counter = 1
for candidate_sites, group in results_df.groupby("candidate_sites", dropna=False, sort=True):
    site_labels = [x for x in str(candidate_sites).split(";") if x]
    if not site_labels:
        continue

    candidate_accessions = sorted(set(parse_site_label(x)[0] for x in site_labels))
    motif_annotations = [
        f"{label}:{build_site_motif(prot_dict, label, half_len)}" for label in site_labels
    ]
    reference_info = resolve_candidate_pqe_reference(
        candidate_accessions,
        accession_to_pqes=accession_to_pqes,
        pqe_to_group=pqe_to_group,
    )
    source_groups = sorted(set(
        token
        for value in group["peptide_source_protein_groups"].astype(str)
        for token in value.split(";")
        if token
    ))

    supporting_mapping_statuses = sorted(set(group["mapping_status"].astype(str)))
    site_mapping_status = classify_site_group_mapping_status(
        site_labels,
        supporting_mapping_statuses,
    )

    site_row = {
        "site_group_id": f"SG{site_counter:06d}",
        "candidate_sites": ";".join(site_labels),
        "candidate_site_count": len(site_labels),
        "candidate_accessions": ";".join(candidate_accessions),
        "candidate_accession_count": len(candidate_accessions),
        "mapping_status": site_mapping_status,
        "supporting_mapping_statuses": ";".join(supporting_mapping_statuses),
        "candidate_motifs": ";".join(motif_annotations),
        "supporting_evidence_ids": ";".join(sorted(set(group["peptide_evidence_id"].astype(str)))),
        "supporting_evidence_count": int(group["peptide_evidence_id"].nunique()),
        "supporting_peptides": ";".join(sorted(set(group["modified_peptide"].astype(str)))),
        "peptide_source_protein_groups": ";".join(source_groups),
        **reference_info,
    }
    for col in renamed_intensity_cols:
        site_row[col] = group[col].sum()
    site_results.append(site_row)
    site_counter += 1

site_df = pd.DataFrame(site_results)
if site_df.empty:
    raise ValueError("No Site Groups were constructed.")
site_csv_file = os.path.join(tables_dir, "06_nglycosite_site_groups.csv")
site_df.to_csv(site_csv_file, index=False)
print(f"Site Group table saved: {site_csv_file}")
print(f"Site Groups: {len(site_df)}")
print(f"Candidate site annotations represented: {int(site_df['candidate_site_count'].sum())}")
print(f"Unique-site Site Groups: {int((site_df['mapping_status'] == 'unique').sum())}")
print(
    "Explicit multi-site same-peptide Site Groups: "
    f"{int((site_df['mapping_status'] == 'multi_site_same_peptide').sum())}"
)
print(
    "Mapping-ambiguous Site Groups: "
    f"{int(site_df['mapping_status'].isin(['ambiguous_candidate_sites', 'multi_site_with_candidate_ambiguity']).sum())}"
)
print(
    "Multi-site Site Groups with additional mapping ambiguity: "
    f"{int((site_df['mapping_status'] == 'multi_site_with_candidate_ambiguity').sum())}"
)
for status, count in site_df["protein_reference_status"].value_counts(dropna=False).items():
    print(f"Site Groups with protein-reference status [{status}]: {count}")

# QC plot: protein-reference resolution status across Site Groups.
status_counts = site_df["protein_reference_status"].value_counts()
plt.figure(figsize=(8, 5))
plt.barh(status_counts.index.astype(str), status_counts.values)
for idx, value in enumerate(status_counts.values):
    plt.text(value + max(status_counts.values) * 0.01, idx, str(int(value)), va="center")
plt.xlabel("Site Group count")
plt.ylabel("Protein reference status")
plt.title("Site Group protein-reference resolution")
plt.tight_layout()
plt.savefig(os.path.join(figures_dir, "03_site_group_protein_reference_status.tiff"), dpi=300, format="tiff")
plt.close()

chosen_group = input("Enter the peptide sample group to calculate DeltaRm (exact renamed sample name, e.g., 'N-Glyco'): ").strip()
if chosen_group not in peptide_sample_channel_cols:
    raise ValueError(
        f"Unknown peptide sample group '{chosen_group}'. Available groups: {list(peptide_sample_channel_cols)}"
    )

site_channel_map = peptide_sample_channel_cols[chosen_group]
ch126_site = site_channel_map[126]
ch127_site = site_channel_map[127]
ch128_site = site_channel_map[128]
ch129_site = site_channel_map[129]
ch130_site = site_channel_map[130]
ch131_site = site_channel_map[131]
site_cols_for_calc = [ch126_site, ch127_site, ch128_site, ch129_site, ch130_site, ch131_site]

complete_mask = reporter_quantified_mask(site_df, site_cols_for_calc).all(axis=1)
site_df_complete = site_df.loc[complete_mask].copy()
print(f"Fully quantified Site Groups: {len(site_df_complete)}")
site_complete_csv = os.path.join(tables_dir, "07_nglycosite_site_groups_complete_quantification.csv")
site_df_complete.to_csv(site_complete_csv, index=False)

# ----------------------------
# 5. Resolve Site Groups to fully quantified control PQEs
# ----------------------------
stage("Stage 5/10 - Resolve fully quantified Site Groups to unique complete control PQE references")
control_complete_pqes = set(df_control_complete["protein_quantitative_entity_id"].astype(str))
site_df_complete["delta_rm_eligible"] = (
    site_df_complete["protein_reference_status"].eq("unique_pqe")
    & site_df_complete["canonical_pqe_id"].astype(str).isin(control_complete_pqes)
)
site_df_complete["delta_rm_exclusion_reason"] = np.where(
    site_df_complete["protein_reference_status"].ne("unique_pqe"),
    site_df_complete["protein_reference_status"],
    np.where(
        ~site_df_complete["canonical_pqe_id"].astype(str).isin(control_complete_pqes),
        "unique_pqe_not_complete_in_control",
        "",
    ),
)
site_df_complete.to_csv(
    os.path.join(tables_dir, "07b_nglycosite_site_groups_reference_qc.csv"), index=False
)

site_df_filtered = site_df_complete.loc[site_df_complete["delta_rm_eligible"]].copy()
matched_pqes = set(site_df_filtered["canonical_pqe_id"].astype(str))
df_control_filtered = df_control_complete.loc[
    df_control_complete["protein_quantitative_entity_id"].astype(str).isin(matched_pqes)
].copy()

unique_structural_refs = set(
    site_df_complete.loc[
        site_df_complete["protein_reference_status"].eq("unique_pqe"),
        "canonical_pqe_id",
    ].astype(str)
)
plt.figure(figsize=(5, 5))
v = venn2(
    [control_complete_pqes, unique_structural_refs],
    set_labels=["Fully quantified control PQEs", "Unique PQE references for fully quantified Site Groups"],
    set_colors=("#8AB7C2", "#9EAAD4"),
    alpha=0.5,
)
for text_obj in list(v.set_labels) + list(v.subset_labels):
    if text_obj:
        text_obj.set_fontsize(6)
plt.title("PQE / Site Group quantification completeness overlap", fontsize=8)
plt.tight_layout()
plt.savefig(os.path.join(figures_dir, "05_pqe_site_quantification_overlap_venn.tiff"), dpi=300, format="tiff")
plt.close()

print(f"Matched complete control PQEs: {len(df_control_filtered)}")
print(f"DeltaRm-eligible Site Groups: {len(site_df_filtered)} / {len(site_df_complete)} fully quantified Site Groups")
print(
    "Fully quantified Site Groups excluded for multiple PQE references: "
    f"{int((site_df_complete['protein_reference_status'] == 'ambiguous_multiple_pqes').sum())}"
)
print(
    "Fully quantified Site Groups excluded for missing/incomplete protein reference: "
    f"{int(site_df_complete['protein_reference_status'].isin(['missing_all_pqe_references', 'incomplete_missing_pqe_reference']).sum())}"
)
print(
    "Fully quantified Site Groups with a unique PQE that is not complete in control: "
    f"{int((site_df_complete['delta_rm_exclusion_reason'] == 'unique_pqe_not_complete_in_control').sum())}"
)

if not site_df_filtered.empty:
    pqe_site_count_intersection = site_df_filtered.groupby("canonical_pqe_id")["site_group_id"].nunique()
    pqe_site_counts_capped = pqe_site_count_intersection.apply(lambda x: x if x <= 5 else ">5")
    dist = pqe_site_counts_capped.value_counts().sort_index(
        key=lambda x: [int(i) if i != ">5" else 6 for i in x]
    )
    plt.figure(figsize=(8, 6))
    bars = plt.barh(dist.index.astype(str), dist.values)
    for bar in bars:
        width = bar.get_width()
        plt.text(width + max(dist.values) * 0.01, bar.get_y() + bar.get_height() / 2, str(width), va="center")
    plt.xlabel("PQE count")
    plt.ylabel("DeltaRm-eligible Site Groups per PQE")
    plt.title("Distribution of DeltaRm-eligible Site Groups per matched PQE")
    plt.tight_layout()
    plt.savefig(os.path.join(figures_dir, "06_pqe_site_group_distribution_intersection.tiff"), dpi=300, format="tiff")
    plt.close()

# ----------------------------
# 6. Rm, CV, normalization and DeltaRm
# ----------------------------
stage("Stage 6/10 - Raw Rm CV QC, normalized Rm, and mean DeltaRm using matched PQEs")
site_df_complete = site_df_complete.copy()
site_df_complete["Rm_sg1"] = site_df_complete[ch129_site] / site_df_complete[ch126_site]
site_df_complete["Rm_sg2"] = site_df_complete[ch130_site] / site_df_complete[ch127_site]
site_df_complete["Rm_sg3"] = site_df_complete[ch131_site] / site_df_complete[ch128_site]
site_df_complete["CV_Rm_sg_complete"] = coefficient_of_variation_from_raw_rm(
    site_df_complete, ["Rm_sg1", "Rm_sg2", "Rm_sg3"]
)
complete_outfile = os.path.join(tables_dir, f"08_nglycosite_site_groups_rm_raw_cv_{chosen_group}_complete.csv")
export_csv(site_df_complete, complete_outfile, SITE_EXPORT_RENAME)

site_df_filtered = site_df_filtered.copy()
site_df_filtered["Rm_sg1"] = site_df_filtered[ch129_site] / site_df_filtered[ch126_site]
site_df_filtered["Rm_sg2"] = site_df_filtered[ch130_site] / site_df_filtered[ch127_site]
site_df_filtered["Rm_sg3"] = site_df_filtered[ch131_site] / site_df_filtered[ch128_site]
site_df_filtered["CV_Rm_sg_filtered"] = coefficient_of_variation_from_raw_rm(
    site_df_filtered, ["Rm_sg1", "Rm_sg2", "Rm_sg3"]
)
site_df_filtered["Rm_sg1_norm"] = site_df_filtered["Rm_sg1"] * CF["Rm1"]
site_df_filtered["Rm_sg2_norm"] = site_df_filtered["Rm_sg2"] * CF["Rm2"]
site_df_filtered["Rm_sg3_norm"] = site_df_filtered["Rm_sg3"] * CF["Rm3"]

# PQE Rm/CV summaries.
df_control_filtered = df_control_filtered.copy()
df_control_filtered["mean_Rm_pqe_norm"] = df_control_filtered[
    ["Rm1_normalized", "Rm2_normalized", "Rm3_normalized"]
].mean(axis=1)
df_control_filtered["CV_Rm_pqe_filtered"] = coefficient_of_variation_from_raw_rm(
    df_control_filtered, ["Rm1", "Rm2", "Rm3"]
)

df_control_complete = df_control_complete.copy()
df_control_complete["CV_Rm_pqe"] = coefficient_of_variation_from_raw_rm(
    df_control_complete, ["Rm1", "Rm2", "Rm3"]
)

new_protein_cols = [
    "Rm1", "Rm2", "Rm3",
    "Rm1_normalized", "Rm2_normalized", "Rm3_normalized",
    "mean_Rm_pqe_norm", "CV_Rm_pqe_filtered",
]
original_protein_cols = [c for c in df_control_filtered.columns if c not in new_protein_cols]
export_csv(
    df_control_filtered,
    os.path.join(tables_dir, "09_control_pqes_rm_summary_site_matched.csv"),
    PROTEIN_EXPORT_RENAME,
    columns=original_protein_cols + new_protein_cols,
)

new_protein_cols_complete = ["Rm1", "Rm2", "Rm3", "CV_Rm_pqe"]
original_protein_cols_complete = [c for c in df_control_complete.columns if c not in new_protein_cols_complete]
export_csv(
    df_control_complete,
    os.path.join(tables_dir, "10_control_pqes_rm_summary_complete.csv"),
    PROTEIN_EXPORT_RENAME,
    columns=original_protein_cols_complete + new_protein_cols_complete,
)

# DeltaRm is defined only for Site Groups with one unique complete control PQE.
site_df_filtered["mean_Rm_sg_norm"] = site_df_filtered[
    ["Rm_sg1_norm", "Rm_sg2_norm", "Rm_sg3_norm"]
].mean(axis=1)
pqe_indexed = df_control_filtered.set_index("protein_quantitative_entity_id")
site_df_filtered["mean_Rm_pqe_norm"] = site_df_filtered["canonical_pqe_id"].map(pqe_indexed["mean_Rm_pqe_norm"])
site_df_filtered["Rm_pqe1_norm_ref"] = site_df_filtered["canonical_pqe_id"].map(pqe_indexed["Rm1_normalized"])
site_df_filtered["Rm_pqe2_norm_ref"] = site_df_filtered["canonical_pqe_id"].map(pqe_indexed["Rm2_normalized"])
site_df_filtered["Rm_pqe3_norm_ref"] = site_df_filtered["canonical_pqe_id"].map(pqe_indexed["Rm3_normalized"])
site_df_filtered["ΔRm_rep1"] = site_df_filtered["Rm_sg1_norm"] - site_df_filtered["Rm_pqe1_norm_ref"]
site_df_filtered["ΔRm_rep2"] = site_df_filtered["Rm_sg2_norm"] - site_df_filtered["Rm_pqe2_norm_ref"]
site_df_filtered["ΔRm_rep3"] = site_df_filtered["Rm_sg3_norm"] - site_df_filtered["Rm_pqe3_norm_ref"]
site_df_filtered["ΔRm"] = site_df_filtered[["ΔRm_rep1", "ΔRm_rep2", "ΔRm_rep3"]].mean(axis=1)

new_site_cols = [
    "Rm_sg1", "Rm_sg2", "Rm_sg3", "CV_Rm_sg_filtered",
    "Rm_sg1_norm", "Rm_sg2_norm", "Rm_sg3_norm",
    "mean_Rm_sg_norm", "mean_Rm_pqe_norm",
    "Rm_pqe1_norm_ref", "Rm_pqe2_norm_ref", "Rm_pqe3_norm_ref",
    "ΔRm_rep1", "ΔRm_rep2", "ΔRm_rep3", "ΔRm",
]
original_site_cols = [c for c in site_df_filtered.columns if c not in new_site_cols]
site_outfile = os.path.join(tables_dir, "11_nglycosite_site_groups_delta_rm.csv")
export_csv(site_df_filtered, site_outfile, SITE_EXPORT_RENAME, columns=original_site_cols + new_site_cols)
print(f"Site Group DeltaRm table saved: {site_outfile}")

# CV QC plots.
cv_plot_params = [
    ("All fully quantified Site Groups", site_df_complete["CV_Rm_sg_complete"], f"CV_distribution_complete_site_groups_{chosen_group}.tiff"),
    ("DeltaRm-eligible Site Groups", site_df_filtered["CV_Rm_sg_filtered"], f"CV_distribution_delta_rm_eligible_site_groups_{chosen_group}.tiff"),
]
for label, cv_series_raw, fname in cv_plot_params:
    cv_series = cv_series_raw.dropna().sort_values(ascending=False).reset_index(drop=True)
    if cv_series.empty:
        continue
    rank = cv_series.index + 1
    plt.figure(figsize=(6, 4))
    plt.scatter(rank, cv_series.values, alpha=0.7, s=20)
    prop_30 = (cv_series <= 0.3).mean() * 100
    prop_40 = (cv_series <= 0.4).mean() * 100
    plt.text(0.7 * len(cv_series), 0.305, f"≤30%: {prop_30:.1f}%", fontsize=10)
    plt.text(0.7 * len(cv_series), 0.405, f"≤40%: {prop_40:.1f}%", fontsize=10)
    plt.xlabel("Site Groups sorted by CV (high→low)")
    plt.ylabel("CV")
    plt.title(f"CV distribution - {chosen_group} ({label})", fontsize=8)
    plt.tight_layout()
    plt.savefig(os.path.join(figures_dir, fname), dpi=300)
    plt.close()

protein_cv_plot_params = [
    ("All fully quantified PQEs", df_control_complete["CV_Rm_pqe"], "CV_distribution_complete_pqes.tiff"),
    ("PQEs with DeltaRm-eligible Site Groups", df_control_filtered["CV_Rm_pqe_filtered"], "CV_distribution_matched_pqes.tiff"),
]
for label, cv_series_raw, fname in protein_cv_plot_params:
    cv_series = cv_series_raw.dropna().sort_values(ascending=False).reset_index(drop=True)
    if cv_series.empty:
        continue
    rank = cv_series.index + 1
    plt.figure(figsize=(6, 4))
    plt.scatter(rank, cv_series.values, alpha=0.7, s=20)
    prop_30 = (cv_series <= 0.3).mean() * 100
    prop_40 = (cv_series <= 0.4).mean() * 100
    plt.text(0.7 * len(cv_series), 0.305, f"≤30%: {prop_30:.1f}%", fontsize=10)
    plt.text(0.7 * len(cv_series), 0.405, f"≤40%: {prop_40:.1f}%", fontsize=10)
    plt.xlabel("PQEs sorted by CV (high→low)")
    plt.ylabel("CV")
    plt.title(f"CV distribution - Control PQEs ({label})", fontsize=8)
    plt.tight_layout()
    plt.savefig(os.path.join(figures_dir, fname), dpi=300)
    plt.close()

# ------------------------------
# Step 8: CV-based QC filtering for sites (user threshold)
# ------------------------------
stage("Stage 7/10 - Joint Site Group / matched-PQE raw-Rm CV filtering")
# This step should be placed after saving site_outfile, ensuring that
# site_df_filtered and df_control_filtered already contain ΔRm and protein CV columns.

# 1) Read and normalize the CV threshold input (allow "40" or "0.40")
raw_thresh = input("Enter CV threshold for filtering (e.g., '40' for 40% or '0.4' for 0.4): ").strip()
try:
    cv_threshold = float(raw_thresh)
except:
    raise ValueError("CV threshold must be a number like 40 or 0.4")

# Convert percent values (>1) to fractional form
if cv_threshold > 1:
    cv_threshold = cv_threshold / 100.0

print(f"Using CV threshold = {cv_threshold:.3f} (i.e. {cv_threshold*100:.1f}%)")

apply_bh = prompt_yes_no(
    "Apply Benjamini-Hochberg multiple-testing correction? (YES/NO, default=YES): ",
    default=True,
)
print("Multiple-testing mode:", "BH-FDR" if apply_bh else "raw p-values (no BH correction)")

delta_rm_threshold = DELTA_RM_THRESHOLD_DEFAULT
print(f"Mean DeltaRm effect-size threshold = {delta_rm_threshold:.3f}")

# 2) Check required columns (Site-Group CV column and matched Protein-Group CV column)
site_cv_col = "CV_Rm_sg_filtered"   # Site-Group-level raw-Rm CV column
protein_cv_col = "CV_Rm_pqe_filtered"      # matched-PQE raw-Rm CV column

missing = []
if site_cv_col not in site_df_filtered.columns:
    missing.append(site_cv_col)
if protein_cv_col not in df_control_filtered.columns:
    missing.append(protein_cv_col)
if "canonical_pqe_id" not in site_df_filtered.columns:
    missing.append("canonical_pqe_id (in site_df_filtered)")
if "protein_quantitative_entity_id" not in df_control_filtered.columns:
    missing.append("protein_quantitative_entity_id (in df_control_filtered)")

if missing:
    raise KeyError(f"Required columns missing for CV filtering: {missing}")

# 3) Map Protein-Group-level CV
protein_cv_series = df_control_filtered.set_index("protein_quantitative_entity_id")[protein_cv_col]

# Report match statistics
mapped_proteins = site_df_filtered["canonical_pqe_id"].isin(protein_cv_series.index)
n_mapped = mapped_proteins.sum()
n_total_sites = site_df_filtered.shape[0]
print(f"Site table: {n_total_sites} Site Groups total. {n_mapped} have matching PQE CV.")

# 4) Map matched Protein-Group CV into the Site Group table (keep all original columns including ΔRm)
site_df_filtered = site_df_filtered.copy()
site_df_filtered["Matched_PQE_CV"] = site_df_filtered["canonical_pqe_id"].map(protein_cv_series)

# 5) CV filtering (NaN treated as failing)
before_count = site_df_filtered.shape[0]
pass_mask = (
    (site_df_filtered[site_cv_col].notna()) &
    (site_df_filtered["Matched_PQE_CV"].notna()) &
    (site_df_filtered[site_cv_col] <= cv_threshold) &
    (site_df_filtered["Matched_PQE_CV"] <= cv_threshold)
)
site_df_CV_pass = site_df_filtered.loc[pass_mask].copy()
after_count = site_df_CV_pass.shape[0]

print(f"CV filtering: retained {after_count} / {before_count} Site Groups ({after_count/before_count*100 if before_count>0 else 0:.1f}%).")
print(f"Site units with missing matched-PQE CV (excluded): {(~mapped_proteins).sum()}")

# 6) Save CV-filtered site table
cv_filtered_output = os.path.join(tables_dir, f"12_nglycosite_site_groups_cv_pass_{int(cv_threshold*100)}pct.csv")
export_csv(site_df_CV_pass, cv_filtered_output, SITE_EXPORT_RENAME)
print(f"CV-filtered site table saved: {cv_filtered_output}")

# 7) Optional QC plot: Site Group CV vs matched PQE CV
try:
    plt.figure(figsize=(6,6))
    plt.scatter(site_df_filtered[site_cv_col], site_df_filtered["Matched_PQE_CV"], s=10, alpha=0.6)
    plt.axvline(cv_threshold, linestyle='--', linewidth=1, label=f"Site Group CV threshold ({cv_threshold:.2f})")
    plt.axhline(cv_threshold, linestyle='--', linewidth=1, label=f"PQE CV threshold ({cv_threshold:.2f})")
    plt.xlabel("Site Group CV (raw Rm)")
    plt.ylabel("Matched PQE CV (raw Rm)")
    plt.title(f"Site Group CV vs matched PQE CV (threshold {cv_threshold:.2f})")
    plt.legend(frameon=False, fontsize=8)
    plt.tight_layout()
    qc_plot_file = os.path.join(figures_dir, f"07_site_vs_protein_raw_rm_cv_{int(cv_threshold*100)}pct.tiff")
    plt.savefig(qc_plot_file, dpi=300, format='tiff')
    plt.close()
    print(f"CV scatter plot saved: {qc_plot_file}")
except Exception as e:
    print("Warning: failed to draw CV scatter plot:", e)

# 8) Final summary: number of Protein Groups with at least one CV-passing Site Group
kept_proteins = site_df_CV_pass["canonical_pqe_id"].nunique()
print(f"Number of PQEs with ≥1 Site Group passing CV filter: {kept_proteins}")

# -----------------------------
# Stage 8: Mean DeltaRm population distribution and normality diagnostic
# -----------------------------
stage("Stage 8/10 - Mean DeltaRm population distribution and normality diagnostics (QC only)")
delta_rep_cols = ["ΔRm_rep1", "ΔRm_rep2", "ΔRm_rep3"]
missing_delta_cols = [c for c in delta_rep_cols + ["ΔRm"] if c not in site_df_CV_pass.columns]
if missing_delta_cols:
    raise KeyError(f"Required DeltaRm columns missing: {missing_delta_cols}")

mean_delta_rm_for_plot = site_df_CV_pass["ΔRm"].replace([np.inf, -np.inf], np.nan).dropna().astype(float)
if mean_delta_rm_for_plot.empty:
    raise ValueError("No finite mean DeltaRm values remain after CV QC.")

# 1) Histogram + KDE for the Site-Group mean DeltaRm population.
plt.figure(figsize=(6,4))
sns.histplot(mean_delta_rm_for_plot, kde=True, color='#A7AED2', bins=30)
plt.title('Mean DeltaRm Distribution (Site Groups passed CV QC)')
plt.xlabel('Mean DeltaRm across biological replicates')
plt.ylabel('Count')
plt.tight_layout()
plt.savefig(os.path.join(figures_dir, '08_mean_delta_rm_histogram.tiff'), format='tiff', dpi=300)
plt.close()

# 2) Q-Q plot.
plt.figure(figsize=(6,4))
sm.qqplot(mean_delta_rm_for_plot, line='s')
plt.title('Mean DeltaRm Q-Q Plot')
plt.tight_layout()
plt.savefig(os.path.join(figures_dir, '09_mean_delta_rm_qqplot.tiff'), format='tiff', dpi=300)
plt.close()

# 3) P-P plot.
plt.figure(figsize=(6,4))
sm.ProbPlot(mean_delta_rm_for_plot).ppplot(line='45')
plt.title('Mean DeltaRm P-P Plot')
plt.tight_layout()
plt.savefig(os.path.join(figures_dir, '10_mean_delta_rm_ppplot.tiff'), format='tiff', dpi=300)
plt.close()

# 4) The normality diagnostic is applied to ONE Site-Group-level variable: mean DeltaRm.
mean_delta_is_normal, normality_result, method_used, n_used = assess_distribution_normality(
    mean_delta_rm_for_plot.values,
    alpha=NORMALITY_ALPHA_DEFAULT,
)
normality_df = pd.DataFrame([
    {
        "variable": "mean_DeltaRm_across_biological_replicates",
        "population": "CV-qualified Site Groups",
        "role": "diagnostic_only",
        "n": n_used,
        "method": method_used,
        "summary": normality_result,
        "is_normal": mean_delta_is_normal,
    }
])
normality_outfile = os.path.join(tables_dir, "13_mean_delta_rm_population_normality_summary.csv")
normality_df.to_csv(normality_outfile, index=False)
print(f"Mean DeltaRm population: {normality_result}")
print(f"Mean-DeltaRm normality summary saved: {normality_outfile}")

# Stage 9: paired limma across all jointly CV-qualified SGs.
stage("Stage 9/10 - Paired limma, right-tailed SG vs matched PQE")
site_df_final = site_df_CV_pass.copy().reset_index(drop=True)
estimates, r_version, limma_version = fit_site_groups_limma(site_df_final)
for estimate_name in estimates.columns:
    site_df_final[estimate_name] = estimates[estimate_name].to_numpy()
pvals = site_df_final["p_value"].to_numpy(dtype=float)
significance_values, significance_label = adjust_pvalues(pvals, apply_bh=apply_bh)
site_df_final["Analysis_method"] = "limma_paired_right_tailed_normalized_rm"
site_df_final["Inference_scope"] = "within_site_matched_pqe"
site_df_final["Paired_test"] = "limma_moderated_t_right"
site_df_final["Multiple_testing"] = "BH" if apply_bh else "none"
site_df_final["n_pairs_used"] = 3
print(f"R {r_version} / limma {limma_version}: SG > matched PQE, {len(pvals)} Site Groups")
if apply_bh:
    site_df_final["FDR_BH"] = significance_values
site_df_final["Significance_metric"] = "FDR_BH" if apply_bh else "p_value"
site_df_final["Significance_value"] = significance_values
site_df_final["Mean_DeltaRm"] = site_df_final["ΔRm"]
site_df_final["Mean_DeltaRm_gt_threshold"] = site_df_final["ΔRm"] > delta_rm_threshold
site_df_final["Same_positive_direction_across_reps"] = (
    site_df_final[delta_rep_cols].to_numpy(dtype=float) > 0
).all(axis=1)
site_df_final["DeltaRm_SD_across_reps"] = site_df_final[delta_rep_cols].std(axis=1, ddof=1)
site_df_final["Significant"] = (
    site_df_final["Same_positive_direction_across_reps"]
    & site_df_final["Mean_DeltaRm_gt_threshold"]
    & (site_df_final["Significance_value"] < 0.05)
)

limma_output_file = os.path.join(
    tables_dir,
    "14_nglycosite_site_groups_significance_limma.csv",
)
export_csv(site_df_final, limma_output_file, SITE_EXPORT_RENAME)
print(f"Right-tailed paired limma results saved: {limma_output_file}")
print(f"Significant up-stabilized Site Groups (all three replicate DeltaRm>0 required): {int(site_df_final['Significant'].sum())}")

# Top-25 hits: apply the full hit criteria before ranking mean DeltaRm.
hit_df = site_df_final.loc[site_df_final["Significant"]].copy()
top_n = min(25, hit_df.shape[0])
top_df = hit_df.sort_values("ΔRm", ascending=False, kind="stable").head(top_n).reset_index(drop=True)
if top_n == 0:
    print("No significant hits: skipping the Top-25 hit boxplot.")
    stale_top25 = os.path.join(figures_dir, "13_top25_sites_normalized_rm_limma.tiff")
    if os.path.exists(stale_top25):
        os.remove(stale_top25)
if top_n > 0:
    ncols = 5
    nrows = int(np.ceil(top_n / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(ncols * 3.0, nrows * 3.0), squeeze=False)
    axes = axes.flatten()
    rng = np.random.default_rng(2026)

    for i, (_, row) in enumerate(top_df.iterrows()):
        ax = axes[i]
        protein_rm_norm = np.array(
            [row["Rm_pqe1_norm_ref"], row["Rm_pqe2_norm_ref"], row["Rm_pqe3_norm_ref"]],
            dtype=float,
        )
        glycosite_rm_norm = np.array(
            [row["Rm_sg1_norm"], row["Rm_sg2_norm"], row["Rm_sg3_norm"]],
            dtype=float,
        )

        ax.boxplot(
            [protein_rm_norm], positions=[1], widths=0.5, showfliers=False, patch_artist=True,
            boxprops=dict(facecolor="#4C78A8", alpha=0.35),
            medianprops=dict(color="#4C78A8"), whiskerprops=dict(color="#4C78A8"), capprops=dict(color="#4C78A8"),
        )
        ax.boxplot(
            [glycosite_rm_norm], positions=[2], widths=0.5, showfliers=False, patch_artist=True,
            boxprops=dict(facecolor="#F58518", alpha=0.35),
            medianprops=dict(color="#F58518"), whiskerprops=dict(color="#F58518"), capprops=dict(color="#F58518"),
        )

        x1 = 1 + rng.normal(0, 0.04, size=len(protein_rm_norm))
        x2 = 2 + rng.normal(0, 0.04, size=len(glycosite_rm_norm))
        ax.scatter(x1, protein_rm_norm, s=16, color="#4C78A8", zorder=3)
        ax.scatter(x2, glycosite_rm_norm, s=16, color="#F58518", zorder=3)

        combined = np.concatenate([protein_rm_norm, glycosite_rm_norm])
        y_min = np.nanmin(combined)
        y_max = np.nanmax(combined)
        y_span = (y_max - y_min) if (y_max > y_min) else 1.0
        y_text = y_max + 0.18 * y_span
        ax.plot([1, 2], [y_text, y_text], color="black", linewidth=0.8)
        star = pval_to_stars(row["Significance_value"])
        stat_name = "FDR" if apply_bh else "p"
        ax.text(
            1.5, y_text + 0.03 * y_span,
            f"{stat_name}={row['Significance_value']:.2e} {star}",
            ha="center", va="bottom", fontsize=7,
        )

        site_label = str(row.get("candidate_sites", row.get("site_group_id", "site_group")))
        if len(site_label) > 42:
            site_label = site_label[:39] + "..."
        ax.set_title(site_label, fontsize=7)
        ax.set_xticks([1, 2])
        ax.set_xticklabels(["Matched PQE", "Site Group"], fontsize=7)
        ax.tick_params(axis='y', labelsize=7)
        ax.set_ylabel("Normalized Rm", fontsize=7)

    for j in range(top_n, len(axes)):
        axes[j].axis("off")

    plt.tight_layout()
    top25_plot = os.path.join(figures_dir, "13_top25_sites_normalized_rm_limma.tiff")
    plt.savefig(top25_plot, dpi=300, format='tiff')
    plt.close()
    print(f"Top-{top_n} significant hits ranked by mean DeltaRm: {top25_plot}")


# Use the complete exported gate, including replicate direction, for colors.
volcano_df = site_df_final.copy()
volcano_df["neglog10Stat"] = -np.log10(
    np.clip(volcano_df["Significance_value"].values, 1e-300, None)
)
up_mask = volcano_df["Significant"]
other_mask = ~up_mask

plt.figure(figsize=(6,5))
plt.scatter(volcano_df.loc[other_mask, "ΔRm"], volcano_df.loc[other_mask, "neglog10Stat"], s=14, color="grey", alpha=0.6)
plt.scatter(volcano_df.loc[up_mask, "ΔRm"], volcano_df.loc[up_mask, "neglog10Stat"], s=18, color="red", alpha=0.85, label="Up & significant")
plt.axvline(delta_rm_threshold, color="red", linestyle="--", linewidth=1)
plt.axhline(-np.log10(0.05), color="black", linestyle="--", linewidth=1)
plt.xlabel("Mean DeltaRm")
plt.ylabel("-log10(FDR_BH)" if apply_bh else "-log10(p-value)")
plt.title(f"Volcano-like plot (right-tailed limma, {'BH' if apply_bh else 'no BH'})")
plt.legend(frameon=False, fontsize=8)
plt.tight_layout()
volcano_plot = os.path.join(figures_dir, "14_volcano_limma.tiff")
plt.savefig(volcano_plot, dpi=300, format='tiff')
plt.close()
print(f"Volcano-like plot saved: {volcano_plot}")

# ------------------------------
# Final run metadata
# ------------------------------
stage("Stage 10/10 - Save run metadata")
run_parameters = {
    "pipeline": PIPELINE_NAME,
    "pipeline_version": PIPELINE_VERSION,
    "protein_quantitative_unit": "Protein_Quantitative_Entity_PQE",
    "protein_group_role": "protein_inference_and_grouping_context_not_quantitative_unit",
    "protein_member_identity_unit": "UniProt_accession",
    "pqe_definition": "unique_raw_reporter_profile_within_protein_table_Protein_Group",
    "pqe_profile_rtol": PROTEIN_QUANT_PROFILE_RTOL,
    "pqe_profile_atol": PROTEIN_QUANT_PROFILE_ATOL,
    "cross_file_linkage": "canonical_UniProt_accession_not_Protein_Group_number",
    "site_group_definition": "one_exact_candidate_accession_site_assignment_set",
    "site_mapping_status_definitions": {
        "unique": "one_validated_candidate_site",
        "multi_site_same_peptide": "two_or_more_explicit_N(+0.98)_validated_sites_in_one_uniquely_mapped_peptide_occurrence",
        "ambiguous_candidate_sites": "multiple_candidate_sites_due_to_unresolved_accession_or_peptide_occurrence_mapping",
        "multi_site_with_candidate_ambiguity": "explicit_multi_site_peptide_with_additional_accession_or_occurrence_mapping_ambiguity",
    },
    "multi_site_quantitation_policy": "one_explicit_multi_site_peptide_measurement_remains_one_quantitative_and_statistical_unit",
    "site_evidence_construction_order": "N(+0.98)_row_detection_then_accession_FASTA_mapping_then_N-X-S/T_validation_then_quantitative_evidence_collapse",
    "all_peptide_evidence_role": "QC_only_intensity_denominator_not_site_analysis_population",
    "shared_peptide_policy": "after_valid_site_mapping_collapse_accession_expansion_only_when_modified_peptide_reporter_profile_and_available_scan_source_provenance_match",
    "candidate_annotation_policy": "retain_all_valid_accession_site_candidates",
    "protein_reference_policy": "canonical_DeltaRm_only_when_all_candidate_accessions_resolve_to_exactly_one_complete_control_PQE",
    "normalization_weighting": "one_vote_per_unique_complete_control_PQE",
    "normalization_population": "unique_complete_control_PQEs_after_qc",
    "multiple_testing_unit": "joint_CV_qualified_SiteGroupID",
    "candidate_annotations_are_independent_tests": False,
    "method_formulas": METHOD_FORMULAS,
    "run_completed_at": datetime.now().isoformat(timespec="seconds"),
    "protein_csv": file,
    "peptide_csv": peptide_csv_file,
    "fasta_file": fasta_file,
    "control_sample": control_sample,
    "glycosite_sample_group": chosen_group,
    "motif_window_length": motif_len,
    "cv_threshold": float(cv_threshold),
    "cv_definition": "raw_Rm_SD_divided_by_mean_across_biological_replicates",
    "rm_normalization": "replicate_median_multiplicative_alignment",
    "rm_reference_median": float(rm_reference_median),
    "rm_correction_factors": {k: float(v) for k, v in CF.items()},
    "delta_rm_definition": "mean_i(site_group_Rm_norm_i - matched_PQE_Rm_norm_i)",
    "delta_rm_threshold": float(delta_rm_threshold),
    "multiple_testing": "BH" if apply_bh else "none",
    "normality_alpha": NORMALITY_ALPHA_DEFAULT,
    "normality_target": "mean_DeltaRm_across_CV_qualified_SiteGroups",
    "normality_method": method_used,
    "normality_summary": normality_result,
    "normality_is_normal": bool(mean_delta_is_normal),
    "normality_role": "diagnostic_only",
    "statistical_route": "limma_paired_right_tailed",
    "contrast": "normalized SG - normalized matched PQE",
    "alternative": "greater",
    "blocked_by": "biological_replicate",
    "r_version": r_version,
    "limma_version": limma_version,
    "limma_trend": False,
    "limma_robust": False,
    "direction_rule": "all_three_replicate_DeltaRm_gt_0",
    "effect_size_rule": "mean_DeltaRm_gt_threshold",
    "significance_metric": significance_label,
    "significance_cutoff": 0.05,
    "n_joint_cv_pass_site_groups": int(len(site_df_final)),
    "n_significant_site_groups": int(site_df_final["Significant"].sum()),
    "wilcoxon_supported": False,
    "n_glycosite_mass_shift_target": 0.98,
    "n_glycosite_mass_shift_tolerance": 0.01,
    "n_protein_groups": int(df_raw["protein_group_id"].nunique()),
    "n_pqes_before_unique_peptide_filter": int(len(pqe_df_all)),
    "n_pqes_after_unique_peptide_filter": int(len(df)),
    "n_complete_control_pqes": int(len(df_control_complete)),
    "n_raw_enriched_peptide_rows": int(len(pep_df)),
    "n_all_peptide_evidence_qc_only": int(len(all_peptide_evidence_df)),
    "n_nplus098_candidate_accession_rows": int(n_plus_098_candidate_rows),
    "n_valid_nglycosite_accession_mapping_rows": int(len(valid_site_mapping_df)),
    "n_nonredundant_valid_nglycopeptide_evidence": int(len(results_df)),
    "n_site_groups": int(len(site_df)),
    "n_complete_site_groups": int(len(site_df_complete)),
    "n_delta_rm_eligible_site_groups": int(len(site_df_filtered)),
}
write_json(run_parameters, os.path.join(metadata_dir, "run_parameters.json"))

print(f"\nPipeline completed successfully. Outputs: {output_root}")
