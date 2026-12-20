# 维护者运行环境与协作配方

> **速查**
> - 职责：三类维护者的运行环境、可用工具、做不到的事，以及隔离实例、远端模拟、交付补丁的做法
> - 入口：`AGENTS.md`「维护者与运行模式」（规则）；本文件只记事实与配方
> - 不变量：能力以实测为准，每条都注明探测日期；过期或不确定的写「待确认」，不臆测
> - 必跑测试：—（环境文档；改动后运行 `python3 tests/check_docs.py`）
> - 相关：`AGENTS.md`、`AI/README.md`

## 1. 三类维护者

| 维护者 | 模式 | 源码来源 | 能做 | 不能做 |
|---|---|---|---|---|
| Hermes Agent | 完整 | 本机 Git 工作区 `/root/workspace/apps/OMRS` | 任意命令、联网、Git 提交、systemd、生产验收（须用户授权） | — |
| Codex | 完整 | 同上 | 同上 | — |
| Claude Code Web | 受限（含规划模式） | 用户上传的 `OMRS-source-sanitized-*.zip` | 本地跑全部单测、隔离实例、无头浏览器端到端、截图；写执行说明 | 联网、Git 远端、systemd、生产服务、读取 `错题/` 真实数据和 `AI/logs/` |

主站生产 Vault 为 `/root/workspace/apps/OMRS`。主站 unit 的 `10-release.conf` 选择源码归档。切换前用 `systemctl show` 与 `readlink /proc/<PID>/cwd` 核对运行目录，确认网关已使用独立项目，避免覆盖服务源码。

主机备份、发布包与回滚资料的 SSD 入口及缺盘拒写见 `AI/environment/artifacts.md`；线上源码根以有效 unit 和进程核验。

当前生产主站为 v3.2.0，提交 `c625afb`，运行目录 `/root/workspace/apps/releases/omrs-c625afb`；上一版 v3.2.0（`5178a8c`，`omrs-5178a8c`）保留作代码回退，v3.1.2（`79dc9e1`，`omrs-79dc9e1`）、v3.1.0（`cd6efa1`）、v3.0.0（`omrs-c09c86f`）、v2.20.0（`omrs-cf2615d`）及更早发布目录继续保留。当前发布证据与停服前 Vault 快照位于 SSD `/mnt/storage/archives/omrs/releases/OMRS-v331-ai-tools-ee81f7a335af/`；源码归档 `source.tar` 的 SHA-256 为 `c049d17c85a555c460ab5ae6afe8817d7bd24df1247f9442812cf369a6778d60`，快照 `vault-before.tar` 的 SHA-256 为 `ee430d864132d7ede98818924ad99af28d4e0901bd2098e3aedba1cf1fd5d232`，7 个 SQLite 数据库 `quick_check=ok`。旧快照仅用于审计，不得覆盖上线后的新数据。上一版问题图谱发布证据仍在 `/mnt/storage/archives/omrs/releases/OMRS-v320-problem-graph-0fdd39b13663/`。

主站沿用归档中的 Python 虚拟环境链接。作业帮网关是独立项目 `/root/workspace/apps/zyb-gateway`（自带 Git 历史与 `.venv`），unit `omrs-zuoyebang.service` 从该目录运行，数据在 `/var/lib/omrs-zuoyebang`；本仓库不再含网关源码。框选服务与训练环境已下线，相关数据归档在 SSD `/mnt/storage/archives/omrs/backups/OMRS-retired-data-888facf64509/`。维护账号 `ruibinningh` 有免密 sudo（2026-12-18 实测）；Vault、`/var/lib/omrs-*` 为 root 私有，读取需 sudo，项目虚拟环境亦须以 root 运行。sudo 不等于生产授权。隔离测试使用独立 Chromium，共享 CDP 9222 仅供可信本机隔离上下文。作业帮官方服务的私有数据目录独立于客户端。

主站 Web 端口 8471，回环 MCP 端口 18472，公网 HTTPS 入口为 `https://home.ruibin-ningh.top:8472`。Nginx 将 `/zuoyebang/` 代理到回环 8745。业务 API 受鉴权保护，健康端点用于就绪检查。

生产部署使用 Git 精确归档，沿用当前依赖，不打包未提交的开发改动。功能验证使用临时 Vault 和随机端口；发布前按改动范围从归档执行相关检查。实际切换前检查运行任务与恢复意图，停服保全并校验归档，再原子切换源码别名。上线后至少核对主站与网关真实目录、版本、资源及就绪；完整验收另核对鉴权、原数据库全部业务列及原正文／配置哈希，快速发布按用户指定范围执行。回退保留最新数据。

启动按稳定身份导入只读审核历史并收束旧进程，不能重放业务。发布预检核对有效未终结任务和恢复意图；已结束的运行记录须结合关联审批的真实状态判断，MCP 与已送审助手提案、待审草稿长期保留，不能因旧期限或调用线程结束而废止。数据库迁移后仍投影全部原列逐表比较；新增列和生命周期变化单独核对，不忽略审批库差异。存在未完成题目／整批标记写入或恢复意图时停止；回退只恢复源码别名和必要的 unit，保留最新 Vault、revision及锁。

