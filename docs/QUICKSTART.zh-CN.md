# Chat-RefinedTPP v1.0.0 本地使用说明

请自行安装 Python 3.12 或更新版本，将完整压缩包解压到新的可写目录。解压后根目录直接包含 setup.bat 和 start.bat。

## 模型与自定义报告

从 Results 打开 Custom report，选定内容后点击 Draft with model，预览将发送的证据，再决定是否提交。手动编辑与导出无需配置模型。详见[版本差异、安装与首次试写](V1.0.0.zh-CN.md)。

## 经典工作台

沿用 v0.5.0 深蓝布局，左侧为对话，右侧为分析面板。进入任务时默认显示 Inputs。打开 Results 可找到已完成运行的三个新增入口。Quick guide 中可检查联网状态和切换字体。

## 蛋白文献、位点与自定义报告

P2 通过 Explore proteins 选择处理对比和成员，直接检索文献。G2 通过 Explore sites 查看序列和结构。保存条目后使用 Custom report。详见[工作台指南](WORKBENCH.zh-CN.md)。

打开任意任务的 Learn → Open site explorer 可试用公开示例 P00533 N361。已有结果请从 Results → Explore sites 或 Explore proteins 进入。PubMed 查询不需要模型密钥。详细步骤、数据流和离线设置见 [位点与文献指南](SITE_EXPLORER.zh-CN.md)。

## 开始前配置 R 和 limma

