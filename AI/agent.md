# AI 助手（后端）

> **速查**
> - 职责：内置对话助手的 Harness、服务端权限、对话存储、OMRS 工具与按运行撤销
> - 入口：`omrs/agent/runtime.py`（运行时与接口实现）、`omrs/agent/loop.py`（通用循环）、`omrs/agent/tools/`、`omrs/llm/`
> - 不变量：权限规则写在服务端；聊天与审核中心共用持久决定；手动/滞留/危险共用审批；送审可脱离模型运行执行；写锁不覆盖模型思考和等待
> - 必跑测试：`tests/test_agent_permissions.py`、`tests/e2e/assistant_permissions.py`、`tests/test_agent_loop.py`、`tests/test_llm_responses.py`、`tests/test_agent_tools.py`、`tests/app/assistant.test.mjs`、`tests/e2e/assistant.py`、`tests/e2e/assistant_responses.py`
> - 相关：`AI/frontend/assistant.md`、`AI/ledger.md`（写入来源、正文入账）、`AI/api.md`（并发与写锁）、`AI/security.md`、`AI/data.md`

共享草稿读取可以返回MCP来源SVG块的标题、哈希与纸面元信息，不把它伪装为缺失IMG来源；入库审批快照保留配图预览和检查信息。内置助手 `create_draft` 可直接提交 `svg` 块；MCP新题的SVG输入见`AI/mcp.md`。

## 1. 组成与数据流

只读 `list_sessions` 的状态筛选支持 `active`、`paused`、`completed`，暂停计划仍返回固定条目与真实反馈进度；暂停和恢复操作由网页提供，助手没有新增写工具。暂停计划由领域事务拒绝新增反馈，已有回执仍可复用。列表与详情另提供互斥处置计数、可结单标记和结单快照，详见 `AI/api/queries.md`。

一条消息的路径：`POST /api/agent/message` → `AgentRuntime.post_message` 建运行（run）、存用户消息、起后台线程并立即返回 `run_id` → 线程里 `AgentLoop.run` 反复请求模型、执行工具 → 每一步经 `Run.emit` 追加事件 → 浏览器用 `GET /api/agent/events?run=&after=N&wait=20` 长轮询取增量。每条事件发出前写入 `agent.db.run_events`，运行结束后落盘回执并移出内存，之后打开对话分页从库里重放；序号在活动、完成与重启之间不改变。

分层：`omrs/llm/` 只管协议（与 OMRS 无关）；`omrs/agent/loop.py` 是通用循环，只依赖「客户端、工具注册表、钩子、事件发射器」四个接口；`omrs/agent/runtime.py` 的 `Hooks` 把 OMRS 的权限、写锁、写入来源接进钩子；`omrs/agent/tools/` 把领域函数包成工具。同一 Vault 一个运行时单例（`get_runtime`），服务启动时把上次遗留的运行标为中断（`reason=interrupted`）。

首次取得运行时按生命周期租约 → 业务写锁 → 单例锁初始化，已有实例直接读取，避免中心首次批准与初始化反向等待。`GET /api/agent/status` 只读配置及已有实例的活动摘要，不创建数据库或初始化运行时，写锁繁忙时仍可读取状态。

### 附图（`omrs/agent/images.py`）

`POST /api/agent/message` 可带 `images`（图片 data URL 或 upload_ref 数组，≤6 张，PNG / JPEG / GIF，单张解码后 ≤8MB）。图片经 `drafts.add_image` 存进 `错题/.omrs/drafts/images/`，本对话内编号 IMG-n（同一张图沿用旧编号）；JPEG 入库时按主图标记清除相册尾数据或补结束标记，保留编码像素；旧图送模型前也临时整理。用户消息存为 `{"role":"user","content":text,"_images":["IMG-1",…]}`，`agent.db` 里不存图片本体。任何一张不合格，整条消息 400，不建运行；运行中带图插话 409。

运行开始（`run.start` 之后、进入循环之前）由 `expand_images` 按 `agent_vision` 把附图展开到送给模型的副本里：
- **开**：从最新往前数，最近 4 张（`MAX_VISION_IMAGES`）以图片内容块发给主模型，用户消息 `content` 变成内容块数组；通用消息为 `image_url`，Responses 客户端转换为 `input_image`。更早的换成「[IMG-n 已省略，需要时调 describe_image]」。
- **关**：逐张调 `ai_assist.transcribe_image`（`ai_model_extract` 模型），转述按 sha256 + 模型缓存在 `drafts.db`；渲染成「[IMG-n 转述]」文本拼进用户消息，每张截断 3000 字。调用前后发 `image.transcribe` / `image.transcribed` 事件；失败不终止运行，写入「[IMG-n 转述失败：原因。可调 describe_image 再试]」。

图片转述与 `describe_image` 调用 `ai_assist.py`，遵循「设置 → AI 识别」的 `ai_thinking`；这不改变主 AI 对话模型的思考行为。

`estimate_tokens` 对内容块数组只计文字，每张图按 1000 估（只影响界面用量计）。真实转述调用另发 `usage.aux`，按运行、图片引用和 SHA 归属；本地转述缓存命中没有新模型请求，不计作供应商 prompt cache。`describe_image` 的用量按运行和工具调用 ID 归属。

