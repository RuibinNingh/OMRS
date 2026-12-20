# AI 草稿区（drafts）

> **速查**
> - 职责：聊天建草稿、独立图片与来源管理、人工更新 / 框选提取 / 一次性入库
> - 入口：`omrs/drafts.py`（存储与公共函数）、`omrs/draft_write.py`（编辑与入库）、`omrs/draft_jobs.py`（异步提取）、`omrs/draft_cleanup.py`（过期清理）、`omrs/server.py`（草稿路由）
> - 不变量：建草稿、编辑、丢弃不写 Ledger；通过才创建题目；来源位图按对话编号，SVG独立存储
> - 必跑测试：`tests/test_drafts.py`、`tests/test_agent_draft_tools.py`、`tests/test_draft_p3_http.py`、`tests/test_draft_cleanup.py`、`tests/e2e/drafts.py`、`tests/e2e/drafts_p4.py`
> - 相关：`AI/agent.md`、`AI/data.md`、`AI/api.md`、`AI/frontend/create.md`

## 1. 存储与来源

MCP 创建与修订草稿时，文字块、块说明及已提交的错因 / 备注中的成对 LaTeX 定界符由 `omrs/math_text.py` 转为美元符号；同一行 `\(...\)` 转 `$…$`，可跨行 `\[...\]` 转 `$$…$$`。公式内容、换行、代码及未配对 / 转义定界符保留，`cause_statement` 的用户原话不改写。技术重试摘要仍基于原请求，人工保护和版本校验保持原契约；旧草稿只在预览时兼容，不批量修改存储。

助手与 MCP 联合录题先复用已登记的请求，再校验新提交的 `problem.new_problem`。问题文字超过 `AI/problems.md` 的 AI 上限时不调用建草稿函数。题干、答案、错因与原话保持各自校验规则。

文件在 `错题/.omrs/drafts/`：drafts.db 保存草稿、块、来源和入库操作，images/<sha256>.<ext> 保存聊天原图，events.jsonl 追加事件。草稿不会自动进入题库；只有通过才调用创建题目的领域入口。

`connect` 在全局写锁、草稿模块锁的固定顺序下执行建表、增量迁移与提交；来自 Web、助手和 MCP 的首次连接都共用该入口。初始化失败关闭连接并释放锁，成功返回后不为连接整个生命周期持锁；领域事务仍独立取锁。

首次 `CREATE TABLE drafts` 已声明全部当前字段，包括 revision、sources_complete、cleaned_at 和 last_mcp_edit_json；只读审核计数不会看到新表缺列。老库保留增量补列与来源核验迁移，服务监听前完成已有草稿库初始化；查询不代替迁移。

images 以 sha256 去重，保存 mime / width / height / bytes、转述缓存；conv_images 按 conversation_id + n 将每张图映射为 IMG-n。同一对话重复贴同图沿用编号。图片支持 PNG/JPEG/GIF，单张解码后不超过 8MB；尺寸由现有图片头解析器读取。JPEG 沿标记段跳过 EXIF 与缩略图，主图结尾后的相册数据会清除，扫描数据缺尾时补结束标记；整理后计算 hash 并保存，已有图片在生成 data URL 时临时整理，旧文件不改写。编码像素与其他格式字节保持不变；这不代表能恢复已丢失的像素。

`drafts` 含 id、四态 status、conversation_id/run_id/tool_call_id、科目分类、知识点、难度、标记、错因及原话、备注、入库 uid/question_id、时间和整数 revision；难度是 1–10 的严格整数，省略时为 5。老库增量加列，revision 初始 1。MCP 草稿另有 `source_channel=mcp`、`source_key_id`、`source_request_id`、`cause_verification` 和可选客户端名，来源由服务端写入且不可由普通字段覆盖。旧库仅在真实助手运行、工具调用与对话匹配时标为 agent，其余标为 legacy。自动录入草稿为 `source_channel=entry`，`entry_json` 记录搜题来源（见 `AI/entry.md`）。`blocks` 含稳定 id、section（题目/答案）、ord、kind（text/image/svg）、text/image_sha、归一化 box、box_origin、ai_box、note。草稿备注和图片说明是独立语义；入库时不会被映射成题目 YAML 的旧页码。

`draft_images` 保存每份草稿的完整来源图及顺序，全文字草稿也能关联图片。老来源先从图片块恢复，再按准确的对话 / 运行 / 工具调用恢复 images 参数，无法证实的来源标 sources_complete=false；不会把整段对话的所有图猜成一道题。详情另提供 conversation_images，供用户明确补关联。

