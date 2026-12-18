# Ledger 架构

> **速查**
> - 职责：不可变提交链、投影缓存、历史修正与迁移边界
> - 入口：`omrs/ledger.py`、`omrs/projection_runtime.py`、`omrs/projections.py`、`omrs/data_repository.py`；本机补回为 `omrs/content_recovery.py`
> - 不变量：提交只追加不改写，修正以新的 commit 表达；追加在 `BEGIN IMMEDIATE` 事务里；已入账的题目 Markdown 版本存进 blobs，commit 只引用哈希
> - 必跑测试：`tests/test_adaptive_replay.py`、`tests/test_history_projection.py`、`tests/test_sessions_feedback.py`、`tests/test_ledger_concurrency.py`、`tests/test_content_integrity.py`、`tests/test_agent_tools.py`、`tests/test_data_runtime.py`
> - 相关：`AI/data.md`、`AI/frontend/records.md`、`AI/agent.md`

> 题目结构化元数据、反馈、记忆状态与 Session 以 `错题/.omrs/ledger.db` 为事实源；运行时读 SQL；兼容 CSV 仅按需导出或备份时生成，启动与扫描不生成，也可作首次迁移输入。展示板、助手对话、草稿使用独立存储，不由 Ledger 重放，见 `AI/data.md`。

`omrs/feedback.py` 在反馈事务提交后追加`FEEDBACK`诊断，包含稳定题目身份与commit_id；无效条目、幂等复用及回滚不追加成功诊断。日志写入或清理失败不回滚已提交反馈，也不改变接口成功结果；日志不能替代Ledger回执，崩溃后不靠日志重放反馈。容量与故障提示见 `AI/data.md`「日志文件」，回归用 `tests/test_logging.py`。

---

## 1. 单链模型

`omrs/ledger.py` 使用标准库 `sqlite3` 建立全局线性提交链：

- `commits.seq` 自增，`commit_id` 为 `GENESIS` 或 `CMT-000002` 形式。
- 每个提交保存 `prev_hash` 与 `commit_hash`。
- 哈希输入为 `prev_hash + created_at + source + commit_type + canonical_json(payload)`。
- `canonical_json()` 使用 `sort_keys=True` 和紧凑分隔符，保证同一 payload 序列化稳定。
- `verify_ledger()` 逐节点校验 seq 连续性、`prev_hash`、`commit_hash` 与 payload 可解析性。

`GET /api/ledger/verify` 返回链校验结果。

---

## 2. question_id 与 UID

- 用户可见 UID 仍是 Markdown 文件名（不含 `.md`）。
- 隐藏稳定身份为 `_omrs_id`，格式为 `OP-000001`，写入 Markdown YAML。
- `question_id = _omrs_id`，历史反馈、迁移、归档、恢复均引用 `question_id`，同时保存 `uid_at_that_time` 用于展示当时名称。
- 迁移或重命名后 UID 可以复用，但不同题目的 `question_id` 不会复用。

---

非空旧链首次升级投影时，原提交所有列保持不变，配置未变也可追加一条 `config.tuning_update` 重算审计，`changed_keys=[]`、重算版本为ledger-v7。重复启动及强制重放不再追加该审计；空库首次初始化不凭空追加。掌握度从legacy基线和有效反馈重建，修正／恢复共用相同公式；记忆状态与原历史保持独立。

## 3. Markdown 模板

新建题目必须生成完整 YAML：

```markdown
---
_omrs_id: OP-000001
科目: 数学
分类: "[[三角函数]]"
难度: 5
相关知识点: []
tags:
  - 状态/待攻克
录入日期: 2026-06-12
---
```

旧题首次迁移时会自动补 `_omrs_id` 与缺失的已知字段；旧页码可作为历史原文保留，新题不生成该字段。正文、答案、备注和 LaTeX/图片引用仍保持 Markdown/Obsidian 兼容。

---

## 4. 投影缓存

`omrs/projections.py` 从提交链重放出以下投影表：

- `question_projection`（含 `suspended` 停用标记和可空 `created_at`）
- `question_knowledge_points`
- `question_labels`（题目用户标记的查询投影）
- `mastery_projection`
- `session_projection`
- `workspace_fingerprint`
- `snapshots`