## 2. 配置

`config.json` 的 `agent_*` 键（`GET /api/config` 不回显密钥，只给 `agent_api_key_configured`）：`agent_enabled`（总开关，默认关）、`agent_base_url` 与 `agent_api_key`（留空回退 `ai_base_url` / `ai_api_key`）、`agent_model`（必填，不回退）、`agent_compat`（`custom` / `openai` / `dashscope` / `deepseek`）、`agent_compat_overrides`（可选，覆写单项兼容开关）、`agent_max_output_tokens`（每轮模型请求的最大输出 Token，默认 10240，范围 1–65536；新运行开始时读取，仍受服务商限制）、`agent_limits`（`rounds` / `calls` / `writes` / `concurrent`，只能调小）、`agent_debug_log`（请求与响应原文写 `错题/.omrs/logs/agent-llm.jsonl`，不含密钥）、`agent_vision`（主 AI 支持图片，见 §1「附图」）。校验在 `omrs/agent/config.py` 的 `validate_agent_config`。

`agent_compat=openai` 使用 `omrs/llm/responses.py` 的 Responses 客户端；`custom` / `dashscope` / `deepseek` 使用 `omrs/llm/openai_compat.py` 的 Chat Completions 客户端。两者都返回统一的模型结果，连接测试、主对话与图片直传探测按所选协议请求。AI 识别、图片转述和 `describe_image` 仍使用独立的 Chat Completions 识图配置。

兼容差异写成数据（`omrs/llm/compat.py`）：Chat Completions 的思考增量字段、带工具调用的 assistant 是否回传思考、工具结果是否带 `name`、输出上限字段名、是否发 `stream_options.include_usage`；Responses 的 `responses_reasoning_summary` 控制是否主动请求推理摘要。两种协议共用 system / developer 角色、工具 schema 的 `strict` 与上下文窗口估算。覆写兼容参数不会切换协议。

Chat Completions 流必须收到已知 finish_reason 或显式 [DONE] 才视为结束。提前 EOF、非法 JSON 和未知结束原因返回 error，AgentLoop 不执行该轮工具，length 仍按截断处理。

主模型通过 `omrs/llm/transport.py` 登记已建连的 socket。响应头、正文及错误体均可中止。代理、证书和超时沿用 urllib；建连、TLS 握手和图片转述独立等待。`tests/test_llm_chat.py` 覆盖两种协议。

### Responses 协议

基础地址自动补 `/responses`，已填完整 `/responses` 时原样使用，已填完整 `/chat/completions` 时替换末尾路径。请求使用 `input`、`max_output_tokens` 和平铺的 function 工具；显式 `strict:false` 保留现有工具可选参数语义，只有兼容覆写开启时才用 strict。附图转换为 `input_image`，工具结果转换为按 `call_id` 绑定的 `function_call_output`。

请求固定 `store:false` 并要求 `reasoning.encrypted_content`，不依赖远端保存的会话或 `previous_response_id`。原生 output（正文、工具调用和加密推理项）随助手消息保存在 `_response_items`；下一轮和重新打开的对话原样回传，避免重复拼接正文或遗漏推理上下文。旧 Chat Completions 消息在发送时转换；切回其它选项时兼容客户端忽略此扩展字段。

默认附 `reasoning:{summary:"auto"}` 请求推理摘要，不调整推理强度。已知非推理模型（`gpt-3.5`、`gpt-4`、`chatgpt-4o`、`gpt-5-chat` 前缀）略过该参数；使用非推理模型别名或不支持摘要的网关时，可在 `agent_compat_overrides` 设 `responses_reasoning_summary:false`。显示内容以供应商实际返回的摘要为准。

每个对话请求带稳定的 `prompt_cache_key`，按 Vault 规范路径、对话 ID 与模型做哈希，不发送路径明文或密钥；跨工具轮次、下一次用户消息和服务重启保持一致。运行时去除存储元数据时保留 `_response_items`，由协议客户端展开，维持原生输入前缀。缓存命中仍取供应商 `input_tokens_details.cached_tokens`，键和相同前缀不保证上游命中；题库词表、模型或历史内容变化可能改变可复用前缀。连接测试没有对话缓存键。

SSE 按 Responses 事件解析文字、拒答、推理摘要与工具参数增量。摘要按输出项和 `summary_index` 分段，段间保留空行；`reasoning_summary_text.done`、`reasoning_summary_part.done` 与 `output_item.done` 可补齐尚未显示的尾部，不重复追加同一段。推理完成项中的摘要和加密上下文优先保留，终态清空摘要或省略推理项时不丢掉已收到的内容。非标准推理项可回退到 `content` / `text`；`phase=analysis/commentary` 的 message 进入思考通道，原生项仍保留用于续轮。供应商没有返回可读文本时不从加密内容生成摘要。

只在 completed 终态后执行完整工具调用。终态 output 缺失或为空时，按原顺序恢复已收到 `output_item.done` 的完整项；存在未完成项、只有参数片段，或非空终态遗漏已发出的工具调用时返回响应不完整错误。正文以完整终态为准。`max_output_tokens` 截断走原循环的 length 分支；供应商失败、其它不完整终态、非法事件或终态前断流不执行残缺工具。中止复用连接关闭与 abort 契约。

