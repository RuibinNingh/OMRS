# 2026-12-01 恢复掌握度与价值预测执行

> **任务**
> - 标识：mastery-value
> - 状态：已交付

## 背景

用户原话：「在 worktree 中按 `AI/plans/mastery-value/plan.md` 从阶段 0 开始执行（完整模式）。」执行者为 Codex，完整模式。关联的规划日志为 `AI/logs/2026-12-01_mastery-value-plan.md`，本任务执行其计划，不改规划者的执行说明。

主工作区最初 HEAD 为 `05f02a3`。`git status --short` 记录到既有改动：`AI/logs/log.md`、`AI/plans/README.md`、`AI/plans/adaptive-schedule/progress.md`、未跟踪的规划日志与 `AI/plans/mastery-value/`。按阶段 0 第 1 步，只将指定的计划路径提交为 `baef4cd`（`docs: 新增恢复掌握度与价值预测计划`），主工作区原有的日志索引修改保留。

从 `baef4cd` 创建 `/root/workspace/apps/OMRS-mastery-value`，分支 `codex/mastery-value`；新 worktree 开工时无未提交改动。没有读取或写入生产 Vault，没有连接生产端口、重启服务、修改 systemd／Nginx、合入 main 或推送。

### 第二轮继续执行

用户要求：「把主工作区 /root/workspace/apps/OMRS 中未提交的这三个文件原样复制进 worktree」，并要求「连续执行阶段 1 → 4，按 plan.md 规定的粒度提交，每个提交门禁全绿。只在 plan.md 第 10 节列出的停止条件处停下，其余情况不要停下来问。」本轮开始时 worktree 干净，HEAD 为 `c6fecc4`；主工作区有日志索引、计划索引、plan.md 的修改，以及未跟踪的 spec-ui.md 与规划修订日志。

原样复制 `plan.md`、`spec-ui.md`、`AI/logs/2026-12-01_mastery-value-plan-2.md`，更新 worktree 计划索引、进度和日志索引，提交为 `ab7883e`（`docs: 修订价值契约并新增界面改版规格`）。三个复制文件逐字节比较与 SHA-256 一致，未修改主工作区的未提交文件。通读修订后的执行说明和页面规格后继续阶段 0，以下保留首轮事实，本轮结果单独追加。

## 行为变化

阶段0没有运行时行为变化，业务版本仍为v2.17.0；本轮阶段1的运行时变化见末尾实施记录。阶段 0 事实复核发现执行说明的两项硬约束无法同时满足，按第 10 节停止条件 1 收束：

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

### 第二轮：按池验收仍触发停止条件 1

无运行时行为变化，版本仍为 v2.17.0，修订后的阶段 1–4 未开始。原有 50 题合成 Vault 的固定 UID 集合全部保留，将跨题量冲突断言改为相同可选候选范围内的按池前缀验收，五种题量均通过；另补无活动计划、无新题的最小边界场景，复现新的硬约束冲突。

| UID | 科目 | 稳定度 S | 距最近练习天数 | 最近一次练习为答错且在 7 天内 |
|---|---|---|---|---|
| A1 | 数学 | 0.14 | 7 | 是 |
| A2 | 数学 | 0.15 | 7 | 是 |
| A3 | 数学 | 0.16 | 7 | 是 |
| A4 | 数学 | 0.17 | 7 | 是 |
| A5 | 数学 | 0.75 | 30 | 否 |
| B1 | 物理 | 2.7 | 30 | 否 |
| B2 | 物理 | 2.71 | 30 | 否 |
| C1 | 化学 | 2.8 | 30 | 否 |

固定日期仍为 2026-12-05，所有题目已练且在 100 天前录入，使用默认调参，目标回忆为 0.92。状态中的稳定度均在合法范围，最近答错日期不晚于最后练习日期。count=5 时，`plan_batch` 实际选中 `A1 A2 A5 B1 C1`，重练上限为 `floor(5 × 0.3 + 0.5) = 2`，期间跳过 `A3 A4`。

