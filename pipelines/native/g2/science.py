"""Scientific helpers extracted from the unchanged reference; no terminal input."""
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
plt.rcParams.update({'figure.dpi': 300})
PIPELINE_NAME = 'Branch06_G2'
PIPELINE_VERSION = 'refined-5.2-pqe-sitefirst-multisite-limma-right-samedirection'
DELTA_RM_THRESHOLD_DEFAULT = 0.1
NORMALITY_ALPHA_DEFAULT = 0.05
NORMALITY_MAX_ABS_SKEW = 2.0
NORMALITY_MAX_ABS_EXCESS_KURTOSIS = 7.0
REQUIRED_TMT_CHANNELS = (126, 127, 128, 129, 130, 131)
PROTEIN_QUANT_PROFILE_RTOL = 1e-08
PROTEIN_QUANT_PROFILE_ATOL = 1e-12
PROTEIN_GROUP_CANDIDATES = ('Protein Group', 'ProteinGroup', 'Protein_Group')
ACCESSION_CANDIDATES = ('Accession', 'Protein Accession')
PEPTIDE_CANDIDATES = ('Peptide', 'Peptide Sequence', 'Sequence')
METHOD_FORMULAS = {'protein_pqe_rm_rep1': 'Rm^PQE_{q,1} = I^PQE_{q,129} / I^PQE_{q,126}', 'protein_pqe_rm_rep2': 'Rm^PQE_{q,2} = I^PQE_{q,130} / I^PQE_{q,127}', 'protein_pqe_rm_rep3': 'Rm^PQE_{q,3} = I^PQE_{q,131} / I^PQE_{q,128}', 'normalization_median': 'M_i = median_q(Rm^PQE_{q,i}) over unique complete control PQEs', 'normalization_reference': 'T = exp(median_i(log(M_i)))', 'normalization_factor': 'CF_i = T / M_i', 'protein_pqe_rm_normalized': 'Rm^PQE_{q,i,norm} = Rm^PQE_{q,i} * CF_i', 'site_group_intensity': 'I^SG_{s,c} = sum_{e in E_s} I_{e,c}; each peptide_evidence_id contributes once', 'site_group_rm_rep1': 'Rm^SG_{s,1} = I^SG_{s,129} / I^SG_{s,126}', 'site_group_rm_rep2': 'Rm^SG_{s,2} = I^SG_{s,130} / I^SG_{s,127}', 'site_group_rm_rep3': 'Rm^SG_{s,3} = I^SG_{s,131} / I^SG_{s,128}', 'site_group_rm_normalized': 'Rm^SG_{s,i,norm} = Rm^SG_{s,i} * CF_i', 'protein_pqe_cv': 'CV^PQE_q = SD_i(Rm^PQE_{q,i}) / mean_i(Rm^PQE_{q,i}) using raw Rm', 'site_group_cv': 'CV^SG_s = SD_i(Rm^SG_{s,i}) / mean_i(Rm^SG_{s,i}) using raw Rm', 'delta_rm_replicate': 'DeltaRm_{s,i} = Rm^SG_{s,i,norm} - Rm^PQE_{q(s),i,norm}', 'delta_rm_mean': 'mean_DeltaRm_s = mean_i(DeltaRm_{s,i})', 'normality_population': 'D = {mean_DeltaRm_s : s in CV-qualified Site Groups}', 'large_sample_normality_rule': 'For n>300 mean-DeltaRm values: approximately normal only if abs(skewness)<2 and abs(excess_kurtosis)<7.', 'normality_role': 'descriptive QC only', 'statistical_model': 'limma lmFit(~0 + kind + block), contrast SG - matched PQE, eBayes(trend=FALSE, robust=FALSE)', 'p_value': 'P(T >= moderated t) using limma df.total, H1: SG > matched PQE', 'multiple_testing_unit': 'one hypothesis per jointly CV-qualified Site Group before direction or effect filtering'}

def stage(message):
    """Print a consistent stage message for local execution."""
    print(f'\n[Branch06_G2] {message}')

