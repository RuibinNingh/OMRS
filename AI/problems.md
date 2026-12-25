# 问题中心与错因记录

> **速查**
> - 职责：独立问题、题目材料关联、Markdown 多次错因、修订审计与原生回执
> - 入口：`omrs/problems.py`、`omrs/problem_progress.py`、`omrs/problem_graph.py`、`omrs/problem_search.py`、`omrs/reflection_markdown.py`、`omrs/reflection_journal.py`、`omrs/problem_store.py`、`omrs/problem_review.py`、`omrs/problem_writing.py`
> - 不变量：稳定question_id；不改变熟练度、Attempts、EF、到期或Session进度；普通读不建库
> - 必跑测试：`tests/test_problems.py`、`tests/test_problem_progress.py`、`tests/test_problem_graph.py`、`tests/test_reflection_markdown.py`、`tests/test_mcp_problems.py`、`tests/test_question_workflow.py`、`tests/test_schedule_banner.py`、`tests/e2e/problems.py`
> - 相关：`AI/frontend/problems.md`、`AI/data.md`、`AI/ai-review.md`、`AI/backup.md`

## 领域与身份

问题允许无关联题，题目与问题多对多。状态为analyzing（待分析）、working（处理中）、verifying（待验证）、resolved（已解决）、parked（搁置）。状态切换必须提供理由，允许跳转和重新开启，不推导任何学习成绩。

## AI 问题写作

`omrs/problem_writing.py` 统一提供 MCP 和助手的写作规则、参数说明与 `prepare`。创建前先搜索，已有问题优先关联。标题只概括一个可复用的具体错误模式，建议 6–12 字，单行必填，上限 16 字。说明可空，建议 1–2 句交代表现和纠正动作，上限 120 字。AI 不主动分配处理状态，不重复题干、答案或长篇学习建议。

按去掉首尾空白后的 Unicode 码位计数，标点、内部空白和公式源码照计。说明只扣除已保存的受管附件 `![](PA-…扩展名)`，附带替代文字的 Markdown、外部链接和不存在的文件按普通文本处理。联合录题后加的附件独立处理。超过限制时提示实际字数、上限和改写方向，不截断或自动拆分。

只在新建提案或联合录题草稿之前调用。`update_problem` 按本次提供的文本字段校验。幂等重试先匹配原请求，审核批准、人工修订、部分完成后续办和旧记录读取不套用 AI 上限。网页人工标题和说明存储上限为 160 和 20000 字，错因正文、题目正文及原话不受 AI 问题字数约束。

## 错因正文

错因以题目 Markdown 的 `# 备注` / `## 错因` 为唯一正文来源，以REF身份追加，可关联多个问题、可引用同题记录表示再次发生。旧裸文本作为日期未知的历史记录读取，不因查看而改写。日期记录使用三级日期标题，正文以引用块保存，隐藏 JSON 注释保留身份、来源、关联、版本与完整修订；代码围栏内的标题不作为系统分节。格式见 `AI/data.md`。

新增记录补齐问题与该题的材料关系；修订/撤回保留事件旧值，不级联删除旧附件。occurred_at为空表示发生时间未知，created_at仅表示记录时间；旧文本两者均未知。手改正文或日期通过同一读取路径生效，正文和content_hash来自同一次文件读取；网页修订携带该hash，保存时再次核对，冲突保留草稿。结构化记录不能通过旧cause整段替换，须使用追加、修订或显式Markdown编辑。

## 击杀进度与疑似解决

`omrs/problem_progress.py`在读取时派生进度，不写problems.db、Ledger或学习状态，也不改问题状态和revision。计入题是关联题中未归档且未停用的题，按`question_projection`的当前标签判断击杀；进度为`killed/total`，total为0时没有进度。计入题全部击杀即`suspected_resolved`，只是显示标记，任一题被降级后下次读取即取消，状态仍由网页或经审核的AI修改。

### 重要程度

只对未疑似解决、且状态不是已解决或搁置的问题给出0–100的`score`与档位。作答取计入题在上海业务日近90天（含今天）的有效记录（`history_projection`，撤销或修正的反馈由完整重放排除），每次作答权重`w=0.5^(距今天数/14)`；答错计1次错，答对但低于活动配置`high_score_threshold`（磨合中）计0.4次错，高分答对计0。

