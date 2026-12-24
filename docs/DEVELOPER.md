# Chat-RefinedTPP v1.0.0 developer notes

## Statistical implementation

Rscript and Bioconductor limma are external requirements. Configure an absolute RSCRIPT path in the process environment or platform .env before setup. IDE scripts read the process environment. Run tools/check_environment.py to test a moderated fit. The scientific worker checks this dependency before processing data. No statistical fallback is used.

P2 fits one joint design with condition and fixed biological-replicate effects, then tests each treatment minus Vehicle contrast with two-sided moderated t tests. G2 uses the final reporter pairing and one six-value row per jointly CV-qualified Site Group. It fits normalized Rm with group and fixed replicate effects and uses the upper tail of the signed moderated t for SG minus matched PQE. BH precedes effect and direction filtering and applies within each contrast. Population normality is diagnostic. The model service cannot select a statistical route.

The run manifest records reference and native hashes. Runtime versions appear in metadata/limma_runtime.json and the report. Historical report regeneration follows frozen statistical metadata. New runs omit bin_size. Tests in tests/test_limma.py check signed tails, block invariance, invalid input, evidence and legacy reporting. See docs/VERIFICATION_LIMMA.json.


User-installed Python ≥3.12 / FastAPI / SQLite / React + Vite. assistant-ui and thinking-orbs remain the installed official components. No cloud service or LangSmith subscription is required. LangGraph runs locally; no tracing/export is enabled by this release.

## Native scientific API

`pipelines.api.run(config, inputs, output_dir, event_sink=None, *, branch='P2'|'G2') -> PipelineResult`

`inputs` maps protein/peptide/fasta to explicit paths. The output directory is explicit and need not be next to inputs. The native core has no input(), os.chdir(), runtime runpy or executable AST prefix. The interactive limma scripts are under pipelines/original with their original independent terminal entry. backend/contracts loads native scientific helpers for header validation.

pipelines/native/p2 has six stage functions; g2 has ten. Each receives a per-run state object and explicit config/input/output arguments. Mutable run state is not module-global. Scientific helper functions are in science.py; extracted named QC plotting helpers are in plotting.py; publication restyling is backend/figures.py. Some legacy inline QC plotting remains within its scientific stage to preserve statement order. This is a stage-level refactor, not a claim that every dataframe transformation is independently resumable.

The development-only tools/extract_native.py records a reviewed AST-to-source extraction from the reference: it writes ordinary importable Python files. It is not used during execution. No runtime monkeypatch of builtins.input remains. Scientific formulas and statement order were retained and checked numerically against reference outputs. Reference files must not be edited for UI work. Future science changes require an explicit scientific revision and parity review; do not rerun extraction casually after manual native edits.

G2 accepts UTF-8 FASTA files with or without a byte order mark. Preflight reports raw completeness for all samples and checks the selected protein control and enriched group. Peptide completeness is evaluated after Site Group aggregation. If more than three protein samples need an overlap plot and UpSetPlot is unavailable, the native pipeline warns and continues. The extractor reproduces both native G2 changes. The original scripts and statistical formulas are unchanged.

PipelineResult records branch, output directory, metadata location, artifacts, observed events and reference hash. PipelineFailure identifies the scientific stage and original exception type. event_sink receives stage_started, stage_completed, warning, stage_failed and pipeline_completed records. backend/runner.py runs native analysis in an isolated subprocess and writes events.jsonl. One scientific process per analysis remains intentional: Matplotlib and numerical libraries are not advertised as thread-safe concurrent calls inside one interpreter.

CLI example:

    python -m pipelines.cli --branch P2 --config config.json --protein data.csv --output results

Use examples/configs.json's P2 object as config.json (the file contains separate branch objects). G2 additionally needs --peptide and --fasta. The CLI and website use the same native API; a packaged Agent Skill is not shipped yet.

## LangGraph and tools

backend/agent.py compiles a real StateGraph: plan -> collect_design -> inspect_evidence -> reply. Turn graphs are bounded at eight supersteps. They collect explicit facts, assess P2/G2 compatibility, inspect scoped evidence and delegate to a bounded provider tool loop or local rules. Graph trace is an action record, not private model reasoning. No node can start a scientific run. Explicit report requests can enqueue derived report jobs for the selected completed run.

POST /api/intake/inspect supports pre-task CSV/FASTA header inspection, discards the temporary upload, and stores only a bounded type observation in the user-owned design notes. Candidate branches are suggestions, not proof of experimental identity.

Agent facts and last completed trace are persisted in experiment_states, scoped to an authenticated task or authenticated pre-task intake. This is application-level persistence between turns; it is not arbitrary in-flight LangGraph checkpoint recovery. A failed model turn retains collected facts and marks reply_failed. Pre-task model failures provide marked local guidance; task chat errors remain visible and manual operation remains available.