开启 `agent_debug_log` 后，每次 Responses 流式请求在既有日志中额外追加一条 `kind=responses.stream` 诊断。只记录白名单事件类型计数、摘要增量／完成项／终态／最终保留内容的字符数、终态标识、输出与推理 token、文本差异次数及中止状态；不额外记录正文、工具参数或加密内容。正常完成、断流和中止都会收尾记录，可用各阶段长度判断摘要缺失的位置；诊断不改变模型请求参数或生产配置。

请求日志默认关闭。开启后经 `omrs/log_utils.py` 完整追加JSONL，单文件8MiB、最多3份轮换备份，新文件0600；超限的单条请求或响应用`truncated:true`、`original_bytes`与省略说明代替正文，不截断JSON或修改发往模型的内容。目录锁串行化线程及独立进程；写入、轮换或清理失败只发节流的固定中文警告，不改变模型调用结果。容量规则与边界见`AI/data.md`「日志文件」，回归用`tests/test_logging.py`。

### 测试用假模型

进程环境变量 `OMRS_AGENT_FAUX_SCRIPT` 指向脚本文件时，运行时一律改用 `omrs/llm/faux.py`，模型名显示为 `faux`，配置接口不能开启它。脚本格式与模板见该文件文档字符串；测试脚本在 `tests/fixtures/agent_faux.json`。

## 3. 权限

| 级别 | 工具 | 服务端行为 |
|---|---|---|
| read | 词表、搜题、读题、概况、推荐、Session、看图追问、查草稿 | 自动执行 |
| prepare | 加载工具组、分片准备标记整理、准备提醒素材、作业帮搜题与候选预览 | 自动执行、计调用预算，不产生业务待审或业务写预算 |
| rev | 建草稿、按版本修订或丢弃草稿、建聊天练习卡、提交或查录入任务 | 自动执行，记录业务动作；有实际写入才增加写入计数，不进学习 Ledger |
| confirm | 建正式复习 Session、打标记、改题目 / 答案 / 错因、改知识点、移动、停用、恢复、记录反馈、独立创建分类，以及确认模式下的草稿入库、整批标记定义管理与归类 | 按对话权限模式等待人工决定、送审或自动批准；正式写入可按运行撤销，独立分类除外 |
| 不提供 | 删除题目、改设置和 PIN、备份恢复、重启、源码导出 | 没有工具 |

确认码绑定原 run、工具、operation_id、revision 与有效内容摘要。调用先在 `ai_review.db` 登记意图，再准备前后对照或预计影响；无效提案记失败并交还模型。手动等待 10 分钟（`CONFIRM_TTL_SECONDS`），期间不持写锁。批准先持久化到统一库，再唤醒唯一原 `PendingConfirm`；正式执行前仍复核身份与快照。手动超时移交审核中心，拒绝或中止交还原模型；普通重启保留长期提案，不重新唤起旧模型。整库恢复仍废止全部未终结审批。

审核中心可以人工修订待审正文或知识点提案，只限原题目、原字段范围。原请求摘要用于重试，保持不变；有效 payload、摘要与 revision 随修订更新。旧聊天票据失效；仍在聊天等待时不延长截止时间，已送审提案保持长期待审。助手执行保存的有效补丁，追加文字已在申请时转换为最终内容，执行时不再重算。审核状态和既成事实的原生回执说明见 `AI/ai-review.md`。

权限模式由 `omrs/agent/permissions.py` 管理，只能通过已授权 Web 页面设置，模型工具没有切换模式能力。每个对话保存 `permission_mode`，新对话和旧库迁移默认 manual，刷新恢复所选模式。

| 模式 | 确认级请求 |
| --- | --- |
| manual（手动） | 聊天确认/拒绝；也可主动送审；等待 10 分钟后自动送审 |
| hold（滞留） | 原提案直接移到审核中心，聊天继续 |
| danger（危险） | 服务端自动批准全部确认级请求，再走原执行链；决定标记 permission_mode/danger 和模式设置来源 |

切到滞留会移交本对话尚未决定的请求；切到危险会批准本对话尚未决定的请求。已完成决定不改写，切回手动不把中心提案拉回聊天。送审保持同一 operation_id、revision、摘要、actor、snapshot 和 generation，expires_at 置空。送审初始回执返回 pending_review=true、executed=false，不执行业务也不宣称完成；每项送审预占一次写预算。若中心在聊天收尾前已处理，返回实际审核状态与回执，迟到超时收尾不覆盖已执行记录；停止先于移交时取消聊天请求。

中心批准在写锁内核对助手启用、工具仍可用、原对话/运行归属与撤销状态、世代及快照，复用 Hooks.execute 和原 agent_actor，不建立模型运行。正式题目落盘另要求绑定操作、版本、摘要、世代和来源的内部 ContextVar 许可，applying 字段本身不授予写权限。普通重启将新模式的聊天等待移交中心；旧无模式的限时等待仍失效。