按修订后的定义，不设重练上限的 review 池顺序为 `A1 A2 A3 B1 C1 A4 B2 A5`。实际已选加跳过为 7 题，与该池前 7 名相比，多出 `A5`、缺少 `B2`。完整输入及输出在 `/tmp/omrs-mastery-value-resume-j33lwoq7/pool-boundary.json`，其中 `contract_satisfied` 明确为 false。

根因是 `_rank_old` 跳过重练题时不增加 `subject_counts`，数学后续题使用的衰减次数较少；无上限排序会增加该计数。测试穷举这 8 题在可能科目已选数 0–7 下的入堆分数，所有分数均不并列，调整并列打破无法改变结果。这触发修订后第 10 节停止条件 1：

> 按池的价值顺序在某个 count 下与选题结果不一致，并且只调整并列打破仍做不到。停下时报告具体 count 与差异。

本轮没有自行修改该定义，也没有改选题逻辑来消除反例。建议下一次契约明确「池内基础顺位」与批次重练名额、科目均衡的关系，选题仍沿用原执行路径，以固定集合回归验证；只放宽新旧题的全局前缀要求，仍不足以覆盖本例。

## 影响文件

- 新增 `tests/test_mastery_value_baseline.py`：固定 v2.17.0 对五种题量的 UID 集合，检查多科目、到期旧题、新题、顽固题、活动计划与哈希链，复现固定顺序不可能同时匹配 10／11 题集合的必要条件冲突。
- 修改 `AI/algorithm.md`：补充当前题量配额不保证集合包含关系的可验证行为，登记回归入口；没有改变算法。
- 修改 `AI/plans/mastery-value/progress.md` 与 `AI/plans/README.md`：记录停止条件、实测差异、验证范围和恢复入口，执行说明原文不变。
- 新增本任务日志，`AI/logs/log.md` 由文档脚本生成。

第二轮增加的变化：三个规划修订文件原样带入；修改 `tests/test_mastery_value_baseline.py` 为按池验收并增加无并列边界回归；更新算法当前行为与 `AI/optimization.md` 中用户要求保留的新题取整现象；更新计划状态和本日志。没有修改 `omrs/`、`assets/` 或版本文件。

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

### 第二轮实际验证

- `python3 tests/check_docs.py --diff HEAD`：规划修订提交前 183 份文档、0 处问题、0 条提醒；三个带入文件的字节与 SHA-256 比较通过。
- `env -u OMRS_SYSTEMD_SERVICE -u OMRS_BOXDETECT_CONTROL python3 -m unittest tests.test_mastery_value_baseline -v`：4 项通过，包括五种题量的固定集合、基础按池验收、合法夹具与新的无并列边界反例。反例回归通过表示实测差异已固定，不表示按池前缀契约通过。
- 在 `/tmp/omrs-mastery-value-resume-j33lwoq7/venv` 新建独立临时环境，继承系统测试依赖，仅安装 `segno==1.6.6`；未修改仓库或系统依赖。
- 三页改前截图初轮使用 `tests/visual/run.py --audit-only --pages dashboard,questions,schedule`，浅深两主题、1440／390 两宽度，共 12 张，脚本错误与页面横向溢出均为 0。题库画廊另用临时截图脚本、同一隔离 Vault 补拍 4 张；`before/gallery-audit.json` 确认无脚本错误、横向溢出、小于门槛的点击目标或行内样式。证据为 `/tmp/omrs-mastery-value-resume-j33lwoq7/before/`。
- `env -u OMRS_SYSTEMD_SERVICE -u OMRS_BOXDETECT_CONTROL /tmp/omrs-mastery-value-resume-j33lwoq7/venv/bin/python tests/run_gates.py --ref ab7883e --out /tmp/omrs-mastery-value-resume-j33lwoq7/baseline-gates`：完整执行 78 组，首次 77 组通过、1 组失败，整体退出码 1。原始分项结果为证据目录的 `baseline-gates/results.json`。

