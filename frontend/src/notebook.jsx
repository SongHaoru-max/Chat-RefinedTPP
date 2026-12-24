import React, { useState, useEffect, useRef } from "react";
import {
  Commentary,
  Drafting,
  EditParagraph,
  hasParagraph,
} from "./report-writing.jsx";

export function downloadFile(name, content, type = "text/plain") {
  const el = document.createElement("a"),
    url = URL.createObjectURL(
      new Blob([content], { type: type + ";charset=utf-8" }),
    );
  el.download = name;
  el.href = url;
  el.click();
  setTimeout(() => URL.revokeObjectURL(url), 8000);
}
const plain = (s) =>
  String(s ?? "")
    .replace(/[\r\n\t]+/g, " ")
    .trim();
const tex = (s) =>
  plain(s)
    .replace(/[\x5c{}]/g, " ")
    .replace(/([&$#_%])/g, "\\$1");
export function cite(items, fmt) {
  const refs = unique(items);
  const text = refs
    .map((a) => {
      const auth = (a.authors || []).filter(Boolean);
      if (fmt === "ris")
        return (
          [
            ["TY", "JOUR"],
            ["ID", a.pmid],
            ["TI", a.title],
            ...auth.map((n) => ["AU", n]),
            ["JO", a.journal],
            ["PY", a.year],
            ["DO", a.doi],
            ["UR", a.url],
            ["N1", a.retracted ? "RETRACTED" : null],
          ]
            .filter((v) => v[1])
            .map(([k, v]) => k + "  - " + plain(v))
            .join("\r\n") + "\r\nER  -\r\n"
        );
      return (
        "@article{PMID" +
        a.pmid +
        ",\n" +
        Object.entries({
          title: a.title,
          author: auth.join(" and "),
          journal: a.journal,
          year: a.year,
          doi: a.doi,
          pmid: a.pmid,
          url: a.url,
          note: a.retracted ? "RETRACTED" : null,
        })
          .filter((x) => x[1])
          .map(([k, v]) => "  " + k + " = {" + tex(v) + "}")
          .join(",\n") +
        "\n}\n"
      );
    })
    .join(fmt === "ris" ? "\r\n" : "\n");
  downloadFile("PubMed-" + refs.length + "." + fmt, text);
}
const unique = (a) =>
  Array.from(new Map(a.map((ref) => [ref.pmid, ref])).values());
export const entryKey = (e) =>
  [
    e.row.table,
    e.row.line,
    e.accession,
    e.site,
    e.structure?.id,
    e.structure?.selected?.key,
  ].join("|");
const initial = {
  title: "",
  byline: "",
  summary: "",
  end: "",
  pins: [],
  figures: [],
  sections: ["Overview", "Selections", "Figures", "References", "Methods"],
  lang: "en",
};
export function useNotebook(api, rid) {
  const [state, set] = useState(null),
    queue = useRef(null),
    pendingBooks = useRef(new Map());
  useEffect(() => {
    set(null);
    if (!rid) {
      queue.current = null;
      return;
    }
    // A switch back to a run with a pending save must reuse that writer.
    // Starting a second GET here can restore a stale revision.
    const pending = pendingBooks.current.get(rid);
    if (pending) {
      queue.current = pending;
      set({
        rid,
        value: pending.value,
        status: pending.status,
        error: pending.error,
      });
      return () => {
        queue.current = null;
      };
    }
    const job = { rid, rev: 0 };
    queue.current = job;
    api("/runs/" + rid + "/notebook")
      .then((res) => {
        if (job !== queue.current) return;
        job.rev = res.revision;
        job.value = { ...initial, ...res.content };
        set({ rid, status: res.content ? "Saved" : "New", value: job.value });
      })
      .catch((e) => {
        if (job === queue.current) set({ rid, error: e.message });
      });
    return () => {
      queue.current = null;
    };
  }, [rid]);
  function update(patch) {
    const job = queue.current;
    if (!job?.value || job.rid !== rid) return;
    job.value = { ...job.value, ...patch };
    job.next = job.value;
    const show = (status, error) => {
      job.status = status;
      job.error = error;
      if (status === "Saved") pendingBooks.current.delete(rid);
      else pendingBooks.current.set(rid, job);
      if (queue.current === job) set({ rid, value: job.value, status, error });
    };
    show("Saving…");
    if (job.busy) return;
    job.busy = true;
    (async () => {
      try {
        while (job.next) {
          const content = job.next;
          job.next = null;
          job.rev = (
            await api("/runs/" + rid + "/notebook", {
              method: "POST",
              body: JSON.stringify({ revision: job.rev, content }),
            })
          ).revision;
        }
        show("Saved");
      } catch (e) {
        show("Not saved", e.message);
      } finally {
        job.busy = false;
      }
    })();
  }
  useEffect(() => {
    const warn = (e) => {
      if (!pendingBooks.current.size) return;
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);
  const current = state?.rid === rid ? state : null;
  const draft = current?.value;
  return {
    ...current,
    revision: queue.current?.rev ?? 0,
    update,
    retry: () => update({}),
    pin(entry) {
      if (!draft) return;
      const key = entryKey(entry),
        prev = draft.pins.find((p) => entryKey(p) === key);
      const item = {
        ...entry,
        note: prev?.note || "",
        included: prev?.included ?? true,
      };
      update({
        pins: prev
          ? draft.pins.map((p) => (entryKey(p) === key ? item : p))
          : [...draft.pins, item],
      });
    },
  };
}
export const metrics = (run, branch) => {
  const n = run?.summary?.counts || {};
  return (
    branch === "G2"
      ? [
          ["Site groups", n.n_site_groups],
          ["Tested", n.tested_site_groups],
          ["Significant", n.significant_site_groups],
        ]
      : [
          ["Protein groups", n.protein_groups],
          ["Hit contrasts", n.differential_pqe_contrast_rows],
          ["Unique hit PQEs", n.differential_unique_pqes],
        ]
  ).filter((x) => x[1] != null);
};
export function Metrics({ run, branch }) {
  return (
    <div className="wb-metrics">
      {metrics(run, branch).map(([k, v]) => (
        <div key={k}>
          <span>{k}</span>
          <b>{Number(v).toLocaleString("en-US")}</b>
        </div>
      ))}
    </div>
  );
}
export function Services({ api }) {
  const [result, set] = useState(null),
    [busy, wait] = useState(false),
    [error, err] = useState("");
  async function check() {
    wait(true);
    err("");
    set(null);
    try {
      set(await api("/workbench/services", { method: "POST" }));
    } catch (e) {
      err(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <section className="wb-services">
      <p>
        Check UniProt, PDBe, AlphaFold DB and PubMed with public examples. No
        task data are sent. This checks metadata access, not every file
        download.
      </p>
      <button className="wb-primary" disabled={busy} onClick={check}>
        {busy ? "Checking services…" : "Check now"}
      </button>
      {error && <p role="alert">{error}</p>}
      {result &&
        (!result.enabled ? (
          <p>Online lookups disabled by local settings.</p>
        ) : (
          <>
            <p>{new Date(result.checked).toLocaleString()} · cached for 60 s</p>
            {result.services.map((r) => (
              <section key={r.name}>
                <strong>{r.name}</strong>
                <b className={r.ok ? "ok" : "fault"}>
                  {r.ok ? "Reachable" : "Check failed"} · {r.ms} ms
                </b>
                {r.error && <p>{r.error}</p>}
              </section>
            ))}
          </>
        ))}
    </section>
  );
}

const paperStyle = `
*{box-sizing:border-box}body{margin:0} .wb-paper{margin:auto;max-width:920px;padding:34px;color:#192e40;background:white;font:15px/1.6 "DM Sans",Arial,sans-serif;overflow-wrap:anywhere}
.wb-paper h1,.wb-paper h2,.wb-paper h3{font-family:Manrope,Arial,sans-serif;letter-spacing:0;line-height:1.25;margin:0 0 12px;break-after:avoid}
.wb-paper h1{font-size:30px;margin-top:12px}.wb-paper h2{font-size:19px;color:#114f78;border-top:1px solid #ccdae4;padding-top:16px;margin-top:25px}
.wb-paper h3{font-size:17px;margin-top:20px}.wb-paper article{break-inside:avoid}.wb-paper p{margin:8px 0;white-space:pre-wrap;line-height:1.55;color:#243e54}.wb-paper small{display:block;color:#516a7d;font:13px/1.5 Arial,sans-serif}
.wb-paper b{color:#086667}.wb-paper img{max-width:100%;max-height:480px;display:block;margin:14px auto;object-fit:contain}
.wb-paper figure{margin:15px 0;break-inside:avoid}.wb-paper a{color:#07579c;text-decoration:underline}.wb-paper .wb-line{border-left:3px solid #0d897c;background:#f0f7f8;padding:8px 14px}
.wb-paper ol{padding-left:20px}.wb-paper li{margin:14px 0}.wb-paper pre{white-space:pre-wrap;font:12px/1.65 monospace;overflow-wrap:anywhere}
.wb-comment{margin:12px 0;padding:8px 12px;border-left:3px solid #246a88;background:#f5f9fc;overflow-wrap:anywhere}.wb-comment p{white-space:pre-wrap}
@page{size:A4;margin:15mm}@media print{.wb-paper{padding:0;font-size:11pt}.wb-paper img{max-height:112mm}.wb-paper .wb-methods,.wb-paper pre,.wb-paper li,.wb-comment{break-inside:avoid}.wb-paper h2{margin-top:18px;padding-top:11px}.wb-paper small{font-size:9pt}.wb-paper article:has(figure){break-inside:auto}.wb-paper article h3,.wb-paper article h3+p,.wb-paper article h3+p+small{break-after:avoid}.wb-paper pre{font-size:8.5pt;line-height:1.4}}
`;
function figureURL(id, f) {
  return "/api/runs/" + id + "/preview?name=" + encodeURIComponent(f);
}
function plotTitle(f) {
  return f
    .replace(/^publication_/, "")
    .replace(/\.png$/i, "")
    .replaceAll("_", " ");
}
function changeOrder(xs, i, d) {
  const res = xs.slice();
  if (i + d < 0 || i + d >= res.length) return xs;
  [res[i], res[i + d]] = [res[i + d], res[i]];
  return res;
}
const zhTitle = {
  Overview: "运行概况",
  Selections: "候选结果与结构",
  Figures: "分析图",
  References: "参考文献",
  Methods: "分析参数与来源",
};
const two = (n) =>
  Number.isFinite(+n) && n !== "" ? Number(n).toPrecision(4) : "—";
function Paper({ draft, run, branch, task, refs, plots }) {
  const zh = draft.lang === "zh",
    t = (en, cn) => (zh ? cn : en);
  const pins = draft.pins.filter((p) => p.included);
  return (
    <section className="wb-paper">
      <small>
        CHAT-REFINEDTPP　/　{branch}　·　{run.id.slice(0, 8)}　·　
        {t("Custom report", "自定义报告")}
      </small>
      <h1>{draft.title || task}</h1>
      {draft.byline && <small>{draft.byline}</small>}
      {draft.summary && <p>{draft.summary}</p>}
      <Commentary d={draft} target="summary" />
      {draft.sections.map((section) => (
        <section
          key={section}
          className={section === "Methods" ? "wb-methods" : undefined}
        >
          <h2>
            {section === "Selections" && branch === "P2"
              ? t("Protein comparisons", "蛋白对比结果")
              : zh
                ? zhTitle[section]
                : section}
          </h2>
          {section === "Overview" && (
            <>
              <p className="wb-line">
                {metrics(run, branch)
                  .map(
                    ([k, v]) =>
                      (zh
                        ? {
                            "Site groups": "位点组",
                            Tested: "参与检验",
                            Significant: "显著",
                            "Protein groups": "蛋白组",
                            "Hit contrasts": "显著对比",
                            "Unique hit PQEs": "显著 PQE 去重数",
                          }[k]
                        : k) +
                      " " +
                      v,
                  )
                  .join("　 ·　 ")}
              </p>
              <p>
                {branch === "P2"
                  ? t(
                      "Tests refer to a PQE within each treatment contrast.",
                      "统计检验针对指定处理对比中的 PQE。",
                    )
                  : t(
                      "Each Site Group has one test. Candidate mapping does not resolve ambiguous localization.",
                      "每个 Site Group 对应一次统计检验。结构映射无法消除候选定位歧义。",
                    )}
              </p>
            </>
          )}
          {section === "Selections" &&
            (pins.length ? (
              pins.map((e) => (
                <article key={entryKey(e)}>
                  <h3>
                    {e.gene !== e.accession ? e.gene + " · " : ""}
                    {e.accession} {e.site}　{e.row.id}
                  </h3>
                  <p>
                    {e.row.label}　·　Mean ΔRm {two(e.row.delta)}　·　
                    {/bh|fdr/i.test(e.row.metric) ? "BH FDR" : "Nominal P"}{" "}
                    {two(e.row.value)}　·　
                    {e.row.hit
                      ? t("Significant", "显著")
                      : t("Not significant", "未显著")}
                  </p>
                  <small>
                    {e.row.table} · {t("CSV row", "记录行")} {e.row.line} ·{" "}
                    {e.row.candidates.length} {t("member(s)", "个成员")}{" "}
                    {e.row.ambiguity
                      ? t("· ambiguous", "· 定位有歧义")
                      : ""}{" "}
                  </small>
                  <Commentary
                    d={draft}
                    target={"result:" + draft.pins.indexOf(e)}
                  />
                  {e.structure && (
                    <figure>
                      {/^data:image\/png;base64,[\w+/=]+$/.test(e.image) && (
                        <img
                          src={e.image}
                          alt={e.structure.id + " " + e.site}
                        />
                      )}
                      <small>
                        {e.structure.predicted ? "AlphaFold DB" : "PDB"}{" "}
                        {e.structure.id} · {e.structure.selected.chain} /{" "}
                        {e.structure.selected.residue}{" "}
                        {e.structure.selected.position}{" "}
                        {e.structure.predicted
                          ? " · pLDDT " + e.structure.selected.plddt
                          : ""}{" "}
                        {e.view?.mode} · {e.structure.checked}
                      </small>
                      <small>SHA-256 {e.structure.sha256}</small>
                    </figure>
                  )}
                  {e.structure && (
                    <Commentary
                      d={draft}
                      target={"structure:" + draft.pins.indexOf(e)}
                    />
                  )}
                  {e.query && draft.sections.includes("References") && (
                    <small>
                      PubMed · {e.searchSymbol} · {e.scope} · {e.retrieved} ·{" "}
                      {e.refs.map((a) => "PMID " + a.pmid).join(", ")}
                      <br />
                      {e.query}
                    </small>
                  )}
                  {e.refs.length > 0 &&
                    draft.sections.includes("References") && (
                      <Commentary
                        d={draft}
                        target={"literature:" + draft.pins.indexOf(e)}
                      />
                    )}
                  {e.note && (
                    <p className="wb-line">
                      {t("Research note", "研究备注")}　{e.note}
                    </p>
                  )}
                </article>
              ))
            ) : (
              <small>{t("No selections included.", "尚未添加候选。")}</small>
            ))}
          {section === "Figures" &&
            (!plots.length ? (
              <small>{t("No figures selected.", "未选择分析图。")}</small>
            ) : (
              plots.map((f) => {
                const info = run.figure_manifest?.figures?.find(
                  (a) => "publication_" + a.name + ".png" === f,
                );
                return (
                  <figure key={f}>
                    <img src={figureURL(run.id, f)} alt={plotTitle(f)} />
                    <figcaption>
                      {plotTitle(f)}
                      <small>
                        {info?.note} {info?.source_table || "previews/" + f}
                      </small>
                    </figcaption>
                    <Commentary
                      d={draft}
                      target={"figure:" + draft.figures.indexOf(f)}
                    />
                  </figure>
                );
              })
            ))}
          {section === "References" && !refs.length && (
            <small>{t("No references selected.", "未选入文献。")}</small>
          )}
          {section === "References" && !!refs.length && (
            <>
              <small>
                {t(
                  "Deduplicated by PMID. Matching titles may represent versions of the same study. Verify direct evidence against the original article.",
                  "按 PMID 去重。同题名记录可能为同一研究的不同版本，直接证据请核对原文。",
                )}
              </small>
              <ol>
                {refs.map((a) => (
                  <li key={a.pmid}>
                    {a.retracted && <strong>RETRACTED　</strong>}
                    {a.authors?.length
                      ? a.authors.slice(0, 3).join(", ") +
                        (a.authors.length > 3 ? " et al. " : " ")
                      : ""}
                    {a.title} {a.journal} ({a.year}){" "}
                    <a
                      href={
                        "https://pubmed.ncbi.nlm.nih.gov/" +
                        encodeURIComponent(a.pmid) +
                        "/"
                      }
                    >
                      PMID {a.pmid}
                    </a>{" "}
                    {a.doi && " · DOI " + a.doi}{" "}
                    {a.sameTitle?.length > 0 &&
                      " · " +
                        t("Related title", "同题名") +
                        " PMID " +
                        a.sameTitle.join(", ")}
                  </li>
                ))}
              </ol>
            </>
          )}
          {section === "Methods" && (
            <>
              <p>
                {run.summary?.statistical_route} ·{" "}
                {run.summary?.pipeline_metadata}
              </p>
              <pre>{JSON.stringify(run.frozen_config, null, 2)}</pre>
            </>
          )}
        </section>
      ))}
      {(draft.end || hasParagraph(draft, "discussion")) && (
        <>
          <h2>{t("Discussion", "讨论")}</h2>
          {draft.end && <p>{draft.end}</p>}
          <Commentary d={draft} target="discussion" />
        </>
      )}
      <hr />
      <small>
        {task} · {run.id} · {t("Analysis version", "分析版本")}{" "}
        {run.platform_version} · {t("Report editor", "报告编辑器")} 1.0.0
      </small>
    </section>
  );
}

export function Builder({ book, run, task, branch, open, api, modelMode }) {
  const [scope, launch] = useState(null),
    [undo, setUndo] = useState(null);
  const { value: d, update } = book;
  const paper = useRef(null),
    [busy, wait] = useState(false),
    [error, err] = useState("");
  const exportRequest = useRef(null);
  useEffect(() => () => exportRequest.current?.abort(), []);
  if (!d) return <p>{book.error || "Loading…"}</p>;
  function write(writing, remember = true) {
    if (remember) setUndo(d.writing || {});
    else setUndo(null);
    update({ writing });
  }
  const edit = (target) => <EditParagraph {...{ d, target, launch, write }} />;
  if (scope)
    return (
      <div className="wb-builder">
        <Drafting
          {...{ book, run, branch, api, write, modelMode }}
          start={scope}
          back={() => launch(null)}
        />
      </div>
    );
  const files = (run.artifacts || [])
    .filter((x) => /^previews\/[^/]+\.png$/i.test(x.path))
    .map((x) => x.path.slice(9));
  const plots = d.figures.filter((f) => files.includes(f));
  const refs = unique(d.pins.filter((p) => p.included).flatMap((p) => p.refs));
  const modify = (i, patch) =>
    update({ pins: d.pins.map((e, k) => (i === k ? { ...e, ...patch } : e)) });
  function move(list, i, dir) {
    update({ [list]: changeOrder(d[list], i, dir) });
  }
  function toggle(list, key) {
    update({
      [list]: d[list].includes(key)
        ? d[list].filter((a) => a !== key)
        : [...d[list], key],
    });
  }
  async function output(print) {
    if (exportRequest.current) return;
    const controller = new AbortController();
    exportRequest.current = controller;
    err("");
    wait(true);
    try {
      const copy = paper.current.querySelector(".wb-paper").cloneNode(true);
      for (const img of copy.querySelectorAll("img")) {
        if (img.src.startsWith("data:image/png;base64,")) continue;
        const r = await fetch(img.src, {
          credentials: "same-origin",
          signal: controller.signal,
        });
        if (!r.ok)
          throw Error("Figure unavailable. Refresh or remove " + img.alt);
        const blob = await r.blob();
        if (blob.type !== "image/png") throw Error("Unexpected image format");
        img.src = await new Promise((ok, bad) => {
          const reader = new FileReader();
          reader.onload = () => ok(reader.result);
          reader.onerror = bad;
          reader.readAsDataURL(blob);
        });
      }
      const html =
        '<!doctype html><html lang="' +
        (d.lang === "zh" ? "zh" : "en") +
        '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'"><title>Chat-RefinedTPP · ' +
        branch +
        "</title><style>" +
        paperStyle +
        "</style></head><body>" +
        copy.outerHTML +
        "</body></html>";
      if (controller.signal.aborted) return;
      if (print) {
        const frame = document.createElement("iframe");
        frame.style.cssText =
          "position:fixed;left:-3000px;top:0;width:860px;height:1000px";
        frame.srcdoc = html;
        frame.onload = () => {
          if (!controller.signal.aborted) frame.contentWindow.print();
          setTimeout(() => frame.remove(), 60000);
        };
        document.body.append(frame);
      } else
        downloadFile(
          "Report-" + branch + "-" + run.id.slice(0, 8) + ".html",
          html,
          "text/html",
        );
    } catch (e) {
      if (!controller.signal.aborted) err(e.message);
    } finally {
      exportRequest.current = null;
      wait(false);
    }
  }
  const field = (key, name, multi = false) => {
    const Input = multi ? "textarea" : "input";
    return (
      <label>
        {name}
        <Input
          aria-label={name}
          maxLength={multi ? 8000 : 200}
          rows={multi ? 3 : undefined}
          value={d[key]}
          placeholder={key === "title" ? task : ""}
          onChange={(e) => update({ [key]: e.target.value })}
        />
      </label>
    );
  };
  return (
    <div className="wb-builder">
      <div className="wb-toolrow">
        <span>
          {book.error || book.status}
          {book.status === "Not saved" && (
            <button onClick={book.retry}>Retry save</button>
          )}{" "}
          · {d.pins.filter((e) => e.included).length} selected · {refs.length}{" "}
          {refs.length === 1 ? "reference" : "references"}
        </span>
        {undo && (
          <button
            disabled={busy}
            onClick={() => {
              update({ writing: undo });
              setUndo(null);
            }}
          >
            Undo model edit
          </button>
        )}
        <button disabled={busy} onClick={() => launch("full")}>
          Draft with model
        </button>
        <button disabled={busy} onClick={() => output(true)}>
          Print / PDF
        </button>
        <button
          className="wb-primary"
          disabled={busy}
          onClick={() => output(false)}
        >
          {busy ? "Preparing…" : "Export HTML ↓"}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="wb-columns">
        <div className="wb-editor">
          <label>
            Report language
            <select
              value={d.lang}
              onChange={(e) => update({ lang: e.target.value })}
            >
              <option value="en">English</option>
              <option value="zh">中文</option>
            </select>
          </label>
          {field("title", "Title")}
          {field("byline", "Author / project")}
          {field("summary", "Summary", true)}
          {edit("summary")}
          <h3>Sections</h3>
          {[
            ...d.sections,
            ...initial.sections.filter((x) => !d.sections.includes(x)),
          ].map((n, i) => (
            <div className="wb-choice" key={n}>
              <label>
                <input
                  type="checkbox"
                  checked={d.sections.includes(n)}
                  onChange={() => toggle("sections", n)}
                />
                {n}
              </label>
              {i < d.sections.length && (
                <>
                  <button
                    aria-label={"Move " + n + " up"}
                    disabled={!i}
                    onClick={() => move("sections", i, -1)}
                  >
                    ↑
                  </button>
                  <button
                    aria-label={"Move " + n + " down"}
                    disabled={i === d.sections.length - 1}
                    onClick={() => move("sections", i, 1)}
                  >
                    ↓
                  </button>
                </>
              )}
            </div>
          ))}
          <h3>Saved selections · {d.pins.length}</h3>
          <button onClick={() => open(null)}>Browse results →</button>
          {d.pins.map((p, i) => (
            <article key={entryKey(p)}>
              <label>
                <input
                  type="checkbox"
                  checked={p.included}
                  onChange={() => modify(i, { included: !p.included })}
                />
                {p.accession} {p.site} · {p.row.id}
              </label>
              <small>
                {p.row.label} · {p.refs.length}{" "}
                {p.refs.length === 1 ? "reference" : "references"}
                {branch === "G2"
                  ? " · " + (p.structure?.id || "No structure")
                  : ""}
              </small>
              <textarea
                aria-label={"Notes " + p.row.id}
                placeholder="Research note…"
                value={p.note}
                maxLength={4000}
                onChange={(e) => modify(i, { note: e.target.value })}
              />
              {p.included && d.sections.includes("Selections") && (
                <>
                  {edit("result:" + i)}
                  {p.structure && edit("structure:" + i)}
                  {p.refs.length > 0 &&
                    d.sections.includes("References") &&
                    edit("literature:" + i)}
                </>
              )}
              <button onClick={() => open(p)}>Inspect</button>{" "}
              <button
                aria-label="Move selection up"
                disabled={!i}
                onClick={() => move("pins", i, -1)}
              >
                ↑
              </button>{" "}
              <button
                aria-label="Move selection down"
                disabled={i === d.pins.length - 1}
                onClick={() => move("pins", i, 1)}
              >
                ↓
              </button>{" "}
              <button
                onClick={() => {
                  if (confirm("Remove selection and its note from this draft?"))
                    update({ pins: d.pins.filter((_, k) => i !== k) });
                }}
              >
                Remove
              </button>
            </article>
          ))}
          <h3>Run figures</h3>
          {files.map((f) => (
            <React.Fragment key={f}>
              <label className="wb-file">
                <input
                  type="checkbox"
                  checked={d.figures.includes(f)}
                  onChange={() => toggle("figures", f)}
                />
                {f.startsWith("publication_") ? "Publication · " : ""}
                {plotTitle(f)}
              </label>
              {d.figures.includes(f) &&
                d.sections.includes("Figures") &&
                edit("figure:" + d.figures.indexOf(f))}
            </React.Fragment>
          ))}
          <h3>Bibliography</h3>
          <button disabled={!refs.length} onClick={() => cite(refs, "ris")}>
            RIS ↓
          </button>{" "}
          <button disabled={!refs.length} onClick={() => cite(refs, "bib")}>
            BibTeX ↓
          </button>
          {field("end", "Discussion", true)}
          {edit("discussion")}
          <small>
            Saved to the current local run. Original reports and analysis files
            remain unchanged.
          </small>
        </div>
        <div className="wb-preview" ref={paper}>
          <Paper draft={d} {...{ run, branch, task, refs, plots }} />
        </div>
      </div>
    </div>
  );
}
