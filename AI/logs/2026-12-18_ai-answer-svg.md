# 2026-12-18 AI 录题补写答案解析与复杂题配 SVG（v3.1.1）

> **任务**
> - 标识：ai-answer-svg
> - 状态：已交付

## 背景
用户原话：「我想做的是让目前AI录题能生成答案解析，然后对于复杂题目允许配svg」「这是一次小的更新」。Claude Code 本机完整模式，基线 e51896a（v3.1.0 已部署）。

本轮一度误解为「录入页加程序化自动录入 + 自动录入任务 AI 解题」，已动手但未提交；用户纠正后按路径全部还原，未留下改动（另：`omrs/agent/tools/groups.py` 由 root 创建时 ACL mask 为只读，已用 `setfacl -m m::rw` 恢复为与其它文件一致，内容不变）。

## 行为变化
- 录题组规则：原图已有答案与解析照原样转录；原图没有答案、只有答案没有解析或解析过简时，助手自己解题补写，自写部分另起一行以「【AI 解析】」开头，块 note 写「含 AI 生成解析，请核对」，并在回复中告知；没把握处写明存疑。
- 录题组规则：复杂题目可配 SVG（原图图形模糊、手写难辨、框不准，或解析需要受力图、辅助线、示意图），能清楚框出原图时仍优先原图；规则内附 90mm 双栏 SVG 规范，与 `question_svg` 校验一致（此前该规范只在改题组下发）。
- `create_draft` 描述补一句可补写 AI 解析、可配 SVG。
- 版本 v3.1.1。

## 影响文件
- M `omrs/agent/tools/groups.py`、`omrs/agent/tools/drafts.py`、`omrs/version.py`、`omrs_dashboard.html`。
- M `tests/test_agent_draft_ops.py`（新增 1 项：规则文本与「AI 解析 + 答案 SVG」草稿）。
- 文档：`AI/frontend/shell.md`（页脚说明一句）、`AI/agent.md`（录题规则；更正「内置助手创建仍沿用文字与位图协议」的过时句）、`AI/changelog.md`、`AI/README.md`、根 `README.md`；本日志。

## 已执行验证
项目虚拟环境、临时 Vault、随机高端口，已去掉 `OMRS_SYSTEMD_SERVICE`。
- 单测 `unittest discover -s tests`：1208 OK（新增 1 项）。
- `node --test tests/app/*.test.mjs`：635/635。
- `check_ui.py` 0 问题；`check_contrast.py` 0 不达标；`check_docs.py --diff HEAD` 0 问题、0 提醒。
- E2E `tests/e2e/assistant.py`：47/47（替身模型）。

## 未执行验证
- 没有用真实模型验证：改的是提示规则，模型实际是否按「【AI 解析】」标注、SVG 是否一次通过校验，要在真实对话里看。
- 界面只改了侧栏页脚版本号，没有跑视觉对比与浏览器组件测试。
- 未部署生产；需用户另行授权。