`projection_runtime.project()` 校验世代、已发布 seq/head hash、policy hash 与 projector version（`ledger-v7`）。普通追加仅更新受影响的题目、记忆状态、Session 和新增历史行；不全链重放或全表删除。跨请求保留最多 2 个 Vault 的当前状态缓存，不保留历史反馈载荷。`snapshots` 保存当前状态及策略/链头校验值，保留最近 2 个；修正索引和反馈明细留 SQL，不重复装入快照。缺失、不匹配或世代变化时流式重建。监听前配置初始化也会检查投影版本和policy hash，即使配置未变仍须完成升级重放；活动配置、投影与检查点在同一事务发布，失败全部回滚。

反馈响应使用写事务中已更新的 SQL 投影计算调度状态，再写入回执。每条新增反馈的下次复习日与练后一天的记忆预测由同一次快照的调度目标和校准状态推导。新回执的 `old_mastery/new_mastery` 为真实作答前后掌握度，首练前为空，并带 `mastery_semantics=answer-v1`。旧回执按原字节保留，幂等重试不重算、不追加反馈；缺语义标记时不能将旧字段当真实掌握度。

题目、熟练度或 Session 投影的删除会在同一事务内废止 `projection_meta`。完整重建在最后重新发布检查点；旧代码全量重写 SQL 后，即使链头未变化，再次启动当前代码也必须重建，不能将旧缓存与当前快照混用。此机制只保护再次升级的派生缓存，不赋予旧代码当前身份与配置契约。

SQL 读模型还包含 `history_projection`、`projection_meta`、`active_config` 和两张修正索引表。历史按题目、Session 和业务日期索引；内部消费者通过 `data_repository` 读取。`export_legacy_csv()` 逐行导出 `mastery_data.csv`、`history_log.csv`、`sessions.csv`，默认 `rebuild_projection()` 不写 CSV。

题目 UID 和路径只对 `archived=0` 建部分唯一索引；旧表的全表 UNIQUE 会自动迁移，从不可变 Ledger 重建被旧缓存遗漏的归档身份。更新按 `question_id` 冲突处理，不通过 REPLACE 删除另一身份。

`created_at` 只在首次 `question.create` 或 `question.create_external` 重放时写入对应 Ledger 提交的 UTC 时间；移动、元数据修改、停用和恢复不会改变它。`legacy.bootstrap` 题目没有可核验的精确时间，保持空值。旧库启动时 `ledger.init_db()` 会自动补列。外部扫描题的时间含义是首次纳入 Ledger，而不是文件系统创建时间。

用户标记不另建一条事实链：标记定义保存在
`错题/.omrs/labels.json`，题目归属保存在 Markdown YAML 的 `标记:` 字段。
工作区扫描或网页标记修改产生 `question.metadata_update_external` /
`question.metadata_update`，投影器从提交 payload 的题目元数据重建
`question_labels` 与 CSV `Labels` 列。删除并重建投影时，标记归属随题目元数据
一起恢复；`labels.json` 本身不进入 Ledger。

---

## 5. 反馈与历史修正

`POST /api/feedback` 在同一 `BEGIN IMMEDIATE` 事务中追加 `review.batch_submit` 并增量发布 SQL 投影。拿到写事务后再次核对链头、检查点与活动算法参数，跨进程更新导致缓存过期时重建后重试；事实或投影发布失败整体回滚，并废止已修改的进程缓存。响应采用实际投影结果。最后一批有效反馈和全题自动完成在同一个写事务发布。已撤销计划拒绝新增反馈。每条反馈包含：

- `question_id`
- `uid_at_that_time`
- `session_id`
- `source`
- `is_correct`
- `sub_score`
- `note`
- `occurred_at`
- `recorded_at`：带原时区的精确时间戳
- `review_date` / `review_timezone`：业务日期与 `Asia/Shanghai` 日界线
- `subject` 与 `question_summary`：新反馈提交时从当时的 SQL 题目与安全的 Markdown 路径固定科目、题面短句；题面短句移除成对双星号后取前 80 字。读取旧反馈不从当前题目反推这两个字段。

