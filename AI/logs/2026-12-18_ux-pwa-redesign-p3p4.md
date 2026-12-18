# 2026-12-18 两级导航、命令面板、AI 侧栏与手机底栏（v2.20.0）

> **任务**
> - 标识：ux-pwa-redesign-p3p4
> - 状态：已交付

## 背景

用户原话：「手机应该是这些，但要让 AI 变得更醒目，我不知道如何实现 AI 助手和目前 UI 的平衡」；继续执行时指出「你好像漏了我之前的计划？」，要求补齐 P1、P3、P4；之后说「继续」。另说明「就是加入错题本后才开始，这个不用改」：作业帮的 AI 识别仍在点「加入错题本」后启动，本任务不改作业帮识别时机，只给作业帮页登记 AI 侧栏上下文。

所属计划 `AI/plans/ux-pwa-redesign/`（P3、P4）。计划里这两期写着「执行说明待写」，本任务没有单独的执行说明，直接按 `plan.md` §3、§4 的设计实现。运行模式：Claude Code，完整模式工作区。基线 `abb2157`（v2.19.0）。开工时工作区已有 P2（作业帮）与 P1（长期登录、PWA）的未提交改动；本任务在其上继续，版本仍记 v2.20.0，不另升版本号。

## 行为变化

- **两级导航**：侧栏从 15 项改为 5 个一级入口（今天、录入、题库、回顾、设置），顶栏 `.subnav` 只显示当前分组的二级标签。点一级入口回到该分组上次停留的页面。审核角标挂在「录入」入口上。
- **命令面板**：顶栏搜索框与 Ctrl/⌘+K 打开。可搜页面、题目（uid 前缀优先）和常用动作；最后一行「问 AI：…」把输入交给 AI 侧栏。面板不是路由页，放在 `features/palette/`。
- **AI 侧栏**：顶栏 AI 键与 Ctrl/⌘+J 打开 `#ai-dock`。宽屏（>1160px）与内容并排，760–1160px 浮在右侧，手机全屏。
  - 助手对话逻辑拆进 `controller.js`，整页与侧栏共用；同一时刻只挂一个控制器。进入助手整页时侧栏让位。
  - 页面通过 `provideAiContext` 登记上下文，发消息时以「本次附带」芯片显示，可逐个移除。
  - 后端 `POST /api/agent/message` 接受可选 `context`，规范化后以「[页面上下文]」前缀交给模型。
- **就地 AI 动作**：
  - 题目弹窗：讲解、找同类、分析错因；
  - 题库：批量条与筛选结果「AI 归类」；
  - 即时练习：「AI 小结」；
  - 作业帮：把当前渲染结果作为上下文。
  - AI 关闭时所有 `.ai-only` 入口隐藏（`<html data-ai>`）。
- **手机底栏**：≤760px 时侧栏收起，改为底栏（今天、搜题、AI 凸起圆键、拍照、更多）。「拍照」「更多」是底部面板。展示板、标注页、训练面板在窄屏顶部提示「建议在电脑上使用」。
  - 贴底浮层统一用 `--bottom-safe` 让出底栏，修好了底栏挡住题库批量条的问题，详见「已执行验证」。
- PWA 清单新增「今日复习」快捷方式（`/?source=pwa#/schedule`），与已有的「拍照上传」「作业帮搜题」凑齐手机三条主路径。
- 顶栏搜索图标在桌面固定 16px、手机 20px。之前跟随 1em，手机上显得过小。

偏差与取舍：
- 侧栏宽 440px，而不是计划草图的 400px，以便放下上下文芯片与输入区；
- 题库筛选条件作为一条文本 ref（`filter`）传入，不展开成逐题 ref；
- 作业帮识别时机按用户要求不改。

## 影响文件