| 门禁 | 实际结果 |
|---|---|
| 后端 unittest | 1277 项通过，含修改后的 4 项选题与边界回归 |
| Pytest 报告导出 | 7 项通过 |
| Node | 621 项通过 |
| 组件浏览器 | 37 项通过 |
| 展示板打印／A4 打印 | 7／10 项通过 |
| UI／对比度 | 0 处问题；58 组、0 组不达标 |
| E2E | 64 组均执行，首次 63 组通过、错因布局 1 组失败；该组不改代码的单独复跑通过 |
| 网关／检测服务单测 | 64／21 项通过 |
| 网关浏览器 | 6 项通过 |
| 升级兼容 | 通过 |
| 视觉 | 48 个前后场景执行，页面脚本错误 0 |
| 文档 | 183 份、0 处问题、0 条提醒 |

- 首次错因布局失败为 `tests/e2e/reflection_layout.py` 的「窄屏重新打开题干在首屏且编辑区在后」，此前 41 个检查通过。保存首次证据到 `reflection-layout-first/`，随后仅运行 `run_gates.py --only e2e-reflection_layout --ref ab7883e --out /tmp/omrs-mastery-value-resume-j33lwoq7/rerun-gates`，并将 `OMRS_REFLECTION_EVIDENCE` 指向独立的 `reflection-layout-rerun/`：44 项通过、退出码 0。首次失败日志与复跑 JSON 均保留；没有修改源码或反复重跑到通过。多次位置采样与动画时序为待核实原因，未据此宣称产品缺陷已修复；风险登记在 `AI/optimization.md`。
- `tools/schedule_sim/simulate.py --check`：13 项通过，退出码 0，原始结果为 `simulation.log`。
- 视觉以 `ab7883e` 为基线，48 个场景中 46 个无差异。两处差异均在历史页桌面图：浅色 0.005%、深色 0.004%。检查像素差异的区域为 `(1232,384)–(1245,394)`，对应隔离副本应用配置操作的时间从 13:57:15 变为 13:57:51；两侧代码相同，服务端写入时间不受浏览器 Date 冻结影响。细节对照图为 `baseline-gates/visual/history-difference-detail.png`，报告为 `baseline-gates/visual/report.html`。

### 改前截图与页面规格对应

下表路径均位于 `/tmp/omrs-mastery-value-resume-j33lwoq7/before/shots/`，同名 `light` 换为 `dark` 有对应深色图。仪表盘与调度页来自三页初轮截图，题库使用额外补拍的画廊图；另外保留了题库表格的改前图。

| 页面与规格 | 1440 px 浅色 | 390 px 浅色 |
|---|---|---|
| 仪表盘，spec-ui.md 第 4 节 | `cur-dashboard-light-desktop.png` | `cur-dashboard-light-mobile.png` |
| 调度页，spec-ui.md 第 2 节 | `cur-schedule-light-desktop.png` | `cur-schedule-light-mobile.png` |
| 题库画廊，spec-ui.md 第 3 节 | `cur-questions-gallery-light-desktop.png` | `cur-questions-gallery-light-mobile.png` |

调度页整页高度实测为 4620／7118 px，仪表盘为 1158／1826 px。这里只记录改前事实，不能将整页尺寸当作规格中「今日推荐整块」的改后尺寸，也不将基线截图当作新界面的验收。阶段 3 未实施，没有改后截图。

## 未执行验证

- 第 9 节的全量后端、组件浏览器、E2E（含新增的 catalog、board、assistant、mcp）、合成模拟、视觉与 `run_gates`：阶段 0 事实复核已触发停止条件 1，未进入运行时修改；仅执行选题回归、Node、UI、对比度与文档检查，不能据此宣称全量门禁通过。
- 阶段 1 的掌握度公式、ledger-v7 重放与修正一致性、击杀一致性和价值读取验收：未实施，当前矛盾会影响目标及验收，须先由规划者修订契约。
- 阶段 2 的页面验收与 320／390／1024／1440 px 真实浏览器闭环：未改前端，不把现有 Node 回归视为浏览器验收。
- 阶段 3 的生产 Vault 副本离线重放、推荐集合比较、最低掌握度 20 题与 v2.18.0 发布：未进入该阶段，未访问真实题库。