def build_output_dirs(work_dir):
    """Create a stable output layout instead of scattering files in cwd."""
    root = work_dir
    tables = os.path.join(root, 'tables')
    figures = os.path.join(root, 'figures')
    metadata = os.path.join(root, 'metadata')
    intermediate = os.path.join(root, 'intermediate')
    for path in (root, tables, figures, metadata, intermediate):
        os.makedirs(path, exist_ok=True)
    return (root, tables, figures, metadata, intermediate)

def write_json(data, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def contains_target_mass_shift(modifications, target=0.98, tolerance=0.01):
    """
    Return True when any modification annotation contains a numeric mass shift
    close to +0.98 Da. This is deliberately more tolerant than exact string
    matching, so forms such as '(+42.01)(+0.98)' or 'Deamidated(+0.984)' can be
    recognized when the +0.98-like value is attached to the N residue.
    """
    for mod in modifications:
        for token in re.findall('[+-]?\\d+(?:\\.\\d+)?', str(mod)):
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
        raise ValueError(f'Invalid Rm medians for normalization: {medians.to_dict()}')
    reference = float(np.exp(np.median(np.log(medians.values))))
    factors = reference / medians
    return (medians, reference, factors)

def coefficient_of_variation_from_raw_rm(df, rm_cols):
    """CV of raw Rm across biological replicates; normalization is not used."""
    mean_rm = df[rm_cols].mean(axis=1)
    sd_rm = df[rm_cols].std(axis=1, ddof=1)
    return sd_rm / mean_rm

def adjust_pvalues(pvalues, apply_bh):
    """Return the significance metric and its label (BH-FDR or raw p-value)."""
    pvalues = np.asarray(pvalues, dtype=float)
    if apply_bh:
        _, adjusted, _, _ = multipletests(pvalues, method='fdr_bh')
        return (adjusted, 'fdr_bh')
    return (pvalues.copy(), 'p_value')
PROTEIN_EXPORT_RENAME = {'Rm1': 'protein_pqe_rm_rep1_raw', 'Rm2': 'protein_pqe_rm_rep2_raw', 'Rm3': 'protein_pqe_rm_rep3_raw', 'Rm1_normalized': 'protein_pqe_rm_rep1_norm', 'Rm2_normalized': 'protein_pqe_rm_rep2_norm', 'Rm3_normalized': 'protein_pqe_rm_rep3_norm', 'mean_Rm_pqe_norm': 'protein_pqe_rm_norm_mean', 'CV_Rm_pqe_filtered': 'protein_pqe_rm_raw_cv', 'CV_Rm_pqe': 'protein_pqe_rm_raw_cv'}
SITE_EXPORT_RENAME = {'Rm_sg1': 'site_group_rm_rep1_raw', 'Rm_sg2': 'site_group_rm_rep2_raw', 'Rm_sg3': 'site_group_rm_rep3_raw', 'CV_Rm_sg_complete': 'site_group_rm_raw_cv', 'CV_Rm_sg_filtered': 'site_group_rm_raw_cv', 'Rm_sg1_norm': 'site_group_rm_rep1_norm', 'Rm_sg2_norm': 'site_group_rm_rep2_norm', 'Rm_sg3_norm': 'site_group_rm_rep3_norm', 'mean_Rm_sg_norm': 'site_group_rm_norm_mean', 'mean_Rm_pqe_norm': 'matched_pqe_rm_norm_mean', 'Rm_pqe1_norm_ref': 'matched_pqe_rm_rep1_norm', 'Rm_pqe2_norm_ref': 'matched_pqe_rm_rep2_norm', 'Rm_pqe3_norm_ref': 'matched_pqe_rm_rep3_norm', 'ΔRm_rep1': 'delta_rm_rep1', 'ΔRm_rep2': 'delta_rm_rep2', 'ΔRm_rep3': 'delta_rm_rep3', 'ΔRm': 'delta_rm_mean', 'Matched_PQE_CV': 'matched_pqe_rm_raw_cv', 'Rep_CV': 'representative_raw_rm_cv'}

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
        raise ValueError(f'Duplicate export columns after renaming: {duplicated}')
    out.to_csv(path, index=False)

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
        return ''
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)) and np.isfinite(value) and float(value).is_integer():
        return str(int(value))
    text = str(value).strip()
    if re.fullmatch('\\d+\\.0', text):
        text = text[:-2]
    return text