来源未完整恢复时，仅保存字段或回传相同来源列表不会把标记改为完整；用户实际修改关联列表后才记录已补关联。

MCP 图片通过内容哈希原样落盘，普通图片接口也不截除 JPEG 尾数据；MCP 草稿固定为 `review`，整图块使用 0/0/1/1 与 `box_origin=original`（完整原图）。`mcp_requests` 以 `(source_key_id, request_id)` 唯一记录幂等请求；记录实际内容 `content_hash` 和排除临时 URL 的 `stable_hash`；同摘要重试复用原草稿，内容变化返回冲突。原图文件原子落盘、关系与草稿共用数据库事务，失败仅清理本次新文件，提交后响应异常仍保留原件。MCP 只读查询使用不触发作业恢复的视图；来源过滤在条数截断前由共享查询函数执行。

外部 MCP 的录题说明、附件下标、单块答案、答案内容取舍、错因原话和审核边界见 `AI/mcp.md`「外部 AI 录题规范」。创建与修订的答案默认只含本题结论及必要解析，额外教学内容须用户明确要求保存；这是调用说明，不触发存量草稿清理。全文字转述仍可通过 images 保留完整来源，不要求再插入整图正文块；MCP 图片块的 note 不产生裁剪。内置助手仍使用 IMG-n 和既有框选规则，不能把这两套图片参数混用。

转述缓存按 sha256 + 模型命中；换模型覆盖旧缓存。创建草稿的来源、内容更新、丢弃和入库均有本模块事件记录，不进 Ledger 不等于没有留痕。

### MCP SVG 配图块

MCP创建支持svg源码块及images中的SVG文件，两种入口统一为独立kind=svg块，最多3个、每张256KiB，按各节阅读顺序保存。blocks通过增量迁移增加svg_data（原字节BLOB）和svg_hash（SHA-256），不写images、draft_images。每次读取与入库复核字节哈希及正式题目静态规范。网页详情含安全img预览与纸面检查信息，MCP视图只返回元信息，通过get_draft_image的block_id读取PNG派生图。

源码只读；人工暂存仅按本草稿已有稳定块id保留原字节，允许改说明、排序、跨节移动或删除，拒绝新建或改写SVG。配图不要求裁框，不进入OCR；图意、遮挡与密度由用户审核。批准时转入现有有序块创建入口，生成OP身份与内容哈希命名的不可覆盖附件。SQLite配图、草稿和幂等回执同事务保存；入库中断的附件清理按预留题目身份及哈希校验。

## 2. 状态与人工编辑

cropping 表示仍有缺框的图片块；全部图片块有合法框后为 review。done 与 discarded 正文只读。人工保存字段与完整块数组时验证 revision，再一次性更新并递增版本；非法字段、坐标或图片来源不部分写入。

框为有限数值的 x/y/w/h，位于 0–1 内且宽高为正，origin 接受 manual/ai/ai_edited/original；original 只允许无 ai_box 的 0/0/1/1 全幅框。页面通过手动画布调整框，或「使用整图」显式写 0/0/1/1；MCP 全幅框经人工缩放为局部范围时改为 manual，完整来源原图仍保留。全是文字的草稿直接待审核。块 id 保持稳定，新块由服务端生成，数组顺序确定 ord。难度 1–10，知识点最多 8 个；科目、分类与有效题目内容必填，答案可空。

AI 创建和修订时，非空错因必须有 cause_statement，并由工具层核对用户消息原话。人工编辑错因不需要伪造对话原话；原始证据保留。AI 的 `update_draft` 按 revision/CAS 和稳定块 id 修改字段、文字或说明，并可用块操作增删、移动、设框、换类型和增减来源（见下文「AI 修订」）。人工更新过的字段或块记录在 `draft_manual_edits`；AI 遇到这些目标返回建议，不覆盖人工输入。AI 的 `discard_draft` 只能丢弃本对话未入库草稿。

## 3. 一次性入库

`commit_operations` 在题目创建之前持久保存 draft_id、revision、预留 uid/question_id、路径与阶段。入库在全局写锁和草稿锁内进行，先查已有 `_draft` 创建提交；响应丢失或草稿状态更新失败后的重试返回原题，不重复创建。已有 Ledger 提交时修复投影并补 done 状态，不能删除已被提交引用的正文或附件。

