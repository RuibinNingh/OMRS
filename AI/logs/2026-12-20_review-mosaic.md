# 2026-12-20 审核中心拼接式批量审核与本机实测

> **任务**
> - 标识：review-mosaic
> - 状态：已交付

## 背景

用户原话

- 「帮我重设计审核中心的UI 面对各种各样的类型 如何设计呈现形式 以及交互流程 先打草稿」
- 「视觉效果做的再简洁一些 纷繁复杂导致抓不住重点 还有简洁保证易懂」（两次）
- 「批量审核改一下,看看能不能创新的排版 比如多块拼接,采用精简化的布局,精细,并且排布紧密,传达信息密度高」
- 「可以,那做成OMRS页面实测我看看,不弄生产」

Codex 完整模式。在独立工作树 `codex/omrs-review-mosaic` 实现，基线 `1c49fef3a9a2233e7aa84354a552dcf1364227b0`，沿用 v3.2.0。属于独立界面任务，无需要续作的执行计划。

## 行为变化

- 「录入 → 审核中心」保留逐项编辑。待审队列可快速勾选，点「批量审核」进入独占的拼接页。图题展示题图、题干和答案，文字短题自动收紧，改题提炼前后差异，标记、反馈、计划和错因展示实际影响。默认零勾选，点块选择，右上角放大，清单与拼接共用选择。退出时尽量回到原单项。
- 每页 12 项，最多并发 3 个详情请求。换页及后台刷新保留选择顺序和勾选时的版本。核对前和执行前各自重读。至多 6 项默认展开，更多项目折叠显示摘要。可展开来源原图，整批标记方案保持只读并独立分页。联合录入和待框选草稿单独处理，停用等操作要求确认后果。
- 使用既有审批和草稿入库接口，无新增后端路径。保留同目标保护、响应丢失后只读核实、失败项留选、按真实回执显示完成或等待状态。单项和批量预览仅对匹配的新附件引用使用占位，不修改入库正文。
- `python3 tests/e2e/ai_review_mosaic.py --preview` 启动可实操的临时题库。另提供合成数据离线只读 HTML、真实 Chromium 操作录屏及图证，均在仓库外。

## 影响文件

按 `git diff --name-status 1c49fef` 复核。以下前端文件以 `assets/app/features/ai-review/` 为相对目录。

- 新增 `mosaic.js`、`mosaic-navigation.js`、`mosaic-summary.js`、`mosaic-view.js`、`mosaic.css`、`proof-view.js` 和 `proof.css`，负责布局、加载、导航、摘要和只读核对。
- 修改 `index.js`、`keyboard.js`、`view.js`、`review.css`、`batch.js` 和 `batch-view.js`，处理编辑器切换、快捷键、选择、复核和结果。修改 `state.js`、`change-view.js`、`label-plan-view.js`、`operation-view.js` 和 `preview-view.js`，共享附件与各类型预览。
- `assets/app/styles/index.css` 加载两份样式，`assets/app/styles/shell.css` 保证窄屏审核角标可见。
- 新增 `tests/app/ai-review-mosaic.test.mjs` 和 `tests/e2e/ai_review_mosaic.py`，扩展 `tests/e2e/ai_review_batch.py`。同步 `README.md` 及 `AI/frontend/` 的 `ai-review.md`、`architecture.md`、`design-system.md`、`shell.md`，新增本日志并由脚本生成 `AI/logs/log.md`。

## 已执行验证

所有实例使用临时 Vault、本机随机端口，启动前去掉 `OMRS_SYSTEMD_SERVICE`、`OMRS_BOXDETECT_CONTROL` 和 `OMRS_TEST_CDP_URL`。模拟数据由本地提案、草稿和助手送审入口生成，不连接模型。仓库外证据目录 `/mnt/data/work/live-mosaic/`，交付文件 `/mnt/data/omrs-review-evidence.zip`。

