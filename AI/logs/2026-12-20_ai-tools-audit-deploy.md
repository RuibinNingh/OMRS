# 2026-12-20 AI 助手与 MCP 工具体验优化生产部署

> **任务**
> - 标识：ai-tools-audit-deploy
> - 状态：已交付

## 背景

用户在完成本地验收后明确要求「部署生产吧」。执行者 Codex，完整模式；生产切换与重启已获用户授权，不包含 GitHub 推送。部署提交为 `c625afb`，上一版生产提交为 `5178a8c`，两者均为 v3.2.0 系列，后一版保留作回退。

## 行为变化

生产主站现提供助手与 MCP 共用的 `create_question_workflow`。一次请求可以提交题目、问题关系、错因、附件和可选整理动作，审核中心同屏核对后再按依赖顺序入库。工作流回执带有 `workflow_id`、已完成步骤、待处理步骤和继续入口。

## 影响文件

- `AI/environment.md`：更新生产提交、运行目录和本轮发布证据。
- `AI/plans/README.md`、`AI/plans/ai-tools-audit/progress.md`、`AI/plans/ai-tools-audit/plan.md`：登记生产切换和授权依据。
- 本日志；`AI/logs/log.md` 由 `python3 tests/check_docs.py --write-log-index` 生成。
- 生产外部变更：新增精确归档 `/root/workspace/apps/releases/omrs-c625afb`，并将 `/etc/systemd/system/omrs.service.d/10-release.conf` 切换到该目录。Vault、作业帮网关、Tunnel 和 Nginx 配置未改。

## 已执行验证

- `python3 deploy/artifact_storage.py check` 通过。发布证据目录为 `/mnt/storage/archives/omrs/releases/OMRS-v331-ai-tools-ee81f7a335af/`；源码归档 `source.tar` SHA-256 为 `c049d17c85a555c460ab5ae6afe8817d7bd24df1247f9442812cf369a6778d60`，1741 个发布文件逐项校验通过，沿用现有生产虚拟环境。
- 隔离候选从生产题库副本启动，`/api/status` 返回 v3.2.0、429 道题；首页和认证会话均返回 200。候选服务使用随机端口并清除 `OMRS_SYSTEMD_SERVICE`，未连接生产 Vault。
- 切换前主站 active/running、`NRestarts=0`，版本 v3.2.0、429 道题，工作区扫描 0 变化、0 冲突。助手运行均为 done，审核库没有进行中的写入，草稿后台任务均为 done，自动录入任务为 0。保留 22 条 `pending_confirmation` 历史回执、2 个活动复习 Session 以及旧训练任务记录，没有取消或改写这些状态。
- 停服后生成一致快照 `/mnt/storage/archives/omrs/releases/OMRS-v331-ai-tools-ee81f7a335af/vault-before.tar`，SHA-256 为 `ee430d864132d7ede98818924ad99af28d4e0901bd2098e3aedba1cf1fd5d232`，包含 1204 个文件；7 个 SQLite 数据库 `quick_check=ok`。
- systemd 切换后主站 active/running，PID `3170164`，`NRestarts=0`，工作目录精确指向 `omrs-c625afb`。本机首页 200，公网首页 200，公网未认证 `/api/status` 为 401；本机和公网 `/mcp` 未带凭据均为 401。作业帮网关健康端点 200，PID `3921995` 未变，Tunnel 服务也保持 active/running。
- 上线后 `/api/status` 返回 `ok`、v3.2.0、429 道题，工作区扫描 0 变化、0 冲突。快照与当前 Vault 逐文件比较仅 `ledger.db` 发生变化；7 个数据库逐表比较无业务行差异，只有启动时刷新的 `snapshots`、`workspace_fingerprint` 和 `workspace_scan_status` 时间字段变化。切换后主站 error 级 journal 无记录。

## 未执行验证

- 未使用生产登录态浏览器实际创建联合录入任务；本地 Chromium、助手、审核中心和官方 MCP SDK 闭环已在提交前完成。
- 未接入真实商业模型或外部 MCP 账户；未推送 GitHub。

## 回退

证据目录保存旧配置 `10-release.conf.before`、新配置和停服快照。回退时恢复旧配置到 `/etc/systemd/system/omrs.service.d/10-release.conf`，执行 `systemctl daemon-reload` 与 `systemctl restart omrs.service`，确认工作目录回到 `/root/workspace/apps/releases/omrs-5178a8c` 并核对 `/api/status`。保留当前线上 Vault、revision 和 Ledger，不使用 `vault-before.tar` 覆盖上线后的数据。
