"""Stage 4/10 - Site Group aggregation, PQE-reference resolution, and completeness QC. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.motif_len = int(str(config.motif_length).strip())
    if state.motif_len <= 0 or state.motif_len % 2 == 0:
        raise ValueError('Motif window length must be a positive odd number.')
    state.half_len = state.motif_len // 2
    state.site_results = []
    state.site_counter = 1
    for state.candidate_sites, state.group in state.results_df.groupby('candidate_sites', dropna=False, sort=True):
        state.site_labels = [x for x in str(state.candidate_sites).split(';') if x]
        if not state.site_labels:
            continue
        state.candidate_accessions = sorted(set((parse_site_label(x)[0] for x in state.site_labels)))
        state.motif_annotations = [f'{label}:{build_site_motif(state.prot_dict, label, state.half_len)}' for label in state.site_labels]
        state.reference_info = resolve_candidate_pqe_reference(state.candidate_accessions, accession_to_pqes=state.accession_to_pqes, pqe_to_group=state.pqe_to_group)
        state.source_groups = sorted(set((token for value in state.group['peptide_source_protein_groups'].astype(str) for token in value.split(';') if token)))
        state.supporting_mapping_statuses = sorted(set(state.group['mapping_status'].astype(str)))
        state.site_mapping_status = classify_site_group_mapping_status(state.site_labels, state.supporting_mapping_statuses)
        state.site_row = {'site_group_id': f'SG{state.site_counter:06d}', 'candidate_sites': ';'.join(state.site_labels), 'candidate_site_count': len(state.site_labels), 'candidate_accessions': ';'.join(state.candidate_accessions), 'candidate_accession_count': len(state.candidate_accessions), 'mapping_status': state.site_mapping_status, 'supporting_mapping_statuses': ';'.join(state.supporting_mapping_statuses), 'candidate_motifs': ';'.join(state.motif_annotations), 'supporting_evidence_ids': ';'.join(sorted(set(state.group['peptide_evidence_id'].astype(str)))), 'supporting_evidence_count': int(state.group['peptide_evidence_id'].nunique()), 'supporting_peptides': ';'.join(sorted(set(state.group['modified_peptide'].astype(str)))), 'peptide_source_protein_groups': ';'.join(state.source_groups), **state.reference_info}
        for state.col in state.renamed_intensity_cols:
            state.site_row[state.col] = state.group[state.col].sum()
        state.site_results.append(state.site_row)
        state.site_counter += 1
    state.site_df = pd.DataFrame(state.site_results)
    if state.site_df.empty:
        raise ValueError('No Site Groups were constructed.')
    state.site_csv_file = os.path.join(state.tables_dir, '06_nglycosite_site_groups.csv')
    state.site_df.to_csv(state.site_csv_file, index=False)
    print(f'Site Group table saved: {state.site_csv_file}')
    print(f'Site Groups: {len(state.site_df)}')
    print(f"Candidate site annotations represented: {int(state.site_df['candidate_site_count'].sum())}")
    print(f"Unique-site Site Groups: {int((state.site_df['mapping_status'] == 'unique').sum())}")
    print(f"Explicit multi-site same-peptide Site Groups: {int((state.site_df['mapping_status'] == 'multi_site_same_peptide').sum())}")
    print(f"Mapping-ambiguous Site Groups: {int(state.site_df['mapping_status'].isin(['ambiguous_candidate_sites', 'multi_site_with_candidate_ambiguity']).sum())}")
    print(f"Multi-site Site Groups with additional mapping ambiguity: {int((state.site_df['mapping_status'] == 'multi_site_with_candidate_ambiguity').sum())}")
    for state.status, state.count in state.site_df['protein_reference_status'].value_counts(dropna=False).items():
        print(f'Site Groups with protein-reference status [{state.status}]: {state.count}')
    state.status_counts = state.site_df['protein_reference_status'].value_counts()
    plt.figure(figsize=(8, 5))
    plt.barh(state.status_counts.index.astype(str), state.status_counts.values)
    for state.idx, state.value in enumerate(state.status_counts.values):
        plt.text(state.value + max(state.status_counts.values) * 0.01, state.idx, str(int(state.value)), va='center')
    plt.xlabel('Site Group count')
    plt.ylabel('Protein reference status')
    plt.title('Site Group protein-reference resolution')
    plt.tight_layout()
    plt.savefig(os.path.join(state.figures_dir, '03_site_group_protein_reference_status.tiff'), dpi=300, format='tiff')
    plt.close()
    state.chosen_group = str(config.glycosite_group).strip()
    if state.chosen_group not in state.peptide_sample_channel_cols:
        raise ValueError(f"Unknown peptide sample group '{state.chosen_group}'. Available groups: {list(state.peptide_sample_channel_cols)}")
    state.site_channel_map = state.peptide_sample_channel_cols[state.chosen_group]
    state.ch126_site = state.site_channel_map[126]
    state.ch127_site = state.site_channel_map[127]
    state.ch128_site = state.site_channel_map[128]
    state.ch129_site = state.site_channel_map[129]
    state.ch130_site = state.site_channel_map[130]
    state.ch131_site = state.site_channel_map[131]
    state.site_cols_for_calc = [state.ch126_site, state.ch127_site, state.ch128_site, state.ch129_site, state.ch130_site, state.ch131_site]
    state.complete_mask = reporter_quantified_mask(state.site_df, state.site_cols_for_calc).all(axis=1)
    state.site_df_complete = state.site_df.loc[state.complete_mask].copy()
    print(f'Fully quantified Site Groups: {len(state.site_df_complete)}')
    state.site_complete_csv = os.path.join(state.tables_dir, '07_nglycosite_site_groups_complete_quantification.csv')
    state.site_df_complete.to_csv(state.site_complete_csv, index=False)
