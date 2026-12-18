# AI 文件夹维护手册

本文件夹是 OMRS 的 AI 协作知识库，供 Hermes Agent、Codex、Claude Code Web 等维护者快速建立上下文。当前工作区的代码、测试和配置是行为事实，Git 历史用于解释设计意图；本目录把这些事实整理成可检索、须随任务同步的文档。协作规则、代码到文档的映射以根目录 `AGENTS.md` 为准（P4 起映射表登记了 `assets/app/features/feedback/`；v2.20.0 起登记了命令面板 `assets/app/features/palette/` 与手机底栏 `assets/app/mobile-nav.js`，均指向 `AI/frontend/shell.md`）。

---

## 按任务找文档

先读下表定位，再只读相关文档的速查头（每份模块文档开头的 `> **速查**` 块）。速查头已经够用时不必通读全文。

| 任务涉及 | 先读 |
|---|---|
| 某个页面的交互或样式 | `frontend.md`（索引）→ `frontend/` 下对应分册 |
| 颜色、字号、间距等设计 token，前端纪律门禁 | `frontend/design-system.md` |
| HTTP 接口 | `routes.md`（路由 → 文档）→ `api.md` 索引及 `api/` 分册 |
| AI 助手（Harness、工具、权限、对话存储、撤销） | `agent.md`，页面见 `frontend/assistant.md` |
| 登录、PIN、访问控制、路径安全 | `security.md` |
| 外部 MCP、独立 API Key、复习调度创建、完整原图草稿 | `mcp.md`，技术回执与恢复见 `mcp-storage.md`，并看 `drafts.md` 与 `security.md` |
| 系统运行记录、MCP 调用生命周期与追溯 | `runtime.md`，页面见 `frontend/records.md`，接口见 `api.md` |
| 诊断日志、反馈留痕、容量与故障提示 | `data.md`「日志文件」，AI请求日志另看 `agent.md` |
| 记忆算法、调度、推荐与模拟验收 | `algorithm.md` |
| 数据格式、Ledger、投影与配置 | `data.md`、`data/storage.md`、`ledger.md` |
| 全库备份、恢复、生命周期与世代 | `backup.md`、`environment.md` |
| 服务端 A4 PDF、HTML 导出与展示板打印 | `export.md`、`board.md` |
| 题目 SVG 配图、Obsidian 与双栏可读性 | `question-svg.md` |
| 收件箱、标记、答题卡导入 | `inbox.md`、`labels.md`、`omr-import.md` |
| 作业帮独立页、题框、网关连接、后端长图与核对入库 | `zuoyebang-service.md`、`zuoyebang.md`、`frontend/settings.md`、`frontend/zuoyebang.md` |
| 统一 AI 写审核、人工修订、MCP 改题 | `ai-review.md`，页面见 `frontend/ai-review.md` |
| AI 草稿区（助手录题、草稿存储、审核接口） | `drafts.md` |
| AI 框选连接、Key、历史与同端口管理 | `boxdetect.md`、`frontend/box-panel.md`、`frontend/settings.md` |
| 框选模型训练、数据构建与实验 | `training/README.md` |
| 框选检测服务的目录拆分与独立运行迁移 | `training/README.md`、`plans/boxdetect-service/progress.md` |
| 技术债与已知缺陷 | `optimization.md` |
| 维护者环境、生产发布目录、可用工具、协作配方 | `environment.md` |
| 主机备份、发布包、回滚资料与 SSD 缺盘保护 | `environment/artifacts.md` |
| 本机检测生产服务、受管检测服务安装与隔离门禁 | `environment/boxdetect-service.md` |
| 某版本改了什么 | `changelog.md` |
| 跨多轮、多人接力的大任务（总纲、执行说明、进度、下一步） | `plans/README.md` → `plans/<计划>/progress.md` |
| 全面实现检查：文档、仓库卫生、适度安全及功能链路 | `plans/omrs-full-review/progress.md` → 对应执行说明 |
| 把需求写成执行计划（CCW 规划模式） | 根目录 `AGENTS.md`「规划模式」→ `plans/README.md`「规划模式工作流」 |

---

## 维护规则

