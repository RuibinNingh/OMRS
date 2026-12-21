# 2026-12-21 加载、传输与缓存优化 v3.4.0 生产部署

> **任务**
> - 标识：web-cache-deploy
> - 状态：已交付

## 背景

用户原话：「推送和部署生产」「快速」「不需要验证了」。执行者 Codex，完整模式。部署提交 `5ad943c`，生产基线 v3.3.0（`2185ffb`）；代码实现与隔离验证记录见 `2026-12-20_web-cache.md`。

## 行为变化

生产主站升级到 v3.4.0，包含按需加载、静态资源分组缓存、未变化数据的 HTTP 重验证、图片上传暂存复用与视频背景分段读取。主站使用原 Vault、端口与依赖。

## 影响文件

- `AI/environment.md`：更新当前生产版本、源码目录和发布证据位置。
- 本任务日志；`AI/logs/log.md` 由文档脚本生成。
- 生产外部变更：GitHub `main` 快进至 `5ad943c`；systemd `10-release.conf` 指向 `/root/workspace/apps/releases/omrs-5ad943c` 并重启主站。Nginx、作业帮网关及 Vault 路径未改。

## 已执行验证

- `git status --short`：开工时工作区干净；`git ls-remote origin refs/heads/main` 确认 GitHub `main` 为 `5ad943c7ae6524aa5abbe1140f3d11d502fde563`。
- `python3 deploy/artifact_storage.py check` 通过。精确源码归档含 1795 个文件，SHA-256 为 `17760b3a91344b7244c5e8b77a71b1ef48374d14eddd222e276122d5c2825384`。停服 Vault 与 `.omrs-maintenance` 快照含 1432 项，SHA-256 为 `f6f50f24ea353d819802c125f6a38ce4a4fa3443e9955fd64a4213c335918a08`；证据在 `/mnt/storage/archives/omrs/releases/OMRS-v340-d18e56f6ca1c/`。
- 重启后 `systemctl is-active omrs.service` 为 `active`，进程工作目录为 `/root/workspace/apps/releases/omrs-5ad943c`；本机 `/api/status` 返回 `ok`、v3.4.0、429 道题。第一次请求发生在监听端口就绪前，稍后重试成功。

## 未执行验证

按用户要求未运行测试、门禁、逐表数据比较、公网检查或浏览器验收。上线后只做了 systemd 就绪和本机版本确认；版本实际功能仍以此前隔离验收为依据。
