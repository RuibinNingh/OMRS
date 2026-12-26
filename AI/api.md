# HTTP API

> **速查**
> - 职责：HTTP 安全、并发、传输及领域接口索引
> - 入口：`omrs/server.py`、`omrs/http/registry.py`、`omrs/http/`
> - 不变量：单一注册表分派；POST 先鉴权和读取解析，磁盘段结束后才发送响应
> - 必跑测试：`tests/test_http_boundaries.py`、`tests/test_security.py`、`tests/test_write_lock.py`、`tests/test_asset_cache.py`、`tests/test_web_assets.py`
> - 相关：`AI/routes.md`、`AI/security.md`、`AI/agent.md`、`AI/data.md`

默认启动 `python omrs_engine.py --vault <path> serve -p 8471`。普通 Web 使用标准库 HTTP；`OMRSHandler.services` 为领域适配提供服务引用，已有 handler 方法名与服务替换测试接口保持可用。

仪表盘从 `/api/stats` 同一快照读取近30天有效业务日活动与共享调度预测。`daily_activity` 提供每日次数、对错、当前科目和最多5道稳定身份题目样本；`forecast` 与复盘的预测口径一致，均不新增持久化记录，字段见 `AI/api/queries.md`。

复习导出 `POST /api/export` 可返回服务端 A4 PDF 或自包含 HTML。二者共用选题及纸面参数。可选 `history` 参数控制练习历史位置、条数与标签，省略时关闭。正式题目按稳定身份读取有效反馈，字段与错误契约见 `AI/api/boards.md`。

题目读模型提供独立的答案掌握度 `mastery`（新题null、已练0有效）、兼容别名 `decayed_mastery`、语义标记 `mastery_semantics=answer-v1`，以及池内基础价值 `value_pool/value_rank/value_score/value_reason/in_plan`。统计均值仅以已练在用样本为分母，空样本返回null，并给出 `mastery_sample_count`。

复习反馈保留一次高分击杀，档位由稳定度决定。今日推荐和反馈后的下次复习日共享容量控制和记忆预测口径。参数与字段见 `AI/api/queries.md` 和 `AI/api/mutations.md`。

普通即时练习可带practice_round_id获得逐题持久回执，推荐支持label_mode在截断前匹配全部标记，无可调度题返回HTTP200空结果；请求字段与兼容边界见 `AI/api/mutations.md` 和 `AI/api/queries.md`。


锁屏入口将既有 OMRS SVG 图标内联为 favicon，不另请求图标路径；入口资源与工作台鉴权的契约见 `AI/api/queries.md`。

入口锁屏先返回静态背景和独立访问区域；动画强度在浏览器本地决定，不新增配置API或持久化字段。匿名入口可加载两份确切控制模块及四份vendor资源，其他应用资源仍需按原规则鉴权，边界见 `AI/security.md`；媒体读取与上传接口保持原契约。

草稿GET详情的blocks可包含kind=svg及已校验预览与纸面元信息；POST暂存按已有稳定块id保留SVG原字节，仅允许移动、调序、改说明和删除。通过仍调用现有草稿入库接口，不新增路由；MCP源码、文件输入与PNG读取契约见`AI/mcp.md`，存储见`AI/drafts.md`。

联合录题复用 `/api/ai-review/detail`、`/api/ai-review/update` 与 `/api/ai-review/decide`。操作类型为 workflow，允许按显示版本修订新问题和错因、选择后续动作，或提交 `patch.refresh_draft=true` 载入已保存的草稿版本。继续执行沿用同一审核操作和原生回执。

内置助手与MCP正式改题工具接受受限的 `image_edits`，替换、裁剪或移除已有 PNG/JPEG/GIF 附件；它们复用统一审核和题目写入回执，不新增 HTTP 路由。工具参数与权限分别见 `AI/agent.md`、`AI/mcp.md`，审核与存储见 `AI/ai-review.md`、`AI/data.md`。

