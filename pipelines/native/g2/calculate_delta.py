"""Stage 6/10 - Raw Rm CV QC, normalized Rm, and mean DeltaRm using matched PQEs. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.site_df_complete = state.site_df_complete.copy()
    state.site_df_complete['Rm_sg1'] = state.site_df_complete[state.ch129_site] / state.site_df_complete[state.ch126_site]
    state.site_df_complete['Rm_sg2'] = state.site_df_complete[state.ch130_site] / state.site_df_complete[state.ch127_site]
    state.site_df_complete['Rm_sg3'] = state.site_df_complete[state.ch131_site] / state.site_df_complete[state.ch128_site]
    state.site_df_complete['CV_Rm_sg_complete'] = coefficient_of_variation_from_raw_rm(state.site_df_complete, ['Rm_sg1', 'Rm_sg2', 'Rm_sg3'])
    state.complete_outfile = os.path.join(state.tables_dir, f'08_nglycosite_site_groups_rm_raw_cv_{state.chosen_group}_complete.csv')
    export_csv(state.site_df_complete, state.complete_outfile, SITE_EXPORT_RENAME)
    state.site_df_filtered = state.site_df_filtered.copy()
    state.site_df_filtered['Rm_sg1'] = state.site_df_filtered[state.ch129_site] / state.site_df_filtered[state.ch126_site]
    state.site_df_filtered['Rm_sg2'] = state.site_df_filtered[state.ch130_site] / state.site_df_filtered[state.ch127_site]
    state.site_df_filtered['Rm_sg3'] = state.site_df_filtered[state.ch131_site] / state.site_df_filtered[state.ch128_site]
    state.site_df_filtered['CV_Rm_sg_filtered'] = coefficient_of_variation_from_raw_rm(state.site_df_filtered, ['Rm_sg1', 'Rm_sg2', 'Rm_sg3'])
    state.site_df_filtered['Rm_sg1_norm'] = state.site_df_filtered['Rm_sg1'] * state.CF['Rm1']
    state.site_df_filtered['Rm_sg2_norm'] = state.site_df_filtered['Rm_sg2'] * state.CF['Rm2']
    state.site_df_filtered['Rm_sg3_norm'] = state.site_df_filtered['Rm_sg3'] * state.CF['Rm3']
    state.df_control_filtered = state.df_control_filtered.copy()
    state.df_control_filtered['mean_Rm_pqe_norm'] = state.df_control_filtered[['Rm1_normalized', 'Rm2_normalized', 'Rm3_normalized']].mean(axis=1)
    state.df_control_filtered['CV_Rm_pqe_filtered'] = coefficient_of_variation_from_raw_rm(state.df_control_filtered, ['Rm1', 'Rm2', 'Rm3'])
    state.df_control_complete = state.df_control_complete.copy()
    state.df_control_complete['CV_Rm_pqe'] = coefficient_of_variation_from_raw_rm(state.df_control_complete, ['Rm1', 'Rm2', 'Rm3'])
    state.new_protein_cols = ['Rm1', 'Rm2', 'Rm3', 'Rm1_normalized', 'Rm2_normalized', 'Rm3_normalized', 'mean_Rm_pqe_norm', 'CV_Rm_pqe_filtered']
    state.original_protein_cols = [c for c in state.df_control_filtered.columns if c not in state.new_protein_cols]
    export_csv(state.df_control_filtered, os.path.join(state.tables_dir, '09_control_pqes_rm_summary_site_matched.csv'), PROTEIN_EXPORT_RENAME, columns=state.original_protein_cols + state.new_protein_cols)
    state.new_protein_cols_complete = ['Rm1', 'Rm2', 'Rm3', 'CV_Rm_pqe']
    state.original_protein_cols_complete = [c for c in state.df_control_complete.columns if c not in state.new_protein_cols_complete]
    export_csv(state.df_control_complete, os.path.join(state.tables_dir, '10_control_pqes_rm_summary_complete.csv'), PROTEIN_EXPORT_RENAME, columns=state.original_protein_cols_complete + state.new_protein_cols_complete)
    state.site_df_filtered['mean_Rm_sg_norm'] = state.site_df_filtered[['Rm_sg1_norm', 'Rm_sg2_norm', 'Rm_sg3_norm']].mean(axis=1)
    state.pqe_indexed = state.df_control_filtered.set_index('protein_quantitative_entity_id')
    state.site_df_filtered['mean_Rm_pqe_norm'] = state.site_df_filtered['canonical_pqe_id'].map(state.pqe_indexed['mean_Rm_pqe_norm'])
    state.site_df_filtered['Rm_pqe1_norm_ref'] = state.site_df_filtered['canonical_pqe_id'].map(state.pqe_indexed['Rm1_normalized'])
    state.site_df_filtered['Rm_pqe2_norm_ref'] = state.site_df_filtered['canonical_pqe_id'].map(state.pqe_indexed['Rm2_normalized'])
    state.site_df_filtered['Rm_pqe3_norm_ref'] = state.site_df_filtered['canonical_pqe_id'].map(state.pqe_indexed['Rm3_normalized'])
    state.site_df_filtered['ΔRm_rep1'] = state.site_df_filtered['Rm_sg1_norm'] - state.site_df_filtered['Rm_pqe1_norm_ref']
    state.site_df_filtered['ΔRm_rep2'] = state.site_df_filtered['Rm_sg2_norm'] - state.site_df_filtered['Rm_pqe2_norm_ref']
    state.site_df_filtered['ΔRm_rep3'] = state.site_df_filtered['Rm_sg3_norm'] - state.site_df_filtered['Rm_pqe3_norm_ref']
    state.site_df_filtered['ΔRm'] = state.site_df_filtered[['ΔRm_rep1', 'ΔRm_rep2', 'ΔRm_rep3']].mean(axis=1)
    state.new_site_cols = ['Rm_sg1', 'Rm_sg2', 'Rm_sg3', 'CV_Rm_sg_filtered', 'Rm_sg1_norm', 'Rm_sg2_norm', 'Rm_sg3_norm', 'mean_Rm_sg_norm', 'mean_Rm_pqe_norm', 'Rm_pqe1_norm_ref', 'Rm_pqe2_norm_ref', 'Rm_pqe3_norm_ref', 'ΔRm_rep1', 'ΔRm_rep2', 'ΔRm_rep3', 'ΔRm']
    state.original_site_cols = [c for c in state.site_df_filtered.columns if c not in state.new_site_cols]
    state.site_outfile = os.path.join(state.tables_dir, '11_nglycosite_site_groups_delta_rm.csv')
    export_csv(state.site_df_filtered, state.site_outfile, SITE_EXPORT_RENAME, columns=state.original_site_cols + state.new_site_cols)
    print(f'Site Group DeltaRm table saved: {state.site_outfile}')
    state.cv_plot_params = [('All fully quantified Site Groups', state.site_df_complete['CV_Rm_sg_complete'], f'CV_distribution_complete_site_groups_{state.chosen_group}.tiff'), ('DeltaRm-eligible Site Groups', state.site_df_filtered['CV_Rm_sg_filtered'], f'CV_distribution_delta_rm_eligible_site_groups_{state.chosen_group}.tiff')]
    for state.label, state.cv_series_raw, state.fname in state.cv_plot_params:
        state.cv_series = state.cv_series_raw.dropna().sort_values(ascending=False).reset_index(drop=True)
        if state.cv_series.empty:
            continue
        state.rank = state.cv_series.index + 1
        plt.figure(figsize=(6, 4))
        plt.scatter(state.rank, state.cv_series.values, alpha=0.7, s=20)
        state.prop_30 = (state.cv_series <= 0.3).mean() * 100
        state.prop_40 = (state.cv_series <= 0.4).mean() * 100
        plt.text(0.7 * len(state.cv_series), 0.305, f'≤30%: {state.prop_30:.1f}%', fontsize=10)
        plt.text(0.7 * len(state.cv_series), 0.405, f'≤40%: {state.prop_40:.1f}%', fontsize=10)
        plt.xlabel('Site Groups sorted by CV (high→low)')
        plt.ylabel('CV')
        plt.title(f'CV distribution - {state.chosen_group} ({state.label})', fontsize=8)
        plt.tight_layout()
        plt.savefig(os.path.join(state.figures_dir, state.fname), dpi=300)
        plt.close()
    state.protein_cv_plot_params = [('All fully quantified PQEs', state.df_control_complete['CV_Rm_pqe'], 'CV_distribution_complete_pqes.tiff'), ('PQEs with DeltaRm-eligible Site Groups', state.df_control_filtered['CV_Rm_pqe_filtered'], 'CV_distribution_matched_pqes.tiff')]
    for state.label, state.cv_series_raw, state.fname in state.protein_cv_plot_params:
        state.cv_series = state.cv_series_raw.dropna().sort_values(ascending=False).reset_index(drop=True)
        if state.cv_series.empty:
            continue
        state.rank = state.cv_series.index + 1
        plt.figure(figsize=(6, 4))
        plt.scatter(state.rank, state.cv_series.values, alpha=0.7, s=20)
        state.prop_30 = (state.cv_series <= 0.3).mean() * 100
        state.prop_40 = (state.cv_series <= 0.4).mean() * 100
        plt.text(0.7 * len(state.cv_series), 0.305, f'≤30%: {state.prop_30:.1f}%', fontsize=10)
        plt.text(0.7 * len(state.cv_series), 0.405, f'≤40%: {state.prop_40:.1f}%', fontsize=10)
        plt.xlabel('PQEs sorted by CV (high→low)')
        plt.ylabel('CV')
        plt.title(f'CV distribution - Control PQEs ({state.label})', fontsize=8)
        plt.tight_layout()
        plt.savefig(os.path.join(state.figures_dir, state.fname), dpi=300)
        plt.close()
