# 2026-12-01 恢复掌握度与价值预测执行

> **任务**
> - 标识：mastery-value
> - 状态：进行中

## 背景

用户原话：「在 worktree 中按 `AI/plans/mastery-value/plan.md` 从阶段 0 开始执行（完整模式）。」执行者为 Codex，完整模式。关联的规划日志为 `AI/logs/2026-12-01_mastery-value-plan.md`，本任务执行其计划，不改规划者的执行说明。

主工作区最初 HEAD 为 `05f02a3`。`git status --short` 记录到既有改动：`AI/logs/log.md`、`AI/plans/README.md`、`AI/plans/adaptive-schedule/progress.md`、未跟踪的规划日志与 `AI/plans/mastery-value/`。按阶段 0 第 1 步，只将指定的计划路径提交为 `baef4cd`（`docs: 新增恢复掌握度与价值预测计划`），主工作区原有的日志索引修改保留。

从 `baef4cd` 创建 `/root/workspace/apps/OMRS-mastery-value`，分支 `codex/mastery-value`；新 worktree 开工时无未提交改动。没有读取或写入生产 Vault，没有连接生产端口、重启服务、修改 systemd／Nginx、合入 main 或推送。

## 行为变化

无运行时行为变化，版本仍为 v2.17.0，阶段 1–3 未开始。阶段 0 事实复核发现执行说明的两项硬约束无法同时满足，按第 10 节停止条件 1 收束：

> 价值前 count 名的集合在某个 count 下无法与选题集合一致，并且只调整并列打破和插入取整仍做不到。停下时报告具体 count 与差异。

### 可复现数据与差异

新增回归测试使用临时 Vault、真实 Ledger 投影、共享 `load_plan` 与 `plan_batch`，固定业务日期为 2026-12-05（周六）。50 道合成题中，30 道旧题均需复习（含 1 道连续答错 3 次的顽固题），20 道新题分为 7 道近期录入和 13 道积压新题，覆盖数学、物理、化学。真实活动 Session 占用 14 道旧题，建议题量为 `25 - 14 = 11`。默认调参未改，新题占比为 `9/29 ≈ 0.3103448276`。

| count | 新题名额 | 旧题名额 | 与 10 题批次的差异 |
|---|---|---|---|
| 10 | `ceil(10 × 9/29) = 4` | 6 | 基准 |
| 11（suggested_count） | `floor(11 × 9/29 + 0.5) = 3` | 8 | 移出 `backlog-11`；加入 `old-20`、`old-21` |

10 题集合为：`backlog-11 backlog-12 fresh-00 fresh-01 old-14 old-15 old-16 old-17 old-18 old-19`。

11 题集合为：`backlog-12 fresh-00 fresh-01 old-14 old-15 old-16 old-17 old-18 old-19 old-20 old-21`。

这两组都在计划要求的 `{5, 10, 20, 30, suggested_count}` 内。任意一个固定全局顺序都满足「前 10 名集合包含于前 11 名集合」，而上面两组不满足。这里连新题数量都下降，不能靠并列打破或全局顺序的插入取整解决；若改 `plan_batch` 的配额取整或选题结果，则违反计划的明确禁改项。因此没有开始写 `value_rank` 或迁移掌握度，也没有自行放宽验收。

### 停止位置与后续决策

已完成开工隔离和 count 为 5、10、20、30、11 的现有选题集合回归固定；阶段 0 全量门禁基线尚未完成。规划者需要修订价值契约：建议优先保留用户确认有效的现有选题，让价值表达排序依据，批次继续按题量配额选题；若坚持所有题量都等于固定排序前缀，则必须明确允许改变现有选题。本次执行不替规划者做该决策。合入 main 与生产部署仍需用户另行授权。

## 影响文件

- 新增 `tests/test_mastery_value_baseline.py`：固定 v2.17.0 对五种题量的 UID 集合，检查多科目、到期旧题、新题、顽固题、活动计划与哈希链，复现固定顺序不可能同时匹配 10／11 题集合的必要条件冲突。
- 修改 `AI/algorithm.md`：补充当前题量配额不保证集合包含关系的可验证行为，登记回归入口；没有改变算法。
- 修改 `AI/plans/mastery-value/progress.md` 与 `AI/plans/README.md`：记录停止条件、实测差异、验证范围和恢复入口，执行说明原文不变。
- 新增本任务日志，`AI/logs/log.md` 由文档脚本生成。

## 已执行验证

- 主工作区 `python3 tests/check_docs.py --diff HEAD`：开工规划提交前通过，182 份文档、0 处问题、0 条提醒。
- 在未修改的 v2.17.0 选题代码上，先用内存合成输入核实 10／11 题配额，再用临时 Vault 的真实 Ledger、投影和活动 Session 复现；两种输入的集合差异一致。
- `env -u OMRS_SYSTEMD_SERVICE -u OMRS_BOXDETECT_CONTROL python3 -m unittest tests.test_mastery_value_baseline tests.test_planner tests.test_recommendations tests.test_schedule_workbench -v`：19 项通过，含新增 3 项。证据为 `/tmp/omrs-mastery-value-wx7lv_d7/baseline/selection.log`。
- `node --test tests/app/*.test.mjs`：621 项通过、0 失败、0 跳过。证据为 `/tmp/omrs-mastery-value-wx7lv_d7/baseline/node.log`。
- `python3 tests/check_ui.py`：全仓各违规计数均为 0，0 处问题。
- `python3 tests/check_contrast.py`：58 组、0 组不达标。证据为 `/tmp/omrs-mastery-value-wx7lv_d7/baseline/contrast.log`。
- `python3 tests/check_docs.py --write-log-index` 生成索引，`python3 tests/check_docs.py --diff baef4cd`：182 份文档、0 处问题、0 条提醒。证据为 `/tmp/omrs-mastery-value-wx7lv_d7/baseline/docs.log`。
- `git diff --name-status baef4cd` 核对 6 个本次路径，未改 `omrs/`、`assets/`、执行说明或版本文件。首次 `git diff --cached --check` 提示新测试文件末尾多一个空行，已删除后复查。
- 环境探测：系统 Python 具备 Playwright、Pillow 和 pytest，缺少 Segno；在证据目录创建了独立临时 venv，未安装依赖、未修改系统环境或仓库依赖。停止条件出现后没有继续为全量门禁准备环境。

## 未执行验证

- 第 9 节的全量后端、组件浏览器、E2E（含新增的 catalog、board、assistant、mcp）、合成模拟、视觉与 `run_gates`：阶段 0 事实复核已触发停止条件 1，未进入运行时修改；仅执行选题回归、Node、UI、对比度与文档检查，不能据此宣称全量门禁通过。
- 阶段 1 的掌握度公式、ledger-v7 重放与修正一致性、击杀一致性和价值读取验收：未实施，当前矛盾会影响目标及验收，须先由规划者修订契约。
- 阶段 2 的页面验收与 320／390／1024／1440 px 真实浏览器闭环：未改前端，不把现有 Node 回归视为浏览器验收。
- 阶段 3 的生产 Vault 副本离线重放、推荐集合比较、最低掌握度 20 题与 v2.18.0 发布：未进入该阶段，未访问真实题库。
