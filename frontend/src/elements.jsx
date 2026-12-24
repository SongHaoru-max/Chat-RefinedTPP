import React, { useState, useEffect } from "react";
function Inline({ text }) {
  return text
    .split(/(\*\*.*?\*\*|`[^`]+`)/g)
    .map((t, j) =>
      t.startsWith("**") ? (
        <strong key={j}>{t.slice(2, -2)}</strong>
      ) : t.startsWith("`") ? (
        <code key={j}>{t.slice(1, -1)}</code>
      ) : (
        t
      ),
    );
}
export function RichText({ text }) {
  const lines = text.split("\n"),
    blocks = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith("```")) {
      let code = [];
      while (++i < lines.length && !lines[i].startsWith("```"))
        code.push(lines[i]);
      blocks.push(
        <pre key={i}>
          <code>{code.join("\n")}</code>
        </pre>,
      );
      continue;
    }
    if (
      line.includes("|") &&
      i + 1 < lines.length &&
      /^\s*\|?\s*:?-{3}/.test(lines[i + 1])
    ) {
      const split = (t) =>
          t
            .trim()
            .replace(/^\|/, "")
            .replace(/\|$/, "")
            .split("|")
            .map((v) => v.trim()),
        head = split(line),
        rows = [];
      i += 2;
      while (i < lines.length && lines[i].includes("|"))
        rows.push(split(lines[i++]));
      i--;
      blocks.push(
        <div className="message-table" key={i}>
          <table>
            <thead>
              <tr>
                {head.map((v, j) => (
                  <th key={j}>
                    <Inline text={v} />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, j) => (
                <tr key={j}>
                  {r.map((v, k) => (
                    <td key={k}>
                      <Inline text={v} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    if (/^#{1,4} /.test(line)) {
      blocks.push(
        <h4 key={i}>
          <Inline text={line.replace(/^#+ /, "")} />
        </h4>,
      );
      continue;
    }
    blocks.push(
      <div key={i} className={/^[-*] /.test(line) ? "markdown-item" : ""}>
        <Inline text={line.replace(/^[-*] /, "• ")} />
        {!line && <br />}
      </div>,
    );
  }
  return <div className="rich-text">{blocks}</div>;
}
export function TableViewer({ load, title, download, inspect }) {
  const [data, setData] = useState(null),
    [q, setQ] = useState(""),
    [offset, setOffset] = useState(0),
    [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    setData(null);
    load(q, offset)
      .then((d) => {
        if (alive) {
          setData(d);
          setError("");
        }
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [load, q, offset]);
  return (
    <div className="table-view">
      <div className="table-toolbar">
        <strong>{title}</strong>
        {download && <a href={download}>Download CSV ↓</a>}
      </div>
      {download && (
        <input
          aria-label="Search result rows"
          placeholder="Search all rows…"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOffset(0);
          }}
        />
      )}
      {error ? (
        <p role="alert">{error}</p>
      ) : data ? (
        <>
          <p>
            {data.total !== undefined
              ? `${data.total} matching rows · ${data.total ? offset + 1 : 0}–${Math.min(offset + 50, data.total)}`
              : data.note}
          </p>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  {inspect && <th>Explore</th>}
                  {data.columns.map((v, i) => (
                    <th key={i}>{v}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row, i) => (
                  <tr key={i}>
                    {inspect && (
                      <td>
                        <button
                          className="sx-jump"
                          onClick={() => inspect(row[0])}
                        >
                          Inspect ↗
                        </button>
                      </td>
                    )}
                    {row.map((v, j) => (
                      <td key={j}>{v}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {data.total !== undefined && (
            <div className="table-pagination">
              <button
                disabled={!offset}
                onClick={() => setOffset(Math.max(0, offset - 50))}
              >
                ← Previous
              </button>
              <button
                disabled={offset + 50 >= data.total}
                onClick={() => setOffset(offset + 50)}
              >
                Next →
              </button>
            </div>
          )}
        </>
      ) : (
        <p>Loading table…</p>
      )}
    </div>
  );
}
export function Journey({ branch, files, tab, setTab, run, review }) {
  const required = branch === "G2" ? 3 : 1,
    complete = Object.keys(files).length >= required;
  return (
    <section className="journey">
      <div>
        <span className="eyebrow">YOUR NEXT STEP</span>
        <strong>
          {run?.analysis_status === "succeeded"
            ? "Review the results"
            : complete
              ? "Review your sample mapping"
              : "Bring your data into focus"}
        </strong>
        <p>
          {run?.analysis_status === "succeeded"
            ? branch === "P2"
              ? "Compare treatments, search protein literature or assemble a custom report."
              : "Inspect site groups, review structures or assemble a custom report."
            : complete
              ? "Check condition names and fixed replicate pairs before running."
              : "Upload your reporter tables, or start with the synthetic example."}
        </p>
      </div>
      <div className="journey-steps">
        {[
          ["inputs", "01", "Upload"],
          ["parameters", "02", "Configure"],
          ["review", "03", "Review"],
          ["results", "04", "Explore"],
        ].map(([key, n, t]) => (
          <button
            key={key}
            className={tab === key ? "current" : ""}
            onClick={() => (key === "review" ? review() : setTab(key))}
          >
            <span>{n}</span>
            {t}
            {key === "inputs" && complete ? " ✓" : ""}
          </button>
        ))}
      </div>
    </section>
  );
}
export function Education({ branch }) {
  const g2 = branch === "G2";
  return (
    <div className="education">
      <p className="eyebrow">METHOD IN CONTEXT</p>
      <details>
        <summary>Agent, analysis &amp; reports</summary>
        <p>
          Describe the experiment first. LangGraph collects explicit design
          facts, checks missing information and recommends P2/G2; choose the
          branch and confirm before execution. Edit Experimental design to
          correct conflicts.
        </p>
        <p>
          The website now calls native stage functions through the same API
          available to the CLI. Structured events record observed stages; the
          paired limma scripts serve as interactive references. The analytical
          pipeline sets the test.
        </p>
        <p>
          Run review freezes the exact design, saved parameters and input
          hashes. Changed inputs invalidate the ten-minute review ticket.
          Completed analyses produce factual HTML, Markdown and JSON evidence
          reports without a model; optional model interpretation is separate and
          must be checked.
        </p>
        <p>
          Reports now run in a separate background queue with cancellation,
          timeout and retry. Automatic model interpretation is off by default;
          enable it explicitly in Report preferences before reviewing a new run.
          Source links open evidence previews. The table summary tool scans the
          complete table and states whether counts describe the whole table or a
          query subset. CV eligibility, effect direction and final significance
          are separate properties; model interpretations still require review.
        </p>
        <p>
          Confirmed design facts and selected user decisions are retained
          between turns. Model tool history is scoped to the selected run. Saved
          report snapshots can be browsed independently; previously overwritten
          reports cannot be recovered. Scientific analysis does not resume from
          arbitrary intermediate stages. The supported branches are P2 and G2.
        </p>
      </details>
      <details>
        <summary>
          {g2
            ? "Site evidence and literature"
            : "Protein comparisons and literature"}
        </summary>
        <p>
          {g2
            ? "Explore sites opens a Site Group. Choose a candidate, check its UniProt sequence and inspect a mapped PDB chain or an AlphaFold DB prediction. A structure cannot resolve a shared statistical test."
            : "Explore proteins opens a PQE and treatment contrast. Select a condition to compare the same protein with Vehicle. A PQE can contain several proteins. Search PubMed for the selected protein without assigning an effect to a residue."}
        </p>
        <p>
          Review the search terms and tick the papers to keep. Use Save
          selection to add an entry to Custom report. Ask Agent prepares a
          one-turn attachment. Check the row, accession and PMIDs before
          sending. The model option starts off.
        </p>
        <p>
          Custom report saves to the selected run. Select figures, edit notes
          and reorder sections. Export HTML for offline reading or use Print /
          PDF. The original evidence report remains available separately.
        </p>
      </details>
      <h3>
        {g2
          ? "From peptide evidence to Site Groups"
          : "From reporter channels to ΔRm"}
      </h3>
      <details open>
        <summary>Inputs & sample mapping</summary>
        <p>
          {g2
            ? "Upload protein reporter CSV, enriched peptide reporter CSV and matching UniProt FASTA. Map protein and peptide Sample IDs separately. Name exactly one protein sample control, then select the enriched peptide group. Protein Group numbers do not identify the same entity across files."
            : "Upload the protein reporter CSV with Protein Group, Accession and explicit Sample N / TMT126–131 raw intensities. Map each sample to its real condition and select Vehicle; at least one treatment is required. Upload order does not establish biological identity."}
        </p>
        <p>
          Each Sample requires six channels. BR1 = 129/126; BR2 = 130/127; BR3 =
          131/128. These are fixed in the original scripts. Do not reverse the
          ratio because channel pairs are written in ascending order.
        </p>
        <p>
          Validate inputs & mapping checks uploaded intensities and saved
          settings. Missing, nonnumeric, nonfinite and nonpositive values are
          reported; pipeline QC decides retention. Preflight raw rows are not
          PQE or Site Group counts.
        </p>
      </details>
      <details>
        <summary>Parameters & defaults</summary>
        <p>
          Raw-Rm CV threshold: 0.4 means 40%, not 0.4%. Minimum unique peptides:
          1, applied to source protein rows using the original eligibility rule.
          BH correction defaults to on; off uses raw p values and is a valid
          option. The effect threshold remains fixed at 0.10.
        </p>
        <p>
          New runs require Rscript and Bioconductor limma. Run check_environment
          after setup. Set RSCRIPT in the local .env file if Rscript is outside
          PATH. The analysis stops if limma is unavailable.
        </p>
        {g2 && (
          <p>
            Motif window length defaults to 9 and must be odd. It controls
            sequence context export. N(+0.98) evidence must map to FASTA and
            satisfy N-X-S/T. A Site Group is an exact candidate-site set and may
            represent multiple sites or unresolved candidates; it is one
            quantitative/statistical unit, not automatically one independent
            glycosite.
          </p>
        )}
      </details>
      <details>
        <summary>Normalization, CV & statistical route</summary>
        <p>
          {g2
            ? "Unique complete control PQEs define replicate median correction factors. Site Group and matched PQE Rm receive the same replicate factor. ΔRm is normalized Site Group Rm minus its matched PQE Rm. Both raw-Rm CVs must pass QC."
            : "Vehicle medians define the common reference; condition/replicate factors align raw Rm to this reference. ΔRm is adjusted treatment Rm minus adjusted Vehicle Rm within each BR. Global raw-Rm CV QC defines the tested PQE population."}
        </p>
        <p>
          {g2
            ? "Paired limma uses normalized Rm and a fixed biological-replicate block. The right-tailed moderated test asks whether the Site Group exceeds its matched PQE. Optional BH correction covers all jointly CV-qualified Site Groups."
            : "Joint paired limma uses adjusted Rm across all conditions and a fixed biological-replicate block. Each treatment minus Vehicle contrast uses a two-sided moderated test. Optional BH correction covers the tested PQEs separately in each contrast."}
        </p>
        <p>
          Direction and effect filters follow testing. The distribution plots
          and normality summaries are descriptive QC. Historical results keep
          the method recorded for each run.
        </p>
      </details>
      <details>
        <summary>Hits, figures & result interpretation</summary>
        <p>
          {g2
            ? "Hits require all three replicate ΔRm values > 0, mean ΔRm > 0.10 and selected p/FDR < 0.05. The Top plot first filters final hits, then sorts mean ΔRm descending and draws up to 25 Site Groups. Its y axis is normalized Rm. Fewer hits means fewer panels; zero hits means no Top plot."
            : "Hits require same-sign replicate ΔRm, |mean ΔRm| > 0.10 and selected p/FDR < 0.05. Positive and negative effects are distinguished. Complete quantification, CV-passed PQEs and significant PQEs are different populations."}
        </p>
        <p>
          New publication figures render automatically after successful
          analysis. Original script figures are available separately. Redraw
          figures reads frozen outputs and does not rerun inference. No
          additional replicate-correlation plots or aesthetic outlier exclusions
          are applied.
        </p>
        <p>
          No hits is a valid completed result. Inspect QC and the tested
          population before interpreting biological meaning. The execution
          report records methods and counts; it does not establish mechanism or
          causality.
        </p>
      </details>
      <details>
        <summary>Conversation, history & troubleshooting</summary>
        <p>
          The Agent reads saved settings and the selected run. Apply proposal
          updates the browser draft; Save configuration makes it available to
          the Agent. Each run freezes its own inputs and settings. Choose Run
          history before asking about old results; table excerpts are limited to
          20 rows and 40 columns for the model.
        </p>
        <p>
          Compare two runs checks frozen inputs, parameters, statistical routes
          and QC counts within the same task. Compatible inputs and analysis
          provenance also allow exported hit intersections, exclusive hit sets
          and effect-direction reversals. PQEs and Site Groups are the matching
          units, not automatically unique proteins or sites. Incompatible inputs
          are flagged; table-set differences do not establish why an entry was
          filtered out.
        </p>
        <p>
          Analysis, figure rendering and report building have separate failure
          states. A failed redraw can be retried without recalculating
          statistics. A server restart marks unfinished work interrupted; start
          a new analysis or retry the derived output. Model errors do not
          prevent local analysis.
        </p>
      </details>
      <a href="/api/resources/user-guide">User guide ↓</a>
      <a href="/api/resources/developer-guide">Developer guide ↓</a>
      <a href="/api/resources/api-setup">API setup ↓</a>
    </div>
  );
}
