# 2026-12-01 恢复掌握度与价值预测规划

> **任务**
> - 标识：mastery-value-plan
> - 状态：已交付

## 背景

v2.17.0 双层调度发布后，用户反馈「我连哪道题没掌握好都无法分辨了」，同时确认「排题效果确实好了」，同意恢复掌握程度并新增价值预测。原话 V1–V6 见 `AI/plans/mastery-value/plan.md`。

本任务由 Claude Code 在本机 Git 工作区以完整模式执行，只做规划，不改业务代码、测试和配置。基线为 main 的 05f02a3，开工时 `git status --short` 无输出。

## 行为变化

无运行时行为变化。新增计划 `AI/plans/mastery-value/`，交 Codex 执行。

## 影响文件

- 新增 `AI/plans/mastery-value/plan.md`：用户原话、实测事实、契约、验收与停止条件。
- 新增 `AI/plans/mastery-value/progress.md`：状态块与分期。
- 修改 `AI/plans/README.md`：登记本计划。
- 修改 `AI/plans/adaptive-schedule/progress.md`：「遗留与下一步」追加一句指向本计划。
- 新增本日志。

## 已执行验证

- 读代码核实：`omrs/scheduling.py` 把 `mastery` 写成 `pre_recall`；`omrs/planner.py::_derived` 在读取时用回忆概率覆盖 `mastery`；前端 34 个 JS 文件引用回忆字段。
- 运行 `omrs.memory_model` 纯函数：首练答错隔 1 天回忆 90%；稳定度 30 天的题隔 10 天 96%、隔 20 天 93%。由此确认回忆概率无法区分掌握程度。
- 用 `git show 4be25c2:omrs/scheduling.py` 取得 v2.16.0 熟练度公式。
- `python3 tests/check_docs.py --write-log-index` 后 `--diff HEAD` 退出码 0。

## 未执行验证

- 没有读取生产数据目录 `错题/.omrs`（当前账户无权限），计划中不含真实题库统计。
- 没有起隔离实例，也没有打开浏览器；这些由执行者在阶段 0–3 完成。
- 本次规划文件未提交，由执行者在阶段 0 按计划提交。
