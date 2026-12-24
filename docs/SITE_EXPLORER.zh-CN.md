# Chat-RefinedTPP v1.0.0 结构映射和 PubMed MCP

工作台的整体操作见 [工作台指南](WORKBENCH.zh-CN.md)。主界面保留 Inputs、Parameters、Results 和 Learn。P2、G2 的科学脚本、检验、BH 校正、命中判定和分析报告流程沿用原版。位点注释、坐标与文献独立于统计输出。

## 首次安装与旧版升级

1. 停止正在运行的旧版服务。如果要保留历史任务，先完整备份旧版的 `data` 目录及自己的 `.env`。旧版 backup 脚本单独备份 SQLite，原始输入和运行结果需要另外保留。
2. 将新包解压到新的可写目录。需要 Python 3.12+、R 和 Bioconductor limma。已装好旧版的电脑可以沿用 R 和 limma。新版本增加 Gemmi、MCP Python SDK 和 defusedxml，需要重新执行安装步骤。前端已经构建，日常使用无需 Node.js。
3. 如有需要，把 `.env.example` 复制成 `.env`，填写原来的 RSCRIPT 和可选模型设置。迁移历史时，将备份的完整 data 副本放入新目录。若设有 REFINEDTPP_DATA_DIR，确保指向副本。升级前不要让两个版本同时读写同一目录。
4. Windows 先运行 `setup.bat`，通过检查后运行 `start.bat`。macOS / Linux 依次执行 `bash setup.sh` 和 `bash start.sh`。打开 [本机工作台](http://127.0.0.1:8000)。安装 R 和 limma 的命令及原统计方法见包内 `docs/LIMMA.zh-CN.md`。
5. 先用 Learn 试用公开示例。已有完整结果表的运行可以直接查看，不用重新跑 limma。旧版结果缺表或字段不兼容时请查看原 CSV。

## 两分钟试用

打开任意任务，在 **Learn → Open site explorer** 中使用默认示例 EGFR，UniProt P00533，N361。此处与任务结果分开，可随时改成别的蛋白和位点，再点击 **Set reference**。

1. 点击 **Load UniProt & structure list**，核对基因、物种、序列长度和红色标记的残基。
2. 从 PDB 候选中选择 **1IVO**，点击 **View 3D**。也可以选 **Enter PDB ID…** 手动输入编号。按作者编号，UniProt N361 映射到 1IVO 的 ASN 337。切换 A 和 B 链可检查两份坐标的差别。只有 A 链在该位点记录了符合本工具识别条件的 NAG 连接。没有显示糖残基不能说明样品中的该位点没有糖基化。
3. 拖动旋转，滚轮缩放。**Overview** 查看整条映射链，**Site · 5 Å** 用细棒标出该链 5 Å 内的邻近残基。橙红色标记目标残基，青绿色代表在坐标文件中识别到与所选 Asn 相连的糖残基。可用 **Label** 开关编号。用 **Radius** 调整邻域，用 **Full view** 放大。
4. 点击 **Search PubMed**。如果希望先检查实际检索式，展开 **Review search terms**。EGFR N361 的检索可用于检查同标题文献提示。数据库随时更新，条数可能改变。
5. **PNG** 导出当前视角。**Figure pair** 按当前旋转角度重新取景，以 2400 × 1280 像素并排导出单链全景和所选半径的局部。**Export record** 保存 JSON，包括选中行、候选集合、来源、坐标文件 SHA-256、链号、映射、查询条件、检索时间和当前返回的引文。导出不含坐标正文和完整 FASTA。报告、原 CSV 和原始压缩包均不会被写回。

## 从实验结果出发

| 入口 | 操作 | 读图时的统计单位 |
| --- | --- | --- |
| G2 → Results → Explore sites | 搜索 SG、UniProt accession、位点或冻结 FASTA 中的 GN 基因名。可筛选显著条目和多候选条目。 | Site Group。组内所有候选共享检验，切换候选不改变定位证据或显著性。 |
| P2 → Results → Explore proteins | 点击处理条件并选择 PQE 成员，按基因名或 accession 查蛋白背景、功能和热稳定性文献。 | 指定处理对比内的 PQE。P2 不产生位点级统计结果。 |
| Results → Find outputs | 按路径或名称过滤文件。打开 G2 的 14 号或 P2 的 11 号显著性表，点击 Inspect。 | 直接跳至对应运行、表和行。关闭后可回到原表。 |

结果页显示原表的 ΔRm、显著性标记和所选指标。蛋白质组的多成员 PQE 与糖位点的多候选 SG 具有不同含义。结构上能看到某个候选，只说明对应坐标可用。图中未显示的相互作用伙伴、缺失片段、其他构象及其他链可能影响解释。

## 结构来源与失败处理

- **UniProt** 使用从 1 开始的全长参考序列编号。G2 会核对运行时 FASTA 与当前序列。遇到序列差异、重复 accession、残基不一致或找不到精确异构体时停止映射。不会自动把异构体换成 canonical。序列条标注选定的结构域、区域、信号肽、跨膜区和糖基化位置。下方列出与当前位点重合的受支持注释与关联 PMID。
- **实验 PDB** 按 UniProt 报告的覆盖区间整理候选，优先显示单残基注释引用的条目。以 PDBe 更新版 mmCIF 的逐残基 SIFTS 数据核实 accession、位置、氨基酸和实际 Cα 坐标，保留作者链、编号与插入码。使用模型 1、正占有率和主要构象（空、A 或 1），展示选中链。无映射、突变、未解析或响应超过 30 MB 时请更换条目。仅识别具有明确 ASN ND2 共价连接和受支持糖残基代码的糖链，不补建缺失原子。
- **AlphaFold DB** 通过预测 API 获取匹配的单体模型及坐标链接，校验覆盖区间和模型序列。预测默认按 pLDDT 着色，目标位点另行突出。深蓝 >90，浅蓝 70–90，黄 50–<70，橙 <50。低分区域的精确空间排布需谨慎解释。预测模型本身不提供糖链占有率。
- 若自动下载坐标失败，在下拉框选择 AlphaFold DB 后展开 **Use a downloaded AlphaFold DB model**，导入未压缩的 AlphaFold DB 单体 .cif（上限 8 MB）。此路径仍需先获取 UniProt 参考序列。文件仅由本地服务解析，不保存到运行目录。普通预测文件、缺少 AFDB 元数据的自定义结构以及任意本地 .pdb 文件不在支持范围内。查看器需要浏览器 WebGL 支持。

## PubMed MCP 和 Agent

本项目内置只读 MCP 服务，通过 NCBI E-utilities 查询 PubMed。工作台通过 MCP 客户端调用同一服务，也可用 stdio 供其他客户端使用。无需额外的语言模型或付费模型密钥。

- **Exact residue** 检索一个基因名或 accession，加单字母、三字母及空格、连字符等位点写法。例如 N361、Asn361、Asn-361 和 Asn 361。范围为题名与摘要，大小写和分词由 PubMed 处理。优先用正确的基因名，必要时手动尝试别名。检索不会自动假定不同编号等价。
- **Protein + glycosylation** 和 **Protein background** 分别扩大至糖基化主题或蛋白背景。位点检索没有结果时可自行切换。UniProt 特征引用另列，不能和检索返回的条数相加。
- 面板显示按相关性排序的前 8 条。可点 PMID 对应题名打开原文记录。若两个标题经规范化后相同，会提示可能来自同一研究，仍保留两个 PMID。题名或摘要中的位点命中不能替代对物种、蛋白身份、编号体系及实验依据的核查。检索失败会明确报错。
- **Draft in chat** 只预填草稿。蛋白级检索可发送 `/pubmed GAPDH thermal` 或 `/pubmed GAPDH function`。位点检索可直接发送 `/pubmed EGFR N361` 或 `/pubmed EGFR N361 glycosylation`。本地规则和模型模式都支持这一命令，默认最多 5 条。模型模式还可要求“请查一下 EGFR N361 的 PubMed 文献”，位点查询要在当条消息中明确基因名和位点。需要查询蛋白背景时可写“查询 GAPDH 蛋白的文献”。普通问答不会把整张表发往 PubMed。

在包根目录下，Windows PowerShell 使用 `.\.venv\Scripts\python.exe -m backend.pubmed_mcp`，macOS / Linux 使用 `.venv/bin/python -m backend.pubmed_mcp`。stdio 模式由 MCP 客户端启动并通过标准输入输出交互。工作台内使用时无需手动启动。若客户端没有工作目录选项，请按下面的示例使用绝对路径，并将参数改为自己解压后的实际位置。

~~~json
{
  "mcpServers": {
    "refinedtpp-pubmed": {
      "command": "D:/Chat-RefinedTPP/.venv/Scripts/python.exe",
      "args": ["D:/Chat-RefinedTPP/pubmed_server.py"]
    }
  }
}
~~~

提供 `search_pubmed(gene, site, scope, limit)` 和 `fetch_pubmed(pmids)`。scope 可选 site、glycosylation、protein、function、thermal。P2 推荐后三项，调用时可省略 site。例如 `search_pubmed(gene="GAPDH", scope="thermal")`。外部客户端单次最多查询 10 条。NCBI 的请求间隔在每个本地进程内分别控制，共用出口的多个实例仍需要统筹请求频率。

## 联网与隐私

分析、事实报告和本地结果浏览继续支持离线运行。仅在点击相应按钮、发送查询命令或明确要求模型查文献时访问指定服务。Check services 使用固定公开示例检查服务状态。UniProt、PDBe 和 AlphaFold DB 收到选定的公共标识，NCBI 收到检索式、需要回查的 PMID 及配置的工具信息。联网服务也能看到请求 IP。位点查询可能透露研究关注对象。模型功能沿用原有隐私设置，启用时，任务对话及模型调用的工具结果可发送至所选模型提供商。对话会保留在本地任务历史。

在 `.env` 设置 `REFINEDTPP_ONLINE_LOOKUPS=0` 并重启可关闭后端结构和文献联网，不影响原有模型开关。手动点击外部网站链接仍会打开浏览器。可选设置 `NCBI_EMAIL` 和 `NCBI_API_KEY`，对外部署前请核对 [NCBI 使用要求](https://www.ncbi.nlm.nih.gov/books/NBK25497/)。公开结构记录和坐标可在进程内短时复用，不修改冻结的运行文件。

## 参考及引用

展示方式参考 [PhosphoSitePlus](https://www.phosphosite.org/psp/about) 的位点、结构域及文献组织方式和 [UniProt 特征注释](https://www.uniprot.org/help/sequence_annotation)。本版不抓取或分发 PhosphoSitePlus 数据。结构及文献来源见 [PDBe SIFTS](https://www.ebi.ac.uk/pdbe/docs/sifts/index.html)、[PDBe 更新版 mmCIF](https://www.ebi.ac.uk/pdbe/news/sifts-data-now-included-pdbe-mmcif-files)、[AlphaFold DB](https://alphafold.ebi.ac.uk/faq)、[NCBI E-utilities](https://www.ncbi.nlm.nih.gov/sites/books/NBK25501/) 和 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)。示例使用 [EGFR P00533](https://www.uniprot.org/uniprotkb/P00533/entry) 与 [PDB 1IVO](https://www.rcsb.org/structure/1IVO)。用于论文时请核对原始记录、版本和相应引用。
