# 2026-12-19 问题击杀进度与图谱视图（v3.2.0）

> **任务**
> - 标识：problem-graph
> - 状态：已交付

## 背景

用户原话：「直接执行,先不部署生产」。执行计划 `AI/plans/problem-graph/plan.md`（规划日志 `2026-12-19_problem-graph-plan.md`）。执行者 Claude Code，完整模式，基线 `bfd752e`（计划文档提交，代码同 v3.1.2 `7ee46c0`），工作区开工时干净。未部署、未推送、未重启生产。

阶段 0 复核（读代码）：`history_projection` 只含有效反馈，`review.retract/restore/replace`、`session.retract/restore` 属于 `projection_runtime._FULL_TYPES`，会触发完整重放并重建该表；`review_date` 取反馈的业务日期。击杀以 `question_projection.current_tag` 经 `scheduling.is_killed_state` 判断。口径与计划一致，无需停下。

与计划的偏差：

- 阶段 1 设计稿停点取消：用户要求「直接执行」，改为实现后用真实页面截图交付；已在 `plan.md` 与 `progress.md` 登记。
- 列表没有新增一列，而是把原「关联题目」列换成「击杀进度」，保持表格列数不变；关联题总数仍在排序和窄屏摘要中可见。
- 切换视图不关闭已打开的详情，因此不触发未保存确认（计划 §6 写的是走 `guard()`，实际无需离开）。
- 图谱模式隐藏回收站标签，从回收站切入时回到全部问题；图谱接口的 `available` 表示「计入进度」，停用题在图中为虚线且不可点。
- 提交粒度：计划写三个提交，实际合为一个功能发布提交，所有门禁在最终状态全量运行。

## 行为变化

- 问题列表「击杀进度」列、窄屏行摘要和详情显示「击杀 2/3」；关联题全部击杀显示绿色「疑似解决 · 3/3」；无关联题为「未关联题目」，关联题都不可用为「题目均不可用」。详情关联题标「已击杀」。均为只读显示，不改问题状态。
- 页头新增「列表｜图谱」切换，地址 `#/problems?view=graph`。图谱中问题为大圆、关联题为小点，只有问题—题目边；颜色：已解决／搁置灰，疑似解决绿，其余按重要程度红／橙／黄；图例可按颜色隐藏；可拖动、滚轮或按钮缩放，悬停／聚焦高亮相邻节点；点问题开详情，点题目开题目弹窗。
- 新接口 `GET /api/problems/graph`；`/api/problems`、`/api/problem` 及 MCP `search_problems`、`get_problem` 返回 `progress`，`get` 的关联题带 `killed`。MCP 工具签名、权限与审核不变。
- 版本升到 v3.2.0。

## 影响文件

- 后端：`omrs/problem_progress.py`（新增，读时派生进度与重要程度）；`omrs/problems.py`（search／get 附进度，新增 graph）；`omrs/http/problems.py`、`omrs/http/registry.py`（图谱路由）；`omrs/version.py`。
- 前端：`assets/app/features/problems/graph-layout.js`、`graph-view.js`、`graph-control.js`、`graph.css`（新增）；`index.js`、`store.js`、`view.js`、`view-detail.js`；`assets/app/domain/problems.js`（颜色档位与进度文案）；`assets/app/ui/icon.js`（`graph` 图标）；`assets/app/styles/tokens.css`（`--prb-*`）、`styles/index.css`；`omrs_dashboard.html`（版本号）。
- 测试：`tests/test_problem_progress.py`、`tests/app/problems-graph.test.mjs`、`tests/e2e/problems_graph.py`（新增）；`tests/test_mcp_problems.py`（回读进度）；`tests/check_contrast.py`（图谱四色 3:1）；`tests/test_ui_gates.py`（对比度夹具补 `--prb-*`）。
- 文档：`AI/problems.md`、`AI/data.md`、`AI/api.md`、`AI/routes.md`（生成）、`AI/mcp-tools.md`、`AI/frontend/problems.md`、`AI/frontend/design-system.md`、`AI/frontend/components.md`、`AI/frontend/architecture.md`、`AI/changelog.md`、`AI/README.md`、`README.md`、`AGENTS.md`（映射表登记新模块）、`AI/environment.md`（root 解释器运行 E2E 的实测说明）；计划 `AI/plans/problem-graph/plan.md`、`progress.md`、`AI/plans/README.md`；`AI/logs/log.md`（生成）。

## 已执行验证

- `python3 -m unittest tests.test_problem_progress tests.test_problems tests.test_mcp_problems tests.test_reflection_markdown tests.test_schedule_banner`：44 项通过（新增进度 7 项）。
- Python 全量（root 解释器，带 Playwright）：首轮 1215 项 1 错误，为 `test_ui_gates` 合成对比度夹具缺新增 token；补夹具后该模块 12 项通过；全量复跑 1215 项全部通过（188 秒，exit 0）。
- `node --test tests/app/*.test.mjs`：642 项通过（基线 636，新增图谱 6 项）；`python3 tests/app/run_browser.py`：38 项通过。
- `check_ui.py` 0 处问题；`check_contrast.py` 74 组（37×2）全部达标。
- 浏览器 E2E（临时 Vault、随机端口、去掉 `OMRS_SYSTEMD_SERVICE`）：`problems_graph.py` 37/37（最终代码复跑一次；含经真实 `/api/feedback` 击杀变绿、答错后绿色消失且问题 revision 与事件数不变、图例过滤、节点开详情与题目弹窗、键盘回车、拖动不误点、刷新保留视图、浅深 × 390／1024／1440 无横向溢出与小目标）；原 `problems_workspace.py` 53 项、`problems.py` 32 项、`problems_http.py` 通过。
- `tests/visual/run.py --ref HEAD` 含问题页共 14 页 × 浅深 × 桌面手机：28/56 有差异。逐像素核对：问题页之外的差异全部只在 (41,871)–(61,880)，即侧栏版本号；问题页差异为页头切换控件与「击杀进度」列，属预期。截图目录 `/tmp/prb-visual`、`/tmp/prb-graph-shots`（本机临时，不入库）。
- 布局性能：500 问题、2000 题约 0.8 秒（单次，结果缓存）；150 问题约 0.16 秒。

## 未执行验证

- 未部署生产、未用生产数据验收：用户要求先不部署。
- 未在 Android 真机或触屏设备上实测拖动与缩放；只在 Chromium 390px 视口下验证。
- 计划写明的三次分提交未执行，门禁只在合并后的最终状态运行。