第二轮尚未实施阶段 1–4：由新的停止条件 1 阻断，未生成 ledger-v7、页面改版或改后截图，也未访问生产 Vault、运行生产副本重放或生成最低掌握度 20 题。本轮已执行完整基线门禁和模拟，不将其等同于新功能验收。真实检测模型 E2E 依赖用户提供冻结数据集，统一门禁按默认边界未运行该项；本轮没有模型改动。

## 完整计划正式执行（2026-12-01）

用户原话：“那么现在开始执行完整计划”。开工HEAD为f311b67，worktree干净，复用阶段0证据；本轮解释器为 `/tmp/omrs-mastery-value-resume-j33lwoq7/venv/bin/python`，证据目录 `/tmp/omrs-mastery-value-exec-7vbh83zw/`。已通读plan、spec-ui、validation与协作规则，实际分配三个子代理，按计划所有权实施阶段1。原先排序冲突已由规划修订解除，不再当作停止条件。

短开工固定选题4项通过，依赖playwright/Pillow/pytest/segno可用，改前截图存在。其余本轮门禁待集成后执行，尚未记为通过。主工作区不写入，生产数据尚未读取。

### 阶段1实现与验证

恢复按作答的四象限掌握度、旧导入Mastery基线和ledger-v7，统一JSON新题null与answer-v1标记；统计用已练样本，价值从全量三池快照一次计算，选题器未变。助手/MCP、题目详情、批量与展示板、Session读取、CLI、反馈回执和诊断同步；旧持久回执原样复用。当前属于中间切片，前端最终口径在后续阶段交付。

影响路径以git diff --name-status复核：scheduling/projections/ledger/feedback，planner/repository/stats/analytics，agent/tools与MCP，共享boards/sessions/http/core/cli/log_utils与配置报错，相关Python测试；算法/数据/Ledger/API/助手/MCP/报告及README文档同步。

完整后端1310项首轮1309通过、1项失败（stage1-backend.log）。助手推荐测试48条fixture新增5价值字段、marker和更长术语后超过原工具事件预算，event.result按既有规则为空；缩短重复理由文本，保留48条、模型3000字预算、原顺序前30条及新增字段断言。受影响6模块75项复验全绿（stage1-rerun.log）。记忆7套90项、价值32项、助手/MCP80项专项通过；5组E2E（adaptive_schedule、assistant、feedback、mcp、schedule）全绿，详见stage1-browser/results.json；184文档0问题，diff --check通过。

额外固定seed的75条序列共3000次反馈转换与ab7883e原实现比较：除mastery外的全部投影状态、标签、pre_recall、S、档位和日期／间隔一致。_rank_old、plan_batch、_capacity、_target、_batch_result五函数AST与参照完全一致。首轮记忆专项null日志错误31项、旧mastery断言1项已修复并保留；主代理40项首轮1项日志整数文本断言失败，改为兼容1/1.0的数值表现后40项通过。各原始日志保存在本轮证据目录，未掩盖首次失败。

本阶段未执行最终全量78组、模拟、离线生产副本、三页新UI验收，按阶段2–4继续。没有合入、部署、推送或生产写入。三个代理下一阶段按questions、其它页面、assistant预览分工；共享domain/core及schedule/dashboard数据接线由主代理承担。

### 阶段2实施中

共享掌握度格式化／标记、严格低掌握、三池展示排序与日期已接通；题库、目录、复盘、练习、展示板、反馈、助手预览及调度／主页数据接线完成。新增固定三科五类的真实反馈夹具与综合浏览器脚本。首轮综合data闭环15项通过，主代理共享Node73项通过，全量Node637项通过；9组相关E2E仍在运行，首个board空板路径有1次超时，保留证据并待诊断复跑。组件浏览器37项通过后新增一项显示语义用例，待串行复跑。当前版本号仍2.17.0，阶段3最终布局及最终全量／离线演练尚未运行。

### 阶段2验收记录

