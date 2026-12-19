# 问题击杀进度与图谱视图（执行说明）

> 执行者：Codex · 完整模式（默认；用户另行指定时以用户为准）
> 规划者：Claude Code · 完整模式，2026-12-19，基线 `7ee46c0`（v3.1.2）
> 规模：一批可执行完，本文件即执行说明，不另写 `exec-*.md`

## 1. 任务目标

问题获得一个由关联题目击杀情况自动算出的「进度」；问题工作台可在列表与图谱之间切换，图谱中问题节点按重要程度着色，关联题全部击杀的问题显示为绿色「疑似解决」。状态仍只能由人（网页）或 AI（MCP／助手，经审核）改。

用户原话（2026-12-19，逐条保留）：

| # | 原话 | 类别 |
|---|---|---|
| U1 | 「当我打开问题工作台，我可以切换图谱视图，上面的问题会成一个个节点的列出，然后再关联上问题，变成网状的图」 | 明确要求 |
| U2 | 「问题目前只能用户手动创建或者AI创建,以及MCP」 | 隐含前提：创建入口不变 |
| U3 | 「创建后问题会有一个进度,这个进度和题目情况相关」「进度的话,按击杀吧」 | 明确要求 |
| U4 | 「图谱中他们的颜色显示重要程度」；对规划者提议「按近 30 天关联题做错的次数和关联题数量，分为红、橙、黄三档」答「可以」 | 明确要求 |
| U5 | 「如果问题被判定为疑似解决,那么就用绿色标记」「相关题目全部击杀,先这么来」 | 明确要求 |
| U6 | 对「已解决、搁置的问题在图里显示成淡灰」答「可以,也可以在图谱过滤」 | 明确要求 |
| U7 | 「问题,然后每个问题会和关联题目连线,问题关联并不直接连线」 | 明确要求 |
| U8 | 「我会通过外部mcp让ai出题,我做完后再让ai通过mcp操控问题状态」「新出的题在omrs外部,先不管」 | 隐含前提：本次不改 MCP 写工具，不做出题 |
| U9 | 「就先做这么简单的」 | 范围约束 |
| U10 | 「图谱最好那种可拖拽,很有动态感的」（2026-12-19 追加） | 明确要求 |
| U11 | 「重要程度参考答题情况吧」「你设计一个算法」（2026-12-19 追加） | 明确要求，覆盖 U4 中的旧阈值口径 |

## 2. 当前背景与约束

**规范来源**：`AGENTS.md`；`AI/problems.md`（领域、HTTP、审核边界）；`AI/frontend/problems.md`（工作台布局与交互）；`AI/algorithm.md` §3（击杀定义）；`AI/data.md` §3、§4.1（`history_projection`、`mastery_projection`）；`AI/frontend/design-system.md`（token、门禁）。

**事实（规划者实测读代码，2026-12-19）**：

- 问题与题目关联存在 `错题/.omrs/problems.db` 的 `links(problem_id, question_id, uid)`；`problems.get` 逐条用 `resolve_question` 解析，返回 `questions[{question_id, uid, available}]`；`problems.search` 只附 `question_count`（`omrs/problems.py`）。
- 击杀判断：`omrs/scheduling.py` 的 `is_killed_state(mastery, tag)`，依据当前标签 `#状态/已击杀`。`omrs/data_repository.py` 的 `mastery_rows(vault, include_archived, question_ids)` 一次返回多题的 `Current_Tag`、`Suspended` 等字段，题目归档状态在 `question_projection.archived`。
- 作答记录：`ledger.db` 的 `history_projection`（`question_id`、`is_correct`、`review_date`、`date`），只含重放后的有效反馈（推断自 `AI/ledger.md` 修正说明，阶段 0 复核）。
- MCP `search_problems`、`get_problem` 直接返回 `problems.search`／`problems.get` 的结果（`omrs/mcp/problems.py`），因此在问题域补字段即可让外部 AI 看到进度，不需新增 MCP 工具。
- `assets/vendor/` 里没有图形或力导向布局库；前端是原生 ES Module（`assets/app/features/problems/` 下 `index.js`、`store.js`、`view.js`、`view-detail.js`、`problems.css`）。
- 现有 token 有 `--danger`、`--warning`、`--success` 三组，没有橙色，也没有图谱 token（`assets/app/styles/tokens.css`）。
- 当前版本 `v3.1.2`（`omrs/version.py`）。

