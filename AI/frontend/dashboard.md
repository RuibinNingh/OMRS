# 前端：仪表盘与目录页

> **速查**
> - 职责：仪表盘（今天、行动推荐、概览、活动日期、薄弱分类、未来负荷、最近成果）与目录树页
> - 入口：`assets/app/features/dashboard/`（`index.js` 控制器、`state.js` 派生、`view.js` / `insights-view.js`、`details.js` 只读抽屉）；`assets/app/features/catalog/`
> - 不变量：统计快照归 `domain/data.js`，计划归 `domain/sessions.js`；仪表盘只读历史摘要与按需推荐，不创建计划或反馈；页面之间不互相 import
> - 必跑测试：`tests/test_dashboard_stats.py`、`tests/app/dashboard.test.mjs`、`tests/e2e/dashboard.py`；目录见 `tests/app/catalog.test.mjs`、`tests/e2e/catalog.py`、`tests/test_catalog_tree.py`
> - 相关：`AI/frontend.md`（索引）、`AI/frontend/architecture.md`（数据所有权、过渡桥）

## 仪表盘（`features/dashboard/`，v1.25.0 起）

首页从今天的动作延伸到进展与薄弱项，自上而下是：今天 → 行动推荐 → 概览 → 近 30 天活动 / 薄弱分类 → 未来 7 天负荷 / 最近成果与动态。两栏空间不足时自动单栏。详细分布图仍在「数据复盘」页（`features/data/`，见 `AI/frontend/records.md`）。

- **数据**：统计快照读 `store.data`（`domain/data.js` 发布）；Session 列表经 `domain/sessions.js`。`store.data` 变化、bus 的 `sessions` 都重绘；挂载时已有统计快照则立即读取最近动态，否则等首份统计到达后读取一次。后续数据刷新或收到 `history:changed` 后重拉最近动态；bus 的 `ledger:tz`（设置里改 Ledger 时区，由 `features/settings/appearance.js` 发）只重新投影时间。
- **渲染**：`morph(root, view(env))`，每块带 `data-key`；根节点 `.dsh[data-dash-ready]` 是 E2E 的就绪标记。模板不写 `style=`：热力格用 `data-level`，进度与科目条用原生 `<progress>`（`ui/progress`）。
- **字号**只用六档：display 40（今天的数字，全站唯一）、xl 20（概览与指标数字）、lg 16（卡片标题）、md 14（正文）、sm 13（按钮、说明）、xs 12（元信息、标签）。可点目标桌面 ≥28、手机 ≥40。

| 块 | 数据 | 说明 |
|---|---|---|
| 今天 `.dsh-today` | `review_alert.plan`、Session 列表 | 大数字为后端新增建议量N，真实完成数X与有界进度保留；五类非零分项可点开推荐清单，不伪造分项完成数。X>N显示超出数，N=0说明无需新增计划。有活动计划且 `progress.pending>0` 时优先继续该计划反馈，否则进入今日推荐。 |
| 行动推荐 `.dsh-plan` | 同上 | 仅顽固题、低掌握、练习量不足；无项不渲染。手机按钮位于行尾。 |
| 概览 `.dsh-kpis` | 快照六项指标与 `items` | 六格保留；总题数附近7天在用题录入数，平均掌握度附已练样本数，击杀率与停用说明保留。录入日期复用 `domain/entry-date.js`，窗口含今天并排除未来。末尾「重新扫描」仍为外壳动作；窄屏3列、手机2列。 |
| 近 30 天活动 | `recent_activity`、`daily_activity` | 30个原生日期按钮，末格为今天，0–4级按峰值着色；总复习、活跃天数及近7天对前7天的变化，前期为0时显示“—”。选择日期显示有效次数、对错、当前科目摘要；有题时打开最多5道真实题目清单，再进入共享题目弹窗。 |
| 薄弱分类 | `items` | 科目按真实均值升序取最多6项，每科已练样本至少5；切换科目后以相同规则显示最多3个薄弱分类，分类至少5个已练样本。显示样本、低掌握数和均值；有低掌握题时按科目加分类严格筛选，无低掌握时查看该分类。科目总览入口保留。 |
| 未来 7 天负荷 | `forecast.days` | 取业务明天起7日，旧题到期数与预计练习量使用同轴并列SVG柱。点日期显示独立数值，预测容量展示最多1位小数，绘图仍保留原值；默认选择首个旧题超过容量日，否则第一日。预计量不是实际完成量。 |
| 最近成果与动态 | `/api/history?view=summary&limit=40` | 共用历史标题、撤销判定与时区，按seq倒序最多4条。展开显示未撤销反馈的提交时对错与题面摘要，缺失历史明确说明，不以当前题面补历史。刷新保留展开状态；超过300ms才出骨架，失败可重试，完整时间线跳历史页。 |

`details.js` 的新增建议抽屉按需请求 `/api/recommend?due_count=0&prof_count=0`，读取 `today.items` 的真实 `kind`，仅在展示时合并两种新题。失败在原抽屉内重试；关闭、跳页或卸载后迟到响应失效。日期清单使用统计快照的稳定题目身份，清楚标记查看的是当前题面。抽屉、题目弹窗、键盘、Esc与焦点还原复用共享组件。

