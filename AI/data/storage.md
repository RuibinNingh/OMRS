# 独立存储结构

> **速查**
> - 职责：报告、标记定义、展示板、助手、草稿、系统运行记录与作业帮私有来源
> - 入口：`omrs/reports.py`、`omrs/drafts.py`、`omrs/agent/store.py`
> - 不变量：独立存储不由学习 Ledger 重放；备份屏障覆盖全部数据库与工作文件
> - 必跑测试：`tests/test_draft_cleanup.py`、`tests/test_practice_card.py`、`tests/test_runtime_records.py`、`tests/test_migration_compat.py`
> - 相关：`AI/data.md`、`AI/ledger.md`、`AI/mcp-storage.md`、`AI/agent.md`

## 1. report/（AI 分析报告托管）

> 对应源文件：`omrs/reports.py`

| 路径 | 说明 |
|---|---|
| `错题/report/<id>.html` | 单份报告的纯 HTML 文件 |
| `错题/report/index.json` | 报告索引数组：`[{id, name, filename, created_at, size}]` |

- `id` 形如 `RPT-YYYYMMDDHHMMSS`（同秒冲突加 `-N`）。`created_at` 由后端在创建时记录。
- 报告由 `GET /api/report/view?id=` 以 `text/html` 提供，响应使用独立来源的 CSP 沙箱。报告内仍用 `<img src="/api/image?name=<URL编码文件名>">` 引用题目图片；浏览时服务端只为附件目录中的静态图片 URL 加当前会话的单图签名。磁盘上的报告 HTML 保持原样。
- 题目图片文件名可从 `/api/question?uid=` 的 `images`、`/api/analytics` 的 `items[].images`，或导出复盘报告 JSON 中获得（均由 `extract_images()` 从题面 `![[名]]`/`![](路径)` 解析，取 basename）；`/api/stats` 的 `items` 不含 `images`。
- 报告页下载 AI 分析材料时，可选择不带图片的单个 Markdown，或包含 Markdown + `images/` 的 ZIP。ZIP 只收录 `items[].images` 引用且仍存在的题面图片，不包含未引用附件；其中图片只供 AI 阅读，生成的托管 HTML 仍按上一条 `/api/image?name=` 规则引用。

---

## 3. 用户标记 `labels.json`

路径：`错题/.omrs/labels.json`。这是标记定义表，不是题目归属的第二份事实源：
题目真正保存的是 Markdown YAML 中可读的 `标记:` 名称。文件格式如下：

```json
{
  "version": 1,
  "labels": [{
    "id": "LB-20260904-a1b2c3",
    "name": "考前必看",
    "color": "#dc2626",
    "order": 1,
    "priority_bonus": 0.0,
    "archived": false,
    "created_at": "2026-09-04T12:00:00+00:00"
  }]
}
```

- `id` 只用于标记定义管理；题目 YAML 不引用它，方便在 Obsidian 中直接读写。
- `name` 必须唯一，不能包含换行或 `|`；`color` 规范化为 `#rrggbb`。
- `order` 控制选择器顺序；`priority_bonus` 是可选的调度加成，默认 `0.0`。
- 当前定义文件使用临时文件 + `fsync` + `os.replace` 原子写，尚未滚动 `.bak`。
- 题目标记进入 Ledger 的方式是 `question.metadata_update_external`，投影器同时
 维护 `question_labels(question_id, label)` 和 CSV 的 `Labels` 列。

---

## 4. 已归档的展示板文件

旧版 `错题/.omrs/boards.json` 保存题目引用、文件夹、版式、纸面记录与 MCP 回执。`boards_printed_history.jsonl` 保存旧纸面摘要，原始格式文档位于 archive/display-board/AI/data/storage.md。现有文件及滚动备份原位保留，业务运行不再创建或修改它们；升级仅只读核对已提交回执。既有导出快照及其 SQLite 数据也随全库备份保存。

## 5. 对话库 `agent.db`

路径：`错题/.omrs/agent.db`（SQLite，随备份导出，不进 Ledger）。表：`conversations`（对话、软删除、permission_mode 默认 manual、permission_actor_json 保存模式设置来源）、`messages`（会话 JSON，用于重放模型上下文；Responses 助手消息可带 `_response_items` 原生 output，包含加密推理与工具项，不新增表列）、`runs`（每次运行的状态、结束原因、统计、合并后的事件、撤销信息）、`tool_calls`（参数、用户决定、结果、产生的 commit）、`practice_cards`（按工具调用保存结构化卡片和稳定题序）、`practice_attempts`（签发的 attempt、唯一重练请求标识及界面进度）。后两表不保存正式 Session 或反馈事实，反馈仍在 Ledger；字段与读写规则见 `AI/agent.md` §8。模型请求日志（开关打开时）在 `错题/.omrs/logs/agent-llm.jsonl`，含题目内容，不含密钥。

`run_events(run_id, seq, event_type, event_json)` 按运行与序号持久保存事件，分页读取保持跨完成与重启稳定。旧 `runs.events_json` 在迁移到事件表后置为 `[]`；活动尾缓存有界，完成运行落盘后移出内存。`round.end` 和 `usage.aux` 保留原归属及归一化用量，新增用量字段保留 `null` 表示供应商未返回；页面以事件按请求重放为准。

