# 数据结构

> **速查**
> - 职责：稳定题目身份、SQL 读模型、按需 CSV、Markdown 与活动配置；独立存储见分册
> - 入口：`omrs/data_repository.py`、`omrs/config_repository.py`、`omrs/common.py`、`omrs/indexing.py`
> - 不变量：题目结构化元数据、复习状态与 Session 以 `ledger.db` 为事实源，CSV 只作按需导出与首次迁移输入；展示板、助手、草稿、收件箱、标注集、运行记录和作业帮来源各有独立存储
> - 必跑测试：`tests/test_history_projection.py`、`tests/test_question_records.py`、`tests/test_content_integrity.py`、`tests/test_data_runtime.py`、`tests/test_logging.py`
> - 相关：`AI/ledger.md`、`AI/security.md`、`AI/mcp-storage.md`

> 对应源文件：`omrs/common.py`、`omrs/indexing.py`

> 题目结构化元数据、反馈、记忆状态与 Session 的可信来源是 `错题/.omrs/ledger.db`；运行时通过 `data_repository` 查询 SQL，CSV 只在显式导出或备份时流式写出，启动、扫描和普通反馈不生成。无 Ledger 提交的迁移输入可读取旧 CSV；正式运行不依赖镜像。Markdown 是题目正文的工作文件，已入账版本保存在 Ledger 的 `blobs` 表。展示板、助手对话、草稿、收件箱和标注集使用各自的文件或数据库，不由 Ledger 重放；存储路径见 `AI/data/storage.md`，Ledger 边界见 `AI/ledger.md`。

Vault根的`.omrs-maintenance/`保存生命周期锁、世代、恢复预检与journal，独立于可交换的`错题/`；Git与`错题/`一起忽略该维护目录，防止把暂存的个人数据或恢复材料纳入源码提交。备份与恢复边界见`AI/backup.md`。

锁屏入口的 WebGL 场景只读取静态资源，不写入 Vault、Ledger、配置和题目文件；PIN 会话仍由 `auth.json`、进程内存会话与记住此设备的 `sessions.json` 管理。动画强度和短期降档记录只保存在当前浏览器，键名与有效期见 `AI/frontend/shell.md`；自定义背景继续读取既有入口背景配置。

框选服务源码位于services/boxdetect，独立私有目录保存管理员摘要、Key摘要、请求原图／回执及模型选择；不访问题库或重写训练managed指针。OMRS连接Key独立存在 `错题/.omrs/boxdetect/service.json`，不进入通用配置响应。训练与旧受管格式见 `AI/data/storage.md` §8，新服务存储见同文档§12，协议见 `AI/boxdetect.md`。

作业帮网关连接配置、搜题原图、原像素题框、候选、后端渲染与 AI 结果在独立私有目录；设备与账号会话由独立网关持有，OMRS不迁移旧凭据；人工核对创建时才写 question.create 和同事务 op_results 回执。预留身份及冻结内容保留到原记录重试，普通创建跳过预留 UID，工作区扫描不抢先入账。目录格式见 `AI/data/storage.md` §11，协议见 `AI/zuoyebang.md`。

候选渲染保存手机排版layout版本、CSS宽度及输出倍率，图片尺寸保持物理像素语义；缺少layout的旧记录照常可读。重新生成建立新记录，不原地迁移旧PNG、创建预留或正式题目。

---

MCP新题的SVG原字节与SHA-256保存在drafts.db的独立配图块，source_images仍只表示来源位图。批准后保存正式SVG附件及Obsidian引用；草稿迁移与恢复见`AI/drafts.md`，结构见`AI/data/storage.md`。

## 1. UID 规则

科目与分类保存在 `错题/<科目>/<分类>/` 目录中；`<科目>/<科目>.md` 是科目索引，`<分类>/<分类>.md` 是分类锚点。零题分类也使用这套目录与锚点，不创建假题或平行分类数据库。统一词表将有效锚点与已有题目投影合并，按科目隔离同名分类。

- UID = Markdown 文件名（不含 `.md`）。
- 文件名必须以数字结尾，例：`三角函数1.md`、`工业流程题3.md`。
- UID 与文件路径只在活动题目中唯一；归档行保留原身份，允许新活动题复用显示编号。`question_id` 永久关联原题，混传编号和身份不一致时返回 409。
- 可以通过网页迁移或文件管理器改名；系统依靠 Markdown YAML 的 `_omrs_id` 识别同一道题，历史反馈引用隐藏 `question_id`，不会只靠 UID 关联。

---

## 2. mastery_data.csv（兼容投影）

路径：`错题/.omrs/mastery_data.csv`

