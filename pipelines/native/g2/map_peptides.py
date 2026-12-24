"""Stage 3/10 - N-glycopeptide evidence collapse and sequence/site mapping. Statement order and formulas retained from reference."""
from .science import *
from .plotting import *

def execute(state, config, inputs, output_dir):
    state.peptide_csv_file = normalize_path(str(inputs['peptide']).strip())
    state.fasta_file = normalize_path(str(inputs['fasta']).strip())
    if not os.path.exists(state.peptide_csv_file):
        raise FileNotFoundError(state.peptide_csv_file)
    if not os.path.exists(state.fasta_file):
        raise FileNotFoundError(state.fasta_file)
    state.fasta_csv_file = os.path.join(state.intermediate_dir, 'uniprot_fasta_parsed.csv')
    with open(state.fasta_file, 'r', encoding='utf-8-sig') as state.f, open(state.fasta_csv_file, 'w', newline='', encoding='utf-8') as state.csvfile:
        import csv
        state.writer = csv.writer(state.csvfile)
        state.writer.writerow(['Accession', 'Protein Name', 'Sequence'])
        state.accession = ''
        state.protein_name = ''
        state.seq_lines = []
        for state.line in state.f:
            state.line = state.line.strip()
            if state.line.startswith('>'):
                if state.accession:
                    state.writer.writerow([state.accession, state.protein_name, ''.join(state.seq_lines)])
                state.header = state.line[1:].strip()
                state.token = state.header.split()[0] if state.header else ''
                state.accession = canonical_protein_id(state.token) if state.token else ''
                state.parts = [p.strip() for p in state.token.split('|')] if '|' in state.token else []
                if len(state.parts) >= 3:
                    state.protein_name = state.parts[2]
                else:
                    state.tokens = state.header.split()
                    state.protein_name = ' '.join(state.tokens[1:]).strip() if len(state.tokens) > 1 else ''
                state.seq_lines = []
            else:
                state.seq_lines.append(state.line)
        if state.accession:
            state.writer.writerow([state.accession, state.protein_name, ''.join(state.seq_lines)])
    print(f'Fasta converted to CSV: {state.fasta_csv_file}')
    state.pep_df = pd.read_csv(state.peptide_csv_file)
    state.prot_df = pd.read_csv(state.fasta_csv_file)
    state.pep_accession_col = resolve_column(state.pep_df, ACCESSION_CANDIDATES, 'peptide Accession')
    state.pep_peptide_col = resolve_column(state.pep_df, PEPTIDE_CANDIDATES, 'peptide sequence')
    state.pep_group_col = resolve_column(state.pep_df, PROTEIN_GROUP_CANDIDATES, 'peptide Protein Group', required=False)
    state.pep_df = state.pep_df.copy()
    state.pep_df['uniprot_id'] = state.pep_df[state.pep_accession_col].apply(canonical_protein_id)
    if (state.pep_df['uniprot_id'] == '').any():
        raise ValueError('Empty/invalid Accession identifiers detected in peptide CSV.')
    if state.pep_group_col is not None:
        state.pep_df['peptide_source_protein_group_id'] = state.pep_df[state.pep_group_col].apply(canonical_group_id)
        state.empty_group_mask = state.pep_df['peptide_source_protein_group_id'].eq('')
        if state.empty_group_mask.any():
            state.n_empty = int(state.empty_group_mask.sum())
            raise ValueError(f'Empty Protein Group identifiers detected in peptide CSV ({state.n_empty} row(s)). When present, the peptide Protein Group column is retained as provenance and must be complete.')
    else:
        state.pep_df['peptide_source_protein_group_id'] = ''
    state.pep_sample_order, state.peptide_sample_channel_map = detect_sample_channel_map(state.pep_df)
    if not state.pep_sample_order:
        raise ValueError('Could not detect Sample N / TMT126-131 reporter columns in peptide CSV. Expected explicit PEAKS-style sample/channel names.')
    state.peptide_sample_names = [str(config.peptide_samples[str(sn)]).strip() for sn in state.pep_sample_order]
    if any((not name for name in state.peptide_sample_names)):
        raise ValueError('Peptide sample names cannot be empty.')
    state.pep_df, state.peptide_sample_block_cols, state.peptide_sample_channel_cols, state.peptide_col_map = rename_sample_channels(state.pep_df, state.pep_sample_order, state.peptide_sample_channel_map, state.peptide_sample_names)
    state.renamed_intensity_cols = [c for cols in state.peptide_sample_block_cols.values() for c in cols]
    state.pep_df = ensure_numeric_columns(state.pep_df, state.renamed_intensity_cols, 'peptide reporter intensity')
    state.prot_dict = dict(zip(state.prot_df['Accession'].astype(str), state.prot_df['Sequence'].astype(str)))
    state.accession_to_pqes = state.protein_pqe_member_map.groupby('uniprot_id')['protein_quantitative_entity_id'].apply(lambda s: set((str(x) for x in s))).to_dict()
    state.pqe_to_group = state.pqe_df_all.set_index('protein_quantitative_entity_id')['protein_group_id'].astype(str).to_dict()
    state.all_peptide_evidence_rows = []
    state.all_evidence_counter = 1
    for state.modified_peptide, state.profile_values, state.evidence_group in iter_peptide_quantitative_measurement_groups(state.pep_df, state.pep_peptide_col, state.renamed_intensity_cols):
        state.candidate_accessions = sorted(set((str(x) for x in state.evidence_group['uniprot_id'] if str(x))))
        state.source_groups = sorted(set((str(x) for x in state.evidence_group['peptide_source_protein_group_id'] if str(x))))
        state.evidence_row = {'all_peptide_evidence_id': f'APE{state.all_evidence_counter:06d}', 'modified_peptide': state.modified_peptide, 'candidate_accessions': ';'.join(state.candidate_accessions), 'candidate_accession_count': len(state.candidate_accessions), 'peptide_source_protein_groups': ';'.join(state.source_groups), 'peptide_source_protein_group_count': len(state.source_groups)}
        if 'Source File' in state.evidence_group.columns:
            state.evidence_row['source_files'] = ';'.join(sorted(set(state.evidence_group['Source File'].astype(str))))
        if 'Scan' in state.evidence_group.columns:
            state.evidence_row['scans'] = ';'.join(sorted(set(state.evidence_group['Scan'].astype(str))))
        if '#Feature' in state.evidence_group.columns:
            state.evidence_row['feature_ids'] = ';'.join(sorted(set(state.evidence_group['#Feature'].astype(str))))
        for state.col, state.value in zip(state.renamed_intensity_cols, state.profile_values):
            state.evidence_row[state.col] = state.value
        if 'AScore' in state.evidence_group.columns:
            state.ascore_values = pd.to_numeric(state.evidence_group['AScore'], errors='coerce')
            state.evidence_row['AScore'] = float(state.ascore_values.max()) if state.ascore_values.notna().any() else np.nan
        state.all_peptide_evidence_rows.append(state.evidence_row)
        state.all_evidence_counter += 1
    state.all_peptide_evidence_df = pd.DataFrame(state.all_peptide_evidence_rows)
    if state.all_peptide_evidence_df.empty:
        raise ValueError('No peptide quantitative evidence could be constructed from peptide CSV.')
    state.all_peptide_evidence_df.to_csv(os.path.join(state.intermediate_dir, 'all_peptide_quantitative_evidence_qc.csv'), index=False)
    state.site_mapping_rows = []
    state.n_plus_098_candidate_rows = 0
    for state.source_row_index, state.row in state.pep_df.iterrows():
        state.peptide = str(state.row[state.pep_peptide_col])
        state.stripped_seq, state.n_pos_list = parse_peptide(state.peptide)
        if not state.n_pos_list:
            continue
        state.n_plus_098_candidate_rows += 1
        state.uni_id = str(state.row['uniprot_id'])
        state.prot_seq = state.prot_dict.get(state.uni_id)
        if not state.prot_seq:
            continue
        state.candidate_sites_for_row = set()
        state.valid_occurrence_site_sets = []
        state.starts = find_all_occurrences(state.prot_seq, state.stripped_seq)
        for state.start_idx in state.starts:
            state.occurrence_sites = set()
            for state.n_pos in state.n_pos_list:
                state.prot_n_pos = state.start_idx + state.n_pos
                if state.prot_n_pos + 2 >= len(state.prot_seq):
                    continue
                state.x_residue = state.prot_seq[state.prot_n_pos + 1]
                state.st_residue = state.prot_seq[state.prot_n_pos + 2]
                if state.x_residue != 'P' and state.st_residue in {'S', 'T'}:
                    state.site_label = f'{state.uni_id}:N{state.prot_n_pos + 1}'
                    state.occurrence_sites.add(state.site_label)
                    state.candidate_sites_for_row.add(state.site_label)
            if state.occurrence_sites:
                state.valid_occurrence_site_sets.append(sorted(state.occurrence_sites))
        if not state.candidate_sites_for_row:
            continue
        state.row_mapping_status = classify_raw_site_mapping(state.valid_occurrence_site_sets)
        state.mapped_row = state.row.copy()
        state.mapped_row['_source_row_index'] = int(state.source_row_index)
        state.mapped_row['_modified_peptide'] = state.peptide
        state.mapped_row['_stripped_sequence'] = state.stripped_seq
        state.mapped_row['_modified_n_positions_in_peptide'] = ';'.join((str(x + 1) for x in state.n_pos_list))
        state.mapped_row['_candidate_sites_for_row'] = ';'.join(sorted(state.candidate_sites_for_row))
        state.mapped_row['_valid_peptide_occurrence_count'] = int(len(state.valid_occurrence_site_sets))
        state.mapped_row['_valid_site_count_for_row'] = int(len(state.candidate_sites_for_row))
        state.mapped_row['_row_mapping_status'] = state.row_mapping_status
        state.site_mapping_rows.append(state.mapped_row)
    state.valid_site_mapping_df = pd.DataFrame(state.site_mapping_rows)
    if state.valid_site_mapping_df.empty:
        raise ValueError('No accession-level N-glycosite mapping rows remained after +0.98 parsing, FASTA mapping, and N-X-S/T validation.')
    state.valid_site_mapping_df.to_csv(os.path.join(state.intermediate_dir, 'valid_n_glycosite_accession_mapping_rows.csv'), index=False)
    state.nglyco_evidence_rows = []
    state.evidence_counter = 1
    for state.modified_peptide, state.profile_values, state.evidence_group in iter_peptide_quantitative_measurement_groups(state.valid_site_mapping_df, state.pep_peptide_col, state.renamed_intensity_cols):
        state.candidate_site_assignments = sorted(set((site_label for value in state.evidence_group['_candidate_sites_for_row'].astype(str) for site_label in value.split(';') if site_label)))
        if not state.candidate_site_assignments:
            continue
        state.valid_accessions = sorted(set((parse_site_label(site_label)[0] for site_label in state.candidate_site_assignments)))
        state.source_groups = sorted(set((str(x) for x in state.evidence_group['peptide_source_protein_group_id'] if str(x))))
        state.reference_info = resolve_candidate_pqe_reference(state.valid_accessions, accession_to_pqes=state.accession_to_pqes, pqe_to_group=state.pqe_to_group)
        state.stripped_sequences = sorted(set((str(x) for x in state.evidence_group['_stripped_sequence'] if str(x))))
        if len(state.stripped_sequences) != 1:
            raise ValueError(f'One quantitative N-glycopeptide measurement unexpectedly contains multiple stripped sequences: {state.stripped_sequences}')
        state.modified_n_positions = sorted(set((token for value in state.evidence_group['_modified_n_positions_in_peptide'].astype(str) for token in value.split(';') if token)), key=lambda x: int(x))
        state.out_row = {'peptide_evidence_id': f'PE{state.evidence_counter:06d}', 'candidate_accessions': ';'.join(state.valid_accessions), 'candidate_accession_count': len(state.valid_accessions), 'candidate_sites': ';'.join(state.candidate_site_assignments), 'candidate_site_count': len(state.candidate_site_assignments), 'mapping_status': classify_collapsed_site_evidence(state.evidence_group, state.candidate_site_assignments, state.valid_accessions), 'modified_peptide': state.modified_peptide, 'stripped_sequence': state.stripped_sequences[0], 'modified_n_positions_in_peptide': ';'.join(state.modified_n_positions), 'explicit_modified_n_count': len(state.modified_n_positions), 'peptide_source_protein_groups': ';'.join(state.source_groups), 'peptide_source_protein_group_count': len(state.source_groups), 'source_accession_row_count': int(len(state.evidence_group)), **state.reference_info}
        if 'Source File' in state.evidence_group.columns:
            state.out_row['source_files'] = ';'.join(sorted(set(state.evidence_group['Source File'].astype(str))))
        if 'Scan' in state.evidence_group.columns:
            state.out_row['scans'] = ';'.join(sorted(set(state.evidence_group['Scan'].astype(str))))
        if '#Feature' in state.evidence_group.columns:
            state.out_row['feature_ids'] = ';'.join(sorted(set(state.evidence_group['#Feature'].astype(str))))
        for state.col, state.value in zip(state.renamed_intensity_cols, state.profile_values):
            state.out_row[state.col] = state.value
        if 'AScore' in state.evidence_group.columns:
            state.ascore_values = pd.to_numeric(state.evidence_group['AScore'], errors='coerce')
            state.out_row['AScore'] = float(state.ascore_values.max()) if state.ascore_values.notna().any() else np.nan
        state.nglyco_evidence_rows.append(state.out_row)
        state.evidence_counter += 1
    state.results_df = pd.DataFrame(state.nglyco_evidence_rows)
    if state.results_df.empty:
        raise ValueError('No non-redundant N-glycopeptide evidence remained after site-first mapping and quantitative-evidence collapse.')
    state.output_csv_file = os.path.join(state.tables_dir, '05_n_glycopeptide_evidence_with_intensity.csv')
    state.results_df.to_csv(state.output_csv_file, index=False)
    print(f'N-glycopeptide evidence table saved: {state.output_csv_file}')
    print(f'Raw enriched peptide rows: {len(state.pep_df)}')
    print(f'All-peptide non-redundant quantitative evidence units (QC only): {len(state.all_peptide_evidence_df)}')
    print(f'N(+0.98) candidate accession rows: {state.n_plus_098_candidate_rows}')
    print(f'Valid N-glycosite accession-mapping rows: {len(state.valid_site_mapping_df)}')
    print(f'Non-redundant valid N-glycopeptide evidence units: {len(state.results_df)}')
    for state.status, state.count in state.results_df['protein_reference_status'].value_counts(dropna=False).items():
        print(f'Protein-reference status [{state.status}]: {state.count}')
    state.glyco_intensity = state.results_df[state.renamed_intensity_cols].sum().values
    state.total_intensity = state.all_peptide_evidence_df[state.renamed_intensity_cols].sum().values
    state.non_glyco_intensity = np.maximum(state.total_intensity - state.glyco_intensity, 0)
    state.ratios = np.divide(state.glyco_intensity, state.total_intensity, out=np.zeros_like(state.glyco_intensity, dtype=float), where=state.total_intensity != 0)
    state.fig, state.ax = plt.subplots(figsize=(10, 6))
    state.x = np.arange(len(state.renamed_intensity_cols))
    state.ax.bar(state.x, state.glyco_intensity, width=0.6, color='#E63946', label='Valid N-glycopeptide evidence')
    state.ax.bar(state.x, state.non_glyco_intensity, bottom=state.glyco_intensity, width=0.6, color='#457B9D', label='Other peptide evidence')
    for state.i, state.ratio in enumerate(state.ratios):
        state.ax.text(state.x[state.i], state.glyco_intensity[state.i] / 2 if state.glyco_intensity[state.i] else 0, f'{state.ratio:.2f}', ha='center', va='center', color='white', fontsize=10, fontweight='bold')
    state.ax.set_xticks(state.x)
    state.ax.set_xticklabels(state.renamed_intensity_cols, rotation=45, ha='right')
    state.ax.set_ylabel('Total Intensity')
    state.ax.set_title('Intensity Composition of Valid N-glycopeptide Quantitative Evidence')
    state.ax.legend()
    plt.tight_layout()
    state.fig.savefig(os.path.join(state.figures_dir, '02_n_glycopeptide_intensity_composition.tiff'), dpi=300, format='tiff')
    plt.close(state.fig)
