# OMRS 仓库协作准则

本文件写给本仓库的全部维护者：Hermes Agent、Codex、Claude Code Web（下称 CCW）。先按下表找到自己的章节，其余章节对所有人都适用。

| 你是谁、在做什么 | 重点读 |
|---|---|
| CCW，用户要求「规划模式」 | 「规划模式」「计划与用户意图」 |
| CCW，直接改代码 | 「受限模式」 |
| Codex，按 `AI/plans/` 下的执行说明干活 | 「完整模式」「按执行说明执行」 |
| Hermes Agent，合入、部署或运维 | 「完整模式」 |

## 开始任务前

- **找文档。** 先读 `AI/README.md` 的「按任务找文档」，只读和任务相关的模块文档。每份模块文档开头都有速查头，读完它就能判断要不要往下读。
- **读计划。** 任务属于 `AI/plans/` 下某个进行中的计划时：
  - 先读该计划的 `progress.md`，看状态块和「下一步」；
  - 「下一步」指向执行说明（`exec-*.md`）时，通读执行说明；
  - 再按需读 `plan.md` 的对应章节。

  计划文件夹的约定见 `AI/plans/README.md`。
- **保护已有改动。** 先运行 `git status --short`，识别并保留用户已有的未提交改动。不属于本任务的改动，不得覆盖、还原或顺手整理。受限模式没有 `.git`，按下文「受限模式」先建基线。
- **以代码为准。** 判断现状时，以当前工作区的代码、测试和配置为准，Git 历史用来解释设计意图。它们和 AI 文档冲突时，必须在本任务内把文档改成可验证的当前行为。

## 维护者、分工与运行模式

### 默认分工

用户可以随时另行指定分工；「交给你执行」本身不等于授权任何生产变更。

| 维护者 | 运行模式 | 源码来源 | 默认职责 |
|---|---|---|---|
| CCW | 受限 | 用户上传的 `OMRS-source-sanitized-*.zip` | 规划：把用户的要求写成执行说明（规划模式）；也可以直接做小范围改动 |
| Codex | 完整 | 本机 Git 工作区 | 按执行说明在本机仓库实现、测试、提交 |
| Hermes Agent | 完整 | 本机 Git 工作区 | 合入、部署、生产运维 |

### 模式判定

- 用户说「你是 CCW」（或 Claude Code Web、网页版 Claude Code）时，进入受限模式。
  - 同一条消息或之后又说「规划模式」「启动规划模式」「出计划」，进入**规划模式**。规划模式是受限模式的一种，受限模式的全部边界照样适用。
- 用户没说明，但工作目录不是 Git 仓库、源码来自上传的 `OMRS-source-sanitized-*.zip` 时，同样按受限模式执行，并在第一次回复里说明判定依据。
- 其余情况按完整模式执行。

### 受限模式（CCW）

**能力边界：**
- 源码只来自脱敏导出包，包内没有 `.git`、`错题/` 真实数据和 `AI/logs/`；
- 不能联网安装依赖；
- 不能访问 systemd、生产服务或 Git 远端；
- 工具调用次数和单条命令时长都有上限。

开工时先按 `AI/environment.md` 的探测命令确认工具可用性，结果写进交付说明。该文档还记录了工具清单、隔离实例和远端模拟的做法，以及常见的坑。

1. **建基线。** 解压后立即执行 `git init`，把导出包原样提交为基线。之后用它代替 `git status` 和 `git diff`，最终改动以对这个基线的补丁交付。
2. **缺失即报告。** `AI/logs/` 等不在包内的文件视为拿不到，不要臆测内容。
   - 被 import 的模块缺失时，先列出缺失清单，再判断哪些结论受影响。
   - 确需跑测试时，只在临时副本里放测试替身；替身不得进入交付物，并在交付说明里写明。