| 字段 | 类型 | 说明 |
|---|---|---|
| `UID` | string | 题目唯一标识 |
| `File_Path` | string | 相对于 vault 根目录的路径 |
| `Subject` | string | 科目（如 数学、化学） |
| `Category` | string | 分类（如 三角函数） |
| `Difficulty` | int(1–10) | 题目的人工难度，重建索引时从 Markdown 同步 |
| `Mastery` | float(0–1) | 按作答累计的掌握度，四位精度，不随时间衰减；新题SQL物理值为0 |
| `EF` | float | 兼容列，固定为 2.5 |
| `Attempts` | int | 累计练习次数 |
| `High_Correct_Streak` | int | 连续高分答对次数，仅供调试，不决定击杀 |
| `Last_Review` | date | 最后复习日期（ISO 格式 YYYY-MM-DD） |
| `Interval` | int | 90% 记忆预测间隔四舍五入的天数 |
| `Due_Date` | date | 按最近练习日期和 90% 记忆预测间隔派生的兼容日期。缺少可靠日期时为空 |
| `Repetition` | int | 末尾连续答对次数，答错重置为 0 |
| `Kill_Count` | int | 累计成绩；首次／重新击杀、到期高分通过时加1，提前练习不增加，降级不清零，不参与排期，见 `AI/algorithm.md` |
| `Revive_Stage` | int | 复核档位，普通题0，击杀题1–5 |
| `Revive_Anchor` | date | 最近一次累计击杀数增加的业务日期。普通题或待复核旧题为空 |
| `Current_Tag` | string | 状态标签（如 #状态/待攻克） |
| `Entry_Date` | date | 题目录入日期 |
| `Knowledge_Tags` | string | 知识点标签，`|` 分隔 |
| `Labels` | string | 用户标记名称，`|` 分隔；旧 CSV 缺列时按空处理 |
| `Suspended` | 0/1 | 题目停用标记；`1` 时保留题目行供管理/筛选，但不参与调度、统计、分析、反馈或复习导出；没有该列的旧 CSV 按 `0` 处理 |

**注意：** `Last_Review` 历史数据可能包含 `YYYY/M/D` 格式，`parse_date()` 已做兼容。
导出的原列头顺序后追加 `Stability`、`Difficulty`、`Lapses`、`Wrong_Streak`、`Last_Wrong`。第二个 `Difficulty` 是反馈派生的记忆难度。SQLite 读模型以 `Metadata_Difficulty` 保留人工难度，以 `Difficulty` 提供记忆难度。迁移只读旧列，按首个 `Difficulty` 读取人工难度。旧快照用原间隔初始化稳定度，缺少可靠日期则视为待复习。
**注意：** 老 CSV 缺 `Kill_Count` 列按 `0` 处理（即「还没击杀过」），重放不会报错，首次击杀即第 1 次。
**写盘安全：** 该文件经 `save_csv(..., backup=True)` 写入——先写 `.tmp` 并 `fsync`，再 `os.replace` 原子覆盖，避免写一半损坏；覆盖前滚动备份为 `mastery_data.csv.bak.1/2/3`（`.1` 最新，保留 3 份）。仅显式导出/备份生成该兼容文件；普通反馈增量更新SQL，不逐次改写CSV。旧库首次 Ledger 迁移只在原题已有 `页码` 时保留其值；无页码题不补空字段。反馈 `Note`、草稿 note、图片说明及附件有各自语义，迁移页码时不清理。

---

## 3. history_log.csv（兼容投影）

路径：`错题/.omrs/history_log.csv`

**写入方式：** 新增反馈先写 `review.batch_submit`，普通追加增量更新 SQL 的 `history_projection`。显式 `export_legacy_csv()` 才写此兼容文件；统计、推荐、Session 和正式记录均读 SQL。

| 字段 | 类型 | 说明 |
|---|---|---|
| `Log_ID` | string | Ledger 新反馈为 `{commit_id}-{index:03d}`，如 `CMT-000002-001`；`legacy.bootstrap` 导入的旧历史行可能保留原有值 |
| `UID` | string | 题目 UID |
| `Date` | string | `YYYY-MM-DD HH:MM` |
| `Action` | string | 目前固定为 `Feedback` |
| `Sub_Score` | int | 主观分 0–10 |
| `Is_Correct` | 0/1 | 是否答对 |
| `Session_ID` | string | 所属 Session ID |
| `Note` | string | 备注（可为空） |
| `Question_ID` | string | 稳定题目身份；新反馈与重建后的 legacy 历史均写入，用于题目改名/迁移后的分析归属 |

---

## 4. sessions.csv（兼容投影）

路径：`错题/.omrs/sessions.csv`

| 字段 | 类型 | 说明 |
|---|---|---|
| `Session_ID` | string | `EXP-YYYYMMDDHHmmss`（含冲突后缀 A-Z） |
| `Created_At` | string | 创建时间 |
| `Subject_Filter` | string | 科目筛选条件（空=全科） |
| `Count` | int | 题目数量 |
| `UIDs` | JSON | 题目列表，新格式为 `[{"uid":"...","source":"due|proficiency"}]`，兼容旧格式 `["uid1","uid2"]` |
| `Status` | string | `active`（待完成）、`paused`（已暂停）或 `completed`（已完成） |
| `Completed_At` | string | 完成时间（可为空） |

临时调度（`TMP-` 前缀）**不写入**此文件。

