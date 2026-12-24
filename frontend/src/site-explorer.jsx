import React, { useState, useEffect, useMemo, useRef } from "react";
import "./site-explorer.css";
import { cite, entryKey } from "./notebook.jsx";
function Abstract({ api, pmid }) {
  const [state, set] = useState({});
  async function load() {
    set({ busy: true });
    try {
      set(await post(api, "/citations/" + pmid + "/abstract", {}));
    } catch (e) {
      set({ error: e.message });
    }
  }
  return (
    <div className="wb-abstract">
      <button
        className="sx-link"
        onClick={() => (state.abstract != null ? set({}) : load())}
        disabled={state.busy}
      >
        {state.busy
          ? "Loading…"
          : state.abstract != null
            ? "Hide abstract"
            : "View abstract"}
      </button>
      {state.error && <small role="alert">{state.error}</small>}
      {state.abstract != null && (
        <div>
          {state.abstract || "No abstract supplied."}
          <small>{state.rights}</small>
        </div>
      )}
    </div>
  );
}

const ext = { target: "_blank", rel: "noopener noreferrer" };
const num = (value) =>
  value && Number.isFinite(+value) ? (+value).toPrecision(3) : "—";
const keyOf = (row) => (row ? row.table + "|" + row.id : "");
const nameOf = (c) => c.accession + (c.site ? ":" + c.site : "");
const post = (api, path, params, signal) =>
  api(path, { method: "POST", body: JSON.stringify(params), signal });
function save(url, name) {
  const el = document.createElement("a");
  el.download = name;
  el.href = url;
  el.click();
}
function download(record, name) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(record, null, 2)], { type: "application/json" }),
  );
  save(url, name + ".json");
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