中心处理追加 tool.reviewed，并更新原 runs.stats_json 和 tool_calls 的真实结果；不改写旧事件或模型消息。独立审批库 ai_review.db 的 operations.permission_json 保存助手模式与送审上下文，送审 expires_at 为 NULL；revisions/decisions 与原来源仍归同一操作。详见 `AI/ai-review.md`。

## 7. AI 草稿存储

MCP新题SVG作为独立配图保存在草稿库的blocks.svg_data（BLOB）与svg_hash（SHA-256），与来源位图分离；正式入库后才生成题目附件。字段增量迁移、截图来源及生成配图的边界见`AI/drafts.md`。

`draft_manual_edits` 表按 `(draft_id,target)` 记录人工编辑过的字段或块，供 AI 修订工具在同一版本内保护人工内容；`events.jsonl` 的 `draft.ai_update` 记录 AI 修改的运行来源、旧新 revision 和实际变化。草稿存储不进入题目 Ledger。

`错题/.omrs/drafts/` 的 drafts.db 独立于 Ledger，包含 images、conv_images、drafts、blocks、draft_images、commit_operations、draft_jobs、cleanup_candidates 与自动录入的 entry_jobs、entry_items、entry_job_reuses（见 `AI/entry.md`）；图片按 hash 保存，事件追加到 events.jsonl。聊天上传按来源整理 JPEG，MCP 完整图片保留原字节。revision、来源完整性、清理状态 通过增量迁移添加。字段、来源恢复和入库恢复以 `AI/drafts.md` 为准；只有通过产生带 `_draft` 追溯信息的题目创建提交。

## 9. 系统运行记录 `runtime.db`

`错题/.omrs/runtime.db` 独立保存 MCP 工具调用，首次调用才建库；读接口只读，学习修正与状态还原不影响调用事实。存储字段、白名单摘要、生命周期、启动中断恢复与草稿关联统一见 `AI/runtime.md`。

## 10. MCP 技术存储

报告、草稿幂等回执、独立确认库及归档回执的字段、权限和恢复统一见 `AI/mcp-storage.md`；它们不进入学习 Ledger。

## 11. 作业帮 `错题/.omrs/zuoyebang/`

`service.json` 仅保存 api_key 与 revision，目录 0700、原子文件 0600。Key 最多 4096 个可见 ASCII 字符，保存留空表示保留，显式 clear_api_key 清除。每次保存更新 revision。公开投影包含官方地址、revision、是否配置与密钥 SHA-256 前 12 位。详见 `AI/zuoyebang-service.md`。

旧服务配置中的 mode、base_url 和 allow_private_targets 读取时忽略。读取不改写文件，下一次显式保存仅写入两个有效字段。设备和账号会话由外部服务管理。

`search-<id>/record.json` 保存配对候选、原始来源、image元数据、regions原像素多边形／外接框／候选索引及rotation。成功搜索另存0600的source.bin原字节；EXIF方向不为1时增加source-preview.png，移除EXIF但不转置像素。读取校验SHA，旧记录可无image／regions。临时上传引用仍1小时有效，已归档原图不依赖引用续期。

`render-<id>/record.json` 保存来源、PNG尺寸/SHA、HTML预览、提取与分类结果；question.png和answer.png各一张完整图，无答案不产生答案图。source作业复用此目录，source_kind=crop并记录原图bounds，题图保持实际像素，答案empty；候选index=null，location关联原题框。job记录保存search/render/source/extract后台状态，重启后的在途任务只读显示中断。

候选render的layout为{version:"mobile-360-v2",css_width:360,device_scale_factor:3}，题目和答案的width/height仍为输出PNG的物理像素；每区另记fitted_formulas/fitted_tables局部适配计数。旧记录允许没有layout或使用旧排版版本，原像素裁图不写手机layout。主动重新生成使用独立render_id，旧记录、图片与commit预留均不修改。

渲染记录含browser/engine与每区formulas数；旧记录缺engine时仍可读取原图，展示为既有记录，不重新生成。commit 保存首次规范化表单/保存方式摘要、操作ID、UID/question_id/路径/日期、产物哈希与回执。创建事实和 op_results 在 Ledger 同事务写入，独立状态可在原记录重试补齐；Ledger 不重放会话、候选与渲染目录。全库备份包含该目录，整库恢复变更世代，旧后台任务和上传引用不能写入恢复后的库。详见 `AI/zuoyebang.md`。

## 问题中心独立库

`错题/.omrs/problems.db`使用schema 1，问题、附件、entry_ref身份索引与链接、追加审计、幂等和审核原生回执同事务。错因当前正文统一在原题Markdown，entry_ref只保存id/question_id；旧entry仅兼容读取并在serve启动归入原题。普通读使用只读连接，不初始化或恢复。`problem-assets/`保存PA摘要命名的图片与静态SVG，历史引用不自动清理。调度默认在settings，正式Session快照在学习Ledger的session.create payload中；全库备份同时捕获两者和题目文件。完整字段见`AI/problems.md`，Markdown格式见`AI/data.md`。

助手对话列 `tool_groups_json` 保存去重后的加载顺序；消息的 `_auto_tool_groups` 保存触发预载的组，供模型历史按相同规则重放。正文翻页确认仅存运行内存，重开运行需重新读取。问题附件的审核有效载荷保存已校验的字节，供脱离原对话后的审核使用。
