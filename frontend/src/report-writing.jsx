import React, { useEffect, useRef, useState } from "react";

// The browser only supplies the requested section and a saved revision.
// Evidence, allowed output sections and source labels come from the server.
const titles = {
  summary: ["Summary", "摘要"],
  discussion: ["Discussion", "讨论"],
  structure: ["Structure", "结构解读"],
  literature: ["Literature", "文献解读"],
  result: ["Interpretation", "结果解读"],
  figure: ["Figure legend", "图注"],
};
const title = (target, zh = false) => titles[target.split(":")[0]][+zh];
function pinID(p) {
  return [
    p.row.table,
    p.row.line,
    p.row.id,
    p.row.hit,
    p.row.delta,
    p.row.metric,
    p.row.value,
    p.accession,
    p.site,
    p.structure?.id,
    p.structure?.selected?.key,
    p.structure?.sha256,
    p.structure?.selected?.chain,
  ];
}
function slot(d, target) {
  const [kind, i] = target.split(":");
  if (kind === "figure") return "plot|" + d.figures[i];
  return i === undefined ? kind : kind + "|" + JSON.stringify(pinID(d.pins[i]));
}
function stamp(d, target) {
  const refs = (p) => [
    p.searchSymbol,
    p.scope,
    p.refs.map((x) => [x.pmid, x.retracted]),
  ];
  const [kind, i] = target.split(":");
  const body =
    i === undefined
      ? [
          d.sections.filter((s) => s !== "Methods").sort(),
          d.sections.includes("Selections")
            ? d.pins
                .filter((p) => p.included)
                .map((p) => [
                  pinID(p),
                  d.sections.includes("References") ? refs(p) : [],
                ])
            : [],
          d.sections.includes("Figures") ? d.figures : [],
        ]
      : kind === "literature"
        ? refs(d.pins[i])
        : [];
  return JSON.stringify([d.lang, body]);
}
function current(d, target) {
  const note = d.writing?.[slot(d, target)];
  return note && note.stamp === stamp(d, target) ? note : null;
}

export function Commentary({ d, target }) {
  const note = current(d, target);
  if (!note || !note.text.trim()) return null;
  const zh = d.lang === "zh";
  return (
    <div className="wb-comment">
      <small>
        {title(target, zh)} · {zh ? "模型辅助" : "Model-assisted"}
        {note.edited ? (zh ? " · 已编辑" : " · edited") : ""} · {note.model} ·{" "}
        {note.generated}
      </small>
      <p>{note.text}</p>
      <small>
        {zh ? "依据" : "Sources"} · {note.sources.join("  /  ")}
        {note.abstracts?.length > 0 && (
          <>
            {" "}
            · {zh ? "含摘要节选" : "Abstract excerpts"} · PMID{" "}
            {[...new Set(note.abstracts)].join(", ")}
          </>
        )}
      </small>
    </div>
  );
}

export function EditParagraph({ d, target, launch, write }) {
  const name = slot(d, target),
    note = current(d, target),
    old = d.writing?.[name];
  return (
    <div className="wa-field">
      {note && (
        <label>
          {title(target)} · {note.model}
          <textarea
            rows={4}
            maxLength={4000}
            aria-label={"Edit " + target}
            value={note.text}
            onChange={(e) =>
              write(
                {
                  ...d.writing,
                  [name]: { ...note, text: e.target.value, edited: true },
                },
                false,
              )
            }
          />
        </label>
      )}
      {old && !note && (
        <small>
          Language or sources changed. Earlier text is hidden from the report.
        </small>
      )}
      <button type="button" className="wa-link" onClick={() => launch(target)}>
        {old ? "Redraft" : "Draft"} {title(target).toLowerCase()} ↗
      </button>
      {old && (
        <button
          type="button"
          className="wa-link"
          onClick={() => {
            const next = { ...d.writing };
            delete next[name];
            write(next);
          }}
        >
          Remove text
        </button>
      )}
    </div>
  );
}
export function choices(d) {
  const options = {
    summary: "Summary",
    discussion: "Discussion",
    full: "Full draft · all included sections",
  };
  if (d.sections.includes("Selections"))
    d.pins.forEach((p, i) => {
      if (!p.included) return;
      const label = [
        p.row.id,
        p.accession,
        p.site,
        p.row.label,
        p.structure?.id,
        p.structure?.selected?.chain,
      ]
        .filter(Boolean)
        .join(" · ");
      options["result:" + i] = "Interpretation · " + label;
      if (p.structure) options["structure:" + i] = "Structure · " + label;
      if (p.refs.length && d.sections.includes("References"))
        options["literature:" + i] = "Literature · " + label;
    });
  if (d.sections.includes("Figures"))
    d.figures.forEach((f, i) => {
      options["figure:" + i] = "Legend · " + f.replaceAll("_", " ");
    });
  return options;
}