Provider tools: get_analysis_context, get_experiment_design, propose_configuration, validate_current_inputs, request_analysis_run, read_result_table, read_run_evidence, request_figure_redraw, summarize_result_table, propose_experiment_design, request_report_generation. Only proposals and review cards can request configuration/execution actions; parameters require Apply, Save and explicit run review. Redraw queues derived figures for the selected successful run only, without changing statistical tables. Table excerpts remain bounded to20rows/40columns/250characters per cell. All lookups enforce task/run ownership.

DeepSeek uses the existing compatible Chat adapter and complete reasoning/tool turn replay. Responses now also retains complete reasoning/tool items between completed turns. No fabricated initial tool call is sent. Private provider reasoning remains internal; task/history API exposes user-visible messages only. Endpoint/model/protocol/thinking/effort separate protocol histories. Tool rounds remain capped at five and calls per response at eight.

## Reviewed execution and persistence

POST /api/tasks/{tid}/review validates the current saved inputs/design and produces a random one-use ticket with a ten-minute lifetime. The server stores only its hash and the snapshot fingerprint. POST /api/tasks/{tid}/runs requires review_token. Actual content hashes, branch, configuration and design must still match. Freeze and enqueue are protected by the local process lock. Confirming a review cannot silently use files replaced after review. Native source hashes are frozen in the manifest alongside reference/input hashes.

SQLite structure is versioned by backend/migrations.py. Upgrades create a consistent database backup and transactional schema changes; newer incompatible schemas are rejected. Database backups exclude uploaded and generated files; full-data backups remain a separate operation. Do not copy an active WAL database; stop both services before any optional migration. One API owner per data directory is enforced. There is no automatic resume of interrupted science jobs.

## Reports and figures

backend/reports.py retains the execution report and metadata summary; reporting_v04.py adds complete report.md and report_evidence.json and extends HTML. It reads significance flags and metadata, never recalculates p values or statistical routing. Final hits are ranked descending mean DeltaRm, at most25. Every evidence file has a path and hash. After publication rendering, the report is refreshed with figure provenance and preview references.

Optional POST /api/runs/{rid}/interpretation enqueues model-authored commentary from frozen report evidence and returns immediately. POST /api/runs/{rid}/report enqueues factual report regeneration without redrawing. GET /api/runs/{rid}/reports returns job states and POST /api/runs/{rid}/reports/{job_id}/cancel cancels an owned job. PUT /api/tasks/{tid}/report-preferences controls opt-in automatic model reports (default off), frozen in the review fingerprint and manifest. It is not required for factual reports. Model output is explicitly labeled and is not validated biological truth. Only an explicit model report request or the frozen opt-in preference invokes a model. Full ZIP exports wait for figure and report jobs; raw inputs and originals stay unchanged.

## Setup and validation

Release includes frontend/dist; Windows users run setup.bat then start.bat. Users install Python, R and limma themselves; setup creates/reuses the project environment and installs requirements.txt, then runs check_environment. The package does not install or upgrade Python. Bash equivalents are supplied; macOS native acceptance is pending. Developers: pip install -r requirements.txt; install pytest/httpx separately for tests; frontend npm ci and npm run build. Test tools accept REFINEDTPP_TEST_PYTHON to point DOM validation to an existing environment.

See V1.0.0.zh-CN.md, VERIFICATION_1.0.0.json and VERIFICATION_LIMMA.json. The latter records the statistical baseline.

## Queue boundaries

backend/report_jobs.py serializes derived report children with persistent queued/running/succeeded/failed/timed_out/cancelled/interrupted states. It shares MODEL_SLOTS with chat before spawning a model child. Facts have scheduling priority; model jobs wait for figures and facts. A figure completion requests a fresh facts pass. Run status and report/figure snapshots are read under the same transition lock.

backend/report_worker.py writes to a per-job staging directory; the parent validates expected files before publication. Failed/cancelled/timed-out workers retain previous reports. backend/report_versions.py registers separate report snapshots and copied previews. Handled publication failures roll back file replacements. Filesystem publication and database registration are not one crash-atomic transaction; snapshots start with newly generated reports and cannot recover previously overwritten history. Running jobs become interrupted on restart; queued jobs are retained. Timeouts default to120/300seconds for facts/model. Child termination does not guarantee remote provider billing cancellation. One report process and global two model slots are local limits, not distributed scheduling.

backend/evidence.py scans the selected run table deterministically. Counts and hit rankings are computed across the whole table; the output excerpt remains bounded. Report source browsing requires ownership and blocks input/traversal paths. Source-ID validation checks citation existence only, not scientific entailment.

