# 2026-12-03 主机备份与发布归档固定存放 SSD

> **任务**
> - 标识：artifact-storage
> - 状态：已交付

## 背景

用户原话：“能不能一劳永逸的迁移 / 就迁移备份,发布包之类的”。完整模式，仅迁移 OMRS 历史备份、发布与回滚资料，并修正后续主机归档入口；不迁线上源码、Vault、私有服务数据，不重启服务，不改备份管线或自动删除保留策略。

写前保存完整 Git dirty/hash 基线。项目原先干净，Wiki 已有用户改动全部保留；本轮写前保全为 `/root/workspace/backups/recycle/omrs-artifact-storage-20261203-2225/`，带校验清单。没有 stage、commit 或 push。

## 行为变化

固定入口 `/root/workspace/apps/OMRS-artifacts` 指向 `/mnt/storage/archives/omrs`。主机发布/回滚流程使用 `deploy/artifact_storage.py check` 与 `new` 获取 SSD 私有唯一目录；缺少预期挂载、UUID 不符、目录软链或空间不足时拒绝，不自行创建系统盘替代路径。

逐项核实运行进程、有效 unit、Docker bind、备份白名单及相对依赖闭包后，迁移 58 个历史项，原占用合计 15.438 GiB，保留 5 个受保护物理目录。复制共享依赖到 SSD 的归档相对位置，运行中的原依赖不动。完整 SHA-256、元数据与硬链接验证后，旧路径均已替换为逐项兼容软链，隔离原件经再次校验后释放；没有删除历史资料的唯一副本。

## 影响文件

- 新增 `deploy/artifact_storage.py` 和 `tests/test_artifact_storage.py`：挂载/UUID/设备/余量与安全目录创建契约。
- 更新 `README.md`、`AI/README.md`、`AI/environment.md`，新增 `AI/environment/artifacts.md`：主机归档入口、恢复与范围边界；修正部署 Skill 的旧系统盘备份配方。
- 新建本日志，索引由 `python3 tests/check_docs.py --write-log-index` 生成。
- `AGENTS.md` 的修改尝试被保护门禁因审批超时拒绝，未修改，也未换路径重试；协作规则保持原样。工具/文档不宣称能够拦截任意绕过新入口的旧脚本。

## 已执行验证

- TDD：先观察工具缺失、UUID/缺盘及目录/空间守卫的预期失败，再实现并通过 7 项真实临时文件系统测试；初期与文档门禁单测合计 20 项通过。另补充挂载记录设备号与实际目录描述符不符的模拟漂移测试，观察预期失败后，改为比较固定主/次设备号，再验证通过；未实际卸载磁盘。
- 最终 `python3 -m unittest tests.test_artifact_storage tests.test_docs_gate tests.test_source_export -q` 为 29 项通过；`python3 tests/check_docs.py --diff HEAD` 检查 185 个文档，0 处问题、0 条提醒，`git diff --check` 通过。源码导出清单含工具、测试和新分册，排除主机配置及 Vault。
- 跨文件系统 cp 保真夹具：UID/GID、模式、纳秒 mtime、用户 xattr、POSIX ACL、相对软链、硬链接、稀疏文件保真；SSD 返回系统盘的恢复夹具同样通过。
- 58 个历史项加 1 个共享环境归档副本，复制后完整 SHA-256/元数据/内部硬链接组校验通过，67,922 个普通文件已核验，29 个原本有效的归档链接仍可解析。
- 新入口真实写入及读回标记通过，设备号明确是 SSD 而非系统盘；正常挂载检查和唯一目录创建均成功。
- 真实历史 Ledger 恢复到隔离文件：SHA-256 一致，`PRAGMA integrity_check=ok`，20 个表；真实 tar.gz 的源码成员已提取读回核对。
- 主站根页面、状态接口、作业帮与框选健康接口前后均为 HTTP 200；主站版本 v2.18.1，388 道题。三服务 PID、启动时间、重启计数、有效启动配置不变，62 个容器的状态/启动/挂载不变，统一备份配置 SHA-256 不变。
- 58 个旧路径均回读确认指向 SSD，5 个受保护目录仍为系统盘物理目录，未遗留隔离原件。系统盘可用 18.274 GiB，较基线净增 15.413 GiB；`df -hT` 为 19G 可用、92% 使用率，SSD 为 570G 可用。净变化含同期其它服务写入，不等同排他性回收计量。
- 项目仅 8 个本任务路径新增脏状态，Wiki 的 175 个原有状态项保留，只有本任务允许的两个 Wiki 文件哈希变化；历史 Wiki log 原文逐字节保留，项目日志索引只新增本任务一行。受保护的 `AGENTS.md` 与写前副本哈希一致。
- 证据：`/mnt/storage/archives/omrs/operations/migration-20261203/`；系统盘工作证据 `/root/.hermes/cache/scratch/omrs-artifacts-20261203/`。

## 未执行验证

- 没有卸载/拔出生产 SSD，也没有重启宿主或任何服务；缺盘与错 UUID 是隔离测试，不声称真实拔盘/开机恢复通过。
- 不改变业务代码与页面，未做功能发布、浏览器功能回归、整库生产恢复或新增云端上传；历史字节保全不等于每份旧数据库都重新完成逻辑备份认证。
- 没有运行全仓业务/前端/浏览器回归：本轮只新增主机归档工具与文档，不替换生产业务源码；验证范围为工具、文档、导出、完整迁移及线上只读健康。