- `python3 tests/e2e/ai_review_mosaic.py` 45 项通过。核实初始不勾选、保护未保存输入、同版轮询不重复读、浅深主题 320/390/760/1024/1280/1440px、紧凑密度、手机滚轮与返回、清单、大图、联合录入、停用确认、反馈及改题。真实提交 1 份新题、1 项改题和 1 组反馈，待审数 8 → 5，核对题库文件、草稿终态及 3 条反馈回执。证据 `mosaicOK/`。
- `python3 tests/e2e/ai_review_batch.py` 36 项通过。实际核对原图、提交局部裁图、模拟丢响应、同目标跳过、版本冲突、32 条草稿另加待框选项、三页来回勾选、13 项折叠和快照之后新提交的隔离。证据 `review-final-ai_review_batch/`。
- 分别执行 `python3 tests/e2e/<脚本>.py`。审核相关 `ai_review` 50、`ai_review_workbench` 39、`ai_review_refresh` 56、`ai_review_entry` 46、`assistant_review` 34、`drafts` 78、`drafts_blocks` 59、`entry_jobs` 24、`question_workflow` 13、`mcp_draft_svg` 27、`label_plans` 18 项通过。`drafts_p4` 通过，脚本未报告分项总数。外壳相关 `shell_router` 51、`ai_dock` 18、`entry_quality` 30、`catalog` 26、`settings` 80 项通过。
- `python3 tests/check_ui.py` 0 处问题，`python3 tests/check_contrast.py` 74 组全部通过，`python3 tests/app/run_browser.py` 38 项通过，`node --test tests/app/*.test.mjs` 516 项通过。`python3 -m unittest tests.test_ai_review tests.test_ai_review_http tests.test_ai_review_mcp tests.test_agent_review tests.test_label_plan_review tests.test_ui_gates tests.test_web_assets tests.test_asset_cache` 90 项通过。
- `python3 tests/visual/run.py --ref 1c49fef` 默认 48 组无差异。加 `--pages ai-review` 的正式改题对比，浅色桌面 3.662%、深色桌面 3.925%，来自批量入口增加图标、复选框收紧、去掉重复说明、追溯区域收起及后续字段上移。浅色手机 16.038%、深色手机 16.243%，同一组说明区在单列中缩短，后续差异卡与底部决定条随正文上移。证据 `visual-final/`、`visual-final-review/`。
- 另加 `--pages ai-review --review-kind draft` 对比草稿。浅色桌面 0.154%、深色桌面 0.404%，仅批量按钮与队列勾选框变化。浅色手机 0.174%、深色手机 0.179%，仅页头按钮及相邻操作位置变化。八组专项截图无脚本错误、横向溢出和小目标。证据 `visual-final-draft/`。批量模式额外在基线与当前版加载同一组八项示例，分别勾选同样三项，截图见 `compare/`。
- 首轮实测发现新 SVG 未入库引用会请求不存在的附件，手机摘要会截断改后值，1024px 的复选框命中区偏小，已修正并重跑。跨页测试初次断言早于原生折叠事件，改为等待相应详情实际出现。手机返回时平滑滚动引起短暂跳位，改为立即恢复并核对焦点。UI 纪律初查发现硬编码格缝及未登记视口断点，分别改用间距 token 和导航容器查询，相关 Python 门禁首轮 1 项失败后全量重跑 90 项通过。
- 实际运行 `--preview`，通过打印的回环地址进入八项待审，单项入库后降至七项，Ctrl+C 正常退出。离线 HTML 在禁网 Chromium 中操作，零外部请求、零脚本错误，核对页提交禁用。使用独立临时副本验证代码可应用到并行工作快照 `14fe537`，在该快照上 UI 0 问题、对比度 66 组、审核 Node 40 项、拼接浏览器 45 项均通过。

- 禁网触控模拟另逐一打开八种详情，七项全选和逐项展开可用，确认停用后仍禁止离线写入。`ffprobe` 核对真实操作录屏为 1440×900、H.264、28.44 秒，抽帧检查进入批量、勾选、放大、执行和结果。图证 ZIP 已校验全部文件及报告的图片引用。
- `git diff --cached --check` 通过。`python3 tests/check_docs.py --write-log-index` 后以 `python3 tests/check_docs.py --diff 1c49fef` 核对 180 份文档，0 问题。并行工作快照 `14fe537` 增加了图谱日志，原基线补丁在其上只有自动索引上下文不适用。独立临时树保留该日志并重新生成索引，文档检查 182 份通过，单独生成相应补丁并通过 `git apply --check`。

## 未执行验证

依用户要求未连接生产端口、真实题库或线上模型，未改生产配置，未操作 systemd、重启、推送或合入主分支。移动端使用 Chromium 视口，未在实体手机或 Safari 上验证。未跑与本次前端改动无关的全部 Python 和端到端用例。