Local accounts enforce API ownership within one installation. This release does not depend on email verification or a developer-operated cloud service.

## Intake and report language

Intake is one active account-owned draft. Task creation under LOCK archives visible messages, provider protocol turns and design into intake_archives keyed by task, then clears active draft state. POST /api/intake/reset archives an unbound draft and clears it. Active provider replies guard both operations. GET /api/tasks/{tid} exposes only that task’s visible routing messages to its owner; raw protocol history stays internal. New experiments start without previous task context; concurrent tabs of one account still share the active draft.

input_contracts.py provides required upload slots separately from generated outputs to intake and task model contexts. A control PQE table is generated, not uploaded. report_jobs and report_preferences add a language column through additive checks. English is the default; frozen manifests record automatic model report language, while one-off requests may specify en/zh. Factual reports always use English labels. report_markdown.py renders an escaped subset of Markdown without executable raw HTML or arbitrary active links. Source-ID checks and language heuristics do not establish scientific truth.

## Current context, evidence and comparison modules


- `backend/prompts/agent_policy.md`: explicitly loaded runtime policy; no magic filename discovery. Not developer-assistant repository instructions.
- `backend/policy.py`: tool schemas/allowlist and policy fingerprint. Ownership remains in API/tool handlers.
- `backend/memory.py`: deterministic user decision excerpts + design snapshot, SQLite persisted per task/account. No vector store, additional model, or LangGraph checkpointer. The app still owns persistence.
- `provider_turns.context_run_id` and `messages.context_run_id`: chosen-run provenance. Changing run does not reuse other-run provider protocol history; pre-upgrade history without provenance stays visible but is not injected into a selected historical run.
- `backend/report_identity.py`: exact PQE member-map joins, all candidate sites preserved. No expansion into extra statistical tests.
- `backend/report_versions.py`: immutable snapshot, checksum manifest, rollback for file publication failures. Copies previews; disk usage grows. Root report files retain backward compatibility. Database registration and file publication are not one atomic filesystem/database transaction; a crash between them can leave an unindexed snapshot. Scientific results are untouched.
- `backend/fs_paths.py`: Python/Pillow Windows extended paths. Report subprocesses also use short system temp output. No registry edits.
- `backend/migrations.py`: schema guard, consistent SQLite backup, explicit transactional additions. File-level manual upgrade remains necessary. No automatic downgrade.
- `backend/comparison.py`: exported row/hit sets and effect direction; compatible frozen inputs/pipeline only. No automatic parameter tuning or causal exit explanations.
- `backend/child_entry.py` wraps only fixed analysis/figure/report entry points. Windows Job Objects tie worker lifetime to the service; Linux parent-death signals are covered by a process-kill acceptance test. No Agent tool exposes this launcher.
- Report and analysis jobs are separate subprocesses with limits. This is not a container sandbox. No model-controlled arbitrary code/shell/SQL.
- Run `python -m pytest tests -q`, `npm ci && npm run build` within frontend, and `REFINEDTPP_TEST_PYTHON=python node test-dom.mjs` within frontend. Tests use synthetic scientific data and local provider mocks.
- Runtime smoke: `tools/check_environment.py` imports compiled scientific modules, performs a small limma fit and writes/reopens a Unicode/space/long-path PNG.
- Live DeepSeek verification requires operator credentials; mocked Chat/Responses/streaming tests do not replace it. Keep current ordinary/thinking tool-choice compatibility.


The current package does not bundle Python. `backend/runtime_support.py` defines the inclusive minimum 3.12. `tools/bootstrap.py` creates/reuses a local venv and uses it for launch/doctor/backup; wrappers exist for Windows and bash. It never installs Python, edits global PATH or removes a venv.
`requirements.txt` selects pandas 2.2.3 below Python 3.14 and 2.3.3 at 3.14+, with other scientific pins retained. Do not infer future compatibility merely from the minimum-version check. Optional cross-interpreter CSV regression is in tests/test_python_compatibility.py.


## Site explorer and read-only PubMed MCP

The app registers backend/site_api.py before mounting the prebuilt frontend. A local GET of `/api/runs/{rid}/site-index` checks ownership and the completed analysis stage. The index keeps one record per comparison row. The reference endpoint reads the selected snapshot's FASTA. Gene names from GN headers are search hints. The authenticated POST routes `/api/sites/reference`, `/api/sites/protein`, `/api/sites/structure` and `/api/literature/preview`, `/api/literature/search` require the existing same-origin header. Only explicit lookups retrieve public data. The user-supplied reference mode has no result context. Never infer statistics from its residue. On startup the backend creates two additional SQLite tables if absent, workbench_notes and workbench_turns. Back up all data before an upgrade.