function Molecule({ model, accession, gene, capture }) {
  const [radius, setRadius] = useState(5),
    [bg, setBg] = useState("white"),
    [labelSize, setSize] = useState(15);
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!full) return;
    const key = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        setFull(false);
      }
    };
    document.addEventListener("keydown", key, true);
    return () => document.removeEventListener("keydown", key, true);
  }, [full]);
  const mount = useRef(null),
    viewer = useRef(null);
  const [ready, setReady] = useState(false),
    [error, setError] = useState(false);
  const [close, setClose] = useState(false),
    [labels, setLabels] = useState(true);
  const [colored, setColored] = useState(model.predicted);
  const lastMode = useRef(null);
  const selected = model.selected,
    target = { chain: "A", resi: selected.renderId };
  useEffect(() => {
    let alive = true,
      observer,
      v;
    const node = mount.current;
    import("3dmol/build/3Dmol.es6-min.js")
      .then((mol) => {
        if (!alive) return;
        v = mol.createViewer(node, {
          backgroundColor: "white",
          antialias: true,
          disableFog: true,
        });
        v.addModel(model.pdb, "pdb", { keepH: false });
        if (!v.selectedAtoms({ ...target, atom: "CA" }).length)
          throw Error("Missing CA");
        v.setProjection("orthographic");
        viewer.current = v;
        observer = new ResizeObserver(() => {
          if (alive && node.clientWidth && node.clientHeight) v.resize();
        });
        observer.observe(node);
        setReady(true);
      })
      .catch(() => {
        if (alive) setError(true);
      });
    return () => {
      alive = false;
      observer?.disconnect();
      viewer.current = null;
      if (v) {
        if (node.isConnected && node.clientWidth && node.clientHeight)
          v.clear();
        const gl =
          v.getCanvas().getContext("webgl2") ||
          v.getCanvas().getContext("webgl");
        gl?.getExtension("WEBGL_lose_context")?.loseContext();
      }
      node.replaceChildren();
    };
  }, [model]);
  function draw(v, close, exporting = false) {
    const orig = v.getView();
    v.setBackgroundColor(exporting ? "white" : bg);
    v.removeAllLabels();
    v.removeAllShapes();
    for (const [a, b] of model.links || []) {
      const vec = ([x, y, z]) => ({ x, y, z });
      v.addCylinder({
        start: vec(a),
        end: vec(b),
        radius: 0.19,
        color: "#0a977b",
      });
    }
    const tone = (atom) =>
      atom.b > 90
        ? "#125cdb"
        : atom.b >= 70
          ? "#59c9ed"
          : atom.b >= 50
            ? "#f4d341"
            : "#f28735";
    v.setStyle(
      { chain: "A" },
      { cartoon: colored ? { colorfunc: tone } : { color: "#7fa1c5" } },
    );
    v.setStyle({ chain: "G" }, { stick: { radius: 0.21, color: "#0a977b" } });
    if (close) {
      v.addStyle(
        { chain: "A", within: { distance: radius, sel: target }, byres: true },
        { stick: { radius: 0.09, color: "#afbed2" } },
      );
    }
    v.setStyle(target, {
      cartoon: { color: "#db5139" },
      stick: { radius: 0.24, color: "#e64d30" },
    });
    v.addStyle(
      { ...target, atom: "CA" },
      { sphere: { radius: close ? 0.48 : 1.55, color: "#e64d30" } },
    );
    if (labels) {
      const atom = v.selectedAtoms({
        ...target,
        atom: close && model.sidechain && model.site[0] === "N" ? "ND2" : "CA",
      })[0];
      v.addLabel(model.site, {
        position: { x: atom.x, y: atom.y, z: atom.z },
        font: "Arial",
        fontSize: exporting ? labelSize * 2.4 : labelSize,
        fontColor: "#a8321f",
        backgroundColor: "white",
        backgroundOpacity: 0.94,
        borderColor: "#ed987d",
        borderThickness: 1,
        padding: 4,
        alignment: "bottomLeft",
        inFront: true,
        screenOffset: exporting ? { x: 28, y: 28 } : { x: 9, y: 10 },
      });
    }
    if (!exporting && lastMode.current === close) v.setView(orig);
    else v.zoomTo(close ? target : {});
    if ((exporting || lastMode.current !== close) && close)
      v.zoom((0.63 * 5) / radius);
    if (!exporting) lastMode.current = close;
    if (close) {
      v.setSlab(-14, 14);
    }
    v.render();
  }
  useEffect(() => {
    if (!ready || !viewer.current) return;
    try {
      draw(viewer.current, close);
    } catch {
      setError(true);
    }
  }, [ready, model, close, labels, colored, radius, bg, labelSize]);
  useEffect(() => {
    capture.current = () => {
      const v = viewer.current;
      if (!ready || error || !v) return {};
      v.render();
      return {
        image: v.pngURI(),
        view: {
          mode: close ? "Site · " + radius + " Å" : "Overview",
          labels,
          bg,
          labelSize,
          colored,
        },
      };
    };
    return () => {
      capture.current = null;
    };
  }, [ready, error, model, radius, bg, close, labels, labelSize, colored]);
  const [exportError, setExportError] = useState("");
  function figure() {
    const v = viewer.current;
    if (!v) return;
    const view = v.getView(),
      slab = v.getSlab();
    const fig = document.createElement("canvas");
    fig.width = 2400;
    fig.height = 1280;
    const ctx = fig.getContext("2d");
    setExportError("");
    try {
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, 2400, 1280);
      const text = (s, x, y, size, color = "#203752", weight = 400) => {
        ctx.fillStyle = color;
        ctx.font = weight + " " + size + "px Arial, sans-serif";
        ctx.fillText(s, x, y);
      };
      const src = model.predicted
        ? "AlphaFold DB · " + model.id
        : "PDB " + model.id;
      const label =
        (gene && accession !== gene ? gene + "  /  " : "") +
        accession +
        "   ·   " +
        model.site;
      text(label, 68, 85, 51, "#183454", 700);
      const meta =
        src +
        "   /   Chain " +
        selected.chain +
        "   /   " +
        selected.residue +
        " " +
        selected.position;
      ctx.textAlign = "right";
      text(meta, 2330, 82, 36, "#415978", 500);
      ctx.textAlign = "left";
      ctx.fillStyle = "#d2deeb";
      ctx.fillRect(68, 127, 2262, 3);
      for (const [i, local] of [false, true].entries()) {
        const left = i * 1176 + 60;
        v.setWidth(1100);
        v.setHeight(882);
        draw(v, local, true);
        ctx.drawImage(v.getCanvas(), left, 222, 1100, 882);
        // Fit the projected overview to the panel, accounting for elongated chains.
        // Re-render at the adjusted camera zoom so labels and sticks stay sharp.
        if (!local) {
          const rgba = ctx.getImageData(left, 222, 1100, 882).data;
          let dx = 1,
            dy = 1;
          for (let y = 0; y < 882; y += 2) {
            for (let x = 0; x < 1100; x += 2) {
              const k = 4 * (y * 1100 + x);
              if (Math.min(rgba[k], rgba[k + 1], rgba[k + 2]) < 230) {
                dx = Math.max(dx, Math.abs(550 - x));
                dy = Math.max(dy, Math.abs(441 - y));
              }
            }
          }
          const fit = Math.min(490 / dx, 395 / dy, 2.5);
          if (fit > 1.03) {
            v.zoom(fit);
            v.render();
            ctx.drawImage(v.getCanvas(), left, 222, 1100, 882);
          }
        }
        text(i ? "b" : "a", left + 9, 194, 47, "#182936", 700);
        text(
          i ? "Residues within " + radius + " Å" : "Chain overview",
          left + 70,
          194,
          38,
          "#203752",
          600,
        );
      }
      ctx.fillStyle = "#d2deeb";
      ctx.fillRect(68, 1126, 2262, 3);
      let x = 68;
      function legend(color, name) {
        ctx.fillStyle = color;
        ctx.fillRect(x, 1179, 31, 31);
        text(name, x + 46, 1207, 33);
        x += ctx.measureText(name).width + 108;
      }
      legend("#e64d30", model.site + " (UniProt)");
      if (!colored) legend("#7fa1c5", "Protein");
      if (model.glycan.length)
        legend("#0a977b", "Linked " + model.glycan.join(", "));
      if (colored) {
        legend("#125cdb", "pLDDT >90");
        legend("#59c9ed", "70–90");
        legend("#f4d341", "50–<70");
        legend("#f28735", "<50");
      }
      ctx.textAlign = "right";
      text(
        model.predicted
          ? "Predicted · site pLDDT " + selected.plddt.toFixed(1)
          : "Experimental · PDBe / SIFTS",
        2328,
        1207,
        32,
        "#45607e",
      );
      save(
        fig.toDataURL("image/png"),
        [accession, model.site, model.id, selected.chain, "pair"].join("-") +
          ".png",
      );
    } catch {
      setExportError("Could not export the pair. Try a single PNG.");
    } finally {
      v.resize();
      draw(v, close);
      v.setSlab(slab.near, slab.far);
      v.setView(view);
      v.render();
    }
  }
  function png() {
    const v = viewer.current;
    if (!v) return;
    v.render();
    save(
      v.pngURI(),
      [
        accession,
        model.site,
        model.id,
        selected.chain,
        close ? "detail" : "overview",
      ].join("-") + ".png",
    );
  }
  return (
    <div className={full ? "wb-view is-full" : "wb-view"}>
      <div className="sx-viewport">
        <div
          className="sx-canvas"
          ref={mount}
          role="img"
          aria-label={
            model.id + " · " + model.site + " interactive molecular structure"
          }
        />
        {!ready && !error && <span>Preparing 3D view…</span>}
        {error && (
          <span role="alert">
            3D rendering failed. Check WebGL or open the source entry below.
          </span>
        )}
        <div className="sx-corner">
          {model.predicted ? "PREDICTION" : "EXPERIMENTAL"} · {model.id}
        </div>
      </div>
      <div className="sx-row sx-tools">
        <button
          aria-pressed={!close}
          onClick={() => {
            setClose(false);
            if (!close) viewer.current?.zoomTo({}).render();
          }}
        >
          Overview
        </button>
        <button aria-pressed={close} onClick={() => setClose(true)}>
          Site · {radius} Å
        </button>
        <button aria-pressed={labels} onClick={() => setLabels(!labels)}>
          Label
        </button>
        {model.predicted && (
          <button aria-pressed={colored} onClick={() => setColored(!colored)}>
            pLDDT
          </button>
        )}
        <button onClick={() => setFull(!full)}>
          {full ? "Exit full view" : "Full view"}
        </button>
        <button disabled={!ready || error} onClick={png}>
          PNG ↓
        </button>
        <button disabled={!ready || error} onClick={figure}>
          Figure pair ↓
        </button>
      </div>
      <div className="wb-display">
        <label>
          Radius
          <select
            aria-label="Radius"
            value={radius}
            onChange={(e) => {
              lastMode.current = null;
              setRadius(+e.target.value);
              setClose(true);
            }}
          >
            {[3, 4, 5, 6, 8, 10].map((n) => (
              <option key={n} value={n}>
                {n} Å
              </option>
            ))}
          </select>
        </label>
        <label>
          Background
          <select
            aria-label="Background"
            value={bg}
            onChange={(e) => setBg(e.target.value)}
          >
            <option value="white">White</option>
            <option value="#e9f0f7">Mist</option>
            <option value="#101f32">Navy</option>
          </select>
        </label>
        <label>
          Label size
          <select
            aria-label="Label size"
            value={labelSize}
            onChange={(e) => setSize(+e.target.value)}
          >
            {[12, 15, 18, 22].map((n) => (
              <option key={n} value={n}>
                {n} px
              </option>
            ))}
          </select>
        </label>
        <button
          onClick={() => {
            const v = viewer.current;
            if (!v) return;
            v.rotate(0, "x");
            v.setView([...v.getView().slice(0, 4), 0, 0, 0, 1]);
            lastMode.current = null;
            draw(v, close);
          }}
        >
          Reset view
        </button>
      </div>
      {exportError && <p role="alert">{exportError}</p>}
      <div className="sx-caption">
        <b className="sx-site">{model.site}</b> ·{" "}
        {model.predicted ? "Model" : "Author"} chain {selected.chain} ·{" "}
        {selected.residue} {selected.position}
        {!model.sidechain && model.site[0] === "N" && " · ND2 missing"}
        {model.glycan.length > 0 && (
          <strong className="sx-glycan">
            {" "}
            · Linked {model.glycan.join(", ")}
          </strong>
        )}
        {model.predicted && (
          <b>
            {" "}
            · pLDDT {selected.plddt.toFixed(1)}{" "}
            {selected.plddt < 70 ? "(low confidence)" : ""}
          </b>
        )}
      </div>
      {colored && (
        <div className="sx-scale">
          <span> &gt;90</span>
          <span>70–90</span>
          <span>50–&lt;70</span>
          <span>&lt;50</span>
        </div>
      )}
      <small>
        Drag to rotate · Scroll to zoom ·{" "}
        {model.predicted
          ? "Predicted monomer. Glycans are not modeled."
          : "PDBe / SIFTS · Model 1, mapped chain only. Teal marks deposited N-linked sugar coordinates when identified."}{" "}
        <a
          {...ext}
          href={
            model.predicted
              ? "https://alphafold.ebi.ac.uk/entry/" + accession
              : "https://www.rcsb.org/structure/" + model.id
          }
        >
          Source ↗
        </a>
      </small>
    </div>
  );
}