**硬约束**：

- 问题领域不变量不动：不改变熟练度、Attempts、EF、到期或 Session；普通读不建库；不自动改问题状态（`AI/problems.md`「不推导任何学习成绩」、`AI/frontend/problems.md`「不自动解决问题」）。「疑似解决」只是读时算出的显示标记。
- `problems.db` schema 不变，不新增持久化字段。
- 不引入新的第三方依赖；布局自写。
- 测试实例一律用临时 Vault 和随机高端口，去掉 `OMRS_SYSTEMD_SERVICE`；不连生产、不部署、不推送。

## 3. 最终预期行为

### 3.1 进度（U3）

对每个未删除问题：

- **计入题**：关联题中当前可用的题，即未归档且未停用（`Suspended` 为假）。不可用的关联题不计入分母，也不计入分子。
- **进度** = 计入题中已击杀题数 / 计入题数，记为 `killed / total`。
- `total = 0`（无关联题或全部不可用）时进度为「无」，前端显示「未关联题目」，不显示 0%。

### 3.2 疑似解决（U5）

`total ≥ 1` 且 `killed == total` 时为疑似解决，与问题当前五状态无关。它是读时派生值：某题被降级后下一次读取自动取消，不写任何事件。

### 3.3 重要程度（U4、U11）

只对「非疑似解决、状态不是已解决或搁置」的问题计算 0–100 分（2026-12-19 按 U11 改为参考作答情况，原「近 30 天答错次数＋未击杀题数」阈值规则作废）：

- 作答：计入题近 90 天（上海业务日，含今天）的有效作答，每次权重 `w = 0.5^(距今天数/14)`。答错记 1 次错；答对但低于 `high_score_threshold`（磨合中）记 0.4；高分答对记 0。
- `E = Σw·错`，`N = Σw`；平滑错误率 `(E+1)/(N+4)`；近期错误量 `1−e^(−E/1.5)`；未击杀占比 `(total−killed)/total`（无计入题为 0）。
- `score = round(100 × (0.4×错误率 + 0.4×错误量 + 0.2×未击杀占比))`；有未击杀计入题 `wrong_streak ≥ leech_fail_threshold` 时至少 60。
- 高（红）`≥ 60`，中（橙）`≥ 35`，低（黄）其余。权重与分档为模块常量，不做设置项；高分、顽固阈值随活动配置。
- `wrong_30d` 保留返回，不参与评分。

**决定**：未作答的新问题落在「一般」（30 分），重要程度主要由近期作答推动；未击杀占比只占两成，避免「题多」压过「错得多」。

### 3.4 节点颜色（U4–U6）

问题节点颜色按以下优先级取第一个命中项：

1. 状态为已解决或搁置 → 淡灰
2. 疑似解决 → 绿
3. 重要程度 → 红／橙／黄

题目节点：小圆点，已击杀为绿色实心，未击杀为中性色空心，不可用（归档或停用）为虚线描边。回收站中的问题不进入图谱。

### 3.5 图谱视图（U1、U6、U7）

- 问题工作台页头加「列表｜图谱」切换（同一分段控件），图谱状态写入地址，如 `#/problems?view=graph`，刷新后保留。列表仍为默认。
- 节点：问题（大圆，标题截断显示）和题目（小圆点，悬停或聚焦显示 UID）。边只有「问题—题目」，问题之间不连线；多个问题共享的题自然成为桥。
- 交互：
  - 拖动画布平移，滚轮或按钮缩放；手机用单指拖动加 ＋／− 按钮，不要求双指缩放。
  - 悬停或聚焦节点时高亮它和相邻节点，其余变淡。
  - 点问题节点打开现有详情（宽屏右侧、窄屏分层，复用 `model.open`）。
  - 点题目节点打开现有题目弹窗（`viewQ`）。
- 过滤：
  - 现有搜索框与状态导航在图谱模式下同样生效，含义与列表一致，不另做一套筛选控件。
  - 图例的五个颜色项（红、橙、黄、绿、灰）可点击切换显示或隐藏，图例即过滤器（U6）。
  - 节点被过滤后，只剩被隐藏问题关联的题目节点一并隐藏。