历史时间转换共用 `common.business_time()`。缺 IANA 数据库时只对上海 1992 年起的时间使用 UTC+08 固定偏移；更早历史或其它缺失时区保留原时间和 `recorded_at`，不补造历史夏令时规则。只有日期的旧记录仍不生成精确时分。

聊天练习卡的反馈另带 `attempt_id` 和稳定 `entry_id`（当前为 `question_id`）。服务端在上述反馈事务中检查该 attempt 已提交条目；同一题重试直接返回已成功，不再次增加 Attempts。事务提交后卡片进度写回失败，下次从 Ledger 恢复；`agent.db` 的进度不能代替提交事实。卡片读取在 Ledger 写事务之前完成，避免模块锁与数据库写锁反向嵌套。

反馈**不会**向题目 Markdown 的 `# 历史` 小节追加行。该小节仍由新题骨架保留，且旧格式解析器仍在兼容旧手工文本，但它不属于结构化复习记录，不能用于推断练习次数、正确率或累计答错次数。

题目库的单题删除先核对文件 `_omrs_id` 与投影身份，把当前正文存入 `blobs`，并逐字确认能按哈希取回；不满足时拒绝删除。通过后暂存 Markdown 并追加 `question.archive`，提交失败则恢复文件。投影将该题标记为 archived 并从活动题库/兼容 CSV 排除，既有提交与反馈仍可审计；已入账正文可按 `question_id` 列出并按哈希取回。`/api/question/content/restore` 只接受活动题目的 UID，不直接重建已归档题目。附件图片保留，以免删除其他题共用的文件。

题目停用不删除 Markdown，只追加 `question.suspend`；恢复只追加 `question.resume`。两类 commit 都携带 `question_id`、当时 UID、文件路径和可选 `reason`，投影列 `suspended` 与兼容 CSV 列 `Suspended` 据此派生。停用题保留在题库管理列表和历史链中，但从调度、统计、分析、反馈和复习导出中排除；恢复后沿用原有稳定度、难度和练习历史。

展示板 `错题/.omrs/boards.json` 同样不进入 Ledger。它只是可重排的呈现层引用
集合，保存 `question_id` / `uid`、打印设置和纸面记录；备份整个 `错题/`
目录时随文件备份，Ledger 恢复不承诺还原展示板。

历史修正只追加新 commit：

- `POST /api/history/review/replace`
- `POST /api/history/review/retract`
- `POST /api/history/review/restore`
- `POST /api/history/session/retract`
- `POST /api/history/session/restore`
- `POST /api/history/state/restore`

`POST /api/session/delete` 兼容旧前端，但内部语义改为 `session.retract`。

`POST /api/session/pause`／`POST /api/session/resume` 追加 `session.pause`／`session.resume`，只在 `active` 与 `paused` 之间切换。`omrs/session_operations.py` 复用新鲜链头与配置校验的 SQLite 写事务，恢复占用检查、事实追加和增量投影同事务发布，失败整体回滚并失效缓存。全量重放和学习状态恢复沿用同样的暂停事实；不撤销已录入反馈，不改变题目学习状态。已完成、已撤销计划拒绝状态切换，重复请求不重复追加事实。

### 修正投影如何重放

修正 commit 只追加事实，不写逆向熟练度补丁。完整重放先在 `projection_review_corrections` / `projection_session_corrections` 中建立最终有效修正索引，再逐提交应用；反馈明细直接落 SQL。被撤销反馈或 Session 的反馈跳过；恢复采用原记录；替换把 replacement 合并到原记录。每题记忆状态、状态标签、累计击杀次数、复核档位、最近一次击杀确认日、历史练前记忆预测一起重算，修正数量增长不会扩张 Python 全量集合或载荷字典。

`kill_count` 只在首次／重新击杀或到期高分复核通过时累加，提前练习不增加，降级不重置。`mastery_projection.revive_stage`（0或1–5）与 `revive_anchor_at` 独立保存周期，`due_date` 是实际排期；提前练习只更新最后练习日。旧表自动补列；只有旧快照的击杀题从第1档迁移，缺可靠日期时待复核并立即入队。元数据变更按前后 Markdown 元数据差量判断：未改的状态字段不会覆盖反馈产生的投影状态。