- `E=Σw·错`为衰减错误量，`N=Σw`为衰减作答量；平滑错误率`(E+1)/(N+4)`，无作答时为25%。
- 近期错误量`1−e^(−E/1.5)`，同一问题连续答错时快速饱和。
- 未击杀占比`(total−killed)/total`，无计入题时为0。
- `score=round(100×(0.4×错误率+0.4×错误量+0.2×未击杀占比))`；任一未击杀计入题的`wrong_streak`达到`leech_fail_threshold`（顽固题）时至少60。
- ≥60为high（重要），≥35为medium（关注），其余low（一般）。新建、全未作答的问题为30分（一般）；一道题昨天刚答错约55分（关注）；一周内答错三次约75分（重要）。

权重、先验与分档是模块常量，高分与顽固阈值随活动配置。`wrong_30d`（近30天答错次数）继续返回供兼容，不参与评分。

### 读取契约

`search`每项、`get`及默认图谱问题都带`progress:{killed,total,suspected_resolved,wrong_30d,score,importance}`，已解决、搁置或疑似解决时score与importance为null；`get`的questions每项另带killed。一次读取用分块IN查询取整页关联题的投影、`wrong_streak`与近90天作答，不逐题查询。

## 存储与事务

`错题/.omrs/problems.db` schema 1：objects保存problem、asset及entry_ref身份索引，links保存problem_id/question_id与UID展示快照，events只追加修订事实，receipts保存幂等结果，ai_review_receipts保存同事务审核回执，settings保存调度提醒。entry_ref只保存编号与question_id，不保存另一份当前正文；审计与旧回执不用于覆盖Markdown。读取使用只读连接且不初始化架构；不支持的版本或损坏明确报错。

普通读取兼容旧entry对象，并按REF去重。正常serve在扫描后将旧数据库记录幂等归入原题，并转换身份索引；保留原发生日期、来源、编号和旧修订，迁移自身留下一条修订依据。归档无工作文件的旧记录继续兼容读取，不能写入已归档题。只读盘点不迁移。

写入依次取得生命周期租约、全局写锁和SQLite事务，事件记录当前世代。`reflection_journal.py`先保存精确文件意图、再替换Markdown、提交问题回执，最后将前后正文与幂等结果同事务写入Ledger。问题事务未提交时恢复原文件；已提交时补齐正文事实；存在外部改动则保留现场并拒绝自动覆盖。启动及备份先恢复未完成意图，跨世代意图废止；不产生作答或调度事实。

每次写必须提供request_id；同编号同内容重试返回原结果，同编号不同内容409。修改问题、关联、修订记录必须expected_revision匹配。关联查询按原question_id解析当前UID，归档或不可用材料保留原身份，不能跳转到复用UID的新题。问题详情中不可读题目的时间线保留能找到的正文快照及独立错因，不提供可编辑正文哈希。

## HTTP

GET `/api/problems`分页搜索（query/status/question_id/limit/cursor），可带sort为updated_desc（默认）、updated_asc、title或questions_desc，deleted=only只看回收站，缺省隐藏已删除问题。响应为items/total/next_cursor/counts，limit最大100；counts统计当前搜索及题目范围的五状态、all与trash，不受status分页影响。排序使用稳定身份打破同值，关联数统一聚合。GET `/api/problem?id=`读取详情、关联与事件，包含回收站问题；GET `/api/reflections?question_id=`分页读取记录。

POST `/api/problems/write`接收`{action,data}`，常规action为create_problem、update_problem、link_problem_questions、unlink_problem_questions、add_reflection_entry、revise_reflection_entry、add_problem_asset。服务端固定Web操作者，不接受客户端冒充AI或用户来源。

网页 `manage_problem_links` 接收 `request_id` 和 `items:[{id,expected_revision,add,remove}]`。每个问题只出现一次，add、remove 分别是稳定 question_id 数组，增删合计 1 至 100 条。拒绝重复身份、同一关联同时增删、回收站问题，以及新增归档、不存在或工作文件不可读的题目。可解除已归档或缺失题的既有关系。

在同一 `BEGIN IMMEDIATE` 事务中先检查回执、所有版本和身份，再更新边。每个实际改变的问题只递增一次版本、记录实际增删到事件。无变化不递增。结果含 `problems` 与回执，冲突整批回滚，学习与错因事实不写入。仅接受 web 来源，不进入 AI 工具和审核白名单。

网页专用manage_problems接收operation（trash／restore／status）、items（1至100个`{id,expected_revision}`）、request_id；status操作另须status及非空reason。整批身份、版本和目标状态先核验，任一冲突整批回滚；成功响应problems数组及原生回执。trash设置deleted_at，restore置空并保留原处理状态，全部操作推进revision与updated_at并逐项追加事件。重复请求依原幂等规则处理，删除保留题目关联、附件、独立错因与审计。

