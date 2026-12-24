"""Stage 3/6 - Raw-Rm biological-replicate CV QC. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.cv_by_condition = compute_raw_rm_cv(state.metrics, state.condition_defs)
    state.cv_preview = summarize_global_cv_pass(state.cv_by_condition, state.condition_defs, BIO_CV_PREVIEW_CANDIDATES)
    state.cv_preview.to_csv(os.path.join(state.tables_dir, '05_raw_rm_cv_cutoff_preview.csv'), index=False)
    plot_cv_distributions(state.metrics, state.condition_defs, state.figures_dir, DEFAULT_BIO_CV_QC_CUTOFF)
    print('\nGlobal raw-Rm CV-QC preview:')
    print(state.cv_preview.to_string(index=False))
    state.cv_cutoff = config.cv_threshold
    if state.cv_cutoff > 1:
        state.cv_cutoff = state.cv_cutoff / 100.0
    print(f'Using final raw-Rm CV threshold = {state.cv_cutoff:.3f} ({state.cv_cutoff * 100:.1f}%)')
    state.apply_bh = config.apply_bh
    print('Multiple-testing mode:', 'BH-FDR' if state.apply_bh else 'raw p-values (no BH correction)')
    state.cv_summary, state.global_cv_mask, state.global_cv_summary = build_global_cv_mask(state.metrics, state.condition_defs, state.cv_by_condition, state.cv_cutoff)
    state.cv_summary.to_csv(os.path.join(state.tables_dir, '06_raw_rm_cv_qc_summary_by_condition.csv'), index=False)
    state.global_cv_summary.to_csv(os.path.join(state.tables_dir, '06b_global_raw_rm_cv_qc_summary.csv'), index=False)
    plot_cv_distributions(state.metrics, state.condition_defs, state.figures_dir, state.cv_cutoff)
    state.metrics.reset_index().to_csv(os.path.join(state.tables_dir, '07_pqe_full_metrics_before_global_cv_subset.csv'), index=False)
    state.analysis_metrics = state.metrics.loc[state.global_cv_mask].copy()
    if state.analysis_metrics.empty:
        raise ValueError('No PQEs passed raw-Rm CV QC in all conditions.')
    state.analysis_metrics.reset_index().to_csv(os.path.join(state.tables_dir, f'08_pqes_global_raw_rm_cv_pass_{int(round(state.cv_cutoff * 100))}pct.csv'), index=False)
    print(f'Global raw-Rm CV QC retained {len(state.analysis_metrics)} / {len(state.metrics)} complete PQEs.')
