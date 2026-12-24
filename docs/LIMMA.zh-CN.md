# Chat-RefinedTPP v1.0.0 配对 limma 说明

## 开始前配置 R 和 limma

本版需要 Python 3.12 或更高版本。请自行安装 [R](https://cran.r-project.org/) 并在要供平台使用的 R 控制台中执行以下命令。已有 limma 时只需核对版本。

~~~r
if (!requireNamespace("BiocManager", quietly = TRUE)) install.packages("BiocManager")
if (!requireNamespace("limma", quietly = TRUE)) BiocManager::install("limma")
packageVersion("limma")
normalizePath(file.path(R.home("bin"), if (.Platform$OS.type == "windows") "Rscript.exe" else "Rscript"), winslash = "/", mustWork = TRUE)
~~~

如果命令行能直接运行目标版本的 Rscript，可以跳过路径配置。否则在运行 setup 之前复制根目录的 `.env.example` 为 `.env`，保留已有模型设置。把上面最后一行得到的完整路径填进 `RSCRIPT`，去掉行首的 `#`。以下是路径格式示例。

~~~dotenv
RSCRIPT="C:/Program Files/R/R-4.5.0/bin/Rscript.exe"
~~~

请使用自己电脑的实际路径。系统环境变量优先于项目 `.env`。模型 API Key 与统计分析无关。依赖就绪后可以离线完成分析和事实报告。

- Windows 首次运行 `setup.bat`，看到 R 和 limma 的版本与拟合检查通过后运行 `start.bat`。服务默认在 http://127.0.0.1:8000 。按 Ctrl+C 退出。
- macOS / Linux 在项目目录运行 `bash setup.sh`，完成后运行 `bash start.sh`。
- 已安装依赖时可单独运行 `check_environment.bat` 或 `bash check_environment.sh`。如果检查失败，确认目标 Rscript 能执行 `library(limma)`。不要把 R 包安装到 Python 虚拟环境中。程序不会自动改回旧检验。
- 直接从 IDE 运行时，选择装好 Python 依赖的解释器，例如此项目的 `.venv`。独立脚本从进程环境读取 `RSCRIPT`，不会读取平台的 `.env`。如果 IDE 找不到 Rscript，在 IDE 的 Run Configuration 中设置相同的环境变量，或在启动 IDE 前配置系统 PATH。

## 两个分支的检验与命中条件

| 项目 | P2 | G2 |
| --- | --- | --- |
| 统计单位 | 每个对比中的一个 PQE | 一个 Site Group，保留全部候选位点和匹配 PQE |
| 进入检验 | 通过全局 raw Rm CV 筛选的 PQE | Site Group 和匹配 PQE 均通过 raw Rm CV |
| 拟合 | 全部条件联合建模，按生物学重复配对 | 每行 3 个 SG 和 3 个匹配 PQE 的归一化 Rm，按 BR 配对 |
| 对比 | 各处理减 Vehicle，双尾 | SG 减匹配 PQE，右尾，备择假设为 SG > PQE |
| 效应与方向 | 三次 ΔRm 同号且平均 ΔRm 的绝对值 > 0.10 | 三次 ΔRm 均 > 0，且平均 ΔRm > 0.10 |
| 显著性 | 每个处理对比内，所选指标 < 0.05 | 全部受检 SG 中，所选指标 < 0.05 |
| 运行标识 | `limma_joint_paired` | `limma_paired_right_tailed` |

两条流程都用 `lmFit`、`contrasts.fit` 和 `eBayes(trend=FALSE, robust=FALSE)`。固定通道比是 129/126、130/127、131/128。请核对数据与此配对一致。正态性汇总、直方图、Q–Q 和 P–P 图只用于 QC。新运行无需选择背景分箱大小。

G2 使用带符号的 moderated t 和 limma 的总自由度，通过 `pt(t, df=df.total, lower.tail=FALSE)` 求右尾概率。结果只导出右尾 `p_value`。负效应对应大的右尾 P 值。开启 BH 时先对该对比下所有受检单位校正，再结合方向与效应阈值确定显著性。关闭 BH 时用原始 P 值。G2 的火山图着色和 Top 25 均读取最终 `Significant` 标记。Top 25 按平均 ΔRm 降序排列，命中不足时保留实际数量。

## 本地脚本和结果文件

- `pipelines/original/G2.py` 与单独交付的 G2 limma 脚本内容一致。按提示输入蛋白 CSV、样本名、最少唯一肽数、富集肽 CSV、匹配 FASTA、肽样本名、motif 窗口、分析组、CV 和 BH。蛋白参照命名为 `control`。
- G2 独立脚本把结果写到蛋白 CSV 旁的 `Branch06_G2_limma_output`。重要文件是 `tables/14_nglycosite_site_groups_significance_limma.csv` 和 `metadata/run_parameters.json`。同一目录重复运行会复用文件名，做敏感性分析时请分目录或先备份。
- `pipelines/original/P2.py` 保留提供的 P2 limma 脚本。独立运行输出仍在 `Branch02_P2_output`。旧数据旁有同名目录时请先备份。各处理结果表为 `tables/11_pqe_significance_*.csv`。
- 平台每次新运行都有独立目录，仍使用 `data/runs/<run_id>/inputs/Branch06_G2_output` 或 `Branch02_P2_output`。`metadata/limma_runtime.json` 记录本次 R 和 limma 版本。`report.html`、`report.md` 和 `report_evidence.json` 保存方法、数量及来源。
- 旧版运行保留原方法。重绘和重建报告只读取冻结结果。要得到 limma 结果，请检查配置和输入，重新确认创建一次新运行。跨统计版本的集合比较受来源一致性检查限制。

## 固定通道配对

当前版本使用 129/126、130/127、131/128。请先核对实验设计。旧任务沿用原记录，更新软件不会重算结果。

参考 [Bioconductor limma](https://bioconductor.org/packages/limma/) 和本机 R 的 `citation("limma")`。复现实验时请保留软件、参数、数据与统计版本。
