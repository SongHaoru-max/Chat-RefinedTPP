"""Stage 8/10 - Mean DeltaRm population distribution and normality diagnostics (QC only). Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.delta_rep_cols = ['ΔRm_rep1', 'ΔRm_rep2', 'ΔRm_rep3']
    state.missing_delta_cols = [c for c in state.delta_rep_cols + ['ΔRm'] if c not in state.site_df_CV_pass.columns]
    if state.missing_delta_cols:
        raise KeyError(f'Required DeltaRm columns missing: {state.missing_delta_cols}')
    state.mean_delta_rm_for_plot = state.site_df_CV_pass['ΔRm'].replace([np.inf, -np.inf], np.nan).dropna().astype(float)
    if state.mean_delta_rm_for_plot.empty:
        raise ValueError('No finite mean DeltaRm values remain after CV QC.')
    plt.figure(figsize=(6, 4))
    sns.histplot(state.mean_delta_rm_for_plot, kde=True, color='#A7AED2', bins=30)
    plt.title('Mean DeltaRm Distribution (Site Groups passed CV QC)')
    plt.xlabel('Mean DeltaRm across biological replicates')
    plt.ylabel('Count')
    plt.tight_layout()
    plt.savefig(os.path.join(state.figures_dir, '08_mean_delta_rm_histogram.tiff'), format='tiff', dpi=300)
    plt.close()
    plt.figure(figsize=(6, 4))
    sm.qqplot(state.mean_delta_rm_for_plot, line='s')
    plt.title('Mean DeltaRm Q-Q Plot')
    plt.tight_layout()
    plt.savefig(os.path.join(state.figures_dir, '09_mean_delta_rm_qqplot.tiff'), format='tiff', dpi=300)
    plt.close()
    plt.figure(figsize=(6, 4))
    sm.ProbPlot(state.mean_delta_rm_for_plot).ppplot(line='45')
    plt.title('Mean DeltaRm P-P Plot')
    plt.tight_layout()
    plt.savefig(os.path.join(state.figures_dir, '10_mean_delta_rm_ppplot.tiff'), format='tiff', dpi=300)
    plt.close()
    state.mean_delta_is_normal, state.normality_result, state.method_used, state.n_used = assess_distribution_normality(state.mean_delta_rm_for_plot.values, alpha=NORMALITY_ALPHA_DEFAULT)
    state.normality_df = pd.DataFrame([{'variable': 'mean_DeltaRm_across_biological_replicates', 'population': 'CV-qualified Site Groups', 'role': 'diagnostic_only', 'n': state.n_used, 'method': state.method_used, 'summary': state.normality_result, 'is_normal': state.mean_delta_is_normal}])
    state.normality_outfile = os.path.join(state.tables_dir, '13_mean_delta_rm_population_normality_summary.csv')
    state.normality_df.to_csv(state.normality_outfile, index=False)
    print(f'Mean DeltaRm population: {state.normality_result}')
    print(f'Mean-DeltaRm normality summary saved: {state.normality_outfile}')
