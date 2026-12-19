# 2026-12-19 问题图谱可拖拽动效与作答重要度算法

> **任务**
> - 标识：problem-graph-2
> - 状态：已交付

## 背景

用户在 v3.2.0（`e1536f4`，本地提交未部署）之后追加：「图谱最好那种可拖拽,很有动态感的」「重要程度参考答题情况吧」「你设计一个算法」。属于计划 `AI/plans/problem-graph/`，前一份日志 `2026-12-19_problem-graph.md` 已交付，故新建本日志。执行者 Claude Code，完整模式，基线 `HEAD`（`e1536f4`），开工时工作区干净。v3.2.0 尚未发布，版本号不变，改动并入 changelog 的 v3.2.0 条目。未提交、未部署、未推送、未重启生产。

算法设计取舍：

- 只用已有投影：`history_projection`（有效作答，撤销由完整重放排除）、`mastery_projection.wrong_streak`、`question_projection` 击杀标签；高分与顽固阈值取活动配置，不新增设置项、不改 schema。
- 三项加权：平滑错误率（Beta(1,3) 先验，少量作答不至于一错就满分）、近期错误量（饱和函数，连续答错快速升档）、未击杀占比（只占两成，避免「题多」压过「错得多」）；时间衰减半衰期 14 天，窗口 90 天。顽固题保底 60 分。
- 例子：新建未作答 30 分（一般）；一道题昨天答错约 55 分（关注）；一周内答错三次约 75 分（重要）；2 题高分击杀、1 题未作答约 15 分（一般）。

动效设计取舍与实测：

- 先试「拖拽时全图续跑力学」，Node 实测静态布局并非严格平衡，续跑后 150 问题图中位漂移 9、最大 114 单位，500 问题图最大 244。末尾追加 30／80 步收敛几乎无改善且耗时翻倍，已放弃。
- 改为「焦点局部」：被拖节点与其直接关联节点全速，其余按距离高斯衰减（REACH 220）。500 问题图拖动时非邻居中位位移 0.1、p90 约 6。
- 起初松手后节点被弹簧与向心力拉回大半（E2E 实测拖 146px 只留下 43），改为松手后钉在放下处（常见的 sticky drag）；同节点集合的数据刷新沿用位置与钉住状态。
- 打开或节点集合变化时用补间「绽放」而非物理，结束时精确落回确定性布局，截图与 E2E 稳定。

## 行为变化

- `progress` 新增 `score`（0–100，疑似解决、已解决、搁置为 null）；`importance` 改由分数分档：≥60 high、≥35 medium，其余 low。`wrong_30d` 照常返回但不参与评分。无关联题的问题由原 low 保持 low（10 分）。
- 详情进度徽标附「关注 · 53分」，悬停说明口径；图谱问题节点的读屏标签带同样文字。列表不显示分数。
- 图谱：打开时节点从中心向外弹开；按住节点拖动，关联题弹性跟随、附近节点被挤开、远处不动，松手后节点留在放下处并可再拖；按住空白平移；被拖节点放大，悬停节点轻微放大；svg 带 `data-sim=running|idle`。系统「减少动效」时不弹开，拖动只移动被拖节点。

## 影响文件

- 后端：`omrs/problem_progress.py`（作答加权算法、`question_states` 增加 error/weight/leech、`summarize` 增加 score）。
- 前端：`assets/app/features/problems/graph-layout.js`（拆出 step/relax/boundsOf，新增 simulation/focus/advance/bloomStart/bloomAt）、`graph-motion.js`（新增，逐帧动效与拖拽状态）、`graph-control.js`（节点拖拽与背景平移分派，返回 sync/dispose）、`graph-view.js`（坐标取实时位置、读屏带分数）、`index.js`（重绘后 sync）、`view-detail.js`（详情徽标带分数）、`graph.css`（拖拽与悬停样式）、`assets/app/domain/problems.js`（`importanceText`）。
- 测试：`tests/test_problem_progress.py`（9 项，原 7 项按新口径改写并新增权重与算法例子）、`tests/app/problems-graph.test.mjs`（9 项，新增分数文案、局部模拟与冷却、绽放落位）、`tests/e2e/problems_graph.py`（46 项，新增分数、拖拽、连线跟随、刷新保留位置、减少动效）。
- 文档：`AI/problems.md`、`AI/frontend/problems.md`、`AI/frontend/architecture.md`、`AI/data.md`、`AI/api.md`、`AI/changelog.md`、`README.md`、计划 `plan.md`（U10、U11，§3.3、§3.5、§3.7）与 `progress.md`、`AI/plans/README.md`。

## 已执行验证

- `python3 -m unittest tests.test_problem_progress tests.test_mcp_problems tests.test_problems`：9 + 22 项通过。
- Python 全量（root 解释器，带 Playwright，去掉 `OMRS_SYSTEMD_SERVICE`）：1217 项全部通过（190 秒，exit 0）。
- `node --test tests/app/*.test.mjs`：645 项通过（基线 642，新增 3 项）；`python3 tests/app/run_browser.py`：38 项通过。
- `check_ui.py` 0 处问题；`check_contrast.py` 74 组全部达标。
- 浏览器 E2E（临时 Vault、随机端口）：`problems_graph.py` 46/46（含真实 `/api/feedback` 答错后升为「关注 · N分」、拖动节点模拟运行、松手钉在放下处且偏差 <2 单位、独占关联题跟随、连线端点同步、拖动不开详情不平移、刷新数据保留拖拽位置、减少动效时不绽放且只动被拖节点）；`problems_workspace.py` 53 项、`problems.py` 32 项、`problems_http.py` 通过。截图 `/tmp/prb-graph2-shots`（本机临时）。
- `tests/visual/run.py --ref HEAD --pages problems`：4 张中 2 张有差异（浅深桌面各 0.008%），区域 (1149,436)–(1157,672)，即列表「击杀进度」色点：夹具中两条「击杀 1/3」且近 30 天答错 2 次的问题由橙（旧规则答错 <3）变红（新算法 62 分），属预期；手机截图无差异。
- `python3 tests/check_docs.py --diff HEAD`：exit 0（先按提示补 `AI/data.md`、`AI/frontend/architecture.md`，并运行 `--write-log-index`）。
- 力学实测（Node）：150 问题／400 题每帧约 1.5ms，500／2000 约 8.5ms；初始布局 500／2000 约 0.9 秒（与改动前相同）。

## 未执行验证

- 未在触屏真机上实测拖节点与平移的手感，只在 Chromium 桌面与 390px 视口下验证。
- 未用生产数据看分数分布是否合适：用户要求先不部署，也未读取真实 `错题/`。
- 未提交：本轮用户未要求提交。