创建入口的内部有序块参数按题目 / 答案各自 ord 保持文字与图片交错；答案没有图片时只保留一个文字块，步骤和段落用换行保存，只有图片夹在答案文字中间时才在图片处分块。旧快速录入参数的输出不变。附图预校验后保存，坏数据报错，不静默漏图。整图可直接使用原件；局部裁图按当前可用路径提供，无裁图条件时保留草稿报错。

创建提交顶层 payload 包含 `_draft:{draft_id,conversation_id}` 并参与哈希。手工通过来源 api；确认工具沿用 agent_actor，来源 agent 并带 `_agent`，可按运行撤销。已入库草稿再次提交返回 reused=true；后续题目撤销不会自动重新建题。

done 详情的 question_available 同时核对题目当前投影与正文文件；已归档、撤销或文件缺失时，页面显示题目不可用，不提供有效题目跳转。Ledger 前中断的暂存操作只清理路径与内容哈希均匹配的自有文件；Ledger 已提交时，后续编辑或丢弃先恢复 done，再返回状态冲突。

## 4. HTTP 与 Python 入口

GET 保留 `{status:"ok",drafts:[...]}` / `{status:"ok",draft:{...}}` / `{status:"ok",counts:{...}}` 包装。

| 路由 | 行为 |
|---|---|
| GET `/api/drafts/list?status=&conversation=&limit=` | 缺省排除 discarded；pending 联合 cropping/review；limit 限制在 1–500 |
| GET `/api/drafts/item?id=` | 详情含 blocks、revision、source_images、sources_complete、conversation_images、jobs |
| GET `/api/drafts/image?sha=` | 原图二进制，sha 为 64 位十六进制，private/max-age=86400 |
| GET `/api/drafts/counts` | cropping/review/done/discarded 四态计数 |
| POST `/api/drafts/update` | `{id,revision,fields,blocks,source_images?}`；fields 白名单；source_images 为 sha 数组，返回 draft |
| POST `/api/drafts/discard` | `{id,revision}`；仅活动草稿可丢弃；重复 discarded 返回当前值，不立即删图 |
| POST `/api/drafts/commit` | `{id,revision,crops?}`；返回 draft/result/reused；result 含 uid/question_id/file_path |
| POST `/api/drafts/boxes` | `{id,revision,blocks}`；部分正文框替换，返回 draft |
| POST `/api/drafts/extract` | `{id,revision,block_ids,crops?}`；异步提取，返回 job |
| GET `/api/drafts/job?id=` | 返回 job，状态 queued/running/done/error/conflict/interrupted |
| POST `/api/drafts/cleanup` | 只接受 `{}`；返回 cleaned:{drafts,images,crops}、retained:{images} |

POST 沿用登录、同源与全局写锁。DraftError 含 status/code/current_revision：非法输入 400，不存在 404，状态或版本冲突 409；锁忙 503。GET 保持原错误兼容。页面不能提交 origin/uid/status 覆盖服务端身份。

AI 修订不另开 HTTP 写端点，由助手工具在写锁内调用 `patch_draft(..., block_ops=None)`；字段只接受 subject、category、knowledge_points、cause、note，块补丁只改已有块的 text/note。旧 revision、其他对话、done/discarded、入库中的草稿和未知块 id 均拒绝。

`block_ops` 与字段补丁同一事务执行，revision 只加 1：insert 按 `after`／`before` 定位并继承定位块所在节，或按 `section` 放到该节末尾；move 同样定位；set_box 只对图片块，写 `box_origin=ai`；replace_kind 保留块 id、节和位置；add_source／remove_source 只接受本对话图片，仍被块引用的来源或 MCP 原始来源不能移除。delete、move、set_box、replace_kind 命中 `block:<id>` 保护，或 set_box 命中人工框（`manual`／`ai_edited`，建议目标 `box:<id>`）时整批回滚，只返回建议。写回后按图片块有无框重算 cropping／review，并把块引用的图补进来源。成功新增 `draft.ai_update` 事件，包含 actor、run/call、旧新 revision 与实际字段变化；草稿保存本身不写 Ledger。人工 `/api/drafts/update` 对实际变更的字段与块写保护标记。

公共 Python 函数仍由 drafts.py 提供：add_image、resolve_image、conversation_refs、image_path/image_data_url、get_transcript/set_transcript、create_draft、get_draft、list_drafts、counts；create_draft 接受 difficulty（1–10，缺省 5）以及科目、分类、知识点、已有标记、错因和内容块；新增 update_draft(vault,id,revision,fields,blocks,source_images=None)、discard_draft(vault,id,revision)、commit_draft(vault,id,revision,crops=None)。写入实现委托 draft_write.py；框选/作业公共入口为 set_boxes、start_extract、get_job、cleanup。

