"""Scientific helpers extracted from the unchanged reference; no terminal input."""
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
plt.rcParams.update({'figure.dpi': 300})
PIPELINE_NAME = 'Branch02_P2'
PIPELINE_VERSION = 'refined-6.1-pqe-vehicleanchor-limma-samedirection-skew2-kurt7'
REQUIRED_TMT_CHANNELS = (126, 127, 128, 129, 130, 131)
BIOREP_LABELS = ('BR1', 'BR2', 'BR3')
BIOREP_REPORTER_PAIRS = {'BR1': (129, 126), 'BR2': (130, 127), 'BR3': (131, 128)}
DEFAULT_BIO_CV_QC_CUTOFF = 0.4
BIO_CV_PREVIEW_CANDIDATES = (0.3, 0.35, 0.4, 0.45, 0.5)
DEFAULT_DELTA_RM_THRESHOLD = 0.1
NORMALITY_ALPHA_DEFAULT = 0.05
NORMALITY_MAX_ABS_SKEW = 2.0
NORMALITY_MAX_ABS_EXCESS_KURTOSIS = 7.0
PROTEIN_QUANT_PROFILE_RTOL = 1e-08
PROTEIN_QUANT_PROFILE_ATOL = 1e-12
PROTEIN_GROUP_CANDIDATES = ('Protein Group', 'ProteinGroup', 'Protein_Group')
ACCESSION_CANDIDATES = ('Accession', 'Protein Accession')
METHOD_FORMULAS = {'pqe_definition': 'Within one PEAKS Protein Group, accession rows with numerically equivalent complete raw reporter profiles form one Protein Quantitative Entity (PQE).', 'pqe_rm_br1': 'Rm^PQE_{q,c,BR1} = I^PQE_{q,c,129} / I^PQE_{q,c,126}', 'pqe_rm_br2': 'Rm^PQE_{q,c,BR2} = I^PQE_{q,c,130} / I^PQE_{q,c,127}', 'pqe_rm_br3': 'Rm^PQE_{q,c,BR3} = I^PQE_{q,c,131} / I^PQE_{q,c,128}', 'vehicle_panel_median': 'M^V_r = median_q(Rm^PQE_{q,Vehicle,r})', 'vehicle_reference': 'T = exp(median_r(log(M^V_r)))', 'condition_panel_median': 'M_{c,r} = median_q(Rm^PQE_{q,c,r})', 'normalization_factor': 'CF_{c,r} = T / M_{c,r}', 'adjusted_rm': 'adjusted_Rm_{q,c,r} = raw_Rm_{q,c,r} * CF_{c,r}', 'raw_rm_cv': 'CV_{q,c} = SD_r(raw_Rm_{q,c,r}) / mean_r(raw_Rm_{q,c,r})', 'delta_rm_replicate': 'DeltaRm_{q,c,r} = adjusted_Rm_{q,c,r} - adjusted_Rm_{q,Vehicle,r}', 'mean_delta_rm': 'mean_DeltaRm_{q,c} = mean_r(DeltaRm_{q,c,r})', 'normality_population': 'For each treatment c: D_c = {mean_DeltaRm_{q,c} : q passes global raw-Rm CV QC}', 'large_sample_normality_rule': 'For n>300 mean-DeltaRm values: approximately normal only if abs(skewness)<2 and abs(excess_kurtosis)<7.', 'normality_role': 'Descriptive diagnostic for the mean-DeltaRm population.', 'limma_design': 'adjusted_Rm ~ 0 + condition + matched biological-replicate block', 'limma_inference': 'One joint lmFit, treatment-vs-Vehicle contrasts, and two-sided moderated t-tests using eBayes(trend=FALSE, robust=FALSE).', 'final_significance': 'same-sign DeltaRm in BR1/BR2/BR3 AND abs(mean_DeltaRm)>0.10 AND selected p/FDR metric<0.05', 'multiple_testing_unit': 'one hypothesis per PQE within each treatment-vs-Vehicle contrast'}

def stage(message):
    """Print a consistent G2-style stage message."""
    print(f'\n[{PIPELINE_NAME}] {message}')

def normalize_path(path):
    return os.path.normpath(os.path.abspath(str(path).strip().strip('"').strip("'")))