- 行为、接口、数据格式或架构一旦改变，按 `AGENTS.md`「代码到文档的对应关系」同步模块文档，不等到以后补写。
- 新任务在 `logs/` 新建带任务状态块的日志；进行中的任务跨轮续写同一份，交付时改为已交付。索引 `logs/log.md` 由脚本生成，不手改。
- 完整模式生成日志索引时只收 Git 已跟踪或未忽略的日志；本机忽略的私人日志不进入可提交索引。
- 交付前运行 `python3 tests/check_docs.py --diff <基线>`，退出码必须为 0。改前端时另跑 `python3 tests/check_ui.py` 与 `python3 tests/check_contrast.py`（规则见 `frontend/design-system.md`）；改了 `assets/app/` 再跑 `python3 tests/app/run_browser.py`（组件见 `frontend/components.md`）。它的规则写在脚本文件头；改了路由后先运行 `--write-routes`（草稿 GET / POST 的分派方法已登记到发现清单），完整模式新增日志后运行 `--write-log-index`。
- 属于某个计划的任务，收尾更新 `plans/<计划>/progress.md`；`tests/check_docs.py` 检查每个计划文件夹有 `plan.md` 与 `progress.md`、`progress.md` 有状态块。
- 只读调查、答疑或没有产生仓库改动的任务不创建空日志，交付时说明未修改仓库。
- 事实优先级：当前工作区代码、测试和配置 > Git 历史 > AI 文档。文档与代码冲突时修文档，规划项必须标为「待办」。
- 根 `AGENTS.md` 纳入形式及路径检查；`--diff` 对映射表第一分句中的必更文档逐一检查，条件项仍按实际契约人工核对。删除文档不算同步，文件名含空格按完整路径处理。
- `--diff` 只对新增或变更的任务日志检查正文与状态，不批量改造历史。无状态块及已交付的日志只允许保留原文后追加 `## 勘误（YYYY-MM-DD）`，同时用本次新日志说明依据；它们不能代替本次留痕。旧任务首次续作新建带状态的记录并在背景写明关联。

---

## 命名规范

### 模块文档
- 全小写英文，无空格：`algorithm.md`、`api.md`、`data.md`、`frontend.md`。
- 新增模块时，命名应能从文件名直接判断内容，不超过 15 个字符。

### 变更日志文件
- 格式：`YYYY-MM-DD_<主题>.md`
- 主题用英文小写、连字符分隔，简短描述本次改动的核心：
  - `2026-04-22_bug-fixes.md`
  - `2026-04-30_exam-mode.md`
- 同一天有多次独立改动时，加后缀序号：`2026-04-22_bug-fixes-2.md`。
- 主题只用英文小写、数字和连字符；文件名日期须有效，标题日期与文件名一致。
- 新任务新建日志；基线中标为进行中的任务可继续修改并交付。已交付及无状态的历史只追加勘误，不改名、不删除或覆盖。

新增及进行中日志必须采用以下结构，五个章节均非空。确实没有未执行验证时写「无」；不以模板填充内容替代实际证据。标识与文件名主题一致，任务块放在前15行。

```markdown
# YYYY-MM-DD 标题

> **任务**
> - 标识：<主题>
> - 状态：进行中

## 背景
用户原话、所属计划（如有）、运行模式与基线（受限模式写导出包时间戳）。

## 行为变化
用户能看到或会受影响的变化；没有行为变化的写「无」。

## 影响文件
按 `git diff --name-status` 归类列出，并说明原因。

## 已执行验证
实际执行的命令、结果及证据路径；失败和重跑如实保留。

## 未执行验证
未执行的验证及原因；没有则写「无」。

## 合入（仅受限模式交付）
补丁基线、应用命令、预期门禁计数、需要完整模式补做的步骤及验收标准。
```

---

## 项目基本信息

| 项 | 值 |
|---|---|
| 项目名 | OMRS（Obsidian Mistake Reconstruction System）|
| 当前版本 | v2.20.0 |
| 类型 | 个人错题本，Markdown + 本地 HTTP 服务 |
| 后端入口 | `omrs_engine.py` |
| 前端文件 | `omrs_dashboard.html`（结构）+ `assets/app/`（原生 ES Module：设计 token、UI 组件、domain 层及各页面 `features/`）+ `assets/vendor/`（本地字体与 KaTeX）|
| 数据目录 | 结构化数据在 `错题/.omrs/`；生成的 AI 报告在 `错题/report/` |
| 依赖边界 | 核心 Python 运行路径无强制第三方库；图片优化可选 Pillow 或 `jpegtran`。作业帮按 `requirements-zuoyebang.txt` 可选安装 Pillow、Segno、Playwright 和 Chromium。前端无构建依赖，字体、KaTeX与作业帮后端MathJax3在 `assets/vendor/`；AI 识别与外部材料按配置使用网络。|

---

## 文件索引