本包基于 v0.5.0-limma，保留 Python 3.12+ 的项目虚拟环境。请自行安装 [R](https://cran.r-project.org/) 并在要供平台使用的 R 控制台中执行以下命令。已有 limma 时只需核对版本。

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

不迁移旧数据时，无需复制旧版 data。不要同时启动两个服务访问同一个 data 目录。此包不包含 .env 或任何真实密钥。文档已随包提供，无需另外下载或逐个放入文件夹。

## 从实验描述开始

欢迎页只讨论需求并推荐分支；点击分支确认创建任务后，在Inputs上传。P2为protein CSV；G2为protein CSV、富集peptide CSV和匹配FASTA。PQE与Site Group等中间表由程序生成。

在欢迎页描述实验对象、条件、匹配重复及文件。Agent 会持续保存设计信息并建议 P2/G2。推荐不会自动创建任务，点击分支并确认创建。明确的 Sample 对应关系会保留，应用参数建议前请自行核对。

当前支持三组匹配重复：BR1=129/126，BR2=130/127，BR3=131/128。TMT 通道本身不能证明生物学独立性；非匹配重复、P1/G1 或单次实验不能强行当 P2/G2 分析。

P2：上传 protein CSV，每个 Sample 对应真实条件，选择 Vehicle。G2：上传 protein CSV、富集 peptide CSV、匹配 UniProt FASTA；protein 与 peptide 分别映射，protein 中恰有一个名称为 control 的参照样本。

Inputs 的 Experimental design 可查看并修正实验设计。明确指定与当前分支冲突的对象或非三重复设计会阻止运行审阅；修正事实后保存。

## 配置与运行

Parameters 修改的是草稿；Apply proposal 也只改草稿。Agent 读取已保存配置。CV 默认 0.4，BH 默认开启，可合法关闭使用 raw p。mean ΔRm 阈值保持原始脚本的 0.10，不能由模型修改。

Validate inputs & mapping 保存参数并检查数值与映射。原始行的完整性计数不是 PQE／Site Group 数量。Review this run 会保存当前参数、执行完整预检，并显示输入文件哈希、设计和配置。勾选确认正确的条件与三组匹配重复后，才能 Confirm & run。

审阅凭证有效期 10 分钟，一次性使用。修改文件、参数或设计后需要重新审阅。每个任务最多一个活动运行，每账户最多两个，全局最多十个；一个分析执行进程，其余排队。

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

## 结果、报告与 Agent

Open readable report 可直接打开完整图文报告，来源链接可查看对应表格或元数据。表格网页预览前50行；Agent的整表汇总工具会扫描完整结果表，计数不受预览截断影响。

Results 中选定运行后，问答读取该运行的冻结结果，不把当前草稿当作历史运行参数。细粒度执行轨迹来源是 events.jsonl；旧运行可以回退显示日志轨迹。Agent activity 显示上次对话的真实操作概要，不展示模型私有思考。

事实报告自动进入独立后台队列：report.html、report.md、report_evidence.json。报告包含设计、参数、预检、筛选数量、正态性诊断、统计路线、差异结果、图表说明和来源哈希。绘图完成后会刷新事实报告。

Generate model interpretation 会立即提交后台模型报告任务，随后显示排队、运行或终态。可取消、超时后重试，并保留原报告。成功时保存独立 model_interpretation.md，并附入 HTML。Inputs → Report preferences 可开启新运行完成后的自动模型解读，默认关闭；开启会调用外部模型并消耗相应额度，设置随运行审阅冻结。模型解释需要人工核对；不会改变事实报告中的统计结果。模型关闭或解释失败，事实报告和分析结果仍可使用。报告失败可单独重试，不需要重新计算分析。

成功分析自动重绘 PNG/PDF/TIFF；原始图保留。G2 Top 图先选最终 hit，再按 Mean_DeltaRm 降序取最多25个，不补非 hit。没有新增相关性图，也不为外观切除极端值。

Download complete archive 包含表格、图、报告、配置、日志和事件；等待绘图与报告队列结束后再下载。单独下载 report.html 时图片引用依赖预览目录；需要完整离线图文时下载整个 ZIP 并解压后打开。

## 模型与故障

Learn → Model configuration 显示 .env 路径和配置状态，不显示密钥。修改后点击 Reload configuration，再 Test model connection。DeepSeek 的 Thinking 可在对话中切换；不需要手改 assistant.py。

关闭终端会停止本地服务。中断分析会标为 interrupted，需要创建新运行；绘图和报告可按各自状态单独重试，不提供任意科学阶段的断点续跑。

报告子进程默认一个。事实报告默认120秒、模型报告300秒超时；可通过.env中的REFINEDTPP_FACT_REPORT_TIMEOUT和REFINEDTPP_MODEL_REPORT_TIMEOUT调整。重启后正在生成的报告标为interrupted，需显式重试；排队任务仍可继续。模型服务已经收到的调用可能仍产生供应商费用，取消本地进程不保证撤销供应商计费。

## 导航和报告语言

Workspace home直接返回工作台欢迎页；Start a new experiment开始新的干净引导。创建任务后，当前引导归档到该任务，下一次实验不继承旧描述。模型报告默认英文，可在Results明确选择中文；已有中文报告需重新生成模型解读，不必重算分析。检查页的内部JSON位于默认折叠的Technical snapshot。

## 报告历史、条目身份与运行比较

新版成功生成的报告保存独立快照，可浏览历史 HTML 和下载 Markdown；旧版已经覆盖的报告无法恢复。快照保留图片，会增加磁盘占用。事实报告刷新可能继承已有模型解释，界面会标明，不代表重新调用了模型。

G2 Top hits 展示 Site Group ID、全部候选位点、候选 accession、映射状态和参考 PQE，并关联当前运行的 PQE 成员映射表。候选位点不等于唯一定位结果，参考 PQE 成员不等于确认的单个信号来源。

同一任务中可比较两次运行的配置、QC 和数量；输入与科学程序来源兼容时，还比较命中交集、独有条目及效应方向反转。匹配单位是 PQE 或 Site Group；不自动解释条目变化的原因。复用历史配置只更新草稿，保留当前上传文件，运行仍需重新审阅确认。

## 数据备份与升级

升级前停止服务，备份整个数据目录和 .env；不要复制旧 .venv。启动时按数据库结构版本检查兼容性，并在升级前备份 SQLite。backup.bat/backup.sh 仅备份数据库，不包含上传文件、分析结果和图片；完整备份需另行复制整个数据目录。不要让新旧程序同时访问同一数据目录。

## macOS / Linux

自行准备 Python ≥3.12 后运行 `bash setup.sh`、`bash start.sh`，可用 `bash check_environment.sh` 检查环境。Linux 验证限于已记录环境；macOS 尚需原生实机验收。安装包包含已构建前端，正常使用不需要 Node.js。