## 5. 查询与界面联动

存储列表缺省含 done；助手 list_drafts 缺省只给活动草稿，录入页显式用 pending 筛选。侧栏与工作区计数为 cropping + review。草稿详情保存显式提交 revision，后台读取不会覆盖未保存表单。助手卡片的当前状态单独从 API 读取，不重写历史运行事件。

## 6. 手动框选与转文字


extract 创建持久 draft_jobs 后异步调用现有识图提取；模型请求不持全局写锁，回写复核 revision、来源与框快照。失败保留对应原块，冲突不覆盖人工内容。详情 jobs 返回最近任务，页面重进可继续轮询；服务新进程把失去执行线程的 queued/running 标为 interrupted，用户可重试。

## 7. 来源与清理

来源和会话图片缺少磁盘原件时返回 missing=true，页面显示占位。人工正文框与图片块一同保存。旧库扩展表和列保留原样，当前写入不依赖这些字段。

过期清理只释放超过 draft_discard_keep_days 的已丢弃草稿的关联。另有草稿或有效对话引用的图片继续保留。没有草稿关联的普通上传、已入库题目附件不作为清理候选。

## 8. 测试边界

后端覆盖草稿校验、图片引用、老库来源恢复、HTTP、并发 / 重复入库、来源归属与创建失败恢复；助手工具测试覆盖原话校验、动态注册与确认版本。真实浏览器 `tests/e2e/drafts_blocks.py` 验证多块编辑、调序、跨组、删除确认、稳定 id、图文入库和四档宽度；`tests/e2e/drafts.py` 走审核、整图、保存失败保留、冲突、丢弃与窄屏路径；`tests/e2e/drafts_p4.py` 使用假模型验证旧配置忽略、缺图占位和其余图片预览。所有实例使用临时 Vault；真实模型与生产数据不作为自动测试输入。

## MCP 原图查询

get_draft_image 使用只读来源视图，按 source_images 下标返回原生 PNG/JPEG/GIF。仅读取哈希命名原件，验证 SHA、普通目录及文件身份；不读取其它对话图，不触发来源回填、作业恢复。单张 8 MiB 和完整解码保护与正式题图一致。

## MCP 修订入口

独立 patch_mcp_draft 授权各来源待审核草稿，共用 AI 白名单/稳定块/人工保护校验，不触发作业恢复。修订与 mcp_patch_requests 回执同 SQLite 事务；原来源不变，last_mcp_edit_json 保存编辑身份，错因标 client_asserted。MCP 同时要求读和修订权限。内置助手仍限制本对话草稿。

MCP 请求中的目标只要有人工保护，整次不写入，即使该目标的新旧内容相同，也返回保护建议；其它字段不能趁同一请求写入。错因清空和修改均需 cause_statement，实际改变保留 client_asserted 标记。回执及恢复字段见 `AI/mcp-storage.md`。


## 审计修复契约

草稿磁盘入口参与 Vault 生命周期租约，连接关闭即释放，锁顺序为生命周期租约、业务写锁、草稿锁、事务。检测和提取网络调用只传播任务世代，迟到结果在短磁盘段复核；目录恢复后的旧任务不写新库。创建来源回执按 SQL 索引查询，不把全链载荷加载进内存。完整目录恢复见 `AI/backup.md`。

## 统一审核入口与自动写回执

草稿的图文编辑、来源对照、暂存、丢弃与连续入库由审核中心承载，旧录入草稿链接兼容跳转。草稿本身无十分钟期限；当次助手 commit_draft 的批准仍绑定原期限、草稿版本和快照，人工变更使旧批准失效。统一队列按草稿去重，助手及 MCP 创建/修订分别保留操作记录，入库事实仍由原草稿/Ledger 负责。

MCP 草稿创建与修订在原事务的 ai_review_receipts 保存 operation_id、有效提案 digest 与实际 result；登记统一意图失败禁止新写，终态保存失败通过该原生回执补记。完整原图不复制到审核库，人工保护导致未写时记录 unchanged 与原建议。

录入任务批次可复用已提交的位置；复用关系保存在 `entry_job_reuses`，各批次查询同一录入项的进度与草稿编号，见 `AI/entry.md`。