def write_json(data, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def build_output_dirs(work_dir):
    """Create the stable G2-style output hierarchy."""
    root = work_dir
    tables = os.path.join(root, 'tables')
    figures = os.path.join(root, 'figures')
    metadata = os.path.join(root, 'metadata')
    intermediate = os.path.join(root, 'intermediate')
    for path in (root, tables, figures, metadata, intermediate):
        os.makedirs(path, exist_ok=True)
    return (root, tables, figures, metadata, intermediate)

def make_safe_key(text):
    key = re.sub('[^0-9A-Za-z]+', '_', str(text).strip()).strip('_')
    return key if key else 'Condition'

def canonical_group_id(value):
    if pd.isna(value):
        return ''
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)) and np.isfinite(value) and float(value).is_integer():
        return str(int(value))
    text = str(value).strip()
    if re.fullmatch('\\d+\\.0', text):
        text = text[:-2]
    return text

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
    return text.split()[0].strip()

def resolve_column(df, candidates, label, required=True):
    for candidate in candidates:
        if candidate in df.columns:
            return candidate
    if required:
        raise KeyError(f'Required {label} column not found. Expected one of: {list(candidates)}')
    return None

def ensure_numeric_columns(df, columns, label):
    out = df.copy()
    for col in columns:
        try:
            out[col] = pd.to_numeric(out[col], errors='raise')
        except Exception as exc:
            raise ValueError(f"Non-numeric values detected in {label} column '{col}': {exc}") from exc
    return out

def reporter_quantified_mask(df, columns):
    values = df[columns]
    return values.notna() & np.isfinite(values) & values.gt(0)

def reporter_channel_from_col(colname):
    matches = re.findall('(?<!\\d)(126|127|128|129|130|131)(?!\\d)', str(colname))
    unique = sorted(set((int(x) for x in matches)))
    return unique[0] if len(unique) == 1 else None

def detect_sample_channel_map(df):
    """Detect Sample N raw reporter columns and map them explicitly by channel."""
    sample_pattern = re.compile('Sample\\s*(\\d+)', flags=re.I)
    sample_map = defaultdict(dict)
    for col in df.columns:
        col_text = str(col)
        col_lower = col_text.lower()
        if 'ratio' in col_lower or 'profile' in col_lower:
            continue
        sample_match = sample_pattern.search(col_text)
        channel = reporter_channel_from_col(col_text)
        if not sample_match or channel is None:
            continue
        sample_idx = int(sample_match.group(1))
        if channel in sample_map[sample_idx]:
            raise ValueError(f"Duplicate reporter channel {channel} for Sample {sample_idx}: '{sample_map[sample_idx][channel]}' and '{col}'")
        sample_map[sample_idx][channel] = col
    if not sample_map:
        return ([], {})
    expected = set(REQUIRED_TMT_CHANNELS)
    for sample_idx, channel_map in sample_map.items():
        observed = set(channel_map)
        missing = sorted(expected - observed)
        extra = sorted(observed - expected)
        if missing or extra:
            raise ValueError(f'Sample {sample_idx} reporter-channel mapping is incomplete. Missing={missing}, unexpected={extra}. Expected exactly TMT126-131.')
    return (sorted(sample_map), sample_map)

def infer_condition_name(sample_idx, channel_map):
    """Infer a friendly default condition name from a PEAKS reporter header."""
    example_col = str(channel_map[REQUIRED_TMT_CHANNELS[0]])
    pattern = re.compile(f'Sample\\s*{sample_idx}\\s*[-_:]?\\s*(.*?)\\s*TMT\\s*6?\\s*[-_]?\\s*126', flags=re.I)
    match = pattern.search(example_col)
    if match:
        name = match.group(1).strip(' -_:')
        if name:
            return name
    return f'Condition_{sample_idx}'

