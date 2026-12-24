"""Evidence-only summaries; the statistical route is read from pipeline metadata."""
import html
import json
import csv
from pathlib import Path
import platform
import importlib.metadata
from PIL import Image
from backend.contracts import branch_config

def build_report(run_dir, manifest, destination=None):
    run_dir = Path(run_dir)
    from backend.fs_paths import io_path
    write_root=io_path(destination if destination else run_dir)
    write_root.mkdir(parents=True,exist_ok=True)
    branch = manifest['branch']
    applicable_config = branch_config(branch, manifest['config'])
    output = run_dir / 'inputs' / ('Branch06_G2_output' if branch == 'G2' else 'Branch02_P2_output')
    metadata_path = output / 'metadata' / ('run_parameters.json' if branch == 'G2' else 'run_metadata.json')
    metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
    route = metadata.get('statistical_route', metadata.get('analysis_mode'))
    counts = metadata.get('counts') or {k: v for k, v in metadata.items() if k.startswith('n_') and k not in {'n_glycosite_mass_shift_target','n_glycosite_mass_shift_tolerance','n_joint_cv_pass_site_groups','n_significant_site_groups'}}
    evidence = [{'name': k, 'value': v, 'source': str(metadata_path.relative_to(run_dir)), 'unit': 'As named in pipeline metadata'} for k, v in counts.items()]
    if branch == 'G2':
        for pattern, name in [('12*cv*.csv', 'site_groups_joint_cv_pass'), ('*site_groups_significance*.csv', 'tested_site_groups')]:
            for table in sorted((output / 'tables').glob(pattern)):
                with table.open(encoding='utf-8-sig', newline='') as handle:
                    reader = csv.DictReader(handle)
                    n = hits = 0
                    for row in reader:
                        n += 1
                        hits += str(row.get('Significant', '')).lower() in ('true', '1')
                counts[name] = n
                evidence.append({'name': name, 'value': n, 'source': str(table.relative_to(run_dir)), 'unit': 'Site Groups'})
                if name == 'tested_site_groups':
                    counts['significant_site_groups'] = hits
                    evidence.append({'name': 'significant_site_groups', 'value': hits, 'source': str(table.relative_to(run_dir)), 'unit': 'Site Groups'})
    normality = []
    for path in sorted((output / 'tables').glob('*normality*.csv')):
        with path.open(encoding='utf-8-sig', newline='') as handle:
            normality.append({'source': str(path.relative_to(run_dir)), 'rows': list(csv.DictReader(handle))[:30]})
    runtime_file = output / "metadata" / "limma_runtime.json"
    runtime = json.loads(runtime_file.read_text(encoding="utf-8")) if runtime_file.is_file() else {}
    summary = {'branch': branch, 'statistical_route': route, 'counts': counts, 'pipeline_metadata': str(metadata_path.relative_to(run_dir)), 'count_evidence': evidence, 'normality_evidence': normality, 'interpretation': 'Execution summary. Statistical significance does not establish mechanism or causality.'}
    e = lambda v: html.escape(str(v))
    rows = ''.join((f'<tr><td>{e(k)}</td><td>{e(v)}</td></tr>' for k, v in counts.items()))
    files = sorted((p for p in output.rglob('*') if p.is_file()))
    links = ''.join((f'<li>{e(p.relative_to(run_dir))}</li>' for p in files))
    if route in ("limma_joint_paired", "limma_paired_right_tailed"):
        if branch == "P2":
            method = ("P2 fits Vehicle-anchored adjusted Rm jointly across conditions using limma "
                      "with a fixed biological-replicate block. Each treatment minus Vehicle contrast "
                      "uses a two-sided moderated t test. Hits require three same-sign replicate deltas, "
                      "|mean ΔRm| > 0.10 and p/BH-FDR < 0.05. ")
            family = "all CV-qualified PQEs separately for each treatment contrast"
        else:
            method = ("G2 maps N(+0.98) evidence to FASTA, validates N-X-S/T and aggregates exact "
                      "candidate-site sets into Site Groups. Each Site Group is paired with its single "
                      "eligible control PQE across three biological replicates. limma fits normalized "
                      "Rm with a fixed replicate block. The one-sided moderated t test uses the upper "
                      "tail for Site Group > matched PQE. Hits require all three ΔRm > 0, "
                      "mean ΔRm > 0.10 and p/BH-FDR < 0.05. ")
            family = "all jointly CV-qualified Site Groups"
        method += ("Empirical Bayes moderation uses trend=FALSE and robust=FALSE. "
                   "Population normality is descriptive QC only. ")
        if applicable_config.get("apply_bh"):
            method += "BH adjustment covers " + family + " before direction and effect filtering. "
        if runtime:
            method += f"R {runtime['r_version']} with limma {runtime['limma_version']}."
    else:
        # Regeneration must describe the method that produced the archived results.
        if 'bin_size' in manifest['config']:
            applicable_config['bin_size'] = manifest['config']['bin_size']
        method = 'Vehicle-anchored normalization; matched biological replicates. If every treatment population passes the normality gate, use two-sided CV-binned robust-sigma inference; otherwise all contrasts use paired two-tailed t-tests. Require same-sign replicate deltas, |mean delta| > 0.10 and p/BH-FDR < 0.05.' if branch == 'P2' else 'Map N(+0.98) evidence to FASTA and validate N-X-S/T. Aggregate exact candidate-site sets into Site Groups, then match to one eligible complete control PQE. The normality gate selects right-tailed CV-binned background inference or a one-tailed paired t-test. Require every replicate delta > 0, mean delta > 0.10 and p/BH-FDR < 0.05. A Site Group is not necessarily one independent glycosite.'
    method = method.replace('p/BH-FDR < 0.05', 'BH-FDR < 0.05' if applicable_config.get('apply_bh') else 'raw p < 0.05 (BH disabled)')
    summary['method'] = method
    if runtime:
        summary["limma_runtime"] = runtime
    _atomic_text(write_root / 'summary.json', json.dumps(summary, indent=2), encoding='utf-8')
    text = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>RefinedTPP execution report</title>\n    <style>body{{font:16px/1.6 system-ui;max-width:960px;margin:40px auto;padding:20px;color:#25314b}}table{{border-collapse:collapse;width:100%}}td{{padding:8px;border-bottom:1px solid #ddd}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f0f4fa;padding:16px}}h1{{color:#234b81}}</style>\n    <h1>{e(branch)} · Execution report</h1><p>Run {e(manifest['run_id'])}</p>\n    <h2>Methods and experimental design</h2><p>{e(method)}</p><p>Fixed reporter pairing: BR1 129/126; BR2 130/127; BR3 131/128. CV is a fraction, not a percentage.</p><h2>Statistical route</h2><p>{e(route)}</p><p>The analysis metadata records the method used for this run.</p>\n    <h2>Counts from pipeline metadata</h2><table>{rows}</table>\n    <h2>Frozen configuration</h2><p>Parameters applicable to this {e(branch)} analysis.</p><pre>{e(json.dumps(applicable_config, indent=2))}</pre>\n    <h2>Limitations</h2><p>Completeness and CV filtering define the tested population. Significance is conditional on the recorded design and statistical route. Inspect QC plots and replicate behavior before biological interpretation. This report does not infer mechanism or independently validate a benchmark.</p><h2>Software provenance</h2><p>Platform {e(manifest.get('platform_version', '0.1.0'))}</p><pre>Pipeline SHA256: {e(manifest.get('pipeline_sha256', 'not recorded'))}</pre><h2>Input integrity</h2><pre>{e(json.dumps(manifest['input_sha256'], indent=2))}</pre>\n    <h2>Outputs</h2><ul>{links}</ul><p>{e(summary['interpretation'])}</p></html>"""
    _atomic_text(write_root / 'report.html', text, encoding='utf-8')
    environment = {'python': platform.python_version(), 'packages': {x: importlib.metadata.version(x) for x in ('numpy', 'pandas', 'scipy', 'matplotlib', 'statsmodels', 'seaborn')}}
    environment.update(runtime)
    _atomic_text(write_root / 'environment.json', json.dumps(environment, indent=2), encoding='utf-8')
    previews = write_root / 'previews'
    previews.mkdir(exist_ok=True)
    for path in sorted((output / 'figures').glob('*.tiff')):
        with io_path(path).open('rb') as handle, Image.open(handle) as image:
            image.thumbnail((1400, 1000))
            with io_path(previews / (path.stem + '.png')).open('wb') as handle:
                image.convert('RGB').save(handle, format='PNG', optimize=True)
    from backend.reporting_v04 import extend_report
    extend_report(run_dir, dict(manifest, config=applicable_config), summary, method, destination=write_root)
    return summary

def _atomic_text(path, text, encoding="utf-8"):
    temp=path.with_name(path.name+".tmp")
    temp.write_text(text,encoding=encoding)
    temp.replace(path)
