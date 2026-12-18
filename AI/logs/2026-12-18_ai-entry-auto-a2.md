# 2026-12-18 自动录入：A2 作业帮页选题与 A3 审核中心

> **任务**
> - 标识：ai-entry-auto-a2
> - 状态：已交付

## 背景
执行计划 `AI/plans/ai-entry-auto/exec-2026-12-18.md` 的 A2、A3。用户原话：「如果识别到多题应该让用户选择需要录入的题目，这步走作业帮」「只有一题跳过，搜不到让用户画，放到后台任务后就让用户在审核中心确认」「如果有多候选的话取第一个，审核可以换，然后最好是搭配原图，当然是截出来的题目」。Claude Code 本机完整模式，基线 c78fb4a（A1）。

与执行说明的偏差（目标与契约不变）：
- A2、A3 在同一工作区交替实现，合为一个提交；分期表分别登记。
- 候选标题渲染从 `features/zuoyebang/zyb-text.js` 移到 `domain/zuoyebang-title.js`，因为审核中心也要用，而页面之间禁止互相导入（R7）。原文件的正文源码／预览编辑随识别窗口一并删除。
- 画框模式下作业帮返回的题框改为被动参照（不接收指针）：合成试卷的三个题框几乎铺满全图，原设计「点题框切换勾选」会让用户无处起笔；勾选统一走题号旁的勾选框。

## 行为变化
- 作业帮页：题号前加勾选框，录入条提供「勾选本题／全选／去审核中心／加入录入（N）」；「画框」模式在原图上拖出漏识别的题，自动勾选；只有一道有结果的题时搜完自动加入录入；零定位零候选时自动进入画框模式。预览时选中的候选随题提交。页内识别窗口、入库表单、「原图」保留入口、标记与加板入口全部移除，Enter 改为提交已勾选的题。
- `POST /api/zuoyebang/commit` 路由移除；`commit.py` 保留旧预留恢复，在 `AI/optimization.md` 登记下版删除。
- 审核中心：来源筛选与标签增加「自动录入」（后端 `source=entry`）；待审核队列顶部显示录入任务（进行中、失败，可重试／忽略）；自动录入草稿详情顶部显示原图截图与候选列表，可换候选，完成自动刷新，并提示被保留的人工修改。
- 换候选后来源图只保留原图截图、新候选渲染图与保留块引用的旧图。

## 影响文件
- 前端：M `assets/app/features/zuoyebang/{zyb.js,zyb-view.js,zyb-state.js,zyb-paper.js,zyb-restore.js,index.js,zyb.css}`；D `zyb-dialog.js`；R `zyb-text.js` → `assets/app/domain/zuoyebang-title.js`；A `assets/app/features/ai-review/entry-view.js`；M `ai-review/{index.js,drafts.js,drafts-view.js,draft-actions.js,state.js,view.js,drafts.css,workbench.css}`。
- 后端：M `omrs/http/registry.py`、`omrs/http/zuoyebang.py`、`omrs/ai_review.py`、`omrs/entry_jobs.py`。
- 测试：A `tests/e2e/entry_jobs.py`、`tests/e2e/entry_review.py`；M `tests/e2e/zuoyebang.py`、`zuoyebang_paper.py`、`zuoyebang_mobile.py`、`tests/app/create-zyb.test.mjs`、`tests/test_entry_jobs.py`、`tests/run_gates.py`；D `tests/e2e/zuoyebang_dialog.py`、`zuoyebang_text.py`；R `tests/app/zyb-text.test.mjs` → `zuoyebang-title.test.mjs`。
- 文档：`AI/entry.md`、`AI/zuoyebang.md`、`AI/frontend/zuoyebang.md`、`AI/frontend/ai-review.md`、`AI/ai-review.md`、`AI/frontend/architecture.md`、`AI/frontend/design-system.md`、`AI/api.md`、`AI/README.md`、`AI/optimization.md`、`AI/routes.md`（脚本生成）、根 `README.md`、`AI/plans/ai-entry-auto/progress.md`；本日志。

## 已执行验证
均在项目虚拟环境、临时 Vault、随机高端口下执行，已去掉 `OMRS_SYSTEMD_SERVICE`。
- 单测 `unittest discover -s tests`：1192 OK（`tests/test_entry_jobs.py` 新增来源图断言）。
- `node --test tests/app/*.test.mjs`：635/635 通过；`tests/app/run_browser.py` 退出码 0。
- `check_ui.py` 0 问题；`check_contrast.py` 0 不达标。
- E2E：`zuoyebang.py` 113/113；`entry_jobs.py`（含 `entry_review`）23/23；`ai_review_workbench.py` 39/39；`ai_review.py` 49/49；`drafts.py` 78/78；`ai_review_entry.py` 46/46。`zuoyebang_paper.py`、`zuoyebang_mobile.py` 是 `zuoyebang.py` 导入的辅助模块（`run_gates.py` 排除单独运行），其画框、截取像素与手机端检查已计入上面的 113 项。
- 视觉对比 `tests/visual/run.py --ref c78fb4a --pages create,ai-review`：8 张截图差异为 0，无页面脚本错误。夹具里没有自动录入草稿，也没有作业帮会话，所以这两处新界面由上面的 E2E 截图覆盖（1440、390 宽度均无横向溢出）。
- `check_docs.py --diff HEAD` 退出码 0（先运行 `--write-routes`）。

## 未执行验证
- 没有连接真实作业帮服务：E2E 用合成网关，真实返回的题框精度和多候选排序没有实测。
- 未部署生产，也未重启 `omrs.service`；生产部署须由用户另行授权。
- 完整的视觉回归只跑了 `create`、`ai-review` 两页，其余 10 页本次未改动，没有跑。