def rename_sample_channels(df, sample_order, sample_channel_map, condition_defs):
    if len(sample_order) != len(condition_defs):
        raise ValueError('Sample-order and condition-definition lengths do not match.')
    rename_map = {}
    condition_block_cols = {}
    condition_channel_cols = {}
    for sample_idx, cond in zip(sample_order, condition_defs):
        key = cond['key']
        condition_block_cols[key] = []
        condition_channel_cols[key] = {}
        for channel in REQUIRED_TMT_CHANNELS:
            old = sample_channel_map[sample_idx][channel]
            new = f'{key} TMT-{channel}'
            rename_map[old] = new
            condition_block_cols[key].append(new)
            condition_channel_cols[key][channel] = new
    out = df.rename(columns=rename_map).copy()
    return (out, condition_block_cols, condition_channel_cols, rename_map)

def reporter_profiles_equivalent(profile_a, profile_b):
    return bool(np.allclose(np.asarray(profile_a, dtype=float), np.asarray(profile_b, dtype=float), rtol=PROTEIN_QUANT_PROFILE_RTOL, atol=PROTEIN_QUANT_PROFILE_ATOL, equal_nan=True))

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
                if all((reporter_profiles_equivalent(profile, existing_profile) for existing_profile in cluster['profiles'])):
                    matched_cluster = cluster
                    break
            if matched_cluster is None:
                matched_cluster = {'indices': [], 'profiles': []}
                clusters.append(matched_cluster)
            matched_cluster['indices'].append(row_index)
            matched_cluster['profiles'].append(profile)
        n_group_pqes = len(clusters)
        for cluster in clusters:
            subset = df.loc[cluster['indices']].copy()
            pqe_id = f'PQE{pqe_counter:06d}'
            member_accessions = sorted(set((str(x) for x in subset['uniprot_id'] if str(x))))
            representative = subset.iloc[0].copy()
            representative['protein_quantitative_entity_id'] = pqe_id
            representative['representative_uniprot_id'] = str(representative['uniprot_id'])
            representative['pqe_member_accessions'] = ';'.join(member_accessions)
            representative['pqe_member_accession_count'] = len(member_accessions)
            representative['protein_group_pqe_count'] = n_group_pqes
            pqe_rows.append(representative)
            for source_row_index, source_row in subset.iterrows():
                membership_rows.append({'source_row_index': int(source_row_index), 'protein_quantitative_entity_id': pqe_id, 'protein_group_id': canonical_group_id(group_id), 'uniprot_id': str(source_row['uniprot_id']), 'accession_raw': str(source_row[accession_col])})
            pqe_counter += 1
    return (pd.DataFrame(pqe_rows).reset_index(drop=True), pd.DataFrame(membership_rows))

def detect_unique_col(df):
    candidates = ('#Unique', '#Unique Peptides', 'Unique')
    return next((c for c in candidates if c in df.columns), None)

def compute_vehicle_anchored_panel_normalization(metrics_df, condition_defs, vehicle_key):
    """
    Compute one common Vehicle-derived target T and one CF per condition x BioRep.

    Vehicle defines the reference; each panel contributes its own median so its
    own panel-specific systematic scaling error can be corrected to that target.
    """
    vehicle_medians = {}
    for br in BIOREP_LABELS:
        col = f'raw_rm__{vehicle_key}__{br}'
        med = float(metrics_df[col].replace([np.inf, -np.inf], np.nan).dropna().median())
        vehicle_medians[br] = med
    vehicle_values = np.array([vehicle_medians[br] for br in BIOREP_LABELS], dtype=float)
    if np.any(~np.isfinite(vehicle_values)) or np.any(vehicle_values <= 0):
        raise ValueError(f'Invalid Vehicle replicate medians: {vehicle_medians}')
    target = float(np.exp(np.median(np.log(vehicle_values))))
    normalization_rows = []
    factors = {}
    for cond in condition_defs:
        key = cond['key']
        factors[key] = {}
        for br in BIOREP_LABELS:
            raw_col = f'raw_rm__{key}__{br}'
            panel_median = float(metrics_df[raw_col].replace([np.inf, -np.inf], np.nan).dropna().median())
            if not np.isfinite(panel_median) or panel_median <= 0:
                raise ValueError(f"Invalid panel Rm median for condition={cond['name']}, {br}: {panel_median}")
            cf = float(target / panel_median)
            adjusted_col = f'adjusted_rm__{key}__{br}'
            metrics_df[adjusted_col] = metrics_df[raw_col] * cf
            factors[key][br] = cf
            adjusted_median = float(metrics_df[adjusted_col].replace([np.inf, -np.inf], np.nan).dropna().median())
            normalization_rows.append({'condition_name': cond['name'], 'condition_key': key, 'biological_replicate': br, 'panel_raw_rm_median': panel_median, 'vehicle_raw_rm_median_same_biorep': vehicle_medians[br], 'vehicle_derived_reference_rm': target, 'correction_factor': cf, 'panel_adjusted_rm_median': adjusted_median})
    return (target, vehicle_medians, factors, pd.DataFrame(normalization_rows))