正式计划暂停和恢复通过 Ledger `session.pause`／`session.resume` 派生同一 Session 投影的状态，不新增独立存储或改写旧事实。暂停保留条目、来源、创建时间及反馈历史，不改熟练度或复习日期；恢复须检查当前活动计划的稳定身份占用。重复设置同一状态不追加事实；已完成或已撤销计划不接受暂停和恢复。
**注意：** `UIDs` 是 Session 绑定条目的兼容 JSON；每项含 `entry_id`、`question_id`、`uid_at_creation`、`uid` 和 `source`。`source` 字段标记题目来源（`due`=到期列表，`proficiency`=熟练度列表）。反馈记忆转换对所有来源一致。

复习调度工作台提交 `POST /api/confirm-schedule` 时传 `persist:true`，所以单题选择也写入 Ledger 并生成正式 `EXP-` Session；旧客户端省略该字段时仍按单题 TMP 兼容路径处理。正式 Session 的选择在写入前去重，并拒绝无效身份、非法来源、停用题和 active Session 重复占用。

Session 中的 `source` 保留反馈来源，复盘和回执可以按来源追踪。分批反馈只更新已提交题目，`pending_uids` 是权威 `entries` 的兼容派生。条目按稳定身份计算 `feedback_submitted`，移动后用当前 UID 展示；归档保留原绑定，停用不列入待反馈，无法证明旧身份的条目标为 `unresolved`。这类条目须经 `/api/session/bind` 人工指定并追加 `session.items_bind`；禁止从当前 UID 静默推断。有效条目全部提交后状态变为 `completed`。

---

## 4.1 ledger.db

路径：`错题/.omrs/ledger.db`

核心表：

- `commits`：不可变提交链。
- `question_projection` / `question_knowledge_points`：题目结构化投影；`question_projection.created_at` 是可空的 Ledger 创建时间。首次 `question.create` / `question.create_external` 写入提交的 UTC 时间；移动、结构化修改、停用与恢复沿用原值；`legacy.bootstrap` 题为空。旧库启动时由 `ledger.init_db()` 自动补列。
- `mastery_projection`：保存 `stability`、`difficulty`、`lapses`、`wrong_streak`、`last_wrong_at`，以及累计击杀数、复核档位与最近确认日。旧库通过 `ALTER TABLE` 补列；当前投影重放有效反馈后发布，保留原始Ledger，重算失败不发布部分投影。
- `session_projection`：Session 稳定绑定条目投影，`closeout_json` 存放当前跳过字典和可选结单快照。启动补列后重放 Ledger。兼容 CSV 仍使用既有列和原条目顺序。
- `history_projection`：有效反馈的 SQL 行，按 `question_id`、Session、业务日期建立索引；保留原 `recorded_at` 和业务 `review_date`，记录每条反馈的练前记忆预测 `pre_recall`。
- `active_config`：完整活动配置、revision、mirror_hash、mirror_pending 及上次镜像哈希。
- `projection_meta`：已发布 seq、head hash、policy hash 和 projector version。
- `projection_review_corrections` / `projection_session_corrections`：当前有效分支的 SQL 修正索引，不在进程内累积全量修正载荷。
- `workspace_fingerprint`：Markdown 工作区自检指纹。
- `blobs`：已入账题目 Markdown 全文（`hash` = 正文 sha256，`content`，`created_at`）；当前缺失版本可在启动时经身份和哈希校验增量回填，历史缺失版本可用 `content-recover` 从核验副本显式补入。已有损坏 blob 不会被覆盖，旧哈希不能由当前文件代填。清单、原子性和恢复边界见 `AI/ledger.md` §10。
- `op_results`：创建与 Ledger 事务中的幂等回执；收件箱跨库失败只补回执，不重新创建题目。普通即时练习以feedback:instant:前缀保存轮次／question_id的首次完整结果，反馈事实保留practice_round_id。正式题目审核使用 `ai-review:<operation_id>` 保存有效补丁摘要、稳定题目身份、前后正文哈希、实际字段、提交与无变更结果，和正文事实同事务。
- `content_version_refs`：正文版本的题目/哈希/首次提交索引，MCP 版本按 SQL 分页；索引可从不可变 Ledger 重建。
- `snapshots`：当前状态的持久快照，不包含全量历史反馈或修正载荷。保留最近 2 个，使用前验证 policy hash、head hash 和 projector version；缺失或不匹配时流式重建。

旧 CSV 可删除并从 Ledger 重建；Ledger 不应删除。

---

## 5. Markdown 题目格式

公式使用 `$…$` / `$$…$$`。MCP 新建 / 修订草稿与正式改题提案会自动把同一行 `\(...\)`、可跨行 `\[...\]` 转成对应美元定界符，保留 TeX 命令与正文换行；代码、已规范公式、转义和未配对定界符不改写。错因原话 `cause_statement` 与原请求摘要保留原输入。旧正文的兼容只发生在网页预览和新导出中，不迁移已有文件、blob 或历史哈希。

```markdown
---
_omrs_id: OP-000001
科目: 数学
分类: [[三角函数]]
难度: 7
相关知识点:
  - "[[二倍角公式]]"
  - "[[辅助角公式]]"
标记:
  - 考前必看
  - 计算失误
tags:
  - 状态/待攻克
录入日期: 2026-06-12
---

# 题目

题目内容……

# 备注

## 错因

## 关联

# 答案

答案/解析……

# 历史

<!-- 该区域不再作为算法事实源；网页时间线读取 Ledger。 -->
```