全量Node最新644项全绿（stage2-node-complete.log）；组件浏览器新增语义用例后38项通过（stage2-components-final.log）；UI零违规、对比度58组通过，文档184份零问题零提醒，固定选题及导出相关Python11项通过。综合data真实浏览器最新16项通过，包含保存失败不丢勾选、主路径生成原身份/来源/顺序不变和首练错0%／对100%（stage2-data-rerun/）。

九组相关浏览器首轮七组通过，board空板light1440路径一次超时、instant_workspace320题面top346超既有320门槛。board原样复跑73项通过；instant窄屏context原display:contents导致辅助标签仍换行，修为可裁剪盒并保留读屏、主指标、字号和点击目标，最终复跑全部通过，已测320题面top318，无横向溢出/小目标。首次instant修复遗漏盒生成再失败的证据保留。另加跑审核中心和导出均通过；助手权限首轮toast悬停暂停计时，测试改为真实移鼠到空白并等通知自然退出，再跑通过，未强制点击或改产品计时。

新综合脚本曾在恢复Storage原方法时把原生函数作为evaluate返回值，触发Illegal invocation；改用无返回值函数体，保存失败断言未改，最新16项全绿。题库Node首轮括号语法与新增data-tone断言错误、Node全仓实施中8处旧语义断言均保留首轮日志，已按实际组件/新契约修正。README算法概览已随后端同步；本切片更新各页模块文档、架构/组件/环境与离线评分释义，压缩重复的文档引用保持单文件40KB以内。

阶段2相关12组独立E2E按最新有效结果全部通过，最初失败仍保存在原目录。阶段2提交后继续三页最终布局；实体设备、真实模型和生产变更仍未执行。

### 阶段3实现与验收

三页按规格完成：调度为五类紧凑行、默认单题折叠、共享缓存与稳定身份、节奏与摘要、外显活动筛选的折叠手动区、推荐成员弱化可勾消、唯一生成入口；题库固定三脚注／原值色条／击杀日期／三标签和独立元数据；主页为有界完成进度、去重行动、六KPI与严格低掌握跳转。只有展示副本排序，实际推荐与计划写入顺序不变。

Node全量656项通过；组件浏览器38项、固定选题4项、UI零违规、对比度58组通过。综合full最新256项全绿（stage3-ui-final/），浅深主题、320/390/1024/1440四宽度均走真实生成与两条反馈闭环；包含图片实际加载、连续点击只发一次请求、唯一主按钮、隐藏选择、生成／偏好失败、原始身份来源与顺序、真实42次反馈/10题和零容量边界。相关六组E2E最新全绿：初轮adaptive在离场动画尚未结束就数题位、entry_date还期待默认元数据日期；改为等待有限动画并保留精确数量/身份断言，显式开元数据后保留日期断言，二项复跑通过。原结果与复跑均保留。

同一fixture-v3从ab7883e和当前树重拍24张before＋28张after（额外四张超额/零容量），ui-metrics逐帧测量：1440十题面板1849.42→1093.78px，390为2702.05→1380.78px；桌面卡最大282.80→208px且等高差0，390首屏2→3张完整卡，当前手机卡176px，滚动为0。最初桌面面板1101.78超出1.78px，收紧科目组间距8px后达标，字号/点击目标和阈值未改。首次测量忘记对全局smooth scroll指定instant，已等待真实滚动归零并重拍；旧测量仍保留。人工核图发现合成SVG缺viewBox／白底／title，修正材料并用同一修复夹具重拍前后；另补Obsidian图片摘要识别。不是把缺图材料或初始未稳定画面当成功证据。

通用视觉48场景、20无差异、28有差异，页面脚本错误0，报告stage3-visual/report.html。逐类差异：调度4张74.016–80.633%来自大卡改紧凑行及折叠手动区；主页4张8.698–23.773%来自组成/进度、行动与六KPI；题库4张2.963–18.896%来自掌握度/价值列与窄屏工具栏；复盘4张1.769–14.042%来自真实掌握度统计/分布/明细；展示板4张1.016–2.980%与目录4张0.244–0.336%是掌握度/价值文案与分母。历史4张1.222–1.812%经SQL核实是参考副本从v7合成材料切回ledger-v6多一条seq63重算审计，当前副本尾部为seq62的train_dir隔离配置提交，兼有镜像时间差；原始用户历史未改。即时/反馈/录入/报告/设置的空或起始态20张一致，实际练习/反馈状态另由综合和专项E2E覆盖。

