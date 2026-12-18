# 2026-12-17 作业帮原生搜题体验与 AI 结果确认（v2.20.0）

> **任务**
> - 标识：ux-pwa-redesign-p2
> - 状态：已交付

## 背景

用户原话：「关于作业帮，做的和原生搜题体验差不多就行，无非就是加一个添加到错题本的功能，注意，AI 识别也是需要审核的，到时候做一个类似确认的功能，展示 AI 结果，需要多费心思的是电脑端作业帮体验，现在直接执行，版本号加上 0.1，直接做好，然后给预览图片」。

所属计划 `AI/plans/ux-pwa-redesign/`（P2）。本轮要求取代了同日规划的 `exec-2026-12-17-p2-zuoyebang-auto.md`（后端自动识别流水线）：已改 `plan.md` 的 U8、§3.4、§4、§5、§6，并在 `progress.md`「计划变更」登记。

运行模式：Claude Code，完整模式工作区。基线 `abb2157`（v2.19.0）。开工时工作区只有同日规划任务的未提交文档（`AI/plans/ux-pwa-redesign/`、规划日志、`AI/plans/README.md`、`AI/logs/log.md`），本任务保留并在其上继续。

改版前在隔离实例截图（临时 Vault、随机端口、合成作业帮网关与合成 AI），确认的问题有：
- 搜题后上传区仍占大块位置；
- 候选卡片显示 `$AB=AC=5$` 这类公式源码；
- 默认不选任何候选，右侧整块空白；
- 确认按钮压在预览底部。

## 行为变化

版本 v2.20.0，只改前端，后端作业与 `POST /api/zuoyebang/commit` 契约不变。

- **取图即搜**：选图、拖入、粘贴或拍照后，服务已就绪时直接搜题；未就绪时保留图片，显示「开始搜题」。取图前未选图时不再显示灰掉的搜题按钮。
- **自动打开首题**：搜题完成或从历史打开搜索记录时，自动选中第一个有候选位置的第一个候选并生成预览。
- **两阶段布局**：根节点 `data-stage` 分 `empty`（单列居中取图区）和 `result`。`result` 阶段取图入口收进页头「拍照／换一张／粘贴」。
- **桌面结果页**：大于1160px时左原图与题号、右结果两栏各自滚动。右栏依次为：
  - 题号导航（上一题／下一题）；
  - 「结果 1／2／…」卡片，标题公式经共享渲染器显示，图片缩写为占位符，上游 HTML 转义；
  - 「原图」卡片；
  - 题目与答案：结果栏内容宽度至少680px时并排（容器查询），否则标签切换；
  - 底部吸附确认条。
  快捷键：←／→ 切题，1–9 选结果，Enter 加入错题本。
- **加入错题本**：确认条按状态显示「加入错题本」「确认 AI 识别结果」「查看已加入的内容」，加入后可「继续下一题」。确认窗改名「确认 AI 识别结果」，两区标题旁有 AI 结论徽标，提交按钮为「确认加入错题本」。AI 识别仍在打开确认窗时启动，人工确认后才创建题目。
- **手机**：单列，记录移到结果之后，页头隐藏「粘贴」；确认条压成一行；服务菜单相对工具条左对齐，避免越出屏幕。

## 影响文件

- 前端：
  - `assets/app/features/zuoyebang/zyb-view.js`：新增 `stageOf`、`toolbarView`、`titleHtml`，重写 `roots`、`queueView`、`candidatesView`、`previewView`、`confirmView`，确认窗正文增加 AI 徽标；
  - `zyb.js`：选图自动搜题、`autoPick`、`step`、`nth`、`retake`、`pick`、阶段标记；
  - `zyb-dialog.js`：确认窗文案与步骤；
  - `index.js`：新增动作 zybPrev、zybPick、zybRetake 和快捷键；
  - `zyb.css`：两阶段布局、双栏滚动、容器查询、结果卡片、手机确认条与菜单。