`tests/e2e/web_cache.py` 核对首屏只请求一次历史及刷新时的重验证。`tests/e2e/dashboard.py` 的推荐下钻场景在临时题库写入上周日的练习，使周末也有可供估算的样本。

### 跳转

行动推荐与「今天」的按钮是跳转描述（不是闭包），`index.js` 统一执行：

| `go` | 做什么 |
|---|---|
| `questions` | 切到题库后发 bus `questions:preset`（预设键沿用旧元素 id，如 `{'q-filter-due': 'overdue'}`），题库页先清空全部条件再套用 |
| `instant` | 切到即时练习后发 `instant:load`（预设如 `{'inst-subject': '数学'}`） |
| `review` | 切到复习调度后发 `schedule:view`（打开「安排复习」） |
| `feedback` | 切到反馈录入；带 Session 时再发 `feedback:session` 选中它 |
| `page` | 切到某页（录入题目、数据复盘、历史记录） |

## 行动推荐规则（`plan.js` 的 `buildPlan()`）

行动推荐和今日卡读取服务端调度状态；练习活动通过 `core/date.js` 按上海业务日期对齐。

纯函数输入 `{ items, data, sessions, dueDays, today }`，输出 `{ key, level, icon, metric, title, detail, actions }`，按级别排序。普通与击杀题均以在用及实际指标判断，不把新题当零掌握。仅保留以下规则，无项时隐藏整块：

| key | 条件 | 动作 |
|---|---|---|
| `leech` | 在用顽固题 | 查看数据复盘中的整理清单 |
| `low_mastery` | 在用已练掌握度严格小于0.4 | 跳题库严格低掌握筛选 |
| `capacity_short` | 后端提供练习量不足提示 | 查看调度解释 |

低掌握KPI使用真实按钮，支持Enter／Space；跳转清除冲突的状态、日期、掌握度范围，保留列、密度、视图偏好。薄弱科目入口另设置科目。今天卡`data-today-completion`与`data-today-progress`用于真实42／10和零题量浏览器验收。

## 目录页（`features/catalog/`，v1.25.6 起）

Tab「目录」挂载到 `#cat-app`。`index.js` 管理请求和页面生命周期，`state.js` 纯函数构建后备树、统计和搜索匹配，`view.js` 渲染，`catalog.css` 提供响应式样式。后端仍由 `omrs/catalog.py` 提供只读 `GET /api/tree`。

### 数据和失败处理

- **磁盘结构**来自 `/api/tree`，页面内强制「重新读取」；非强制进入可复用上次快照。首次请求超过 300ms 才显示骨架。刷新失败时保留旧树并显示原因；首次失败则由 `fallbackTree(items)` 按题目路径构建后备树，只含题目文件，状态栏说明来源。
- **学习状态**来自 `store.data.items`，`folderStats()` 按路径前缀叠加题数、已击杀数、到期数、顽固题数和已练掌握度。统计快照变化时重算这些值，不重新扫盘；后备树同时按新题目列表重建。
- **扫描联动**：工具栏的「重新扫描」仍是外壳统一的 `app.scan`；扫描成功后外壳发 `catalog:refresh`，本页重新读取磁盘树。失败时保留原树。页面卸载后取消订阅，迟到的请求结果不再渲染。

### 浏览与操作

- `each()` 以路径为 key 渲染嵌套目录。首次进入默认展开根目录与一级目录；切页后保留展开集合。「全部展开 / 全部折叠」批量更新路径集合。搜索命中目录、文件或后代时临时展开匹配分支，不改动原集合，清空后恢复原状态。
- 「显示图片等其他文件」勾选后显示 `/api/tree` 的非题目文件；默认只显示题目文件。题目行有到期标记、掌握度条与百分比，非题目文件显示大小。目录行有题数、待复习、顽固题和平均掌握度。
- 已入库题目行经 `domain/question` 打开题目弹窗；每个目录的复制按钮复制相对路径，浏览器拒绝剪贴板时在页首显示可手动复制的路径。
- `#catalog-stat` 用四张统一统计卡显示文件夹、题目文件、全部文件和占用；`#catalog-status` 说明降级、孤立文件、层级截断、搜索或复制结果。空目录与无搜索结果都有说明和下一步操作。
- 窄屏下统计卡两列、控件高度至少 40px，文件名截断，题目到期标记和数值分行；无行内事件或样式。对应 Node 测试在 `tests/app/catalog.test.mjs`，主路径和四种视觉审计在 `tests/e2e/catalog.py`。

首页「未录反馈」与待录行动只统计活动计划中 `progress.pending` 的题目。全部停用或已处理但仍待结单的计划可在复习调度「待完成」找到。

## 掌握度与价值口径

仪表盘平均掌握度和薄弱科目读取真实作答掌握度，新题不纳入均值，空样本显示“—”。薄弱科目以在用已练样本数至少5为门槛，原值均值升序、同值按科目名，阈值按原值40%／80%。目录按路径前缀汇总同一快照的已练样本、低掌握数与新题数，文件摘要展示真实掌握度和价值。
