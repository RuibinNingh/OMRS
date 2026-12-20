# 2026-12-20 展示板归档生产部署

> **任务**
> - 标识：display-board-archive-deploy
> - 状态：已交付

## 背景

用户在展示板源码归档后要求「上线」。执行者 Codex，完整模式。生产由 `c625afb` 切换到已验收的 `de6f463`，继续使用版本号 v3.2.0。

## 行为变化

生产移除展示板导航、页面、HTTP 接口和 MCP 工具。旧书签在登录后的应用内回到仪表盘。源码集中保存在 `archive/display-board/`，历史展示板文件原位保留。普通 A4 PDF 和 HTML 导出继续可用。

## 影响文件

- `AI/environment.md` 更新生产提交、运行目录及回退资料。
- 本任务日志及脚本生成的 `AI/logs/log.md`。
- 生产新增源码归档目录 `/root/workspace/apps/releases/omrs-de6f463`，沿用现有虚拟环境。主站的 `/etc/systemd/system/omrs.service.d/10-release.conf` 原子切换至该目录。

## 已执行验证

- SSD 门禁通过。发布证据保存于 `/mnt/storage/archives/omrs/releases/OMRS-display-board-archive-69f2ac6b404d/`。精确 Git 源码归档与解包后的 1755 个文件逐项校验通过，归档 SHA-256 为 `748693b2f44dcb9039d0f31aa394fb6b9a663fa29a0175adf9266ac20f4813f6`。
- 候选使用生产解释器、临时 Vault、随机端口，并清除生产控制变量。浏览器导出闭环通过 41 项。旧展示板 API 返回 404，旧书签回到仪表盘，页面无展示板入口，MCP 登记的 41 个工具均不属于展示板。首次自编检查把随机端口误当 URL，修正后在新临时 Vault 通过。
- 切换前及停服后核对助手、草稿、录入和审核。134 个助手运行、7 个草稿后台任务和 193 个草稿提交均已结束，录入及活动审核为零，无恢复意图。32 条运行历史中的待确认记录随库保留，生产无需取消展示板审批。
- 2026-12-20 11:50（北京时间）完成切换。停服快照含 1203 个文件，逐项与原目录校验，SHA-256 为 `e3c9cb6b9b7f1c36b9b2a493f4944068dd8bb775cc19ba6c95341b0a1dab9a58`。上线前后 7 个 SQLite 数据库 `quick_check=ok`，56 张表逐表核对。仅 Ledger 的缓存快照轮换及工作区扫描时间变化，runtime 的 WAL/SHM 文件关闭后清除。题目正文、配置、`boards.json`、纸面日志及既有导出文件字节一致，业务表无变更。
- 主站 active/running，PID 3750413，自动重启 0 次，运行路径为新归档。库内 429 道题，扫描 0 变化、0 冲突。主站本机与公网首页 200，公网匿名业务接口及本机和公网匿名 MCP 均为 401，本机旧展示板 API 404，作业帮健康端点 200。网关与 Tunnel 保持原 PID，主站部署窗口内无 error 级日志。
- 生产 Chromium 验证旧地址保持 PIN 锁屏，主脚本无展示板导入，旧专用资源返回 404。首次打开仪表盘验收因现有 PIN 保护而超时，随后改验锁屏和资源。已登录页面的导航回退由隔离候选覆盖。

## 未执行验证

生产保持已有 PIN 设置，未使用登录会话检查仪表盘，也未用真实题库执行导出、业务写入或授权 MCP 调用。导出、页面回退和 MCP 工具登记使用隔离候选检查。未推送远端仓库。

## 回退

从本次证据目录恢复 `10-release.conf.before`，执行 `systemctl daemon-reload` 和 `systemctl restart omrs.service`，核对工作目录回到 `omrs-c625afb` 与站点状态。回退保留当前 Vault 与 Ledger，快照用于校验和审计。
