# 2026-12-19 问题击杀进度与图谱视图规划

> **任务**
> - 标识：problem-graph-plan
> - 状态：已交付

## 背景

用户原话：「我觉得目前题目和问题的联系做的不好」「当我打开问题工作台,我可以切换图谱视图」；讨论后收窄为「进度的话,按击杀吧」「相关题目全部击杀,先这么来」「问题,然后每个问题会和关联题目连线,问题关联并不直接连线」「新出的题在omrs外部,先不管」「制定计划,中间有问题随时问」。Claude Code，完整模式，基线 `7ee46c0`（v3.1.2），工作区开工时干净。只产出计划，不改业务代码。

## 行为变化

无。只新增计划文档，供执行者实现。

## 影响文件

- `AI/plans/problem-graph/plan.md`（新增）：执行说明，含用户原话 U1–U9、进度、疑似解决和重要程度口径、图谱交互、接口契约、验收与停止条件。
- `AI/plans/problem-graph/progress.md`（新增）：状态块、分期与需确认的默认项。
- `AI/plans/README.md`：「现有计划」表新增一行。
- `AI/logs/log.md`：由 `check_docs.py --write-log-index` 重新生成索引。
- `AI/logs/2026-12-19_problem-graph-plan.md`（新增）：本日志。

## 已执行验证

- 读代码确认计划依据的事实：`omrs/problems.py` 的 `search`、`get` 与 `links` 表；`omrs/scheduling.py` 的 `is_killed_state`；`omrs/data_repository.py` 的 `mastery_rows`；`omrs/mcp/problems.py` 直接返回问题域的结果；`assets/vendor/` 没有图形库。
- 计划引用的测试与源码路径逐一用 `ls` 确认存在。
- `python3 tests/check_docs.py --diff HEAD`：第一次退出码 1（日志索引未同步）；运行 `--write-log-index` 后重跑，177 个文档 0 处问题，退出码 0。

## 未执行验证

- 未运行任何业务测试：本次没有改动代码。
- `history_projection` 是否已排除被撤销的反馈，只是从文档推断，没有实测；已列为计划阶段 0 的复核项。
