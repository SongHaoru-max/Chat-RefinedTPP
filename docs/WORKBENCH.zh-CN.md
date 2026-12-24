# Chat-RefinedTPP v1.0.0 工作台使用指南

本版沿用 v0.5.0-limma 的深蓝工作台。欢迎页、对话区、右侧面板、步骤引导和字体沿用原来的布局与样式。进入任务时默认显示 Inputs。点击 Results 选择已完成的运行，新工具以独立窗口打开。按 Esc 或点击右上角关闭，回到原工作台。

## 原有工具与新入口

- **对话**　保留 assistant-ui 的对话线程、输入框、流式输出与 Markdown 渲染。Thinking Orb 继续显示在着陆页、工作台欢迎页、助手标题和请求等待区。发送时出现小球与当前操作，结束后移除临时指示，助手标题的小球保留。展开 Agent activity 核对本次请求状态。检索回复中的 PMID 可以直接点击。
- **结果**　打开已完成的运行，选择 **Results → Result overview** 查看筛选和统计概览。点击候选行检查证据。也可通过右侧的 **Explore proteins** 或 **Explore sites** 直接浏览。原始表、自动报告、图件和跨运行比较保留在原来的结果栏。
- **自定义报告**　点击 **Results → Custom report**，将已保存的条目、分析图与文献整理成可供分享的报告。
- **设置**　侧栏 **Quick guide** 中可切换字体和检查服务。Learn 也提供服务检查和独立参考查询。

## 先选对研究对象

| 操作 | P2 蛋白分析 | G2 糖基化位点分析 |
| --- | --- | --- |
| 入口 | Results → Explore proteins | Results → Explore sites |
| 一行代表什么 | 一个 PQE 的一次处理组与 Vehicle 对比 | 一个 Site Group 与匹配 PQE 的检验 |
| 如何检索 | 用 PQE、UniProt accession 或条件定位结果，按基因名查文献 | 用 SG、accession、基因或残基定位，再查看序列与三维结构 |
| 多成员结果 | 选一个成员核对文献。同组成员共享检验，显著性归于该对比 | 显式选择候选，结构覆盖不能消除定位歧义 |
| 加入报告 | 选择处理条件，勾选文献，保存该对比 | 选择候选与结构视角，勾选文献，保存该位点组 |

P2 的结果页不提供残基输入或位点结构。若只想查看某个公开参考位点，可在 Learn 单独打开 Open site explorer。参考查询独立于 P2 的结果和统计检验。

## 从旧版升级