`state.restore` 按有效目标前缀及恢复后的后缀组成迭代区间，流式重放，避免递归复制累计全状态。恢复、修正和调参统一采用当前活动参数；旧快照必须匹配 policy hash 才可用。`ledger_retraction_state()` 使用当前 SQL 修正索引供历史接口读取。

Session 创建时绑定稳定 `question_id`；普通旧 `session.create` 以创建提交当时的映射解析。首次 bootstrap 的 UID-only 条目没有可靠身份时保留 `unresolved`。详情的权威 `entries` 含 `entry_id`、`question_id`、`uid_at_creation`、当前 UID、source、availability 和 feedback_submitted；人工 `/api/session/bind` 追加 `session.items_bind`，不重写旧提交。已有 Session 的 UID-only 反馈只在其绑定条目内解析，不能查询全局当前 UID 代替身份。

历史列表的摘要模式只读取本批提交载荷并裁剪字段，修正状态由 SQL 索引提供；前端按 `before_seq` 分批请求。单条详情再读取完整提交；正文更新只取该提交引用的前后 blob。新网页正文编辑把节级短差异固定在 `change_summary`，旧版本或缺失 blob 不补写、不取当前正文冒充旧值。题目移动新提交固定 `from_category` 与 `to_category`，旧提交缺值时保持缺失。

历史领域入口 在追加前校验目标：反馈修正必须指向存在的 `review.batch_submit` 和合法 `target_review_index`，Session 修正必须指向链上出现过的 Session，`state.restore` 的 seq 必须存在。无效请求返回 400，不写脏 commit。对应回归测试在 `tests/test_history_projection.py`。

---

## 6. 工作区自检

`omrs/workspace_sync.py` 在服务启动后立即扫描，之后每 10 分钟扫描一次。扫描使用 `workspace_fingerprint` 比较：

- `metadata_hash`：结构化 YAML 字段哈希。
- `content_hash`：完整 Markdown 文本哈希。

规则：

- 仅正文变化：追加 `question.content_update`，当前 Markdown 与 commit 同事务存入 `blobs`，再更新 fingerprint。
- YAML 结构化字段变化：写 `question.metadata_update_external`，当前 Markdown 与 commit 同事务存入 `blobs`。
- 文件移动或改名：通过 `_omrs_id` 写 `question.move_external`；若结构化字段也变化，另记 `question.metadata_update_external` 并存新正文。
- 新增 Markdown 且缺少 `_omrs_id`：分配 `OP-*` 并写 `question.create_external`，当前 Markdown 与 commit 同事务存入 `blobs`。
- 文件消失：写 `question.archive_external`。
- 题目库主动删除：先确认正文可取回，暂存 Markdown 后写 `question.archive`；失败恢复文件，成功后重建投影与完整 `workspace_fingerprint`。指纹移除已归档题目，避免后续扫描重复追加外部归档事件。
- 重复 UID、重复 `_omrs_id` 等冲突不会静默覆盖，会写入扫描状态并返回冲突。

扫描先核对已知题目的当前文件、投影旧哈希与旧 blob。若旧 blob 缺失且文件已变化，或旧 blob 哈希/身份损坏，该题跳过写入并报告冲突；其他题仍可扫描。这样不会把不可验证的旧正文覆盖成新哈希。标签、网页编辑、移动和删除也在各自写入前做同样的正文保全检查。

手动触发入口：`POST /api/workspace/scan`。

扫描排除作业帮尚无创建事实的预留 question_id；已写出的中间 Markdown 不作为 question.create_external 抢先入账。作业帮创建使用 CreationOperation 与同事务 op_results，来源记录含 `_inbox.zuoyebang_render_id`，actor 为 zuoyebang；回执发布中断后用户从原渲染记录重试，只恢复原身份。普通创建分配 UID 时同时跳过这类预留，协议见 `AI/zuoyebang.md` §4。

---

## 7. 旧数据迁移

首次没有 `ledger.db` 时，`omrs/migration.py::ensure_ledger_bootstrap()` 会：

1. 备份旧 CSV、config 和 Markdown 文件清单到 `错题/.omrs/legacy_backup/<时间戳>/`。
2. 为现有题目注入 `_omrs_id` 并补当前必需的 YAML 字段；原有 `页码` 原样保留，没有该字段的题目不新增空页码。
3. 创建 `GENESIS`。
4. 创建 `legacy.bootstrap`，导入题目结构、mastery 快照、sessions 快照和旧 history。
5. 重建投影并更新 fingerprint。

