<div align="center">

<img src="docs/assets/chat-refinedtpp-logo.png" width="180" height="180" alt="Chat-RefinedTPP logo">

[![Version 1.0.0](https://img.shields.io/badge/Version-1.0.0-3b82f6)](docs/VERSIONS.md)
[![DOI for v1.0.0: 10.5281/zenodo.25618161](https://zenodo.org/badge/DOI/10.5281/zenodo.25618161.svg)](https://doi.org/10.5281/zenodo.25618161)
[![Python 3.12 or newer for v1.0.0](https://img.shields.io/badge/Python-3.12%2B-3776ab?logo=python&logoColor=white)](docs/QUICKSTART.md)
[![Supported pipelines P2 and G2](https://img.shields.io/badge/Pipelines-P2%20%2F%20G2-0f766e)](docs/ARCHITECTURE.md)
[![Application, website and documentation licensed under MIT](https://img.shields.io/badge/License-MIT-64748b)](LICENSING.md)
[![Refined-TPP method in JACS 2025](https://img.shields.io/badge/Method-JACS%202025-d97706)](https://doi.org/10.1021/jacs.5c08065)

# Chat-RefinedTPP

**An AI Agent–Assisted Processing and Analysis Platform for TMT-based Refined-TPP Quantitative Data**

Compare thermal shifts in proteins and N-glycosite groups. Connect results to papers, structures and a report you can review.

**Principal Developer & Maintainer: Haoru Song (宋昊儒)**

[Website](https://chat-refinedtpp.com/) · [Launch film](https://chat-refinedtpp.com/#film) · [Original demo](https://chat-refinedtpp.com/#demo) · [Documentation](docs/README.md) · [Cite](https://chat-refinedtpp.com/#research) · [Feedback](https://github.com/SongHaoru-max/Chat-RefinedTPP/issues/new/choose)

</div>

## Chat-RefinedTPP v1.0.0

Chat-RefinedTPP runs TMT-based Refined-TPP analysis on your computer. You map samples and approve each run. Fixed pipelines calculate the results. An optional agent helps you review the design and evidence.

**[Download v1.0.0 (ZIP)](https://github.com/SongHaoru-max/Chat-RefinedTPP/releases/download/v1.0.0/Chat-RefinedTPP-v1.0.0-MIT.zip)** · [SHA-256](https://github.com/SongHaoru-max/Chat-RefinedTPP/releases/download/v1.0.0/SHA256SUMS.txt) · [Release notes](https://github.com/SongHaoru-max/Chat-RefinedTPP/releases/tag/v1.0.0) · [Installation](docs/QUICKSTART.md)

[![EGFR N361 in the 90-second launch film](website/docs/assets/launch-preview.jpg)](https://chat-refinedtpp.com/#film)

**[Watch the launch film](https://chat-refinedtpp.com/#film)** · [English and Chinese transcript](docs/FILM.md) · [What changed since the demo](docs/VERSIONS.md)

## Choose a workflow

| | P2 · Proteins | G2 · N-glycosites |
| --- | --- | --- |
| Input | Protein reporter CSV | Protein CSV, enriched peptide CSV and matching UniProt FASTA |
| Mapping | Assign each treatment and Vehicle | Map protein and peptide samples separately. Name exactly one protein sample control |
| Analysis | Compare each treatment with Vehicle in a joint paired limma model using two-sided contrasts | Test whether normalized Site Group Rm exceeds its matched protein reference using a right-tailed paired limma test |
| Explore | Select a protein quantitative entity (PQE), contrast and member | Inspect candidate residues and verify UniProt sequence mapping |
| PubMed MCP | Search by gene symbol or UniProt accession | Search for a specific N-glycosite by adding the residue, e.g. `/pubmed EGFR N361` |
| Structure visualization | — | View candidate residues in PDB structures or AlphaFold DB models |

Both pipelines use PEAKS-style TMT reporter tables with three matched biological replicates (129/126, 130/127, 131/128). A PQE can contain several proteins. A Site Group may contain several candidates that share a test. [See the analysis stages](docs/ARCHITECTURE.md).

## From a result to a report

1. Review the frozen settings, quality control and source table.
2. Select references from PubMed MCP. For G2, check the chain, residue and mapping before saving a structure view.
3. Open **Results → Custom report**. Combine results, figures, papers and notes from one run.
4. Optionally preview the evidence sent to your model. Edit or accept individual English or Chinese passages, then export HTML or print to PDF.

Analysis, factual reports and manual export work without a model. Database lookups send queries to external services. Model requests can send conversation context, experimental settings and selected data to your provider.

## Run locally

v1.0.0 requires **Python 3.12+**, **R** and **Bioconductor limma**. The application package includes a built frontend. First setup downloads dependencies. Ordinary use requires no Node.js installation.

[Installation](docs/QUICKSTART.md) · [中文指南](docs/V1.0.0.zh-CN.md) · [Upgrade and backup](docs/QUICKSTART.md#upgrade-and-backup) · [Documentation](docs/README.md) · [Developer guide](docs/DEVELOPER.md) · [Test scope](docs/VERIFICATION_1.0.0.json)

## Original demo

[![Watch the original v0.4.2-fix3 demo](docs/assets/demo-preview.jpg)](https://chat-refinedtpp.com/assets/videos/Chat-RefinedTPP-Demo-89s.mp4)

[Original 89-second film](https://chat-refinedtpp.com/#demo) · [G2 at 0:16](https://chat-refinedtpp.com/assets/videos/Chat-RefinedTPP-Demo-89s.mp4#t=16) · [P2 at 1:13](https://chat-refinedtpp.com/assets/videos/Chat-RefinedTPP-Demo-89s.mp4#t=73)

The original demo predates paired limma. Older runs retain their original statistics. Start a new run to use the v1.0.0 analysis.

## 📚 Research and citation

**Software** · Cite the version you used for analysis.

> Song, H. (2026). *Chat-RefinedTPP* (Version 1.0.0) [Computer software]. Zenodo. [https://doi.org/10.5281/zenodo.25618161](https://doi.org/10.5281/zenodo.25618161)

[Software BibTeX](https://chat-refinedtpp.com/citations/Chat-RefinedTPP-v1.0.0.bib) · [Software RIS](https://chat-refinedtpp.com/citations/Chat-RefinedTPP-v1.0.0.ris) · [CITATION.cff](CITATION.cff)

For the project as a whole, use the [DOI for all versions](https://doi.org/10.5281/zenodo.25618160).

**Experimental method** · For Refined-TPP or GTSP experiments, also cite the original study.

> Wang, G., Ma, S., Song, H., Liang, Y., Li, X., Zhang, L., Lu, H., & Zhang, Y. (2025). A Chemoproteomic Approach for System-Wide and Site-Specific Uncovering of Functional Protein N-Glycosylation. *Journal of the American Chemical Society, 147*(27), 24127–24139. [https://doi.org/10.1021/jacs.5c08065](https://doi.org/10.1021/jacs.5c08065)

[Method BibTeX](https://chat-refinedtpp.com/citations/Wang-2025-Refined-TPP.bib) · [Method RIS](https://chat-refinedtpp.com/citations/Wang-2025-Refined-TPP.ris)

For reproducibility, report the input data source, replicate mapping and analysis settings.

## 🙏 Acknowledgments and contact

Developed and maintained by **Haoru Song (宋昊儒)**, Haojie Lu Lab, Fudan University.

I am grateful to three colleagues for their contributions to the research behind Chat-RefinedTPP.

- **Hanxiang Xiao (萧瀚翔)** helped refine the data analysis workflow and assisted with the wet-lab experiments.
- **Yisheng Wang (王奕升)** took primary responsibility for optimizing the experimental conditions for G2 and conducting the main experiments.
- **Guoli Wang (王国力)** developed glyco-dependent thermal shift profiling (GTSP) and is the first author of the [*JACS* paper introducing the method](https://doi.org/10.1021/jacs.5c08065).

The platform builds on the Refined-TPP methodology and uses technologies including React, FastAPI, LangGraph, assistant-ui and thinking-orbs, with plotting guidance from figures4papers. See [third-party notices](THIRD_PARTY_NOTICES.md) for currently recorded scope and attribution.

Use [GitHub Issues](https://github.com/SongHaoru-max/Chat-RefinedTPP/issues/new/choose) for functional bugs, documentation feedback and feature requests. Follow the [security policy](SECURITY.md) for private vulnerability reports and the [code of conduct](CODE_OF_CONDUCT.md) in project discussions.

## Licensing and contributions

The [MIT license](LICENSE) covers original application code, website code and documentation. The [logo](LOGO_LICENSE.md), [videos](assets/videos/LICENSE.md) and [third-party components](THIRD_PARTY_NOTICES.md) have separate terms. See the [distribution notes](DISTRIBUTION.md) and [application notices](docs/THIRD_PARTY_NOTICES.md).

[Licensing](LICENSING.md) · [Video credits](assets/videos/CREDITS.md) · [Contributing](CONTRIBUTING.md) · [Accessibility](ACCESSIBILITY.md) · [Website maintenance](docs/WEBSITE.md)
