"""Compare exported units only when frozen input and identity provenance match."""
import csv
import json
import math
from pathlib import Path


def compare_results(left,right):
    left,right=Path(left),Path(right)
    manifests=[json.loads((x/'manifest.json').read_text(encoding='utf-8')) for x in (left,right)]
    a,b=manifests
    reasons=[]
    if a.get('branch')!=b.get('branch'):reasons.append('Branches differ.')
    if not a.get('input_sha256') or a['input_sha256']!=b.get('input_sha256'):reasons.append('Input hashes differ or are unavailable; run-local IDs cannot be equated.')
    if not a.get('pipeline_sha256') or a['pipeline_sha256']!=b.get('pipeline_sha256'):reasons.append('Pipeline identity differs or is unavailable.')
    if a.get('native_engine_sha256')!=b.get('native_engine_sha256'):reasons.append('Native analysis engine provenance differs.')
    branch=a.get('branch');sub='Branch06_G2_output' if branch=='G2' else 'Branch02_P2_output'
    patterns=['*site_groups_significance*.csv'] if branch=='G2' else ['11_pqe_significance_*.csv']
    tables=[{f.name:f for pat in patterns for f in (p/'inputs'/sub/'tables').glob(pat)} for p in (left,right)]
    result={'compatible':not reasons,'limitations':reasons,'unit':'Site Groups' if branch=='G2' else 'PQEs','comparisons':[]}
    if reasons:return result
    for name in sorted(tables[0].keys()|tables[1].keys()):
        if name not in tables[0] or name not in tables[1]:
            result['limitations'].append('Comparison table missing on one side: '+name);continue
        data=[]
        for side in tables:
            with side[name].open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
            idcol='site_group_id' if branch=='G2' else 'protein_quantitative_entity_id'
            if any(not r.get(idcol) for r in rows) or len({r[idcol] for r in rows})!=len(rows):
                result['limitations'].append('Missing/duplicate identity in '+name);data=[];break
            def number(row):
                for k in ('delta_rm_mean','Mean_DeltaRm','mean_delta_rm','ΔRm'):
                    if k in row:
                        try:
                            value=float(row[k]);return value if math.isfinite(value) else None
                        except (ValueError,TypeError):return None
                return None
            data.append({r[idcol]:{'hit':str(r.get('Significant',r.get('significant',''))).lower() in ('true','1'),'effect':number(r)} for r in rows})
        if not data:continue
        x,y=data;hx={k for k,v in x.items() if v['hit']};hy={k for k,v in y.items() if v['hit']};shared=x.keys()&y.keys()
        flipped=[k for k in shared if x[k]['effect'] is not None and y[k]['effect'] is not None and x[k]['effect']*y[k]['effect']<0]
        result['comparisons'].append({'table':name,'left_rows':len(x),'right_rows':len(y),'shared_rows':len(shared),
                                     'left_hits':len(hx),'right_hits':len(hy),'shared_hits':len(hx&hy),'left_only_hits':len(hx-hy),'right_only_hits':len(hy-hx),
                                     'direction_reversals':len(flipped),'left_only_hit_ids':sorted(hx-hy),'right_only_hit_ids':sorted(hy-hx),
                                     'left_only_tested_ids':sorted(x.keys()-y.keys()),'right_only_tested_ids':sorted(y.keys()-x.keys()),'direction_reversal_ids':sorted(flipped)})
    result['scope']='Exported final flags and effects; no statistical recomputation. IDs matched only with identical input and pipeline provenance. Filtering exits are table-set differences, not inferred causes.'
    return result
