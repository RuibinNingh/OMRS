# 2026-12-18 UI 便捷性重设计与 PWA v2.20.0 生产部署

> **任务**
> - 标识：ux-pwa-redesign-deploy
> - 状态：已交付

## 背景

用户要求：「上线生产我看看」。所属计划 `AI/plans/ux-pwa-redesign/`，部署 P1–P4 的 v2.20.0。执行者 Codex，完整模式；生产发布与重启已由用户明确授权。生产开工版本 v2.19.0，源码归档 `omrs-fb29adb`，真实 Vault `/root/workspace/apps/OMRS`，主站端口 8471。代码基线 `abb2157`；P2 提交 `ff9f46d`，P1/P3/P4 提交 `cf2615d`。无 GitHub 推送。

## 行为变化

生产主站现提供长期登录与设备管理、敏感操作二次验证、PWA 安装和分享接收、作业帮原生搜题、AI 侧栏与页面上下文、两级导航和手机底部主路径。作业帮 AI 识别仍在点击「加入错题本」后启动，并须人工确认。主站重启使旧的仅内存会话失效，用户首次进入需重新登录；登录时可勾选「记住此设备」。

## 影响文件

- 功能代码和测试分别由提交 `ff9f46d`（P2 作业帮）及 `cf2615d`（P1/P3/P4）交付，未在部署阶段改动业务代码。
- `AI/environment.md`：登记生产版本、运行目录、保全目录和回退源码。
- `AI/plans/ux-pwa-redesign/progress.md`、`AI/plans/README.md`：登记阶段、线上部署和 Android 真机待验收状态。
- 本日志与生成的 `AI/logs/log.md`：记录发布授权、候选验证、停服快照、切换和线上验收。
- 生产仅原子切换主站 drop-in `/etc/systemd/system/omrs.service.d/10-release.conf`；未改 Nginx、作业帮网关、框选服务或模型。

## 已执行验证

**候选归档** `cf2615d0123d122b4ccb866d6ce805fc9f1977be`，目录 `/root/workspace/apps/releases/omrs-cf2615d`，复用当前依赖 `/root/workspace/apps/releases/omrs-zyb-deps-20261011/.venv`。Git 归档 SHA-256：`b9f4ce0b4e687a265438f7f2fd582b27567335fe0228ad561fc9b543d68a38f1`。没有安装或升级依赖。

- `tests/check_ui.py`：0 处问题；`tests/check_contrast.py`：58 组全达标；`tests/check_docs.py`：191 份文档、0 问题、README 体积提醒 1 条。
- `node --test tests/app/*.test.mjs`：695/695；`tests/app/run_browser.py`：38/38。
- Python 回归 `test_security`、`test_auth_devices`、`test_agent_context`、`test_backup_recovery`：50/50。首条命令误写不存在的 `tests.test_backup_store`，更正后以上四个实际模块全部通过。
- 真实 Chromium（临时 Vault、随机端口、测试模型）：`pwa_login.py` 21/21、`ai_dock.py` 18/18、`zuoyebang.py` 159/159、`shell_router.py` 49/49。
- `python3 deploy/artifact_storage.py check`：SSD 挂载、UUID、设备与可用空间通过。精确源码 `source.tar` 保存在 `/mnt/storage/archives/omrs/releases/OMRS-v220-release-20261218-c83d2e7376bd/`。

**切换前预检**：主站 v2.19.0、418 道题、工作区冲突 0；MCP `running=0`、助手活动运行 0、草稿框选/审核中 0、AI 审核待处理与操作 0。20 条待确认的长期提案保留。未发现恢复 journal 或题目写入 journal；训练锁可取得。作业帮网关和框选服务均健康。

**快照与切换**：持训练锁停主站，持 Vault 排他存储锁归档并校验 `错题/` 与 `.omrs-maintenance/`。快照 `vault-before.tar` 为 419,153,920 字节，SHA-256 `8e1ce0f667aedd72ee9548d01dc6b872520875fdf4c588622e521ed6a162c0ec`；1746 个文件，tar compare 一致，9 个 SQLite 数据库 `quick_check=ok`。切换完成后主站 active/running、PID 2032271、`NRestarts=0`，运行目录精确为 `omrs-cf2615d`，版本 v2.20.0；切换停机和快照阶段约 5.5 秒。作业帮 PID 2863430 与框选 PID 2863422 保持不变。

**上线后验收**：本机 `/api/status` 为 `ok`、v2.20.0、418 道题、冲突 0；错误级 journal 无记录。公网 HTTPS 的 `/` 与 `/?source=pwa` 返回锁屏入口；未登录 `/api/status` 和 `/assets/app/main.js` 返回 401。manifest、Service Worker、离线页和图标均 200；manifest `start_url=/?source=pwa`、standalone、3 个快捷方式，SW scope 为 `/`。网关 `/healthz` 与框选 `/healthz` 均 200。

数据库逐表对照 9 个数据库：业务表和 Ledger commits 表哈希一致，1287 条提交和链头 seq 1287 保持；启动时缓存快照从 seq 1241/1286 更新为 1286/1287，485 条工作区指纹的 `last_seen_at` 与扫描时间刷新，扫描冲突 0。所有非数据库文件哈希一致；唯一数据库文件字节变化为 `ledger.db`，对应上述快照与扫描元数据。用户正文、配置、图片与其它附件未变。证据与清单在 `/mnt/storage/archives/omrs/releases/OMRS-v220-release-20261218-c83d2e7376bd/`。

## 未执行验证

- 未用生产登录会话在已认证浏览器里交互；候选版已用 Chromium 完整走查，生产公网匿名访问确认锁屏和鉴权边界。
- 未在 Android 实机验收安装、系统相册分享、真实触控、刘海和手势条安全区；用户现可在生产站体验。
- 未推送 GitHub。未调用真实 AI 模型或执行生产业务写入。

## 回退

旧源码 `/root/workspace/apps/releases/omrs-fb29adb` 保留。若需回退代码，恢复 SSD 证据目录中的 `10-release.conf.before`，执行 `systemctl daemon-reload` 并重启主站；保留当前 Vault、审批历史和上线后的新数据，禁止用 `vault-before.tar` 覆盖当前题库。
