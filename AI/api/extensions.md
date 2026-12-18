# HTTP API：草稿与 MCP

> **速查**
> - 职责：草稿、作业帮与 MCP 的请求、响应及错误语义
> - 入口：`omrs/http/registry.py`、`omrs/http/` 领域适配
> - 不变量：统一鉴权、读取期限和生命周期边界见 `AI/api.md`；注册表是路由唯一来源
> - 必跑测试：`tests/test_http_boundaries.py`、`tests/test_security.py`
> - 相关：`AI/api.md`、`AI/routes.md`、`AI/security.md`

## 区域转文字

区域提取兼容模型漏转义的数学定界符：严格 JSON 解析失败后只补齐 `\(`、`\)`、`\[`、`\]` 的转义，并将正文中成对的定界符统一为 `$…$` / `$$…$$`。其它格式错误、缺失布尔判断和空正文仍报错；本地兼容不额外调用模型或修改框位。

所有 extract 用途模型响应若 finish_reason 为 length/max_tokens，先拒绝再解析正文；即便 JSON 已闭合，也不能把长度截断视为完整转录。

## 作业帮端点 `/api/zuoyebang/*`

官方服务的连接配置与测试、搜题、渲染、裁切、提取、历史和核对创建见 `AI/zuoyebang.md` §5。全部继承 Web 授权与 POST 同源检查。客户端没有账号管理接口。

候选渲染响应提供layout排版版本、360 CSS px宽度和3倍输出倍率；images尺寸仍为物理像素。重复提交原搜题候选的render作业生成新手机版记录，不重新请求搜题或覆盖旧资产；无layout的旧记录兼容读取。

连接配置只接收 api_key 与 clear_api_key。状态查询和搜题使用固定 HTTPS 目标，详见 `AI/zuoyebang-service.md`。

---

## 自动录入端点 `/api/entry/*`

流程、草稿内容与换候选规则见 `AI/entry.md`。写接口沿用登录、同源与全局写锁；领域错误带 `code`（not_found、state_conflict、revision_conflict）。

| 方法 | 路径 | 请求与响应 |
|---|---|---|
| POST | `/api/entry/submit` | `{search_id,items:[{location?,bounds?,candidate_index?,drawn?}]}`，最多 30 项 → `{status:"ok",job_id,created,items}` |
| GET | `/api/entry/items?job=&draft_id=` | `{status:"ok",items,counts}`；缺省返回进行中、失败与最近 20 项完成 |
| GET | `/api/entry/candidates?draft_id=` | `{status:"ok",current,location,candidates:[{index,title}]}` |
| POST | `/api/entry/switch` | `{draft_id,expected_revision,candidate_index}` → `{status:"ok",item}` |
| POST | `/api/entry/retry` | `{id}`，仅 failed → `{status:"ok",item}` |
| POST | `/api/entry/dismiss` | `{id}`，仅 failed → `{status:"ok",item}` |

## AI 草稿区端点 `/api/drafts/*`

草稿存 `错题/.omrs/drafts/`；创建、编辑和丢弃不写 Ledger，通过才写题目。存储、来源、revision、一次性入库及完整请求体见 `AI/drafts.md`。GET 保留原包装，新增写接口沿用登录、同源与全局写锁。

| 方法 | 路径 | 请求与响应 |
|---|---|---|
| GET | `/api/drafts/list?status=&conversation=&limit=` | `{status:"ok",drafts}`；pending 联合两种活动态，缺省排除 discarded |
| GET | `/api/drafts/item?id=` | `{status:"ok",draft}`，含 revision、blocks 与 source_images |
| GET | `/api/drafts/image?sha=` | 图片二进制，private/max-age=86400 |
| GET | `/api/drafts/counts` | `{status:"ok",counts}`，四态计数 |
| POST | `/api/drafts/update` | `{id,revision,fields,blocks,source_images?}` → `{status:"ok",draft}` |
| POST | `/api/drafts/discard` | `{id,revision}` → `{status:"ok",draft}` |
| POST | `/api/drafts/commit` | `{id,revision,crops?}` → `{status:"ok",draft,result,reused}` |
| POST | `/api/drafts/boxes` | `{id,revision,blocks}` → `{status:"ok",draft}` |
| POST | `/api/drafts/extract` | `{id,revision,block_ids,crops?}` → `{status:"ok",job}` |
| GET | `/api/drafts/job?id=` | `{status:"ok",job}`，持久后台任务及错误摘要 |
| POST | `/api/drafts/cleanup` | `{}` → `{status:"ok",cleaned,retained}`，不接受路径或自定义参数 |