仓库内可跟踪的手动迁移入口是 `python3 omrs_engine.py --vault <隔离副本路径> scan`：它调用 `build_index()` 完成首次迁移、工作区扫描和投影重建，**会写入**副本。先在静止状态下取得完整一致的 Vault 备份，再在副本执行；旧迁移生成的 `legacy_backup/` 只含 CSV、配置与 Markdown 文件清单，不是完整恢复备份。源码仓库不提供只读迁移审计命令。

旧 history 缺少完整来源上下文，迁移后按 legacy 展示；从 v1.1.0 后的新反馈开始严格记录来源。

---

## 8. 恢复边界

Ledger 的 `state.restore` 可恢复目标节点的题目结构化状态、熟练度、调度、Session 和统计；它不重写 Markdown 正文，也不恢复展示板、助手、草稿的独立存储。

Markdown 正文另按 §10 入账：

- 已存入 `blobs` 的完整 Markdown 版本含题干、答案、错因、备注、排版、LaTeX 与图片引用文本，可列出和取回；活动题目可显式还原到属于该题的已有版本。还原前同时核对 blob 哈希和正文中的 `_omrs_id`，不符时不修改文件或 Ledger。
- 附件图片二进制不在 `blobs` 中。外部删除文件前若该正文从未入账，无法仅凭 Ledger 还原；已归档题目可查询正文版本，但正文还原接口只接受活动题目。旧哈希缺失时不会拿当前正文伪造历史版本。
- 网页编辑通过原子写和 fingerprint 同步减少重复外部变更提交；写前发现未入账的文件修改时，只有投影旧正文可从 blob 验证，才记录当前版。正文版本恢复与结构化 `state.restore` 是两个独立操作。

## 9. 追加原子性与写入来源

`append_commit_in_db` 在读链头之前执行 `BEGIN IMMEDIATE` 拿到 SQLite 写锁，读链头、插入、回填 `commit_id`、存 blobs 在同一事务里提交；`reserve_operation_id` 的计数同样如此。连接一律带 `busy_timeout=5000`，别的线程或进程在超时内等待，不会读到同一个链头而分叉。连接已处于调用方开启的事务时沿用该事务。`verify_ledger` 另外校验每个 blob 的内容与哈希一致。

写入来源：`api`（用户经界面或接口）、`self_check`（工作区扫描发现的外部修改）、`migration`、`system`、`mcp`（经网页批准的外部题目修改），以及 `agent`——`omrs/actor.py` 的 `agent_actor(...)` 上下文里，原本记为 `api` 的 commit 改记 `agent`，payload 加 `_agent: {conversation_id, run_id, tool_call_id}`（参与哈希，投影忽略）。按运行撤销产生的逆操作在 `revert_marker(...)` 上下文里，payload 加 `_revert: {run_id, commit_id}`。见 `AI/agent.md` §9。

## 10. 正文入账

`blobs(hash, content, created_at)` 存题目 Markdown 的全文，哈希是 UTF-8 正文的 sha256；commit 只引用哈希。录入题目时，`question.create` 与当前正文 blob 在同一事务提交；若 Ledger 提交失败，已写出的 Markdown 和附件保留为可能的唯一副本，供后续核查与扫描。网页修改正文或结构化字段时，`question.content_update` / `question.metadata_update` 的前后版本随 commit 入账；工作区扫描发现外部新增、正文变化或结构化字段变化时，当前版本随对应 commit 入账。网页迁移题目先保全旧正文，再把新正文随 `question.move` 入账；删除前必须确认最后一版能从 blob 逐字取回。`question.content_backfill` 记录增量补齐的正文版本，投影不处理它；历史补回另带 `historical:true`。