> **录入说明**：`POST /api/create` 除建骨架外，可直接写入 `# 题目`、`# 答案`、以及 `# 备注` 的 `## 错因`（由 `cause` 字段写入，导出会带上；`## 关联` 子标题保留）；新题不写 `页码`。旧题原文和 Ledger 中的页码证据保留，普通编辑按新格式保存。题目图存为 `错题/附件/<uid>-<omrs_id 短后缀>-q-N.<ext>`（如 `力学1-0135-q-1.png`）并嵌入 `# 题目`，答案图存为 `<uid>-<omrs_id 短后缀>-a-N.<ext>` 并嵌入 `# 答案`（短后缀避免迁移后附件覆盖）。「AI 自动识别」支持三种用途：`classify` 读题目图补全科目/分类/难度/相关知识点（不抄题；知识点可与分类重叠），`question_text` 读题目图把题目正文提取为文本，`answer` 忠实转录答案图内全部可见答案、解析、推导与步骤——最终以文件实际内容为准。

创建题目写出 Markdown 和附件后，若 Ledger 提交失败，文件保留为可能的唯一正文副本，不在失败清理中删除；后续由工作区扫描或原草稿入库恢复路径核对身份和内容。

> **LaTeX 公式（导出 HTML）**：题目/答案/错因中的 `$...$`（行内）与 `$$...$$`（行间）会在 HTML 导出里由内联 KaTeX 渲染；A4 与屏幕版导出都会把 KaTeX CSS/JS/字体嵌入单个 HTML 文件，离线打开仍可显示公式。若 KaTeX 资源缺失或个别公式解析失败，会安全降级为原始公式文本。Obsidian 内仍按其自身 LaTeX 渲染显示。注：旧 docx 导出曾用 `_latex_to_omml` 转 Word 原生公式（OMML），已随 docx 一并移除。

> **Markdown 表格支持子集**：题目或答案可写“表头行 + `---` 分隔行 + 数据行”的管道表格，单元格内的竖线写为 `\|`。主程序预览、A4 和屏幕版会渲染为真实 `<table>`，公式仍走 KaTeX；主程序预览也能渲染备注中的表格，但当前导出只把题目和答案送入结构化表格解析。缺单元格补空，超出表头的单元格忽略，对齐冒号当前不保留语义；A4 导出时 `a4_two_columns=false` 表示仅排左栏、右半页留白，表格仍按双栏左栏宽度排版；前端在参数面板选择栏模式。

### 历史记录格式（兼容）

新 Ledger 反馈的 payload 可含提交时固定的 `subject`、`question_summary`；新正文更新可含 `change_summary`，新移动事件可含 `from_category`。题面短句在截断前移除成对双星号。它们只为历史卡摘要服务，不影响投影算法；旧 commit 保持原样，缺值时不从当前题目或熟练度补造。
```
YYYY-MM-DD 主观:N, 对/错[, 备注:文字]
```

Markdown `# 历史` 不作为算法输入，也不会由反馈流程追加。`/api/question` 仍把该小节原文放在 `history` 字段里（纯兼容显示），正式练习记录是同一响应的 `records[]`（由 Ledger 的SQL历史投影派生，见 `AI/api.md`）；`common.py::parse_history_lines()` 与前端 `parseQHistory()` 只在老后端没给 `records` 时才用来解析旧手工行。已入账的完整 Markdown 版本可通过 `/api/question/content/history` 列出、`/api/question/content/version` 取回；活动题目可经 `/api/question/content/restore` 还原到属于该题、哈希和 `_omrs_id` 均匹配的版本。结构化 `state.restore` 不会自动重写 Markdown 文件，未入账的旧正文和附件二进制文件不在此版本保证内；细节见 `AI/ledger.md` §10。

`相关知识点: []` 是显式清空知识点标签的结构化更新。工作区扫描将该空列表写入 Ledger 的题目元数据投影，并在重建 `mastery_data.csv` 时保持 `Knowledge_Tags` 为空；它不会回退到该题此前的知识点标签。

### 标签约定

| 标签 | 含义 |
|---|---|
| `状态/待攻克` | 尚未掌握，正在复习 |
| `状态/已击杀` | 高分答对，视为掌握 |
| `标签/易错坑` | 曾高分但答错（粗心/陷阱） |

`tags` 中的状态和知识点兼容旧题格式；v1.14.0 的用户自定义横切标记单独使用
顶层 YAML 列表 `标记:`，不要把它写回 `tags`。`标记: []` 是显式清空，
标记名称按出现顺序去重，名称本身不保存 `labels.json` 的内部 id。

---

## 6. 重建索引行为（`build_index()`）

`build_index()` 当前不是直接把 CSV 当作事实源保留字段，而是按以下顺序执行：