写接口非法输入 400、不存在 404、状态/版本冲突 409、锁忙 503，错误含 msg/code，版本冲突含 current_revision。重复入库按持久操作与 `_draft` 提交恢复原题；不能用一次旧确认提交已编辑的新版本。

## MCP 分析与报告扩展

独立 MCP get_analytics 的科目/分类过滤发生在聚合前，日期只筛选练习；同名分类按科目分别统计。list_reports/get_report 查询元数据与分页 HTML 源码；create_report(name, html, request_id) 新建，需 report:create，2 MiB 上限，同编号内容冲突返回 request_conflict。回执和恢复见 AI/mcp.md；Web 报告仍在原沙箱预览。

## MCP 草稿修订

MCP 创建与修订草稿的文字 / 说明和错因 / 备注会规范化公式定界符：同一行 `\(...\)` 转 `$…$`，可跨行 `\[...\]` 转 `$$…$$`。公式命令、代码及错因原话不改写。`propose_question_update` 的正文、答案、错因和备注在送审前执行同样转换，人工修订也转换；批准才写正式题目。重试仍校验原请求摘要、身份和正文版本。正式位图改题传 `patch.image_edits`，支持已有 PNG、JPEG、GIF 引用的替换、静态裁剪和移除。审批详情给出缩略图，不回显替换图的 Base64 参数。

update_draft(draft_id, expected_revision, request_id, fields?, block_patches?, cause_statement?) 同时需要 omrs:read/draft:update；返回 draft_id/revision/wrote/suggestions/reused。人工保护整次不写；重复请求返回原回执，版本/状态冲突有稳定错误码。只修订待审核草稿，不改变 Web 审核或内置助手的归属规则。

请求触及任一受保护字段/块，即使内容未变也整次拒绝写入；错因修改和清空均需 cause_statement，实际修改标 client_asserted。领域稳定错误在 `omrs/errors.py`，普通 Web/CLI 启动不加载可选 MCP SDK。

## 展示板并发契约

GET /api/boards 返回 catalog_revision，各板摘要含 revision，详情亦含目录版本。全部已有板修改、引用增删、纸面记录/重置携带 expected_revision；目录变化同时携带 expected_catalog_revision。缺失版本返回 400，过期返回 409 revision_conflict；检查和读改写在同一领域锁。响应返回当前 catalog_revision，客户端仅采用已成功写入的版本。

## MCP 权限编辑与确认接口

POST /api/mcp/keys/update 只接受 key_id/scopes，编辑有效密钥权限，失效不可复活。GET /api/mcp/operations/detail?operation_id=编号 返回 operation 含工具、影响、生命周期和结果；POST /api/mcp/operations/decide 只接受 operation_id/decision（confirm 或 reject）。所有端点沿用 Web 会话、来源校验、禁止缓存及 MCP 凭据拒绝；读不到返回 not_found，存储故障503。确认变化返回 operation.status=conflict 和稳定 error_code，重复决定返回现有状态。

### MCP 展示板快照下载

GET /api/mcp/exports/download?export_id=编号 仅Web授权可用，返回text/html附件，中文安全文件名、Cache-Control:no-store、nosniff。编号非法/不存在404，到期410及export_expired；文件损坏拒绝下载。完整HTML不出现在工具响应或运行记录中。

## AI 审核中心

`/api/ai-review/items?snapshot=1`返回当前待审筛选的完整身份／版本快照，要求view=pending与offset=0，最多一万项；snapshot不接受其它值。快照持有同一业务写锁，只读、不产生审核决定。列表summary只含目标与影响摘要。批量同意复用既有单项接口，完整契约见`AI/ai-review.md`。

GET `/api/ai-review/items`、`/api/ai-review/detail`、`/api/ai-review/counts` 为受保护的只读业务视图；POST `/api/ai-review/update` 与 `/api/ai-review/decide` 使用 Web 身份和同源保护。MCP 与已送审助手提案长期保留，expires_at=null；旧 MCP 待审期限也不影响列表、修订或决定，已结束历史保持。助手操作返回 permission 上下文（模式、送审渠道/原因、自动批准标记），批准会独立执行保存内容。版本、分页、状态与错误完整契约见 `AI/ai-review.md`；MCP Key 不能调用批准接口。

## 源码包资源闭合

脱敏源码包包含入口降级图片、字体来源清单及MathJax许可／manifest；第三方可核实的来源与许可随对应资产导出。归档仍排除真实题库、凭据、运行数据与任务日志。

脱敏源码导出按登记目录与文件白名单收集，排除 services、tools 目录和私有运行数据。
