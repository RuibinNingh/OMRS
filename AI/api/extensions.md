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

独立网关连接配置与测试、搜题/渲染/原图裁切/提取后台作业、记录/图片/历史与人工核对创建统一见 `AI/zuoyebang.md` §5及 `AI/zuoyebang-service.md`。设备导入、扫码及账号核对在独立管理面板执行，旧OMRS管理端点返回409。它复用保真 extract_region 和可靠创建协议，原图、原像素题框和来源存于独立目录；source作业生成可核对的原像素图片题卡。全部继承 Web 授权与 POST 同源检查；第三方凭据不返回。

候选渲染响应提供layout排版版本、360 CSS px宽度和3倍输出倍率；images尺寸仍为物理像素。重复提交原搜题候选的render作业生成新手机版记录，不重新请求搜题或覆盖旧资产；无layout的旧记录兼容读取。

base_url支持安全反代前缀，panel_url保留前缀并补尾斜杠；网关 `/api/v1/status` 与 `/api/v1/search` 追加在此前缀。`/api/source/export` 包含同仓services/zuoyebang源码、安装与vendor清单，排除服务私有运行目录及管理员秘密。

独立网关管理接口 `GET /api/admin/history` 可用 `action=search` 筛选搜题，列表仅包含元数据与has_detail。管理员读取 `GET /api/admin/history/<id>` 获得完整回执与原图元数据，`GET /api/admin/history/<id>/image` 返回上传原字节；旧记录详情为null，清理或缺失的原图返回404。调用Key不能访问这些接口，OMRS客户端搜题协议保持；完整契约见 `services/zuoyebang/docs/api.md`。

---

## AI 框选服务与同源面板

`GET/POST /api/boxdetect/service`读取／保存独立连接，`GET /api/boxdetect/status`和`POST /api/boxdetect/service/test`测试已保存Key，`POST /api/boxdetect/control`仅控制明确登记的本机固定unit。`GET /boxdetect`跳转`/boxdetect/`，GET/POST `/boxdetect/`前缀只分派白名单路径；独立管理页、Key、原图历史与模型契约统一见 `AI/boxdetect.md`。

同源页面资产从本仓库加载，服务端仅代理JSON和受限PNG/JPEG/GIF原图，不执行外部服务代码。管理保留OMRS授权并使用独立会话；仅`/boxdetect/healthz`、`/boxdetect/api/v1/status`、`/boxdetect/api/v1/detect`使用框选服务鉴权，后两者要求独立Bearer Key，不授予普通OMRS接口访问权。JSON请求／代理响应各限22MiB，网络不持业务写锁。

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