function Sequence({ sequence, site, protein }) {
  if (!sequence || !site) return null;
  const n = Number(site.slice(1)),
    lo = Math.max(n - 10, 1),
    hi = Math.min(n + 10, sequence.length);
  const features = protein?.features || [];
  return (
    <div className="sx-seq">
      <div className="sx-row sx-between">
        <strong>
          {protein ? "UniProt" : "Run FASTA"} · {sequence.length} aa
        </strong>
        <small>
          {protein
            ? "Sequence v" + (protein.sequenceVersion || "—")
            : "Frozen reference"}
        </small>
      </div>
      <div
        className="sx-track"
        role="img"
        aria-label={"Position " + n + " of " + sequence.length}
      >
        {features.map((f, i) => (
          <i
            key={i}
            title={f.kind + " " + f.start + "–" + f.end + " " + f.description}
            className={
              f.kind === "Glycosylation"
                ? "sugar"
                : f.kind === "Transmembrane"
                  ? "tm"
                  : "domain"
            }
            style={{
              left: (100 * (f.start - 1)) / sequence.length + "%",
              width: (100 * (f.end - f.start + 1)) / sequence.length + "%",
            }}
          />
        ))}
        <em style={{ left: (100 * (n - 0.5)) / sequence.length + "%" }} />
      </div>
      <div className="sx-window">
        <small>{lo}</small>
        <code>
          {sequence.slice(lo - 1, n - 1)}
          <mark>{sequence[n - 1]}</mark>
          {sequence.slice(n, hi)}
        </code>
        <small>{hi}</small>
      </div>
      {protein && (
        <small className="sx-key">
          Blue · regions & domains　 Teal · glycosylation　 Gold · transmembrane
        </small>
      )}
    </div>
  );
}