练习详情读接口按最近练习日与稳定度计算 `recall` 与 `next_review_date`，并保留人工难度 `difficulty`。反馈响应在投影发布后按同一业务日期和当前安排计算 `next_review_days`、`next_review_date`、练后一天的 `post_recall` 和复核档位 `stage`。`pre_recall` 在题目首练时为空。命令行 `schedule`、`sessions new`、自动选择题目的 `export` 使用今日推荐。

## 1. 接口分册

| 范围 | 文档 |
|---|---|
| GET、HEAD 与查询 | `AI/api/queries.md` |
| 题目、反馈、配置、认证与备份写入 | `AI/api/mutations.md` |
| 调度、导出与报告 | `AI/api/boards.md` |
| 作业帮、草稿与 MCP | `AI/api/extensions.md` |
| 作业帮官方服务 Key、原图／题框、搜题与完整长图 | `AI/zuoyebang.md`、`AI/zuoyebang-service.md` |
| 自动录入任务 `/api/entry/*`（选题提交、进度、重试、换候选） | `AI/entry.md`、`AI/api/extensions.md` |
| 全库备份、恢复协议与回退 | `AI/backup.md` |
| 运行／AI 请求日志清单与选中文件 ZIP | `AI/api/queries.md`、`AI/api/mutations.md` |
| 内置助手、持久事件与分页 | `AI/agent.md` |

助手主模型 Responses 的摘要请求、完整输出恢复及会话缓存键契约见 `AI/agent.md` §2；摘要兼容开关的配置入口见 `AI/api/queries.md`，用量仍随持久运行事件返回。

助手只改 SVG 配图的工具参数、空正文限制和确认回执见 `AI/agent.md` §4；配图仍经统一审核接口决定，不新增 HTTP 路由。

外部 MCP 的调用说明随工具发现返回，集中来源为 `omrs/mcp/tool_docs.py`；包括用途、参数来源、分页单位、版本与技术重试、录题示例和网页审核状态。创建草稿、修订草稿和正式改题共用答案内容边界：默认只保存本题结论及必要解析，额外教学内容须用户明确要求保存。元数据不改变领域校验和 HTTP 路由。录题的原图、块、答案取舍与错因规范见 `AI/mcp.md`，草稿修订协议见 `AI/api/extensions.md`。

MCP 题图 UID、Session ID 及创建复习计划的请求编号和稳定题目 ID 使用兼容搜索与整串匹配的非空白规则；原有长度及领域校验保持，工具定义更新后客户端须刷新。字段范围及完整规则见 `AI/mcp.md`。

审核中心的 MCP 与已送审助手提案长期待审，expires_at=null，普通重启不按时间清除；批准仍核对当前版本、权限和目标快照。旧 MCP 待审期限不影响列表、修订或决定；已结束历史保持原状态，完整规则见 `AI/ai-review.md`。

审核队列GET `/api/ai-review/items`提供可读目标摘要，草稿项另带题干摘录excerpt；`snapshot=1`在同一业务写锁内读取待审筛选结果全部身份和版本，供跨页选择，最多一万项，不保存业务状态。批量确认沿用现有单项decide与草稿commit，逐项CAS及权限检查不变；快照错误、字段和限制见`AI/ai-review.md`。

MCP 草稿正文和正式改题提案兼容成对 LaTeX 反斜杠定界符，自动转为美元公式；原请求摘要及错因原话保留，详见 `AI/mcp.md` 与 `AI/api/extensions.md`。正式改题的位图操作随现有提案进入统一审核，详情返回新旧预览与实际操作回执，参数见 `AI/mcp.md`。

草稿与作业帮区域转文字的数学定界符和截断处理见 `AI/api/extensions.md`。

作业帮页不再直接入库，`POST /api/zuoyebang/commit` 已移除（返回 404）；选中的题经 `/api/entry/submit` 进入后台录入并生成待审核草稿，审核中心确认后才写题库，见 `AI/entry.md`。


`omrs/http/registry.py` 是方法、路径及领域分派的唯一清单，`tests/check_docs.py --write-routes` 从它生成 `AI/routes.md`。新增路由必须登记注册表及对应分册。HEAD 使用相同 GET 鉴权、路径和资源处理，返回相同状态及响应头但没有正文。