服务启动时在监听请求和启动工作区扫描前调用 `backfill_missing_content`：仅检查活动题当前投影哈希所指的缺失 blob；文件安全路径、`_omrs_id` 和正文哈希都与投影一致才补入。已有 blob 内容与哈希不符时不覆盖，冲突跳过并报告；已有正确 blob 或重复启动不新增回填提交。`python3 omrs_engine.py --vault /path/to/vault content-audit --json` 用同一只读 SQLite 事务盘点活动题、当前缺 blob、文件/投影冲突和历史缺口，兼容升级前的 Ledger 表结构，不初始化或迁移 Ledger，也不输出正文；缺库时不创建错题目录。生命周期租约可建立独立的维护锁文件；存在待恢复 journal 时拒绝盘点，须先由正常启动收束恢复。旧版本缺口只表示对应哈希不可从当前 `blobs` 取回；回填当前文件不会生成该旧版本。

写文件前对齐：`ensure_content_recorded` 先核对 `_omrs_id` 与投影旧正文。旧 blob 缺失但文件哈希仍与投影一致时可补存；旧 blob 缺失且文件已改，或 blob 内容哈希/身份不符时拒绝该题写入。验证通过后，若文件正文有未入账的变化（例如刚在 Obsidian 里改过），以 `self_check` 补记这一版，再做本次写入；调用方给了 `expected_content_hash` 而对不上时抛 `ContentConflict`（HTTP 409）。正文版本列表的 `available` 也要求 blob 哈希及 `_omrs_id` 都正确。历史、取回与还原的接口见 `AI/api.md`。

### 从本机可靠副本补回历史正文

`python3 omrs_engine.py --vault /path/to/vault content-recover --manifest /private/manifest.json` 默认只核验并输出 JSON，不写数据库、不初始化配置或旧 Schema。加 `--apply` 后，`omrs/content_recovery.py` 在生命周期租约、写锁和同一 SQLite 写事务内补入缺失 blob，并追加一条带清单哈希的 `question.content_backfill`。已有正确版本直接跳过，重复运行不新增提交；已有损坏 blob、原始提交哈希损坏、身份或引用不一致时拒绝整批。任何事务故障全部回滚。命令不会修改当前 Markdown、元数据、学习状态、Session 或旧提交；已归档题也按稳定身份补回。待恢复 journal 或缺失正文引用索引时拒绝执行，先完成正常恢复或核查。

清单为 `{"version":1,"items":[{"question_id":"OP-000001","hash":"<64位小写SHA256>","first_referenced_seq":2,"file":"blobs/version.md"}]}`。原始提交必须确实引用该题的哈希，且序号与可重建索引的首次引用一致。文件以清单目录为根，接受内部相对普通文件路径，拒绝越界和符号链接。按历史文本读取规则转换 CRLF/CR 为 LF 后，正文哈希和 YAML `_omrs_id` 必须同时匹配。清单最多 2 MiB、100 个不同哈希，单批正文最多 16 MiB；大批次显式拆分。正文和原始来源路径只留本机私有材料，审计提交与 CLI 回执不包含它们。引用抽取由 `ledger.content_ref_pairs()` 供索引、盘点和补回共同使用。回归入口为 `tests/test_content_recovery.py`。

## 草稿创建的追溯与恢复

草稿通过调用创建题目入口时，question.create 的 payload 顶层加入 `_draft:{draft_id,conversation_id}` 后再追加与计算哈希；人工入口为 api，agent_actor 内转换为 agent 并保留 `_agent`。建草稿、编辑和丢弃不追加 Ledger。创建提交是入库恢复的事实依据：草稿状态写回或投影重建失败后，重试先找到原提交，不重复建题，且不删除已被 Ledger 引用的文件。

历史摘要将 `_draft.draft_id` 投影为 `payload.source_draft_id`；单条详情附创建时间、消息、学习摘要和最近来源调用，供列表范围之外的节点独立显示。运行记录详情以同一标识关联 `question.create`，不新增或改写学习 commit。MCP 工具调用的独立 `runtime.db` 不参与修正或状态还原；来源关联读取失败不影响原学习详情。历史的搜索与日期筛选先于游标分页，撤销状态仍基于完整链，见 `AI/api.md`。

## 11. 活动配置与容量验证

配置与投影的事务发布见 `AI/data.md` §8。`config.tuning_update` 保存规范化算法参数、变更键名和脱敏重算摘要，`config.update` 只存变更键名与 revision；均不保存密钥。配置镜像失败不会回退已生效数据库，返回 `mirror_pending`；监听前处理恢复或冲突。

