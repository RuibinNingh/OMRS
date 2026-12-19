# 2026-12-19 作业帮手机与桌面 UI 简洁重设计（v3.1.2）

> **任务**
> - 标识：zuoyebang-ui
> - 状态：已交付

## 背景

用户原话：「认真重设计一下手机端和 PC 端作业帮 UI 的交互，目前存在冗余的情况」「开始应用此UI」。第一轮由 Codex（完整模式）在 `21affcc` 上实现，以暂存改动留在工作区，未提交。用户查看预览后否决：「这改的不行啊，我本来就想着手机版和电脑版的UI有点不够简洁，看起来很繁杂，这个设计不好，你来设计一个新的，给我预览图片」。Claude Code（完整模式）重新出设计稿并按静态预览图实现。用户确认：「"题解"改成识别结果，就这样，可以上线生产，版本+0.0.1」。本日志覆盖同一任务未提交的第一轮记录，最终交付以本轮为准；生产部署见 `2026-12-19_zuoyebang-ui-deploy.md`。

## 行为变化

- 桌面：页头只留标题、服务状态圆点、「记录」（抽屉）和「换图 ⌄」（拍照、上传、粘贴）。左栏原卷卡片头为题数／已选数和显示题框、调整题框、画框；题号列表取消，题框左上角圆形序号即勾选框。右栏结果头一行含切题、「结果 1 2 3」、「录入默认用结果 1」、状态徽标和「⋯」（HTML、放大、比例、渲染记录与来源）。题目与答案并排，点图放大。录入条为「录入本题 / 已选 N 题 · 全选 · 去审核中心 / 加入录入（N）」。
- 手机：页头只有「原卷 / 识别结果」切换与「⋯」（拍照、换图、粘贴、记录、服务）。识别结果纵向排列题目与答案；原卷点题框切回该题结果；录入条固定在底栏上方，只含「录入第 N 题」和「加入录入」。零定位自动画框时切到原卷。
- 取消第一轮的「更换候选」菜单、「查看原卷／返回题解」按钮和候选题干摘要。业务契约（按位置提交、首个候选入库、画框、调整题框、恢复）不变。

## 影响文件

- `assets/app/features/zuoyebang/zyb-view.js`：重写页头、原卷卡片、序号勾选框、结果头、预览、录入条与渲染记录视图。
- `zyb-menus.js`（新增）：换图／更多／结果菜单与记录、渲染记录抽屉。`zyb-responsive.js`：手机「原卷 / 识别结果」切换。`zyb.js`、`index.js`、`zyb-state.js`、`zyb-paper.js`：动作接线、去掉候选菜单状态、序号用 adoptedStyleSheets 定位。`zyb.css`：整份重写并删去失效规则。
- 测试：`tests/app/create-zyb.test.mjs`、`tests/e2e/zuoyebang.py`、`zuoyebang_paper.py`、`zuoyebang_mobile.py`、`entry_jobs.py` 按新交互改写并新增断言；`tests/visual/run.py` 的作业帮合成夹具沿用第一轮。
- 文档与版本：`AI/frontend/zuoyebang.md`、`AI/frontend/architecture.md`、`AI/environment.md`、`AI/changelog.md`、`README.md`、`AI/README.md`、`omrs/version.py`、`omrs_dashboard.html` 升到 v3.1.2。

## 已执行验证

- 设计稿：静态 HTML 原型渲染桌面浅／深、手机识别结果／原卷／菜单五张图，用户确认后实现。
- `node --test tests/app/*.test.mjs` 636 项通过；`python3 tests/app/run_browser.py` 38 项通过；`check_ui.py` 0 处问题；`check_contrast.py` 58 组通过。
- `python3 -m unittest discover -s tests -p 'test_*.py'` 1208 项通过（190 秒）。
- `tests/e2e/zuoyebang.py` 126/126 通过（含题框与手机专项，320/390/1024/1440 浅深八档审计无横溢、行内样式和小目标）；`entry_jobs.py` 1440px 24/24、`OMRS_ENTRY_VIEWPORT=390` 27/27；`zuoyebang_service.py` 25/25。
- 过程中发现并修复：画框列表类名遗漏；手机零定位画框停在识别结果看不到原卷；序号用元素样式定位触发行内样式审计，改为独立样式表；1440×900 右栏溢出 4px 产生无效滚动条，预览框高度扣减由 330px 调为 344px。滚轮断言改为「可滚动或一屏放得下」。
- `tests/visual/run.py --ref 21affcc --pages zuoyebang --themes light,dark --viewports desktop,mobile`：差异浅色桌面 6.75%、深色桌面 27.05%、浅色手机 45.25%、深色手机 65.87%，页面脚本错误为零。差异来自本次目标改动：桌面候选卡变为序号切换、题框序号、页头精简；手机页头改切换栏、题目答案纵排、录入条精简；深色差异另含题框描边改为 fg-3。

## 未执行验证

- 未在实体手机上操作摄像头与触摸画框；手机路径由 Chromium 390/320px 与 fake-device 摄像头覆盖。
- 未运行全量 `tests/run_gates.py` 与其它页面的 E2E；本次只改作业帮前端与版本号，相关页面专项已全部重跑。