预算（每次运行）：模型请求 25 轮、工具调用 40 次、写入 20 次（产生 commit 的工具调用算一次；不写 Ledger 的写入工具在结果里带 `wrote: true` 也算一次，`tool.end` 事件带 `wrote`），超出即结束运行，原因写进 `run.end`。对话最多 60 条消息（含工具结果），到了返回 409 请新开对话。全局同时只跑 1 个运行，别的对话发消息返回 409。

`omrs/agent/prompts/system.md` 提供常驻规则和工具组目录，`omrs/agent/tools/groups.py` 提供组内操作规则。服务端校验草稿错因的用户原话（服务端校验，见 §4）；两字关键词也能搜；统计问题用 `get_overview`。联合录题固定送审，见 `AI/ai-review.md`。

## 4. 工具

普通新对话首轮只提供 `load_tools`、`list_taxonomy`、`search_questions`、`get_question`。模型以 `load_tools({groups:[...]})` 加载录题、改题、复习与反馈、标记整理、问题与错因、提醒、统计与历史中的一组或多组。结果提供组内使用规则和当前配置可用的工具摘要；下一轮把新工具按组加载顺序追加并去重。服务端按请求当轮发出的工具名单接受调用，同一批请求先加载再调用也须等下一轮。加载只占调用预算。

所加载的组在对话内持续有效。发图预载录题组，带题目、Session、作业帮候选等页面上下文时预载对应组；预载规则随触发消息传给模型，重放保留原有前缀。正式写入仍执行原审批，已送审的提案可离开原对话执行。

`get_question_content` 从零偏移分页读，默认每页 900 字，按 `next_offset` 和 `expected_hash` 继续。替换正式节前，模型须在同一运行中连续读完当前版本的目标节或整个正文；读过旧版本、跳过页或与替换同一轮发出最后一页都不能通过。读取快照绑定稳定题目标识和原文件哈希。批量 `get_questions` 给题号、摘要与复习状态；`get_question_history`、`get_learning_history` 和 `get_analytics` 共用 MCP 的查询实现。

只读：`list_taxonomy`（科目、分类、知识点、标记及题数）、`search_questions`（关键词在题目 / 答案 / 错因 / 分类 / 知识点里匹配，写法等价、相关度与放宽规则见 `AI/mcp-tools.md`，可按科目、分类、知识点、多标记、状态、难度 / 熟练度 / 到期 / 创建日期范围组合筛选；`sort` 支持最多 3 级标量字段排序，筛选与排序均在分页前执行，单页 ≤30，纯图片题计入 `image_only`）、`get_question`（各节 ≤1500 字，含录入日期和创建时间）、`get_overview`（最弱分类按已练题平均掌握度升序）、`get_recommendations`（今日推荐，附执行顺序、理由和 `selection`，排除进行中 Session 占用的题）、`list_sessions`、`get_session`。

写入：`create_review_session`、`create_practice_card`、`set_question_labels`（只能用已有标记，单次 ≤50 题，每题一条 `question.metadata_update`）、`update_question_section`（替换或追加；替换时原有图片嵌入保留）、`set_knowledge_points`、`move_question`、`suspend_question`、`resume_question`、`record_feedback`（带 `session_id` 时题目必须在该 Session 的待反馈列表里）。

`update_question_section` 仅改图时使用 `mode=append`、空 `content`，并提供 `diagrams` 或 `image_edits`。位图修改最多 3 项，绑定「题目」或「答案」分节和原 PNG/JPEG/GIF 文件名；替换引用当前对话的 `IMG-n`，裁剪框使用原图归一化坐标，移除只删除正文引用。同节同名图片重复时须提供从 1 开始的 `occurrence`。助手可先用 `describe_image` 观察已有正式题图。工具参数校验允许只含配图的空正文请求，领域校验仍拒绝其它空正文请求。确认详情展示对应新旧图，不生成未变正文的重复差异；执行结果的 `before/after` 仍为对应分节文字，含最终图片引用。位图操作回执位于 `fields.image_edits`。

`get_overview` 的题量、复习计数、平均掌握度、样本数、低掌握计数、薄弱分类和顽固题按指定科目计算。真实掌握度、新题null、记忆预测及五个价值字段共用题目快照；掌握度筛选和排序不借用recall，显式零边界有效。未知科目返回零计数和空明细。它同时返回全库的练习容量与目标记忆预测状态。题目推荐与 HTTP 使用相同的上海业务日期、题量和筛选条件。正式计划按今日执行顺序使用 `selection` 中的 `question_id`、`uid` 和 `source`。反馈预演返回真实作答前后掌握度、`mastery_semantics=answer-v1`、练前及练后一天的记忆预测、预计下次复习日；首练前掌握度为空。正式反馈发布后按实际调度状态计算复习日期。

`create_practice_card` 接受标题与 1–50 个已入库题目的 UID，服务端核对题目未删除、未停用并去重，再把稳定 `question_id`、当时 UID 和来源按题序存成 `schema_version:1` 卡片。卡片归属由运行上下文给出，模型不能指定对话、运行或调用 ID。建卡只写 `agent.db`，计入助手写入预算，不创建正式 Session、不改变练习次数；真实反馈由即时练习页提交。卡片详情、签发 attempt 和进度接口见 `AI/api.md`。