function Literature({
  site,
  gene,
  api,
  ask,
  disabled,
  changed,
  rid,
  accession,
  checked,
  setChecked,
  branch,
  identify,
}) {
  const [symbol, setSymbol] = useState(gene),
    [scope, setScope] = useState(site ? "site" : "protein");
  const [query, setQuery] = useState(null),
    [result, setResult] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const fields = { gene: symbol.trim(), site, scope, run_id: rid, accession };
  const selected =
    result?.articles.filter((a) => checked.includes(a.pmid)) || [];
  async function symbolLookup() {
    const id = ++serial.current;
    setBusy(true);
    setError("");
    try {
      const info = await post(api, "/proteins/symbol", { accession, site: "" });
      if (serial.current === id) {
        identify(info);
        setSymbol(info.gene);
      }
    } catch (e) {
      if (serial.current === id) setError(e.message);
    } finally {
      if (serial.current === id) setBusy(false);
    }
  }
  const serial = useRef(0);
  useEffect(() => {
    let alive = true;
    serial.current++;
    setBusy(false);
    setResult(null);
    setQuery(null);
    changed(null);
    setChecked([]);
    setError("");
    const timer = setTimeout(() => {
      if (fields.gene)
        post(api, "/literature/preview", fields)
          .then((q) => {
            if (alive) setQuery(q);
          })
          .catch((e) => {
            if (alive) setError(e.message);
          });
    }, 180);
    return () => {
      alive = false;
      clearTimeout(timer);
      serial.current++;
    };
  }, [symbol, site, scope]);
  async function search() {
    const id = ++serial.current;
    setBusy(true);
    setResult(null);
    changed(null);
    setChecked([]);
    setError("");
    try {
      const r = await post(api, "/literature/search", fields);
      if (serial.current === id) {
        setResult(r);
        changed({ ...r, searchSymbol: fields.gene });
        setChecked([]);
      }
    } catch (e) {
      if (serial.current === id) setError(e.message);
    } finally {
      if (serial.current === id) setBusy(false);
    }
  }
  return (
    <section className="sx-pub">
      <div className="sx-row sx-between">
        <h3>Literature</h3>
        <span className="sx-tag">PubMed MCP</span>
      </div>
      <label>
        Gene symbol or accession
        <input
          aria-label="PubMed gene"
          value={symbol}
          maxLength={40}
          onChange={(e) => setSymbol(e.target.value)}
        />
      </label>
      {branch === "P2" && (
        <button
          className="sx-link"
          disabled={busy || disabled}
          onClick={symbolLookup}
        >
          Look up gene in UniProt
        </button>
      )}
      <select
        aria-label="Search scope"
        value={scope}
        onChange={(e) => setScope(e.target.value)}
      >
        {site && <option value="site">Exact residue · {site} aliases</option>}
        {branch !== "P2" && (
          <option value="glycosylation">Protein + glycosylation</option>
        )}
        <option value="function">Protein function</option>
        <option value="thermal">Protein + thermal stability</option>
        <option value="protein">Protein background</option>
      </select>
      {query && (
        <details>
          <summary>Review search terms</summary>
          <code>{query.query}</code>
        </details>
      )}
      <button
        className="sx-primary"
        disabled={!query || disabled || busy}
        onClick={search}
      >
        {busy ? "Searching PubMed…" : "Search PubMed"}
      </button>
      {query && (
        <div className="sx-row sx-between">
          <a href={query.url} {...ext}>
            Open PubMed ↗
          </a>
          {ask && (
            <button
              className="sx-link"
              onClick={() =>
                ask(
                  ["/pubmed", fields.gene, site, scope === "site" ? "" : scope]
                    .filter(Boolean)
                    .join(" "),
                )
              }
              disabled={disabled || busy}
            >
              Draft in chat →
            </button>
          )}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <small>
        {scope === "site"
          ? "Site mentions can refer to other proteins or numbering schemes. Check the article for direct evidence."
          : branch === "P2"
            ? "Protein-level search. Check that each paper studies this protein in a relevant system."
            : "Background search. Results may not discuss the selected residue."}
      </small>
      {result && (
        <>
          <h4>
            {result.total.toLocaleString()} results · {result.articles.length}{" "}
            shown
          </h4>
          {result.articles.some((a) => a.sameTitle?.length) && (
            <p className="sx-warning">
              Matching titles may represent different versions of one study.
              Compare PMIDs and DOIs.
            </p>
          )}
          {result.total === 0 && (
            <p>
              Try another gene alias or a broader scope. Empty results do not
              rule out published work.
            </p>
          )}
          {Object.keys(result.warnings).length > 0 && (
            <details>
              <summary>PubMed search notices</summary>
              <small>{Object.values(result.warnings).flat().join(" · ")}</small>
            </details>
          )}
          {result.articles.length > 0 && (
            <div className="wb-refs">
              <span>{selected.length} selected</span>
              <button
                disabled={!result.articles.some((a) => !a.retracted)}
                onClick={() =>
                  setChecked(
                    selected.length
                      ? []
                      : result.articles
                          .filter((a) => !a.retracted)
                          .map((a) => a.pmid),
                  )
                }
              >
                {selected.length ? "Clear" : "Select all"}
              </button>
              <button
                disabled={!selected.length}
                onClick={() => cite(selected, "ris")}
              >
                RIS ↓
              </button>
              <button
                disabled={!selected.length}
                onClick={() => cite(selected, "bib")}
              >
                BibTeX ↓
              </button>
            </div>
          )}
          {result.articles.map((a) => (
            <article key={a.pmid}>
              <small>
                <input
                  aria-label={"Select PMID " + a.pmid}
                  type="checkbox"
                  disabled={a.retracted}
                  checked={checked.includes(a.pmid)}
                  onChange={() =>
                    setChecked(
                      checked.includes(a.pmid)
                        ? checked.filter((x) => x !== a.pmid)
                        : [...checked, a.pmid],
                    )
                  }
                />{" "}
                {a.year} · {a.journal}
              </small>
              <a {...ext} href={a.url}>
                {a.retracted ? "RETRACTED · " : ""}
                {a.title} ↗
              </a>
              <small>
                PMID {a.pmid}{" "}
                {a.siteMention ? (
                  <b> · {site} text match</b>
                ) : site ? (
                  " · site unverified"
                ) : (
                  ""
                )}
              </small>
              {a.doi && <small>DOI {a.doi}</small>}
              {!!a.sameTitle?.length && (
                <small>Same title · PMID {a.sameTitle.join(", ")}</small>
              )}
              {a.hasAbstract && <Abstract api={api} pmid={a.pmid} />}
            </article>
          ))}
          {result.missing.length > 0 && (
            <p>Metadata unavailable for PMID {result.missing.join(", ")}</p>
          )}
        </>
      )}
    </section>
  );
}

function SiteDetail({
  api,
  candidate,
  row,
  branch,
  rid,
  ask,
  online,
  book,
  attach,
  report,
  comparisons,
  chooseContrast,
}) {
  const capture = useRef(null);
  const [checked, setChecked] = useState([]);

  const { accession, site: origin } = candidate;
  const site = origin || "";
  const [identity, identify] = useState(null);
  const [ref, setRef] = useState(null),
    [protein, setProtein] = useState(null),
    [model, setModel] = useState(null);
  const [source, setSource] = useState(""),
    [custom, setCustom] = useState(""),
    [lit, setLit] = useState(null);
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(""),
    [refError, setRefError] = useState("");
  const params = { accession, site, run_id: rid || null };
  const sequence = protein?.sequence || ref?.sequence;
  const gene = identity?.gene || protein?.gene || ref?.gene || accession;
  const isG = branch === "G2";
  const serial = useRef(0);
  useEffect(() => {
    const id = ++serial.current;
    setRef(null);
    setRefError("");
    setModel(null);
    setProtein(null);
    setLit(null);
    setError("");
    setSource("");
    setBusy("");
    if (site)
      post(api, "/sites/reference", params)
        .then((x) => {
          if (id === serial.current) setRef(x);
        })
        .catch((e) => {
          if (id === serial.current) setRefError(e.message);
        });
    return () => {
      serial.current++;
    };
  }, [site]);
  async function lookup(which, chain = "", file = null) {
    const id = ++serial.current;
    setModel(null);
    setError("");
    setBusy(which ? "Loading coordinates…" : "Checking UniProt sequence…");
    try {
      if (!which) {
        const p = await post(api, "/sites/protein", params);
        if (id !== serial.current) return;
        setProtein(p);
        setSource(p.structures[0]?.id || "AF");
      } else {
        if (file && file.size > 8000000)
          throw Error("Choose an uncompressed mmCIF under 8 MB.");
        const m = await post(api, "/sites/structure", {
          local_cif: file ? await file.text() : undefined,
          ...params,
          structure: which,
          chain,
        });
        if (id === serial.current) setModel(m);
      }
    } catch (e) {
      if (id === serial.current) setError(e.message);
    } finally {
      if (id === serial.current) setBusy("");
    }
  }
  const currentSource =
    source === "other" ? custom.trim().toUpperCase() : source;
  const listed = protein?.structures.find((s) => s.id === currentSource);
  const details = protein?.features.filter((f) => f.selected) || [];
  const providerDisabled = online === false || ref?.online === false;
  const refs = lit?.articles.filter((a) => checked.includes(a.pmid)) || [];
  const { pdb: omitted, ...mapped } = model || {};
  const entry = {
    row,
    accession,
    site,
    gene,
    structure: model ? mapped : null,
    refs,
    query: lit?.query,
    searchSymbol: lit?.searchSymbol,
    scope: lit?.scope,
    retrieved: lit?.retrieved,
  };
  const saved =
    !!row && book?.value?.pins.some((p) => entryKey(p) === entryKey(entry));
  function pin() {
    const { receipt, ...rest } = entry.structure || {};
    book.pin({
      ...entry,
      structure: entry.structure ? rest : null,
      tickets: {
        structure: receipt || "",
        literature: refs.length ? lit?.receipt || "" : "",
      },
      ...capture.current?.(),
    });
  }
  function send() {
    attach({
      selection: {
        run: rid,
        table: row.table,
        line: row.line,
        row: row.id,
        accession,
        site,
        structure: model?.receipt || "",
        literature: refs.length ? lit.receipt : "",
        pmids: refs.map((a) => a.pmid),
      },
      label: [
        row.id,
        row.label,
        accession,
        site,
        model ? model.id + " / " + model.selected.chain : null,
        lit && refs.length ? lit.searchSymbol + " · " + lit.scope : null,
      ]
        .filter(Boolean)
        .join(" · "),
      source: row.table + " · row " + row.line,
      ambiguous: row.ambiguity,
      branch,
    });
  }
  function snapshot() {
    const { pdb, ...mapped } = model || {};
    const { sequence, ...info } = protein || {};
    download(
      {
        run: rid,
        branch,
        comparison: row,
        selected: {
          accession,
          site,
          origin: isG
            ? "SG candidate"
            : rid
              ? site
                ? "reference"
                : "PQE member only"
              : "manual reference",
        },
        uniprot: protein ? info : null,
        structure: model ? { ...mapped, receipt: undefined } : null,
        literature: lit
          ? { ...lit, receipt: undefined, selectedPMIDs: checked }
          : null,
        exported: new Date().toISOString(),
      },
      [rid?.slice(0, 8) || "reference", row?.id, accession, site]
        .filter(Boolean)
        .join("-"),
    );
  }
  return (
    <div className="sx-detail">
      <header>
        <div className="sx-row sx-between">
          <div>
            <h2>
              {gene !== accession ? gene + " · " : ""}
              {accession} {site && <span className="sx-site">{site}</span>}
            </h2>
            <small>
              {protein
                ? protein.name + " · " + protein.organism
                : row
                  ? isG
                    ? "Site Group candidate"
                    : "PQE member"
                  : "Public reference · independent of run results"}
            </small>
          </div>
          <div className="wb-actions">
            {row && (
              <>
                <button disabled={!!busy || !!refError} onClick={send}>
                  Ask Agent
                </button>
                <button
                  className="sx-primary"
                  onClick={pin}
                  disabled={!!busy || !book?.value || !!refError}
                >
                  {saved ? "Update selection" : "Save selection"}
                </button>
                <button onClick={report}>
                  Report ({book?.value?.pins.length || 0})
                </button>
              </>
            )}
            <button onClick={snapshot}>Export record ↓</button>
          </div>
        </div>
        {row && book?.error && <small role="alert">{book.error}</small>}
        {row && (
          <div className="sx-row sx-facts">
            <b>{row.id}</b>
            <span>Mean ΔRm {num(row.delta)}</span>
            <span>
              {/bh|fdr/i.test(row.metric) ? (
                "BH FDR"
              ) : (
                <>
                  Nominal <i>P</i>
                </>
              )}{" "}
              {num(row.value)}
            </span>
            <strong className={row.hit ? "" : "sx-ns"}>
              {row.hit ? "Significant" : "Not significant"}
            </strong>
            <small>{row.label}</small>
          </div>
        )}
        {row?.ambiguity && (
          <p className="sx-warning">
            Ambiguous Site Group · {row.candidates.length} candidates share one
            test. Selecting a structure does not resolve localization.
          </p>
        )}
        {branch === "P2" && row.candidates.length > 1 && (
          <p className="sx-warning">
            All {row.candidates.length} PQE members share one test. Check that
            each citation concerns the selected member.
          </p>
        )}
      </header>
      <div className={"sx-split " + (branch === "P2" ? "wb-p2" : "")}>
        {branch === "P2" ? (
          <section className="sx-center">
            <h3>Protein record</h3>
            <p>
              <a
                {...ext}
                href={
                  "https://www.uniprot.org/uniprotkb/" +
                  encodeURIComponent(accession) +
                  "/entry"
                }
              >
                UniProt · {accession} ↗
              </a>
            </p>
            {identity ? (
              <>
                <h3>{identity.protein}</h3>
                <p>
                  {identity.species} · {identity.length} aa
                </p>
              </>
            ) : (
              <p>
                Use the accession directly, enter a gene symbol or look it up in
                UniProt before searching PubMed.
              </p>
            )}
            <h3>Matched comparisons</h3>
            <p>{row.id} · treatment vs Vehicle</p>
            <div className="wb-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Condition</th>
                    <th>Mean ΔRm</th>
                    <th>
                      {/bh|fdr/i.test(row.metric) ? "BH FDR" : "Nominal P"}
                    </th>
                    <th>Hit</th>
                  </tr>
                </thead>
                <tbody>
                  {comparisons
                    .filter(
                      (x) =>
                        x.id === row.id &&
                        x.candidates.some((c) => c.accession === accession),
                    )
                    .map((x) => (
                      <tr
                        key={x.table}
                        className={x.table === row.table ? "current" : ""}
                      >
                        <td>
                          <button
                            aria-pressed={x.table === row.table}
                            onClick={() => chooseContrast(x, accession)}
                          >
                            {x.label}
                          </button>
                        </td>
                        <td>{num(x.delta)}</td>
                        <td>{num(x.value)}</td>
                        <td>{x.hit ? "Yes" : "No"}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
            <small>
              Select a condition to switch contrasts. The report and Agent use
              the highlighted row. Literature selections stay with this protein.
            </small>
            <details>
              <summary>Source table</summary>
              {row.table} · row {row.line}
            </details>
          </section>
        ) : (
          <section className="sx-center">
            {refError && <p role="alert">{refError}</p>}
            <Sequence sequence={sequence} site={site} protein={protein} />
            {!protein && (
              <div className="sx-empty">
                <h3>Sequence & structure</h3>
                <p>
                  {site
                    ? "Check the sequence against UniProt, then select an experimental PDB entry or an AlphaFold DB prediction."
                    : "Enter a residue above to view its structure. You can already search the protein literature."}
                </p>
                {site && (
                  <button
                    disabled={!ref || !!busy || providerDisabled}
                    className="sx-primary"
                    onClick={() => lookup("")}
                  >
                    Load UniProt & structure list
                  </button>
                )}
                <small>
                  Only public identifiers and search terms are sent to the
                  selected services. FASTA and result tables stay local.
                </small>
              </div>
            )}
            {providerDisabled && (
              <p role="alert">Online lookups disabled in server settings.</p>
            )}
            {protein && (
              <>
                <div className="sx-row sx-controls">
                  <select
                    aria-label="Structure source"
                    value={source}
                    disabled={!!busy}
                    onChange={(e) => {
                      setSource(e.target.value);
                      setModel(null);
                      setError("");
                    }}
                  >
                    <option value="AF">AlphaFold DB · prediction</option>
                    <optgroup
                      label={
                        "PDB · " +
                        protein.structures.length +
                        " candidate entries"
                      }
                    >
                      {protein.structures.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.id} · {s.method} {s.resolution.replace(" A", " Å")}
                          {s.referenced ? " · UniProt site ref" : ""}
                        </option>
                      ))}
                    </optgroup>
                    <option value="other">Enter PDB ID…</option>
                  </select>
                  {source === "other" && (
                    <input
                      aria-label="PDB ID"
                      maxLength={12}
                      value={custom}
                      placeholder="1IVO"
                      disabled={!!busy}
                      onChange={(e) => {
                        setCustom(e.target.value);
                        setModel(null);
                        setError("");
                      }}
                    />
                  )}
                  <button
                    className="sx-primary"
                    disabled={!!busy || !currentSource}
                    onClick={() => lookup(currentSource)}
                  >
                    View 3D
                  </button>
                  {model && model.chains.length > 1 && (
                    <select
                      aria-label="Mapped chain"
                      value={model.selected.key}
                      onChange={(e) => lookup(currentSource, e.target.value)}
                    >
                      {model.chains.map((c) => (
                        <option key={c.key} value={c.key}>
                          Chain {c.chain} · {c.residue} {c.position}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
                {source === "AF" && (
                  <details className="sx-import">
                    <summary>Use a downloaded AlphaFold DB model</summary>
                    <small>
                      Choose the uncompressed .cif for {accession} (up to 8 MB).
                      The local server checks it against the UniProt sequence.
                      The file is not saved.
                    </small>
                    <input
                      type="file"
                      aria-label="AlphaFold DB mmCIF"
                      accept=".cif,.mmcif"
                      disabled={!!busy}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) lookup("AF", "", f);
                        e.target.value = "";
                      }}
                    />
                    <a
                      {...ext}
                      href={"https://alphafold.ebi.ac.uk/entry/" + accession}
                    >
                      AlphaFold DB ↗
                    </a>
                  </details>
                )}
                {listed && !model && (
                  <small>
                    Reported range {listed.coverage}. Mapping is verified
                    against deposited coordinates on load.
                  </small>
                )}
                {model && (
                  <Molecule
                    key={model.id + model.selected.key}
                    gene={gene}
                    model={model}
                    capture={capture}
                    accession={accession}
                  />
                )}
              </>
            )}
            {busy && <p role="status">{busy}</p>}
            {error && <p role="alert">{error}</p>}
            {protein && (
              <div className="sx-annotations">
                <div className="sx-row sx-between">
                  <h3>UniProt annotations · {site}</h3>
                  <a
                    {...ext}
                    href={
                      "https://www.uniprot.org/uniprotkb/" +
                      accession +
                      "/entry"
                    }
                  >
                    UniProt ↗
                  </a>
                </div>
                {!details.length && (
                  <p>No overlapping features of the supported types.</p>
                )}
                {details.map((f, i) => (
                  <div key={i}>
                    <b>{f.kind}</b> {f.start}
                    {f.end !== f.start ? "–" + f.end : ""} · {f.description}
                    {f.pmids.length > 0 && (
                      <div>
                        {f.pmids.map((p) => (
                          <a
                            key={p}
                            {...ext}
                            href={"https://pubmed.ncbi.nlm.nih.gov/" + p + "/"}
                          >
                            PMID {p} ↗{" "}
                          </a>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
            {row && (
              <details>
                <summary>Frozen result source</summary>
                <code>
                  {row.table} · row {row.line}
                </code>
                <p>
                  Statistics belong to {row.id}.{" "}
                  {candidate.motif && "Motif " + candidate.motif}
                </p>
              </details>
            )}
          </section>
        )}
        <Literature
          identify={identify}
          key={accession + "-" + site + (branch === "P2" ? "" : gene)}
          site={site}
          gene={gene}
          api={api}
          ask={ask}
          disabled={providerDisabled}
          changed={setLit}
          {...{ rid, accession, checked, setChecked, branch }}
        />
      </div>
    </div>
  );
}

export function SiteExplorer({
  api,
  rid,
  initial,
  ask,
  book,
  attach,
  report,
  restore,
  query,
  scope,
}) {
  const [data, setData] = useState(null),
    [error, setError] = useState(""),
    [q, setQ] = useState(query || ""),
    [filter, setFilter] = useState(scope || "all");
  const [key, setKey] = useState(initial || ""),
    [member, setMember] = useState(0);
  const [acc, setAcc] = useState("P00533"),
    [site, setSite] = useState("N361"),
    [manual, setManual] = useState({ accession: acc, site });
  const [page, setPage] = useState(0);
  useEffect(() => {
    if (!rid) return;
    const ctrl = new AbortController();
    api("/runs/" + rid + "/site-index", { signal: ctrl.signal })
      .then((d) => {
        setData(d);
        if (initial) {
          const idx = d.rows.findIndex((x) => keyOf(x) === initial);
          if (idx >= 0) {
            setPage(Math.floor(idx / 40));
            if (restore)
              setMember(
                Math.max(
                  0,
                  d.rows[idx].candidates.findIndex(
                    (c) =>
                      c.accession === restore.accession &&
                      (!c.site || c.site === restore.site),
                  ),
                ),
              );
          }
        }
      })
      .catch((e) => {
        if (!ctrl.signal.aborted) setError(e.message);
      });
    return () => ctrl.abort();
  }, [rid]);
  const rows = useMemo(
    () =>
      data?.rows.filter(
        (r) =>
          (filter === "all" || (filter === "hits" ? r.hit : r.ambiguity)) &&
          [
            r.id,
            r.label,
            ...r.candidates.map((c) => nameOf(c) + " " + (c.gene || "")),
          ]
            .join(" ")
            .toLowerCase()
            .includes(q.trim().toLowerCase()),
      ) || [],
    [data, q, filter],
  );
  const row = rows.find((r) => keyOf(r) === key) || rows[0];
  const column = useRef(null);
  useEffect(() => {
    if (column.current) column.current.scrollTop = 0;
  }, [row, member]);
  useEffect(() => {
    if (data && initial)
      document
        .querySelector(".sx-results [aria-pressed=true]")
        ?.scrollIntoView({ block: "nearest" });
  }, [data]);
  const preferred = (r) =>
    Math.max(
      0,
      r?.candidates.findIndex((c) =>
        (nameOf(c) + " " + (c.gene || ""))
          .toLowerCase()
          .includes(q.trim().toLowerCase()),
      ) || 0,
    );
  const activeMember = member < 0 ? preferred(row) : member;
  const candidate = rid ? row?.candidates[activeMember] : manual;
  const reset = () => {
    setKey("");
    setMember(-1);
    setPage(0);
  };
  if (rid && !data)
    return (
      <div className="sx">
        <p style={{ padding: 22, gridColumn: "1/-1" }} role="status">
          {error || "Reading the selected run…"}
        </p>
      </div>
    );
  return (
    <div className="sx">
      <div className="sx-list">
        {rid ? (
          <>
            <h3>
              {data.branch === "G2" ? "Site Groups" : "Protein comparisons"}
            </h3>
            <small>
              Run {rid.slice(0, 8)} · {rows.length.toLocaleString()}{" "}
              {rows.length === 1 ? "row" : "rows"}
            </small>
            <input
              aria-label="Find protein or site"
              placeholder={
                data.branch === "G2"
                  ? "Gene, accession, SG or site"
                  : "Accession, contrast or PQE"
              }
              value={q}
              onChange={(e) => {
                const term = e.target.value.toLowerCase();
                setQ(e.target.value);
                setPage(0);
                if (
                  row &&
                  [
                    row.id,
                    row.label,
                    candidate ? nameOf(candidate) : "",
                    candidate?.gene || "",
                  ].some((x) => String(x).toLowerCase().includes(term))
                ) {
                  setKey(keyOf(row));
                  setMember(activeMember);
                } else reset();
              }}
            />
            <select
              aria-label="Filter results"
              value={filter}
              onChange={(e) => {
                setFilter(e.target.value);
                reset();
              }}
            >
              <option value="all">All tested · hits first</option>
              <option value="hits">Significant only</option>
              {data.branch === "G2" && (
                <option value="ambiguous">Ambiguous only</option>
              )}
            </select>
            <div className="sx-results" key={page + ":" + filter + ":" + q}>
              {rows.slice(page * 40, (page + 1) * 40).map((r) => (
                <button
                  key={keyOf(r)}
                  aria-pressed={row === r}
                  onClick={() => {
                    setKey(keyOf(r));
                    setMember(-1);
                  }}
                >
                  <strong>
                    {r.candidates[preferred(r)] &&
                      nameOf(r.candidates[preferred(r)])}
                    {r.candidates.length > 1
                      ? " +" + (r.candidates.length - 1)
                      : ""}
                  </strong>
                  <small>
                    {r.candidates[preferred(r)]?.gene
                      ? r.candidates[preferred(r)].gene + " · "
                      : ""}
                    {r.id} {r.hit ? " · Hit" : ""}{" "}
                    {data.branch === "P2" ? "· " + r.label : ""}
                  </small>
                </button>
              ))}
            </div>
            {rows.length > 40 && (
              <div className="sx-row sx-between">
                <button
                  disabled={!page}
                  onClick={() => {
                    setPage(page - 1);
                    setMember(-1);
                    setKey(keyOf(rows[(page - 1) * 40]));
                  }}
                >
                  Prev
                </button>
                <small>
                  {page + 1} / {Math.ceil(rows.length / 40)}
                </small>
                <button
                  disabled={(page + 1) * 40 >= rows.length}
                  onClick={() => {
                    setPage(page + 1);
                    setMember(-1);
                    setKey(keyOf(rows[(page + 1) * 40]));
                  }}
                >
                  Next
                </button>
              </div>
            )}
          </>
        ) : (
          <>
            <h3>Reference lookup</h3>
            <p>
              Try EGFR N361 in PDB 1IVO, or enter another protein and residue.
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setManual({
                  accession: acc.trim().toUpperCase(),
                  site: site.trim().toUpperCase(),
                });
              }}
            >
              <label>
                UniProt accession
                <input
                  required
                  value={acc}
                  maxLength={18}
                  onChange={(e) => setAcc(e.target.value)}
                />
              </label>
              <label>
                Residue
                <input
                  required
                  value={site}
                  maxLength={7}
                  onChange={(e) => setSite(e.target.value)}
                />
              </label>
              <button>Set reference</button>
            </form>
            <p>
              Use precursor sequence numbering from UniProt. This lookup is
              independent of all run results.
            </p>
          </>
        )}
      </div>
      <div className="sx-body" ref={column}>
        {row?.candidates.length > 1 && (
          <label className="sx-choose">
            {data.branch === "G2" ? "Candidate" : "PQE member"}{" "}
            <select
              aria-label="Candidate accession"
              value={activeMember}
              onChange={(e) => setMember(+e.target.value)}
            >
              {row.candidates.map((c, i) => (
                <option key={i} value={i}>
                  {nameOf(c)} {c.motif}
                </option>
              ))}
            </select>
          </label>
        )}
        {candidate ? (
          <SiteDetail
            key={
              (data?.branch === "P2" ? row.id : keyOf(row)) +
              "|" +
              nameOf(candidate)
            }
            chooseContrast={(r, acc) => {
              let idx = rows.indexOf(r);
              if (idx < 0) {
                setFilter("all");
                setQ(r.id);
                idx = data.rows
                  .filter((x) =>
                    [x.id, x.label, ...x.candidates.map((c) => nameOf(c))]
                      .join(" ")
                      .toLowerCase()
                      .includes(r.id.toLowerCase()),
                  )
                  .indexOf(r);
              }
              setPage(Math.floor(Math.max(0, idx) / 40));
              setKey(keyOf(r));
              setMember(r.candidates.findIndex((c) => c.accession === acc));
            }}
            {...{ api, rid, row, candidate, ask, book, attach, report }}
            comparisons={data?.rows}
            branch={data?.branch}
            online={data?.online}
          />
        ) : (
          <p>
            {rows.length
              ? "No accession for this row."
              : "No matching results. Try another filter."}
          </p>
        )}
      </div>
    </div>
  );
}
