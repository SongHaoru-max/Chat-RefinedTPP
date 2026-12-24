"""Readable factual HTML/Markdown over already computed evidence; no model calculations."""
import html
import json
import re
from pathlib import Path
from backend.report_markdown import render_markdown


def render(evidence,manifest,explanation=None):
    e=lambda x:html.escape(str(x))
    def table(columns,rows):
        return '<div class="table-wrap"><table><thead><tr>'+''.join('<th>'+e(x)+'</th>' for x in columns)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
    def link(path,label=None):return '<a href="'+e(path)+'">'+e(label or path)+'</a>'
    rid=evidence['run_id'];cfg=evidence['config'];branch=evidence['branch']
    comparisons=evidence['comparisons'];facts=evidence.get('design',{})
    intro=f"{branch} · {len(comparisons)} exported comparison table(s). Statistical route: {evidence['statistical_route']}."
    body=f'<h1>{branch} analysis report</h1><p class="run">Run {e(rid)} · Platform {e(manifest.get("platform_version","unknown"))}</p><p>{e(intro)}</p>'
    body+='<h2>Experimental design</h2>'+table(['Field','Recorded value'],[['Target',facts.get('analyte','Not specified')],['Matched biological replicates',facts.get('biological_replicates') or 'Confirmed at run review; not separately recorded'],['Reporter pairing','BR1 129/126; BR2 130/127; BR3 131/128']])
    body+='<h2>Methods and statistical route</h2><p>'+e(evidence['method'])+'</p><p>The analytical pipeline defines the statistical test.</p>'
    body+='<h2>Frozen parameters</h2>'+table(['Parameter','Value'],[[k,json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v] for k,v in cfg.items()])
    body+='<h2>QC and filtering</h2>'+table(['Metric','Value','Unit','Source'],[[x['name'],x['value'],x.get('unit',''),x['source']] for x in evidence.get('count_evidence',[])])
    check=evidence.get('preflight',{})
    for text in check.get('errors',[])+check.get('warnings',[]):body+='<p class="notice">'+e(text)+'</p>'
    for item in evidence.get('normality_evidence',[]):
        rows=item['rows'];columns=list(rows[0]) if rows else []
        body+='<h3>Population normality</h3><p>'+link(item['source'])+'</p>'+table(columns,[[row.get(c,'') for c in columns] for row in rows])
    body+='<h2>Differential results</h2>'
    for c in comparisons:
        body+='<h3>'+e(Path(c['table']).stem)+'</h3><p>Tested: <strong>'+str(c['tested'])+'</strong>; final hits: <strong>'+str(c['hits'])+'</strong>. ['+e(c['evidence_id'])+'] '+link(c['table'],'Open source table')+'</p><p>'+e(c['ranking'])+'</p>'
        if branch=='G2':body+='<p>Candidate accession/site assignments may be ambiguous. The matched PQE is the protein reference used for ΔRm, not a unique site identity. PQE members are retained in the source member map.</p>'
        if c.get('reference_member_map'):body+='<p>'+link(c['reference_member_map'],'Open reference PQE member map')+'</p>'
        rows=c['top_hits'];columns=list(rows[0]) if rows else []
        body+=table(columns,[[r.get(k,'') for k in columns] for r in rows]) if rows else '<p>No final hits in this exported comparison. No non-hits were added.</p>'
    body+='<h2>Figures</h2>'
    if not evidence['figures']:body+='<p>Publication figures are unavailable or not yet completed. Analysis tables remain available.</p>'
    for f in evidence['figures']:
        body+='<figure><img src="previews/publication_'+e(f['name'])+'.png" alt="'+e(f['name'])+'"><figcaption>'+e(f['note'])+' · '+link(f['source_table'],'Source table')+'</figcaption></figure>'
    body+='<h2>Limitations</h2><ul>'+''.join('<li>'+e(x)+'</li>' for x in evidence['limitations'])+'</ul>'
    if evidence['warnings']:body+='<h2>Recorded execution warnings</h2><ul>'+''.join('<li>'+e(x['stage']+': '+x['message'])+'</li>' for x in evidence['warnings'])+'</ul>'
    if explanation:
        body+='<h2>Optional model interpretation</h2><p class="notice">Model-generated commentary; verify against the factual evidence. Citation checks verify source identifiers, not biological correctness.</p><div class="model-text">'+render_markdown(explanation,{s['id'] for s in evidence['sources']})+'</div>'
    body+='<h2>Evidence index</h2><ul>'+''.join('<li id="'+e(s['id'])+'">['+e(s['id'])+'] '+link(s['path'])+'<details><summary>SHA256</summary><code>'+e(s['sha256'])+'</code></details></li>' for s in evidence['sources'])+'</ul>'
    for slot,digest in manifest.get('input_sha256',{}).items():body+='<p>'+e(slot)+' input SHA256: <code>'+e(digest)+'</code></p>'
    page='<!doctype html><html lang="en"><meta charset="utf-8"><title>RefinedTPP analysis report</title><style>body{font:15px/1.65 system-ui;color:#25314b;max-width:1100px;margin:32px auto;padding:20px}h1,h2{color:#234b81}.table-wrap{overflow-x:auto}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:9px;border-bottom:1px solid #dbe2ec;vertical-align:top}th{background:#f0f4fa}img{max-width:100%}code{overflow-wrap:anywhere;font-size:12px}.notice{background:#f4f0df;padding:12px}.model-text{white-space:normal}.model-text pre{overflow-x:auto;background:#f0f4fa;padding:14px}a{color:#234b81}.run{color:#65718a}figure{margin:24px 0}</style>'+body+'</html>'
    md=[f'# {branch} analysis report',f'Run {rid}',intro,'## Methods',evidence['method'],'## Frozen parameters','| Parameter | Value |','| --- | --- |']
    for k,v in cfg.items():md.append('| '+str(k)+' | '+json.dumps(v,ensure_ascii=False).replace('|','\\|')+' |')
    md+=['## QC and filtering']+[f'- {x["name"]}: {x["value"]} ({x.get("unit","")}); source: {x["source"]}' for x in evidence.get('count_evidence',[])]
    md+=['## Differential results']
    for c in comparisons:
        md += [f'- [{c["evidence_id"]}] Tested {c["tested"]}; final hits {c["hits"]}; source [{c["table"]}]({c["table"]}).',c['ranking']]
        if c['top_hits']:
            columns=list(c['top_hits'][0]);escape=lambda value:str(value).replace('|','\\|').replace('\n',' ')
            md+=['| '+' | '.join(columns)+' |','| '+' | '.join('---' for _ in columns)+' |']
            md+=['| '+' | '.join(escape(row.get(k,'')) for k in columns)+' |' for row in c['top_hits']]
    md+=['## Figures']+[f'- {f["name"]}: {f["note"]}; source: {f["source_table"]}' for f in evidence['figures']]
    md+=['## Limitations']+['- '+x for x in evidence['limitations']]
    md+=['## Evidence index']+[f'- [{s["id"]}] [{s["path"]}]({s["path"]}); SHA256 {s["sha256"]}' for s in evidence['sources']]
    if explanation:md+=['## Optional model interpretation','Model commentary, not independently verified scientific findings.',explanation]
    return page,'\n\n'.join(md)
