# 2026-12-18 录入收敛 v3.0.0：验收、网关独立与生产部署

> **任务**
> - 标识：ai-entry-only-deploy
> - 状态：已交付

## 背景
所属计划 `AI/plans/ai-entry-only/`，执行 H1–H4。用户原话：「验收一下，现在到哪一步了」「你直接把全部做完吧，到时候上生产」；此前授权「你可以用sudo提权」「训练数据和冗余数据备份到 1TB SSD 后删除」「生产记得帮我清理点没用的图片」。执行者 Claude Code，完整模式，以 sudo 操作生产。代码基线 `c09c86f`（Codex 的 C1–C5），生产开工版本 v2.20.0（`omrs-cf2615d`）。未推送远端。

## 行为变化
- 生产主站为 v3.0.0：录入页只有 AI 录入与快速录入；收件箱、AI 训练、标注、框选服务入口与接口下线；作业帮固定连接官方地址。
- 作业帮网关改由独立项目 `/root/workspace/apps/zyb-gateway` 运行；`omrs-boxdetect.service` 已卸载。
- 生产 Vault 删除收件箱、标注与框选数据，另删 17 个无引用图片；`/root/omrs-train`、`/var/lib/omrs-boxdetect` 删除；9 个旧发布目录移到 SSD 并留软链。

## 影响文件
- M `AI/environment.md`：生产版本、运行目录、快照路径、网关独立项目、下线数据归档、sudo 事实。
- M `AI/plans/ai-entry-only/progress.md`、`AI/plans/README.md`：H1–H4 完成、计划变更登记、遗留。
- A 本日志；M `AI/logs/log.md`（脚本生成）。
- 仓库外：`/etc/systemd/system/omrs-zuoyebang.service`、`omrs.service.d/10-release.conf` 改写；删除 `omrs-boxdetect.service` 与 `/etc/omrs-boxdetect-control.json`（原件均在 SSD 证据目录）。
- 新增临时本地分支 `zyb-gateway-split` 用于拆分，网关克隆完成后已删除。

## 已执行验证
**验收 C1–C5**：项目虚拟环境 unittest 1183 OK；node 639/639；`check_docs --diff 28d9b0e`、`check_ui`、`check_contrast` 全过；E2E `create.py` 双宽度、`drafts.py` 78/78、`zuoyebang_service.py` 25/25；隔离实例截图核对录入页与设置。首次误用系统 Python 有 15 个失败，全为缺 playwright，换环境后全过。

**H1**：`git subtree split` 自 `d79de08`，树与 `services/zuoyebang` 一致，且与线上运行目录 `omrs-819d297` 逐文件一致。独立 `.venv` 固定 Pillow 12.3.0、segno 1.6.6（同线上）；网关测试 64 OK。本地未入 Git 的旧验收日志已拷入。unit 切换后 cwd 为新目录，本机与公网 `/healthz` 200，经 Key 查询 `local_session_ready`、`has_account_credential` 均为 true。

**H2 预检**（`preflight.json`）：Ledger 题目投影 491、提交 1287；运行记录无 running；助手运行全部 done；审核库无待处理；草稿无待审或进行中任务；收件箱 65 个创建操作均 applied；无题目引用收件箱或标注路径。候选从发布目录跑关键单测 74 OK、`create.py` 双宽度通过；用生产 Vault 副本试启动 v3.0.0：418 题、作业帮经官方地址 connected、日志零错误。

**H2 切换**：发布目录 `omrs-c09c86f`（源码 tar SHA-256 `0044402499b3e05f858d0c45c09df7451d51940ca58b082cb5a65c5a0f3fa383`）。停服快照 `vault-before.tar` 420,679,680 字节，SHA-256 `65adf228f677304ae98bd0446e4bbaa28db5d6a78336481211c8ca6f246a0775`，tar compare 一致；停机约 1 秒。上线后 cwd 正确、NRestarts 0、日志无 warning；10 个 SQLite `quick_check=ok`，Ledger 提交 1287/链头 1287 不变；公网 `/` 200、未登录 `/api/status` 401。生产配置经官方地址查询网关 connected。框选服务停止、禁用、删除，18766 不再监听。

**H3**：归档目录 `/mnt/storage/archives/omrs/backups/OMRS-retired-data-888facf64509/`：vault-retired 688 文件、var-lib-omrs-boxdetect 2、omrs-train 27807、omrs-workdir-leftovers 101，每份有逐文件 SHA-256 清单与软链清单；tar compare 通过后，再用独立脚本从 tar 重算哈希逐一比对，0 不一致，之后删除。Vault 404M→149M，系统盘释放约 6G。旧发布目录逐个 `cp -a`、`diff -r` 一致后删除并留软链；保留 `omrs-c09c86f`、`omrs-cf2615d`、依赖目录。

**H4**：保守规则——附件文件名、草稿图哈希只要出现在任何非图片文件（含数据库原始字节与 WAL）就保留，草稿图另须不属于未丢弃草稿。原估 20 个附件中 19 个仍被 Ledger 内容历史引用而保留。实际删除附件 1 个、草稿图 16 个，共 5.9MB；归档 `h4-images.tar` 与 `h4-images-manifest.json` 校验后删除。代码核对：助手 `expand_images` 捕获缺图 `ValueError`，草稿接口标记 `missing`。

## 未执行验证
- 未用生产登录态在浏览器交互；未在生产做真实作业帮搜题入库与真实 AI 录题（不产生业务写入），留给用户体验。
- 未对 H4 删除后的助手历史页面做生产浏览器抽查；依据为 C2 缺图占位 E2E 与代码路径。
- 未推送 GitHub。

## 回退
代码回退：恢复证据目录 `/mnt/storage/archives/omrs/releases/OMRS-v300-release-3a7ab2f4a081/10-release.conf.before`，`systemctl daemon-reload` 后重启主站；v2.20.0 的框选与网关依赖已移除，回退后这两项不可用。网关回退：恢复同目录 `omrs-zuoyebang.service.before`，其路径经软链指向 SSD 上的 `omrs-819d297`。删除的数据从 H3 归档按清单解包到隔离目录核对后再放回，禁止用 `vault-before.tar` 覆盖当前 Vault。