- 版本：`omrs/version.py`、`omrs_dashboard.html` 侧栏、`README.md`（两处版本与作业帮用法）、`AI/README.md`、`AI/changelog.md` 顶部 v2.20.0。
- 文档：`AI/frontend/zuoyebang.md`（§1–§3、§5）、`AI/zuoyebang.md`（§2、§4）。
- 计划：`AI/plans/ux-pwa-redesign/plan.md`、`progress.md`、`exec-2026-12-17-p2-zuoyebang-auto.md`（标注已取代）、`AI/plans/README.md`。
- 测试：
  - `tests/app/create-zyb.test.mjs`：新增 3 项；
  - `tests/e2e/zuoyebang.py`、`zuoyebang_dialog.py`、`zuoyebang_paper.py`、`zuoyebang_gateway_integration.py`、`zuoyebang_service.py`：断言随新流程更新。

## 已执行验证

均在临时 Vault、随机端口、合成作业帮网关与合成 AI 下运行。浏览器用 `/tmp/omrs-pw-venv`（Playwright＋Chromium），系统 `python3` 没有 Playwright。

- `node --test tests/app/*.test.mjs`：684/684。
- `python3 tests/app/run_browser.py`：38/38。
- `python3 tests/check_ui.py`：0 处问题；`python3 tests/check_contrast.py`：58 组，0 组不达标。
- `tests/e2e/zuoyebang.py`（含 paper、dialog、text、mobile 子脚本）：
  - 第一次 109 项通过后，在「light/390账号记录菜单在视口内」失败：手机页头新增按钮后服务菜单越出屏幕左缘；
  - 修复 CSS 后重跑 159/159。
- `tests/e2e/zuoyebang_gateway_integration.py`：21/21。
- `tests/e2e/zuoyebang_service.py`：
  - 第一次因服务菜单在新的单列布局中覆盖「摄像头」按钮而点击超时；
  - 测试补按 Esc 关闭菜单后重跑 27/27，其中「连接失败保留原图但不能沿用旧网关观察搜题」验证了服务未就绪时选图不会自动搜题。
- `tests/e2e/shell_router.py`：56/56。
- 全量 `python3 -m unittest discover -s tests -p 'test_*.py' -q`：Ran 1331，failures=1、errors=15、skipped=2。
  - 原因：13 项缺 Playwright、1 项缺 segno，`test_physical_limit_and_empty_answer` 因缺渲染依赖报 render_dependency。
  - 用 venv 重跑相关模块：`test_zuoyebang` 22 项中只剩 `test_qr_cancel_blocks_late_login` 缺 segno；`test_zuoyebang_render` 13/13、`test_zuoyebang_svg` 13/13、`test_visual_diff` 2/2、`test_mcp_draft_svg` 9/9。
  - 本任务没有改后端代码。
- `python3 tests/visual/run.py --ref HEAD --pages create,dashboard --create-stage zuoyebang`：
  - 无页面脚本错误；
  - create（作业帮页）差异桌面 4.1%／8.0%、手机 34.3%／39.1%，均为取图前布局从左右两栏改为单列居中，逐图核对无其它变化；
  - dashboard 桌面 0.002%，为侧栏页脚版本号。
- `python3 tests/check_docs.py --diff HEAD`：
  - 第一次报「改了 tests/app、tests/e2e 但未更新 AI/frontend/architecture.md」，补写后退出码 0；
  - 剩两条 40KB 提醒：`README.md` 基线已有 40923 字节，`AI/frontend/architecture.md` 由 40953 增至 41080 字节，未拆分。
- 预览截图：`/tmp/zyb-work/after.py` 在隔离实例走完「取图 → 自动结果 → 加入错题本 → 确认 AI 结果 → 已加入」，桌面 1440、1920 与手机 390，浅色与深色，无脚本错误。产物在维护者本机 `~/omrs-previews/zuoyebang-v2.20.0/`，不入库。

## 未执行验证

- 真机（Android／iOS 实体摄像头、触摸手感）未测，只做了 Chromium 390px 视口。
- 真实作业帮账号与真实 AI 模型未调用，全部使用合成网关和合成模型。
- 未提交、未部署、未推送：用户未要求提交，生产部署和重启需另行授权。
- 环境缺 segno，`test_qr_cancel_blocks_late_login` 未在本机跑通；该项属后端扫码，本任务未改。
