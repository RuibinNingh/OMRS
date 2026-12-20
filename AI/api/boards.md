# HTTP API：调度、导出与报告

> **速查**
> - 职责：调度、导出与报告的请求、响应及错误语义
> - 入口：`omrs/http/registry.py`、`omrs/http/` 领域适配
> - 不变量：统一鉴权、读取期限和生命周期边界见 `AI/api.md`；注册表是路由唯一来源
> - 必跑测试：`tests/test_http_boundaries.py`、`tests/test_security.py`
> - 相关：`AI/api.md`、`AI/routes.md`、`AI/security.md`

### `POST /api/confirm-schedule`
根据用户勾选的题目生成 Session。

**请求体：**
```json
{
  "selected": [
    {"uid": "三角函数1", "source": "due"},
    {"uid": "几何题3", "source": "proficiency"}
  ],
  "subject": "数学"
}
```

可选字段 `persist` 必须为布尔值。`persist:true` 让单题选择也创建正式 `EXP-` Session；省略或传 `false` 时保留兼容语义：单题创建 `TMP-` 临时调度，多题创建正式 Session。正式 Session 创建会去重 UID、校验 `source` 只能为 `due` 或 `proficiency`，并拒绝不存在、停用或已被 active Session 占用的题目。

**响应：**
- ≥2 题：常规 Session（EXP- 前缀），写入 sessions.csv，`session_type: "exp"`
- 1 题：自定义调度（TMP- 前缀），不写入 sessions.csv，`session_type: "tmp"`

多题请求如果包含已在 active Session 中的 UID，后端返回 400 并拒绝创建，避免重复调度。当前单题路径直接生成 `TMP-` 临时 Session，不执行这项 active Session 排除检查。

---

### `POST /api/session/pause`、`POST /api/session/resume`

请求体均为 `{"session_id":"EXP-..."}`，分别将正式计划设为 `paused` 或恢复为 `active`。响应为 `{"status":"ok","session":{...}}`，`session` 与详情接口一样包含固定条目和反馈进度。暂停保留已录入反馈，释放活动计划占用；暂停期间拒绝新增反馈（全批无可复用回执时返回 400），单题处置、绑定和结单返回 409。预览和导出仍可使用。

恢复在同一写事务中检查题目稳定身份是否已被其它待完成计划占用；冲突返回400并提示关联计划编号，原暂停状态保留。编号缺失、类型非法、计划不存在、已撤销或已完成均返回400。重复暂停或重复恢复返回当前状态，不重复写入 Ledger。网页沿用统一鉴权与来源校验，MCP 和助手仅可读取暂停状态。

### `POST /api/export`
下载服务端 A4 PDF 或自包含 HTML。支持按 Session 或逐题引用选题。

```json
{ "session_id": "EXP-..." }
```
或
```json
{ "uids": ["题1", "题2"] }
```

可选字段：
- `"format"` 可选 `"pdf"`（服务端 A4 PDF）、`"a4"`（A4 HTML，API 默认）或 `"screen"`（屏幕版 HTML）。兼容值 `"docx"`/`"word"`/`"html"`/空按 `a4` 处理。
- `"include_answers": true`：在「一、题目」之后追加「二、反馈区」一节，每题的答案下面紧跟该题错因。不勾选时不包含答案正文，反馈区仍可显示错因与显式开启的历史；整节无内容时不输出。
- `"question_gap_lines": 0`：A4 题目之间预留的空行数，后端钳制到 `0–20`；默认 `0`，屏幕版忽略该留白。
- `"a4_two_columns": true`：A4 是否使用双栏，默认 `true`；设为 `false` 时整份导出仅使用双栏的左栏宽度，右半页留白，满栏后续到下一页左栏。PDF 与 A4 HTML 一致，题面及反馈区均适用；首页通栏提醒和页脚规则不变。屏幕版忽略该字段。
- `"history": {"position":"feedback", "limit":8, "scores":true, "dates":true}`：可选练习历史。`position` 为 `none` / `question` / `feedback`，省略或非法值关闭；`limit` 钳制到 1–16，非法值默认 8；`scores` / `dates` 为 `false` 时分别隐藏分数与首尾日期。该选项适用 A4 与屏幕版。

历史来自题目稳定身份对应的有效反馈，先按作答日期和时间从近到远取最近 N 次，再从左到右按时间由旧到新显示。分数决定柱高，实际对错决定颜色，并附 ✓ / ×。零分保留可见细条，没有历史时不占位。反馈区历史独立于 `include_answers`，历史备注不进入导出件。新选题推荐使用 `question_refs:[{question_id}]`，稳定身份校验规则与 Session 导出一致。请求参数仅控制本次导出。

HTML 返回 `text/html; charset=utf-8`，文件名 `OMRS-{session}-{a4|screen}.html`。PDF 返回 `application/pdf`，文件名 `OMRS-{session}-a4.pdf`，带 `Cache-Control: no-store` 和 `X-Content-Type-Options: nosniff`。两者均用 `Content-Disposition: attachment` 下载。临时批次号前缀为 `TMP-`，仅用于本次导出。

A4 HTML 与 PDF 复用分页、超长图白缝切片、内联字体和 KaTeX。PDF 在服务端的打印媒体下完成排版。HTML 在打开文件的设备上排版。栏模式由 `a4_two_columns` 决定，详情见 `AI/export.md`。

PDF 失败返回 `{status:"error", code, msg}`。排版或已内联图像解码失败返回 422 `pdf_layout`，渲染占用或依赖不可用返回 503 `pdf_busy` / `pdf_unavailable`，超时返回 504 `pdf_timeout`，其他渲染失败返回 500 `pdf_render`。失败响应没有附件头。共同的选题与参数校验仍使用现有错误语义。

题目块显示 UID、科目、分类、难度、状态标签和知识点标签，便于打印后按标签复盘。

旧请求使用 `format:"board"` 时返回 400，提示展示板功能已归档。

---

### `POST /api/report/create`
托管一份 AI 分析报告（纯 HTML）。

**请求体：**
```json
{ "name": "6月薄弱点分析", "html": "<!doctype html>..." }
```

前端从用户上传的 `.html` 文件用 `FileReader.readAsText` 读出文本后以 JSON 提交（无需 multipart）。后端写入 `错题/report/<id>.html`，并在 `错题/report/index.json` 追加元数据。

**响应：** `{ "status": "ok", "id", "name", "filename", "created_at", "size" }`（`created_at` 由后端记录）。

### `POST /api/report/delete`
删除指定报告（文件 + 索引条目）。

**请求体：** `{ "id": "RPT-..." }`


---


### 稳定题目引用

批量标签与导出可提交 `question_refs:[{question_id}]`；兼容 `uids`。单题选择支持 `{question_id,source}`。已持久化 Session 按绑定身份解析当前位置；未绑定或已归档条目必须先在详情处理再导出，不能因 UID 重用导出另一道题。
