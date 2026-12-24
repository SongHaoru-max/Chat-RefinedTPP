# Chat-RefinedTPP v1.0.0 模型配置

请保留 .env 中已配置的 RSCRIPT 路径。已有 .env 时直接编辑，避免覆盖。装好 R 和 limma 后，无需模型也能上传、预检、运行分析和下载。要连接模型，将根目录 `.env.example` 复制为 `.env`，填写自己的密钥，停止服务后重新运行 start.bat。不要修改 backend/assistant.py。

```dotenv
REFINEDTPP_ENABLE_LLM=1
OPENAI_API_KEY=填写自己的密钥
OPENAI_BASE_URL=https://api.deepseek.com
OPENAI_MODEL=deepseek-flash
REFINEDTPP_MODEL_PROTOCOL=auto
REFINEDTPP_THINKING=enabled
REFINEDTPP_REASONING_EFFORT=high
```

上面的模型名来自项目示例。请按账户实际可用的 API 模型 ID 和基础地址填写。示例名称不锁定供应商内部版本，程序不会自动切换服务。

`auto` 对 DeepSeek 官方地址使用 Chat Completions，对其他地址使用 Responses。其他 Chat 服务设置 `REFINEDTPP_MODEL_PROTOCOL=chat`；Responses 服务设置 `responses`。Base URL 不附加具体方法路径；OpenAI-compatible Responses 示例为 `https://api.openai.com/v1`。

## v1.0.0 自定义报告

沿用同一套服务配置，模型需能按提示返回指定键的 JSON 对象。建议先在任务中完成 Test model connection，然后用一条可公开的记录测试 Results → Custom report → Draft interpretation。预览显示服务主机、模型名、协议与实际证据。自定义报告写作每次需要点 Send to model，与 Inputs 的自动模型解读开关相互独立。详细步骤见[自定义报告](V1.0.0.zh-CN.md)。

若返回了不支持的段落、错误语言或超出证据的数值，界面会提示重新生成或手工编辑。服务错误、取消等待或超过预览期限后需再次预览。客户端停止等待无法保证供应商中止计费。模型回复、作者留言、任务聊天记录不会作为下一次自定义报告模型请求的证据。勾选摘要时，仅在点击预览后请求指定 PMID 的摘要。

## 普通模式与思考模式

DeepSeek 官方 Chat 接口支持 `thinking.type=enabled/disabled`。环境变量设置默认模式；任务聊天输入框上方 Reply mode 可选择 Standard 或 Thinking。思考强度配置 low/high/max，默认 high。其他服务不发送 DeepSeek 专用参数，使用 Standard 和 `REFINEDTPP_THINKING=disabled`。当前开关仅适配 DeepSeek 官方 Chat，不代表已支持所有模型的推理参数。

后端拼接流式 reasoning_content 和工具参数分片，保存完整的新对话轮次，包括没有调用工具的助手消息，并在后续请求完整回传。历史按完整轮次保留最近四轮，不截断某个工具调用链；切换模型、地址、模式或强度使用独立的协议历史。旧聊天记录仍在界面可见。供应商思考字段保存在本机数据库中供协议回放，界面只显示“Thinking”状态，不把它当结果证据。规则、预检和分析脚本不读取这些字段。

Chat 请求直接提供当前任务证据，不伪造模型未生成的工具调用。模型可按需调用已授权的任务工具，不发送强制 tool_choice。模型请求超时会报错，不改变本地统计结果。

## 检查连接与任务行为

登录后进入任务的 Learn，点击 Test model connection；这只验证当次模型请求。再发送“检查输入，告诉我已保存的 CV 阈值”，确认工具返回与实际任务一致。Thinking 模式还应验证连续两轮对话、工具调用和切换历史运行。无实际供应商密钥的协议模拟测试不等于真实连接验收。

Agent 读取已保存配置，选中历史运行时读取该运行的冻结结果；未保存的参数只是草稿。Apply proposal 只更新草稿，仍需保存；执行分析仍需在界面确认。

发送给供应商的上下文可能包含最近完整对话轮次、条件名、预检摘要、冻结配置、元数据和结果表片段（最多20行、40列，每格250字符）。原始 CSV/FASTA 不作为全文附件发送。入门需求对话在启用模型后也发送给该供应商；未启用时使用明确标注的本地规则引导。密钥只由后端读取，错误信息遮盖密钥及 Bearer 字符串。

聊天与报告共享全局最多两个模型请求；同一任务最多一个聊天请求。分析与绘图各使用一个独立进程队列。

官方协议依据：https://api-docs.deepseek.com/guides/thinking_mode 和 https://api-docs.deepseek.com/guides/tool_calls 。


## v0.3.2 fix1 配置诊断

Learn 中的 Model configuration 会显示程序实际查找的 .env 路径、文件是否存在、模型开关、密钥/模型名是否已设置。不会显示密钥内容。若发现 .env.txt，会明确提示改名；若系统/启动进程环境变量覆盖文件，会列出变量名。

保存 UTF-8 .env 后，可点 Reload configuration 再点 Test model connection，不必为这一步修改后端源码。有活动模型请求时暂不能重载。启动进程已显式设置的环境变量保持优先级；这种情况需修正系统/启动配置并重启。重载会同步工作台模型模式；新注册/旧账户均可使用。思考参数或地址无效时仍需按具体接口错误排查。

“Model mode is not configured”说明本地启用条件未满足，并非已经收到 DeepSeek 鉴权失败。依次检查 REFINEDTPP_ENABLE_LLM=1、OPENAI_API_KEY 非空、OPENAI_MODEL 非空、.env 是否位于 start.bat 同一层、扩展名是否真实为 .env。不要把密钥发到聊天中。


## 报告和 Agent

LangGraph 在本机运行，不需要另配 LangSmith key。程序不会自动开启追踪服务。任务对话可读取实验设计及选定运行的图表来源；运行仍须通过审阅卡片确认。Generate model interpretation 是单独的外部请求，默认不会在分析完成后自动调用模型；仅当用户事先开启Inputs中的自动模型解读并确认运行时，新运行完成后才自动排队。模型关闭、超时或解释失败时，完整事实报告不受影响。Responses 协议也保存完整工具轮次供后续回放。

## 后台报告

事实与模型报告都在独立后台队列中生成，网页请求不长时间等待。模型报告等待事实报告和绘图结束，并受共享模型并发限制。取消、超时、失败可单独重试；不会重跑科学分析。重启不自动重试中断的模型调用，以避免无提示的再次计费。报告使用开始执行时的后端模型配置，成功记录实际模型及来源运行。引用检查仅验证报告使用的E编号存在，不保证结论正确。

Agent新增整表汇总、结构化设计建议和报告排队工具。整表汇总在本机确定性执行，仅有界摘要和结果片段进入模型上下文；不发送整个原始输入文件。参数/实验设计建议仍需用户明确应用。

## 报告与聊天语言

模型报告默认English；中文仅在Results或自动报告语言设置中显式选择。任务聊天按当前输入语言回复，报告语言独立保存。无需更换API key或改变DeepSeek thinking模式来切换报告语言。创建任务或重新开始实验会清理欢迎页活动模型历史，已有任务历史不变。


## 独立的结构和文献功能

PubMed MCP 无需模型 API Key。可选设置 NCBI_EMAIL 和 NCBI_API_KEY。设置 REFINEDTPP_ONLINE_LOOKUPS=0 并重启可关闭这两项后端联网功能。外部 MCP 客户端的配置示例见 [位点与文献指南](SITE_EXPLORER.zh-CN.md)。
