# 2026-12-18 自动录入：B 助手草稿工具补齐

> **任务**
> - 标识：ai-entry-auto-b
> - 状态：已交付

## 背景
执行计划 `AI/plans/ai-entry-auto/exec-2026-12-18.md` 的 B 期（评审 P0-1～4）。用户原话：「录入工具也不完善 不能直接加SVG之类的」「然后补上 p0～2 的修订」。Claude Code 本机完整模式，基线 62ed2c5（A2+A3）。

同轮附带修复用户反馈：「这样用户无法分辨提醒在哪」——截图里侧栏「录入」显示 1，但顶栏三个页签都没有角标。

与执行说明的偏差（目标与契约不变）：
- 块操作不另开领域入口，而是给 `patch_draft` 增加 `block_ops` 参数：字段补丁、文字补丁和块操作在同一事务里执行，revision 只加 1，人工保护时整批回滚。
- 创建时的 box 与 svg 在 A1 时已由领域层 `create_draft` 支持（agent 渠道），B 期只补工具 schema 与参数转换。
- set_box 命中人工调过的框（`box_origin` 为 manual 或 ai_edited）时，建议目标记为 `box:<块 id>`。

## 行为变化
- `create_draft` 工具：图片块可带归一化 `box`（写 `box_origin=ai`，有框即不需框选）；新增 `kind=svg` 块，`svg` 写完整源码，沿用 `question_svg` 校验，最多 3 个。
- `update_draft` 工具新增 `block_ops`：insert、delete、move、set_box、replace_kind、add_source、remove_source，图片用 `IMG-n`。
- 新增 `discard_draft`（rev）：只能丢弃本对话未入库草稿，带 `expected_revision`。
- 角标：顶栏「审核中心」页签新增与侧栏「录入」同数的待审角标（`#tab-review-count`），零时隐藏。
- 助手页：`discard_draft` 结果卡，成功后发 `drafts:changed`；块标签显示「SVG 配图」；图片框保护建议显示坐标对照，被拦下的块操作显示说明。

## 影响文件
- 后端：M `omrs/draft_write.py`（`_apply_ops`、`_write_ops`、`patch_draft`）、`omrs/drafts.py`（转发参数）、`omrs/agent/tools/drafts.py`。
- 前端：M `assets/app/features/assistant/tools-view.js`、`controller.js`；角标 M `omrs_dashboard.html`、`assets/app/domain/ai-review.js`、`assets/app/styles/shell.css`。
- 测试：A `tests/test_agent_draft_ops.py`（6 项）；M `tests/app/ai-review.test.mjs`、`tests/e2e/ai_review.py`、`tests/e2e/shell_router.py`（页签角标）。
- 文档：`AI/agent.md`、`AI/drafts.md`、`AI/frontend/assistant.md`、`AI/frontend/shell.md`、`AI/frontend/architecture.md`、`AI/frontend/design-system.md`、`AI/frontend/ai-review.md`、`AI/plans/ai-entry-auto/progress.md`；本日志。

## 已执行验证
均在项目虚拟环境、临时 Vault、随机高端口下执行，已去掉 `OMRS_SYSTEMD_SERVICE`。
- 单测 `unittest discover -s tests`：1198 OK（新增 6 项）。
- `node --test tests/app/*.test.mjs`：635/635；`tests/app/run_browser.py` 退出码 0。
- `check_ui.py` 0 问题；`check_contrast.py` 0 不达标。
- E2E：`assistant.py`、`ai_dock.py` 退出码 0；`ai_review.py` 50/50（含新增页签角标检查）；`shell_router.py` 50/50（零待审时页签角标隐藏）。
- 人工查看 `ai_review.py` 截图 dark-1440、light-390：「审核中心」页签显示角标 1，与侧栏一致，手机宽度不溢出。
- `check_docs.py --diff HEAD` 退出码 0。

## 未执行验证
- 没有用真实模型跑 box／svg／block_ops：工具层由单测直接调用，模型是否会正确使用新参数要到 D 期改提示词后再看。
- 没有跑视觉对比：B 只改了助手结果卡文案和一个角标，界面差异由上面的截图核对。
- 未部署生产；生产部署须由用户另行授权。