A4 字体与打印门禁为 `python3 -m unittest tests.test_export_pdf tests.test_export_fonts tests.smoke_a4_print -q`。用 `tests/e2e/schedule_export.py` 从临时 Vault 验证服务端 PDF 和 HTML 下载，生产控制变量须清除。审核刷新、并排录入、长期待审和审核工作台分别运行 `tests/e2e/ai_review_refresh.py`、`tests/e2e/ai_review_entry.py`、`tests/e2e/ai_review.py`、`tests/e2e/ai_review_workbench.py`，断言见对应前端模块文档。

A4 PDF 使用主站 Python 环境中的 Playwright 和对应 Chromium。独立安装时先运行 `python -m pip install "playwright>=1.52,<2"`，再以服务运行账户在同一环境执行 `python -m playwright install chromium`。候选归档使用部署解释器跑真实 PDF 下载，核对 Chromium 能启动、版式及 MIME 正确。PDF 渲染在主站独立子进程执行，缺少依赖时仍可下载 HTML。

MCP新题配图用`tests/test_mcp_draft_svg.py`和`tests/e2e/mcp_draft_svg.py`验证SDK、事务、浏览器审核入库及向量PDF，OMRS_DRAFT_SVG_SHOTS指定证据目录。所有测试实例清除OMRS_SYSTEMD_SERVICE与OMRS_BOXDETECT_CONTROL，浏览器作业依次运行，避免document.hidden暂停轮询；Windows Edge与实体手机另验。

题目加粗与公式共用真实浏览器回归 `tests/e2e/math_delimiters.py`。同一合成题验证 AI 草稿审核、旧题题库详情、表格、题图、代码字面星号，以及三种离线 HTML。双星号边界夹具由 Node 和 Python 共用。

## 维护门禁与诊断日志

错因Markdown协议与隔离测试见`AI/problems.md`，启动与备份先恢复写入意图。

协作、规划与日志规则见`AGENTS.md`、`AI/plans/README.md`、`AI/README.md`。新增模块（如自动录入 `omrs/entry_jobs.py`）须同时在 `AGENTS.md` 代码到文档映射表登记，`check_docs.py --diff` 据此检查文档同步。`python3 -m unittest tests.test_docs_gate -q`验证文档规则；日志回归见`tests/test_logging.py`与`tests/test_log_export.py`，容量与故障见`AI/data.md`。

## 2. Claude Code Web 实测能力（2026-09-24）

- **系统**：Ubuntu 24.04.4，1 核 CPU、4GB 内存；Python 3.12.3，Node 22.22.2 / npm 10.9.7，git 2.43.0。
- **Python 包**：Pillow、playwright（自带 Chromium 141，可无头运行）、numpy、pandas、openpyxl、python-docx、python-pptx、bs4、lxml、requests。没有 pytest，一律用 `unittest`。本机 Playwright 装在 root 的用户包目录，维护账号直接运行 `python3` 导入失败；浏览器 E2E 与全量单测用 `sudo -n env -u OMRS_SYSTEMD_SERVICE python3 …` 在临时 Vault 中运行（2026-12-19 实测），这不构成生产授权。新增模块登记见 `AGENTS.md` 映射表，问题击杀进度与图谱的浏览器验收为 `tests/e2e/problems_graph.py`。
- **命令行**：有 zip/unzip、curl/wget、pandoc、pdftotext、ImageMagick `convert`、`file`；没有 rg、jq、sqlite3、xxd、systemd。
- **网络**：出站被代理拒绝（访问 pypi 返回 403），不能 `pip install` 或 `npm install`。
- **路径**：上传文件只读，在 `/mnt/user-data/uploads/`；工作目录 `/home/claude/`；交付文件放 `/mnt/user-data/outputs/` 供用户下载。
- **网卡**：容器有一个非回环地址（实测 `192.0.2.2`，以 `hostname -I` 为准），可用来模拟「远端设备」。
- **限制**：单次工具调用超过约 2–3 分钟会被中断；每轮工具调用次数有限；命令输出含不完整的 UTF-8 字节时整条输出会被拒收。

## 3. 探测命令（开工第一步）

```bash
python3 --version; node --version; git --version
for c in zip rg jq sqlite3 curl systemctl; do printf "%s:%s " $c $(command -v $c >/dev/null && echo y || echo n); done; echo
python3 -c "from playwright.sync_api import sync_playwright as p; b=p().start().chromium.launch(); print('chromium', b.version)"
timeout 5 curl -sS -o /dev/null -w "net:%{http_code}\n" https://pypi.org; hostname -I
```

## 4. 受限模式配方

**建基线。** 先解压，再把导出包原样提交为基线：

