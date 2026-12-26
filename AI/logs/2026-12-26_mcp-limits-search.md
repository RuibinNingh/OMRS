# 2026-12-26 MCP 请求上限自定义、搜题匹配与读题附图

> **任务**
> - 标识：mcp-limits-search
> - 状态：已交付

## 背景

用户原话：「感觉 omrs 的 MCP 功能需要优化，查题目可以进行搜索优化，但是我不太知道怎么优化，图片似乎也不能直接识别」「限流问题改一下，默认多一些，然后支持自定义」「先这样吧，做好上线生产」。范围确认时用户选择「限流 + 搜索 + 读题带图」。执行者 Claude Code，完整模式，基线 `1938257`，属于 `AI/plans/mcp-integration/`。

只读检查生产运行记录与题库正文：

- 带关键词的搜索 155 次有 53 次无结果。其中含题库确实没有的内容，记录不保存关键词，无法区分。
- ChatGPT 与 Codex 的并发峰值都是 4，等于旧上限；Codex 每分钟峰值 117，旧上限为 120。HTTP 层拒绝不进入运行记录，没有直接的 429 次数。
- 537 份题目文件（含归档，线上活动题 469 道）中 100 份题干只有图片。`get_question_image` 调用 166 次，失败 1 次。

## 行为变化

- 请求上限默认每分钟 600 次、同时 16 个，逐密钥自定义，下一次请求生效。429 说明是哪一项超限并带 `Retry-After`。
- 搜题把 LaTeX、Unicode 符号、上下标、分式与根号归到同一写法；含空格的关键词拆开匹配；默认按相关度排序；没有命中时放宽并置 `relaxed`。AI 助手共用该实现。
- `get_question` 增加 `include_images`，搜题每项增加 `image_count`，有关键词时增加 `matched`。
- 设置页密钥的「权限」按钮改为「编辑」，窗口顶部为请求上限。版本为 v3.6.0。

## 影响文件

- 后端：`omrs/mcp/keys.py`、`omrs/mcp/http.py`、`omrs/mcp/server.py`、`omrs/mcp/tool_docs.py`、`omrs/http/mcp.py`、`omrs/cli.py`、`omrs/question_images.py`、`omrs/agent/tools/common.py`、`omrs/agent/tools/read.py`、`omrs/agent/prompts/system.md`、`omrs/version.py`。
- 前端：`assets/app/features/settings/` 的 MCP 密钥模块、`assets/app/features/assistant/tools-view.js`、`omrs_dashboard.html`。
- 测试：新增 `tests/test_question_search.py`，扩充 `tests/test_mcp_http.py`、`tests/test_mcp_keys.py`、`tests/test_mcp_protocol.py`、`tests/app/settings.test.mjs`、`tests/e2e/mcp.py`。
- 文档：MCP、助手、安全、接口与设置分册，README、变更记录和计划进度。

## 已执行验证

- 全量单测 1194 项通过。首轮有 1 项失败：助手工具定义超出 26000 字符上限 18 个字符，缩短说明后重跑通过。
- `node --test tests/app/*.test.mjs` 535 项、`tests/app/run_browser.py` 38 项通过。
- `tests/e2e/mcp.py` 44 项（含请求上限的默认提示、越界拒绝、保存、详情与恢复默认）、`tests/e2e/mcp_review_sessions.py` 17 项、`tests/e2e/settings.py` 80 项通过。
- 真实 SDK 核对 `include_images` 的正文、图片顺序、MIME 与原字节，单张不可读时正文照常返回，非布尔值拒绝。
- 对真实题库正文只读比较新旧匹配：「二次函数 最值」0→5、「匀变速 位移」1→15、「√3」0→27、「1/2」3→104、「H2O」8→48。只有旧规则命中的题逐个查看，均为误命中（如 `\frac{12}{13}` 当成 1/2、`\xlongequal` 当成 `\geq`）；同时补上了离子写法。x² 减少的 15 题来自旧规则把 x² 当成 x2。全库规范化约 0.1 秒，结果按正文哈希缓存。
- `check_ui.py`、`check_contrast.py`、`check_docs.py --diff HEAD` 均为 0 处问题。
- 视觉对比 48 张中 24 张桌面截图差 0.001%–0.003%，为侧栏版本号；手机截图无差异，页面无脚本错误。

## 未执行验证

- 没有在 ChatGPT、Codex 的真实账户里调用新参数；客户端须先刷新工具定义。模型能否看懂返回的图片由客户端决定。
- 实体手机、Safari、Firefox 未测。
