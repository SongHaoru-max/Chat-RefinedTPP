"""Stage 5/10 - Resolve fully quantified Site Groups to unique complete control PQE references. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.control_complete_pqes = set(state.df_control_complete['protein_quantitative_entity_id'].astype(str))
    state.site_df_complete['delta_rm_eligible'] = state.site_df_complete['protein_reference_status'].eq('unique_pqe') & state.site_df_complete['canonical_pqe_id'].astype(str).isin(state.control_complete_pqes)
    state.site_df_complete['delta_rm_exclusion_reason'] = np.where(state.site_df_complete['protein_reference_status'].ne('unique_pqe'), state.site_df_complete['protein_reference_status'], np.where(~state.site_df_complete['canonical_pqe_id'].astype(str).isin(state.control_complete_pqes), 'unique_pqe_not_complete_in_control', ''))
    state.site_df_complete.to_csv(os.path.join(state.tables_dir, '07b_nglycosite_site_groups_reference_qc.csv'), index=False)
    state.site_df_filtered = state.site_df_complete.loc[state.site_df_complete['delta_rm_eligible']].copy()
    state.matched_pqes = set(state.site_df_filtered['canonical_pqe_id'].astype(str))
    state.df_control_filtered = state.df_control_complete.loc[state.df_control_complete['protein_quantitative_entity_id'].astype(str).isin(state.matched_pqes)].copy()
    state.unique_structural_refs = set(state.site_df_complete.loc[state.site_df_complete['protein_reference_status'].eq('unique_pqe'), 'canonical_pqe_id'].astype(str))
    plt.figure(figsize=(5, 5))
    state.v = venn2([state.control_complete_pqes, state.unique_structural_refs], set_labels=['Fully quantified control PQEs', 'Unique PQE references for fully quantified Site Groups'], set_colors=('#8AB7C2', '#9EAAD4'), alpha=0.5)
    for state.text_obj in list(state.v.set_labels) + list(state.v.subset_labels):
        if state.text_obj:
            state.text_obj.set_fontsize(6)
    plt.title('PQE / Site Group quantification completeness overlap', fontsize=8)
    plt.tight_layout()
    plt.savefig(os.path.join(state.figures_dir, '05_pqe_site_quantification_overlap_venn.tiff'), dpi=300, format='tiff')
    plt.close()
    print(f'Matched complete control PQEs: {len(state.df_control_filtered)}')
    print(f'DeltaRm-eligible Site Groups: {len(state.site_df_filtered)} / {len(state.site_df_complete)} fully quantified Site Groups')
    print(f"Fully quantified Site Groups excluded for multiple PQE references: {int((state.site_df_complete['protein_reference_status'] == 'ambiguous_multiple_pqes').sum())}")
    print(f"Fully quantified Site Groups excluded for missing/incomplete protein reference: {int(state.site_df_complete['protein_reference_status'].isin(['missing_all_pqe_references', 'incomplete_missing_pqe_reference']).sum())}")
    print(f"Fully quantified Site Groups with a unique PQE that is not complete in control: {int((state.site_df_complete['delta_rm_exclusion_reason'] == 'unique_pqe_not_complete_in_control').sum())}")
    if not state.site_df_filtered.empty:
        state.pqe_site_count_intersection = state.site_df_filtered.groupby('canonical_pqe_id')['site_group_id'].nunique()
        state.pqe_site_counts_capped = state.pqe_site_count_intersection.apply(lambda x: x if x <= 5 else '>5')
        state.dist = state.pqe_site_counts_capped.value_counts().sort_index(key=lambda x: [int(i) if i != '>5' else 6 for i in x])
        plt.figure(figsize=(8, 6))
        state.bars = plt.barh(state.dist.index.astype(str), state.dist.values)
        for state.bar in state.bars:
            state.width = state.bar.get_width()
            plt.text(state.width + max(state.dist.values) * 0.01, state.bar.get_y() + state.bar.get_height() / 2, str(state.width), va='center')
        plt.xlabel('PQE count')
        plt.ylabel('DeltaRm-eligible Site Groups per PQE')
        plt.title('Distribution of DeltaRm-eligible Site Groups per matched PQE')
        plt.tight_layout()
        plt.savefig(os.path.join(state.figures_dir, '06_pqe_site_group_distribution_intersection.tiff'), dpi=300, format='tiff')
        plt.close()
