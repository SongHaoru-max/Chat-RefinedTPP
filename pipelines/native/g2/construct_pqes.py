"""Stage 1/10 - Protein quantitative evidence / PQE QC. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.file = os.path.abspath(normalize_path(str(inputs['protein']).strip()))
    if not os.path.exists(state.file):
        raise FileNotFoundError(state.file)
    state.work_dir = os.path.dirname(state.file)
    state.output_root, state.tables_dir, state.figures_dir, state.metadata_dir, state.intermediate_dir = build_output_dirs(str(output_dir))
    state.df_raw = pd.read_csv(state.file)
    state.protein_group_col = resolve_column(state.df_raw, PROTEIN_GROUP_CANDIDATES, 'Protein Group')
    state.accession_col = resolve_column(state.df_raw, ACCESSION_CANDIDATES, 'protein Accession')
    state.df_raw = state.df_raw.copy()
    state.df_raw['protein_group_id'] = state.df_raw[state.protein_group_col].apply(canonical_group_id)
    state.df_raw['uniprot_id'] = state.df_raw[state.accession_col].apply(canonical_protein_id)
    if (state.df_raw['protein_group_id'] == '').any():
        raise ValueError('Empty Protein Group identifiers detected in protein CSV.')
    if (state.df_raw['uniprot_id'] == '').any():
        raise ValueError('Empty/invalid Accession identifiers detected in protein CSV.')
    state.sample_order, state.protein_sample_channel_map = detect_sample_channel_map(state.df_raw)
    if not state.sample_order:
        raise ValueError('Could not detect PEAKS Sample N reporter columns in the protein CSV. For deterministic G2 analysis, columns must explicitly encode Sample N and TMT 126-131; positional fallback grouping has been removed.')
    state.sample_names = [str(config.protein_samples[str(s)]).strip() for s in state.sample_order]
    if any((not name for name in state.sample_names)):
        raise ValueError('Sample names cannot be empty.')
    state.df_raw, state.sample_block_cols, state.sample_channel_cols, state.protein_col_map = rename_sample_channels(state.df_raw, state.sample_order, state.protein_sample_channel_map, state.sample_names)
    state.all_reporter_cols = [c for cols in state.sample_block_cols.values() for c in cols]
    state.df_raw = ensure_numeric_columns(state.df_raw, state.all_reporter_cols, 'protein reporter intensity')
    state.pqe_df_all, state.protein_pqe_member_map = build_protein_quantitative_entities(state.df_raw, group_col='protein_group_id', accession_col=state.accession_col, reporter_cols=state.all_reporter_cols)
    if state.pqe_df_all.empty:
        raise ValueError('No Protein Quantitative Entities could be constructed from protein CSV.')
    state.protein_pqe_member_map.to_csv(os.path.join(state.tables_dir, '00_protein_quantitative_entity_member_map.csv'), index=False)
    state.protein_group_pqe_summary = state.protein_pqe_member_map.groupby('protein_group_id').agg(member_accession_count=('uniprot_id', 'nunique'), protein_quantitative_entity_count=('protein_quantitative_entity_id', 'nunique')).reset_index()
    state.protein_group_pqe_summary.to_csv(os.path.join(state.tables_dir, '00b_protein_group_pqe_summary.csv'), index=False)
    state.unique_col_candidates = ['#Unique', '#Unique Peptides', 'Unique']
    state.unique_header_lookup = {re.sub('\\s+', '', str(c)).casefold(): c for c in state.df_raw.columns}
    state.unique_col = next((state.unique_header_lookup[re.sub('\\s+', '', candidate).casefold()] for candidate in state.unique_col_candidates if re.sub('\\s+', '', candidate).casefold() in state.unique_header_lookup), None)
    state.min_unique_peptides = None
    if state.unique_col:
        print(f'Unique peptide count column detected: {state.unique_col!r}')
        state.df_raw[state.unique_col] = pd.to_numeric(state.df_raw[state.unique_col], errors='raise')
        state.raw_min_unique = str(config.min_unique_peptides).strip()
        state.min_unique_peptides = 1 if state.raw_min_unique == '' else int(state.raw_min_unique)
        if state.min_unique_peptides < 0:
            raise ValueError('Minimum unique-peptide count cannot be negative.')
        state.unique_pass = state.df_raw[state.unique_col] >= state.min_unique_peptides
    else:
        state.unique_pass = pd.Series(True, index=state.df_raw.index)
        print('No unique peptide column detected; unique-peptide filtering skipped.')
    state.eligible_source_indices = set(state.df_raw.index[state.unique_pass].astype(int))
    state.eligible_pqe_ids = set(state.protein_pqe_member_map.loc[state.protein_pqe_member_map['source_row_index'].isin(state.eligible_source_indices), 'protein_quantitative_entity_id'].astype(str))
    state.df = state.pqe_df_all.loc[state.pqe_df_all['protein_quantitative_entity_id'].astype(str).isin(state.eligible_pqe_ids)].copy()
    if state.df.empty:
        raise ValueError('No Protein Quantitative Entities remain after the unique-peptide filter.')
    print(f'Raw PEAKS protein rows: {len(state.df_raw)}')
    print(f"Unique PEAKS Protein Groups represented: {state.df_raw['protein_group_id'].nunique()}")
    print(f'Protein Quantitative Entities before unique-peptide filtering: {len(state.pqe_df_all)}')
    print(f'Protein Quantitative Entities after unique-peptide filtering: {len(state.df)}')
    print(f"Unique member UniProt accessions: {state.protein_pqe_member_map['uniprot_id'].nunique()}")
    print(f"Protein Groups containing >1 distinct quantitative profile: {int((state.protein_group_pqe_summary['protein_quantitative_entity_count'] > 1).sum())}")
    state.quantified_any = reporter_quantified_mask(state.df, state.all_reporter_cols).any(axis=1)
    print(f'PQEs quantified in any reporter channel: {int(state.quantified_any.sum())}')
    state.per_sample_sets = {}
    for state.sample in state.sample_names:
        state.cols = state.sample_block_cols[state.sample]
        state.sample_quantified_any = reporter_quantified_mask(state.df, state.cols).any(axis=1)
        state.per_sample_sets[state.sample] = set(state.df.loc[state.sample_quantified_any, 'protein_quantitative_entity_id'].astype(str))
    state.num_samples = len(state.sample_names)
    if state.num_samples > 1:
        if state.num_samples <= 3:
            plt.figure(figsize=(6, 6))
            if state.num_samples == 2:
                venn2([state.per_sample_sets[s] for s in state.sample_names], set_labels=state.sample_names)
            else:
                venn3([state.per_sample_sets[s] for s in state.sample_names], set_labels=state.sample_names)
            plt.title('Quantified Protein Quantitative Entities (PQEs)')
            plt.savefig(os.path.join(state.figures_dir, '01_pqe_quantification_overlap.tiff'), dpi=300)
            plt.close()
        elif from_contents is None or UpSet is None:
            import warnings
            warnings.warn('Optional G2 overlap plot skipped: install upsetplot for more than three protein samples.', RuntimeWarning)
        else:
            state.upset_data = from_contents(state.per_sample_sets)
            plt.figure(figsize=(8, 6))
            UpSet(state.upset_data, show_counts=True).plot()
            plt.savefig(os.path.join(state.figures_dir, '01_pqe_quantification_overlap_upset.tiff'), dpi=300)
            plt.close()
    state.strict_mask = pd.Series(True, index=state.df.index, dtype=bool)
    for state.sample in state.sample_names:
        state.sample_complete = reporter_quantified_mask(state.df, state.sample_block_cols[state.sample]).all(axis=1)
        state.strict_mask &= state.sample_complete
    state.df_strict = state.df.loc[state.strict_mask].copy()
    for state.sample in state.sample_names:
        state.sample_complete = reporter_quantified_mask(state.df, state.sample_block_cols[state.sample]).all(axis=1)
        state.n_complete = int(state.sample_complete.sum())
        print(f'Sample {state.sample}: {state.n_complete} PQEs fully quantified in all six channels')
    state.control_sample = next((s for s in state.sample_names if 'control' in s.lower()), state.sample_names[0])
    state.control_cols = state.sample_block_cols[state.control_sample]
    state.control_complete_mask = reporter_quantified_mask(state.df, state.control_cols).all(axis=1)
    state.df_control_complete = state.df.loc[state.control_complete_mask].copy()
    state.df_control_complete.to_csv(os.path.join(state.tables_dir, '01_control_pqes_complete_quantification.csv'), index=False)
    state.df_strict.to_csv(os.path.join(state.tables_dir, '02_all_samples_pqes_complete_quantification.csv'), index=False)
    print('TMT Protein Quantitative Entity QC completed.')