HTML、普通 JSON 与 CSS / JavaScript / SVG 等文本在客户端接受 gzip、正文至少 1KiB 且压缩有收益时返回 `Content-Encoding: gzip`，`Content-Length` 为压缩字节数，协商响应带 `Vary: Accept-Encoding`。登录和 MCP 密钥等 `/api/auth/`、`/api/mcp/` JSON 回执不压缩，图片、字体、视频及下载附件保持原字节。压缩不新增第三方运行依赖；静态缓存和首屏加载见 `AI/frontend/architecture.md` §7 与 `AI/api/queries.md` 的 `/assets/` 条目。

普通 Web 的 `_json` 使用紧凑 UTF-8。仅成功的 GET / HEAD 在下列路径启用浏览器私有重验证，响应带 `Cache-Control: private, no-cache, must-revalidate`。路径为 `/api/stats`、`/api/sessions`、`/api/labels`、`/api/taxonomy`、`/api/analytics`、`/api/tree`、`/api/history`、`/api/ai-review/items`、`/api/ai-review/detail`、`/api/drafts/list`、`/api/drafts/item` 和 `/api/question`。带 `error` 的 200 正文不参与重验证。`/api/image` 按同样规则重验证原图字节，见 `AI/api/queries.md`。其余经 `_json` 发送的回执含写入与错误均为 `no-store`。

每次按当前授权和请求参数生成结果，对压缩前的实际正文计算 SHA-256 弱 ETag。`If-None-Match` 命中时返回 304，跳过压缩和正文发送，服务端仍执行查询。为使 Chromium 使用 ETag，支持重验证的响应对 HTTP/1.1 请求使用 HTTP/1.1，并显式发送 `Connection: close`。每条连接仍处理一个请求。反向代理开启响应缓存时会剥掉条件请求头，须对 OMRS 关闭。

## 2. 并发与写锁

每个连接一个守护线程。POST 通过task捕获开始世代，先检查凭据与来源、授权，再完整限时接收至临时文件并解析 JSON；网络读取和解析不持业务写锁。普通持久化磁盘段先取得生命周期共享租约，再取得可重入写锁，然后模块锁和 SQLite 事务。写锁等待60秒后返回503。生成的响应先放临时文件；磁盘段及写锁结束后分块发送，慢下载不能阻塞其它写入。

`/api/backup/export`、`/api/backup/import`、`/api/backup/restore` 不取得外层共享租约或写锁；备份内部独占捕获，恢复内部独占交换，压缩和下载在屏障外。禁止共享租约升级为独占。模型网络和助手长轮询不持租约；领域磁盘入口自行取得短租约。后台任务通过 `task(vault,generation)` 传播代际，恢复后旧结果不能写入新库。

正文接收完成后先核验请求开始世代，恢复期间收到的旧正文返回409且不分派。恢复本身仅在独占维护内部更新任务世代；普通请求不能绕过检查。`/api/export-review` 在短租约内捕获复盘数据及安全附件，释放后生成临时ZIP并分块下载，完成后删除临时件。

auth、uploads、模型识别与重启等路由按领域取得必要的短锁；其它豁免及理由在 `omrs/locking.py`。安全模块 PIN 同 Vault/IP 串行校验，排队最多2秒；认证文件用唯一临时文件原子写回。所有数据库连接在磁盘段取得租约并显式关闭。

`/api/zuoyebang/` POST及GET状态查询豁免外层长租约；POST亦豁免外层写锁。网关网络使用冻结连接配置，后台任务传播开始世代；配置保存、记录发布和正式创建在领域层取得短租约 → 写锁。成功发布复查世代及服务配置；切换后的失败只记原世代原来源且不带成功result，恢复后任何旧发布均禁止，见 `AI/zuoyebang.md`、`AI/zuoyebang-service.md`。

作业帮候选附图支持经校验的静态SVG，题干与答案仍输出完整PNG；上传原图格式和HTTP字段保持原契约。不安全或不支持的SVG通过既有作业返回image_invalid，结构或引用展开超预算返回render_resource；原候选保留，可在修复后重新生成。格式、资源预算及渲染边界见 `AI/zuoyebang.md` 与 `AI/security.md`。

