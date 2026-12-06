# 2026-12-06 A4 单栏部署与 main 同步

> **任务**
> - 标识：a4-single-left-deploy
> - 状态：已交付

## 背景

用户原话：“部署生产”“看看工作区,合并所有修改然后提交main”“应该还有一个审核中心的,不知道有没有合并”“确保GitHub和本地均最新”。关联已交付的 `2026-12-06_a4-single-left`（单栏左半页实现）及先前工作区中的 SSD 归档工具。完整模式；用户明确授权合并当前工作区所有改动、提交 `main`、推送 GitHub 与生产部署。

开工时本地 `main` 为 `50ae727`，包含审核中心 `ace9975` 与记录提交 `50ae727`，但 GitHub `origin/main` 仍为 `47d65f6`（本地 ahead 2）。另有 21 个已修改／未跟踪路径：A4 单栏改动，以及先前尚未提交的 SSD 归档工具任务；均按用户要求纳入本次主线提交。生产独立运行 `/root/workspace/apps/releases/omrs-ace9975`，API 为 v2.18.4、392 题。

## 行为变化

- A4 单栏仅排在双栏左栏宽度，题目和题图不再拉伸到整页；参数面板示意已同步。
- SSD 备份与发布归档工具和既有文档进入 `main`。
- 审核中心已在提交历史中：`ace9975` 功能、`50ae727` 生产记录；本次将其一并同步 GitHub。
- 生产主站切换至 `/root/workspace/apps/releases/omrs-fc76e66`，维持 v2.18.4，不改版本号。展示板、双栏和屏幕版不变。

## 影响文件

- 实现提交 `fc76e66`：21 个文件，含 `omrs/export_templates/a4.css`、`a4-layout.js`、`a4.js`，调度导出面板 JS/CSS，A4 与调度导出真实浏览器测试，A4／API／数据／前端文档；同时收录 `deploy/artifact_storage.py`、对应测试、`AI/environment/artifacts.md` 及归档任务文档。完整列表以 `git show --stat fc76e66` 为准。
- 本任务新建日志与由 `tests/check_docs.py --write-log-index` 生成的 `AI/logs/log.md` 行。
- 生产外部变更：仅主站 `/etc/systemd/system/omrs.service.d/10-release.conf` 的 release 路径切换；不更改 Nginx、作业帮或框选 unit。

## 已执行验证

- 提交前工作区：相关 unittest 41 项、pytest 7 项、调度导出真实隔离服务 E2E 41 项、组件浏览器 38 项、全仓 Node 675 项通过；`check_ui.py` 全零违规，`check_contrast.py` 58 组通过，`check_docs.py --diff HEAD` 检查 185 份文档 0 问题，`git diff --check` 通过。
- 精确 Git 归档候选 `omrs-fc76e66`（1833 个跟踪文件）重跑 unittest 41、pytest 7、导出 E2E 41、组件浏览器 38、Node 675、UI 纪律与对比度门禁均通过；普通文档门禁 185 份 0 问题。因 Git 归档不含 `.git`，候选上的 `check_docs.py --diff fc76e66` 不适用；工作区提交前的差异门禁实际通过。候选 venv 无 pytest，使用 `/usr/bin/python3` 从候选源码目录执行 7 项通过。
- SSD 挂载/UUID 检查通过。回滚目录：`/mnt/storage/archives/omrs/releases/OMRS-v2.18.4-a4-single-left-rollback-ac9b9c58d638/`。一致 Vault 快照 `vault-before.zip` 含 1667 个文件、9 个 SQLite 库、405,734,590 字节；ZIP CRC、清单内所有文件大小与 SHA-256 验证通过。回滚目录 1994 个文件由 `MANIFEST.sha256` 逐个校验通过，包含旧 release 副本、原 systemd drop-in、部署回执和差异补丁。快照按既有备份契约重建投影并导出兼容 CSV；未恢复或回灌。
- 部署后 `omrs.service` active/running、NRestarts=0、工作目录为 `omrs-fc76e66`，PID 从 `848210` 变为 `1112898`。只读 `/api/status`：v2.18.4、392 题、`conflict_count=0`；根页 HTTP 200。作业帮与框选 PID 未改变。
- 匿名真实 Chromium：生产入口 HTTP 200、标题 `OMRS · 入口`、视口 1440×1000、`pageerror=0`、`console.error=0`，没有非 GET 请求。没有登录，未访问已登录导出面板，也没有触发业务写入。
- 首次 GitHub 推送将 `main` 从 `47d65f6` 快进到 `fc76e66`，其中包含审核中心两笔提交；本部署记录另作 docs 提交并推送。最终操作后再次核对 `main`、`origin/main` SHA 相同且工作树干净。

## 未执行验证

- 未登录生产会话、未用真实题库发起导出；功能链由隔离 Vault 与精确候选 E2E/PDF 覆盖。
- 未用实体打印机、Windows Edge 或真实手机；未跑全仓后端所有测试及所有页面 E2E。
- 生产浏览器只检查匿名入口，不宣称已登录用户的计划页或导出 UI 通过。