容量门禁：`python3 tests/bench_data_runtime.py`。固定种子生成 10,000 个合法题目 Markdown、blob 和 100,000 条反馈，分别在独立进程测快照读取、启动磁盘流程、全量重放、调参、修正、state.restore、普通反馈及 CSV 导出；Linux 记录 VmHWM，每条路径限制 768MiB。普通反馈额外把全量重放替换为失败断言。耗时与 P50/P95 是环境测量结果，写入任务日志，不作为模块文档的固定性能承诺。


## 外部 MCP 复习计划创建

omrs/session_operations.py 在新鲜链头、活动配置和 SQL 投影检查后同事务追加 source=mcp 的 session.create、发布 Session 投影并写 op_results 技术回执。输入绑定稳定 question_id，创建不更新答题或熟练度。投影失败整体回滚，清理内存缓存；MCP 技术回执不参与学习撤销和 state.restore，详情见 AI/mcp-storage.md。Web/内置助手原有创建调用保持兼容。

## 正式题目审核的文件与事实协议

MCP 正式改题提案与人工修订中的成对公式定界符在生成有效补丁前转为美元符号，公式命令保持原样。审批的有效摘要、前后 Markdown 哈希和新 blob 都对应最终转换后的正文；原请求摘要继续用于重试定位，已有正文与历史 blob 不因兼容预览或导出而改变。

`omrs/question_update_journal.py` 在 `.omrs-maintenance/question-updates/` 原子刷盘保存基线、有效补丁摘要、前后 Markdown 哈希、稳定题目身份、路径、Vault 世代、Ledger 链头和精确文件所有权。先刷盘新正文临时文件与意图，再原子替换题目；`question.content_update` 或 `question.metadata_update`、前后正文 blobs 与 `op_results` 回执在同一 `BEGIN IMMEDIATE` 事务提交。事实的 `_ai_review` 固定操作编号、有效摘要与原来源；助手仍保留原 `_agent` 身份。无实际变化只记技术回执，不追加正文事实。

位图正式改题在同一 journal 中保存原图片 SHA-256、不可覆盖的新附件及精确发布文件清单；实际替换前复核原图哈希。正文与 Ledger 提交成功后附件引用生效，进程中断按 journal 恢复正文和附件操作边界；原附件不删除。PNG/JPEG/GIF 二进制不进入正文 `blobs`，历史恢复只还原 Markdown 引用，图片文件须独立保留。撤销通过新正文事实恢复旧引用，不重写图像内容。

首次执行与实际文件替换前均验证唯一审核库的 applying 状态、批准版本、原请求及有效摘要、来源、快照和世代；MCP 实时复查密钥权限，中心待审提案不设时间期限。助手聊天执行复查原运行、等待期限、写入者身份及中止状态，已送审执行使用独立内部许可。读取回执使用只读 SQLite 连接，不初始化或迁移 Ledger，也不恢复业务写权限。

CLI 在扫描与监听前收束 journal。存在有效原生回执时仅清理维护意图并供审核库补终态，不重新写题目。无事实时，只有题目身份、路径、链头、当前哈希及文件 inode 都能证明仍属于本次中断，才恢复旧正文；后续事实、换文件或外部编辑使所有权不明时停止启动并保留现场。普通异常走同一收束协议；已经提交的结果不会因辅助记录失败而再次业务写入。旧世代 journal 只移到维护目录的 `.obsolete` 材料，不碰恢复后的题库。

回归命令为 `python3 -m unittest tests.test_question_update`，覆盖受限补丁、YAML 往返、图片边界、身份与版本冲突、人工修订摘要、无变化、重复批准，以及真实子进程在文件替换后与 Ledger 提交后的中断。正文读取返回 `question_id`、`difficulty` 和独立补充备注；MCP 完整正文查询仍按页限制，备注另外标出总字符数与截断。

## 标记整理批次

标记整理逐题追加 `question.metadata_update`，批次追加 `labels.plan_apply` 或 `labels.plan_revert`；同一事务存 `label-plan:<operation_id>` 回执。审计事实不改变学习状态；撤销保存独立逆事实，不删原历史。

