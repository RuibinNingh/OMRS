# 2026-12-17 审核中心工作台 v2.19.0 生产部署

> **任务**
> - 标识：ai-review-workbench-deploy
> - 状态：已交付

## 背景

用户先授权审核中心改版并要求「然后上线生产我看看咋样」，本轮补充「部署吧」。执行者 Codex，完整模式；只部署已提交的 `fb29adb`（v2.19.0），不推送 GitHub。源提交为 `fb29adb98614931ac3520e4c44c0e1bdbb9dee44`，原生产源码为 `omrs-fc76e66`（v2.18.4）。开工时 `main` 工作区干净。审核中心实现与隔离验证记录见 `2026-12-17_ai-review-workbench.md`。

## 行为变化

生产主站现运行审核中心工作台 v2.19.0，录入框选、逐字段改题和连续审核已供用户体验。部署使用独立精确归档 `/root/workspace/apps/releases/omrs-fb29adb`，依赖沿用原生产虚拟环境。Vault 快照和发布证据保存在 SSD 私有目录 `/mnt/storage/archives/omrs/releases/OMRS-v2190-ai-review-b7b2c532405c/`；上一版源码与完整 Vault 备份均保留。

## 影响文件

- 新增本日志，记录发布授权、精确归档、生产切换与核验结果。
- `AI/logs/log.md` 由 `python3 tests/check_docs.py --write-log-index` 自动重建。
- 本任务没有修改业务源码；生产仅切换主站 systemd drop-in `/etc/systemd/system/omrs.service.d/10-release.conf`，作业帮、框选、Nginx 与 Tunnel 配置未改。

## 已执行验证

- `python3 deploy/artifact_storage.py check`：SSD 挂载、UUID、设备与可用空间检查通过；证据目录权限为 `0700`。
- 从 `fb29adb98614931ac3520e4c44c0e1bdbb9dee44` 生成候选 Git 归档，1842 个源码文件逐项哈希一致；复用 `/root/workspace/apps/releases/omrs-zyb-deps-20261011/.venv`，候选版本为 v2.19.0。
- 在候选归档依次执行 19 组门禁，全部退出码为 0：`check_ui.py` 零问题；对比度 58 组全达标；文档 185 份、0 问题、0 提醒；Node 681 项；组件浏览器 38 项；审核相关 unittest 63 项；13 个真实 Chromium E2E 共 536 项通过（含工作台 39、录入 46、草稿、审核、助手、标记整理与练习）。每个 E2E 使用临时 Vault、随机端口，不连接生产数据。
- 切换前生产状态为 v2.18.4、417 道题、0 冲突。预检确认 0 个运行中审核操作、助手／录入／草稿／后台任务、框选操作和恢复意图；保留 20 条长期待审运行提案，没有废止这些记录。
- 停服期间创建并验证 SSD 备份：Vault 与维护目录、网关私有数据合计验证 1747 个文件和 10 个 SQLite 数据库，数据库 `integrity_check` 均通过。
- 首次切换脚本在原子写入新 drop-in 后遇到 `Path.chown` 不存在的 `AttributeError`，尚未执行 daemon-reload。立即用 `os.chown` 恢复 root 属主，执行 `systemctl daemon-reload` 并启动主站；没有触碰题库或邻接服务。随后复核通过：主站 active/running、PID 865145、`NRestarts=0`、工作目录精确指向 `omrs-fb29adb`，版本 v2.19.0。
- 上线只读核验：417 道题、0 冲突；从备份快照比较 57 张业务表，原数据全部保留；1541 个受保护题库文件哈希一致。作业帮与框选服务 PID、状态未改变，两个健康端点均为 HTTP 200。生产 19 个版本化 JS/CSS 资源内容哈希、immutable 缓存和 ETag 304 全通过；公网匿名入口 HTTP 200、未认证 `/api/status` 为 401；切换后主站 error 级日志 0 条。

## 未执行验证

- 未持 PIN 登录生产页面实测审核操作；生产浏览器会话未提供。候选版的真实 Chromium 主路径已通过，用户可登录后直接体验新版工作台。
- 未推送 GitHub，用户本轮授权为部署生产；发布源码 pin 固定为 `fb29adb`。