3. **本地验证到位。** 用临时 Vault 加随机高端口起隔离实例，页面改动仍须跑真实浏览器。服务和浏览器任务放后台运行、轮询日志，单条命令控制在约 2 分钟内。
4. **不做外部变更。** 生产重启、systemd、提交、推送、联网验证一律不做，写进任务日志的「合入」一节。
5. **按预算收口。** 先交付用户看得见的主诉求。预计本轮完不成时提前停下，说明进度和下一步，不留未报告的半成品。

**每次交付包含三样：**
- **完整 zip 和补丁。** zip 不含 `.git` 和 `__pycache__`；补丁命名 `changes-<YYYY-MM-DD>[-主题].patch`。交付前必须在干净的导出包上通过 `git apply --check`。
- **任务日志。** 照常写在 `AI/logs/`，末尾加「合入」一节，写清：
  - 补丁基线（导出包时间戳）；
  - 应用命令（推荐 `git apply --3way`）；
  - 门禁命令和预期计数；
  - 需要完整模式补做的步骤，以及每一步的验收标准。

  任务属于某个计划时，这些步骤同时写进该计划 `progress.md` 的「下一步」。
- **不写 `AI/logs/log.md`。** 它不在包内，不得新建或生成。

不再单独写 `UPGRADE-*.md`、`HANDOFF-*.md` 这类包外交接文档，也不写包外的交接清单。

### 规划模式（CCW）

规划模式只产出计划，不改业务代码、测试和配置；受限模式的边界及交付要求全部适用。开始规划前通读 `AI/plans/README.md`「规划模式工作流」，其中集中保存流程、执行说明模板、自检、存放与交付规则。

必须保留用户原话，以代码和隔离实测确定现状，把目标、边界、默认决策、验收与停止条件写清；判断不了的歧义在交付时列出默认项，不为确认停工。已有计划先看其 `progress.md`，新需求按计划目录约定入库。给执行者的说明须标明执行者及运行模式，规划交付仍包含完整zip、补丁和任务日志。

### 完整模式（Codex、Hermes Agent）

- **权限。** 按本文件其余规则执行，可以运行全部门禁、联网，并在真实环境里验证。生产重启、systemd、Nginx、推送等外部状态变更，必须由用户单独授权。
- **合入 CCW 的交付：**
  1. 先 `git status --short` 记录现状；
  2. 按任务日志「合入」一节执行 `git apply --3way`，然后跑门禁；
  3. 补丁与工作区冲突时逐 hunk 合并，不得整文件覆盖；无法判断时停下询问；
  4. 补上 `--write-log-index`，按垂直切片提交。
- **未提交的改动。** 不得 `reset --hard`、`git clean`、整目录覆盖或做无范围的 `restore`。提交时只纳入属于本任务的路径。
- **测试实例。** 一律用临时 Vault 和随机高端口，绝不连生产端口和真实 `错题/`。启动前从环境里去掉 `OMRS_SYSTEMD_SERVICE`，否则 `/api/restart` 会去重启生产服务。

### 按执行说明执行（Codex）

1. **开工。** 先通读执行说明，以及它引用的规范章节；有「阶段 0」的，先按它复核事实。复核结果和说明不一致时：
   - 以代码为准，写进任务日志；
   - 影响目标或范围的，停下报告。
2. **不改目标。** 执行说明的目标、契约、范围和验收标准都不改。实现细节可以调整，偏差写进任务日志。执行说明由规划者维护，执行者不改它（笔误除外）。
3. **按粒度提交。** 按说明规定的提交粒度提交。每个提交门禁全绿，并包含代码、测试、文档、任务日志和 `progress.md` 的更新。
4. **连续执行。** 只在说明列出的停止条件处停下，其余情况一直做到说明规定的终点（见防漂移第 5 条）。
5. **中断后恢复。**
   - 会话要结束而工作没做完时，未提交的改动留在工作区，在 `progress.md` 状态块写清停在哪一步、哪些验证还没跑。
   - 下次开工先看 `git status`、`git log --oneline -15` 和状态块，再接着做。
6. **汇报（中文）。** 写五项：
   - 完成了哪些提交（哈希、版本号、一句话内容）；
   - 实际执行了哪些验证，结果如何；
   - 哪些验证没执行，原因是什么；
   - 遗留问题和不确定的地方；
   - 下一步。