- 布局：自写力导向，按问题 id 做确定性初始位置（同一数据两次打开位置一致），固定迭代次数得到静止位置。
- 动效（U10，2026-12-19 追加）：新图谱由中心弹开后落回静止位置；按住节点拖动，关联节点弹性跟随、附近节点被挤开、远处不动，松手后节点留在放下处；按住空白平移。减少动效时不弹开，拖动只移动被拖节点。
- 空数据：沿用现有空列表样式；筛选后为空显示「没有符合条件的问题」。

### 3.6 列表与详情（U3）

- 列表行增加一个「进度」单元：显示 `击杀 3/5`；疑似解决时前面加绿色圆点，并带可读文本「疑似解决」（供屏幕阅读器）。不新增排序项。
- 详情在状态旁显示同样的进度；关联题条目标出「已击杀」。

### 3.7 MCP 与助手（U8）

`problems.search` 每项、`problems.get` 都增加：

```json
"progress": {"killed": 3, "total": 5, "suspected_resolved": false, "wrong_30d": 2, "score": 48, "importance": "medium"}
```

- `total = 0` 且无作答时 `score` 为 10、`importance` 为 `"low"`，`suspected_resolved` 为 `false`。
- `score`、`importance` 只在第 3.3 节规定的范围内有意义；已解决、搁置或疑似解决的问题返回 `null`。
- `get` 的 `questions[]` 每项增加 `killed: bool`。
- MCP 工具参数、权限、审核流程都不变。外部 AI 通过 `get_problem` 读进度，用已有的 `update_problem` 提交状态修改，仍由网页审核批准。

### 3.8 必须保持不变

- 问题的创建、编辑、关联、错因、回收站、批量状态与审核流程。
- 列表分页、排序、计数口径与性能（每页最多 100）。
- 任何读接口不写 `problems.db` 或 Ledger。

## 4. 实施计划

**阶段 0：复核事实（不改代码）**

逐条复核第 2 节的事实，特别是 `history_projection` 是否已排除被撤销的反馈、`review_date` 是否总是上海业务日。结论写进任务日志。若不一致，以代码为准。只有当它导致 §3 的口径做不到时才停下。

**阶段 1：静态设计稿 → 停下等用户确认**（2026-12-19 计划变更：用户「直接执行,先不部署生产」，取消此停点，改为实现后用真实页面截图交付）

- 用户偏好先看图再写代码，不接受繁杂界面。
- 做一个静态 HTML 原型，用合成数据：约 12 个问题、40 道题，五种颜色都要出现，并含一个共享题。
- 用 Playwright 截图：桌面 1440 浅色、桌面 1440 深色、手机 390 浅色图谱；外加列表行进度一张。
- 原型放 `/tmp`，不进仓库。截图交给用户后停下，等用户回复。
- 用户提出的修改只要不越出 §7「本次不要处理」，就照改后继续。

**阶段 2：后端进度计算**

- 新建 `omrs/problem_progress.py`，提供纯读函数：给定 `problem_id → [question_id]` 映射，返回每个问题的 `progress`，以及每题的击杀与可用状态。
- 用一次 `mastery_rows(..., question_ids=...)` 和一条按 `question_id` 分组的 `history_projection` 计数完成，禁止逐题查询。
- `problems.search` 只对当前页的问题计算，`problems.get` 只对单个问题计算。
- 测试 `tests/test_problem_progress.py`：覆盖 §3.1–3.4 每个分支，以及 §6 的边界情况。

**阶段 3：图谱接口**

- 新增 `GET /api/problems/graph?query=&status=`，在 `omrs/http/problems.py` 和 `omrs/http/registry.py` 注册。
- 返回：
  ```
  {problems:[{id,title,status,progress}],
   questions:[{question_id,uid,killed,available}],
   links:[[problem_id,question_id]],
   truncated}
  ```
- 不分页，排除回收站，问题上限 500 个，超出时取最近更新的 500 个并置 `truncated: true`。
- 运行 `python3 tests/check_docs.py --write-routes`。
- HTTP 测试并入 `tests/test_problems.py` 或新文件。

**阶段 4：前端列表与详情进度**

