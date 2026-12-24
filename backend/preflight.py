"""Read-only experimental design inspection. Missing intensities remain pipeline QC decisions."""
import csv
import numpy as np
import pandas as pd
from backend.contracts import inspect_csv, validate_inputs, definitions


def design_report(branch, config, files):
    report = {'ok':True,'branch':branch,'errors':[],'warnings':[], 'files':{},
              'pairing':[{'replicate':f'BR{i+1}','numerator':n,'denominator':d} for i,(n,d) in enumerate(((129,126),(130,127),(131,128)))],
              'scope':'Uploaded intensities and saved configuration; preflight does not change data or determine statistical routing.'}
    try: validate_inputs(branch, config, files)
    except Exception as exc: report['errors'].append(str(exc))
    for slot,path in files.items():
        try:
            if slot=='fasta':
                count=0;accessions=set();duplicates=0;empty_sequences=0;has_sequence=False;started=False
                canonical=definitions('G2')['canonical_protein_id']
                with open(path,encoding='utf-8-sig') as f:
                    for line in f:
                        if line.startswith('>'):
                            if started and not has_sequence: empty_sequences+=1
                            started=True;has_sequence=False;count+=1
                            token=line[1:].strip().split()[0] if line[1:].strip() else ''
                            accession=canonical(token)
                            if accession in accessions:duplicates+=1
                            accessions.add(accession)
                        elif line.strip():has_sequence=True
                if started and not has_sequence:empty_sequences+=1
                report['files'][slot]={'sequences':count,'unique_accessions':len(accessions),'duplicate_accession_headers':duplicates,'empty_sequences':empty_sequences}
                if count==0: report['errors'].append('fasta: no sequence headers.')
                if empty_sequences: report['errors'].append(f'fasta: {empty_sequences} headers have no sequence.')
                if duplicates: report['warnings'].append(f'fasta: {duplicates} duplicate accession headers; inspect reference identity before running.')
                continue
            info=inspect_csv(branch,path,slot)
            columns=list(dict.fromkeys(c for sample in info['samples'] for c in sample['channels'].values()))
            # The UI's raw-row totals still describe every detected sample.
            # Only the selected G2 block can prevent a run for missing data.
            mapping = getattr(config, slot + '_samples')
            selected = columns
            if branch == 'G2':
                name = 'control' if slot == 'protein' else config.glycosite_group
                selected = [col for sample in info['samples'] if mapping.get(sample['id']) == name
                            for col in sample['channels'].values()]
            selected_complete = 0
            positive_seen = set()
            stats={c:{'missing':0,'non_numeric':0,'non_finite':0,'non_positive':0} for c in columns}
            total=complete=0
            for chunk in pd.read_csv(path,chunksize=10000,usecols=columns,dtype=str):
                total+=len(chunk); valid=np.ones(len(chunk),dtype=bool)
                selected_valid = np.ones(len(chunk), dtype=bool)
                for col in columns:
                    raw=chunk[col]; numeric=pd.to_numeric(raw,errors='coerce')
                    missing=raw.isna()|raw.fillna('').str.strip().eq('')
                    non_numeric=numeric.isna()&~missing
                    finite=np.isfinite(numeric.to_numpy(dtype=float))
                    stats[col]['missing']+=int(missing.sum())
                    stats[col]['non_numeric']+=int(non_numeric.sum())
                    stats[col]['non_finite']+=int((~finite&numeric.notna()).sum())
                    stats[col]['non_positive']+=int((numeric<=0).sum())
                    positive = finite & (numeric.to_numpy(dtype=float) > 0)
                    valid &= positive
                    if col in selected:
                        selected_valid &= positive
                        if positive.any():
                            positive_seen.add(col)
                selected_complete += int(selected_valid.sum())
                complete+=int(valid.sum())
            report['files'][slot]={**info,'rows':total,'complete_positive_reporter_rows':complete,'channels':stats,
                'sample_mapping':getattr(config,slot+'_samples')}
            if branch == 'G2' and slot == 'peptide':
                # Site Groups sum evidence before completeness is assessed.
                # Complementary peptides can cover all six channels together.
                absent = [c for c in selected if c not in positive_seen]
                if not total or absent:
                    report['errors'].append(f'{slot}: selected group {name} lacks positive measurements in {absent}.')
                elif not selected_complete:
                    report['warnings'].append(f'{slot}: no complete raw row in {name}. Completeness is checked after Site Group aggregation.')
            elif total == 0 or selected_complete == 0:
                scope = ' in control' if branch == 'G2' else ''
                report['errors'].append(f'{slot}: no rows with complete positive reporter values{scope}.')
            if complete < total and total:
                report['warnings'].append(f'{slot}: {total-complete}/{total} rows have incomplete, nonnumeric, nonfinite or nonpositive reporters; original pipeline QC determines retention.')
        except Exception as exc: report['errors'].append(f'{slot}: {exc}')
    if branch=='G2' and 'fasta' in files and 'peptide' in files:
        try:
            ns=definitions('G2');head=pd.read_csv(files['peptide'],nrows=0)
            col=ns['resolve_column'](head,ns['ACCESSION_CANDIDATES'],'peptide Accession')
            peptide_ids=set()
            for chunk in pd.read_csv(files['peptide'],usecols=[col],chunksize=10000):
                peptide_ids.update(chunk[col].fillna('').map(ns['canonical_protein_id']))
            peptide_ids.discard('')
            matched=peptide_ids & accessions
            report['reference_accession_check']={'peptide_accessions':len(peptide_ids),'present_in_fasta':len(matched),'absent_from_fasta':len(peptide_ids-matched),
                'scope':'Canonical accession presence only. Sequence occurrence, N(+0.98), N-X-S/T and reference eligibility are evaluated by the original G2 pipeline.'}
            if peptide_ids and not matched:report['errors'].append('No peptide accessions match FASTA headers; check the reference file.')
            elif peptide_ids-matched:report['warnings'].append(f'{len(peptide_ids-matched)} peptide accessions are absent from FASTA; the original mapping stage decides retention.')
        except Exception as exc:report['warnings'].append(f'Accession presence check unavailable: {exc}')
    report['ok']=not report['errors']
    return report
