# 2026-12-26 部署 v3.7.0：数据复盘改版

> **任务**
> - 标识：data-review-overview-deploy
> - 状态：已交付

## 背景

用户原话：「开始,最后上线生产」「把没有提交的补一下,合并main,推送GitHub」。执行者 Claude Code，完整模式。生产由 v3.6.0（`4b1515c`）切至 v3.7.0（`4cccb14`）。实现见 `2026-12-26_data-review-overview.md`。

## 行为变化

- 数据复盘的三个新分区上线。接口、题库数据与导出报告未变。
- 此前未推送的 `4b1515c`、`1aad6c1` 与本次提交一并推送 GitHub。

## 影响文件

- `AI/environment.md`、本日志与脚本生成的 `AI/logs/log.md`。
- 外部变更：主站 `10-release.conf` 指向 `/root/workspace/apps/releases/omrs-4cccb14` 并重启。Nginx 与作业帮网关未改。发布证据在 `/mnt/storage/archives/omrs/releases/OMRS-v370-7825d45d505b/`。

## 已执行验证

- 发布目录 1817 个文件，与提交文件数一致；源码归档 SHA-256 为 `63e103eb1690b7247a81335abe42f7dea770cd05aa05f1ddadbeed1591e07356`。
- 发布目录用部署解释器和临时 Vault 运行：`tests/e2e/data.py` 58 项、`shell_router.py` 51 项、`web_cache.py` 通过。
- 切换前五类运行任务均为 0，无恢复意图。停服快照逐文件核对 1326 个文件，SHA-256 为 `552975b4c26b8b4d74a06bdffa64453eaee04d47800ca25b0992c6273f84a6b3`。
- 切换后 7 个数据库、56 张表的原业务列无差异，1270 个原正文、配置与附件无变化或缺失。
- `/api/status` 为 v3.7.0，主站与作业帮网关均 active，重启计数 0，日志无警告。数据复盘六个脚本与提交逐字节一致。公网首页 200，未登录访问状态、分析接口与 MCP 均为 401。

## 未执行验证

- 生产页面需要 PIN 会话，浏览器停在登录页，没有绕过，未在登录后的线上页面操作。
- 实体手机、Safari 与 Firefox 未测。
- 旧工作树 `OMRS-adaptive-backend-final`、`OMRS-adaptive-finalqa`、`OMRS-adaptive-planner`、`OMRS-adaptive-sim` 有未提交的历史改动，未处理。