def compute_raw_rm_cv(metrics_df, condition_defs):
    cv_by_condition = {}
    for cond in condition_defs:
        key = cond['key']
        cols = [f'raw_rm__{key}__{br}' for br in BIOREP_LABELS]
        values = metrics_df[cols].to_numpy(dtype=float)
        valid_n = np.isfinite(values).sum(axis=1)
        with np.errstate(divide='ignore', invalid='ignore'):
            cv = np.nanstd(values, axis=1, ddof=1) / np.nanmean(values, axis=1)
        cv = np.where(valid_n == len(BIOREP_LABELS), cv, np.nan)
        cv = np.where(np.isfinite(cv), cv, np.nan)
        series = pd.Series(cv, index=metrics_df.index, name=f'raw_rm_cv__{key}')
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
            cv = cv_by_condition[cond['key']]
            mask &= np.isfinite(cv) & (cv <= cutoff)
        rows.append({'cv_cutoff': float(cutoff), 'global_pass_count': int(mask.sum()), 'total_pqe_count': int(len(mask)), 'global_pass_percent': float(100.0 * mask.sum() / max(len(mask), 1))})
    return pd.DataFrame(rows)

def build_global_cv_mask(metrics_df, condition_defs, cv_by_condition, cv_cutoff):
    rows = []
    global_mask = pd.Series(True, index=metrics_df.index, dtype=bool)
    for cond in condition_defs:
        key = cond['key']
        cv = cv_by_condition[key].reindex(metrics_df.index)
        mask = np.isfinite(cv) & (cv <= cv_cutoff)
        mask = pd.Series(mask, index=metrics_df.index).fillna(False)
        metrics_df[f'raw_rm_cv_qc_pass__{key}'] = mask
        global_mask &= mask
        rows.append({'condition_name': cond['name'], 'condition_key': key, 'cv_cutoff': float(cv_cutoff), 'pass_count': int(mask.sum()), 'total_count': int(len(mask)), 'pass_percent': float(100.0 * mask.sum() / max(len(mask), 1)), 'median_raw_rm_cv': float(np.nanmedian(cv.values))})
    metrics_df['global_raw_rm_cv_qc_pass'] = global_mask
    global_summary = pd.DataFrame([{'mask': 'global_raw_rm_cv_qc_all_conditions', 'cv_cutoff': float(cv_cutoff), 'pass_count': int(global_mask.sum()), 'total_count': int(len(global_mask)), 'pass_percent': float(100.0 * global_mask.sum() / max(len(global_mask), 1))}])
    return (pd.DataFrame(rows), global_mask, global_summary)

def assess_distribution_normality(values, alpha=0.05):
    """Assess the mean-DeltaRm distribution using the original G2 rules."""
    vals = np.asarray(values, dtype=float)
    vals = vals[np.isfinite(vals)]
    n = int(vals.size)
    if n < 8:
        return (False, f'n={n} (<8): insufficient data, treated as NOT normal', 'insufficient_n', n)
    if n <= 50:
        stat, pval = stats.shapiro(vals)
        is_normal = bool(pval >= alpha)
        summary = f'Shapiro-Wilk: W={stat:.4f}, p={pval:.4g}' + (' -> approximately normal' if is_normal else ' -> NOT normal')
        return (is_normal, summary, 'shapiro', n)
    if n <= 300:
        mean_val = np.mean(vals)
        std_val = np.std(vals, ddof=1)
        if not np.isfinite(std_val) or std_val <= 0:
            return (False, f'KS skipped (std={std_val:.4g}), treated as NOT normal', 'ks_invalid_std', n)
        stat, pval = stats.kstest(vals, 'norm', args=(mean_val, std_val))
        is_normal = bool(pval >= alpha)
        summary = f'Kolmogorov-Smirnov: D={stat:.4f}, p={pval:.4g}' + (' -> approximately normal' if is_normal else ' -> NOT normal')
        return (is_normal, summary, 'ks', n)
    skew_val = stats.skew(vals)
    kurt_val = stats.kurtosis(vals, fisher=True)
    is_normal = bool(abs(skew_val) < NORMALITY_MAX_ABS_SKEW and abs(kurt_val) < NORMALITY_MAX_ABS_EXCESS_KURTOSIS)
    summary = f'Large sample ({n}): skew={skew_val:.2f}, excess_kurtosis={kurt_val:.2f}; rule=|skew|<{NORMALITY_MAX_ABS_SKEW:g} and |excess_kurtosis|<{NORMALITY_MAX_ABS_EXCESS_KURTOSIS:g}' + (' -> approximately normal' if is_normal else ' -> NOT normal')
    return (is_normal, summary, 'skew_kurtosis_rule', n)

