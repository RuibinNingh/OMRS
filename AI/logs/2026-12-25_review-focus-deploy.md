# 2026-12-25 审核中心 v3.5.0 独立分支生产试用部署

> **任务**
> - 标识：review-focus-deploy
> - 状态：已交付

## 背景

用户原话：「1.可以 2.可以 做完一版先上生产我看看再决定要不要合main和提交GitHub」，本轮要求「继续」。执行者 Codex，完整模式。接续已交付的 `2026-12-25_review-focus.md`：实现提交为 `569c421`（v3.5.0），独立工作树 `/home/ruibinningh/worktrees/OMRS-review-focus`、分支 `claude/review-focus`。开工时该工作树与主工作树均干净；生产仍为 v3.4.0 `5ad943c`，`main` 为 `7805dbc`。用户已授权生产试用，未授权合并 `main` 或推送 GitHub。

## 行为变化

- 生产已切换至 v3.5.0：审核页进入即显示请求，处理后推进下一项，录入先看只读对照，其它页面新请求合并提示。
- `omrs.service` 的 `10-release.conf` 指向 `/root/workspace/apps/releases/omrs-569c421`。原 Vault、端口和依赖沿用；独立作业帮网关保持原进程与运行目录。
- 生产两份既有待审草稿保留，未批准、修订或丢弃。代码回退保留当前 Vault，旧发布目录和停服快照均已保存。

## 影响文件

- `AI/environment.md`：记录实际生产源码、独立分支、回退入口和验证边界。
- 本次任务日志及脚本生成的 `AI/logs/log.md`。未修改业务代码，未改 `main`，未推送远端。
- 发布证据位于 `/mnt/storage/archives/omrs/releases/OMRS-v350-3a5e907dd72f/`；生产外部变更仅为主站 unit 切换及重启。

## 已执行验证

- `git status --short`、`git log --oneline`、`git diff --stat 7805dbc..HEAD`：独立分支实现已提交，发布目录全部 1,808 个 Git 文件逐字节与提交工作树一致。源码归档 SHA-256 为 `2b043f89e91500d167c72190b5cf21ef5a7f792dfbd08e095533171163c5d0ae`。
- `python3 deploy/artifact_storage.py check`：SSD 挂载、UUID、权限和剩余空间检查通过。发布前只读检查助手、运行记录、审批应用、草稿任务及录入队列，无执行中任务和恢复意图。历史运行记录中的待确认状态未当作正在执行任务处理。
- 使用发布目录的部署解释器，在临时 Vault、随机端口且清除 `OMRS_SYSTEMD_SERVICE` 与 `OMRS_BOXDETECT_CONTROL` 后运行 `tests/e2e/ai_review_focus.py`：47 项通过；`python -m unittest tests.test_ai_review tests.test_problem_store -q`：37 项通过。日志分别为 `focus-check.log`、`backend-check.log`。
- 停服后归档并逐文件解读核对 1,275 个文件，快照 SHA-256 为 `ffff27cb4fa0aba25b017115faabb8418e61a730b2aa509073a61641ca2d22f3`。源码与快照均在 SSD；快照包含 `错题/` 和 `.omrs-maintenance/`。
- 首次切换的全列核对发现扫描时间与派生快照差异，自动回退 v3.4.0；题目、草稿及原始文件无变化，证据保留在 `attempt-1/`。复核代码与回退后数据确认：`workspace_fingerprint.last_seen_at`、`workspace_scan_status.last_scan_at` 为启动扫描时间，`snapshots` 是已有 Ledger 事实的派生缓存，会追赶现有 head 并轮换两个缓存点。后续核对保留全列差异记录，单列扫描时间，快照额外核对 `seq`、`head_hash`、`created_at` 与原 Ledger 事实，未排除审批库或其它业务列。
- 第二次切换成功：7 个数据库、56 张表的原业务列无差异；1,219 个原正文、配置与附件文件无变化或缺失，快照来源校验通过。证据为 `data-check.json`、`private-db-before.json`、`private-db-after.json` 和正文哈希清单。
- `systemctl show` 与进程目录确认主站从 `omrs-569c421` 运行，`/api/status` 返回 `ok`、v3.5.0、453 道题；作业帮网关仍为原 PID `3921995`、目录 `/root/workspace/apps/zyb-gateway`，`/healthz` 正常。公网未登录 `/api/status` 返回 401，鉴权保持有效。
- 初次线上浏览器检查复用了无 PIN 测试库的导航等待条件，在生产被正常重定向登录页而超时；未发起写请求，也未绕过登录。随后改为明确检查未登录入口、线上待审清单和资源字节，17 项全部通过，结果见 `browser-check.json`；8 个核心资源逐字节与候选目录一致。
- 文档门禁：开工复核 `python3 tests/check_docs.py --diff 7805dbc`，182 个文档、0 处问题、0 条提醒；收尾生成日志索引后运行 `python3 tests/check_docs.py --diff HEAD`，182 个文档、0 处问题、0 条提醒；`git diff --check` 通过。

## 未执行验证

- 没有生产 PIN 会话，未在已登录的线上审核页执行交互或审批；线上两份真实草稿留给用户试用。卡片布局、自动显示、处理推进和提示卡由同一发布包的 47 项隔离浏览器测试覆盖。
- 本轮没有重跑全量单测、全部页面回归和视觉对比：实现未变化，这些验证保留在原实现日志；本轮补跑部署相关回归与线上只读核对。
- 实体手机触屏未验；手机结果来自 390px／320px 浏览器。合并 `main` 与推送 GitHub 等待用户试用后的决定。
