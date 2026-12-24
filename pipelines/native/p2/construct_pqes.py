"""Stage 1/6 - Protein quantitative evidence / PQE construction and completeness QC. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.file_path = normalize_path(str(inputs['protein']).strip())
    if not os.path.exists(state.file_path):
        raise FileNotFoundError(state.file_path)
    state.work_dir = os.path.dirname(state.file_path)
    state.output_root, state.tables_dir, state.figures_dir, state.metadata_dir, state.intermediate_dir = build_output_dirs(str(output_dir))
    state.df_raw = pd.read_csv(state.file_path)
    state.protein_group_col = resolve_column(state.df_raw, PROTEIN_GROUP_CANDIDATES, 'Protein Group')
    state.accession_col = resolve_column(state.df_raw, ACCESSION_CANDIDATES, 'protein Accession')
    state.df_raw = state.df_raw.copy()
    state.df_raw['protein_group_id'] = state.df_raw[state.protein_group_col].apply(canonical_group_id)
    state.df_raw['uniprot_id'] = state.df_raw[state.accession_col].apply(canonical_protein_id)
    if (state.df_raw['protein_group_id'] == '').any():
        raise ValueError('Empty Protein Group identifiers detected in protein CSV.')
    if (state.df_raw['uniprot_id'] == '').any():
        raise ValueError('Empty/invalid Accession identifiers detected in protein CSV.')
    state.sample_order, state.sample_channel_map = detect_sample_channel_map(state.df_raw)
    if not state.sample_order:
        raise ValueError('Could not detect PEAKS Sample N reporter columns. P2 requires explicit Sample N and TMT126-131 raw reporter headers.')
    state.condition_defs = [{'sample_idx': int(s), 'name': config.protein_samples[str(s)], 'key': make_safe_key(config.protein_samples[str(s)])} for s in state.sample_order]
    state.df_raw, state.condition_block_cols, state.condition_channel_cols, state.protein_col_map = rename_sample_channels(state.df_raw, state.sample_order, state.sample_channel_map, state.condition_defs)
    state.all_reporter_cols = [c for cond in state.condition_defs for c in state.condition_block_cols[cond['key']]]
    state.df_raw = ensure_numeric_columns(state.df_raw, state.all_reporter_cols, 'protein reporter intensity')
    state.pqe_df_all, state.pqe_member_map = build_protein_quantitative_entities(state.df_raw, group_col='protein_group_id', accession_col=state.accession_col, reporter_cols=state.all_reporter_cols)
    if state.pqe_df_all.empty:
        raise ValueError('No Protein Quantitative Entities could be constructed from protein CSV.')
    state.pqe_member_map.to_csv(os.path.join(state.tables_dir, '00_protein_quantitative_entity_member_map.csv'), index=False)
    state.protein_group_pqe_summary = state.pqe_member_map.groupby('protein_group_id').agg(member_accession_count=('uniprot_id', 'nunique'), protein_quantitative_entity_count=('protein_quantitative_entity_id', 'nunique')).reset_index()
    state.protein_group_pqe_summary.to_csv(os.path.join(state.tables_dir, '00b_protein_group_pqe_summary.csv'), index=False)
    state.unique_col = detect_unique_col(state.df_raw)
    state.min_unique_peptides = None
    if state.unique_col is not None:
        state.df_raw[state.unique_col] = pd.to_numeric(state.df_raw[state.unique_col], errors='raise')
        state.raw_min_unique = str(config.min_unique_peptides).strip()
        state.min_unique_peptides = 1 if state.raw_min_unique == '' else int(state.raw_min_unique)
        if state.min_unique_peptides < 0:
            raise ValueError('Minimum unique-peptide count cannot be negative.')
        state.unique_pass = state.df_raw[state.unique_col] >= state.min_unique_peptides
    else:
        state.unique_pass = pd.Series(True, index=state.df_raw.index)
        print('No unique peptide column detected; unique-peptide eligibility filtering skipped.')
    state.eligible_source_indices = set(state.df_raw.index[state.unique_pass].astype(int))
    state.eligible_pqe_ids = set(state.pqe_member_map.loc[state.pqe_member_map['source_row_index'].isin(state.eligible_source_indices), 'protein_quantitative_entity_id'].astype(str))
    state.pqe_df = state.pqe_df_all.loc[state.pqe_df_all['protein_quantitative_entity_id'].astype(str).isin(state.eligible_pqe_ids)].copy()
    if state.pqe_df.empty:
        raise ValueError('No PQEs remain after unique-peptide eligibility filtering.')
    print(f'Raw PEAKS protein rows: {len(state.df_raw)}')
    print(f"Unique PEAKS Protein Groups: {state.df_raw['protein_group_id'].nunique()}")
    print(f'PQEs before unique-peptide filtering: {len(state.pqe_df_all)}')
    print(f'PQEs after unique-peptide filtering: {len(state.pqe_df)}')
    print(f"Protein Groups containing >1 distinct quantitative profile: {int((state.protein_group_pqe_summary['protein_quantitative_entity_count'] > 1).sum())}")
    state.per_condition_sets = {}
    state.completeness_rows = []
    state.strict_mask = pd.Series(True, index=state.pqe_df.index, dtype=bool)
    for state.cond in state.condition_defs:
        state.key = state.cond['key']
        state.cols = state.condition_block_cols[state.key]
        state.quantified_any = reporter_quantified_mask(state.pqe_df, state.cols).any(axis=1)
        state.complete = reporter_quantified_mask(state.pqe_df, state.cols).all(axis=1)
        state.per_condition_sets[state.key] = set(state.pqe_df.loc[state.quantified_any, 'protein_quantitative_entity_id'].astype(str))
        state.strict_mask &= state.complete
        state.completeness_rows.append({'condition_name': state.cond['name'], 'condition_key': state.key, 'pqe_quantified_any_channel_count': int(state.quantified_any.sum()), 'pqe_complete_all_six_channels_count': int(state.complete.sum()), 'total_eligible_pqe_count': int(len(state.pqe_df))})
    plot_quantification_overlap(state.per_condition_sets, state.condition_defs, state.figures_dir)
    state.pqe_complete = state.pqe_df.loc[state.strict_mask].copy()
    if state.pqe_complete.empty:
        raise ValueError('No PQEs have complete positive quantification in all channels of all conditions.')
    pd.DataFrame(state.completeness_rows).to_csv(os.path.join(state.tables_dir, '01_condition_quantification_completeness_summary.csv'), index=False)
    state.pqe_complete.to_csv(os.path.join(state.tables_dir, '02_all_conditions_pqes_complete_quantification.csv'), index=False)
    print(f'Strict all-condition/all-channel completeness retained {len(state.pqe_complete)} / {len(state.pqe_df)} eligible PQEs.')
    state.vehicle_key = next((c['key'] for c in state.condition_defs if c['name'] == config.vehicle))
    state.exp_conditions = [c for c in state.condition_defs if c['key'] != state.vehicle_key]
    if not state.exp_conditions:
        raise ValueError('At least one non-Vehicle treatment condition is required.')
