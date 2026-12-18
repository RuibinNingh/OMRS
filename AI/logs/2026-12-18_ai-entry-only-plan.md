# 2026-12-18 录入收敛为 AI 录入：规划

> **任务**
> - 标识：ai-entry-only-plan
> - 状态：已交付

## 背景
用户原话：「我打算优化掉目前的录入题目功能，原因是获取题目或许不再成为难点，因此AI训练和网关,以及自动框选服务应该被淘汰了，我需要引导用户使用AI录入，给我方案」；后续补充保留手动录入与作业帮搜题、旧数据备份到 SSD 后删除、网关移出本仓库且客户端只连 home 域名官方服务。Claude Code 在本机 Git 工作区（基线 28d9b0e，v2.20.0）只读调查后编写计划，新建 `AI/plans/ai-entry-only/`。

## 行为变化
无。本任务只新增计划文档，不改代码、测试与配置。

## 影响文件
- A `AI/plans/ai-entry-only/plan.md`：总纲、原话、分期、默认决策。
- A `AI/plans/ai-entry-only/exec-2026-12-18.md`：给 Codex 与 Hermes 的执行说明。
- A `AI/plans/ai-entry-only/progress.md`：进度状态块。
- M `AI/plans/README.md`：现有计划表新增一行。
- A 本日志。

## 已执行验证
- 读代码确认依赖：`image_size`、`draft_training`/`draft_detect` 延迟导入、`recover_pending` 调用点、`ai_assist` 的保留用途、作业帮客户端对 `svg`/`validation` 的使用、`deploy/zuoyebang.service` 共用发布目录、`service_config.py` 配置字段。
- `python3 tests/check_docs.py --diff HEAD`，结果见交付回复。

## 未执行验证
- 未在隔离实例实测页面与接口；未查看生产 Vault 实际数据目录与数量，列入执行说明阶段 0。
- 未运行单测与浏览器门禁（无代码改动）。