### 共同约定

- 写给其他维护者的计划或执行说明，必须标注「执行者」和所需的运行模式。受限模式做不了的步骤单独列出，不要混在主线里。
- 交付说明必须区分「已实际执行的验证」和「未执行的验证」，数字以真实运行结果为准。
- 文档、日志、代码注释和界面文案都用中文，沿用仓库现有写法。

## 计划与用户意图（防目标漂移）

写 plan、执行 plan 时都适用。这几条是从一次真实的漂移里总结出来的（2026-09-08 展示板预览重设计的漂移复盘，完整记录只在本机任务日志里，要点已全部提炼如下）：

1. **计划是手段，用户原话是目的。** 动笔写 plan 之前，先把用户诉求逐条抄成清单——抄原话，不要转述成自己的技术分解。plan 的每一节都要能指回清单里的某一条；指不回去的是自选动作，必须显式标为「可选」，不得混在主线里消耗预算。
2. **分期不是交付边界。** 把工作切成多期是为了控制风险和回滚粒度，不是为了少做。除非用户明说「先做第 N 期」，否则「执行计划」= 执行到清单全部满足为止；期末验证是检查点，不是终点。
3. **先交用户看得见的那一条。** 用户反复强调、或专门叮嘱「这个很复杂，认真设计」的那条通常是主诉求。数据迁移、bug 修复、格式升级这类地基改动，只有在支撑主诉求落地之后才算完成——只交地基等于没交。
4. **交付门槛不能排在主诉求前面。** `check_docs.py`、`changelog.md`、日志索引这些是收尾动作，任何时候都不该挤占主功能的实现时间。
5. **中途不要问「要不要继续」。** plan 里已经写明推荐档的选项，按推荐档做完再一次性汇报。只有当某个选择会造成不可逆后果、而 plan 又没给推荐时，才停下来确认。
6. **验证要打到用户能看见的那一层。** 单测全绿不等于功能可用。凡涉及页面行为的改动，交付前必须真起服务、真开浏览器走一遍主路径；纯前端模块尤其如此（本次两个致命缺陷——回调注册时机、导出指纹——单测全绿，端到端一跑就现形）。

## 每次任务的强制文档收尾

凡任务在仓库中产生持久化改动，交付前都必须完成以下事项：

1. 用 `git diff --name-status`（必要时结合相关提交历史）复核本任务的实际变化。
2. 更新受影响的模块文档；不得只改代码而留下已知过时的 AI 文档。
3. 在 `AI/logs/` 新建本次任务的 `YYYY-MM-DD_<topic>.md` 记录，使用 `AI/README.md` 的任务块与五节模板，标明进行中或已交付，分别记录已执行和未执行验证。索引 `AI/logs/log.md` 由 `python3 tests/check_docs.py --write-log-index` 生成，不手改；受限模式不生成，交给完整模式。
4. 同一逻辑任务跨多轮继续工作时更新仍进行中的同一份任务日志，交付后标记已交付。新任务必须使用新主题名或 `-2`、`-3` 后缀；无任务状态块的旧日志按历史保护，首次续作新建带状态的记录并在背景说明关联。
5. 历史日志只允许保留原文后追加 `## 勘误（YYYY-MM-DD）`，并在本次任务日志中说明依据；不得删除、改名、重写历史事实，或把后续任务伪装成旧日期的原始内容。
6. 运行与改动风险相称的检查，并确保日志中的验证描述与实际执行结果一致。
7. 交付前跑 `python3 tests/check_docs.py --diff <基线>`，退出码必须为 0。完整模式的基线一般是 `HEAD`，受限模式用导出包基线提交。它检查文档形式与同步：速查头、版本号残留、单段长度、编号、引用路径、`AI/routes.md` 与路由一致；`--diff` 另查「改了源码却没改映射表里的文档」及任务日志状态、非空章节与历史追加勘误；不替代事实核验。改了 `omrs/server.py` 的路由后先运行 `--write-routes`。
8. 改了 `assets/` 或 `omrs_dashboard.html` 时，另跑 `python3 tests/check_ui.py` 与 `python3 tests/check_contrast.py`，退出码必须为 0（改了 `assets/app/` 再加 `python3 tests/app/run_browser.py` 与 `node --test tests/app/*.test.mjs`）；P8 起全仓零容忍，没有存量基线。页面改动附 `python3 tests/visual/run.py --ref <基线>` 的前后对比，差异在任务日志里逐项解释。
9. 任务属于某个计划时，收尾更新 `AI/plans/<计划>/progress.md`：状态块、分期表、门禁计数、遗留与下一步；本轮没做完也写清停在哪里。计划本身（范围、顺序、流程）要改时，先改 `plan.md` 对应章节，再在 `progress.md`「计划变更」表登记日期、改动与依据。不另写包外交接文档；给其他维护者的执行说明放在计划文件夹里（见「规划模式」）。