def adjust_pvalues(pvalues, apply_bh):
    pvalues = np.asarray(pvalues, dtype=float)
    pvalues = np.where(np.isfinite(pvalues), pvalues, 1.0)
    if apply_bh:
        _, adjusted, _, _ = multipletests(pvalues, method='fdr_bh')
        return (adjusted, 'FDR_BH')
    return (pvalues.copy(), 'p_value')

def same_direction(delta_mat):
    delta_mat = np.asarray(delta_mat, dtype=float)
    return np.all(delta_mat > 0, axis=1) | np.all(delta_mat < 0, axis=1)

def evaluate_mean_delta_normality(metrics_df, exp_conditions, figures_dir, alpha):
    from .plotting import plot_mean_delta_normality
    rows = []
    all_normal = True
    for cond in exp_conditions:
        key = cond['key']
        col = f'mean_delta_rm__{key}'
        values = metrics_df[col].replace([np.inf, -np.inf], np.nan).dropna().astype(float)
        plot_mean_delta_normality(values, cond, figures_dir)
        is_normal, summary, method, n = assess_distribution_normality(values.values, alpha=alpha)
        rows.append({'condition_name': cond['name'], 'condition_key': key, 'variable': 'mean_delta_rm_across_biological_replicates', 'population': 'PQEs passing global raw-Rm CV QC', 'n': int(n), 'method': method, 'alpha': float(alpha), 'summary': summary, 'is_normal': bool(is_normal)})
        print(f"{cond['name']}: {summary}")
        if not is_normal:
            all_normal = False
    return (all_normal, pd.DataFrame(rows))

def fit_treatment_vs_vehicle_limma(metrics_df, exp_conditions, vehicle_key):
    """Fit a joint paired model and return moderated tests for Vehicle contrasts."""
    condition_keys = [cond['key'] for cond in exp_conditions] + [vehicle_key]
    columns = [f'adjusted_rm__{key}__{br}' for key in condition_keys for br in BIOREP_LABELS]
    r_code = '\nsuppressPackageStartupMessages(library(limma))\n\nargs <- commandArgs(trailingOnly = TRUE)\ncondition_count <- as.integer(args[1])\ndata <- read.csv("adjusted_rm.csv", check.names = FALSE,\n                 colClasses = c("character", rep("numeric", 3L * condition_count)))\npqe_id <- data[[1L]]\ny <- as.matrix(data[-1L])\nrownames(y) <- pqe_id\n\ncondition <- factor(rep(seq_len(condition_count), each = 3L))\nblock <- factor(rep(seq_len(3L), times = condition_count))\ndesign <- model.matrix(~ 0 + condition + block)\ntreatments <- seq_len(condition_count - 1L)\nbasis <- diag(ncol(design))\ncontrasts <- basis[, treatments, drop = FALSE] -\n    basis[, rep(condition_count, length(treatments)), drop = FALSE]\n\nfit <- lmFit(y, design)\nfit <- contrasts.fit(fit, contrasts)\nfit <- eBayes(fit, trend = FALSE, robust = FALSE)\n\nresults <- lapply(treatments, function(i) {\n    data.frame(\n        protein_quantitative_entity_id = pqe_id,\n        treatment_index = i,\n        t_statistic = fit$t[, i],\n        p_value = fit$p.value[, i]\n    )\n})\nwrite.csv(do.call(rbind, results), "limma_estimates.csv", row.names = FALSE)\n'
    rscript = os.environ.get('RSCRIPT') or 'Rscript'
    if os.path.dirname(rscript):
        rscript = os.path.abspath(os.path.expanduser(rscript))
    with tempfile.TemporaryDirectory(prefix='p2_limma_') as directory:
        temp_dir = Path(directory)
        metrics_df[columns].to_csv(temp_dir / 'adjusted_rm.csv')
        (temp_dir / 'fit_limma.R').write_text(r_code, encoding='utf-8')
        try:
            subprocess.run([rscript, '--vanilla', 'fit_limma.R', str(len(condition_keys))], cwd=temp_dir, check=True)
        except FileNotFoundError as exc:
            raise RuntimeError('Rscript was not found. Add Rscript to PATH or set RSCRIPT to its full path.') from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError('The limma fit failed. Check the R message above and verify that the selected R installation has the Bioconductor limma package.') from exc
        return pd.read_csv(temp_dir / 'limma_estimates.csv', dtype={'protein_quantitative_entity_id': str})

