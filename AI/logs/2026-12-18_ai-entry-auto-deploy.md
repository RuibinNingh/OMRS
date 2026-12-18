# 2026-12-18 自动录入与助手工具 v3.1.0 生产部署

> **任务**
> - 标识：ai-entry-auto-deploy
> - 状态：已交付

## 背景
用户原话：「快速部署生产」。所属计划 `AI/plans/ai-entry-auto/`，执行者 Codex，完整模式。生产原运行 v3.0.0 / `c09c86f`；v3.1.0 最终发布提交为 `cd6efa1`（功能提交 `3ae5ff8`，本次另修正一个过时的前端测试断言）。Vault 为 `/root/workspace/apps/OMRS`。生产切换与重启由本轮用户明确授权；不包含 GitHub 推送。

## 行为变化
部署后作业帮可把已选题目生成为待审核草稿，审核中心可换候选；AI 助手提供按需加载的作业帮检索、预览和录入任务工具。正式题目仍由用户在审核中心确认写入。

## 影响文件
- M `tests/app/create-zyb.test.mjs`：将候选说明断言同步到现有文案；部署候选的 Node 测试发现旧断言不匹配。
- M `AI/frontend/architecture.md`：登记该测试覆盖候选提示文案。
- M `AI/environment.md`、`AI/plans/README.md`、`AI/plans/ai-entry-auto/progress.md`、本日志及 `AI/logs/log.md`：同步生产版本、计划状态与证据。
- M `AI/logs/2026-12-18_ai-entry-auto-e.md`：仅追加勘误，说明上一轮 Node 通过记录中的一项旧断言未通过。
- 生产外部变更：主站 `/etc/systemd/system/omrs.service.d/10-release.conf` 指向 v3.1.0；Vault、作业帮网关 unit 与配置未切换或清理。

## 已执行验证
- 切换前状态：主站 active/running、`NRestarts=0`，真实 cwd 为 `omrs-c09c86f`，`/api/status` 返回 v3.0.0、419 题；网关健康检查 200。SSD 挂载、UUID、设备及可用空间检查通过。
- 只读任务预检：助手运行 129 条全为 done；草稿任务 7 条全为 done，草稿提交阶段 183 条全为 done；审核库无 running、pending_confirmation、approved 或 applying 操作；runtime 调用记录保留 20 条 `pending_confirmation`，不是进行中写入。恢复 journal 和题目写入意图不存在。
- 最终源码包 `/root/workspace/apps/releases/omrs-cd6efa1` 来自提交 `cd6efa1` 的精确 Git 归档。归档 SHA-256 `58f62f6981f07ee4b0311562289269dc9147333c0f64d8a2d8d274d3a4fbe889`，记录在 SSD `/mnt/storage/archives/omrs/releases/OMRS-v310-release-c1a959e130ab/source-final.tar`。复用现有虚拟环境，没有安装依赖。
- 门禁：Python `unittest` 1207 项在功能提交 `3ae5ff8` 的候选包通过；该包与最终提交的业务代码相同，最终提交仅调整 Node 测试断言和文档。最终包 Node 635/635、文档检查 175 份零问题、UI 纪律零违规、对比度 58 组全过。真实 Chromium 自动录入 E2E 在功能候选覆盖单题、多题、画框、换候选和失败重试，24/24 通过。
- 测试发现并修复一项旧断言：`create-zyb.test.mjs` 仍期待「审核中心也可以再换」，而实际提示为「录入采用首个结果，可在审核中心更换。」。用户可见行为未改变，历史 E 日志按规追加勘误。
- 生产 Vault 副本启动预检：从停服快照解包到临时目录，以最终候选、随机高端口启动；`/api/status` 返回 `ok`、v3.1.0、419 题；三张录入任务表建立且均为 0 项。测试服务已退出，临时 Vault 已清理。
- 停服快照与切换：停主站时间 22:18:23，v3.1.0 就绪时间 22:21:11，停机 2 分 48 秒。SSD 快照 `/mnt/storage/archives/omrs/releases/OMRS-v310-release-c1a959e130ab/vault-before.tar`，155,105,280 字节，SHA-256 `9d6e2fd55876749cbc254b7f10e9c73eaa071cbd3fae2c8b77c98a6b61e10219`；tar compare 与逐文件清单均通过，1091 个普通文件、7 个 SQLite 数据库 `quick_check=ok`。归档目录权限 0700、文件 0600。
- 上线后：`omrs.service` active/running、`NRestarts=0`、PID `2081306`，cwd 为 `omrs-cd6efa1`；本机状态 `ok`、v3.1.0、419 题。网关仍 active/running、原 PID `3921995` 未变、`/healthz` 200。公网首页 200，匿名 `/api/status` 401，符合鉴权边界；错误级 journal 无记录。一个既有 `pydantic_settings` 前向引用 warning 出现在启动日志，服务仍正常就绪，之后错误级日志为空。
- 上下线数据库逐表计数一致、Ledger 1289 条提交不变；仅 `drafts.db` 新增 `entry_jobs`、`entry_items`、`entry_job_reuses` 三张空表。服务未执行任何用户题目写入。完整状态及校验资料在 SSD 证据目录。

## 未执行验证
- 未用生产登录态浏览器操作、真实 AI 模型或真实作业帮服务搜题；没有在生产创建草稿或正式写入题目。
- 最终提交只改 Node 测试断言与文档，全量 Python 单测是在业务代码相同的功能候选 `3ae5ff8` 上执行；最终归档另执行 Node、文档、UI、对比度和生产 Vault 副本启动检查。
- 未推送 GitHub。

## 回退
恢复 SSD 证据目录中的 `10-release.conf.before` 到 `/etc/systemd/system/omrs.service.d/10-release.conf`，执行 `systemctl daemon-reload` 与 `systemctl restart omrs.service`，确认回到 `/root/workspace/apps/releases/omrs-c09c86f` 并核对 `/api/status`。保留当前 Vault、v3.1.0 新增的空表及上线后数据；不得用 `vault-before.tar` 覆盖当前 Vault。
