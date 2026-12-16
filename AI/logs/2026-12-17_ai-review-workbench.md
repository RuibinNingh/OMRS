# 2026-12-17 审核中心工作台重设计

> **任务**
> - 标识：ai-review-workbench
> - 状态：已交付

## 背景

用户原话：「重新设计一下 omrs 的审核页 UI，目前处理不够灵活，结合真实场景，优化整个功能。先和我讨论」；讨论后补充：「助手读到不用设计了，真实场景主要是录入以及一些题库信息修改，当然框选现在也不好用，这次先直接实现吧，然后上线生产我看看咋样」。

据此确定范围：不做「拒绝理由回传给 AI」；主线是新题录入（MCP / 助手草稿审核与原图框选）和题库信息修改提案的审核效率；框选可用性是明确缺陷。完整模式，基线 `32018ca`（v2.18.4），开工时工作树干净。

开工前在隔离实例复现框选问题：MCP 草稿的图片块默认是整图框 0/0/1/1，整图框盖满画布并把指针当作「移动」，拖动后框不变，等于无法在 MCP 草稿上直接框选。

## 行为变化

- 版本 v2.19.0。审核中心页头合为一行（视图切换、筛选、批量审核、草稿维护、刷新）；待审核按「新题录入 / 题库修改 / 其他写入」分组，J/K、上一项 / 下一项与处理后自动推进按分组后的可视顺序。
- 队列侧栏可收起并记忆（`omrs.review.rail`），收起或 761–1160px 时改为顶部下拉选择。批量工具条只在点「批量审核」、已有勾选或批量进行中时出现，可「退出批量」。
- 原图框选：MCP 整图块显示为虚线底色、不截获指针，直接拖动即框选当前块；框后自动轮换到同图下一个待框 / 整图块；没有目标时自动新建配图块，误触（小于 8px）撤回新建块。画布上方为「题目图 N / 答案图 N」目标芯片（整图 / 已框 / 待框）及「+ 题目配图」「+ 答案配图」；下方为整页 / 适宽 / 放大三档缩放（记忆于 `omrs.review.cropZoom`）与操作提示。Delete 删除当前框，Esc 取消选择。
- 题库修改提案：每个字段一张卡，长文本给出词级行内差异和「修改后效果」渲染，差异过大回退为左右对照；列表字段显示增删芯片，标量显示「旧 → 新」。每字段可「修改」（就地编辑）、「不采纳」（写回原值，保持原文件不变）、「恢复 AI 建议」。有本地修订时主按钮为「保存并同意修改」，先 CAS 保存新版本再按新版本执行。
- 同意 / 拒绝 / 入库正常结束后提示结果并自动打开下一项；失败、冲突、部分成功留在原详情。快捷键：J/K 切换，A 同意 / 入库，R 拒绝 / 丢弃（保留确认框）；按键提示在 760px 以下隐藏。
- 后端接口与存储均未改动；逐字段不采纳完全由前端把该字段修订回 `before` 值实现。

## 影响文件

- 新增：`assets/app/features/ai-review/{change-view,diff,keyboard,queue-groups}.js`、`workbench.css`；`tests/app/ai-review-workbench.test.mjs`；`tests/e2e/ai_review_workbench.py`。
- 修改前端：`assets/app/domain/image-crop/process-canvas.js`（`passive(region)` 选项）；`assets/app/features/ai-review/` 下 `batch-view.js`、`draft-actions.js`、`drafts-block-actions.js`、`drafts-canvas-ctl.js`、`drafts-canvas.js`、`drafts-sources.js`、`drafts.css`、`drafts.js`、`index.js`、`operation-view.js`、`review.css`、`view.js`；`assets/app/styles/index.css`。
- 版本：`omrs/version.py`、`omrs_dashboard.html`、`README.md`、`AI/README.md`、`AI/changelog.md`。
- 文档：`AI/frontend/ai-review.md`、`AI/frontend/architecture.md`、`AI/frontend/design-system.md`、`AI/environment.md`。
- 既有 E2E 随新交互调整：`tests/e2e/ai_review.py`（同意 / 拒绝后自动推进，回到原项再核对追溯；保存等待改为按钮消失）、`ai_review_entry.py`（侧栏、新增答案配图、滚动容器允许 `.drf-review-content`）、`ai_review_batch.py`（先点批量审核）、`ai_review_refresh.py`（滚动容器）、`drafts.py`（MCP 全幅框改为直接画框）、`drafts_blocks.py`、`drafts_p4.py`（目标芯片与训练状态位置）。
- 本日志及 `--write-log-index` 生成的 `AI/logs/log.md` 行。

## 已执行验证

- `python3 tests/check_ui.py`：0 处问题；`python3 tests/check_contrast.py`：58 组 0 组不达标。
- `node --test tests/app/*.test.mjs`：681 / 681（含新增 6 项）；`tests/app/run_browser.py`：38 / 38。
- 相关 unittest：`test_ai_review`、`test_ai_review_http`、`test_ai_review_mcp`、`test_asset_cache`、`test_docs_gate` 共 63 项通过。
- 真实 Chromium E2E（临时 Vault、随机端口、去除 `OMRS_SYSTEMD_SERVICE`）全部通过：ai_review_entry 46、drafts_blocks 59、ai_review 49、ai_review_batch 25、ai_review_refresh 56、drafts 83、drafts_p4 24、assistant_review 34、label_plans 18、mcp_draft_svg 27、ai_review_workbench 39、assistant 59、practice 17。过程中发现并修复：恢复被误隐藏的「人工修订」按钮（标记整理修订依赖）、窄容器下来源面板与正文重叠、整页缩放 `cqh` 为 0 导致图片不可见、缩放读数 0%、1000px 正文双栏被内边距挤压。
- 视觉对比 `tests/visual/run.py --ref HEAD --pages ai-review`，operation 与 draft 两种各 4 张均有差异（operation 5.6%–32.7%，draft 7.4%–24.2%），均为预期：页头由两行合一行、队列分组标题、字段卡替换原对照表、画布目标芯片与缩放栏、草稿桌面固定高度。两轮审计脚本错误、横向溢出、小目标、内联样式均为 0。

## 未执行验证

- 生产部署未执行：当前账号 `ruibinningh` 无免密 sudo，`/root/workspace/apps/releases` 与 `omrs.service`（User=root）均为 root 所有，本会话无法创建 release 或改 systemd drop-in；未借用 docker 组绕过权限。需 root 或 Hermes Agent 按既有流程（精确 Git 归档候选、Vault 快照、切换 `10-release.conf` 并重启）部署 v2.19.0。
- 未推送 GitHub（用户未要求）。未跑全仓所有页面 E2E 与全部后端测试；未用真实手机、触屏平板或真实题库录入验证，框选手感需用户在生产上确认。