1. 确保 Ledger 已完成迁移引导（`ensure_ledger_bootstrap()`）。
2. 扫描工作区并记录新增、移动、元数据变化或消失（`scan_workspace()`）；发现冲突时中止。
3. 更新 SQL 题目、熟练度、反馈和 Session 读模型；启动、手工及后台扫描都不生成或轮转 CSV。
4. 读取重建后的 SQL 熟练度投影返回题目行，并写入 `INDEX` 运行日志；HTTP 通过 `return_scan=True` 同时取得本轮扫描回执，避免重复扫描。

需要兼容 CSV 时运行 `python3 omrs_engine.py --vault <Vault路径> export-csv`，通过 `export_legacy_csv()` 流式导出当前 SQL；既有 CSV 仍可作为首次迁移输入，扫描后的读取与更新不依赖它。

扫描对象仍是所有以数字结尾的 `.md` 文件；Markdown 元数据同步到 Ledger/题目投影，Mastery、EF、Attempts 等学习状态由 Ledger 重放，不由旧 CSV 覆盖。

---

## 7. 日志文件

路径：`<vault>/logs/omrs_YYYY-MM-DD.log`（位于 vault 根目录下的 `logs/`；标准启动 `python omrs_engine.py serve` 时 vault=仓库根目录，即 `logs/omrs_YYYY-MM-DD.log`）

按北京时间分日，时间戳带 `+08:00`，由 `omrs/log_utils.py` 记录以下事件：

| 事件类型 | 触发时机 |
|---|---|
| `FEEDBACK` | 反馈数据库事务提交成功后，逐条记录本次新增反馈；无效、幂等复用及回滚条目不记录 |
| `SCHEDULE` | 每次调度执行后 |
| `INDEX` | 每次重建索引后 |

反馈诊断含 UID、稳定 question_id、Session、Ledger commit_id、分数、真实作答前后掌握度及 `mastery_semantics=answer-v1`；首练前掌握度为空，不含题面与笔记。诊断是尽力留痕，不构成业务事实源或崩溃时的恰好一次保证；正式反馈与幂等回执仍由Ledger事务决定。

运行日志及AI请求日志每个文件最多8MiB，按完整记录轮换为`.1`、`.2`、`.3`；新文件权限0600，目录锁串行化线程和跨进程写入。运行目录仅清理符合OMRS日期命名的普通文件，保留含当天在内30天，受管文件合计最多64MiB，超限先清理较早记录；自定义日志、无效日期文件及链接不参与删除。清理在下一次写入触发，不启动后台服务，也不清理`AI/logs/`或数据库。

旧超限文件在下一次写入时清理；AI请求单条超过8MiB时用含`truncated:true`和`original_bytes`的JSON说明代替正文，仍保持JSONL完整。写入、轮换、目录锁或清理失败只向标准日志输出固定中文警告，全进程每60秒至多一次，不回显路径、原始异常或记录正文，不把已完成业务变为失败。AI请求开关与内容范围见`AI/agent.md`；导出仍读取所选文件的原始字节。

### optimization_log.jsonl

路径：`错题/.omrs/optimization_log.jsonl`

设置页“优化”块的审计日志，一行一个 JSON：`quick_scan`、`compress`、`backup.export`、`backup.import.prepare`、`backup.restore`。记录时间、文件数、字节数、任务 ID、跳过原因和错误摘要。该文件属于活跃 `.omrs` 数据，会计入设置页“数据链”大小；用户导出的备份 zip 不保存在数据目录中。

---

## 8. config.json

路径：`错题/.omrs/config.json`

