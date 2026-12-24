"""Deterministic evidence report extensions. No statistical recomputation."""
import csv
import hashlib
import html
import json
from pathlib import Path

def extend_report(run_dir, manifest, summary, method, destination=None):
    root = Path(run_dir)
    write_root=Path(destination) if destination else root
    write_root.mkdir(parents=True,exist_ok=True)
    branch = manifest['branch']
    output = root / 'inputs' / ('Branch02_P2_output' if branch == 'P2' else 'Branch06_G2_output')
    tables = output / 'tables'
    comparisons = []
    sources = []

    def source(path):
        relative = path.relative_to(root).as_posix()
        if relative not in [s['path'] for s in sources]:
            sources.append({'id': f'E{len(sources) + 1}', 'path': relative, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        return next((s['id'] for s in sources if s['path'] == relative))
    source(root / summary['pipeline_metadata'])
    runtime_file = output / 'metadata' / 'limma_runtime.json'
    if runtime_file.is_file():
        source(runtime_file)
    patterns = ['11_pqe_significance_*.csv'] if branch == 'P2' else ['*site_groups_significance*.csv']
    for pattern in patterns:
        for path in sorted(tables.glob(pattern)):
            with path.open(encoding='utf-8-sig', newline='') as f:
                reader = csv.DictReader(f)
                columns = reader.fieldnames or []
                rows = list(reader)
            flag = 'significant' if branch == 'P2' else 'Significant'
            hits = [r for r in rows if str(r.get(flag, '')).lower() in ('true', '1')]
            effect = 'mean_delta_rm' if branch == 'P2' else next((c for c in ('Mean_DeltaRm', 'delta_rm_mean', 'ΔRm') if c in columns), None)

            def rank(row):
                try:
                    return float(row.get(effect, '-inf'))
                except (ValueError, TypeError):
                    return float('-inf')
            top = sorted(hits, key=rank, reverse=True)[:25]
            idcols = [k for k in columns if k in ('site_group_id', 'candidate_sites', 'candidate_accessions', 'site_mapping_status', 'mapping_status', 'canonical_pqe_id', 'candidate_pqes', 'protein_reference_status', 'SiteGroupID', 'protein_quantitative_entity_id', 'representative_uniprot_id', 'Matched_PQE_ID', 'SiteGroupLabel', 'Accession', 'Protein Accession')]
            selected = list(dict.fromkeys(idcols + [c for c in columns if c in ('mean_delta_rm', 'Mean_DeltaRm', 'delta_rm_mean', 'ΔRm', 'limma_moderated_t', 'limma_df_total', 't_statistic', 'p_value', 'paired_t_p', 'P_value', 'FDR_BH', 'Significance_value', 'Significant', 'significant', 'significance_value')]))
            if branch == 'G2':
                from backend.report_identity import enrich_top_hits
                top,selected = enrich_top_hits(top,selected,tables)
                member_map=tables/'00_protein_quantitative_entity_member_map.csv'
                if member_map.is_file():source(member_map)
            comparisons.append({'table': path.relative_to(root).as_posix(), 'evidence_id': source(path), 'tested': len(rows), 'population_note':'Rows in this exported significance table; earlier QC stage counts require their own evidence.', 'hits': len(hits), 'ranking': 'Final hits first, descending mean DeltaRm, at most 25; no non-hit filling.', 'reference_member_map':(tables/'00_protein_quantitative_entity_member_map.csv').relative_to(root).as_posix() if branch=='G2' and (tables/'00_protein_quantitative_entity_member_map.csv').is_file() else None, 'top_hits': [{k: r[k] for k in selected} for r in top]})
    for item in summary.get('normality_evidence', []):
        source(root / item['source'])
    for name in ('manifest.json', 'events.jsonl', 'execution.log'):
        if (root / name).is_file():
            source(root / name)
    figures = []
    fm = root / 'publication_figures/figure_manifest.json'
    if fm.is_file():
        source(fm)
        figures = json.loads(fm.read_text(encoding='utf-8')).get('figures', [])
    warnings = []
    if (root / 'events.jsonl').is_file():
        for line in (root / 'events.jsonl').read_text(encoding='utf-8').splitlines():
            try:
                event = json.loads(line)
                if event['type'] == 'warning':
                    warnings.append({'stage': event['stage'], 'message': event['message']})
            except ValueError:
                pass
    preflight = manifest.get('preflight', {})
    evidence = {'run_id': manifest['run_id'], 'branch': branch, 'config': manifest['config'], 'design': manifest.get('design', {}), 'input_sha256': manifest['input_sha256'], 'method': method, 'fixed_pairing': {'BR1': [129, 126], 'BR2': [130, 127], 'BR3': [131, 128]}, 'statistical_route': summary['statistical_route'], 'counts': summary['counts'], 'count_evidence': summary.get('count_evidence', []), 'normality_evidence': summary.get('normality_evidence', []), 'preflight': preflight, 'comparisons': comparisons, 'warnings': warnings[-100:], 'figures': figures, 'sources': sources, 'limitations': ['Counts refer to pipeline-defined PQEs or Site Groups, not necessarily unique proteins or independent glycosites.', 'QC filtering changes the tested population; significance does not establish biological mechanism or causality.', 'Top lists include only final hits, ordered by mean DeltaRm, not absolute effect or p-value.', 'A paired test is valid only for the biological matching confirmed by the user.']}
    if summary.get('limma_runtime'):
        evidence['limma_runtime'] = summary['limma_runtime']
    _atomic_text(write_root / 'report_evidence.json', json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
    from backend.report_display import render
    explanation=write_root/'model_interpretation.md'
    if not explanation.is_file():explanation=root/'model_interpretation.md'
    page,markdown=render(evidence,manifest,explanation.read_text(encoding='utf-8') if explanation.is_file() else None)
    _atomic_text(write_root/'report.html',page)
    _atomic_text(write_root/'report.md',markdown)
    return evidence

def _atomic_text(path, text, encoding="utf-8"):
    temp=path.with_name(path.name+".tmp")
    temp.write_text(text,encoding=encoding)
    temp.replace(path)