## 文档写法（模块文档 `AI/*.md`、`AI/frontend/*.md`）

1. **模块文档只写现在。** 只描述当前工作区可验证的行为。「原来 X、后来改成 Y、版本号提到 v1.x」这类叙述一律写进 `AI/changelog.md`（版本级，倒序，新版本加在最上面）或本次任务日志（任务级）；模块文档里只允许出现 `（v1.x 起）` 这种几个字的标记。
2. **一段一件事，不超过 800 字。** 超了就拆小节、拆列表，或把子系统拆成独立文件（先例：`omr-import.md`）。
3. **速查头必填。** 每份模块文档的标题下紧跟 `> **速查**` 块，写职责、入口、不变量、必跑测试、相关五项，每项一行。AI 读前 15 行就能决定要不要继续读。
4. **单文件不超过 40KB。** 超了就拆成分册目录加一页索引（先例：`AI/frontend.md` + `AI/frontend/`），`check_docs.py` 会提醒。
5. **模块文档不链接 `AI/logs/`。** 日志不随脱敏源码包导出，受限模式读不到；需要的历史写进 `AI/changelog.md`。
6. **每类信息只留一份。** 代码到文档的映射只在本文件；路由总表 `AI/routes.md` 由脚本生成；根 `README.md` 只写给人看的安装、运行和功能介绍，API 与版本历史只放链接。
7. **不许三处挂同一个「已知缺陷」。** 发现代码有 bug 而本任务不修，只在 `AI/optimization.md` 里记一条 `[ ]`，其它文档最多一句话指过去；下一个版本要么修掉、要么升级成正式决策项，不允许同一条「待修复」挂过一个版本。

只读调查、答疑或没有产生仓库改动的任务不应为了留痕而制造空提交或空日志；交付时明确说明“未修改仓库”即可。

## 代码到文档的对应关系