草稿（`omrs/agent/tools/drafts.py`，存储见 `AI/drafts.md`）：`describe_image`（read，`{image:"IMG-n", question}`，用 `ai_model_extract` 针对一张图回答，≤2000 字）、`list_drafts`（read，默认本对话未入库未丢弃的）、`get_draft`（read，返回 revision、稳定 block_id、图片 IMG-n 引用及框状态，不把 SHA 暴露给模型）、`create_draft`（rev，按块写题目 / 答案；图片块可带归一化 `box`，标 `box_origin=ai`；`svg` 块写完整源码，最多 3 个）、`update_draft`（rev，`draft_id`、`expected_revision`、字段补丁、按 `block_id` 的文字/说明补丁，以及 `block_ops`：insert、delete、move、set_box、replace_kind、add_source、remove_source，图片用 `IMG-n`）、`discard_draft`（rev，只限本对话未入库草稿，带 `expected_revision`）。`update_draft` 不入库，整次调用 revision 只加 1，写入预算按实际修改计；任一目标被人工编辑过（含人工调过的框）时整批不写，只给建议。AI 的非空错因必须附用户原话 `cause_statement` 并经服务端核对。工具上下文带 `tool_call_id`。

`create_category`（confirm）只在独立创建永久分类时使用；确认后由 `omrs/taxonomy.py` 建分类目录、锚点与科目索引，零题分类进入统一词表。重复创建不覆写锚点；若补上缺失索引仍算实际写入。无题目 Ledger commit，不能按运行自动撤销。

外部 MCP 使用独立工具注册和实时 Key 授权，提供读取、草稿、报告、正式 Session 与正式题目提案。它与助手共用审核权威，不能自行批准、提交或丢弃草稿。七个学习查询继续调用本文件的 read 语义；get_question_image 按共享图片列表下标返回完整图片，仅在 MCP 注册；MCP Key 与 Web 会话、PIN 和模型密钥独立。

草稿工具的 `question_preview` 为纯文本摘要，题目文字块先移除成对双星号，再截取前 60 字。

助手建草稿允许题目图文混排：各文字块必须能完整转述，局部图片块须能独立准确框出，按原题阅读顺序排列；同一来源图确有多个独立局部时可重复引用。题干、图表和小问相互依赖，或无法确定拆开后信息完整时，提示词要求把整道题目保留为一个图片块，覆盖题干、必要图表和全部小问。答案有独立的块边界规则：没有图片时所有文字、公式、步骤和段落必须是一个文字块；只有图片夹在答案文字中间时才在图片处分块，图片开头或结尾时合并相邻文字。`create_draft` 工具会合并模型连续生成的答案文字块，确保块边界只由图片造成。

录题组规则（v3.1.1 起）：原图答案照录；缺答案、缺解析或过简时助手补写，以「【AI 解析】」起行，块 note 标「含 AI 生成解析，请核对」。复杂图形或解析需示意图时可写 SVG 块（≤3），原图清楚时优先原图；规则附 90mm 双栏 SVG 规范，与 `question_svg` 校验一致。

正式正文与知识点提案经 `omrs/question_update.py` 转成受限字段补丁，执行采用原生文件日志、原子替换与同事务 Ledger 回执，前后正文进 blobs。移动、停用、标记等原领域写入保持已有正文历史契约。所有助手业务写的 Ledger 提交仍带原 `_agent` 对话、run 和 tool_call_id，可以按运行撤销。普通模型工具结果超过 6000 字符时截断并注明。推荐工具把本批总题数、建议题量与有序 `selection` 优先交给模型，最多 30 条，以兼容正式计划工具的单次上限。余量用于附上同序的推荐理由与记忆预测估计，保持模型消息为有效 JSON。

## 5. 循环行为（`omrs/agent/loop.py`）

照 Pi `packages/agent` 的 runLoop：① 内层处理工具调用与插话，插话在下一次模型请求前注入；模型给出最终回答后若还有排队的插话，作为追问继续；② `finish_reason=length` 时这一轮的全部工具调用判失败、不执行；③ 工具出错、工具不存在、参数不是 JSON 或不合 schema（`validate_args` 支持的小子集）都作为工具结果交还模型；④ 中止在工具之间生效，未执行的调用补「已中止」结果；⑤ 工具串行，前后各有钩子；⑥ 结束原因：`completed` / `aborted` / `error` / `budget` / `max_rounds`（服务重启另记 `interrupted`）。

停止后禁止插话和启动后续模型轮次及工具。已提交的写入保留，未送达的插话存为用户消息并发 `steer.late`。`run.end` 与运行回执同事务提交后释放并发名额。

## 6. 事件

