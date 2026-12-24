# Third-party integrations

- assistant-ui: @assistant-ui/react 0.15.30 and @assistant-ui/react-markdown 0.14.23. MIT. https://github.com/assistant-ui/assistant-ui ; https://www.assistant-ui.com/docs/runtimes/custom/external-store . Uses runtime and primitives, no assistant-cloud account required.
- thinking-orbs 0.3.2. MIT, Jakub Antalik. https://github.com/Jakubantalik/thinking-orbs . Canvas component, reduced-motion handling provided upstream.
- Plotting design adapted from ChenLiu-1996/figures4papers, scientific-figure-making/SKILL.md and references/design-theory.md, references/api.md. https://github.com/ChenLiu-1996/figures4papers . Implementation in backend/figures.py is project-specific; this is not a drop-in automatic plotting dependency. Rendering reads the exported significance flags.

Installed dependency copyright/license texts are retained in frontend/third-party-licenses. package-lock.json records exact resolved package versions and integrity hashes.


## v0.4 orchestration
LangGraph 1.2.16 (MIT): https://github.com/langchain-ai/langgraph . Runtime remains local. Transitive dependencies retain their respective package licenses; see installed distribution metadata.

## External scientific runtime

Users install R (https://www.r-project.org/) and Bioconductor limma separately. This package calls Rscript locally. It distributes neither R nor limma. The limma package page lists GPL (>= 2), DOI 10.18129/B9.bioc.limma. See https://bioconductor.org/packages/limma/ and run citation("limma") in R for the installed version. BiocManager is used only to install the package.

## Site explorer

The frontend includes 3Dmol.js 2.5.3, BSD-3-Clause. See frontend/third-party-licenses/3dmol.txt and accompanying dependency notices. Reference: Rego and Koes, 3Dmol.js, Bioinformatics (2015), https://doi.org/10.1093/bioinformatics/btu829 .
Gemmi 0.7.5, MCP Python SDK 1.29.0 and defusedxml 0.7.1 are installed through requirements.txt. Refer to the installed distributions for licenses. The software retrieves records on demand. Cite the original UniProt, wwPDB/PDBe, SIFTS and AlphaFold DB records, versions and relevant papers when using exported figures. PubMed bibliographic data is retrieved via E-utilities. NCBI: https://www.ncbi.nlm.nih.gov/home/about/policies/ . PhosphoSitePlus provided a design reference only. No PSP dataset or API access is bundled.

[Declared dependencies](DEPENDENCIES.json) · [Additional frontend notices](../frontend/third-party-licenses/installed-notices.txt). The bundled matplotlib-venn wheel includes its own distribution metadata and license.
