import React, { useState, useEffect } from "react";
export function DesignChecks({ report }) {
  if (!report) return null;
  return (
    <section className="design-checks">
      <h3>{report.ok ? "Design checks passed" : "Inputs need attention"}</h3>
      <p className="quiet-note">{report.scope}</p>
      {report.errors.map((t, i) => (
        <p className="error-card" key={i}>
          {t}
        </p>
      ))}
      {report.warnings.map((t, i) => (
        <p className="warning-card" key={i}>
          {t}
        </p>
      ))}
      <div className="pairing">
        {report.pairing.map((p) => (
          <span key={p.replicate}>
            {p.replicate} {p.numerator}/{p.denominator}{" "}
          </span>
        ))}
      </div>
      {report.reference_accession_check&&<p>Peptide accessions present in FASTA: {report.reference_accession_check.present_in_fasta}/{report.reference_accession_check.peptide_accessions}. {report.reference_accession_check.scope}</p>}
      {Object.entries(report.files).map(([slot, f]) => (
        <details key={slot} open>
          <summary>
            {slot} ·{" "}
            {f.rows !== undefined
              ? `${f.rows} raw rows`
              : `${f.sequences} sequences`}
          </summary>
          {f.rows !== undefined && (
            <>
              <p>
                {f.complete_positive_reporter_rows} rows with complete positive
                reporters across detected samples. These are raw rows, before
                PQE/Site Group construction.
              </p>
              {f.samples.map((s) => (
                <p key={s.id}>
                  Sample {s.id} → {f.sample_mapping[s.id] || "Unmapped"} · TMT{" "}
                  {Object.keys(s.channels).join(", ")}
                </p>
              ))}
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Channel</th>
                      <th>Missing</th>
                      <th>Non numeric</th>
                      <th>Non finite</th>
                      <th>≤0</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(f.channels).map(([c, v]) => (
                      <tr key={c}>
                        <td>{c}</td>
                        <td>{v.missing}</td>
                        <td>{v.non_numeric}</td>
                        <td>{v.non_finite}</td>
                        <td>{v.non_positive}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </details>
      ))}
    </section>
  );
}
export function CompareRuns({ task, api, onCopy }) {
  const compareSeq=React.useRef(0);
  const [left, setLeft] = useState(""),
    [right, setRight] = useState(""),
    [data, setData] = useState(null),
    [error, setError] = useState(""), [notice,setNotice]=useState("");
  return (
    <details className="compare-runs">
      <summary>Compare two runs</summary>
      <p>
        Compare frozen configurations, recorded routes and counts within this
        task.
      </p>
      {[
        [left, setLeft, "Reference run"],
        [right, setRight, "Comparison run"],
      ].map(([v, set, label]) => (
        <label key={label}>
          {label}
          <select
            value={v}
            onChange={(e) => {
              compareSeq.current++;
              set(e.target.value);
              setData(null);
              setNotice("");setError("");
            }}
          >
            <option value="">Choose run</option>
            {task.runs.map((r) => (
              <option key={r.id} value={r.id}>
                {r.id.slice(0, 8)} · {r.status}
              </option>
            ))}
          </select>
        </label>
      ))}
      <button
        disabled={!left || !right || left === right}
        onClick={async () => {
          const seq=++compareSeq.current;
          try {
            const answer=await api('/tasks/'+task.id+'/compare?left='+left+'&right='+right);
            if(seq!==compareSeq.current)return;
            setData(answer);setError("");
          }catch(e){
            if(seq===compareSeq.current)setError(e.message);
          }
        }}
      >
        Compare frozen evidence
      </button>
      <button disabled={!left} onClick={async()=>{if(!window.confirm("Replace the saved draft configuration and design with this run's settings? Current uploaded files stay in place. No analysis starts."))return;try{const r=await api(`/runs/${left}/copy-configuration`,{method:'POST'});setNotice(r.note);setError('');await onCopy?.()}catch(e){setError(e.message)}}}>Copy reference settings to draft</button>
      {notice&&<p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <p className={!data.same_inputs ? "warning-card" : ""}>
            {data.same_inputs
              ? "Input hashes match."
              : "Inputs differ or hashes are unavailable. Count differences cannot be attributed to settings alone."}
          </p>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Field</th>
                  <th>{left.slice(0, 8)}</th>
                  <th>{right.slice(0, 8)}</th>
                </tr>
              </thead>
              <tbody>
                {data.configuration_differences.map((d) => (
                  <tr key={d.field}>
                    <td>{d.field}</td>
                    <td>{JSON.stringify(d.left)}</td>
                    <td>{JSON.stringify(d.right)}</td>
                  </tr>
                ))}
                <tr>
                  <td>Route</td>
                  <td>
                    {data.left.summary?.statistical_route || "Unavailable"}
                  </td>
                  <td>
                    {data.right.summary?.statistical_route || "Unavailable"}
                  </td>
                </tr>
                {[
                  ...new Set([
                    ...Object.keys(data.left.summary?.counts || {}),
                    ...Object.keys(data.right.summary?.counts || {}),
                  ]),
                ].map((k) => (
                  <tr key={k}>
                    <td>{k}</td>
                    <td>
                      {JSON.stringify(
                        data.left.summary?.counts[k] ?? "Unavailable",
                      )}
                    </td>
                    <td>
                      {JSON.stringify(
                        data.right.summary?.counts[k] ?? "Unavailable",
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {data.result_comparison&&<section><h4>Exported result comparison · {data.result_comparison.unit}</h4>{data.result_comparison.limitations.map((x,i)=><p className="warning-card" key={i}>{x}</p>)}{data.result_comparison.comparisons.map(c=><details key={c.table}><summary>{c.table} · shared hits {c.shared_hits}</summary><p>Left hits: {c.left_hits}; right hits: {c.right_hits}; left only: {c.left_only_hits}; right only: {c.right_only_hits}; direction reversals among shared rows: {c.direction_reversals}.</p><p>Exported rows: {c.left_rows} / {c.right_rows}; shared: {c.shared_rows}.</p><pre>{JSON.stringify({left_only_hit_ids:c.left_only_hit_ids,right_only_hit_ids:c.right_only_hit_ids,left_only_tested_ids:c.left_only_tested_ids,right_only_tested_ids:c.right_only_tested_ids,direction_reversal_ids:c.direction_reversal_ids},null,2)}</pre></details>)}</section>}
          <p className="quiet-note">{data.scope}</p>
        </>
      )}
    </details>
  );
}
export function Replot({ run, api }) {
  const [state, setState] = useState(""),
    [error, setError] = useState("");
  useEffect(() => {
    if (!["queued","running"].includes(state)) return;
    const id = setInterval(
      () =>
        api(`/runs/${run.id}/replot`)
          .then((d) => {setState(d.status);setError(d.error||"");})
          .catch((e) => {
            setError(e.message);
            setState("failed");
          }),
      1500,
    );
    return () => clearInterval(id);
  }, [state, run.id]);
  return (
    <section className="replot-panel">
      <button
        disabled={Object.values(run.report_jobs||{}).some(j=>j?.status==="running") || ["submitting","queued","running"].includes(state) || ["queued","running"].includes(run.figures_status) || run.analysis_status !== "succeeded"}
        onClick={async () => {
          try {
            setError("");
            setState("submitting");
            const d = await api(`/runs/${run.id}/replot`, { method: "POST" });
            setState(d.status);
          } catch (e) {
            setState("failed");
            setError(e.message);
          }
        }}
      >
        {state === "running"
          ? "Rendering figures…"
          : "Redraw figures"}
      </button>
      <p className="quiet-note">
        From supported frozen result tables. Exports TIFF, PDF and PNG; original
        outputs are retained.
      </p>
      {state && !(state==="succeeded" && ["queued","running"].includes(run.figures_status)) && (
        <p role="status">
          {state === "succeeded"
            ? "Figures ready. See Publication figures below."
            : state}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}

export function FigureGallery({run,onOpen,onAsk}) {
  const manifest=run.figure_manifest;
  const original=(run.artifacts||[]).filter(f=>f.path.startsWith('previews/')&&!f.path.split('/').at(-1).startsWith('publication_'));
  const url=path=>`/api/runs/${run.id}/download?path=${encodeURIComponent(path)}`;
  const preview=name=>`/api/runs/${run.id}/preview?name=${encodeURIComponent(name)}`;
  return <section className="figure-gallery">
    <h3>Figures · run {run.id.slice(0,8)}</h3>
    <p role="status">Publication figures: {run.figures_status==='succeeded'?'ready':run.figures_status?.replaceAll('_',' ')||'not started'}</p>
    {run.figures_error&&<p className="error-card">{run.figures_error}</p>}
    {manifest?.figures?.map(f=><figure key={f.name}>
      <button className="figure-open" onClick={()=>onOpen(preview(`publication_${f.name}.png`),f.name)}><img loading="lazy" src={preview(`publication_${f.name}.png`)} alt={f.name.replaceAll('_',' ')}/></button>
      <figcaption><strong>{f.name.replaceAll('_',' ')}</strong><p>{f.note}</p><small>Source: {f.source_table}</small></figcaption>
      <div className="figure-actions">{['png','pdf','tiff'].map(ext=><a key={ext} href={url(`publication_figures/${f.name}.${ext}`)}>{ext.toUpperCase()} ↓</a>)}<button onClick={()=>onAsk(f)}>Ask Agent about this figure →</button></div>
    </figure>)}
    {manifest?.limitations?.length>0&&<details><summary>Rendering coverage & notes</summary>{manifest.limitations.map((t,i)=><p key={i}>{t}</p>)}</details>}
    {!manifest&&<p>New runs render automatically after analysis. For older runs, select Redraw figures. Original figures and analysis tables remain available.</p>}
    {!!original.length&&<details className="original-figures"><summary>Original script figures · {original.length}</summary>{original.map(f=><figure key={f.path}><button className="figure-open" onClick={()=>onOpen(preview(f.path.split('/').at(-1)),f.path)}><img loading="lazy" src={preview(f.path.split('/').at(-1))} alt={f.path}/></button><figcaption>{f.path.split('/').at(-1)}</figcaption></figure>)}</details>}
  </section>;
}

export function ModelConfiguration({api,busy,onChange}) {
  const [config,setConfig]=useState(null),[working,setWorking]=useState(false),[result,setResult]=useState(''),[error,setError]=useState('');
  useEffect(()=>{let alive=true;api('/model/config').then(d=>{if(alive)setConfig(d)}).catch(e=>{if(alive)setError(e.message)});return()=>{alive=false};},[]);
  async function reload(){setWorking(true);setResult('');setError('');try{setConfig(await api('/model/config/reload',{method:'POST'}));await onChange();}catch(e){setError(e.message)}finally{setWorking(false)}}
  async function test(){setWorking(true);setResult('');setError('');try{const d=await api('/model/test',{method:'POST'});setResult(`Connected · ${d.model} · ${d.protocol} · ${d.thinking}`);}catch(e){setError(e.message);try{setConfig(await api('/model/config'))}catch{}}finally{setWorking(false)}}
  return <section className="model-configuration"><h3>Model configuration</h3>
    {config&&<><p>{config.ready?'Configuration ready · connection not yet verified':'Configuration needs attention'}</p><p>Expected file: <code>{config.env_path}</code></p><p>.env: {config.env_file_exists?'found':'not found'} · Model enabled: {config.enabled?'yes':'no'}<br/>API key: {config.fields_present.OPENAI_API_KEY?'set':'missing'} · Model name: {config.fields_present.OPENAI_MODEL?'set':'missing'}</p>
    {config.issues.map((t,i)=><p className="warning-card" key={i}>{t}</p>)}<p>Save .env next to start.bat, then reload configuration. No API key is shown here.</p></>}
    <div className="model-config-actions"><button disabled={working||busy} onClick={reload}>{working?'Please wait…':'Reload configuration'}</button><button disabled={working||busy||!config?.ready} onClick={test}>Test model connection</button></div>
    {result&&<p role="status">{result}</p>}{error&&<p role="alert" className="error-card">{error}</p>}
  </section>;
}