| 键 | 类型 | 说明 |
|---|---|---|
| `allow_external` | bool | 是否绑定 0.0.0.0（见 `AI/frontend/settings.md`） |
| `lan_pin_exempt_cidrs` | string[] | 直连免 PIN 的私有局域网 CIDR；默认空列表，代理请求不豁免 |
| `entry_background` | object | 入口锁屏背景配置：`mode` 为 `black-hole` / `custom`，`style` 当前为 `gaussian-blur`，`blur_px` 为 0–32，`asset` 为当前媒体的 `{id,kind,mime,bytes}`；缺失或损坏时按黑洞读取 |
| `agent_enabled` | bool | AI 助手总开关，默认关 |
| `agent_base_url` / `agent_api_key` / `agent_model` | string | 助手的模型接口；地址与密钥留空沿用 `ai_*`，模型必填；密钥不回显 |
| `agent_compat` / `agent_compat_overrides` | string / object | `openai` 使用 Responses，其余预设使用 Chat Completions；可用 `responses_reasoning_summary:false` 关闭摘要请求；覆写不切换协议，见 `AI/agent.md` §2 |
| `agent_max_output_tokens` | int | 助手每轮模型请求的最大输出 Token，默认 10240，允许 1–65536 |
| `agent_limits` | object | `rounds` / `calls` / `writes` / `concurrent`，只能比默认值小 |
| `agent_debug_log` / `agent_vision` | bool | 模型请求日志开关；是否把聊天附图直接交给主模型 |
| `draft_mode` | string | AI 录题方式：silent（默认，只建草稿）/ confirm（可申请确认入库） |
| `draft_crop_mode` | string | ask（默认，卡片选择 AI 框/我来框）、auto（建草稿后排检测任务）、manual（去草稿区处理） |
| `draft_train_default` | bool | 新聊天图片的训练开关初值，默认 false；不覆盖已有图 |
| `draft_force_crop` | bool | 新建有来源图的全文字草稿也生成强制训练任务，默认 false；不影响入库 |
| `draft_discard_keep_days` | int | 丢弃草稿保留天数，默认 7；清理仍检查共享引用 |
| `tuning` | object | 算法可调参数覆盖，包括记忆权重、评分阈值、练习量、目标记忆预测范围和复核档位阈值。废弃键在保存时清理，校验见 `AI/algorithm.md` |
| `ai_base_url` | string | AI 接口基础地址（OpenAI 兼容，如 `https://api.openai.com/v1`） |
| `ai_api_key` | string | AI 接口密钥（Bearer），仅存本机 |
| `ai_model` | string | 默认 AI 模型名；需支持图片输入，如 `gpt-4o` |
| `ai_thinking` | bool | AI 识图是否启用思考，默认 `false`；仅 `deepseek-flash` 显式支持，其它模型沿用服务商默认行为 |
| `ai_model_detect` | string | 收件箱框选模型；为空回退 `ai_model` |
| `ai_model_extract` | string | 收件箱转文本模型；为空回退 `ai_model` |
| `ai_model_classify` | string | 收件箱分类模型；为空回退 `ai_model` |
| `ai_restrict_tags` | bool | 「AI 自动识别」是否把相关知识点限定在「已有分类 ∪ 已有知识点」内。默认 `true`（缺失按 `true`）；`false` 时允许 AI 在无贴切已有项时新建知识点（上限 4 个） |
| `inbox_detect_provider` | string | 框选提供方：`vlm` / `local_http`（旧 `template` 值运行时按 `vlm` 处理），默认 `vlm` |
| `inbox_local_detect_url` | string | `local_http` 的 POST 地址，默认空 |
| `inbox_blind_every` | int | 每 N 张盲标，`0` 关闭，默认 `0` |
| `inbox_auto_ready_conf` | number | 自动提取的最低置信度（键名保留兼容，仍需人工审核），`0` 关闭，默认 `0` |
| `inbox_auto_on_upload` | bool | 上传后自动排队处理，默认 `false` |
| `inbox_discard_keep_days` | int | 丢弃原图保留天数，默认 `7` |

SQLite `active_config` 是完整运行时事实源，`config.json` 是镜像和手改后重启的入口。`save_config()` 按顶层键合并并验证完整候选，返回发布`revision`、`mirror_pending`、完整 `tuning_effective`、`tuning_defaults` 与实际 `recalculation` 结果。算法参数变化在同一事务内流式重算全部历史、发布投影与 policy hash、脱敏审计、活动配置及`storage_meta`重算摘要；失败保留旧值。重算摘要含状态、题量、有效反馈量、耗时、policy hash和投影版本，不含秘密。读取配置版本与摘要使用同一SQL读事务，跨进程不能读到混合版本。后续修正和 `state.restore` 也采用当前参数。AI、收件箱与算法保存即生效；改变监听地址仍需重启。

镜像在短`BEGIN IMMEDIATE`写事务中复查活动版本，使用0600临时文件、fsync和原子替换，只有最新版本能写回；旧发布者返回`superseded:true`及最新状态。Windows目录刷盘复用生命周期平台适配，不新增依赖。镜像失败时数据库已生效，返回 `mirror_pending:true`；监听前先补镜像，正常手改通过同一发布路径导入。待同步时发现第三方不同编辑会保留原文件和`.active-conflict.json`，接口返回`mirror_conflict:true`，启动前报冲突；镜像缺失直接从活动配置修复。配置审计只存变更键名和算法参数，不存 API 密钥。

入口自定义媒体位于 `错题/.omrs/entry-background/`，文件名由服务端生成并按当前资源 ID 加白名单扩展名保存。每次只保留一个当前自定义媒体；替换成功后删除旧媒体，切回黑洞保留该媒体以便再次切回。它位于 `.omrs` 内，随现有完整备份与恢复流程一起打包，不进入题目图片压缩任务。

`错题/.omrs/auth.json` 保存远端 PIN 的随机盐、PBKDF2-SHA256 哈希、空闲分钟数与长期登录时长（`remember_idle_days` 7–90、`remember_absolute_days` 30–365，非法值回默认 30／90）；写入时使用临时文件替换并设为仅文件所有者可读写。临时会话令牌只保留在服务进程内，重启后失效。`错题/.omrs/sessions.json`（0600，原子替换）保存「记住此设备」的长期会话：`{version:1, sessions:{<令牌SHA-256>: {id, issued, last_activity, warning_ack, generation, pin_verified_at, device_name, last_ip}}}`，不含令牌明文和 UA 原文；改／停用 PIN 与整库恢复清空它，全库备份不包含它。`错题/.omrs/mcp_keys.json` 保存 MCP Key 的 SHA-256 摘要、key_id、名称、scope、创建 / 到期 / 吊销 / 最近使用时间等元数据，不保存明文，文件权限为 0600；同目录锁文件串行化 Web/CLI 生命周期更新，明文只由创建接口返回一次。`GET /api/config` 不返回 `ai_api_key` 或 PIN 哈希，仅提供已配置状态；备份包含 `错题/.omrs/`，因此备份下载仅供本机、显式豁免的直连局域网设备及已登录远端使用。