聊天 confirm 豁免外层长锁，但在内部按生命周期租约 → 业务写锁 → PendingConfirm 锁 → 审核 SQLite 事务写入决定。落盘成功才唤醒原等待；审核中心决定共用同一权威。修订也按此顺序替换版本与票据，不延长聊天期限。模型思考、10 分钟等待、长轮询均不持这些锁；聊天执行在原运行另取短写锁，核对快照、期限和中止状态；已送审提案在中心取得独立许可后执行，契约见 `AI/ai-review.md`。普通 GET 只读历史或原生回执，业务恢复只在监听前显式执行，且不重放工具。助手状态 GET 不初始化运行时或建库，写锁繁忙时仍可读取。

CLI `content-recover` 在锁外读取本机清单与候选正文，核验和补入使用同一生命周期租约 → 写锁 → SQLite事务顺序，与HTTP写入及全库恢复协调。它默认只预览，`--apply` 才补缺失blob，不新增HTTP路由；具体清单与原子性见 `AI/ledger.md` §10。

`POST /api/logs/export` 只读固定日志目录，豁免业务写锁；读取与临时ZIP生成保持生命周期租约，响应捕获完成后才向客户端发送。临时件在成功及失败时清理，不在Vault新增导出文件。日志清单与下载都禁止缓存，鉴权与同源规则沿用普通Web接口。


## 3. 请求边界与错误

普通 JSON及上传引用元数据默认2MiB，可通过活动配置 `http_json_mib` 调整为1–8192的整数。旧图片 JSON/multipart 默认128MiB，可通过 `http_legacy_upload_mib` 调整为2–8192的整数；auth/MCP/入口背景和分块接口保持各自的明确上限。两项可通过配置API保存后立即生效，或手改镜像后在启动时导入；布尔、字符串、小数及越界值拒绝。超限返回413；大批操作先按以下协议上传图片，再在业务接口传引用。每张图片、总图数和逻辑批量由业务契约决定，16MiB仅是传输分块大小。

备份导入的JSON引用元数据同样使用 `http_json_mib`，声明超限即413，不暂存正文或执行预检；原始ZIP和备份multipart仍为8GiB传输上限。此限额与展开的32GiB／20万条目边界分开验证。

MIME主类型按大小写无关识别，multipart boundary保持原文。普通接口不能通过声明multipart改用旧图片限额；旧图片限额只用于已有图片业务路径。

普通读取总期限30秒，大上传10分钟；无进展15秒即408。Content-Length 必须为唯一的非负 ASCII 整数，不支持 Transfer-Encoding；短读、非法 UTF-8、非法 JSON 或非对象返回400。非法业务输入400、身份或版本冲突409、存储繁忙503、真实服务故障500，响应为 `{status:"error",msg,code?}`。旧 create data URL 逐图流式转入暂存文件，旧 multipart 从磁盘逐文件分离。

题目稳定引用为 `{question_id}`；UID 只作显示和兼容。混传 `question_id`/`uid` 必须一致，否则409；未知 ID 不回退 UID。GET `/api/question`、`/api/question/raw` 与单题写入支持稳定引用。CSV 不参与日常读取，显式导出/备份才生成，启动与扫描不生成。

错因API统一以原题Markdown读取，`GET /api/reflections`包含旧裸错因、日期记录和content_hash，查询不迁移。`add_reflection_entry`／`revise_reflection_entry`写入Markdown并保留原问题回执及审计，网页修订可带expected_content_hash防止覆盖外部编辑。`GET /api/question/raw`返回原文完整content_hash，网页编辑携带该哈希保存；旧cause整体改题只兼容未日期化文本。完整格式、分页、旧库启动归并与恢复规则见`AI/problems.md`。

## 4. 分块上传

1. `POST /api/uploads/start` 接收 JSON `{filename,mime,total_bytes,purpose,reuse_ref?,sha256?}`。purpose 为 image/create/draft/assistant/backup/zuoyebang。新上传返回 `{upload_id,chunk_bytes:16777216,expires_at}`。
2. `POST /api/uploads/chunk?upload_id=...&index=N`：原始二进制，顺序从0开始，每块1字节至16MiB。同块同内容重试返回 `reused:true`；冲突内容拒绝。
3. `POST /api/uploads/complete`：JSON `{upload_id,sha256?}`；核对完整长度及可选 SHA-256，返回 `{upload_ref,bytes,mime,sha256,filename,expires_at}`。

