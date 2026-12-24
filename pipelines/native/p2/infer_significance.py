"""Stage 5/6 - Paired limma significance analysis versus Vehicle. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.delta_threshold = DEFAULT_DELTA_RM_THRESHOLD
    state.significance_label = 'FDR_BH' if state.apply_bh else 'p_value'
    state.analysis_mode = 'limma_joint_paired'
    state.result_by_condition = run_limma_analysis(state.analysis_metrics, state.exp_conditions, state.vehicle_key, apply_bh=state.apply_bh, delta_threshold=state.delta_threshold)
    state.long_results = []
    for state.cond in state.exp_conditions:
        state.key = state.cond['key']
        state.result = state.result_by_condition[state.key].copy()
        state.result.index.name = 'protein_quantitative_entity_id'
        state.annotation = state.analysis_metrics[state.annotation_cols].copy()
        state.result = state.annotation.join(state.result, how='right')
        state.result.reset_index().to_csv(os.path.join(state.tables_dir, f'11_pqe_significance_{state.key}.csv'), index=False)
        plot_volcano(state.result, state.cond, state.figures_dir, state.significance_label, state.delta_threshold)
        state.long_results.append(state.result.reset_index())
    state.all_contrasts = pd.concat(state.long_results, ignore_index=True, sort=False)
    state.all_contrasts.to_csv(os.path.join(state.tables_dir, '12_pqe_all_treatment_vs_vehicle_contrasts.csv'), index=False)
    state.differential = state.all_contrasts.loc[state.all_contrasts['significant'].astype(bool)].copy()
    state.differential.to_csv(os.path.join(state.tables_dir, '13_differential_pqes.csv'), index=False)
    state.full_wide = state.analysis_metrics.copy()
    state.full_wide['analysis_mode_global'] = state.analysis_mode
    for state.cond in state.exp_conditions:
        state.key = state.cond['key']
        state.result = state.result_by_condition[state.key]
        for state.col in state.result.columns:
            state.full_wide[f'STAT__{state.key}__{state.col}'] = state.result[state.col].reindex(state.full_wide.index)
    state.full_wide.reset_index().to_csv(os.path.join(state.tables_dir, '14_pqe_full_results_wide.csv'), index=False)
    state.significance_summary_rows = []
    for state.cond in state.exp_conditions:
        state.key = state.cond['key']
        state.result = state.result_by_condition[state.key]
        state.sig = state.result['significant'].astype(bool)
        state.significance_summary_rows.append({'condition_name': state.cond['name'], 'condition_key': state.key, 'vehicle_key': state.vehicle_key, 'analysis_mode': state.analysis_mode, 'tested_pqe_count': int(len(state.result)), 'significant_pqe_count': int(state.sig.sum()), 'significant_up_count': int((state.sig & (state.result['mean_delta_rm'] > 0)).sum()), 'significant_down_count': int((state.sig & (state.result['mean_delta_rm'] < 0)).sum()), 'delta_rm_threshold': float(state.delta_threshold), 'significance_metric': state.significance_label, 'significance_cutoff': 0.05})
    state.significance_summary = pd.DataFrame(state.significance_summary_rows)
    state.significance_summary.to_csv(os.path.join(state.tables_dir, '15_significance_summary.csv'), index=False)