每条事件 `{i, t, type, data}`，`t` 是距运行开始的毫秒数。类型：`run.start`（模型、预算、上下文窗口、`vision`）、`image.transcribe`（`ref`、`sha`）/ `image.transcribed`（`ref`、`ok`、`ms`、`error`）、`round.start`（轮次、上下文构成估算 sys/tools/chat/res）、`delta`（`kind` 为 think / text / args；args 带 `index`、`name`）、`round.end`（结束原因、稳定 `request_id`、用量、首 token 与生成耗时）、`usage.aux`（图片转述或看图工具的独立请求、`request_id` 与用量）、`tool.call`、`tool.running`、`tool.waiting`、`tool.decision`、`tool.end`、`tool.reviewed`、`steer.queued` / `steer.delivered` / `steer.late`、`run.aborting`、`run.end`。事件按序落盘。

`omrs/llm/usage.py` 将供应商用量归一成 `input_total`、`output_total`、`cache_read`、`reasoning_output`、`known`、`source`、`scope` 和可选请求标识；旧 `prompt/completion/cached/reasoning` 仍随事件发送。供应商未返回字段为 `null`，明确零保留为零；缓存属于输入、思考属于输出，不重复加到总量。兼容 Chat Completions 的 `prompt_tokens_details.cached_tokens`、Responses 的 `input_tokens` / `output_tokens` 及各自 details，以及 DeepSeek `prompt_cache_hit_tokens`，后者只有 hit/miss 时可推得输入。无最终用量时输出为估算，输入未知；负值、非整数、缓存超过输入等异常被标记，不当作有效缓存比例。独立草稿后台作业不属于对话运行统计。

tool.waiting 附 permission、operation_id、revision 与 expires_at；移交后 tool.decision.how=defer，tool.end.status=deferred，wrote=false。中心后续处理追加 tool.reviewed（原 call_id、真实状态/result/commits/wrote），更新原运行统计，不覆盖模型消息、旧事件或 run.end。实际写入仍归原运行，可按原运行撤销。

## 7. 接口（`omrs/agent/http.py`）

GET：`/api/agent/status`（开关、是否配置好与缺什么、是否假模型、模型、兼容、上下文窗口、预算、消息上限、确认时限、工具级别表、进行中的运行）；`/api/agent/conversations`；`/api/agent/conversation?id=`（按运行排的条目：发起消息（附图时带 `images:[{ref, sha, width, height}]`，缩略图走 `/api/drafts/image?sha=`）+ 运行元数据与事件，进行中的运行带 `live`）；`/api/agent/events?run=&after=&wait=`（最多等25秒；活动及结束都从持久事件表读取，`compacted:false`）。

POST：`/api/agent/conversation/create`、`/api/agent/conversation/delete`（软删除，运行中 409）、`/api/agent/message`（`{conversation_id, text, images?, context?}` → `{run_id, steered}`；未启用 403、未配置、图片或上下文不合格 400、并发、消息上限或运行中带图插话 409）、`/api/agent/confirm`（`{run_id, call_id, token, decision}`；码不符 400、没有等待中的调用 409）、`/api/agent/abort`、`/api/agent/test`（用已保存配置发一次带 `ping` 工具的非流式请求，返回耗时与是否调用了工具；`agent_vision` 开时再发一张 8×8 白图，多返回 `vision_ok` 与 `vision_error`）、`/api/agent/run/revert`（`{run_id, dry_run}`，见 §9）。confirm 内部取得短租约、写锁、确认对象锁与审核 SQLite 事务，持久决定成功才发唤醒事件；run/revert 自取写锁应用撤销。网络和确认等待不持外层长锁，豁免理由见 `omrs/locking.py`。

权限 GET `/api/agent/permission-mode?id=<conversation_id>` 返回 conversation 的 id/permission_mode；POST 同路径接受 `{conversation_id,mode}`，mode 为 manual/hold/danger，返回 conversation 与处理的待审数量 handled。POST `/api/agent/review/defer` 接受 `{operation_id,expected_revision}`，返回公共 item；重复移交不产生新提案。以上写接口沿用 Web 身份和同源校验，模式设置来源及自动决定身份由服务器推导。

POST `/api/agent/abort` 接受 `{run_id}` 并返回 `{aborting:true}`。重复停止只发一次 `run.aborting`。自然收尾后停止及收尾期间发消息均返回 409。

练习卡 GET `/api/agent/practice?card=<card_id>&attempt=<可选 attempt_id>` 返回原卡片、当前有效题序、不可用题及原因、已从 Ledger 查到的提交身份和界面进度；题目移动后返回当前 UID。POST `/api/agent/practice/start` 接受 `{card_id,restart?,request_id?}` 并返回同一详情；默认续最新 attempt，`restart:true` 必须提供稳定 `request_id`，重试同一请求不会多签发。POST `/api/agent/practice/progress` 接受 `{attempt_id,progress}`，只保存更大的 `progress.seq`，不决定真实反馈是否成功。对话删除后不能签发新 attempt；已签发的仍可读取和提交。

## 8. 存储

`错题/.omrs/agent.db`（随备份导出，不进 Ledger）：`conversations`（id、标题、时间、软删除、permission_mode、permission_actor_json、按加载顺序保存的 tool_groups_json）、`messages`（会话消息存 JSON，含 assistant 的 `tool_calls`、思考内容和可选 `_response_items` 原生 Responses 上下文；缺结果的工具调用在重放时补「运行被中断」）、`runs`（状态、原因、错误、模型、起止时间、统计、合并后的事件、撤销信息）、`tool_calls`（参数、决定、结果、commit）、`practice_cards`（结构化卡片、对话与工具调用归属）、`practice_attempts`（签发身份、重练请求标识、非权威界面进度）。连接每次新建，模块锁只包单次事务。练习是否提交以 Ledger 中的 `attempt_id + entry_id` 为准，不以进度 JSON 为准；对话软删除后不能新签发 attempt，已签发 attempt 仍可提交。

