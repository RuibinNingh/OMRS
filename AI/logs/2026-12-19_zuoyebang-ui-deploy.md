# 2026-12-19 作业帮简洁重设计 v3.1.2 生产部署

> **任务**
> - 标识：zuoyebang-ui-deploy
> - 状态：已交付

## 背景

用户原话：「就这样，可以上线生产，版本+0.0.1」「你有sudo应该能做」。执行者 Claude Code，完整模式。生产切换与重启由本轮用户明确授权，不包含 GitHub 推送。生产原运行 v3.1.0 / `cd6efa1`；仓库已有的 v3.1.1（`21affcc`，助手补写解析与 SVG 配图规则）此前未部署，本次 v3.1.2（`79dc9e1`，作业帮页重设计，见 `2026-12-19_zuoyebang-ui.md`）一并上线。Vault 为 `/root/workspace/apps/OMRS`。

## 行为变化

部署后作业帮页使用简洁版布局：桌面左原卷、右识别结果，手机「原卷 / 识别结果」切换；助手录题规则带 v3.1.1 的 AI 补写解析与 SVG 配图。数据结构与接口没有变化。

## 影响文件

- M `AI/environment.md`：生产版本、运行目录与快照证据改为 v3.1.2。
- A 本日志；M `AI/logs/log.md`（索引脚本生成）。
- 生产外部变更：新发布目录 `/root/workspace/apps/releases/omrs-79dc9e1`（Git 精确归档，只读权限，`.venv` 链接到原依赖目录 `omrs-zyb-deps-20261011`）；`/etc/systemd/system/omrs.service.d/10-release.conf` 由 `omrs-cd6efa1` 改指 `omrs-79dc9e1`。作业帮网关 unit、配置与 Vault 内容未改动。

## 已执行验证

- 发布前门禁（同一提交）：Python 1208 项、Node 636 项、浏览器单测 38 项、UI 纪律 0 问题、对比度 58 组、文档 175 份 0 问题；作业帮主 E2E 126/126、自动录入 24/24 与 390px 27/27、服务 25/25。
- 源码归档 SHA-256 `81ecfd4d3196b7fc6737954c8cd7ca95d9bd2085f1d92b9b7fbf92cfa331c7f2`，存于证据目录 `/mnt/storage/archives/omrs/releases/OMRS-v312-release-5478bc0ffaac/`（权限 0700／0600）。复用现有虚拟环境，没有安装依赖。
- 只读预检：agent、ai_review、ledger、mcp_exports、problems 库无进行中状态；草稿库自动录入表无条目在途，`training_tasks` 8 条 pending 为已下线训练功能遗留；runtime 20 条 `pending_confirmation` 与上次部署记录一致，不是进行中写入；维护目录只有 `storage.lock`，无恢复意图。
- 生产 Vault 副本冒烟：复制 `错题/` 到临时目录，用新发布目录、随机高端口启动，`/api/status` 返回 ok、v3.1.2、419 题，首页与新模块 `zyb-menus.js` 返回 200；测试进程已退出，临时目录已删除。
- 停服快照与切换：10:02:26 停主站，10:02:28 新版本就绪。快照 `vault-before.tar` 171,448,320 字节，SHA-256 `c374b5cf36d1ed9fae0aa033646d538a83433c756fffce5df47f13bc03297f3c`，1108 个普通文件；`tar --compare` 通过，7 个 SQLite 库 `quick_check=ok`。原配置备份为 `10-release.conf.before`。
- 上线后：`omrs.service` active/running、`NRestarts=0`、PID 2711972，cwd 为 `omrs-79dc9e1`；本机 `/api/status` 返回 ok、v3.1.2、419 题。网关 PID 3921995 与启动时间未变。作业帮页 `zyb.js`、`zyb-menus.js`、`zyb.css` 线上字节与发布归档一致。公网首页 200，匿名 `/api/status` 401，符合鉴权边界。上线后错误级 journal 无记录。上线前后 7 个库 59 张表逐表行数一致。

## 未执行验证

- 未用生产登录态浏览器打开作业帮页、核对侧栏页脚，也未用真实作业帮服务搜题或创建草稿；未登录访问根路径返回登录入口页，仪表盘 HTML 字节未能直接比对。
- 未推送 GitHub。

## 回退

把证据目录中的 `10-release.conf.before` 恢复为 `/etc/systemd/system/omrs.service.d/10-release.conf`，执行 `systemctl daemon-reload` 与 `systemctl restart omrs.service`，确认回到 `/root/workspace/apps/releases/omrs-cd6efa1` 并核对 `/api/status` 为 v3.1.0。本次没有数据结构变化，代码回退不需要动 Vault；不得用 `vault-before.tar` 覆盖上线后的数据。
