# 验证与离线演练执行清单（2026-12-01）

执行者：Codex 主代理统一调度，子代理按 plan.md 第4.2节交付专项结果；运行模式：完整模式。本文件是 plan.md 第9节的命令与证据清单；先通读 plan.md 与 spec-ui.md，契约冲突以 plan.md 为准。

## 1. 环境与短开工

以下命令均在 worktree，主代理串行调度浏览器任务。既有临时解释器失效时新建临时venv并补齐测试依赖，不修改生产环境或为此询问用户。真实模型冻结材料未提供时只记未运行，不扩展本任务。

```bash
cd /root/workspace/apps/OMRS-mastery-value
unset OMRS_SYSTEMD_SERVICE OMRS_BOXDETECT_CONTROL
git status --short
git log --oneline -15
MV_VISUAL_REF=ab7883e
MV_OUT=$(mktemp -d /tmp/omrs-mastery-value-exec-XXXXXX)
MV_PY=/tmp/omrs-mastery-value-resume-j33lwoq7/venv/bin/python
"$MV_PY" -c 'import playwright, PIL, pytest, segno'
"$MV_PY" -m unittest tests.test_mastery_value_baseline -v
```

若旧MV_PY不存在：用 `python3 -m venv --system-site-packages "$MV_OUT/venv"`，将MV_PY设为其bin/python，按实际缺项安装测试依赖；现有环境此前仅缺segno==1.6.6。证据目录与解释器写进progress，后续各阶段复用。不要重复跑完整阶段0。

## 2. 每个切片的相关门禁

阶段1：完整后端、固定选题／新增公式重放专项，以及数据、反馈、调度、助手／MCP的相关现有浏览器路径；命令中的unittest已包含新增test_*.py。

```bash
"$MV_PY" -m unittest discover -s tests -p 'test_*.py' -q
"$MV_PY" tests/run_gates.py --ref "$MV_VISUAL_REF" --only e2e-adaptive_schedule,e2e-feedback,e2e-schedule,e2e-mcp,e2e-assistant --out "$MV_OUT/stage1-browser"
"$MV_PY" tests/check_docs.py --diff HEAD
```

阶段2：Node全量、组件、UI／对比度、题库／目录／复盘／反馈／练习／展示板／助手相关E2E、综合数据口径，以及固定选题；新脚本由阶段2实现，不是假设已经存在。

```bash
node --test tests/app/*.test.mjs
"$MV_PY" tests/app/run_browser.py
"$MV_PY" tests/check_ui.py
"$MV_PY" tests/check_contrast.py
"$MV_PY" tests/run_gates.py --ref "$MV_VISUAL_REF" --only e2e-questions,e2e-catalog,e2e-data,e2e-feedback,e2e-instant,e2e-instant_workspace,e2e-board,e2e-assistant,e2e-mcp --out "$MV_OUT/stage2-browser"
"$MV_PY" tests/e2e/mastery_value.py --stage data --out "$MV_OUT/stage2-data"
"$MV_PY" -m unittest tests.test_mastery_value_baseline -q
"$MV_PY" tests/check_docs.py --diff HEAD
```

阶段3：三页专项和四宽度综合主路径、Node／组件／UI／对比度、固定选题；再做以同一夹具驱动的前后视觉。若修改现有同步等待，重跑错因布局并保留首次失败证据。

```bash
node --test tests/app/*.test.mjs
"$MV_PY" tests/app/run_browser.py
"$MV_PY" tests/check_ui.py
"$MV_PY" tests/check_contrast.py
"$MV_PY" tests/run_gates.py --ref "$MV_VISUAL_REF" --only e2e-schedule,e2e-dashboard,e2e-questions,e2e-reflection_layout --out "$MV_OUT/stage3-browser"
"$MV_PY" tests/e2e/mastery_value.py --stage full --out "$MV_OUT/stage3-ui"
"$MV_PY" tests/visual/run.py --ref "$MV_VISUAL_REF" --out "$MV_OUT/stage3-visual"
"$MV_PY" -m unittest tests.test_mastery_value_baseline -q
"$MV_PY" tests/check_docs.py --diff HEAD
```

每个提交前都复核 `git diff --name-status`、`git diff --check`，写映射文档、执行日志、progress，运行 `tests/check_docs.py --write-log-index`；改路由则先write-routes。这里的“提交门禁全绿”指本阶段必跑且与改动相关的门禁，不要求每个小切片重复整套78组。新增失败、依赖变化或实际风险可扩大验证；已有通过项不机械重复。

## 3. 最终门禁与离线工具

```bash
"$MV_PY" tests/run_gates.py --ref "$MV_VISUAL_REF" --upgrade-ref 17d6d84 --out "$MV_OUT/final-gates"
"$MV_PY" tools/schedule_sim/simulate.py --check
"$MV_PY" tests/mastery_value_offline.py --synthetic --reference-ref "$MV_VISUAL_REF" --date 2026-12-05 --out "$MV_OUT/offline-synthetic"
"$MV_PY" tests/mastery_value_offline.py --source-vault /root/workspace/apps/OMRS --reference-ref "$MV_VISUAL_REF" --out "$MV_OUT/offline-production-copy"
"$MV_PY" tests/check_docs.py --write-log-index
"$MV_PY" tests/check_docs.py --diff "$MV_VISUAL_REF"
```

离线工具是阶段4拟新增，必须实现上述CLI：两个数据来源互斥；--source-vault仅作为只读源，不能将它传给OMRS业务helper；未传--date时在快照开始时捕获一次上海业务日，新旧进程都使用该日。输出checks.json、原链前缀／审计比较、投影比较、推荐比较、最低掌握度20题与日志路径；临时克隆与随机端口可追溯，退出时清理进程。工具先通过合成演练，才读取真实源。

final-gates默认收录新综合E2E；其默认必须是full，不得因工具默认参数漏掉新UI。若最后全量门禁失败，保存原结果、修复后用--only复跑受影响项；只有实际修改范围扩大时才重跑其它项。不用改--upgrade-ref来逃避旧兼容夹具。

## 4. 截图、手工路径与未执行项

原改前图已在 progress 给出的证据目录。新增证据按 `before|after/<页面>-<主题>-<宽>x<高>.png` 和 `ui-metrics.json` 保存；报告记录业务日、夹具、请求参数、可见UID、尺寸、脚本错误和溢出。旧目录丢失时，从ab7883e重建指定夹具并拍图，不要求用户上传或再批准。

主路径为：题库掌握度升序，新题与低掌握可辨→详情看真实掌握度、价值和次要记忆预测→安排复习看组成、理由与折叠挑题→生成一个计划→提交低分答错和高分答对反馈→回题库验证状态与排序→检查复盘、目录、即时练习、展示板、助手／MCP的口径。另验证手动勾选、取消、折叠筛选、空题量与超额完成。

实体iOS／Android不可用时记录未执行的输入缩放、地址栏、安全区、软键盘与触摸感受；Chromium四宽度只能证明浏览器布局与交互，不冒充真机结果。真实模型／付费接口未测试时说明边界，不因这些非本地主线项中断四个切片。