## 9. 按运行撤销（`omrs/agent/revert.py`）

先 dry-run：列出这次运行尚未撤销的 agent commit（`payload._agent.run_id`）及每条的逆操作；预检后续是否有别的 commit 碰过同一道题或 Session、文件身份和哈希是否仍与投影一致、当前及待恢复的旧正文 blob 是否可取回且哈希与 `_omrs_id` 正确，以及移动目标路径是否可用。只要有一题的当前 blob 损坏，就在撤销任何题之前整体拒绝本次执行。通过后逆序撤回：标记 / 知识点 / 正文还原到 blobs 里的旧版本、Session 记 `session.retract`、Session 完成记 `session.restore`、反馈逐条 `review.retract`、新题删除文件并记 `question.archive`（删除前确认正文可取回）、移动移回、停用与恢复互逆。

每项逆操作以新 commit 标记 `_revert: {run_id, commit_id}`；反馈批次按已完成的反馈索引续做。执行期间每项前再次检查冲突，发现外部修改就停止后续操作。中断后再次 dry-run 只列未完成项，执行从剩余项继续；全部完成后再请求撤销会报告已撤销。

## 草稿确认入库

`draft_mode` 是通用配置，agent settings 投影给注册表；silent 和 confirm 都注册创建、查询及修订草稿工具，confirm 另注册 commit_draft。入库参数为 draft_id/revision，预览和执行各自读取当前配置、草稿状态与对话归属，旧版本或其他对话的草稿不能提交。入库复用 drafts.commit_draft，runtime 的 agent_actor 记录来源和本次写入；人工在草稿区通过的题目来源 api，不在运行撤销列表内。create_draft 完整保存工具 images 的来源顺序，get_draft 给出 revision，update_draft 按版本修订，discard_draft 按版本丢弃本对话草稿。



外部 MCP 与助手共用 `omrs/draft_prepare.py` 的相邻答案文字合并规则；外部错因仅标为待人工核对，不改变助手从真实本地用户消息核验原话的规则。

MCP 修订使用独立授权入口，内置助手 patch_draft 的本对话限制和用户原话核对保持；共享校验拒绝人工保护目标，详情见 AI/drafts.md。


MCP导出复用现有只读图片列表和受限原图读取，内置助手不增加导出/文件读取工具。

## 11. 分页与有界运行缓存

`GET /api/agent/conversations?limit=30&cursor=` 返回 conversations/has_more/next_cursor，limit上限100。列表SQL只读当前页元数据及计数/摘要，不全读各对话消息和运行事件。`GET /api/agent/conversation?id=&limit=20&cursor=` 以运行组翻更早页，上限50；当前页items按时间升序，user/run均有稳定item_key。run项附前200事件、events_next和events_has_more；msgs为SQL计数。游标是不透明的时间/ID键，不使用offset全历史扫描。

`GET /api/agent/events?run=&after=0&limit=200&wait=20` 按持久seq返回events/next/has_more/done/status，上限500。next为最后事件seq+1，耗尽且运行完成时done才为true。活动尾缓存按UTF-8序列化大小最多1MiB且最多1000事件；不足一页或尾已淘汰仍从数据库补齐，不删历史。已完成Run回执可靠写入后即从运行时字典移除，尾/统计缓存同时释放。旧events_json在SQLite内迁移为事件行并清兼容数组，不回写Ledger。

模型网络期间仅通过task传播题库世代；短存储段先租约再模块锁，工具写入再取业务写锁。恢复后的旧运行不能写新世代。分页、尾淘汰、1300事件跨完成/重启及1000运行组由 `tests/test_agent_pagination.py` 验证。

## 复习调度共享读取

推荐 due/proficiency/selection 带稳定 question_id 并保留 uid/source。list_sessions 查询支持 offset、limit（默认 20、最多 100），包含全部停用的 active 计划；返回分页总数、反馈进度与可用性计数。get_session 保留 pending/done/count，补时间、科目、完整进度和分页 entries（默认 100）；条目保留稳定身份与停用、归档、待绑定状态。这些读取不创建计划、不自动标完成。MCP create_review_session 使用独立 session:create 权限和原生事务回执，首次返回 pending_confirmation 而没有 session_id；网页批准后才创建。助手正式 Session 也按对话权限模式批准；聊天练习卡继续自动创建。

## 标记整理工具

新增 `prepare` 工具级别，仅 `stage_label_plan` 使用：自动执行、计调用预算、不计业务写预算，不建业务审核。`get_labeling_candidates` 单独使用 24000 字符结果上限并完整分页，其余仍 6000。最后 `propose_label_plan` 通过原对话批准并应用保存的人工有效方案，按运行撤销识别整批审计事实，题目与定义同时撤销。