| 文件 | 说明 |
|---|---|
| `algorithm.md` | 时间衰减、熟练度状态机、统一优先级、SM-2、双列表推荐、Leech 检测、标记加成与 tuning |
| `features.md` | 面向使用者的功能详览与操作入口 |
| `ai-review.md` | MCP 与助手业务写分级审核、统一审批库、历史导入与启动收束 |
| `agent.md` | AI 助手后端：运行时、循环、权限、工具、事件、接口、`agent.db`、按运行撤销 |
| `mcp.md` | 外部 MCP 的 Streamable HTTP、API Key、工具白名单、正式复习调度、草稿与原图边界、独立调用记录 |
| `mcp-tools.md` | MCP 工具完整清单、行为与所需权限 |
| `mcp-storage.md` | MCP 调度/报告/草稿/展示板回执、网页确认与限时导出快照的存储恢复 |
| `runtime.md` | 独立运行库、MCP 调用生命周期、脱敏白名单与草稿入库关联 |
| `api.md`、`api/` | 按领域分册的请求体、响应字段、错误语义与限额 |
| `routes.md` | 路由总表（自动生成，来源 `omrs/http/registry.py` 与 `omrs/agent/http.py`）：方法、路径、说明文档 |
| `data.md`、`data/storage.md` | Markdown、身份、SQL 投影、配置镜像及各独立库格式 |
| `backup.md` | 全库在线快照、生命周期屏障、恢复 journal 与启动恢复 |
| `frontend.md` | 前端索引，分册在 `frontend/`：设计系统（token 与门禁）、架构（core、路由、启动顺序）、UI 组件库、外壳与主题、仪表盘与目录、题库与标记、qview、展示板页、复习调度、反馈录入、设置、录入题目、历史 / 复盘 / 报告 |
| `export.md` | 服务端 A4 PDF，以及 A4、屏幕版与展示板自包含 HTML |
| `question-svg.md` | 题目静态 SVG、双栏规范、不可覆盖附件、审核与 AI 派生图 |
| `ledger.md` | 不可变提交链、投影缓存、历史修正与迁移边界 |
| `board.md` | 展示板引用模型、版面设置、打印与纸面记录 |
| `inbox.md` | 收件箱「上传 → 框选 → 转换 → 提交」流程、后台 job、框选提供方 |
| `zuoyebang.md` | 作业帮网关搜题、原图题框、1080完整后端渲染／原像素裁图、保真提取与幂等入库 |
| `boxdetect.md` | 独立AI框选服务、Key、整图历史、模型选择与主站同端口入口 |
| `zuoyebang-service.md` | 同仓独立网关、配置与地址安全、网络预算、反代及两进程联调 |
| `frontend/zuoyebang.md` | 独立整卷工作台：原图、题框、逐题候选、预览、刷新与核对入库 |
| `frontend/annotate.md` | 独立框选标注页 `/annotate`：训练数据批量采集、快捷键、导出（存储见 `data/storage.md` §6） |
| `labels.md` | 用户标记定义、YAML、投影与可选调度加成 |
| `problems.md` | 问题中心、题目关联、错因记录与受审写入 |
| `omr-import.md` | 答题卡扫描 JSON 导入反馈页 |
| `security.md` | 本机免 PIN、远端会话、来源校验、报告沙箱与安全路径 |
| `optimization.md` | 技术债、风险边界与已完成优化 |
| `environment.md` | 三类维护者的运行环境、工具清单、隔离实例与远端模拟配方 |
| `changelog.md` | 版本级变更摘要，倒序 |
| `plans/` | 计划文件夹：每个计划一个子目录，`plan.md` 总纲 + `exec-*.md` 执行说明 + `progress.md` 进度（约定见 `plans/README.md`） |
| `logs/log.md` | 任务日志索引（自动生成；不随脱敏源码包导出） |

训练工具位于 `tools/boxdetect/`；常驻检测与预检实现位于 `services/boxdetect/`，旧工具入口保留兼容。数据基线、实验与经验索引见 `training/README.md`。

训练面板后端 `omrs/trainpanel.py` 读取实验文件，`omrs/traincontrol.py` 管理显式登记的固定进程启停与旧部署兼容控制，契约见 `api.md` 与 `data/storage.md` §8，训练环境及门禁见 `environment.md`。

候选预检通过登记解释器在服务目录执行独立 probe，主程序与训练脚本复用标准库 `omrs/system_resources.py` 的内存保护。脱敏源码导出精确包含框选服务及公开训练工具，模型与运行数据仍留在仓库外。

独立训练面板前端 `/train` 见 `frontend/trainpanel.md`，从录入题目的 AI 训练工作区打开；服务测试、Key、历史与在线模型管理在同源 `/boxdetect/`，见 `boxdetect.md`。

路由索引生成器覆盖 MCP 管理 GET/POST 分派；完整确认参数与脱敏运行记录分别保存在独立库，相关规范见 mcp.md/runtime.md。

## 验证覆盖与资源边界

文档门禁递归纳入AI模块分册、根协作准则以及服务／工具Markdown，计划和变更日志按各自规则检查；file::symbol形式必须存在文件。日志状态和非空章节检查不能证明命令实际执行或结论正确，仍须核对代码、回执与业务回归。第三方来源元数据只记录可核实事实，独立场景来源无法确认时明确保留限制。

## 问题中心索引

问题、统一Markdown错因和受审AI写见`AI/problems.md`；页面见`AI/frontend/problems.md`，日期格式见`AI/data.md`，调度提醒见`AI/export.md`。问题、索引与审计在独立问题库，错因正文在原题Markdown，内容变化进入Ledger；维护仍运行相关回归和真实浏览器。代码文档映射已登记`reflection_markdown.py`与`reflection_journal.py`，维护意图与隔离验证见`AI/environment.md`。