- 后端：新增 `omrs/agent/context.py`；`omrs/agent/runtime.py`、`omrs/agent/http.py` 透传 `context`。
- 外壳：
  - `omrs_dashboard.html`：一级入口、`.subnav`、搜索与 AI 键、`#ai-dock`、`.bottom-nav`、`#mobile-hint`；
  - `assets/app/shell.js`、`assets/app/main.js`；
  - 新增 `assets/app/mobile-nav.js`；
  - `assets/app/styles/shell.css`；
  - 新增 `assets/app/styles/utilities.css`，`index.css` 增加 `utilities` 层。
- AI：
  - 新增 `assets/app/domain/ai-context.js`；
  - 新增 `assets/app/features/assistant/controller.js`、`dock.js`、`dock.css`；
  - `assistant/index.js` 重写；`mobile-layout.js`、`references.js`、`view.js`、`assistant.css` 也有改动。
- 命令面板：新增 `assets/app/features/palette/`（`index.js`、`palette.css`）。
- 就地动作：
  - `domain/question/modal.js`、`qview.css`；
  - `features/questions/`（`index.js`、`view.js`、`questions.css`）；
  - `features/instant/`（`index.js`、`view.js`、`instant.css`）；
  - `features/zuoyebang/zyb.js`、`index.js`。
- 贴底偏移：`ui/toast.css`、`features/create/create.css`、`ai-review/review.css`、`ai-review/drafts.css`、`schedule/schedule.css`、`zuoyebang/zyb.css`。
- PWA：`assets/app/pwa/manifest.webmanifest` 新增快捷方式。
- 独立页窄屏提示：`assets/app/trainpanel.html`、`annotate.html` 及对应 CSS。
- 测试：
  - 新增 `tests/test_agent_context.py`、`tests/app/ai-dock.test.mjs`、`tests/e2e/ai_dock.py`；
  - 因导航结构改变而更新选择器的有 `shell_router.py`、`ui_bridge.py`、`assistant.py`、`assistant_responses.py`、`ai_review.py`、`drafts.py`、`entry_quality.py`、`tests/e2e_navigation.py`。
- 文档：
  - `AGENTS.md` 映射表：palette 行，并把 `mobile-nav.js` 并入外壳行；
  - `AI/frontend/shell.md`、`assistant.md`、`architecture.md`；
  - 新增 `AI/frontend/verification.md`：从 architecture.md 拆出五节验收说明，使其低于 40KB；
  - `AI/frontend.md`、`design-system.md`、`library.md`、`instant.md`、`qview.md`、`zuoyebang.md`、`trainpanel.md`、`annotate.md`；
  - `AI/agent.md`、`AI/api/mutations.md`、`AI/README.md`、`AI/environment.md`、`AI/routes.md`、`AI/changelog.md`、根 `README.md`；
  - 计划 `progress.md`、`plan.md`。

## 已执行验证

全部在临时 Vault、随机端口下运行，已去掉 `OMRS_SYSTEMD_SERVICE` 与 `OMRS_BOXDETECT_CONTROL`。浏览器用 `/tmp/omrs-pw-venv`。

- `check_ui`：0 处问题；`check_contrast`：58 组，0 组不达标。
- `node --test tests/app/*.test.mjs`：695/695（含新增 `ai-dock.test.mjs` 4 项）；`tests/app/run_browser.py`：38/38。
- `python3 -m unittest tests.test_agent_context`：4/4。
- 全量 E2E 顺序跑一遍（`tests/e2e/*.py`、`*.mjs`，共 73 个），63 个退出码 0，10 个非 0，逐个处理如下：
  - `entry_quality.py`：本任务回归。选择器 `a[href="#/settings"]` 在新导航里匹配到侧栏和二级标签两处，改用 `.nav-primary[data-group="settings"]`。
  - `mastery_value.py`：本任务回归，而且是真缺陷——手机底栏挡住题库批量条的「清空」。新增 `--bottom-safe`，并让所有贴底浮层（含各自的窄屏覆盖）让出底栏。
  - `assistant_permissions.py`：「中心详情展示送审原因和长期待审」失败。在 `git archive HEAD` 的干净副本上同样失败，属于基线已有问题，与本任务无关。
  - `board_empty.py`、`zuoyebang_mobile.py`、`zuoyebang_paper.py`：跑法问题，缺 `PYTHONPATH`；`problems.py`、`problems_http.py`：默认证据目录 `/worker/evidence` 不可写；`zuoyebang_gateway_integration.py`：需要 `--out`；`boxdetect.py`：训练脚本，需要数据集参数，不属于页面 E2E，不跑。以上补齐参数或环境后重跑，结果见下条。