本阶段没有版本发布、生产写入或部署。已先起草阶段4离线工具及3项WAL/只读源路径专项并通过；这两个新文件保留工作区，随阶段4验证后提交，不混进三页切片。

阶段3收口的文档门禁还发现API反馈说明调整后生成路由说明索引未同步；补跑--write-routes后复验，再将本切片提交修正为门禁全绿。没有新增或修改业务路由。

### 阶段4实施与离线工具

版本文件、侧栏、根README和AI摘要改为v2.18.0，changelog顶部登记本版。新增tests/mastery_value_offline.py及5项快照测试：纯rb读源、清单/SQLite集合/dev+inode/size/mtime_ns/完整SHA256前后守卫，复制主库与WAL到quarantine（仅配对SHM不复制），仅中转允许SQLite恢复和backup。输出路径在任何mkdir/archive之前与源做双向重叠拒绝；业务导入前封锁出站connect/connect_ex/UDP及模型／训练子进程，只允许本次随机回环端口。原配置／op_results／提交内容仅保存指纹，不输出密钥。

子代理只读复核实测发现并修正三处工具遗漏：原输出路径检查过晚会先创建目录；普通-wal/-shm后缀文件误排除；幂等比较漏首次掌握度/HTTP后投影、标签知识点和修正表。新增反例测试后快照5/5通过，含提交只在WAL源身份mtime/哈希全不变、热journal三次重试、源链接与CLI拒绝前无输出、普通后缀材料保留。正式合成演练补42道真实反馈题，覆盖非零建议及实际30题，不把10题库请求30当大批次覆盖；加入完整旧候选接口及候选侧基础价值不重编号断言。

合成演练9组通过，17个推荐比较案例、原SQL提交逐列、全部非掌握度投影、准备前后配置语义/指纹、唯一升级审计、首次状态与两次force/再初始化/HTTP后幂等及最终链blob校验通过。证据offline-synthetic-complete/；最初脚本误用plan_batch关键字的失败保留。生产只读快照临时副本演练正在运行，尚未记通过。最终全量门禁与模拟下一步执行，真实模型／实体设备／生产服务变更不在本地验收中。

生产副本演练最终9组通过：只读稳定窗口一次成功复制1647文件／9个SQLite库；原始1152条提交逐SQL列保持，准备阶段无新增，候选为1153（唯一ledger-v7、changed_keys=[]重算审计）。18种推荐案例完整相同，count0/5/10/20/25/30均达到实际题量，建议1题；原非掌握度投影包括history每列/Pre_Recall、S/D/日期/击杀/锚点、标签知识点、修正及回执一致。两次强制重放、再初始化和临时HTTP后数据与链/blob仍一致。最低掌握度20题记录在offline-production-copy/lowest-mastery-20.json，不含新题／停用／归档；原题正文附件和配置语义保持，未把秘密配置明文写日志。

合成第一次大库演练发现周末已有历史使“默认容量30”仍估算为零建议；补实际历史周末30次反馈而非篡改控制器，最终17种案例包含建议29、占位后27、请求30实际30，9组全绿（offline-synthetic-final/）。前两次合成结果保留，仅最终结果作为覆盖强度依据。最终模拟13条约束通过；全量门禁仍运行中，尚未把未完成项记为通过。

最终只读复核再补工具缺表保护：projection_facts不再静默跳过缺失表，内存空schema反例测试通过；快照专项现6/6。两套既有演练结果均复核9张必比表齐全，该保护未改变已通过的比较结论。最终门禁unittest是在新增此一反例前完成1315项，随后模块6项全量补跑通过；不把未实际重跑的整套写成1316项。跨日继续执行至2026-12-02，本逻辑任务仍更新同一进行中日志，v2.18.0发布摘要日期按实际收口日记录。