- 修改 `view.js`、`view-detail.js` 和 `problems.css`。
- 颜色 token 加在 `tokens.css`，浅色和深色两套。橙色为新增 token，须通过 `check_contrast.py`。

**阶段 5：前端图谱**

- 新建 `assets/app/features/problems/graph-layout.js`（纯函数：确定性力导向）和 `graph-view.js`（SVG 渲染与交互）。
- 在 `index.js` 和 `store.js` 接入视图切换、过滤与打开详情。
- Node 测试 `tests/app/problems-graph.test.mjs`：
  - 布局确定性；
  - 不重叠的基本约束；
  - 颜色优先级；
  - 图例过滤后孤立题目被隐藏。
- E2E `tests/e2e/problems_graph.py`：
  - 临时 Vault，经真实反馈接口把题击杀或降级；
  - 验证绿色出现与消失、点节点打开详情和题目弹窗、刷新保留视图、图例过滤；
  - 在 1440、1024、390 三档宽度、浅深两种主题下检查无横向溢出。

**阶段 6：文档、版本、收尾**

- 版本升到 `v3.2.0`，按 `AGENTS.md` 映射表同步版本相关文件。
- 更新文档：`AI/problems.md`、`AI/frontend/problems.md`、`AI/api.md`（及 `AI/routes.md`）、`AI/mcp-tools.md`（问题工具返回进度）、`AI/frontend/design-system.md`（新 token）、`AI/changelog.md`、根 `README.md`。
- 写任务日志，更新 `progress.md`。

**提交粒度**：

- 阶段 2+3 一个提交（后端与接口）；
- 阶段 4+5 一个提交（前端）；
- 阶段 6 一个提交（版本与发布文档）。

每个提交门禁全绿，并包含对应的测试、模块文档、任务日志和 `progress.md` 更新。

## 5. 关键技术决策

| 点 | 决定 | 理由 |
|---|---|---|
| 进度是否持久化 | 不持久化，读时计算 | 击杀随每次反馈变化，存储会过期，也违反「普通读不写」 |
| 疑似解决是否改状态 | 不改，只显示 | 用户明确由 AI 经 MCP 改状态（U8），现有约定不自动解决 |
| 停用、归档题 | 不计入进度 | 已无法再做，计入会让问题永远无法变绿 |
| 无关联题的问题 | 进度「无」，黄色，永不变绿 | 避免空集被判为「全部击杀」 |
| 图谱数据来源 | 单独接口一次返回 | 列表分页接口不适合画全图；用户不要求图谱分页 |
| 布局 | 自写确定性力导向 + SVG | 无新依赖；规模为数百节点，SVG 足够；确定性便于测试和视觉对比 |
| 过滤控件 | 复用搜索和状态导航，图例兼作颜色过滤 | 每个动作只放一处（用户的简洁偏好） |
| 视图记忆 | 写进地址参数 | 可刷新、可分享，不新增存储 |

## 6. 边界情况

- 同一题关联多个问题：在每个问题里分别计入；图谱中只画一个题目节点，连多条边。
- 题目被归档后 UID 被复用：一律按 `question_id` 判断，不按 UID 判断（沿用现有约定）。
- 无任何反馈的新题：未击杀，`wrong_30d` 不变。
- 被撤销或修正的反馈：以投影的有效反馈为准（阶段 0 复核）。
- 问题超过 500 个：显示截断提示，不报错。
- 读取失败：图谱保留上次结果，并提供重试（与列表一致）。
- 未保存的编辑草稿：切换视图前走现有的 `guard()` 离页确认。
- 快速连续切换筛选：请求按代次接收，与列表一致。
- 空 Vault 或没有 `problems.db`：返回空图，不建库。

## 7. 修改范围

- **预计涉及**：
  - 后端：`omrs/problem_progress.py`（新）、`omrs/problems.py`、`omrs/http/problems.py`、`omrs/http/registry.py`
  - 前端：`assets/app/features/problems/*`、`assets/app/domain/problems.js`、`assets/app/styles/tokens.css`
  - 测试与文档：上文所列测试、文档与版本文件
- **明确不要修改**：
  - `problems.db` schema、MCP 工具签名与权限、审核中心
  - 调度、记忆算法、击杀规则
  - 错因 Markdown 格式