批次审计事实同时保存撤销材料摘要，读取原生回执核对摘要与批次事实；撤销依赖的旧正文 blob 也核对题目稳定身份。

撤销同事务保存 `label-plan-reverted:<原操作编号>` 指针，原批次回执与审计事实保留；详情只读该指针，不修改原批准记录或重放业务。

## 反馈回执

正式Session的反馈、投影及feedback:session:前缀的op_results回执在同一SQL事务提交，键包含Session／question_id／entry_id。重试复用首次完整结果，不追加反馈事实；旧反馈通过历史与修正索引识别，撤销／替换不重新开放原条目。回执复用既有表，不改变schema。

普通即时练习带practice_round_id时，用feedback:instant:前缀及轮次／question_id保存首次完整回执，包含服务端接纳的is_correct与sub_score；同轮批内、并发和网络重试不重复计分。失败不消耗条目，事务回滚同时撤销事实与回执；新随机轮次允许再次作答。未带该字段的旧独立反馈保持原语义。回归见 `tests/test_instant_feedback.py`。

## SVG 正文版本与附件

正式SVG新增／替换沿用 `question_update_journal`：先保存不可覆盖附件，再暂存及原子替换正文，Ledger同事务记录前后Markdown及原操作回执。进程中断按原journal规则恢复正文，未引用的新图可以保留；旧图始终保留。正文版本恢复只改变引用，不重写SVG字节；附件仍须单独存在及通过校验，见 `AI/question-svg.md`。

## 位图正文版本与附件

正式位图替换、裁剪或移除沿用同一 journal；替换和裁剪发布内容寻址的新附件，旧附件不覆盖或删除，移除只改正文引用。Ledger 只保存前后 Markdown，不保存位图字节；历史还原后须由原附件目录提供引用图片。恢复及撤销不会重写图像文件。

助手仅更新配图时，有效补丁不重复提交原文字字段；图片引用的变化仍形成一次正式正文提交并保留 `_agent` 来源。工具结果的分节前后内容保持字符串，更新后内容包含新引用，原题面和答案文字保留。

## 问题与提醒边界

问题业务事实、错因身份索引和审计保存在独立problems.db；错因当前正文统一保存在题目Markdown，每次正式错因写入追加question.content_update，前后正文随事实保存到blobs，不追加作答，不改变学习state.restore语义。session.create的session对象可包含schedule_banner快照（内嵌SVG、摘要），与正式Session同一事实原子保存；导出按创建事实读回，旧事实缺字段表示无提醒。学习状态恢复不删除问题及错因。

`reflection_journal.py`在生命周期租约与全局写锁内暂存精确的前后正文、inode、题目身份、世代和请求摘要。文件替换先于问题事务提交；事务未提交则按精确所有权回滚文件，已提交则补齐正文事实。Ledger正文事实与`reflection:`前缀op_results同事务，重放不重复提交。启动和全库备份恢复未完成意图，外部编辑导致所有权或哈希不匹配则停止并保留现场；旧世代意图转obsolete。历史摘要只使用有效错因文字，不展示隐藏JSON。真实中断回归见`tests/test_reflection_markdown.py`。

## 复习计划单题处置与结单快照

`session.entry_skip` 按 `session_id` 和 `entry_id` 记录布尔决定，撤销沿用同一种事件。增量与全量投影均将当前跳过决定写入 `session_projection.closeout_json`。跳过没有关联 Review，原计划的活动占用保留至结束。

`session.complete` 可带 `completion`。快照含结束时间、各类别计数和每个原条目的身份、类别及原因。旧无快照完成事件按原状态重放。结单后的题库状态与历史修正仍可改变当前题目可用性和反馈有效性。显式 `session.restore` 清除当前快照与完成时间，保留已发生的结单事件和手动跳过决定。

升级给派生表补列并依照当前投影版本重放。旧代码的投影会忽略活动跳过并省略结单快照，仍能看到传统完成枚举。生产回退须以已有写入范围为准。产生新处置或新结单事实后，保持 Ledger 原链并以支持本契约的代码恢复服务。

助手申请整节替换时先核对本次运行是否读完整节或全文、读取哈希是否仍匹配实际文件；完整读取只用于准备阶段。正式批准仍以审核快照、领域写入回执和 Ledger 提交为准。