function EvidenceReview({ preview }) {
  const { run, rows, figures } = preview.evidence;
  return (
    <div className="wa-evidence">
      <article>
        <b>
          {run.branch} · {run.unit}
        </b>
        <small>
          {run.route} · {preview.sources.run}
        </small>
        {run.counts && (
          <p>
            {Object.entries(run.counts)
              .map(([k, v]) => k.replaceAll("_", " ") + " " + v)
              .join(" · ")}
          </p>
        )}
      </article>
      {Object.entries(rows).map(([k, row]) => {
        const st = row.structure,
          lit = row.literature;
        return (
          <article key={k}>
            <b>
              {[row.id, row.accession, row.site, row.label]
                .filter(Boolean)
                .join(" · ")}
            </b>
            <p>
              Mean ΔRm {row.delta ?? "—"} · {row.metric} {row.value ?? "—"} ·{" "}
              {row.hit ? "Significant" : "Not significant"}
              {row.ambiguity ? " · ambiguous" : ""}
            </p>
            <small>{preview.sources[k]}</small>
            {st && (
              <p>
                {st.predicted ? "AlphaFold DB · prediction" : "PDB"} {st.id} ·{" "}
                {st.chain} / {st.residue} {st.position}
                {st.predicted && st.plddt != null ? " · pLDDT " + st.plddt : ""}
              </p>
            )}
            {lit && (
              <>
                <p>
                  PubMed · {lit.search_term} · {lit.scope}
                </p>
                {lit.references.map((a) => (
                  <div key={a.pmid}>
                    <small>
                      PMID {a.pmid} · {a.title}
                    </small>
                    {a.abstract_excerpt && (
                      <details>
                        <summary>Abstract excerpt</summary>
                        <p>{a.abstract_excerpt}</p>
                      </details>
                    )}
                  </div>
                ))}
              </>
            )}
          </article>
        );
      })}
      {Object.entries(figures).map(([k, f]) => (
        <article key={k}>
          <b>Figure · {f.name.replaceAll("_", " ")}</b>
          <small>
            {[f.note, f.source].filter(Boolean).join(" · ") ||
              "File name only. No image data."}
          </small>
        </article>
      ))}
    </div>
  );
}
export function Drafting({
  book,
  run,
  branch,
  api,
  start,
  back,
  write,
  modelMode,
}) {
  const d = book.value,
    options = choices(d);
  const [target, setTarget] = useState(start),
    [abstracts, setAbstracts] = useState(false),
    [preview, setPreview] = useState(null),
    [response, setResponse] = useState(null),
    [busy, setBusy] = useState(""),
    [error, setError] = useState(""),
    [items, setItems] = useState([]);
  const controller = useRef(null),
    panel = useRef(null);
  useEffect(() => () => controller.current?.abort(), []);
  const ready = ["Saved", "New"].includes(book.status) && !book.error;
  const endpoint = "/runs/" + run.id + "/notebook/assist/";
  const count = items.filter((i) => i.use && i.value.trim()).length;
  const canRead =
    Object.keys(options).some((k) => k.startsWith("literature:")) &&
    (target.startsWith("literature:") ||
      ["full", "summary", "discussion"].includes(target));
  function clear() {
    setPreview(null);
    setResponse(null);
    setItems([]);
    setError("");
  }
  function cancel() {
    controller.current?.abort();
    controller.current = null;
    setBusy("");
    clear();
    setError(
      "Stopped waiting. A submitted request may still use provider quota. Draft unchanged.",
    );
  }
  async function request(send) {
    if (controller.current || !ready || (send && !preview)) return;
    const ac = new AbortController();
    controller.current = ac;
    setBusy(send ? "Writing…" : "Checking sources…");
    setError("");
    if (!send) clear();
    try {
      const result = await api(endpoint + (send ? "generate" : "preview"), {
        method: "POST",
        signal: ac.signal,
        body: JSON.stringify(
          send
            ? { token: preview.token }
            : {
                revision: book.revision,
                target,
                abstracts: canRead && abstracts,
              },
        ),
      });
      if (ac.signal.aborted) return;
      if (send) {
        setResponse(result);
        setItems(
          result.suggestions.map((s) => ({ ...s, value: s.text, use: false })),
        );
      } else setPreview(result);
      requestAnimationFrame(() =>
        panel.current?.scrollIntoView({
          block: window.innerWidth <= 760 ? "start" : "nearest",
        }),
      );
      if (panel.current) panel.current.scrollTop = 0;
    } catch (e) {
      if (!ac.signal.aborted) {
        setError(e.message);
        setPreview(null);
      }
    } finally {
      if (controller.current === ac) {
        setBusy("");
        controller.current = null;
      }
    }
  }
  function accept() {
    if (!ready || book.revision !== response.revision) {
      setError("Draft changed. Review the sources again.");
      return;
    }
    const writing = { ...d.writing };
    for (const s of items.filter((i) => i.use && i.value.trim())) {
      writing[slot(d, s.target)] = {
        text: s.value.trim(),
        edited: s.value.trim() !== s.text,
        model: response.provider.model,
        generated: response.generated,
        stamp: stamp(d, s.target),
        sources: s.sources,
        abstracts: Object.entries(preview.evidence.rows).flatMap(([k, row]) =>
          preview.evidence.targets[s.target].includes(
            k.replace("result:", "literature:"),
          )
            ? (row.literature?.references || [])
                .filter((a) => a.abstract_excerpt)
                .map((a) => a.pmid)
            : [],
        ),
      };
    }
    write(writing);
    back();
  }
  const patch = (n, obj) =>
    setItems(items.map((item, i) => (i === n ? { ...item, ...obj } : item)));
  return (
    <>
      <div className="wb-toolrow">
        <span>
          Model assistance · {branch} · {run.id.slice(0, 8)} ·{" "}
          {d.lang === "zh" ? "中文" : "English"}
        </span>
        {busy && <button onClick={cancel}>Stop waiting</button>}
        <button disabled={!!busy} onClick={back}>
          ← Back to editor
        </button>
        {response && (
          <button
            className="wb-primary"
            disabled={!count || !ready}
            onClick={accept}
          >
            Accept selected ({count})
          </button>
        )}
      </div>
      <div className="wb-columns wa-panel">
        <aside className="wb-editor">
          <div className="wa-kicker">01　Choose content</div>
          <label>
            Report section
            <select
              aria-label="Report section"
              value={target}
              disabled={!!busy}
              onChange={(e) => {
                setTarget(e.target.value);
                setAbstracts(false);
                clear();
              }}
            >
              {Object.entries(options).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <p>
            {branch === "P2"
              ? "Treatment contrasts are tested at PQE level."
              : "Each Site Group has one test. Mapping a candidate does not establish localization."}
          </p>
          {canRead && (
            <>
              <label className="wa-check">
                <input
                  type="checkbox"
                  checked={abstracts}
                  disabled={!!busy}
                  onChange={(e) => {
                    setAbstracts(e.target.checked);
                    clear();
                  }}
                />{" "}
                Include abstract excerpts
              </label>
              <small>
                {abstracts
                  ? "Preview requests the selected PMIDs from PubMed. Only the displayed excerpts go to the model."
                  : "Uses selected citation metadata only. No abstracts or full papers."}
              </small>
            </>
          )}
          <div className="wa-kicker">02　Check before sending</div>
          <p>
            Review saved evidence locally. Raw uploads, images, coordinates,
            private notes and chat history stay out of this request.
          </p>
          <button disabled={!!busy || !ready} onClick={() => request(false)}>
            {preview ? "Refresh evidence" : "Preview evidence"}
          </button>
          {!ready && <p role="status">{book.error || book.status}</p>}
          <div className="wa-kicker">03　Request a draft</div>
          {preview?.provider.enabled ? (
            <p>
              <b>{preview.provider.model}</b>
              <br />
              {preview.provider.host} · {preview.provider.protocol}
            </p>
          ) : !modelMode || preview ? (
            <p>
              Model disabled. You can still review evidence and write manually.{" "}
              <a href="/api/resources/api-setup" download>
                Setup guide ↓
              </a>
            </p>
          ) : (
            <p>Preview the evidence to see the configured model and host.</p>
          )}
          <button
            className="wb-primary"
            disabled={!!busy || !preview?.token || !!response || !ready}
            onClick={() => request(true)}
          >
            Send to model
          </button>
          <p>
            One request may use API quota. To generate again, refresh the
            evidence.
          </p>
          {busy && (
            <p role="status" className="wa-pending">
              {busy}
            </p>
          )}
          {error && <p role="alert">{error}</p>}
          {response && (
            <p>
              Unchecked proposals are discarded when you leave. Manual notes and
              statistics stay in place.
            </p>
          )}
        </aside>
        <section className="wb-preview" ref={panel}>
          <div className="wb-paper">
            {!preview ? (
              <>
                <h1>Draft from verified evidence</h1>
                <p>
                  Choose one passage or a full draft. Nothing is sent to a model
                  until you confirm the preview.
                </p>
                <h2>Included in this report</h2>
                <p>
                  {d.sections.includes("Selections")
                    ? d.pins.filter((p) => p.included).length
                    : 0}{" "}
                  selections ·{" "}
                  {d.sections.includes("Figures") ? d.figures.length : 0}{" "}
                  figures
                </p>
                <p>
                  To change the selection, return to the editor. Only included
                  sections are considered. Figure legends use source metadata,
                  never image pixels.
                </p>
                <h2>Review each suggestion</h2>
                <p>
                  Edit and accept passages individually. The preview and export
                  label accepted model text with its source and model. A
                  paragraph can be removed or rewritten later.
                </p>
              </>
            ) : (
              <>
                <h1>
                  {response ? "Review proposed text" : "Evidence preview"}
                </h1>
                {preview.warnings.map((w, i) => (
                  <p role="alert" key={i}>
                    {w}
                  </p>
                ))}
                {response && (
                  <>
                    <p>
                      Check every claim, citation and interpretation against the
                      original sources. Only accepted text enters the report.
                    </p>
                    {Object.entries(response.rejected).map(([k, v]) => (
                      <p key={k} role="alert">
                        {options[k]} · {v}
                      </p>
                    ))}
                    {items.length > 0 && (
                      <button
                        onClick={() =>
                          setItems(
                            items.map((i) => ({
                              ...i,
                              use: count !== items.length,
                            })),
                          )
                        }
                      >
                        {count === items.length
                          ? "Clear all"
                          : "Select all passages"}
                      </button>
                    )}
                    {items.map((s, i) => (
                      <article key={s.target} className="wa-proposal">
                        <label className="wa-check">
                          <input
                            aria-label={"Accept " + s.target}
                            type="checkbox"
                            checked={s.use}
                            onChange={(e) =>
                              patch(i, { use: e.target.checked })
                            }
                          />
                          <b>{options[s.target]}</b>
                        </label>
                        {current(d, s.target) && (
                          <details>
                            <summary>Review text being replaced</summary>
                            <p>{current(d, s.target).text}</p>
                          </details>
                        )}
                        <textarea
                          aria-label={"Proposal " + s.target}
                          value={s.value}
                          maxLength={4000}
                          rows={4}
                          onChange={(e) => patch(i, { value: e.target.value })}
                        />
                        <small>Sources · {s.sources.join(" / ")}</small>
                      </article>
                    ))}
                    <button
                      className="wb-primary"
                      disabled={!count || !ready}
                      onClick={accept}
                    >
                      Apply to report ({count})
                    </button>
                  </>
                )}
                {!response && (
                  <>
                    <p>
                      These are the data for one model request. The application
                      adds fixed writing instructions. Preview expires in ten
                      minutes.
                    </p>
                    <EvidenceReview preview={preview} />
                  </>
                )}
                <details open={!response}>
                  <summary>Exact evidence payload</summary>
                  <pre className="wa-json">
                    {JSON.stringify(preview.evidence, null, 2)}
                  </pre>
                </details>
              </>
            )}
          </div>
        </section>
      </div>
    </>
  );
}
export const hasParagraph = (d, target) => !!current(d, target)?.text.trim();
