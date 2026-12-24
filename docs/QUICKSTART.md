# Local installation and first analysis

These steps apply to the v1.0.0 application package. [Download status](https://chat-refinedtpp.com/#download) · [中文安装说明](V1.0.0.zh-CN.md)

## Requirements

Install Python 3.12 or newer and [R](https://cran.r-project.org/). In the R console, install [Bioconductor limma](https://bioconductor.org/packages/limma/) and check the Rscript path.

~~~r
if (!requireNamespace("BiocManager", quietly = TRUE)) install.packages("BiocManager")
if (!requireNamespace("limma", quietly = TRUE)) BiocManager::install("limma")
packageVersion("limma")
normalizePath(file.path(R.home("bin"), if (.Platform$OS.type == "windows") "Rscript.exe" else "Rscript"), winslash = "/", mustWork = TRUE)
~~~

Extract into a new, writable folder. If Rscript is missing from PATH, copy .env.example to .env and set RSCRIPT to the absolute path above. Keep any existing .env. Run commands from the folder containing launch.py. Setup creates a local environment and checks a limma fit.

## Windows

~~~powershell
.\setup.bat
.\check_environment.bat
.\start.bat
~~~

## Linux and macOS

~~~sh
bash setup.sh
bash check_environment.sh
bash start.sh
~~~

The maintainer has completed local verification. Automated tests ran on Linux. The checks do not cover all platform and provider combinations. Open [the local workspace](http://127.0.0.1:8000). Stop the service with Ctrl+C.

## First analysis

1. Create a local account and a task. The package includes synthetic examples.
2. For P2, upload p2_protein.csv. Assign Sample 1 to Vehicle and Sample 2 to Treatment. Select Vehicle as the reference.
3. For a separate G2 task, use g2_protein.csv, g2_peptide.csv and g2_sequences.fasta. Map protein Sample 1 to control and enriched Sample 1 to N-Glyco. Select N-Glyco for analysis.
4. Review the design and confirm. Inspect Results and the factual report. Save evidence in Explore proteins or Explore sites. Open Custom report.
5. For a public structure example, use Learn → Open site explorer and inspect EGFR P00533 N361. Public lookups require network access.

## Optional model configuration

Review the [provider settings](API_SETUP.zh-CN.md) before enabling a model. Keep API keys private. Use Check services for database access. For custom drafting, inspect the selection, provider and optional abstract excerpts before sending.

## Upgrade and backup

Stop the service. Back up the project, active data directory and .env. REFINEDTPP_DATA_DIR can point elsewhere. The backup scripts copy SQLite only. Work on a copy in a new installation. Never let two services write to one data directory.

Check login, tasks and a historical run. Older statistics stay frozen. Create a new run to apply paired limma. For compatible G2 runs, Results → Redraw figures updates plots and can add a factual report snapshot without requesting a model interpretation.

## Troubleshooting

Check Rscript and limma in the same R installation. Restart after editing .env. Interrupted analyses need a new run. Cancelled or failed reports require a manual retry. Share only synthetic reproductions and redacted logs in issues.