---

## 9. File_Path 分隔符注意

历史数据的 `File_Path` 可能含 **Windows 反斜杠**（如 `错题\数学\xx.md`，数据在 Windows 上录入）。读取题目文件时需归一化：`get_question_content()` 与 `analytics._question_images()` 已做 `replace("\\","/")` 后再 `os.path.join`，保证 Linux/Windows 都能命中。新增读 md 的代码也应照此处理。

## 10. JSON 交换格式（屏幕版 / 外部 AI 反馈回传）

当前只保留**反馈 JSON** 这一种外部导入格式（不落盘、不进 CSV，仅在导入框/剪贴板流转）。题目录入页不再提供外部 AI 题目 JSON 队列导入；录题仍走表单、图片粘贴和内置 AI 识别。

**反馈 JSON** 可由屏幕版「复制作答 JSON」生成，也可由反馈页「复制 AI 反馈提示词」交给外部 AI 按批改结果整理后生成。解析经 `assets/app/features/feedback/importer.js::parseLooseJson`：容忍 ```` ```json ```` 围栏包裹；顶层接受完整对象、`items` / `feedbacks` 数组字段或裸数组。

```json
{"type":"omrs-feedback","version":1,"session_id":"EXP-20260610213000",
 "exported_at":"2026-06-10 21:30","total":16,"graded":12,
 "items":[{"question_id":"OP-000001","uid":"三角函数1","is_correct":true,"sub_score":9}]}
```

仅包含**已判定**的题。导入侧（`assets/app/features/feedback/importer.js::planFeedback`，条目转换在 `state.js::fbImportFeedbackRows`）：`is_correct` / `correct` 经 `looseBool` 宽松解析（true/1/"对"…），`sub_score` / `score` 缺省按对→10 / 错→4、钳 0–10 取整；`session_id` 在 SQL Session 中则自动选中关联，否则仍按该 ID 填入待提交反馈（TMP- 临时卷亦可），为空按手动录入。导入只填充前端表单，**不会直接写 `history_log.csv`**；须人工核对后提交，提交才追加 Ledger 并重建投影。若误贴旧题目 JSON，会提示当前只支持反馈 JSON。

---

## 11. 独立存储分册

报告、收件箱、标记定义、展示板、助手、标注、草稿、训练目录与系统记录的现行结构见 `AI/data/storage.md`；这些存储不由学习 Ledger 重放，完整备份和恢复须覆盖全部独立数据库及文件。

## MCP 调度技术回执

正式复习计划沿用现有 Ledger Session 与 SQL 投影，未增加定时任务存储。ledger.db 的 op_results 复用 mcp:session: 命名空间保存幂等结果，与业务事实及投影同事务；回执不作为学习事实重放或撤销。格式与恢复边界见 AI/mcp-storage.md 的「复习调度回执」。

## 正式题目审核补丁

`omrs/question_update.py` 将题目修改绑定 `uid`、`question_id`、完整 `expected_content_hash` 和 Vault 世代，只允许 `question_text`、`answer_text`、`cause`、`note`、`knowledge_points`、严格整数 1–10 的 `difficulty`、已存在的 `labels`、静态 SVG 配图 `diagrams` 和已有 PNG/JPEG/GIF 引用的位图操作 `image_edits`。配图结构及安全约束见 `AI/question-svg.md`。人工修订沿用原提案的字段白名单，MCP 与已送审助手提案长期保留、expires_at=null；旧 MCP 待审期限不再限制批准。原 MCP 请求摘要不变，有效补丁另算摘要。身份、科目分类、状态 tags、录入日期和历史正文不能通过该补丁修改。

`note` 只读写 `# 备注` 下的 `## 补充备注`；旧裸备注、`## 错因`、`## 关联` 和陌生子节保留。题干、答案拒绝一级标题注入，错因与补充备注同时拒绝一、二级标题注入；已有重复系统节拒绝修改。原 Obsidian 和标准 Markdown 图片的字面引用、重复次数、顺序和所属节保留，省略原图片时自动附回；正文文字补丁不接受新增图片、外链图片、HTML 图片或 data URL 图片，静态 SVG 通过 `diagrams` 新增或替换，已有 PNG/JPEG/GIF 通过独立 `image_edits` 按引用替换、裁剪或移除。

知识点与标记拒绝换行和控制字符，使用 JSON 双引号字符串编码 YAML 列表；受限 frontmatter 解析器解码引号和反斜杠，投影保存真实值。审核库 `错题/.omrs/ai_review.db` 保存待审与已处理操作及助手权限/送审上下文；每对话权限存 agent.db，送审提案长期保留，普通重启不清除，恢复废止未终结许可。位图替换提案的原始 Base64 保存在审核payload以支持批准执行及恢复，详情响应会移除该字段；完整备份覆盖审核库。实际正文、附件、Ledger 与跨文件 journal 的原子边界见 `AI/ledger.md`。

## 标记整理批次

