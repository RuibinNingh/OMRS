# 2026-12-19 问题图谱 v3.2.0 生产部署

> **任务**
> - 标识：problem-graph-deploy
> - 状态：已交付

## 背景

用户原话：「部署生产」，中断后续称「继续」。执行者 Codex，完整模式。生产切换明确获授权；不包含 GitHub 推送。部署源码提交 `5178a8c`，包含问题击杀进度、按作答情况计算重要度及可拖拽动态图谱；实现与隔离验证见 `2026-12-19_problem-graph.md`、`2026-12-19_problem-graph-2.md`。原生产 v3.1.2（`79dc9e1`）。

## 行为变化

生产主站现运行 v3.2.0。问题工作台显示击杀进度与疑似解决状态，图谱支持节点拖拽和动态关联，节点重要度基于近期作答记录计算。问题状态仍由用户或 AI 通过原有审核流程管理。

## 影响文件

- `AI/environment.md`：更新生产版本、运行目录与本轮快照证据。
- `AI/plans/problem-graph/progress.md`、`AI/plans/README.md`：登记生产切换完成与下一步。
- 本日志；`AI/logs/log.md` 由 `python3 tests/check_docs.py --write-log-index` 生成。
- 生产外部变更：`/etc/systemd/system/omrs.service.d/10-release.conf` 切至 `/root/workspace/apps/releases/omrs-5178a8c`；作业帮网关、Nginx、Vault路径和配置未改。

## 已执行验证

- `python3 tests/check_docs.py --diff HEAD`：提交前 177 个文档，0 问题、0 提醒；实现提交前的 Python、Node、浏览器、UI、对比度和问题图谱 E2E 门禁见 `2026-12-19_problem-graph-2.md`，全部通过。
- `python3 deploy/artifact_storage.py check`：SSD UUID、设备与空间检查通过。Git 精确归档 `source.tar` SHA-256 `b8698dceb9ae739d0cb6fdf437befa9b40772129a948fc789a2cb1de175134e0`；发布目录 1732 个文件逐项 SHA-256 校验通过，复用原生产虚拟环境。
- 候选发布以生产 Vault 副本和随机端口启动，`/api/status` 返回 v3.2.0、427 道题；入口与认证会话端点均返回 200。首轮临时脚本引号错误及 Vault 根路径摆放错误均在隔离环境发现并修正，最终冒烟通过。
- 预检确认无运行中的审核／草稿／自动录入写操作或恢复意图；保留 20 条 `pending_confirmation` 记录、8 条已下线训练遗留项和 2 个活动复习 Session。没有取消或改动这些状态。
- 停服后生成一致快照：`vault-before.tar` SHA-256 `68c21e321c4c37208138b0de0887affef63f7becb847f9dd2c126c3b6464f138`；`tar --compare` 通过，7 个 SQLite 库 `quick_check=ok`。
- 切换后 `/api/status` 返回 `ok`、v3.2.0、427 道题，工作区扫描 0 变化、0 冲突；主站 active/running、`NRestarts=0`、PID 3054417、cwd 精确指向新归档。作业帮网关 PID 3921995 未变，active/running、`NRestarts=0`。
- 本机首页 200；公网首页 200，未登录公网 `/api/status` 为 401；作业帮健康端点 200。切换后错误级 journal 无记录。
- 快照与当前数据比对：7 个数据库、56 张表无结构变化，1298 条 Ledger 提交保持；53 张表逐行一致。`ledger.snapshots` 因启动时刷新到已有链头、`workspace_fingerprint.last_seen_at` 与 `workspace_scan_status.last_scan_at` 因正常扫描更新时间而变化；题目内容哈希与业务行未变。快照外 1183 个非易变文件比较中，唯一变化是 `mcp_keys.json` 的 `last_used_at` 使用时间戳，密钥身份与权限字段未变。正常用户可继续使用。

## 未执行验证

- 未用生产登录态浏览器操作问题工作台；候选版隔离浏览器 E2E 已覆盖图谱拖拽和主要交互。
- 未在触屏真机验证拖动手感。
- 未推送 GitHub。

## 回退

证据目录 `/mnt/storage/archives/omrs/releases/OMRS-v320-problem-graph-0fdd39b13663/` 保存旧 `10-release.conf` 与一致停服快照。回退时仅恢复旧 release 配置、执行 `systemctl daemon-reload` 与 `systemctl restart omrs.service`，再确认 `/api/status` 回到 v3.1.2。保留线上 Vault、revision 与 Ledger；不得用 `vault-before.tar` 覆盖上线后的数据。