backend/structures.py verifies SIFTS residue mapping and chain metadata. The 3Dmol payload is a rendering subset with temporary identifiers. Only the original auth_asym_id, auth_seq_id, insertion code, label_asym_id, label_seq_id and UniProt site in the accompanying metadata are suitable for interpretation. The first mapped chain can be changed. No multichain assembly or occupancy inference. Coordinates for a reference sequence are drawn from PDBe updated mmCIF or AlphaFold DB, with a separate file input for AFDB mmCIF. The viewer is loaded as a local Vite chunk on demand.

backend/pubmed_mcp.py registers search_pubmed and fetch_pubmed on FastMCP. The UI uses SDK client initialization and tools/call over in-memory streams. The standalone stdio transport uses the same definitions, with pubmed_server.py as the path-based entry point. The assistant exposes a bounded gene/site tool to both provider protocols. The slash command stays deterministic. Citations are untrusted data and independent of fixed run reports. NCBI throughput is limited per process, so consolidate traffic for multi-process installations.

Run `python -m pytest -q tests/test_sites.py` with pytest, httpx and package requirements. Run `npm ci` and `npm run build` from frontend after changes. Set REFINEDTPP_TEST_PYTHON to the absolute project interpreter for `node frontend/test-dom.mjs` at the root. Consult docs/VERIFICATION_WORKBENCH.json for rc.3 and docs/VERIFICATION_SITES.json for the prior rc.1 results.

## Run-scoped workbench

For a P2 result, /api/sites/* rejects the run ID. Run-bound literature queries accept protein scopes without a residue. Independent reference lookups in Learn carry no run ID. A G2 Site Group is never split into extra tests. The local protein symbol lookup is authenticated and uses the selected public accession only.

An attached chat request rechecks ownership and row identity, reloads the statistics from the selected run and verifies short-lived receipts for citation and structure metadata. Receipts live in a bounded in-process map. The default response is deterministic. An explicitly enabled model turn gets no history, design mutation tools or analysis execution capability. Review messages are kept for display under separate storage roles, outside normal provider replay. Activity is stored by task and selected run independently of the experiment state.

GET and POST /api/runs/{rid}/notebook use optimistic revision checks. A 409 preserves the newer draft. Custom reports are user-curated documents. The original tables and evidence reports remain the authority for scientific results. The HTML export inlines local figure previews and PNG views. It requires no script or network to read. Agent input cannot use the custom draft as a source of measured values.

Run `python -m pytest -q tests/test_sites.py tests/test_workbench.py` for focused tests. Supply REFINEDTPP_COMPARE_PYTHON pointing to another supported interpreter with scientific dependencies for the two full cross-version cases.


## Classic UI regression

The base style sheet and transition asset are identical to v0.5.0-limma. Keep additional styles scoped to tool dialogs and the associated local controls. Additional waiting messages created automatically by assistant-ui can lack the application record until the first token. The thread skips that placeholder and renders the live thinking-orbs indicator during the request.

The DOM check pauses the first network response to verify the live indicator, the persistent header orb and the completed state separately. It also asserts Markdown rendering and restores saved thread history after remount. To repeat, install frontend dependencies, build and run `node test-dom.mjs` in frontend with REFINEDTPP_TEST_PYTHON set as described above.

## v1.0.0 · Model-assisted custom reports

- `backend/draft_assist.py` installs two authenticated POST endpoints beneath `/api/runs/{rid}/notebook/assist`. Preview takes `revision`, `target` and optional `abstracts`. Generate accepts just a one-use `token`. A preview is bound to the same user, run, revision, provider configuration and verified evidence. The in-memory cache is bounded and requires the existing single-worker deployment. Restarting requires a new preview.
- `workbench_sources` is an additive per-run table. The server retains verified metadata on a successful notebook save, in the same transaction as the revision update. A missing or changed source requires inspection and a fresh save. The author draft and its exports are editable, not signed scientific records. Re-read original tables for every new request.
- `backend/assistant.py` sends the evidence and a fixed prompt with no tools. Optional PubMed excerpts are bounded and separate from the retained metadata. The model returns plain text by target. Automatic checks are partial and cannot evaluate scientific accuracy. No publication or autosave of a suggestion occurs until the author accepts it.
- `frontend/src/report-writing.jsx` binds each accepted passage to its scope, preserves human notes and hides stale language or source combinations. `frontend/src/notebook.jsx` handles optimistic saves and offline export. The existing background facts and interpretation jobs are independent.
- Run `python -m pytest -q tests/test_report_assist.py tests/test_workbench.py tests/test_sites.py` for focused offline tests. See `docs/VERIFICATION_1.0.0.json` for the release verification scope and `docs/V1.0.0.zh-CN.md` for the manual workflow.