图片可将上次完成的 `upload_ref` 作为 `reuse_ref` 与摘要一同传入 start。只有原上传已完成、剩余有效期超过 60 秒、归属与世代有效、用途和文件名及长度匹配、暂存原件复算 SHA-256 一致时，才直接返回 complete 回执和 `reused:true`，跳过后两步且不续期。其它情况按新上传处理。备份不参与复用。

暂存放在系统临时目录、权限为目录0700/文件0600，有效期1小时；引用绑定 Web 会话（直连免 PIN 时按客户端 IP）、Vault 世代和用途。恢复后旧引用失效。图片完成时识别 PNG/JPEG/GIF；create用途额外接受通过静态配图规范的SVG，完成响应增加svg检查元数据，具体见 `AI/question-svg.md`。备份用途仅供 ZIP 导入，不得用于图片。文件是普通非链接原件，完成核对分块累计长度、读取校验哈希；启动和每块空间准入均保留64MiB。引用不会写入学习 Ledger，原业务入库才产生事实。

zuoyebang 用途单独支持 PNG/JPEG/WebP，完成时验证完整解码、8MiB和4000万像素边界；原始字节与 SHA 不变。其引用不能被 create 等其它用途消费。搜题及渲染契约见 `AI/zuoyebang.md`，普通用途的格式范围保持上述约定。

## 标记整理批次

人工标记 API 保持请求与响应契约，底层改用整批可靠写入；标签与题面聚合读共用一致性锁，待恢复时读取拒绝而不执行恢复。

## 标记整理审批

`GET /api/label-plan/revert-preview?operation_id=...` 只读返回 `ok`、`inverse_digest`、`label_changes`（定义前后值）、逐题变化和冲突。`POST /api/label-plan/revert` 接收 `operation_id`、`inverse_digest`、`request_id`；只有摘要与当前预览一致才执行整批逆操作，重复请求复用回执。普通 Web 登录与同源规则适用，MCP 密钥不能调用。

## 标记整理工具

助手注册分片准备与整批提案能力；准备自动执行，最终整批提案的批准、修订沿用 `/api/ai-review/update` 与 `/api/ai-review/decide`，助手原对话等待对象收到新版本票据与有效方案。

## 整批标记归类

标记整理预览含定义操作的跨范围科目题数、目标名称及逐题实际 `after` 与未纳入的 `proposed_after`，供用户核对默认关闭的级联建议。查询与批次替换共用独立一致性锁，普通业务写锁仍不阻塞统计 GET。

助手每对话权限通过 GET/POST `/api/agent/permission-mode` 查询与设置，手动移交通道为 POST `/api/agent/review/defer`；输入、响应及三模式执行规则见 `AI/agent.md` §3、§7，中心独立审批见 `AI/ai-review.md`。

助手停止由 POST `/api/agent/abort` 接收，`aborting:true` 表示中止请求已收到。通过 GET `/api/agent/events` 的 `run.end` 确定实际终态，停止或收尾期间 POST `/api/agent/message` 返回 409。字段与重复请求规则见 `AI/agent.md` §7。

## 反馈与移动一致性

正式 Session 反馈和事务回执见 `AI/api/mutations.md`。网页通过 `POST /api/session/entry-skip` 记录本次跳过或撤销，通过 `POST /api/session/complete` 校验当前摘要后结单。列表和详情共用逐题状态、进度和完成快照，见 `AI/api/queries.md`。

移动复用分类校验和统一 UID 预留。请求拒绝不创建目标目录，原题身份保留。

## 问题与调度提醒

正式复习计划支持网页 `POST /api/session/pause` 和 `POST /api/session/resume`；请求、响应、占用冲突和反馈边界见 `AI/api/boards.md`。列表／详情及助手、MCP 的 `list_sessions` 可读取或筛选 `paused` 状态。