## 整批标记归类

整批标记结果使用原位详情展示三百题分页、人工最终方案和撤销。技术准备有单独「准备」显示级别，不产生业务记录；按运行撤销只处理批次事实，不把批内题目提交拆开撤销。

助手标记整理完整原生回执优先于缺失工具结果的历史推断；启动补记真实终态，不重复执行。按运行撤销后，聊天结果与详情显示整批已撤销，隐藏重复撤销入口。

## 正文版本一致性

搜索和读题缓存只接受投影content_hash对应的可信Ledger正文blob；旧库缺blob时，工作文件必须通过相同hash核验后才缓存。题目、答案、错因和补充备注均来自这一版本。外部编辑在扫描后成为新版本，不能把未扫描文件缓存到旧hash下；损坏或不匹配内容不进入缓存。

## 正式题目配图

`update_question_section` 可随文字修改提交 `diagrams`，新增或替换题目／答案节的静态SVG；也可通过 `image_edits` 替换、裁剪或移除现有 PNG/JPEG/GIF 附件。替换图取当前对话上传的 `IMG-n`，不能引用其它对话或任意文件。配图沿用复杂改题详情审核、持久许可与正式正文回执，不提供绕过审批的写文件工具；执行时保留旧附件，按运行撤销恢复旧正文引用。位图裁剪生成 PNG，需 Pillow；动图只支持替换或移除。SVG生成和审核边界见 `AI/question-svg.md`。独立识别器发送SVG data URL前派生PNG。

## 问题与错因工具

录题和问题与错因组共用 `omrs/problem_writing.py` 的说明。先加载问题组查重，AI 单行标题最多 16 字，说明最多 120 字，不主动分状态。超长错误在审核登记或建立草稿前交还模型提炼后重试。适用范围见 `AI/problems.md`。

`omrs/agent/tools/problems.py`注册三个read工具和七个confirm写工具；写通过原运行统一审核执行，运行中止、配置停用与世代变化仍受既有权限链保护。快照绑定问题或记录revision，实际写复用`problem_review.apply_review`与同事务回执；模型不自行批准。AI新增和修订保持假设来源，不把模型解释当作用户确认。

错因正文统一在题目Markdown；cause_of和读题工具返回有效记录的可读正文，隐藏注释与撤回记录不作为当前错因。日期化历史只允许通过记录工具追加／修订，update_question_section拒绝整段覆盖；问题域审批同时绑定当前正文content_hash。普通备注与题目正文读取不因网页去重而删除源文件内容，格式见`AI/data.md`。

## 提醒素材工具

`list_schedule_reminders`为read级，仅查元信息；`create_schedule_reminder`为prepare级，接收name/svg/request_id，按对话范围幂等新增静态SVG素材。创建执行打印规范与容量检查，不设默认、不删除素材、不改变计划；用户在复习调度预览选用。prepare计调用预算，不计正式业务写预算或生成待审请求；库配额限制新增容量。

网页「AI生成提醒」直接使用已启用助手的模型与兼容配置，只返回已校验预览，不创建对话运行或自动保存；用户点击保存后才入素材库。模型网络请求不持业务写锁，未完成输出及不合格SVG明确失败。

### 页面上下文（`omrs/agent/context.py`，v2.20.0 起）

`POST /api/agent/message` 可带可选 `context: {page, refs:[{kind, id}]}`，由 AI 侧栏的上下文芯片与就地 AI 动作生成。`page` 匹配 `^[a-z][a-z0-9-]{0,31}$`；`kind` 白名单为 `question`（题号）、`session`（复习 Session）、`zuoyebang_render`（作业帮渲染 id）、`filter`（题库筛选文字）；`id` 为 1–200 字单行文本，去重后最多 20 条；对象只能含这些键，否则 400。

校验后的上下文以 `_context` 存在本条用户消息上（以 `_` 开头的元数据不进模型消息）；每次请求模型时由 `with_context` 在该消息正文前加「[页面上下文]」结构化前缀，列出对象标识，并按作业帮渲染编号补入候选摘要，完整内容通过相应查询工具读取。插话（steer）同样加前缀。`GET /api/agent/conversation` 的发起消息条目带 `context`，前端在气泡上显示。测试见 `tests/test_agent_context.py`。

聊天图片编号仍存在而原件缺失时，历史返回缺图标记；创建草稿不触发图片识别作业。

作业帮工具为 `zuoyebang_search`（本对话 `IMG-n`，返回位置和候选）、`zuoyebang_preview`（验证位置与候选归属，返回 `render_id` 和题干、答案摘要）、`start_entry_job`（提交选中的位置）和 `get_entry_job`（按批次读取状态）。搜题和预览在等待后台作业时不持业务写锁或 Vault 租约；中止仅结束等待。消息中的 `zuoyebang_render` 引用只存编号，模型前缀按编号补入候选摘要，详见 `AI/entry.md`。

问题域写工具按各自操作公开参数。`add_problem_asset` 接受本对话 `IMG-n` 或 SVG 源码，二选一。准备审批时校验附件并固化数据，保持原预览、批准和回执链，审核执行可脱离原图片会话。
