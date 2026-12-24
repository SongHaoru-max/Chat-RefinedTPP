"""Stage 7/10 - Joint Site Group / matched-PQE raw-Rm CV filtering. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.raw_thresh = str(config.cv_threshold).strip()
    try:
        state.cv_threshold = float(state.raw_thresh)
    except:
        raise ValueError('CV threshold must be a number like 40 or 0.4')
    if state.cv_threshold > 1:
        state.cv_threshold = state.cv_threshold / 100.0
    print(f'Using CV threshold = {state.cv_threshold:.3f} (i.e. {state.cv_threshold * 100:.1f}%)')
    state.apply_bh = config.apply_bh
    print('Multiple-testing mode:', 'BH-FDR' if state.apply_bh else 'raw p-values (no BH correction)')
    state.delta_rm_threshold = DELTA_RM_THRESHOLD_DEFAULT
    print(f'Mean DeltaRm effect-size threshold = {state.delta_rm_threshold:.3f}')
    state.site_cv_col = 'CV_Rm_sg_filtered'
    state.protein_cv_col = 'CV_Rm_pqe_filtered'
    state.missing = []
    if state.site_cv_col not in state.site_df_filtered.columns:
        state.missing.append(state.site_cv_col)
    if state.protein_cv_col not in state.df_control_filtered.columns:
        state.missing.append(state.protein_cv_col)
    if 'canonical_pqe_id' not in state.site_df_filtered.columns:
        state.missing.append('canonical_pqe_id (in site_df_filtered)')
    if 'protein_quantitative_entity_id' not in state.df_control_filtered.columns:
        state.missing.append('protein_quantitative_entity_id (in df_control_filtered)')
    if state.missing:
        raise KeyError(f'Required columns missing for CV filtering: {state.missing}')
    state.protein_cv_series = state.df_control_filtered.set_index('protein_quantitative_entity_id')[state.protein_cv_col]
    state.mapped_proteins = state.site_df_filtered['canonical_pqe_id'].isin(state.protein_cv_series.index)
    state.n_mapped = state.mapped_proteins.sum()
    state.n_total_sites = state.site_df_filtered.shape[0]
    print(f'Site table: {state.n_total_sites} Site Groups total. {state.n_mapped} have matching PQE CV.')
    state.site_df_filtered = state.site_df_filtered.copy()
    state.site_df_filtered['Matched_PQE_CV'] = state.site_df_filtered['canonical_pqe_id'].map(state.protein_cv_series)
    state.before_count = state.site_df_filtered.shape[0]
    state.pass_mask = state.site_df_filtered[state.site_cv_col].notna() & state.site_df_filtered['Matched_PQE_CV'].notna() & (state.site_df_filtered[state.site_cv_col] <= state.cv_threshold) & (state.site_df_filtered['Matched_PQE_CV'] <= state.cv_threshold)
    state.site_df_CV_pass = state.site_df_filtered.loc[state.pass_mask].copy()
    state.after_count = state.site_df_CV_pass.shape[0]
    print(f'CV filtering: retained {state.after_count} / {state.before_count} Site Groups ({(state.after_count / state.before_count * 100 if state.before_count > 0 else 0):.1f}%).')
    print(f'Site units with missing matched-PQE CV (excluded): {(~state.mapped_proteins).sum()}')
    state.cv_filtered_output = os.path.join(state.tables_dir, f'12_nglycosite_site_groups_cv_pass_{int(state.cv_threshold * 100)}pct.csv')
    export_csv(state.site_df_CV_pass, state.cv_filtered_output, SITE_EXPORT_RENAME)
    print(f'CV-filtered site table saved: {state.cv_filtered_output}')
    try:
        plt.figure(figsize=(6, 6))
        plt.scatter(state.site_df_filtered[state.site_cv_col], state.site_df_filtered['Matched_PQE_CV'], s=10, alpha=0.6)
        plt.axvline(state.cv_threshold, linestyle='--', linewidth=1, label=f'Site Group CV threshold ({state.cv_threshold:.2f})')
        plt.axhline(state.cv_threshold, linestyle='--', linewidth=1, label=f'PQE CV threshold ({state.cv_threshold:.2f})')
        plt.xlabel('Site Group CV (raw Rm)')
        plt.ylabel('Matched PQE CV (raw Rm)')
        plt.title(f'Site Group CV vs matched PQE CV (threshold {state.cv_threshold:.2f})')
        plt.legend(frameon=False, fontsize=8)
        plt.tight_layout()
        state.qc_plot_file = os.path.join(state.figures_dir, f'07_site_vs_protein_raw_rm_cv_{int(state.cv_threshold * 100)}pct.tiff')
        plt.savefig(state.qc_plot_file, dpi=300, format='tiff')
        plt.close()
        print(f'CV scatter plot saved: {state.qc_plot_file}')
    except Exception as e:
        print('Warning: failed to draw CV scatter plot:', e)
    state.kept_proteins = state.site_df_CV_pass['canonical_pqe_id'].nunique()
    print(f'Number of PQEs with ≥1 Site Group passing CV filter: {state.kept_proteins}')