问题工作台在 `GET /api/problems/graph?light=1` 上用 `find=all|questions|problems` 搜索，`query`、`limit`、`cursor` 分页，`linked` 限定既有关联，`ids` 按逗号分隔的 ID 重查问题。列表的 `related=1` 扩大到关联题号与题干，跳过成绩计算。`POST /api/problems/write` 新增网页专用 `manage_problem_links`，一次提交按问题分组的版本与 add、remove 差异，合计最多 100 条，冲突返回 409。不可用的题目可以从原有关联移除，不能新增关联。轻量图、预览及选择器的 `available` 按投影未归档且工作文件可读判定，停用不影响阅读。

AI 问题提案的 16 字标题、120 字说明校验在 MCP 和内置助手创建待审记录前完成。网页人工写入、审核中心修订和历史续办沿用领域存储限制，见 `AI/problems.md`。

问题HTTP查询、写入动作、附件、CAS与幂等契约见`AI/problems.md`。GET `/api/problems`支持服务端排序、回收站筛选及状态计数，每项带读时派生的击杀进度与重要程度分数；GET `/api/problems/graph`一次返回未删除问题、关联题与问题—题目边，工作台使用 `light=1` 只查身份、版本、可读性和关联，跳过成绩计算，`center` 与 `depth=1|2` 可按问题或题目身份取局部图，`preview=<id>` 读取该节点与全部直接邻居；POST `/api/problems/write`的网页专用manage_problems按整批CAS修改状态、移入回收站或恢复，每次最多100项，不向AI开放管理动作。GET `/api/schedule-banner`读取全局默认与revision；POST `/api/schedule-banner`以enabled/svg/expected_revision保存；POST `/api/schedule-banner/preview`只校验并返回预览，不写设置。POST `/api/export`可带schedule_banner对象：mode为session、off、current、replace、library，replace附svg，library附素材id；缺省沿用正式Session快照，旧Session不回填，临时/无Session使用当前默认。

## 提醒素材接口

GET `/api/schedule-reminders`返回items（id/name/revision/source/created_at/sha256/src）、default（enabled/revision/reminder_id）、default_snapshot和plan_snapshot；可传session_id读取该计划原快照。空库不建库。POST `/api/schedule-reminders/create`接收name/svg/request_id，可选source=ai，保存前执行静态与纸面校验；返回item，重试可带reused=true。POST `/api/schedule-reminders/delete`接收id/expected_revision，删除默认同时关闭新计划提醒，历史快照保留。超限或格式无效400，版本及幂等内容冲突409。

POST `/api/schedule-reminders/generate`接收prompt（1–2000字）和style（steps/minimal/review），调用启用的助手模型，仅返回snapshot预览，不保存；缺配置、模型截断或SVG校验失败400。生成不持业务写锁或生命周期捕获段等待网络。全部接口沿用Web鉴权、同源与MCP凭据隔离。

POST `/api/schedule-banner`可用reminder_id选择素材，并以enabled/expected_revision保存新计划默认；旧svg调用兼容。POST `/api/export`支持严格布尔mark_missing_cause和`schedule_banner:{mode:"library",id}`；缺少错因只影响本次题号标记，所选素材不存在时失败，不改变计划快照。


助手的推荐工具事件保留原推荐响应结构。模型消息中的推荐清单按正式计划单次上限和消息大小精简，见 `AI/agent.md`。

POST /share-target 未经 Service Worker 接管时返回 303，跳转录入页并提示重新选图，不写题库。

脱敏源码导出按登记目录与文件白名单收集，排除 services、tools 目录和私有运行数据。

内置助手的作业帮搜题、预览及录入任务沿用 `/api/agent/message` 与工具事件。批次查询可返回本批新增项和复用的既有项，见 `AI/entry.md`。

助手每轮根据对话已加载的组公布工具。整节替换需要本运行通过 `get_question_content` 读完当前目标节或整个正文，服务端在准备审核意图时核对。问题附件的助手输入为对话图片引用或 SVG，审批沿用统一审核接口。

归档的展示板管理端点及 MCP 展示板快照下载端点返回 404。
