# 2026-11-22 开放 AI 正式题目位图编辑

> **任务**
> - 标识：ai-formal-question-image-edits
> - 状态：已交付

## 背景

用户原话：「开放一些,允许AI进行修改」「可以做到吗」。上轮确认内置助手与 MCP 的正式改题只允许静态 SVG 配图修改。执行者 Codex，完整模式，基线 55afe35。沿用正式改题审核和历史恢复，开放已有题目与答案的位图替换、裁剪和移除。本任务独立于在研计划。

## 行为变化

内置助手替换图取本对话上传的 IMG-n，识图工具也可按已有题目及图片下标观察题图。MCP 通过原正式改题工具的 image_edits 提交操作，替换传 Base64。两者的文字改题仍保留图片，图片操作明确绑定所属分节、文件名与重复引用序号。审批可核对新旧缩略图，应用只更新正文引用，新附件以内容哈希命名，旧附件保留。裁剪输出 PNG，动图可替换或移除。权限沿用原正式改题设置。

## 影响文件

- `omrs/question_image_edits.py`、`omrs/question_images.py`、`omrs/question_svg.py` 实现位图补丁和前后预览，复用 SVG 的不可覆盖附件发布机制。
- `omrs/question_update.py`、`omrs/question_update_journal.py`、`omrs/ai_review.py` 将图片哈希、引用修改及回执纳入现有审批和 Ledger 写入。
- `omrs/agent/runtime.py`、`omrs/agent/tools/{drafts,write}.py`、`omrs/mcp/{question_write,tool_docs}.py` 接入对话图片、既有题图观察和外部提案工具。
- `assets/app/domain/ai-review.js`、助手工具视图与审核中心预览共同显示位图变更，复用现有对照布局。
- 正式题目、审核、权限、MCP、API、存储、Ledger 与前端分册随契约更新。四份后端与浏览器回归覆盖新路径。保留开工时已有的其他工作区改动。

## 已执行验证

- `python3 -m unittest discover -s tests -p 'test_mcp*.py' -q` 150 项通过，真实 SDK 提案覆盖替换、裁剪、移除、审批前无附件写入、旧版恢复及幂等重试。助手与题目领域同样用 discover 执行，分别 92、76 项通过，涵盖聊天图及正式题图读取、重复引用定位、旧图变化冲突与 SVG 回归。
- `python3 tests/e2e/assistant_review.py` 34/34，`python3 tests/e2e/ai_review.py` 48/48。临时 Vault、随机端口、真实 Chromium。助手专项实际上传图片、对照审核、批准并核对文件，浅深两种主题在 390/1440px 的预览无横向溢出。截图目录 `/tmp/omrs-chat-review-shots-wtq7i376`。
- Node 601 项通过，组件浏览器 35 项通过，UI 纪律 0 问题，58 组对比度全部达标。UI 纪律首轮发现页面间引用，调整到共享 domain 模块后复跑通过。
- `python3 tests/visual/run.py --ref HEAD --out /tmp/omrs-question-image-visual-FqgVuX --pages assistant,ai-review` 8 组差异 0、脚本错误 0。既有助手与审核中心页面对照均无差异。新提案状态由上项专项截图核对，唯一新增显示为当前图、替换或裁剪结果与移除提示。
- `git diff --check` 和文档变更门禁通过，日志索引使用脚本生成。

## 未执行验证

未调用付费真实模型，浏览器使用合成模型工具调用。未验证 ChatGPT 连接器实际传图和自动选择新参数，MCP 使用官方 SDK 验证。未运行无关全仓 Python 回归，未推送或部署生产。
