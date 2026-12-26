# 2026-12-26 数据复盘改版 v3.7.0

> **任务**
> - 标识：data-review-overview
> - 状态：已交付

## 背景

用户原话：「对OMRS的数据复盘页面进行优化」「看看怎样获得更好的表现形式」。看过真实数据预览后授权：「开始,最后上线生产」「把没有提交的补一下,合并main,推送GitHub」。执行者 Claude Code，完整模式，独立任务，基线 `1aad6c1`，分支 `claude/data-review-v370`。

## 行为变化

- 四个分区并为总览、分析、题目三个。题目统一按已击杀、练过未掌握、没练过三态计数。
- 逾期题算进到期图的「今天」。旧图不含逾期，与预警文字互相矛盾。
- 接口的周数据只列有练习的周，页面补齐连续 12 个自然周，停练的周显示为零。
- 顽固题、屡练不熟与状态明细合成一张清单，默认「反复答错」。整行可点，取消「查看」按钮。
- 从页面撤下：平均掌握度、总体正确率、总复习次数、当前连续天数、练习覆盖率、预警文字、雷达图、气泡图、掌握度分布、每日趋势，题目表的价值、累计击杀、复核档位三列，休眠中与待攻克筛选，标记平均分。导出报告与接口未改。
- 新增图表 token `--chart-mastered`、`--chart-weak`、`--chart-idle`、`--chart-soft`，取代 `--chart-load-due`、`--chart-load-cap`。原绿、黄状态色在红色弱模拟下色差不足。

## 影响文件

- `assets/app/features/data/`：重写 `state.js`、`progress.js`、`charts.js`、`view.js`、`questions-view.js`、`data.css`，调整 `index.js`；`assets/app/styles/tokens.css` 换图表色。
- `tests/app/analytics.test.mjs`、`tests/app/data-progress.test.mjs`、`tests/e2e/data.py` 按新页面重写；`tests/check_contrast.py`、`tests/test_ui_gates.py` 登记新颜色。
- `AI/frontend/records.md`、`architecture.md`、`design-system.md`、`AI/features.md`、`README.md`、`AI/changelog.md` 与版本号。后端未改。

## 已执行验证

- `node --test tests/app/*.test.mjs` 538 项、后端全量 `unittest discover`、组件浏览器单测 38 项全部通过。首轮 `tests.test_ui_gates` 有 1 项报错：自测用的假 token 表缺新颜色，补齐后通过。
- `tests/e2e/data.py` 58 项通过，含桌面、平板、390 与 320px 的浅深审计；`tests/e2e/dashboard.py` 40 项、`shell_router.py` 51 项、`history.py` 29 项通过。
- `check_ui.py` 零违规，`check_contrast.py` 70 组达标。
- `tests/visual/run.py --ref main`：数据复盘四组差异 32%–49%，来自本次改版；仪表盘与历史的桌面图差异 0.002%，为侧栏版本号。页面脚本错误为零。
- 用真实题库的只读副本在隔离实例渲染三个分区，三态、到期与逾期数字和接口一致；副本用后删除。

## 未执行验证

Safari、Firefox 与实体手机未测。生产登录后的页面需要 PIN 会话，未操作。