def resolve_column(df, candidates, label, required=True):
    """Resolve one semantic column without mixing Protein Group and Accession roles."""
    for candidate in candidates:
        if candidate in df.columns:
            return candidate
    if required:
        raise KeyError(f'Required {label} column not found. Expected one of: {list(candidates)}')
    return None

def reporter_channel_from_col(colname):
    """Return reporter channel number 126..131 when uniquely encoded in a column name."""
    matches = re.findall('(?<!\\d)(126|127|128|129|130|131)(?!\\d)', str(colname))
    unique = sorted(set((int(x) for x in matches)))
    if len(unique) == 1:
        return unique[0]
    return None

def detect_sample_channel_map(df):
    """
    Detect Sample N reporter columns and map them explicitly by reporter channel.

    This deliberately does not infer channel identity from column position.
    """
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
            raise ValueError(f"Duplicate reporter channel {channel} detected for Sample {sample_idx}: '{sample_map[sample_idx][channel]}' and '{col}'")
        sample_map[sample_idx][channel] = col
    if not sample_map:
        return ([], {})
    expected = set(REQUIRED_TMT_CHANNELS)
    for sample_idx, channel_map in sample_map.items():
        observed = set(channel_map)
        missing = sorted(expected - observed)
        extra = sorted(observed - expected)
        if missing or extra:
            raise ValueError(f'Sample {sample_idx} reporter-channel mapping is incomplete. Missing={missing}, unexpected={extra}. Expected exactly TMT 126, 127, 128, 129, 130, 131.')
    return (sorted(sample_map), sample_map)

def rename_sample_channels(df, sample_order, sample_channel_map, sample_names):
    """Rename sample reporter columns and return both ordered lists and channel maps."""
    if len(sample_order) != len(sample_names):
        raise ValueError('Sample-order and sample-name lengths do not match.')
    if any((not str(name).strip() for name in sample_names)):
        raise ValueError('Sample names cannot be empty.')
    if len(set(sample_names)) != len(sample_names):
        raise ValueError('Sample names must be unique.')
    invalid_names = [str(name) for name in sample_names if '/' in str(name) or '\\' in str(name)]
    if invalid_names:
        raise ValueError("Sample names must not contain path separators '/' or '\\': " + ', '.join(invalid_names))
    rename_map = {}
    sample_block_cols = {}
    sample_channel_cols = {}
    for sample_idx, sample_name in zip(sample_order, sample_names):
        sample_block_cols[sample_name] = []
        sample_channel_cols[sample_name] = {}
        for channel in REQUIRED_TMT_CHANNELS:
            old = sample_channel_map[sample_idx][channel]
            new = f'{sample_name} TMT-{channel}'
            rename_map[old] = new
            sample_block_cols[sample_name].append(new)
            sample_channel_cols[sample_name][channel] = new
    df = df.rename(columns=rename_map).copy()
    return (df, sample_block_cols, sample_channel_cols, rename_map)

def ensure_numeric_columns(df, columns, label):
    """Fail early when reporter-intensity columns contain non-numeric values."""
    out = df.copy()
    for col in columns:
        try:
            out[col] = pd.to_numeric(out[col], errors='raise')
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
    return bool(np.allclose(np.asarray(profile_a, dtype=float), np.asarray(profile_b, dtype=float), rtol=PROTEIN_QUANT_PROFILE_RTOL, atol=PROTEIN_QUANT_PROFILE_ATOL, equal_nan=True))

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
    pqe_df = pd.DataFrame(pqe_rows).reset_index(drop=True)
    membership_df = pd.DataFrame(membership_rows)
    return (pqe_df, membership_df)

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
            provenance_cols = [c for c in ['Source File', 'Scan', '#Feature'] if c in profile_group.columns]
            if provenance_cols:
                evidence_subgroups = profile_group.groupby(provenance_cols, dropna=False, sort=False)
            else:
                evidence_subgroups = [(None, profile_group)]
            for _, evidence_group in evidence_subgroups:
                yield (str(modified_peptide), profile_values, evidence_group)