标记整理不改变 labels.json 与题目 YAML 的格式；受限 journal 在 `.omrs-maintenance/label-plans/` 保存替换前后内容、哈希、文件身份与世代。回执私有撤销材料仅在 Ledger，公共结果不含该字段。

## 标记整理审批

分片准备草稿只在内存，绑定来源、对话或密钥与 Vault 世代，闲置三十分钟清理；最多六十四份、总量十六 MiB。正式标记提案保存到 ai_review.db，完整内容不依赖草稿存在。

## 整批标记归类

标签批次读取屏障独立于普通业务写锁；恢复冲突保留 journal 和文件现场。正式回执包含校验过的私有撤销材料，Web/MCP/模型结果去掉私有字段。

## 分类与UID分配

创建和移动共用分类有效性校验：拒绝点开头目录、控制字符和保留符号，避免题目进入扫描排除目录。移动在业务写锁内使用统一UID分配，避开已存在题目以及草稿／收件箱／作业帮入库预留；失败入库继续保留原UID用于重试。正式反馈回执使用既有op_results表，数据格式见AI/ledger.md。

## 题目 SVG 附件

静态配图以原字节保存在附件目录，正文使用 Obsidian 图片引用。受管名称绑定稳定题目身份和完整内容哈希；变化另存新名，读取核对哈希，旧图保留供正文历史恢复。SVG没有独立Ledger二进制blob，须随全库备份保留；容量统计计入图片，位图压缩跳过SVG。规范、入口及派生PNG见 `AI/question-svg.md`。

正式题目位图的审核替换与裁剪同样生成 question_id 和内容哈希绑定的新附件；批准后切换 Markdown 引用，原文件不覆盖或删除。裁剪结果转为 PNG，静态图片可裁剪，动画图片可替换或移除。位图附件不进入 Ledger `blobs`，正文历史恢复依赖原附件仍在；需随附件目录一起备份。实际写入与恢复见 `AI/ledger.md`。

## 问题领域

`错题/.omrs/problems.db`保存问题、错因身份索引、审计、幂等回执和调度默认，`错题/.omrs/problem-assets/`保存内容寻址附件。错因当前正文统一保存在原题Markdown，不保留第二份可编辑数据库正文；其正文变化进入Ledger的内容历史，不产生作答或改变学习状态。正式Session的首页提醒字节与摘要原子包含在session.create事实中；详见`AI/problems.md`、`AI/data/storage.md`。

问题对象的可选deleted_at标记回收站，缺失或空值表示正常问题，恢复只清空该标记；schema仍为1。批量管理沿用同一SQLite事务、CAS和receipts，逐项事件保存移入回收站、恢复或状态变化。问题、材料links、附件及独立错因均保留，全库备份按原problems.db边界包含回收站；既有错因修订或再次发生可保留历史关联，不重开已删除问题。

## Markdown 错因记录格式

错因节位于`# 备注`下的`## 错因`，兼容`## 错因记录`。没有日期标题的旧裸文本整体作为日期未知记录；普通读取不改文件、不猜发生时间。手写简式可用三级日期标题，正文支持Markdown：

```markdown
## 错因
### 2026-11-15
> 除以负数后漏改不等号方向，下次先检查符号。

### 日期未知
> 原先记下的错因，发生日期尚未确认。
```

应用保存时三级标题为`### YYYY-MM-DD · REF-…`或`### 日期未知 · REF-…`，标题后紧跟自动生成的`omrs-reflection` JSON注释；正文逐行加`>`，读取还原原始Markdown，避免内部标题变成系统分节。注释保存format=1、稳定编号、发生以外的时间、来源、问题关联、再次发生引用、revision、撤回标记、正文摘要与完整修订事件；修改正文和日期即可，不应自行伪造元数据。应用首次保存会将同题旧裸文本、旧数据库记录一起归入该格式，保留原文与已知来源。

直接改Markdown后按文件读取，数据库entry_ref只保存记录编号及question_id；从文件移除记录不会被身份索引补回。旧库归并在正常serve启动完成，旧数据库审计和回执保留；归档无工作文件的记录保持只读兼容。`错题/.omrs/problems.db`与文件的跨存储写入由Vault根`.omrs-maintenance/reflections/`意图收束，备份前先恢复；协议见`AI/ledger.md`。

## 调度提醒素材

`problems.db`的objects新增kind为schedule_reminder的不可变素材：SR随机身份、name、revision=1、source、UTC created_at及snapshot（svg、src和sha256）。settings.schedule_banner可带reminder_id，同时保留SVG快照；关闭后保留可重新选择的素材，删除默认素材则清空设置并推进revision。旧单模板按内容摘要只读映射为legacy身份，不在查询时迁移写库。

创建回执位于同库receipts，绑定调用方和request_id；相同内容复用结果，不同内容拒绝；回执只存元信息，不复制SVG字节，素材已删除时重试明确失败且不复活。最多64张、SVG总字节4MiB，单张256KiB，事务完整校验后写入。素材不进入学习Ledger，正式Session创建时继续快照SVG，因此素材删除和默认变化不改变历史。素材、默认、回执随全库备份保存。