- **本次必须完成**：§3 全部内容、§8 全部验收。
- **可以顺手处理**：问题页内与本改动直接相邻的明显文案错字。
- **本次不要处理**：
  - AI 出题或验证题、问题之间的显式关系、自动改状态、复发提醒
  - 图谱节点位置持久化、按科目分图
  - 新的排序项、新的设置项
  - 问题之间的连线（U7 明确不要）
  - 布局库引入、对问题页其它部分的重构

## 8. 验收标准

1. 关联 3 道可用题、击杀其中 2 道后，列表、详情和 `GET /api/problem` 都显示 `2/3`，`suspected_resolved` 为 false。
2. 再击杀第 3 道：问题节点变绿，列表出现疑似解决标记；问题状态和 revision 不变，`problems.db` 的 events 表无新增。
3. 对其中一道题提交答错反馈：下次读取时绿色消失，按阈值显示红、橙或黄。
4. 将一道关联题停用后，它不计入分母；全部关联题停用时显示「未关联题目」、黄色。
5. 已解决或搁置的问题即使全部击杀也显示淡灰；点击图例的灰色项后，这些问题及只连着它们的题目节点隐藏。
6. 图谱中问题之间没有直接连线；共享题同时连到两个问题。
7. 点问题节点打开详情，点题目节点打开题目弹窗；刷新页面后仍停留在图谱视图。
8. MCP `get_problem` 的返回包含 `progress` 和 `questions[].killed`；`search_problems` 每项包含 `progress`。
9. 1440、1024、390 三档宽度，浅色与深色主题下，图谱无横向溢出，节点和图例的触控目标符合 `check_ui.py`。
10. 问题 E2E（`tests/e2e/problems.py`、`problems_workspace.py`）原有用例全部通过，列表分页与计数不变。
11. 门禁全绿：`check_docs.py --diff HEAD`、`check_ui.py`、`check_contrast.py`、`node --test tests/app/*.test.mjs`、`python3 tests/app/run_browser.py`、Python 全量单测。

## 9. 验证步骤

```bash
python3 -m unittest tests.test_problem_progress tests.test_problems tests.test_mcp_problems
python3 -m unittest discover -s tests -p 'test_*.py'
node --test tests/app/*.test.mjs
python3 tests/app/run_browser.py
python3 tests/e2e/problems.py && python3 tests/e2e/problems_workspace.py && python3 tests/e2e/problems_graph.py
python3 tests/check_ui.py && python3 tests/check_contrast.py
python3 tests/visual/run.py --ref <阶段开工时的HEAD>
python3 tests/check_docs.py --write-routes && python3 tests/check_docs.py --diff HEAD
```

手工路径（真实浏览器，临时 Vault）：

1. 打开问题工作台，切到图谱；
2. 用反馈页把一题击杀，回到图谱看颜色变化；
3. 点节点、用图例过滤、刷新；
4. 切到手机宽度重复上述步骤。

视觉对比的差异逐项写进任务日志。

## 10. 执行原则

- 先读后改，以代码为准；实现细节可调，§3 的口径、§5 的决定、§8 的验收不改。
- 复用现有抽象：`mastery_rows`、`is_killed_state`、`model.open`、`viewQ`、`core/dom.js`、`ui/` 组件。
- 不做无关重构。
- **停止条件**（未列出的情况不停，连续做完）：
  1. ~~阶段 1 设计稿交付后，等用户确认~~（已按用户「直接执行」取消）；
  2. 阶段 0 发现 §3 的口径无法实现；
  3. 需要修改 `problems.db` schema 或 MCP 工具签名；
  4. 原有问题 E2E 出现与本改动无关、且无法判断原因的失败。
- **中断恢复**：未提交的改动留在工作区；在 `progress.md` 状态块写清停在哪个阶段、哪些验证还没跑。下次开工先看 `git status`、`git log --oneline -15` 和状态块。
- **汇报**：按 `AGENTS.md`「按执行说明执行」第 6 条的五项，用中文写。
- 部署、推送和生产重启不属于默认开发授权，须用户单独授权。本计划实现后，用户于 2026-12-19 明确要求「部署生产」，Codex 已按该授权完成发布，证据见本计划的部署任务日志。