def resolve_candidate_pqe_reference(candidate_accessions, accession_to_pqes, pqe_to_group):
    """
    Resolve candidate biological accessions to protein-table PQEs.

    A canonical reference exists only when every candidate accession is present
    in the protein quantification table and the union of their PQE assignments
    contains exactly one PQE.
    """
    candidate_accessions = sorted(set((str(x) for x in candidate_accessions if str(x))))
    candidate_pqes = set()
    missing_accessions = []
    for accession in candidate_accessions:
        pqes = accession_to_pqes.get(accession, set())
        if not pqes:
            missing_accessions.append(accession)
            continue
        candidate_pqes.update(pqes)
    candidate_pqes = sorted(candidate_pqes)
    candidate_groups = sorted(set((str(pqe_to_group[pqe]) for pqe in candidate_pqes if pqe in pqe_to_group)))
    if missing_accessions:
        status = 'missing_all_pqe_references' if not candidate_pqes else 'incomplete_missing_pqe_reference'
        canonical_pqe = ''
    elif len(candidate_pqes) == 1:
        status = 'unique_pqe'
        canonical_pqe = candidate_pqes[0]
    elif len(candidate_pqes) > 1:
        status = 'ambiguous_multiple_pqes'
        canonical_pqe = ''
    else:
        status = 'missing_all_pqe_references'
        canonical_pqe = ''
    return {'protein_reference_status': status, 'canonical_pqe_id': canonical_pqe, 'candidate_pqes': ';'.join(candidate_pqes), 'candidate_pqe_count': len(candidate_pqes), 'candidate_protein_groups': ';'.join(candidate_groups), 'candidate_protein_group_count': len(candidate_groups), 'unmatched_protein_reference_accessions': ';'.join(sorted(missing_accessions))}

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
    accession, site_text = str(label).rsplit(':N', 1)
    return (accession, int(site_text))

def build_site_motif(prot_dict, site_label, half_len):
    accession, site_pos = parse_site_label(site_label)
    sequence = prot_dict.get(accession, '')
    center = site_pos - 1
    chars = []
    for idx in range(center - half_len, center + half_len + 1):
        chars.append(sequence[idx] if 0 <= idx < len(sequence) else '-')
    return ''.join(chars)

def classify_raw_site_mapping(valid_occurrence_site_sets):
    """
    Classify one accession-expanded peptide row after FASTA/sequon validation.

    A row is an explicit multi-site peptide only when exactly one peptide occurrence
    in that accession yields two or more validated N(+0.98) sites. Multiple valid
    peptide occurrences are treated as mapping ambiguity even if the modified peptide
    itself contains more than one modified N.
    """
    valid_sets = [sorted(set(site_labels)) for site_labels in valid_occurrence_site_sets if site_labels]
    if len(valid_sets) != 1:
        return 'ambiguous_candidate_sites'
    if len(valid_sets[0]) == 1:
        return 'unique'
    return 'multi_site_same_peptide'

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
    candidate_sites = sorted(set((str(x) for x in candidate_sites if str(x))))
    candidate_accessions = sorted(set((str(x) for x in candidate_accessions if str(x))))
    if len(candidate_sites) == 1:
        return 'unique'
    row_statuses = set((str(x) for x in evidence_group['_row_mapping_status'].dropna().astype(str) if str(x)))
    has_explicit_multisite = 'multi_site_same_peptide' in row_statuses
    has_mapping_ambiguity = 'ambiguous_candidate_sites' in row_statuses
    if len(candidate_accessions) == 1 and row_statuses == {'multi_site_same_peptide'}:
        return 'multi_site_same_peptide'
    if has_explicit_multisite:
        return 'multi_site_with_candidate_ambiguity'
    if has_mapping_ambiguity or len(candidate_sites) > 1:
        return 'ambiguous_candidate_sites'
    return 'unique'

def classify_site_group_mapping_status(site_labels, supporting_statuses):
    """Summarize peptide-evidence mapping semantics at Site-Group level."""
    site_labels = [str(x) for x in site_labels if str(x)]
    statuses = set((str(x) for x in supporting_statuses if str(x)))
    if len(site_labels) == 1:
        return 'unique'
    if statuses == {'multi_site_same_peptide'}:
        return 'multi_site_same_peptide'
    if statuses & {'multi_site_same_peptide', 'multi_site_with_candidate_ambiguity'}:
        return 'multi_site_with_candidate_ambiguity'
    return 'ambiguous_candidate_sites'