def run_limma_analysis(metrics_df, exp_conditions, vehicle_key, apply_bh, delta_threshold):
    estimates = fit_treatment_vs_vehicle_limma(metrics_df, exp_conditions, vehicle_key)
    results = {}
    for treatment_index, cond in enumerate(exp_conditions, start=1):
        key = cond['key']
        fit = estimates.loc[estimates['treatment_index'] == treatment_index]
        fit = fit.set_index('protein_quantitative_entity_id', verify_integrity=True)
        if set(fit.index) != set(metrics_df.index):
            raise ValueError(f'limma PQE IDs do not match the input for {key}.')
        fit = fit.reindex(metrics_df.index)
        pvals = fit['p_value'].to_numpy(dtype=float)
        tstats = fit['t_statistic'].to_numpy(dtype=float)
        if not (np.isfinite(pvals).all() and np.isfinite(tstats).all()):
            raise ValueError(f'limma returned non-finite statistics for {key}.')
        significance_values, significance_label = adjust_pvalues(pvals, apply_bh=apply_bh)
        delta_cols = [f'delta_rm__{key}__{br}' for br in BIOREP_LABELS]
        delta_mat = metrics_df[delta_cols].to_numpy(dtype=float)
        mean_delta = metrics_df[f'mean_delta_rm__{key}'].to_numpy(dtype=float)
        pass_direction = same_direction(delta_mat)
        pass_effect = np.isfinite(mean_delta) & (np.abs(mean_delta) > delta_threshold)
        pass_stat = np.isfinite(significance_values) & (significance_values < 0.05)
        work = pd.DataFrame(index=metrics_df.index)
        work['analysis_method'] = 'limma_joint_paired'
        work['inference_scope'] = 'matched_bioreplicates_with_empirical_bayes_across_pqes'
        work['condition_name'] = cond['name']
        work['condition_key'] = key
        work['vehicle_key'] = vehicle_key
        work['mean_delta_rm'] = mean_delta
        for br, col in zip(BIOREP_LABELS, delta_cols):
            work[f'delta_rm_{br.lower()}'] = metrics_df[col]
        work['t_statistic'] = tstats
        work['n_pairs_used'] = len(BIOREP_LABELS)
        work['p_value'] = pvals
        if apply_bh:
            work['FDR_BH'] = significance_values
        work['significance_metric'] = significance_label
        work['significance_value'] = significance_values
        work['same_direction_across_bioreps'] = pass_direction
        work['abs_mean_delta_rm_gt_threshold'] = pass_effect
        work['significant'] = pass_direction & pass_effect & pass_stat
        work['direction'] = np.where(work['significant'] & (work['mean_delta_rm'] > 0), 'up', np.where(work['significant'] & (work['mean_delta_rm'] < 0), 'down', 'not_significant'))
        work['delta_rm_sd_across_bioreps'] = np.nanstd(delta_mat, axis=1, ddof=1)
        results[key] = work
    return results
