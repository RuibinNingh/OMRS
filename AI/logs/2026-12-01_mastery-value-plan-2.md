# 2026-12-01 恢复掌握度与价值预测规划修订

> **任务**
> - 标识：mastery-value-plan-2
> - 状态：已交付

## 背景

续 `AI/logs/2026-12-01_mastery-value-plan.md`。Codex 在阶段 0 触发停止条件 1：同一数据选 10 题含 4 道新题、选 11 题只含 3 道，全局固定价值排序无法与选题一致。用户同意价值按新旧题分池排序（V9），并要求把调度页、题库卡片、主页卡片的界面优化并入本计划（V10）。原话 V7–V10 已追加到 `AI/plans/mastery-value/plan.md`。

本任务由 Claude Code 在主工作区以完整模式做规划，不改业务代码。Codex 的 worktree `/root/workspace/apps/OMRS-mastery-value` 归 root 所有，规划者无写权限，修订文件写在主工作区，由 Codex 带入 worktree。

## 行为变化

无运行时行为变化。

## 影响文件

- 修改 `AI/plans/mastery-value/plan.md`：追加原话 V7–V10；价值改为按池排序及对应验收与停止条件；新增阶段 3「界面改版」，收尾顺延为阶段 4；击杀调度与新题名额取整现象列入「不要处理」。
- 新增 `AI/plans/mastery-value/spec-ui.md`：实测问题、调度页、题库画廊卡片、仪表盘卡片规格与页面验收。
- 修改 `AI/plans/README.md`：更新本计划状态。
- 新增本日志。

## 已执行验证

- 用 fixture full 档（40 题）在随机高端口起隔离实例，用独立 headless Chromium 经 CDP 截取仪表盘、调度页、题库画廊，宽 1440 与 390 px，脚本错误 0、横向溢出 0。调度页整页高 4620／7118 px。截图只放在 `/tmp/omrsshots/`，不进仓库。
- 用 `omrs.memory_model` 计算击杀题间隔：7–9 分首杀在目标回忆 90% 时 21 天，此后按时高分答对的间隔依次约为 104 天、444 天；10 分首杀为 60 天。
- 主工作区 `python3 tests/check_docs.py --diff HEAD` 退出码 0（183 份文档，0 处问题）。

## 未执行验证

- 未读取生产数据（无权限）；fixture 反馈都在同一天，回忆值全为 100%，界面问题以结构为准。
- 未在 worktree 中运行任何门禁；规划修订未提交，由 Codex 带入 worktree 后提交。
