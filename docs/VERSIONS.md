# Versions and workflow changes

[Download status](https://chat-refinedtpp.com/#download) · [Launch film](https://chat-refinedtpp.com/#film) · [Original demo](https://chat-refinedtpp.com/#demo)

| Capability | v0.4.2-fix3 Demo | v0.5.0 | v1.0.0 |
| --- | --- | --- | --- |
| Local P2 and G2 | ✓ | ✓ | ✓ |
| Report history and compatible run comparisons | — | ✓ | ✓ |
| Paired limma for P2 and G2 | — | — | ✓ |
| Protein and site searches with PubMed MCP | — | — | ✓ |
| PDB and AlphaFold DB candidate views | — | — | ✓ |
| Custom reports with editable model drafts | — | — | ✓ |
| Film | 89-second demo | — | 90-second launch film |

The development build v0.5.0-limma introduced the statistical implementation carried into v1.0.0. The plain v0.5.0 column describes the earlier accepted build.

## What changed in v1.0.0

- P2 fits treatments jointly and tests each against Vehicle. G2 uses a right-tailed comparison with the matched PQE. Replicate is a fixed block. Normality checks are diagnostic.
- Save papers, structures and selected results from a completed run. A structural match cannot resolve ambiguous site localization on its own.
- Manual reports work locally. Optional model drafts support passage review, source labels, English and Chinese.
- Switching tasks isolates Agent activity and pending saves. Results show one evidence report panel per run. Cancelled or failed reports wait for explicit retry.
- Identical BH values can form a horizontal row of points in G2. A companion view uses raw P values for height and retains the original decision flags. [Details](WORKSPACE_UPDATE.zh-CN.md).

Historical statistics stay frozen. Use a new run with the same data and settings to compare methods.

## What changes in v0.5.0

| Area | v0.4.2-fix3 Demo | v0.5.0 |
| --- | --- | --- |
| Environment | Windows installer selects Python 3.12.x | Python minimum 3.12; explicit interpreter selection, project-environment checks and shell entry points |
| Report history | Regeneration can replace the current report | New successful generations retain separate snapshots, with HTML viewing and Markdown download |
| G2 result identity | Top-hit reporting has incomplete identity fields | Preserves Site Group ID, candidate sites/accessions, mapping state, reference PQE and its member map |
| Run context | Recent model tool history can carry context from another run | Model history is scoped to the selected run; visible messages retain their run association |
| Task memory | Structured design and recent dialogue | Adds deterministic excerpts of decisions, corrections and unresolved questions; no extra summarization model |
| Run comparison | Frozen configuration, input identity and summary counts | Adds hit intersections, unique entries and direction changes for compatible inputs and scientific provenance |
| Configuration reuse | Mainly manual editing | Confirmed copying of historical design/configuration into the current draft; uploads remain and execution needs another review |
| Reliability | Existing job limits, review tokens and subprocesses | Strengthens retry handling, interruption cleanup and report-file rollback; no arbitrary-stage resume |
| Upgrade and backup | Incremental database compatibility | Versioned database migration records and pre-upgrade SQLite backup; full data backup remains a separate operation |

v0.5.0 also corrects old Learn-page headings and documentation carried over from earlier versions. These are documentation/version corrections, not new scientific methods.