- 补参重跑（`PYTHONPATH=.:tests`、证据目录指向 `/tmp`、网关脚本加 `--out`）：`board_empty` 退出码 0；`problems` 32 项、`problems_http` 14 项全部为 True；`zuoyebang_gateway_integration` 21/21；`zuoyebang_mobile`、`zuoyebang_paper` 退出码 0。
- 修复后重跑：
  - 工作区与 HEAD 副本对比：`board_empty`、`entry_quality` 两边都通过；`mastery_value` 在 HEAD 通过，工作区修好后 256 项通过；
  - 加 `--bottom-safe`、搜索图标尺寸与 PWA 快捷方式之后重跑：`shell_router` 49/0、`ai_dock` 18/0、`ui_bridge` 6/0、`instant` 27/0、`entry_quality` 30/30、`schedule` 55/0、`zuoyebang` 159/159、`ai_review` 49/49、`drafts` 83/83、`pwa_login` 21/21。
- 全量 `python3 -m unittest discover -s tests -p 'test_*.py' -q`：Ran 1349，failures=1、errors=15、skipped=2。失败项与 P1 记录的 16 项环境依赖失败相同（缺 Playwright、segno、渲染依赖）；新增 4 项全部通过。
- `tests/visual/run.py --ref HEAD`（12 页 × 浅深 × 桌面/手机）：无页面脚本错误，48/48 有差异。审计指标（字号、最小字号、小触控目标、横向溢出、内联样式）与基线完全一致。差异逐项解释：
  - 桌面 0.19%–0.82%：侧栏从 15 项变为 5 个一级入口，顶栏多了二级标签、搜索框；侧栏页脚版本号从 v2.19.0 变为 v2.20.0。
  - 设置页桌面 14.5%／20.9%、手机 24.0%／31.5%：P1 新增的「安装为应用」卡片使下方内容整体下移，叠加导航变化。
  - 展示板手机 28.6%–28.9%：顶部新增「建议在电脑上使用」提示，整页下移；全页截图里固定底栏出现在截图视口底部。
  - 其余手机页 0.79%–6.7%：顶栏标题换成二级标签，汉堡键换成搜索图标键，底栏出现（视觉对比用的 fixture 没开 AI，底栏中间 AI 键按设计隐藏）。
- 真浏览器预览：`tests/e2e/ai_dock.py` 18/18，截图在维护者本机 `~/omrs-previews/p3p4/`，不入库。截图包括：桌面工作台、命令面板、题目弹窗 AI 动作、AI 侧栏讲解与题库上下文，以及手机首页、拍照面板、更多面板、展示板提示、搜题、全屏 AI。
- `python3 tests/check_docs.py --diff HEAD`：第一次报 3 处，原因是改了 ai-review、create、schedule 的 CSS（`--bottom-safe`），但没有更新对应的页面文档；补写后 0 处问题，退出码 0。剩一条提醒：`README.md` 41KB，与 P1 相同，未拆分。

## 未执行验证

- 真机：Android Chrome 上的底栏、全屏 AI 侧栏、安全区（刘海、手势条）未测，只用 Chromium 手机视口模拟。
- `assistant_permissions.py` 的基线失败没有在本任务内排查（HEAD 上同样失败），已在 `AI/optimization.md` 记一条待查。
- `boxdetect.py` 未跑：它是训练脚本，需要数据集。
- 未提交、未部署、未推送：用户未要求提交，生产部署和重启需另行授权。
