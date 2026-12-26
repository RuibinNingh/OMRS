# MCP 工具清单

> **速查**
> - 职责：列出外部 MCP 工具、行为与所需权限
> - 入口：`omrs/mcp/server.py`、`omrs/mcp/tool_docs.py`
> - 不变量：发现和调用均按当前 Key 权限过滤；写操作的审批边界见主文档
> - 必跑测试：`tests/test_mcp_review_sessions.py`、`tests/test_mcp_tool_docs.py`、`tests/test_question_search.py`、`tests/test_mcp_http.py`
> - 相关：`AI/mcp.md`、`AI/security.md`、`AI/problems.md`

统一题目快照提供真实掌握度（新题null、已练0有效）、answer-v1语义标记、独立记忆预测及五个池内价值／占用字段。读取和预演不按单题重新计算基础价值，筛选不重编号。

### 完整工具清单

| 工具 | 行为 | 所需权限 |
| --- | --- | --- |
| `list_taxonomy` | 科目、分类与知识点词表 | `omrs:read` |
| `search_questions` | 筛选、按相关度或指定字段排序、分页检索题目 | `omrs:read` |
| `get_question` | 稳定 question_id、可编辑字段、正文哈希与图片列表；`include_images` 可同时附图 | `omrs:read` |
| `get_question_image` | 按题目图片下标取完整图片；SVG 派生为 PNG | `omrs:read` |
| `get_overview` | 同科目范围的概况 | `omrs:read` |
| `get_recommendations` | 现有复习推荐 | `omrs:read` |
| `list_sessions` | 分页练习 Session 列表及进度、可用性计数 | `omrs:read` |
| `get_session` | 分页稳定题目条目与完整反馈进度 | `omrs:read` |
| `list_drafts` | 待审核及其它状态草稿列表 | `omrs:read` |
| `get_draft` | 草稿正文、来源与版本 | `omrs:read` |
| `list_labels` | 标记定义与引用统计 | `omrs:read` |
| `get_labeling_candidates` | 分页读取待归类题目与版本指纹 | `omrs:read` |
| `get_questions` | 最多 20 UID，保留顺序并逐项报缺失 | `omrs:read` |
| `get_question_content` | 当前或已登记版本的完整分节正文分页 | `omrs:read` |
| `get_draft_image` | 按来源图片下标取原生完整图片 | `omrs:read` |
| `get_question_history` | 有效反馈或正文版本历史 | `omrs:read` |
| `get_learning_history` | 先筛选再按 Ledger 游标读学习/变更时间线 | `omrs:read` |
| `get_analytics` | 六种详细分析视图 | `omrs:read` |
| `list_reports` | 报告元数据列表 | `omrs:read` |
| `get_report` | 报告 HTML 源码分页，不执行脚本 | `omrs:read` |
| `get_mcp_operation` | 本密钥发起的确认操作状态 | `omrs:read` |
| `list_schedule_reminders` | 读取提醒素材元信息，不含SVG字节 | `omrs:read` |
| `create_schedule_reminder` | 幂等新增提醒素材，网页用户选用 | `reminder:create` |
| `create_draft` | 原图或文字创建待审核草稿，可指定难度和已有标记 | `draft:create` |
| `create_question_workflow` | 先校验 new_problem 的标题和说明，再创建题目草稿、问题提案和可选错因/后续整理动作，返回统一工作流状态，批准后自动建立正式题目关系 | `draft:create`，指定问题时还需 `omrs:read` + `problem:read` + `problem:write` |
| `update_draft` | 受人工保护的字段/块修订 | `omrs:read` + `draft:update` |
| `create_report` | 幂等新建报告，不覆盖旧报告 | `report:create` |
| `propose_question_update` | 白名单正式题目修改提案；可替换、裁剪或移除已有位图配图，待人工批准 | `omrs:read` + `question:propose` |
| `stage_label_plan` | 分片准备完整标记方案，不写正式题库 | `omrs:read` + `label:write`；含合并/删除另需 `label:delete` |
| `propose_label_plan` | 提交整批标记整理审核，由网页一次批准 | `omrs:read` + `label:write`；含合并/删除另需 `label:delete` |
| `create_review_session` | 按稳定身份幂等创建正式复习计划 | `omrs:read` + `session:create` |
| `search_problems`、`get_problem`、`get_reflections` | 搜索问题、读取问题或错因记录；问题带击杀进度、疑似解决与重要程度，`get_problem`的关联题带 `killed` | `omrs:read` + `problem:read` |
| `create_problem`、`update_problem` | 先搜索再提交创建或修改问题审核，AI 标题上限 16 字、说明上限 120 字 | `omrs:read` + `problem:read` + `problem:write` |
| `link_problem_questions`、`unlink_problem_questions` | 提交问题与题目的关联或解除关联审核 | `omrs:read` + `problem:read` + `problem:write` |
| `add_reflection_entry`、`revise_reflection_entry` | 提交新增或修订错因记录审核 | `omrs:read` + `problem:read` + `problem:write` |
| `add_problem_asset` | 提交受管问题附件审核 | `omrs:read` + `problem:read` + `problem:write` |

## 搜题匹配

`search_questions` 由 `omrs/agent/tools/read.py` 实现，助手与 MCP 共用。关键词与正文都先经 `omrs/agent/tools/common.py` 的 `search_text` 归到同一种写法再比较：LaTeX 命令、Unicode 符号、上下标、分式和根号等价，离子电荷不带 `^`，下标不带 `_`。该写法只用于匹配，不保存、不展示；问题中心的搜索仍用原 `norm`。

- 整串命中优先。含空格或顿号的关键词整串不在时，拆出的各词须全部出现；公式、反斜杠写法及含单字符的写法不拆。
- 没有传 `sort` 时，先比命中的关键词数，再比相关度：知识点或题号整项相同最高，其次题目、分类，再到答案与错因。同分按科目、分类、题号。显式 `sort` 优先。
- 一条都没有时拆成词，命中任意一个（两字以上）即返回，并置 `relaxed=true`。放宽只针对关键词，其它筛选照旧；仍没有则 `total=0`、`relaxed=false`。
- 每项的 `matched` 是命中的关键词，`image_count` 是题目与答案的图片数。纯图片题仍无法按图中文字命中。

## 读题同时附图

`get_question(uid, include_images=true)` 的第一项内容仍是完整 JSON，之后按 `attached_images` 的顺序跟原生 ImageContent，格式与 `get_question_image` 相同。一次最多 6 张、合计 8 MiB；超出或单张不可读的列入 `skipped_images` 并写明原因，正文照常返回。返回前复查权限。题目没有图片时结果与默认调用相同。

## 请求上限

`omrs/mcp/http.py` 按密钥分别计数，默认每分钟 600 次、同时 16 个。可在网页编辑密钥，或用 CLI 的 `--requests-per-minute`（10–6000）与 `--max-concurrent`（1–32）自定义，CLI 传 0 恢复默认。自定义值存在 `mcp_keys.json` 的密钥记录里，每次请求重新读取，修改后立即生效；缺省或损坏的值按默认处理。超限返回 429 和 `Retry-After`，说明是哪一项超限。SVG 转 PNG 另有同时 2 个的进程内限制，超出的排队等待。
