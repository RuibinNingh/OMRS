# 2026-12-25 审核中心一次一项 v3.5.0

> **任务**
> - 标识：review-focus
> - 状态：已交付

## 背景

用户原话：「我感觉审核页的UI布局还是不行 假设一个请求发过来,用户还是可能搞不明白」「首先是,录入信息纷繁复杂,用户不能抓住重点 其次,实际上接到一个请求我需要手动选择那个,不然我还看不到 你设计一个UI方案给我看看」。看过两版样稿后确认第二版：「1.可以 2.可以 做完一版先上生产我看看再决定要不要合main和提交GitHub」（1 指全部请求类型都按此改，2 指其它页面的提示卡）。

执行者 Claude Code，完整模式。基线为 `main` 的 `7805dbc`（v3.4.0），在独立 worktree 的分支 `claude/review-focus` 开发。授权范围是部署生产供用户查看；合并 `main` 和推送 GitHub 未授权。

## 行为变化

- 待审核没有常驻列表：进入页面直接打开第一项，处理完自动打开下一项，空着时新请求自己出现，正在看的内容不被顶掉。全部请求从右上角「1 / 8」展开。
- 每类请求统一为一句问话、左右对照、底部后果说明和「不要 / 改一下 / 主按钮」。编号、版本和身份收进折叠区。
- 新题先看只读对照，「改一下」进入编辑器；待框选的草稿直接打开编辑器，框完保存后仍留在编辑器。
- 筛选、刷新、清理收进「⋯」，勾选只在批量审核出现。
- 其它页面收到新请求时，右下角合并成一张提示卡，「去看看」直达。
- 审核页的操作提示停在决定按钮上方，不挡住下一项的按钮。
- `/api/ai-review/items` 的草稿行新增 `excerpt`；问题类审批预览新增 `target_question_id` 或 `problem_title`。
- 未改变：拒绝联合录入后，附带的草稿仍按原有后端规则作为单独一项留在队列。

## 影响文件

- 前端：`assets/app/features/ai-review/`（新增 `focus-view.js`、`focus-spec.js`、`focus-context.js`、`compare-view.js`、`draft-card.js`、`drafts-focus.js`、`drafts-entry.js`、`focus.css`，其余为改写与清理旧规则）、`assets/app/domain/review-notice.js`、`assets/app/main.js`、`assets/app/styles/index.css`。
- 后端：`omrs/ai_review.py`、`omrs/problem_review.py`。
- 版本：`omrs/version.py`、`omrs_dashboard.html`、`README.md`、`AI/README.md`、`AI/changelog.md`。
- 文档：`AI/frontend/ai-review.md`、`AI/frontend/shell.md`、`AI/frontend/architecture.md`、`AI/frontend/design-system.md`、`AI/ai-review.md`、`AI/api.md`、`AI/api/extensions.md`、`AI/problems.md`、`AI/data.md`、`AI/environment.md`、`AI/optimization.md`。
- 测试：新增 `tests/app/ai-review-focus.test.mjs`、`tests/e2e/ai_review_focus.py`；`tests/test_ai_review.py`、`tests/test_problem_store.py` 各加一项；审核相关端到端脚本、`tests/e2e_navigation.py` 与 `tests/visual/run.py` 改用新的切题和编辑入口。

## 已执行验证

均在隔离的临时 Vault 与随机端口运行，已从环境去掉 `OMRS_SYSTEMD_SERVICE`。

- `node --test tests/app/*.test.mjs`：534 通过。`tests/app/run_browser.py`：38 通过。
- `tests/check_ui.py`：0 处问题；`tests/check_contrast.py`：66 组，0 组不达标。
- Python 单测全量 1179 项：首次以普通账号运行有 29 项失败，第二次以 root 运行但设了私有 `TMPDIR`，有 17 项失败。前者缺 Playwright 且无权写 root 的上传暂存目录，后者是该 `TMPDIR` 使 Chromium 启动即崩溃。去掉 `TMPDIR` 后，涉及的 7 个模块共 60 项复跑全部通过，其余各项在 root 那次已通过。
- 新增 `tests/e2e/ai_review_focus.py`：47 项通过，覆盖 8 类请求、320／390／1024／1440 四种宽度、自动打开、新请求不顶替、双击同意、清空、空页面到达和其它页面提示。
- 端到端最终代码复跑：`drafts`（连续两次，各 79）、`assistant` 47、`ai_review` 54、`ai_review_refresh` 56、`ai_review_workbench` 39、`ai_review_mosaic` 45、`ai_review_batch` 37、`drafts_blocks` 59、`assistant_review` 34、`assistant_permissions` 27、`entry_jobs` 28、`question_workflow` 14、`question_svg` 20、`mcp_review_sessions` 17、`math_delimiters` 22 全部通过；`ai_review_entry`、`drafts_p4`、`problems`、`p4_tools`、`runtime_history` 退出码 0。
- 提示条位置调整前已通过、之后未再跑：`mcp` 39、`mcp_draft_svg` 27、`label_plans` 19、`zuoyebang` 126、`assistant_p3` 23，以及 `create`、`shell_router`、`ai_dock`（退出码 0）。
- `tests/visual/run.py --ref 7805dbc --pages ai-review` 分别用提案和草稿详情对比，页面脚本错误均为无。提案详情差异桌面 4.6%–5.5%、手机 43.8%–44.6%；草稿详情桌面 5.9%–19.2%、手机 60.3%–65.4%。差异来自本次重做：左侧列表撤下、详情换成单张卡片、手机由列表改为直接显示请求。

过程中由测试发现并修正的问题：框选草稿保存后会被切回只读卡片；操作成功的提示条盖住下一项的同意按钮，鼠标停在上面时不消失。

## 未执行验证

- 生产环境的真实请求：上次只读检查时生产没有待审项，部署后先看到空状态，要等新请求到达才能看到新卡片。
- 真机触屏未验证，手机结果来自 390px 与 320px 的无头浏览器。
- 除审核中心外的页面没有做前后截图对比。