为将“重启”与同进程initialize分开，离线工具再增加全新Python候选worker：原审计链、九表指纹、全部掌握度指纹和选题再次一致且新增0条。合成完整重跑现10/10（offline-synthetic-release/）；生产只使用已有临时candidate-vault补跑新进程验证，未重新读取生产源，检查追加到原checks.json与restart-check.json，现10/10。两个场景各自的随机回环HTTP端口保留在summary，进程均正常退出。

最终全量回归首轮新增三组待修复：草稿82项中“提取失败保留原图片块和框”1项失败，定位为后台2.5秒刷新请求迟到，取消了提取轮询并清空错误提示，原图片块/框实际上保留。限定drafts.js异步回包再次检查身份/busy/job/快照，自动刷新保留消息、显式重读仍清理；新增4项真实控制器时序回归，前三在修前均失败，修后相关Node31项通过。题库元数据checkbox焦点下Escape被普通输入判断拦截，导致uncheck超时及后续10项连带失败；修为菜单打开优先Esc关闭并返回按钮焦点，补真实浏览器显式焦点断言。即时练习测试仍期待已按规格删除的主页“专练”按钮，改为调用保留的跨页科目预设并继续核对真实队列/来源；主页低掌握跳转已由dashboard和综合E2E验证。未删除失败断言或放宽阈值，以上受影响项待串行复跑。

### v2.18.0本地交付（2026-12-02）

全部阶段完成。按git diff --name-status和各提交历史复核，四个垂直切片包括后端公式/重放/价值统计、所有页面口径、三页布局以及离线工具/版本/文档；最后两项局部修复为全量回归揭示的实际竞态和键盘缺陷，已补对应模块文档与可重复回归。主代理统一共享文件和Git，三个子代理按所有权实施并独立复核。主工作区git status五项规划改动与开工一致，没有合入、部署、生产重放、推送或外部消息。

最终79组初轮76通过／3失败，复跑后最新79/79通过；原始final-gates/results.json与final-rerun/results.json均保留，聚合为results-latest.json。复验草稿82/82、图片块59/59、即时练习27项、题库113项、审核刷新及UI纪律通过；全量Node补新4项时序用例后660/660。完整后端1315项、Pytest导出7、组件浏览器38、打印7／A4打印10、两服务64／21、网关浏览器6、升级兼容均通过；新增缺表反例后离线快照6项补跑通过，未把未重跑的后端整套写成1316。综合full默认进入、四宽度两主题256项再次通过，13条模拟约束全过，184文档零问题零提醒、diff --check通过。

最终通用视觉48场景：38有差异、10一致。原28项布局／数据／历史副本审计差异仍按阶段3逐类解释；新增10项为即时／反馈／录入／报告／设置的浅深桌面图，仅(x48–54,y871–880)侧栏版本数字，Pillow逐像素区域已保存version-only-regions.json。最终真实业务截图在final-gates/e2e-mastery_value/after；同夹具完整改前／后在stage3-ui-final/before及after，测量值与阶段3一致，脚本错误0、无横向溢出，画廊等高差0。图片材料已验证真实SVG加载，未拿缺图降级当验收。

离线合成10/10、生产只读临时副本10/10（追加全新进程重启，无再次读取源）；原1152→1153唯一v7审计、18种选题案例与9张业务表一致。最低掌握度20题及最近作答/价值池/基础顺位在offline-production-copy/lowest-mastery-20.json。所有副本端口随机且进程已退出；生产源只rb读取，初始化／SQLite恢复／重放／HTTP仅发生临时克隆。

未执行验证：实体iOS/Android的输入缩放、软键盘、地址栏、安全区与真实触摸体验（无设备）；真实模型／付费外网／冻结检测数据验收（未提供外部材料，本次不改模型）。这些不是本地功能阻断。没有执行用户明确排除的合入、部署、systemd/Nginx、生产写重放或推送。既有新题配额跨10取整、错因布局历史偶发采样记录保留在optimization，本轮不改变算法或抹去失败事实。下一步仅为经用户单独授权后的合入main与生产部署。
