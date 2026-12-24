"""Stage 2/6 - PQE Rm calculation and Vehicle-anchored panel normalization. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.metrics = pd.DataFrame(index=state.pqe_complete['protein_quantitative_entity_id'].astype(str))
    state.metrics.index.name = 'protein_quantitative_entity_id'
    state.annotation_cols = ['protein_group_id', 'representative_uniprot_id', 'pqe_member_accessions', 'pqe_member_accession_count', 'protein_group_pqe_count']
    for state.col in state.annotation_cols:
        if state.col in state.pqe_complete.columns:
            state.metrics[state.col] = state.pqe_complete.set_index('protein_quantitative_entity_id')[state.col].reindex(state.metrics.index)
    for state.cond in state.condition_defs:
        state.key = state.cond['key']
        state.channel_map = state.condition_channel_cols[state.key]
        state.indexed = state.pqe_complete.set_index('protein_quantitative_entity_id')
        for state.br in BIOREP_LABELS:
            state.numerator, state.denominator = BIOREP_REPORTER_PAIRS[state.br]
            state.raw_rm = state.indexed[state.channel_map[state.numerator]] / state.indexed[state.channel_map[state.denominator]]
            state.metrics[f'raw_rm__{state.key}__{state.br}'] = state.raw_rm.replace([np.inf, -np.inf], np.nan).reindex(state.metrics.index)
    if state.metrics.filter(like='raw_rm__').isna().any().any():
        raise ValueError('Unexpected non-finite raw Rm after strict complete positive reporter filtering.')
    state.vehicle_reference, state.vehicle_medians, state.normalization_factors, state.normalization_df = compute_vehicle_anchored_panel_normalization(state.metrics, state.condition_defs, state.vehicle_key)
    for state.cond in state.exp_conditions:
        state.key = state.cond['key']
        state.delta_cols = []
        for state.br in BIOREP_LABELS:
            state.delta_col = f'delta_rm__{state.key}__{state.br}'
            state.metrics[state.delta_col] = state.metrics[f'adjusted_rm__{state.key}__{state.br}'] - state.metrics[f'adjusted_rm__{state.vehicle_key}__{state.br}']
            state.delta_cols.append(state.delta_col)
        state.metrics[f'mean_delta_rm__{state.key}'] = state.metrics[state.delta_cols].mean(axis=1)
    state.normalization_df.to_csv(os.path.join(state.tables_dir, '03_rm_normalization_factors.csv'), index=False)
    state.metrics.reset_index().to_csv(os.path.join(state.tables_dir, '04_pqe_rm_and_adjusted_rm_all_conditions.csv'), index=False)
    print(f'Vehicle condition: {state.vehicle_key}')
    print(f'Vehicle-derived common Rm reference T = {state.vehicle_reference:.6g}')