回收站问题拒绝内容、状态和材料修改及全新错因关联。既有错因的修订和明确引用旧记录的再次发生可保留原问题关联，不重开问题、不增加材料或问题revision。旧对象缺少deleted_at时视为正常问题，无须schema迁移。manage_problems不加入AI工具与审核白名单，agent／mcp来源调用明确拒绝。

`omrs/problem_search.py` 供图谱全库搜索和关联选择器复用。`light=1&find=all` 返回全部未删除问题中匹配的标题、说明以及匹配的关联题号、题干，混排分页，题干不含图片标记、答案、备注。`find=questions` 搜索可关联题库，含学科和分类，`find=problems` 搜索所有有效问题。`linked` 指定另一端身份，`ids` 可核对最多 100 个问题。列表 `related=1` 将匹配关联题的问题纳入范围，仍可搜索回收站。默认图和空查询不加载题面。有关键词时按投影内容哈希分块读取当前正文，缺失时核对工作文件与哈希。只为当前页的搜索结果检查文件可读性，不返回文件路径。

工作台使用 `GET /api/problems/graph?light=1`，`omrs/problem_graph.py` 在同一只读快照按更新时间倒序和稳定 ID 取最近 500 个有效问题。返回标题、版本、时间、完整关联数量、题目的题号、学科、分类和边，无历史成绩读取。`problem_count` 计入范围外的有效问题，`available` 表示题目投影存在、尚未归档且工作文件为可读普通文件，包含停用题。无需读取文件正文。没有问题库时返回空图。局部读传 `center` 稳定身份和 `depth`（1 或 2，默认 2）。中心和关联边不受最近 500 个的限制，临近节点的关联数始终按全部有效关系计算。局部图只返回两端都在范围内的边，包含中心时 `truncated` 为 false。不存在的中心和不支持的层数返回参数错误。

`light=1&preview=<id>` 返回 `problem,questions` 或 `question,problems`。按稳定身份查询全部有效邻居，问题含版本，中心问题另含说明和依据来源。接口不扫描历史错因，题目正文从已有题目接口读取。已删除的问题、没有有效关联的题目返回参数错误。

普通读模型保持以下兼容口径。

GET `/api/problems/graph?query=&status=`返回图谱读模型：未删除问题（最近更新优先，最多500个，超出时truncated为true并给出total）、其关联题`{question_id,uid,killed,available}`与`[problem_id,question_id]`边；不分页、不含问题之间的边，status须为五状态之一或空，没有problems.db时返回空图且不建库。available表示计入进度（未归档、未停用）。

GET `/api/problem-asset?name=`读取内容寻址附件。上传操作接收data_base64，图片完整解码且最大8MiB，SVG最大256KiB与1000节点，拒绝脚本、外链、事件和可执行结构。问题图只采用页面几何profile；题目SVG的90mm规范不改变。附件不可覆盖，描述保存引用PA摘要身份；HTML始终转义。

## 审核与可信边界

MCP查询需omrs:read与problem:read，写还需problem:write；默认Key不扩权。所有正式MCP写先进入统一审核，批准前重新核验Key、世代和revision，结果以领域同事务回执为准。助手工具为confirm级，走原对话的手动、送审或显式危险模式。AI记录标记ai_hypothesis，业务状态改变不能将假设变成用户确认。

用户明确确认问题或错因时须提供依据，AI修改描述会重新标记假设。新增错因首次补齐材料关系时同步推进问题revision并追加reflection_link审计；既有关联不重复推进。完整修订同时保存在Markdown和不可变审计中，审核影响预览显示当前值与新值。错因审批快照还绑定当前题目正文哈希，审批期间Markdown变化时拒绝执行；附件预览只使用已校验的字节。

审批预览除字段对照外附带对象身份：修订错因带 `target_question_id`，修改问题及增删关联带 `problem_title`（修改前标题），供审核画面指明改的是哪道题、哪个问题。新建问题不带这两个字段。

调度提醒素材与问题共用私有`problems.db`，素材objects使用独立kind，不进入问题查询、错因或学习状态。首页默认仍由`omrs/schedule_banner.py`以revision保护保存；素材选择、旧模板兼容和历史快照见`AI/export.md`，持久化字段见`AI/data.md`。

助手保存附件时可引用当前对话中的 `IMG-n`，也可提交静态 SVG 源码。审核提案保存实际附件及预览，批准后复用问题附件存储，模型无须构造 Base64。