| 改动范围 | 必查/必更新文档 |
|---|---|
| `omrs/scheduling.py`、`omrs/memory_model.py`、`omrs/planner.py`、记忆与推荐规则 | `AI/algorithm.md` |
| `omrs/planner_repository.py`、共享调度读模型 | `AI/algorithm.md`、`AI/api.md` |
| `tools/schedule_sim/` | `AI/algorithm.md`、`AI/environment.md` |
| `omrs/log_utils.py`、`omrs/feedback.py`、`tests/test_logging.py`、诊断日志写入与轮换 | `AI/data.md`、`AI/ledger.md` |
| `omrs/log_export.py`、日志清单与下载 | `AI/api.md`、`AI/security.md` |
| `omrs/runtime_records.py`、MCP运行记录 | `AI/runtime.md`；存储或权限变化同时更新 `AI/data.md`、`AI/security.md` |
| `omrs/server.py`、`omrs/http/`、`omrs/http_io.py`、`omrs/uploads.py`、HTTP 请求/响应；`omrs/ai_assist.py` | `AI/api.md`，AI 配置或存储变化同时更新 `AI/data.md` |
| `omrs/analytics.py`、`omrs/stats.py`、报告指标 | `AI/api.md`、`AI/frontend/records.md`；持久化或导出格式变化同时更新 `AI/data.md` |
| `omrs/reports.py`、报告托管 | `AI/api.md`、`AI/data.md`、`AI/frontend/records.md` |
| `omrs/agent/`、`omrs/llm/`、AI 助手的权限与工具 | `AI/agent.md`，接口变化同时更新 `AI/api.md`，权限边界同时更新 `AI/security.md` |
| `omrs/trainpanel.py` | `AI/api.md`、`AI/data.md` |
| `omrs/drafts.py`、AI 草稿区存储与只读接口 | `AI/drafts.md`，接口变化同时更新 `AI/api.md` |
| `omrs/ai_review.py`、`omrs/http/ai_review.py`、统一 AI 业务写审批与历史 | `AI/ai-review.md`，接口变化同时更新 `AI/api.md`，存储与权限变化同时更新 `AI/data.md`、`AI/security.md` |
| `omrs/question_update.py`、`omrs/question_update_journal.py`、`omrs/mcp/question_write.py`、审核后正式改题 | `AI/ai-review.md`、`AI/mcp.md`、`AI/ledger.md`，存储变化同时更新 `AI/data.md` |
| `omrs/locking.py`、`omrs/cli.py` 的服务器线程模型 | `AI/api.md`（并发与写锁） |
| `omrs/ledger.py`、`omrs/actor.py`、`omrs/content_history.py`、`omrs/projections.py`、`omrs/projection_runtime.py`、`omrs/projection_corrections.py`、`omrs/data_repository.py` | `AI/ledger.md`，表结构变化同时更新 `AI/data.md` |
| `omrs/security.py`、`omrs/path_safety.py`、访问控制 | `AI/security.md`，接口变化同时更新 `AI/api.md` |
| `omrs/backup_store.py`、`omrs/vault_lifecycle.py`、全库备份与恢复 | `AI/backup.md`、`AI/environment.md`，接口变化同时更新 `AI/api.md` |
| `omrs/config_repository.py`、活动配置与调参重算 | `AI/data.md`、`AI/ledger.md`、`AI/algorithm.md` |
| `omrs/inbox_commit.py`、`omrs/creation_operation.py`、逐卡创建回执 | `AI/inbox.md`、`AI/data.md`，接口变化同时更新 `AI/api.md` |
| CSV、Ledger、Markdown、配置或持久化格式 | `AI/data.md`、必要时 `AI/ledger.md` |
| `omrs/exporting.py`、`omrs/export_fonts.py`、`omrs/export_templates/`、导出入口 | `AI/export.md`，接口变化同时更新 `AI/api.md` |
| `assets/vendor/fonts/` | `AI/export.md`、`AI/frontend/design-system.md`；来源与许可同时维护字体目录 README 与 manifest |
| `assets/`、`omrs_dashboard.html`、前端交互 | `AI/frontend/` 下对应页面的分册（新增分册时同步 `AI/frontend.md` 索引） |
| `assets/app/styles/`、设计 token、`tests/check_ui.py`、`tests/check_contrast.py` | `AI/frontend/design-system.md` |
| `assets/app/ui/`、`assets/app/gallery.html`、`tests/app/browser_tests.js` | `AI/frontend/components.md` |
| `assets/app/features/instant/` | `AI/frontend/instant.md` |
| `assets/app/features/feedback/` | `AI/frontend/feedback.md`，导入协议同时更新 `AI/omr-import.md` |
| `omrs/problems.py`、`omrs/problem_store.py`、`omrs/problem_assets.py`、`omrs/problem_review.py`、`omrs/reflection_markdown.py`、`omrs/reflection_journal.py`、`omrs/schedule_banner.py` | `AI/problems.md`、`AI/data.md`；接口同时更新 `AI/api.md` |
| `assets/app/features/problems/` | `AI/frontend/problems.md` |
| `assets/app/features/questions/` | `AI/frontend/library.md` |
| `assets/app/features/dashboard/` | `AI/frontend/dashboard.md` |
| `assets/app/features/catalog/` | `AI/frontend/dashboard.md`（目录）|
| `assets/app/features/reports/` | `AI/frontend/records.md`（报告）|
| `assets/app/features/ai-review/` | `AI/frontend/ai-review.md`（审核中心）|
| `assets/app/features/assistant/` | `AI/frontend/assistant.md`（AI 助手页与 AI 侧栏）|
| `assets/app/features/palette/` | `AI/frontend/shell.md`（命令面板）|
| `assets/app/features/settings/` | `AI/frontend/settings.md` |
| `assets/app/features/create/` | `AI/frontend/create.md`，流程细节同时更新 `AI/inbox.md` |
| `assets/app/features/zuoyebang/` | `AI/frontend/zuoyebang.md`，流程与接口同时更新 `AI/zuoyebang.md` |
| `assets/app/features/trainpanel/`、`assets/app/trainpanel.html` | `AI/frontend/trainpanel.md` |
| `assets/app/features/annotate/`、`assets/app/annotate.html`、`omrs/annotate.py` | `AI/frontend/annotate.md`，接口变化同时更新 `AI/api.md`，存储变化同时更新 `AI/data.md` |
| `assets/app/features/data/` | `AI/frontend/records.md`（数据复盘）|
| `assets/app/features/history/` | `AI/frontend/records.md`（历史记录）|
| `assets/app/features/schedule/` | `AI/frontend/review.md`（复习调度）|
| `assets/app/features/board/`、`assets/app/domain/board/` | `AI/frontend/board-ui.md`（展示板页）；纸面、打印与数据模型同时看 `AI/board.md` |
| `assets/app/domain/question/` | `AI/frontend/qview.md` |
| `assets/app/domain/labels/` | `AI/frontend/library.md`（标记芯片、颜色、选择器与管理的数据部分）|
| `assets/app/domain/` | `AI/frontend/architecture.md`（过渡期适配器）|
| `assets/app/core/`、`assets/app/main.js`、`assets/app/shell.js`、`assets/app/mobile-nav.js`、`assets/app/styles/shell.css`、`tests/app/`、`tests/e2e/` | `AI/frontend/architecture.md`（外壳样式与手机底栏同时更新 `AI/frontend/shell.md`） |
| `tests/visual/`、`tests/fixtures/`、`tests/browser_runtime.py` | `AI/environment.md` |
| 报告、优化、跨模块架构 | 对应 `AI/*.md`，并复核 `AI/README.md` 的索引与项目摘要 |
| 用户可见行为、启动/安装命令、目录、依赖或版本 | 同步根 `README.md` |
| `pack_for_ai.bat` | `README.md`；确保根 `AGENTS.md`、全部 `AI/*.md` 和 `AI/logs/` 被打包 |
| `tests/check_docs.py`、`tests/test_docs_gate.py`、`AGENTS.md`、维护环境 | `AI/README.md`、`AI/environment.md` |
| `tools/boxdetect/` | `AI/training/README.md` |
| `services/boxdetect/`、`tests/boxdetect_compare.py` | `AI/training/README.md`、`AI/environment.md`，安装与目录同时更新根 `README.md` |
| `omrs/system_resources.py` | `AI/environment.md`、`AI/training/README.md`；控制调用同时复核 `AI/api.md` |
| `omrs/source_export.py` | `AI/api.md`、`AI/api/extensions.md`、根 `README.md`，服务源码范围同时复核 `AI/environment.md` |
| 测试、工具或协作规则 | 相关模块文档；任何持久化改动仍须写本次任务日志 |
| 任何版本号变更 | `omrs/version.py`、`omrs_dashboard.html` 侧栏、根 `README.md`、`AI/README.md`，并在 `AI/changelog.md` 顶部加一段 |

映射表第一分句中的文档均须更新；分号、逗号及说明括号中的条件项按实际契约人工复核，不因更新其中一份而免除其它必更项。详细维护流程、命名和日志模板以 `AI/README.md` 为准。
