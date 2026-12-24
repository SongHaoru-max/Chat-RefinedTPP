import React, { useState, useEffect } from "react";
import { Metrics } from "./notebook.jsx";
export function ResultSummary({ run, api, branch, open, book, report }) {
  const [rows, setRows] = useState(null),
    [filter, setFilter] = useState(""),
    [error, setError] = useState(""),
    [mode, setMode] = useState("hits");
  useEffect(() => {
    const controller = new AbortController();
    api("/runs/" + run.id + "/site-index", { signal: controller.signal })
      .then((x) => {
        setRows(x.rows);
        if (!x.rows.some((r) => r.hit)) setMode("all");
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [run.id]);
  const g = branch === "G2";
  const items = (rows || []).filter(
    (r) =>
      (mode === "all" || r.hit) &&
      (!filter ||
        [
          r.id,
          r.label,
          ...r.candidates.map((c) =>
            [c.gene, c.accession, c.site, c.accession + ":" + c.site].join(" "),
          ),
        ]
          .join(" ")
          .toLowerCase()
          .includes(filter.toLowerCase().trim())),
  );
  return (
    <section className="wb-summary">
      <Metrics run={run} branch={branch} />
      <div className="wb-toolrow">
        <h3>{g ? "Site groups" : "Protein contrasts"}</h3>
        <button onClick={report}>
          Custom report
          {book?.value?.pins.length ? " · " + book.value.pins.length : ""}
        </button>
        <button className="wb-primary" onClick={() => open({ rid: run.id })}>
          Explore {g ? "sites" : "proteins"} →
        </button>
      </div>
      {book.error && <div role="alert">{book.error}</div>}
      <div className="wb-filters">
        <input
          placeholder={
            g
              ? "Search gene, accession, SG or site"
              : "Search accession, PQE or condition"
          }
          aria-label="Filter comparison table"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
        <select
          aria-label="Result scope"
          value={mode}
          onChange={(e) => setMode(e.target.value)}
        >
          <option value="hits">Significant</option>
          <option value="all">All tested</option>
        </select>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : !rows ? (
        <p>Reading result table…</p>
      ) : (
        <>
          <div className="wb-scroll">
            <table>
              <thead>
                <tr>
                  <th>{g ? "Site group" : "PQE"}</th>
                  <th>{g ? "Protein / site" : "Accession"}</th>
                  <th>{g ? "Reference" : "Condition"}</th>
                  <th>Mean ΔRm</th>
                  <th>
                    {items.some((r) => /bh|fdr/i.test(r.metric))
                      ? "FDR"
                      : "Nominal P"}
                  </th>
                  <th>Hit</th>
                </tr>
              </thead>
              <tbody>
                {items.slice(0, 6).map((r) => {
                  const c = r.candidates[0];
                  return (
                    <tr
                      key={r.table + r.line}
                      onClick={() =>
                        open({ rid: run.id, initial: r.table + "|" + r.id })
                      }
                    >
                      <td>
                        <button>{r.id}</button>
                      </td>
                      <td>
                        {c?.gene || c?.accession}
                        {c?.site ? " · " + c.site : ""}
                        {r.candidates.length > 1
                          ? " +" + (r.candidates.length - 1)
                          : ""}
                      </td>
                      <td>{r.label || "—"}</td>
                      <td className={+r.delta > 0 ? "positive" : "negative"}>
                        {r.delta && Number.isFinite(+r.delta)
                          ? (+r.delta > 0 ? "+" : "") + (+r.delta).toFixed(3)
                          : "—"}
                      </td>
                      <td>
                        {r.value && Number.isFinite(+r.value)
                          ? (+r.value).toPrecision(3)
                          : "—"}
                      </td>
                      <td>{r.hit ? "Yes" : "No"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="wb-foot">
            <span>
              {items.length
                ? `Showing ${Math.min(6, items.length)} of ${items.length.toLocaleString("en-US")}`
                : "No matches"}{" "}
              · {g ? "One test per group" : "One test per PQE and condition"}
            </span>
            <button
              onClick={() =>
                open({ rid: run.id, query: filter, scope: mode, fresh: true })
              }
            >
              View all matches →
            </button>
          </div>
        </>
      )}
    </section>
  );
}