def parse_peptide(peptide):
    """
    Strip modification annotations and return zero-based N positions carrying +0.98-like mass shifts.

    Malformed unmatched parentheses raise a clear error instead of risking a non-advancing loop.
    """
    peptide = str(peptide)
    n_positions = []
    bare_seq = ''
    i = 0
    while i < len(peptide):
        if peptide[i] == 'N':
            mods = []
            j = i + 1
            while j < len(peptide) and peptide[j] == '(':
                k = peptide.find(')', j)
                if k == -1:
                    raise ValueError(f'Malformed peptide modification annotation: {peptide}')
                mods.append(peptide[j + 1:k])
                j = k + 1
            if contains_target_mass_shift(mods, target=0.98, tolerance=0.01):
                n_positions.append(len(bare_seq))
            bare_seq += 'N'
            i = j
        elif peptide[i] == '(':
            k = peptide.find(')', i)
            if k == -1:
                raise ValueError(f'Malformed peptide modification annotation: {peptide}')
            i = k + 1
        else:
            bare_seq += peptide[i]
            i += 1
    return (bare_seq, n_positions)

def check_limma_runtime():
    """Check R and an actual moderated fit before processing large CSV/FASTA files."""
    rscript = os.environ.get('RSCRIPT') or 'Rscript'
    if os.path.dirname(rscript):
        rscript = os.path.abspath(os.path.expanduser(rscript))
    code = '\nsuppressPackageStartupMessages(library(limma))\nd <- matrix(c(1,2,3, 1,2,4, 4,1,3, 1,3,4), ncol=3, byrow=TRUE)\nfit <- eBayes(lmFit(d, matrix(1, nrow=3, ncol=1)))\nstopifnot(all(is.finite(fit$t)), all(fit$df.total > 0))\ncat(as.character(getRversion()), as.character(packageVersion("limma")), sep="|")\n'
    try:
        probe = subprocess.run([rscript, '--vanilla', '-e', code], check=True, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError('Cannot start Rscript. Install R and set RSCRIPT to the full Rscript executable path or add its directory to PATH. Restart the IDE or platform.') from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode('utf-8', errors='replace').strip()[-400:]
        raise RuntimeError("Rscript started but the limma check failed. In the same R installation run BiocManager::install('limma'). R message: " + detail) from exc
    versions = probe.stdout.decode('utf-8', errors='replace').strip().split('|')
    if len(versions) != 2:
        raise RuntimeError('Could not determine the R and limma versions. Check RSCRIPT.')
    return {'r_version': versions[0], 'limma_version': versions[1]}

def fit_site_groups_limma(frame):
    """One row per jointly CV-qualified Site Group, including all directions."""
    cols = [f'Rm_sg{i}_norm' for i in range(1, 4)] + [f'Rm_pqe{i}_norm_ref' for i in range(1, 4)]
    ids = frame['site_group_id']
    if ids.isna().any() or ids.astype(str).duplicated().any() or frame.empty:
        raise ValueError('G2 limma requires a nonempty set of unique Site Group IDs.')
    matrix = frame[cols].to_numpy(dtype=float)
    if not np.isfinite(matrix).all():
        raise ValueError('G2 limma requires three finite normalized SG/PQE pairs per Site Group.')
    r_code = '\nif (!requireNamespace("limma", quietly = TRUE))\n    stop("Install limma in this R installation with BiocManager::install(\'limma\').")\nsuppressPackageStartupMessages(library(limma))\nx <- read.csv("normalized_rm.csv", check.names=FALSE,\n              colClasses=c("character", rep("numeric", 6L)))\ny <- as.matrix(x[-1L])\nrownames(y) <- x[[1L]]\nkind <- factor(rep(c("SG", "PQE"), each=3L), levels=c("SG", "PQE"))\nblock <- factor(rep(1:3, times=2L))\ndesign <- model.matrix(~ 0 + kind + block)\ncontrast <- makeContrasts(SG_minus_PQE=kindSG-kindPQE, levels=design)\nfit <- contrasts.fit(lmFit(y, design), contrast)\nfit <- eBayes(fit, trend=FALSE, robust=FALSE)\nt_mod <- fit$t[,1L]\np_right <- pt(t_mod, df=fit$df.total, lower.tail=FALSE)\nout <- data.frame(site_group_id=rownames(y),\n                  limma_coefficient=fit$coefficients[,1L],\n                  limma_moderated_t=t_mod, limma_df_total=fit$df.total,\n                  p_value=p_right)\nwrite.csv(out, "estimates.csv", row.names=FALSE)\nwriteLines(c(as.character(getRversion()), as.character(packageVersion("limma"))),\n           "versions.txt")\n'
    rscript = os.environ.get('RSCRIPT') or 'Rscript'
    if os.path.dirname(rscript):
        rscript = os.path.abspath(os.path.expanduser(rscript))
    with tempfile.TemporaryDirectory(prefix='g2_limma_') as directory:
        temp_dir = Path(directory)
        frame[['site_group_id', *cols]].to_csv(temp_dir / 'normalized_rm.csv', index=False)
        (temp_dir / 'fit_limma.R').write_text(r_code, encoding='utf-8')
        try:
            subprocess.run([rscript, '--vanilla', 'fit_limma.R'], cwd=temp_dir, check=True)
        except FileNotFoundError as exc:
            raise RuntimeError('Rscript was not found. Add it to PATH or set RSCRIPT to its full path.') from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError('G2 limma fit failed. Check the R error above and verify the limma installation.') from exc
        estimates = pd.read_csv(temp_dir / 'estimates.csv', dtype={'site_group_id': str}, float_precision='round_trip').set_index('site_group_id', verify_integrity=True)
        r_version, limma_version = (temp_dir / 'versions.txt').read_text(encoding='utf-8').splitlines()
    if set(estimates.index) != set(ids.astype(str)):
        raise ValueError('limma Site Group IDs do not match the G2 input.')
    estimates = estimates.reindex(ids.astype(str)).reset_index(drop=True)
    if not np.isfinite(estimates.to_numpy(dtype=float)).all() or not estimates['p_value'].between(0, 1).all() or (estimates['limma_df_total'] <= 0).any():
        raise ValueError('Invalid limma output. Check the three pairs and residual variation.')
    if not np.allclose(estimates['limma_coefficient'], frame['ΔRm'], rtol=1e-09, atol=1e-12):
        raise ValueError('SG minus PQE contrast does not match the paired mean DeltaRm.')
    return (estimates, r_version, limma_version)

def assess_distribution_normality(values, alpha=0.05):
    """Assess normality with a sample-size-adaptive strategy."""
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
            return (False, f'Kolmogorov-Smirnov skipped (std={std_val:.4g}), treated as NOT normal', 'ks_invalid_std', n)
        stat, pval = stats.kstest(vals, 'norm', args=(mean_val, std_val))
        is_normal = bool(pval >= alpha)
        summary = f'Kolmogorov-Smirnov: D={stat:.4f}, p={pval:.4g}' + (' -> approximately normal' if is_normal else ' -> NOT normal')
        return (is_normal, summary, 'ks', n)
    skew_val = stats.skew(vals)
    kurt_val = stats.kurtosis(vals, fisher=True)
    is_normal = bool(abs(skew_val) < NORMALITY_MAX_ABS_SKEW and abs(kurt_val) < NORMALITY_MAX_ABS_EXCESS_KURTOSIS)
    summary = f'Large sample ({n}): skew={skew_val:.2f}, excess_kurtosis={kurt_val:.2f}; rule=|skew|<{NORMALITY_MAX_ABS_SKEW:g} and |excess_kurtosis|<{NORMALITY_MAX_ABS_EXCESS_KURTOSIS:g}' + (' -> approximately normal' if is_normal else ' -> NOT normal')
    return (is_normal, summary, 'skew_kurtosis_rule', n)

def pval_to_stars(p):
    if p < 0.001:
        return '***'
    if p < 0.01:
        return '**'
    if p < 0.05:
        return '*'
    return 'ns'
if __name__ == '__main__':
    print('Checking Rscript and Bioconductor limma...', check_limma_runtime())
