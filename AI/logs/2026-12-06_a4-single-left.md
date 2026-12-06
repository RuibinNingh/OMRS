# 2026-12-06 A4 单栏改为左半页排版

> **任务**
> - 标识：a4-single-left
> - 状态：已交付

## 背景

用户原话：“优化一下单栏导出的效果”“改成显示范围左半页,也就是等效双栏,但是另一栏没有内容”。附图中单栏题图被放大到整页宽。本任务按完整模式直接修改开发工作区，不部署、不重启、不提交或推送，不写真实题库。

开工基线为 `47d65f6`。已存在归档存储任务的四个修改文件 `AI/README.md`、`AI/environment.md`、`AI/logs/log.md`、`README.md`，以及 `AI/environment/`、归档任务日志、脚本和测试；全部保留。任务期间其它会话新增 `ace9975`、`50ae727` 审核中心发布提交，HEAD 前进到 `50ae727`；未覆盖其变化，不把它们计入本任务。开工生产服务读取独立 release，不从当前工作区运行。

## 行为变化

- A4 HTML 与 PDF 的单栏只使用原双栏左栏宽度，约 348.85px。题面、题图、表格、答案和反馈均按同一宽度排版，不再放大为整页宽。
- 每页仅有一条题栏，右半页无题目、线框或底纹；排满后续到下一页左栏。既有长图白缝切片和公式续排保持。
- 双栏、屏幕版与展示板不变；首页通栏提醒和页脚页码保持原规则。
- 导出参数面板同步左半页示意与提示；移除“宽表格／长公式／小字号 SVG 可改用单栏”的失效建议，因为单双栏现在等宽。
- 仅新生成的导出件采用新排版，旧下载文件需重新导出。当前未生产发布。

## 影响文件

以 `git diff --name-status` 复核，本任务修改如下：

- `omrs/export_templates/a4.css`：删除单栏整页宽覆盖，保留双栏栏宽。
- `omrs/export_templates/a4-layout.js`、`omrs/export_templates/a4.js`：更新不可用的单栏放宽建议，不改分页算法。
- `assets/app/features/schedule/export-dialog.js`、`export-dialog.css`：单栏示意与说明，屏幕版保持原宽。
- `tests/smoke_a4_print.py`：新增真实浏览器的双栏／单栏等宽、右侧留白、长图跨页、反馈区和 PDF 回归。
- `tests/e2e/schedule_export.py`：参数示意宽度、离线下载逐页单栏及题图边界、浅深单栏面板截图。
- `AI/export.md`、`AI/frontend/review.md`、`AI/frontend/architecture.md`、`AI/api/boards.md`、`AI/data.md`、根 `README.md`：同步当前契约和错误恢复建议；保留 README 中已有归档存储说明。
- 本任务日志与生成的 `AI/logs/log.md` 索引；索引保留已有任务项。

## 已执行验证

以下命令均在开发工作区执行，测试使用合成内容及临时 Vault，清除 `OMRS_SYSTEMD_SERVICE` 和 `OMRS_BOXDETECT_CONTROL`，临时产物写入 Hermes scratch。

- TDD：新增单栏几何测试在原模板的 screen／print 两种媒体下均失败，实测宽度 745.6875px，期望双栏左栏 348.84375px；删除整页宽覆盖后单项通过。
- 导出面板新增 E2E 在旧示意上按预期失败；实现后 `python3 tests/e2e/schedule_export.py` 共 41 项通过。覆盖真实隔离 HTTP 服务、已有计划／全库 PDF 和 HTML 下载、参数记忆、失败重试、单栏几何、屏幕版，以及 320／390／1440px 浅深主题；页面脚本错误为零。证据：`/root/.hermes/cache/scratch/omrs-single-left-after/`。
- `python3 -m unittest tests.smoke_a4_print tests.test_export_pdf tests.test_export_fonts tests.test_board_export tests.test_schedule_export_history tests.test_report_export -q`：33 项通过。`test_report_export.py` 为 pytest 函数，另用 `python3 -m pytest tests/test_report_export.py -q` 实际执行 7 项并通过，不把 unittest 的导入当成该文件的验证。
- `python3 -m unittest tests.smoke_board_print -q`：7 项通过，展示板打印回归无影响。
- `node --test tests/app/*.test.mjs`：675 项通过，0 失败／跳过。Node 输出既有 MockTimers 实验性警告，不影响通过结果。
- `python3 tests/check_ui.py`：五项全仓违规计数均为 0；`python3 tests/check_contrast.py`：58 组全部达标。
- `python3 tests/app/run_browser.py`：38 项通过、0 失败。
- `python3 tests/visual/run.py --ref HEAD --pages schedule --out /root/.hermes/cache/scratch/omrs-single-left-visual`：调度默认页浅深主题 × 桌面／手机共 4 组前后截图，差异 0／4，页面脚本错误为零。默认页未打开导出面板，因此该结果只证明周边页面不变，不冒充单栏主诉求验证。
- 聚焦纸面前后比较：用同一合成题面，旧三份 A4 模板取自开工基线 `47d65f6`，新模板取当前工作区；真实 Chromium 生成两套 HTML、PDF 和打印态截图。题号完整一致，所有栏和题图宽度从 745.6875px 变为 348.84375px，两套均 0 错误／0 切穿告警。视觉差异仅为左侧内容缩窄、换行和长图分页位置变化，右半页留白。证据：`/root/.hermes/cache/scratch/omrs-single-left-proof/`。
- 人工查看单栏面板与导出纸页截图：题目及题图限于左栏，历史图没有越出栏边；首页提醒保持通栏规则。导出面板浅深单栏截图在 E2E 证据目录。
- `python3 tests/check_docs.py --write-log-index` 已生成索引并审查差异，仅新增本任务项，开工已有归档存储项保留。`python3 tests/check_docs.py --diff HEAD` 检查 185 个文档、0 处问题；首跑提示两份文档超过 40KB，随后合并重复说明使文件回到上限内。`git diff --check` 通过。

## 未执行验证

- 未部署生产、未重启服务、未做生产题库导出，用户本次未授权生产变更。
- 未使用实体打印机、Windows Edge 或真实手机；本次验证是 Linux Chromium、真实 PDF 生成及浏览器视口模拟。
- 未跑全仓后端全量测试及其它页面全部 E2E；按导出模板与参数面板风险执行相关回归。