```bash
unzip -q /mnt/user-data/uploads/OMRS-source-sanitized-*.zip -d /home/claude && cd /home/claude/OMRS
git init -q && git add -A && git -c user.email=ccw@local -c user.name=ccw commit -qm "baseline <导出时间>"
```

**门禁。** 预期计数以最新任务日志为准：

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/app/*.test.mjs tests/app/*.test.mjs
python3 tests/check_docs.py --diff <基线提交>
python3 tests/check_ui.py          # 前端纪律与旧代码棘轮，见 AI/frontend/design-system.md
python3 tests/check_contrast.py    # 设计 token 对比度
python3 tests/app/run_browser.py   # ui 组件浏览器单测（需 playwright）；--shots DIR 另存 gallery 截图
python3 tests/e2e/ui_bridge.py     # 过渡桥主路径 E2E：自建 fixture Vault 与隔离实例
python3 tests/e2e/shell_router.py  # 路由、刷新停留、前进后退、外壳（两级导航、手机底栏）与 304 的 E2E（同上）
python3 tests/e2e/ai_dock.py       # AI 侧栏、命令面板、就地 AI 动作与手机底栏（假模型；OMRS_PREVIEW_DIR 存截图）
python3 tests/e2e/instant.py       # 即时练习主路径与审计（同上）
python3 tests/e2e/feedback.py      # 反馈录入主路径、导入与审计（同上）
python3 tests/e2e/questions.py     # 题目库主路径（筛选 / 视图 / 键盘 / 批量 / 视图预设 / 旧入口）、题目弹窗（焦点、叠加浮层、Markdown 编辑器）、D4 与审计（同上）
python3 tests/e2e/board_picker.py  # 选板浮层：键盘、过滤、折叠、连加 / 撤回、新建、叠在弹窗上、居中与审计（同上）
```

**隔离实例。** 用临时 Vault 和高端口启动，`</dev/null` 防止依赖检查等待输入：

```bash
mkdir -p /tmp/v/错题 && python3 omrs_engine.py --vault /tmp/v create --subject 数学 --category 函数 </dev/null
(setsid python3 omrs_engine.py --vault /tmp/v serve -p 18471 </dev/null >/tmp/omrs.log 2>&1 &); sleep 3
curl -s http://127.0.0.1:18471/api/auth/session
```

**演示数据。** `tests/fixtures/make_vault.py` 生成不含真实数据的 Vault：`full` 档约 40 题，含 LaTeX、长题面、3 张示意图、标记、3 轮反馈、1 道停用题和 1 块展示板；`empty` 档是空库，专看空状态。标记、反馈等经临时实例的 HTTP API 写入，全程约数秒：

路由与 PIN 的 `tests/e2e/shell_router.py` 使用合成静态入口背景；默认黑洞 WebGL、自定义背景及窄屏显示由独立 `tests/e2e/entry_background.py` 验证。普通页面验收使用 `tests/browser_runtime.py` 的 `open_app`，入口专项仍走真实锁屏与登录请求。

```bash
python3 tests/fixtures/make_vault.py --out /tmp/fx/full
python3 tests/fixtures/make_vault.py --out /tmp/fx/empty --profile empty
```

**模拟网络下的工作台加载实测。** `python3 tests/bench_web_load.py --out /tmp/omrs-web-load.json` 自建演示 Vault、随机端口和浏览器上下文，默认模拟 100ms 延迟、5Mbps 下载，每次分别测冷启动和真实刷新。可用 `--tree <基线源码目录>` 比较同一命令下的版本，`--runs` 调整次数；`OMRS_TEST_CDP_URL` 沿用受信任本机 CDP 配方。结果包含仪表盘数据就绪时间、CSS / JS 请求数、传输字节、缓存与脚本错误，不接生产端口或真实数据，不把偶发时间波动作为功能门禁。

**入口分档实测。** `python3 tests/bench_entry_load.py --ref HEAD --runs 3 --seconds 10 --out /tmp/omrs-entry-bench.json` 从Git归档基线和当前树分别启动临时PIN Vault、随机端口，直接访问真实锁屏。默认100ms延迟、5Mbps，桌面1440×900／DPR1、手机390×844／DPR3、大屏2560×1440／DPR2；可用 `--scenarios desktop,mobile`、`--profiles auto,light,static,full`、`--cpu-rate 4` 调整。复用浏览器进程、每次新建冷HTTP缓存上下文，不清空进程级着色器与系统缓存。结果含首屏绘制、PIN可用、背景就绪、输入往返／事件排队、绘制FPS、浏览器进程CPU时间、渲染像素、贴图像素、JS堆和传输字节；CPU100%表示一个逻辑核，不是整机百分比，JS堆不含GPU显存。软件WebGL与CPU节流不能当实体设备功耗验证。

`python3 tests/e2e/entry_quality.py` 是入口强度功能门禁：真实WebGL、PIN登录、设置回读、异步取消与资源释放；低核／省流量、持续低帧率、标签页隐藏和闲置时钟分别模拟。视频使用内嵌合成VP9样本，不依赖ffmpeg；静态视频／GIF必须无媒体请求。`OMRS_ENTRY_SHOTS` 指定截图目录。普通图片／背景配置仍由 `tests/e2e/entry_background.py` 验证，组件和工作台的门禁不代替入口测量。

CPU节流结果需要空白页对照：当前Linux Chromium在4倍CDP节流下，空白页也产生约77%的单核CPU计量，而不节流约0.8%；节流档CPU不能直接当页面自身开销。节流不等同低端GPU，正式CPU对比优先使用未节流的重复样本，并同时保留渲染器名称和单次原始数据。

**前后截图对比。** `tests/visual/run.py` 用Git worktree检出基线，两树各起隔离实例、使用同一fixture副本；默认13页×浅深×1440／390px。产出report.html、audit.json和截图／差分，不保存仓库金标图。审计字号、最小字号、小于28px目标、非空行内样式和横向溢出，排除KaTeX内部。截图冻结Date并关闭动效，实时内容按MASKS遮住。`--pages ai-review --review-kind draft`比较草稿，`--draft-sources none`移除原图；默认operation。约1–2分钟，后台运行并轮询：

```bash
(timeout 600 python3 -u tests/visual/run.py --ref <基线提交> --out /tmp/vis > /tmp/vis.log 2>&1 &); sleep 100; cat /tmp/vis.log
python3 tests/visual/run.py --audit-only --fixture empty --out /tmp/aud   # 只审计当前工作区
```

作业帮页面由 `--pages zuoyebang`纳入同一视觉对比。脚本在临时Vault写入合成原卷、两个候选及题目／答案预览，并通过隔离浏览器会话恢复工作台；不连接官方服务，也不使用用户记录。

**模拟远端设备。** 本机 CLI 请求不带 `Origin`，可以直接改配置。依次设置 PIN、开启外部访问、重启，然后轮询 `instance_id`，变化后用 `http://<hostname -I 的地址>:18471` 访问，服务端会把它当作远端：

```bash
curl -s -H 'Content-Type: application/json' -d '{"pin":"2468","idle_minutes":30}' http://127.0.0.1:18471/api/auth/pin
curl -s -H 'Content-Type: application/json' -d '{"allow_external":true}' http://127.0.0.1:18471/api/config
curl -s -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:18471/api/restart
```

**长任务放后台。** 服务、端到端脚本都放后台，分次轮询日志，每次调用控制在 2 分钟内：

```bash
(timeout 600 python3 -u e2e.py > /tmp/e2e.log 2>&1 &); sleep 100; tail -20 /tmp/e2e.log
```

**交付补丁。** 生成补丁后，必须在干净的导出包上验证能应用：

```bash
git add -A && git diff --cached <基线> > /mnt/user-data/outputs/changes-<日期>.patch
mkdir /tmp/chk && cd /tmp/chk && unzip -q /mnt/user-data/uploads/<原始导出包>.zip && cd OMRS && git apply --check /mnt/user-data/outputs/changes-<日期>.patch
```

视觉脚本传入 `--pages assistant` 时会给隔离 fixture 开启 `agent_enabled` 并注入 `tests/fixtures/agent_faux.json`，可对助手欢迎页、输入区和处理过程做浅 / 深色桌面与手机截图；不会连接真实模型。

新审核中心使用 `python3 tests/visual/run.py --audit-only --pages ai-review --out /tmp/omrs-review-audit` 独立审计；脚本在临时 Vault 创建合成草稿、正式题目、有限修改提案与自动写记录，打开真实待审详情截图，不写生产数据。中心新增前的基线没有该路由，既有录入、助手、历史与设置页仍用 `--ref <基线> --pages create,assistant,history,settings` 前后比较。320 / 390 / 1024 / 1440px 和双标签未保存保护由 `tests/e2e/ai_review.py` 实跑；样式审计按既有规则排除 KaTeX 内部的生成属性。

AI 助手没有网络也能完整测试：启动服务前设环境变量 `OMRS_AGENT_FAUX_SCRIPT=tests/fixtures/agent_faux.json`，运行时改用脚本化假模型（按最近一条用户消息选场景，模板可引用之前的工具结果），再在 `config.json` 里设 `agent_enabled: true`。`tests/e2e/assistant.py` 就是这样起隔离实例的。

对话内审批门禁为 `python3 tests/e2e/assistant_review.py`，使用三个合成目标验证两道真实修改和一道无需变更，覆盖原位详情、焦点 / 输入保留、保存失败、关闭保护与单份入库。截图保存到 `/tmp/omrs-chat-review-shots`，可用 OMRS_REVIEW_SHOTS 指定临时目录；与全部浏览器门禁一样不连接生产数据或真实模型。

P4 分类和草稿修订路径使用独立的 `tests/fixtures/agent_p4_faux.json` 与 `tests/e2e/p4_tools.py`；脚本自己创建临时 Vault、随机端口并清除 `OMRS_SYSTEMD_SERVICE`，在 Chromium 中确认分类、审核修订卡和零题候选。

聊天练习卡场景写在 `tests/fixtures/agent_faux.json`，`tests/e2e/practice.py` 使用临时 Vault、随机端口与真实 Chromium，覆盖从聊天卡进入即时练习、刷新续练、反馈丢响应后重试、部分成功及重练请求恢复；该脚本不接真实模型或生产数据。

## 作业帮隔离验收

作业帮隔离验收使用 requirements-zuoyebang.txt 与 Playwright Chromium。客户端服务测试在测试进程替换 DNS 与 TLS 连接，指向随机本地端口的合成 HTTP 实例。独立单测验证官方域名、端口、TLS 和公网地址校验。

`tests/e2e/zuoyebang.py`自建临时Vault、随机端口，清除生产控制环境，只替换作业帮／AI网络边界；真实执行HTTP、上传、Chromium、图片及合成题目创建。`zuoyebang_paper.py`是其题框专项：原图字节、分组、选框、移动／缩放、刷新、缓存离页、裁图入库及重复回执。摄像头使用fake-device的真实MediaStream，不能替代实体手机验收；专项应使用独立Chromium，不沿用缺少模拟媒体参数的共享CDP。

`OMRS_ZYB_SHOTS` 指定截图与 checks.json 目录，包含 1080 长答案、八档 320/390/1024/1440px 浅深主题、裁图入库页及合成 Markdown。

作业帮E2E内的zuoyebang_mobile.py只在该次临时Vault移除合成记录的layout字段以模拟旧预览，核对主动升级、在途刷新与编辑保留，并比较旧record.json和PNG原字节；产物含legacy-mobile-entry-320/390及mobile-preview截图。手机题图仍输出1080物理像素，CSS排版宽度为360、DPR为3。

`tests/e2e/zuoyebang_service.py` 验证只读地址、Key 保存和清除、错误响应与密钥变更后的账号状态。源码包只含客户端依赖，排除独立服务目录。

## 5. 已知坑

- **缺模块。** 旧版导出只含 Git 已跟踪文件，未提交的模块会缺失，导致包无法 import。现行导出按目录收集并包含未提交源码；若再遇到缺失，先报告，不要在交付物里补替身。
- **Playwright 独立 Chromium 在本机可能崩溃。** `chromium.launch()` 打开 OMRS 页面可能返回 `TargetClosedError: Page crashed`，而 Hermes Browser Use 的 Chrome/CDP 可正常访问；不要仅凭此判为 OMRS 服务故障。若环境变量 `OMRS_TEST_CDP_URL=http://127.0.0.1:9222` 指向受信任的本机 CDP，测试可复用共享 Chrome，但每项测试必须只关闭自己创建的 BrowserContext，不能调用 `Browser.close()` 关闭共享实例。CDP 只绑定本机可信端点，不要暴露公网；独立 Chromium 崩溃原因未确认。
- **测试实例会重启生产服务。** `/api/restart` 只要在进程环境里看到 `OMRS_SYSTEMD_SERVICE`，就执行 `systemctl restart <该服务>`（见 `omrs/server.py`）。完整模式下启动任何测试实例之前，都先 `unset OMRS_SYSTEMD_SERVICE`；设置页相关的 E2E 用 `page.route` 拦截 `/api/restart`。
- **Playwright 的 `text=` 是子串匹配。** 它会点中含同样字样的说明文字。按钮一律用 `get_by_role("button", name=..., exact=True)`。
- **刷新后立即操作会失败。** 普通应用页可用 `tests/browser_runtime.py::open_app` 明确设置入口参数并等待 `window.__omrs`、当前路由与活动面板就绪；入口与 PIN 专项直接访问 `/`，否则点击发生在脚本加载之前。
- **草稿详情容器不表示数据载入完成。** `.drf-detail` 也用于加载占位；运行记录跳转草稿的 E2E 等待详情内入库按钮出现后，再断言科目、来源和正文，不依赖页面入场动画留出的时间。
- **截图时机。** 主面板不播放入场动画，仍须等目标数据与字体就绪再截图；开关、菜单和弹窗的局部过渡按组件契约等待，不能用固定延迟代替页面就绪判断。
- **HTTP 风险提示。** 远端 HTTP 登录会弹一次 `alert`，需要注册 `page.on("dialog", ...)` 自动确认。
- **中文输出。** `cut -c` 按字节截断会切坏中文，导致整条输出被拒收。要截断时用 Python 按字符处理。
- **`pkill -f` 会杀掉自己。** 模式串出现在本条命令里时，`pkill -f` 会连同执行它的 shell 一起结束，工具调用返回 -1。按端口查进程时写成 `pgrep -f "[s]erve -p 18471"`，或在启动时记下 PID。
- **不要运行 `--write-log-index`。** `AI/logs/` 在包内只有本次新建的日志，生成出来的索引不完整；交给完整模式运行。

## 6. 完整模式接手配方

**合入 CCW 交付。**

1. `git status --short` 记录现状。
2. 按任务日志「合入」一节运行 `git apply --3way <补丁>`（2026-09-26 之前的交付，按它自带的 UPGRADE 文档）。
3. 跑门禁：`unittest`、`node --test tests/app/*.test.mjs`、`python3 tests/check_docs.py --diff HEAD`、`python3 tests/check_ui.py`、`python3 tests/check_contrast.py`。
4. 运行 `python3 tests/check_docs.py --write-log-index`，审阅 `AI/logs/log.md` 的 diff 后提交；生成器会跳过 Git 明确忽略的本机私人日志。
5. 「合入」一节列出的生产验收，须用户授权后再做，结果补进对应的任务日志。

**按执行说明开发。** 执行说明在 `AI/plans/<计划>/exec-*.md`，规则见 `AGENTS.md`「按执行说明执行」。

- 生产服务如果运行在本机工作区里，开发一律放到 `git worktree` 里做，生产目录只在授权部署时才改动。
- 浏览器测试在本机崩溃时，按第 5 节设置 `OMRS_TEST_CDP_URL`。
- 正文覆盖率可用 `python3 omrs_engine.py --vault /path/to/vault content-audit --json` 只读盘点。命令不初始化或迁移 Ledger，不输出正文；JSON 分列当前缺 blob、文件与投影冲突和历史缺口。未授权时只做只读审计，真实 Vault 的增量回填须单独授权；隔离验证仍使用临时 Vault 与随机高端口，并在启动前去掉 `OMRS_SYSTEMD_SERVICE`。

## 草稿工作树验证

AI 草稿的开发与浏览器测试使用独立 Git 工作树，服务仍从临时 Vault 与随机高端口启动。`tests/check_docs.py` 的路由发现清单包含 `_drafts_get` 与 `_drafts_post`，新增草稿路由后由 `--write-routes` 更新总表。文档索引必须在完整模式按实际日志文件生成。

设置页视觉比较可用 `--pages settings --settings-section ai` 定位 AI 识别分区，基线与当前工作区都会先切换到该分区再截图；不传时仍按上次保存的设置分区显示。

## MCP 隔离验收

`tests/test_mcp_protocol.py` 用官方可选 SDK 启动随机高端口的同进程 Web/MCP，真实读取临时 Vault 并校验原件字节、权限和正式数据不变。`tests/e2e/mcp.py` 先走 `get_question → images[] → get_question_image → ImageContent`，核对 PNG/JPEG/GIF 的 MIME、原始尾数据及学习 Ledger 提交不变，再在同实例打开草稿与 Key 管理页面。SDK 验收不能以 SKIP 代替通过；`tests/test_mcp_http.py` 和 `tests/test_mcp_keys.py` 可在无 SDK 环境验证标准库边界。所有实例移除 `OMRS_SYSTEMD_SERVICE` 与 `OMRS_BOXDETECT_CONTROL`。

草稿 P4 鼠标验收在获取缩放柄坐标前等待来源图片加载，并通过 hover 等平滑滚动稳定与命中检查，随后执行真实拖动；避免布局移动让拖动落到画布外，保存和人工调整断言保持完整。

展示板夹具写入先读取 /api/boards 的目录和板版本，按当前 CAS 契约建板；并发验证独立保留旧版本以实测 409，不使用夹具 helper 自动刷新来掩盖冲突。视觉比较可用 --pages board 限定四组主题/屏幕组合。

MCP 扩展闭环由 tests/e2e/mcp_expansion.py 启动真实临时 Web/MCP 服务并用 SDK 与浏览器验证；tests/test_mcp_board.py 覆盖确认幂等/崩溃/纸面边界。所有实例清除生产控制环境变量。路由生成器同时枚举 _mcp_get/_mcp_post。

## 8. 审计修复回归入口

`tests/browser_runtime.py` 的 `app_url`／`open_app` 为普通页面提供明确主应用地址和就绪等待；不会替代 PIN 认证。`tests/e2e/shell_router.py` 保留入口点击与 PIN 路径，普通刷新／跳页使用该入口；`tests/e2e/instant.py` 展开仪表盘建议后验证跨页预设，不依赖被折叠按钮可见。

前端审计行为测试为 `tests/app/audit-controllers.test.mjs` 和 `tests/app/audit-identity-uploads.test.mjs`，直接导入当前模块与控制器，覆盖并发裁图、反馈部分失败、旧响应、稳定身份、分块原始字节、业务午夜和历史分页。全部数据合成，浏览器服务只用临时 Vault 和随机高端口，清除 `OMRS_SYSTEMD_SERVICE` 与 `OMRS_BOXDETECT_CONTROL`。

统一入口为 `python3 tests/run_gates.py --ref <本次改动基线>`，显式包含 unittest、pytest 风格报告导出、Node、组件浏览器、打印冒烟、全部不依赖外部模型材料的原始 E2E、升级/回退演练、视觉及文档门禁。`--ref` 只用于文档差异与视觉比较；升级用独立的 `--upgrade-ref`（默认 `17d6d84`）保留旧索引和 UID-only Session 语义。结果 JSON 同时记录两种基线。`--only` 按门禁 ID 重跑失败项，结果与每条日志保存在临时目录。

助手浏览器实例经 `tests/fixtures/serve_diagnostics.py` 启动同一 CLI，只在临时服务日志记录审核计数异常的 SQLite 类型和消息，不记录请求、正文或凭据，不改变 HTTP 错误响应。`tests/e2e/assistant.py` 的服务日志保留在临时目录 `omrs-ast-server-*.log`，失败时输出对应路径，便于定位首次建库并发错误。

容量验证使用 `tests/bench_data_runtime.py` 生成合法合成 Ledger、真实 Markdown 和 blob；`tests/bench_backup_runtime.py` 实测磁盘 ZIP、目录交换和真实 HTTP 启动。所有实例清除生产控制环境变量，固定种子、随机高端口和临时 Vault。RSS 在 Linux 取独立进程 `VmHWM`，不用继承的父进程峰值假定内存；计时、样本数、P50/P95与冻结时间随结果交付。HTTP 就绪用快速认证状态端点，统计接口另给完整请求期限，避免容量报告把一秒探测超时误认为启动失败。

发布兼容演练为 `python3 tests/check_upgrade_compat.py --ref 17d6d84`，此处 `--ref` 专指历史夹具的旧提交；脚本将旧代码归档到仓库外空目录，新旧进程仅访问合成 Vault，逐项校验提交哈希链、归档身份和当前备份恢复。旧代码作废检查点后，再启动时恰好重放一次、追加重算审计，首次读取复用检查点。统一门禁通过 `--upgrade-ref` 向它传参。退出 0 不表示可直接降级：工具主动记录旧代码的 UID-only Session 错归属风险，发布采用保留当前事实的前向修复策略。

核心业务日期转换不强制依赖外部 `tzdata`：系统没有 IANA 数据库时，上海 1992 年起的时间使用 UTC+08 固定偏移；更早历史与其它缺失时区不猜夏令时。`tests/test_data_runtime.py` 模拟 `ZoneInfoNotFoundError`，通过真实反馈、上海午夜历史与完整重放验证该路径；这项模拟不代替 Windows 文件锁或目录恢复的平台实测。

配置发布回归为 `python3 -m unittest tests.test_config_publication -q`，以真实独立 Python 进程与持久 SQLite 事务覆盖镜像写入、旧发布者、响应窗口、WAL 读取快照和投影策略读取；另验证审计失败时回滚配置／投影／重算回执、空库迁移以及待同步镜像第三方冲突。屏障只控制时机，配置、文件与提交均实际执行，不访问真实题库。

`tests/e2e/audit_identity.py` 在真实临时服务验证旧计划人工绑定、归档与新题同 UID 的板内身份隔离、超过 16MiB 原图字节保持，以及 66 对话／45 运行／411 事件的全部历史可读；翻早页核对长消息展开态和 DOM 保留，同 UID 不同身份的迟到题面响应不覆盖新挂载。

容量工具默认`--samples 5`，每条路径每个样本复制同一合成基线；参数重算不因前一次参数相同被跳过，十万修正不叠加为五十万。普通反馈内部50次计分单独统计。P95使用最近秩，5样本P95为最大值，不能理解为长期流量分布。直接`--action`只接受本工具带合成标记的`/tmp/omrs-data-capacity-*`、无符号链接库，入口先清生产控制变量。升级工具`python3 tests/check_upgrade_compat.py --ref 17d6d84`使用Git归档和合成Vault，结果明确旧码直接回退不安全，按发布材料前向修复而不覆盖新增。

## 正式题目审核恢复验证

`env -u OMRS_SYSTEMD_SERVICE -u OMRS_BOXDETECT_CONTROL python3 -m unittest tests.test_question_update tests.test_backup_recovery` 全部使用临时 Vault。题目专项以真实独立 Python 进程在文件替换与 Ledger 提交窗口调用 `os._exit`，验证链头、稳定身份、精确 inode 所有权和同事务回执；没有生产服务或真实数据替身。无法证明无后续事实时正常启动拒绝继续，保留 `.omrs-maintenance/question-updates/`；只读 `content-audit` / `content-recover` 也不抢先执行恢复。

正常 CLI 顺序为目录交换恢复、正式题目写入恢复、配置、扫描与正文回填、统一审核初始化、助手中断恢复，最后启动工作区扫描及 HTTP 监听。全库备份在捕获前复用同一题目 journal 收束；整库恢复使当前库和备份中的未终结审核许可失效。备份清单不含 `.omrs/sessions.json`，隔离实例里登录过的「记住此设备」会话不会随备份带到别处；`tests/e2e/pwa_login.py` 改写该文件模拟二次验证过期后重启同一端口。具体文件、事实和旧世代规则见 `AI/ledger.md` 与 `AI/backup.md`。

## 标记整理批次

启动和扫描前检查标记整理 journal；只读盘点拒绝待恢复状态。隔离回归使用临时 Vault，不连接真实题库。

## 整批标记归类

新增 `tests/e2e/label_plans.py`：三百合成题、假模型与真实 MCP SDK 走分片准备、同页修订、跨科目选择、一次批准、结果和整批撤销。浅深主题与桌面/390px 布局截图在临时目录；真实进程故障覆盖见 `tests/test_label_plan_recovery.py`。

标记整理回归包含真实进程故障、三百题双入口与真实 SDK、原位审批和撤销；由 `tests/e2e/label_plans.py` 自动加入全门禁。E2E 直接导入应用模块时，从主模块脚本地址解析相对路径，沿用页面内容版本；禁止导入未版本化路径形成另一份未连接的领域单例。界面集成的 CSS 层断言读取 `CSSLayerBlockRule.name`；历史首屏按六十条分页校验，MCP 权限回归含默认关闭的两个标记权限。

## 公式定界符隔离验证

公式定界符回归使用 `tests/fixtures/math_delimiters.json` 的合成答案与边界案例，前后端共用。`env -u OMRS_SYSTEMD_SERVICE -u OMRS_BOXDETECT_CONTROL python3 tests/e2e/math_delimiters.py` 自建临时 Vault 与随机 Web/MCP 端口，实际走官方 SDK、审核入库、题库旧正文兼容及三种离线导出；浅深色桌面 / 手机截图与 HTML、checks.json 保存在唯一临时目录，不接生产或真实模型。

## 门禁入口与隔离

tests/run_gates.py 枚举客户端 E2E，排除由主脚本调用的纸面、手机与空展示板辅助模块。跳过记为 skipped，空筛选退出 2。摄像头专项独起 Chromium，其余子进程沿用浏览器配置。

合成／视觉夹具仅使用临时 Vault 与随机高端口。截图由OMRS_E2E_SHOTS分项保存；文档门禁递归检查分册和file::symbol路径。

## SVG 派生与隔离验收

维护环境可用Playwright/Pillow及Chromium151。SVG模型派生PNG需Playwright及Chromium；隔离浏览器、PDF证据目录及未验设备见 `AI/question-svg.md`。

## 问题中心隔离验证

`tests/e2e/problems.py`使用临时Vault、随机回环端口与真实Chromium，起服务前移除OMRS_SYSTEMD_SERVICE；仅生成合成题目、问题、错因及SVG。证据目录由OMRS_PROBLEM_EVIDENCE指定，包含截图、离线HTML、PDF和JSON断言，不依赖生产题库或付费模型。

`python3 tests/e2e/problems_workspace.py --out /tmp/omrs-problem-workspace`用137个合成问题验证排序、分页、跨页勾选、批量状态、删除恢复、失败草稿、CAS与浅深主题320至1440px布局。`python3 tests/visual/run.py --ref HEAD --pages problems --out /tmp/omrs-problem-visual`为基线和当前树共用同一份大量问题夹具，主列表前后截图之外的详情与回收站操作由工作台E2E覆盖。

`tests/e2e/schedule_reminders.py`使用临时Vault、随机端口和合成模型HTTP服务，验证真实生成、素材管理、快照及离线导出；移除生产控制变量，`OMRS_REMINDER_SHOTS`指定截图与checks.json。

## 即时练习验收

工作台浏览器见`tests/e2e/instant_workspace.py`，`OMRS_INSTANT_SHOTS`保存证据；视觉`--instant-stage ready|answer`比较取题／答案状态。

调度模拟用 `python3 tools/schedule_sim/simulate.py --check`，默认用合成题库。

掌握度综合验收使用 `tests/e2e/mastery_value.py --stage data|full --out <目录>`，合法SVG夹具及固定日服务在 `tests/mastery_value_fixture.py`；临时Vault、随机端口、清除生产控制变量并禁止其它出站，详见 `AI/plans/mastery-value/validation.md`。

离线演练 `tests/mastery_value_offline.py` 用纯rb守卫源，再仅在中转恢复WAL／backup，双版本比较SQL原提交、投影、配置和选题。源不打开SQLite；命令与边界见 `AI/plans/mastery-value/validation.md`。

录入附图假模型场景匹配「请把这些题录成草稿」，使用 fixtures 目录的 agent_faux.json；PWA 验收用真实刷新触发离线导航。

助手合成模型脚本通过 `load_tools` 显式加载后续轮次工具；自动预载使用用户消息的附图和页面上下文。Responses 的本地合成供应商核对工具追加顺序、跨轮请求前缀和用量回执。
