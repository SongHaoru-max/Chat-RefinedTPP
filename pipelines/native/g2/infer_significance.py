"""Stage 9/10 - Paired limma, right-tailed SG vs matched PQE. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.site_df_final = state.site_df_CV_pass.copy().reset_index(drop=True)
    state.estimates, state.r_version, state.limma_version = fit_site_groups_limma(state.site_df_final)
    for state.estimate_name in state.estimates.columns:
        state.site_df_final[state.estimate_name] = state.estimates[state.estimate_name].to_numpy()
    state.pvals = state.site_df_final['p_value'].to_numpy(dtype=float)
    state.significance_values, state.significance_label = adjust_pvalues(state.pvals, apply_bh=state.apply_bh)
    state.site_df_final['Analysis_method'] = 'limma_paired_right_tailed_normalized_rm'
    state.site_df_final['Inference_scope'] = 'within_site_matched_pqe'
    state.site_df_final['Paired_test'] = 'limma_moderated_t_right'
    state.site_df_final['Multiple_testing'] = 'BH' if state.apply_bh else 'none'
    state.site_df_final['n_pairs_used'] = 3
    print(f'R {state.r_version} / limma {state.limma_version}: SG > matched PQE, {len(state.pvals)} Site Groups')
    if state.apply_bh:
        state.site_df_final['FDR_BH'] = state.significance_values
    state.site_df_final['Significance_metric'] = 'FDR_BH' if state.apply_bh else 'p_value'
    state.site_df_final['Significance_value'] = state.significance_values
    state.site_df_final['Mean_DeltaRm'] = state.site_df_final['ΔRm']
    state.site_df_final['Mean_DeltaRm_gt_threshold'] = state.site_df_final['ΔRm'] > state.delta_rm_threshold
    state.site_df_final['Same_positive_direction_across_reps'] = (state.site_df_final[state.delta_rep_cols].to_numpy(dtype=float) > 0).all(axis=1)
    state.site_df_final['DeltaRm_SD_across_reps'] = state.site_df_final[state.delta_rep_cols].std(axis=1, ddof=1)
    state.site_df_final['Significant'] = state.site_df_final['Same_positive_direction_across_reps'] & state.site_df_final['Mean_DeltaRm_gt_threshold'] & (state.site_df_final['Significance_value'] < 0.05)
    state.limma_output_file = os.path.join(state.tables_dir, '14_nglycosite_site_groups_significance_limma.csv')
    export_csv(state.site_df_final, state.limma_output_file, SITE_EXPORT_RENAME)
    print(f'Right-tailed paired limma results saved: {state.limma_output_file}')
    print(f"Significant up-stabilized Site Groups (all three replicate DeltaRm>0 required): {int(state.site_df_final['Significant'].sum())}")
    state.hit_df = state.site_df_final.loc[state.site_df_final['Significant']].copy()
    state.top_n = min(25, state.hit_df.shape[0])
    state.top_df = state.hit_df.sort_values('ΔRm', ascending=False, kind='stable').head(state.top_n).reset_index(drop=True)
    if state.top_n == 0:
        print('No significant hits: skipping the Top-25 hit boxplot.')
        state.stale_top25 = os.path.join(state.figures_dir, '13_top25_sites_normalized_rm_limma.tiff')
        if os.path.exists(state.stale_top25):
            os.remove(state.stale_top25)
    if state.top_n > 0:
        state.ncols = 5
        state.nrows = int(np.ceil(state.top_n / state.ncols))
        state.fig, state.axes = plt.subplots(state.nrows, state.ncols, figsize=(state.ncols * 3.0, state.nrows * 3.0), squeeze=False)
        state.axes = state.axes.flatten()
        state.rng = np.random.default_rng(2026)
        for state.i, (state._, state.row) in enumerate(state.top_df.iterrows()):
            state.ax = state.axes[state.i]
            state.protein_rm_norm = np.array([state.row['Rm_pqe1_norm_ref'], state.row['Rm_pqe2_norm_ref'], state.row['Rm_pqe3_norm_ref']], dtype=float)
            state.glycosite_rm_norm = np.array([state.row['Rm_sg1_norm'], state.row['Rm_sg2_norm'], state.row['Rm_sg3_norm']], dtype=float)
            state.ax.boxplot([state.protein_rm_norm], positions=[1], widths=0.5, showfliers=False, patch_artist=True, boxprops=dict(facecolor='#4C78A8', alpha=0.35), medianprops=dict(color='#4C78A8'), whiskerprops=dict(color='#4C78A8'), capprops=dict(color='#4C78A8'))
            state.ax.boxplot([state.glycosite_rm_norm], positions=[2], widths=0.5, showfliers=False, patch_artist=True, boxprops=dict(facecolor='#F58518', alpha=0.35), medianprops=dict(color='#F58518'), whiskerprops=dict(color='#F58518'), capprops=dict(color='#F58518'))
            state.x1 = 1 + state.rng.normal(0, 0.04, size=len(state.protein_rm_norm))
            state.x2 = 2 + state.rng.normal(0, 0.04, size=len(state.glycosite_rm_norm))
            state.ax.scatter(state.x1, state.protein_rm_norm, s=16, color='#4C78A8', zorder=3)
            state.ax.scatter(state.x2, state.glycosite_rm_norm, s=16, color='#F58518', zorder=3)
            state.combined = np.concatenate([state.protein_rm_norm, state.glycosite_rm_norm])
            state.y_min = np.nanmin(state.combined)
            state.y_max = np.nanmax(state.combined)
            state.y_span = state.y_max - state.y_min if state.y_max > state.y_min else 1.0
            state.y_text = state.y_max + 0.18 * state.y_span
            state.ax.plot([1, 2], [state.y_text, state.y_text], color='black', linewidth=0.8)
            state.star = pval_to_stars(state.row['Significance_value'])
            state.stat_name = 'FDR' if state.apply_bh else 'p'
            state.ax.text(1.5, state.y_text + 0.03 * state.y_span, f"{state.stat_name}={state.row['Significance_value']:.2e} {state.star}", ha='center', va='bottom', fontsize=7)
            state.site_label = str(state.row.get('candidate_sites', state.row.get('site_group_id', 'site_group')))
            if len(state.site_label) > 42:
                state.site_label = state.site_label[:39] + '...'
            state.ax.set_title(state.site_label, fontsize=7)
            state.ax.set_xticks([1, 2])
            state.ax.set_xticklabels(['Matched PQE', 'Site Group'], fontsize=7)
            state.ax.tick_params(axis='y', labelsize=7)
            state.ax.set_ylabel('Normalized Rm', fontsize=7)
        for state.j in range(state.top_n, len(state.axes)):
            state.axes[state.j].axis('off')
        plt.tight_layout()
        state.top25_plot = os.path.join(state.figures_dir, '13_top25_sites_normalized_rm_limma.tiff')
        plt.savefig(state.top25_plot, dpi=300, format='tiff')
        plt.close()
        print(f'Top-{state.top_n} significant hits ranked by mean DeltaRm: {state.top25_plot}')
    state.volcano_df = state.site_df_final.copy()
    state.volcano_df['neglog10Stat'] = -np.log10(np.clip(state.volcano_df['Significance_value'].values, 1e-300, None))
    state.up_mask = state.volcano_df['Significant']
    state.other_mask = ~state.up_mask
    plt.figure(figsize=(6, 5))
    plt.scatter(state.volcano_df.loc[state.other_mask, 'ΔRm'], state.volcano_df.loc[state.other_mask, 'neglog10Stat'], s=14, color='grey', alpha=0.6)
    plt.scatter(state.volcano_df.loc[state.up_mask, 'ΔRm'], state.volcano_df.loc[state.up_mask, 'neglog10Stat'], s=18, color='red', alpha=0.85, label='Up & significant')
    plt.axvline(state.delta_rm_threshold, color='red', linestyle='--', linewidth=1)
    plt.axhline(-np.log10(0.05), color='black', linestyle='--', linewidth=1)
    plt.xlabel('Mean DeltaRm')
    plt.ylabel('-log10(FDR_BH)' if state.apply_bh else '-log10(p-value)')
    plt.title(f"Volcano-like plot (right-tailed limma, {('BH' if state.apply_bh else 'no BH')})")
    plt.legend(frameon=False, fontsize=8)
    plt.tight_layout()
    state.volcano_plot = os.path.join(state.figures_dir, '14_volcano_limma.tiff')
    plt.savefig(state.volcano_plot, dpi=300, format='tiff')
    plt.close()
    print(f'Volcano-like plot saved: {state.volcano_plot}')