1. 关闭旧服务。完整备份旧版 `data` 目录和自己的 `.env`。自定义数据目录按 `REFINEDTPP_DATA_DIR` 的实际位置备份。只复制 SQLite 会遗漏输入和运行文件。
2. 把源码包解压到新的可写目录。Windows 建议使用短路径，例如 `D:\TPP\v100`。保留原目录，迁移时使用副本。两个版本避免同时写入同一数据库。
3. 准备 Python 3.12 或以上版本、R 和 Bioconductor limma。检查 `Rscript` 在 PATH 中，或在 `.env` 设置 `RSCRIPT`。完整配置见压缩包中的 `docs/LIMMA.zh-CN.md`。前端已构建，安装包不含 Python、R、密钥或运行数据。
4. Windows 依次运行 `setup.bat` 和 `start.bat`。macOS 或 Linux 依次执行 `bash setup.sh` 和 `bash start.sh`。打开 [本机工作台](http://127.0.0.1:8000)。首次启动时在本地数据库中增加保存草稿和请求状态的表。旧任务有完整结果表即可浏览。
5. 默认 `v0.5 (default)` 沿用原版的 DM Sans 正文、Manrope 标题和 Arial 回退顺序。不同电脑会根据本地字体显示。在 Quick guide 的 Workspace font 中选择 `Arial` 可优先使用 Arial，偏好保存在当前浏览器。三维画布上的残基文字单独绘制。

## P2 查文献

在 Explore proteins 输入 accession，例如 P04406。点 **Look up gene in UniProt** 可核对物种、蛋白名称和基因符号。也可直接填写检索词。点击 Matched comparisons 表里的条件名切换对比。高亮行是将要加入报告或提交给 Agent 的那一行。切换同一 PQE、同一成员的处理条件会保留本次文献勾选。

| 目的 | 任务对话命令 |
| --- | --- |
| 蛋白背景 | `/pubmed GAPDH protein` |
| 功能或调控 | `/pubmed GAPDH function` |
| 热稳定性、TPP、CETSA 或 thermal shift | `/pubmed GAPDH thermal` |
| G2 位点及其常见编号写法 | `/pubmed EGFR N361` |

**Review search terms** 可以先检查检索式。**Search PubMed** 启动查询，面板最多展示 8 条，命令默认返回 5 条。**Draft in chat** 只填入命令，用户发送后才检索。PubMed 标题与摘要含有相关词时，该蛋白也可能只是实验对照。点击 **View abstract** 查看摘要，核对研究对象、物种、处理条件和直接证据。

文献默认不勾选。逐篇勾选或点击 **Select all**，使用 **RIS** 或 **BibTeX** 导出。面板排除已标记撤稿的条目。同题名的 PMID 会保留并提示核实，避免把预印本和期刊版重复计为独立证据。点击 **Save selection** 后，选择与检索记录随本次运行保存。更新同一条目使用 **Update selection**。

工作台内置只读 PubMed MCP，不需要模型密钥。外部客户端可用安装后的项目 Python 启动 `pubmed_server.py`，调用 `search_pubmed(gene="GAPDH", scope="thermal")` 可省略 site。完整的 stdio 配置见 `docs/SITE_EXPLORER.zh-CN.md`。

## G2 查看结构

1. 在 Explore sites 选择位点组和候选。点击 **Load UniProt & structure list**。查看基因、物种、序列位置和注释，尤其注意同组多候选与异构体。
2. 选择实验 PDB、手动 PDB 编号或 AlphaFold DB，点击 **View 3D**。实验结构核对链及作者残基编号，预测结构显示 pLDDT。示例 EGFR P00533 的 N361 映射至 1IVO A 链的 ASN 337。结构坐标和检索结果均不能独立证明本次样品的糖基化占有率、结合或因果关系。
3. 切换整链概览和局部视图，拖动旋转、滚轮缩放。**Full view** 放大查看，**Radius** 调整邻域范围。背景、标签和字号均可调整。导出当前 PNG、双视图 Figure pair，或用 Export record 保存来源记录。
4. 关闭后，在同一任务和运行中用 Explore sites 再次打开，保留当前筛选、候选、视角和查询结果。点击其他行、切换任务或运行、刷新页面会重新加载上下文。需要长期保存的视角和文献请使用 Save selection。已保存的结构是静态图，重新检查坐标仍需加载结构。
5. AlphaFold DB 元数据可访问时，坐标文件仍可能下载失败。可通过 **Use a downloaded AlphaFold DB model** 导入匹配的单体 mmCIF，未压缩文件上限 8 MB，仍需先核对 UniProt 参考序列。

## 自定义报告

**v1.0.0 的模型试写**　选择语言、条目和图件，等 Saved 后打开 **Draft with model**。也可直接选择某个条目的 Draft interpretation、Draft structure、Draft literature 或某张图的 Draft figure legend。选择 **Preview evidence** 核对数字、来源与目的地址，再点 **Send to model**。逐段编辑，勾选并点 **Accept selected**，只将选中的段落加入当前草稿。手写内容独立保留。见[完整操作、数据边界和撤销](V1.0.0.zh-CN.md)。

在 Results 点击 **Custom report**，或在浏览器中点击 **Report**。每个运行独立保存一份可编辑草稿。可以填写标题、作者、摘要、逐条备注和讨论，选择中英文模板，勾选或移动概览、候选、分析图、参考文献与方法章节，挑选分析图，调整候选顺序。语言切换只处理模板，保留原始题名和用户输入。方法部分沿用运行冻结的参数。

- **预览与导出**　右侧实时预览。**Export HTML** 将选中的图嵌入文件，下载后可离线阅读。用 **Print / PDF** 调用浏览器打印对话框，选另存为 PDF。打印前核对分页。引用按 PMID 去重，RIS 和 BibTeX 仅导出已纳入条目的文献。
- **保存与恢复**　看到 Saved 后再关闭页面。草稿存放在本地服务的 SQLite 中，上限 12 MB。多标签页冲突时不会覆盖较新的版本，先导出当前副本，再重新打开。建议在每次正式分享前另存一份 HTML。
- **可追溯性**　条目保留处理条件或参考 PQE、统计指标、原表与记录行。选中的结构与文献附带来源。自定义报告独立于自动事实报告及其历史版本。原始 CSV、统计结果和原始结果压缩包保持不变。

## Agent 和联网

**Agent activity** 显示当前请求、完成耗时或失败状态，展开可检查操作步骤。失败后点击 **Retry message**。**Execution trail** 独立显示所选运行的实际执行阶段。Inputs 的实验设计检查只涉及设计资料，不能用来判断文献请求是否成功。

**Ask Agent** 先生成可检查和移除的单次附件。后端核对用户、任务、运行、原表和成员，从原 CSV 重读统计量。文献只接收该次检索中明确勾选的 PMID，结构只接收匹配的已核验元数据。临时凭据最多有效一小时，服务重启或记录被清理后需重新查询。默认本地只读核对。主动勾选模型选项后，本次问题和证据摘要可发往已配置的模型服务。附件不包含整表、FASTA、坐标或摘要全文，不能触发参数修改或启动分析。该回合留在本地对话记录中，不自动带入后续模型上下文。

**Check services → Check now** 用固定公开示例检查 UniProt、PDBe、AlphaFold DB 和 PubMed，展示各自状态与耗时，结果缓存 60 秒。实际查询会发送相应公开标识或检索式。设置 `REFINEDTPP_ONLINE_LOOKUPS=0` 后重启可关闭后端的这些查询，模型和浏览器外链另行控制。

## 本版边界

本次保留既有 CV 参数与原始结果，没有增加 CV 展示或新的统计门槛。热稳定性预测、多细胞系数据库、RAG 和子 Agent 留待后续版本设计。本次验证覆盖 Linux 环境和本地模拟服务。真实 Windows、macOS 和付费服务仍需核验。详见包内 `docs/VERIFICATION_1.0.0.json`。
