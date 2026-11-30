# 2026-11-30 双层调度规划

> **任务**
> - 标识：adaptive-schedule-plan
> - 状态：已交付

## 背景

用户在同一次对话中提出调度算法与练习频率严重不适配，经多轮讨论后要求生成计划文件交 Codex 执行。原话 U1–U15 原样记录在 `AI/plans/adaptive-schedule/plan.md`。

本任务由 Claude Code 在本机 Git 工作区以完整模式执行，只做规划，不改业务代码、测试和配置。基线为 main 的 4be25c2（v2.16.0），开工时工作区无未提交改动。

## 行为变化

无运行时行为变化。新增计划文件夹 `AI/plans/adaptive-schedule/`（总纲、执行说明、算法规格、页面规格、进度），并在计划索引登记。

## 影响文件

- 新增 `AI/plans/adaptive-schedule/plan.md`：用户原话、目标、实测现状、架构、分期、决策与不做。
- 新增 `AI/plans/adaptive-schedule/exec-2026-11-30.md`：给 Codex 的执行说明，含阶段 0–5、契约、边界、验收、验证与停止条件。
- 新增 `AI/plans/adaptive-schedule/spec-engine.md`：记忆层公式与参数、执行层算法、调参键、模拟验收工具与阈值、标准答案。
- 新增 `AI/plans/adaptive-schedule/spec-ui.md`：今日推荐页面、反馈「下次见」、全站口径与 A／B 级小巧思。
- 新增 `AI/plans/adaptive-schedule/progress.md`：状态块与分期。
- 修改 `AI/plans/README.md`：在「现有计划」中登记本计划。
- 新增本日志。

## 已执行验证

- **生产数据只读分析：**经本机回环 `GET /api/stats` 与分页 `GET /api/history?limit=500` 读取生产实例。
  - 共 1145 条提交、688 条有效反馈、390 道在用题。
  - 得出练习频率、积压、间隔、回忆率、首练分布等数据（见 plan.md「实测现状」）。
  - 未写入生产，数据副本只在 `/tmp`。
- **代码核实：**
  - 新题排不到的机制：`generate_recommendations` 的到期列表排序，加上前端 `smartPick` 取前 N 道。
  - `PROJECTOR_VERSION` 为 ledger-v5。
  - `total_due` 两处口径不一致，助手工具使用本机日期。
  - 后端、前端、测试三个只读检索代理汇总了影响面。
- **记忆参数拟合：**在真实历史上对 FSRS-5 公式做坐标搜索，logloss 从 0.654 降到 0.575。
- **8 周模拟（`/tmp` 临时脚本，不进仓库）：**现行规则直接调用仓库的 `transition_review` 作为基线，结果写入 spec-engine.md 第 5 节。
  - 方案经三轮迭代：新题名额对半、新旧两队列平衡、自校准。
  - 另做三种学生模型的稳健性检查和无状态控制器对比。
- **标准答案：**按规格参数计算了 4 组序列的 pre_recall、S、D，作为单元测试对照。
- **文档门禁：**`python3 tests/check_docs.py --diff HEAD`，结果见交付回复。

## 未执行验证

- 未运行后端、Node、浏览器与 E2E 门禁：本任务没有修改代码。
- 未在仓库内实现模拟工具：规划阶段的脚本只在 `/tmp`，执行阶段按 spec-engine.md 第 4 节重建。
- 规划阶段的模拟以记忆模型扮演学生，结论只说明方向。真实效果需执行后用模拟验收工具和离线副本演练确认。
- 未提交 Git：用户未要求提交；执行说明阶段 0 规定先单独提交计划文件。
