# 全库备份与恢复

> **速查**
> - 职责：独立数据库一致捕获、备份预检、可恢复目录交换与启动恢复
> - 入口：`omrs/backup_store.py`、`omrs/vault_lifecycle.py`、`omrs/optimization.py`、`omrs/cli.py`
> - 不变量：提交标记前保留旧库，标记后保留新库；维护 journal 位于被交换目录之外；数据库采用 SQLite 在线快照
> - 必跑测试：`tests/test_backup_recovery.py`、`tests/test_migration_compat.py`、`tests/bench_backup_runtime.py`
> - 相关：`AI/api.md`、`AI/data.md`、`AI/security.md`、`AI/ledger.md`

## 屏障与锁顺序

所有 Vault 磁盘入口先取得生命周期租约，再取得业务写锁、模块锁及数据库事务。`open_sqlite` 把租约保持到连接关闭；嵌套租约引用计数允许连接按任意顺序关闭。线程共享／独占屏障与跨进程文件锁共同保护目录交换。维护从没有普通租约的入口开始，禁止共享锁升级。模型请求、压缩计算、轮询和下载发送不持业务写锁；后台任务捕获 Vault 世代，每次短磁盘操作重新核对。

维护目录位于 Vault 根的 `.omrs-maintenance/`，不随 `错题/` 被恢复。`generation.json`、`storage.lock`、恢复预检、`restore-journal.json` 和 `question-updates/` 题目写入意图在这里；维护目录、交换目录与备份文件不接受符号链接。恢复增加世代，旧后台扫描、草稿提取和助手运行无法将迟到结果写到新库。恢复废止 Web 会话、上传引用、确认和相关缓存，客户端重新读取题库；受管检测操作进行中拒绝目录恢复。

## 创建备份

在独占屏障和业务写锁内先收束题目文件写入意图，再更新按需 CSV、捕获普通文件清单，并对所有可识别 SQLite 文件调用 `Connection.backup()`，包含 Ledger、助手、草稿、运行记录、统一审核库与 MCP 技术库。无法安全收束的题目 journal 拒绝备份，防止捕获无事实的新文件。备份不直接打包活动 WAL／SHM。数据库快照执行完整性检查；清单记录每个文件的路径、大小、SHA256、数据库版本和快照编号。

旧库顶层零字节 `.omrs/inbox.db` 仅作为占位文件原样备份。恢复时先核验归档原清单与全部文件，再从暂存树剔除 `.omrs/` 内的 inbox、inbox.db、annotate、training、trainpanel 与 boxdetect，随后归一化数据库。保留草稿、助手、题目附件和作业帮记录。

普通文件清单不含备份清单自身和 `.omrs/sessions.json`（记住此设备的长期会话摘要）：恢复不会带回旧设备登录，导入预检与交换前后的目录核对也忽略该文件，登录活动不会让备份判定为并发改动。

普通文件逐块复制到 staging。复制前后核对文件身份、修改时间及内容；数据库通过持久只读连接的 `data_version` 检测外部并发改动。外部编辑器不受租约约束，检测到变化最多重试两次，仍不稳定时明确失败。屏障释放后从磁盘 staging 压缩成临时 ZIP，HTTP 按块发送并删除临时 ZIP，不累计整个归档到内存。冻结时间单独记录。

## 导入预检

导入接受旧 ZIP、multipart 或完成的分块上传引用。ZIP 只接受 `错题/` 顶层，不允许路径穿越、重复大小写或 Unicode 归一化冲突、链接和特殊文件；展开上限 32 GiB／20 万条目（含目录），同时核对可用磁盘空间。逐文件解压校验 CRC，新格式另核对哈希清单和文件集合。

上传引用必须属于当前操作者且用途为backup；安全打开普通非链接原件，锁外分块复制并核对完成时SHA256和长度，复制结束再用短租约复查世代、期限和身份。同长度篡改也拒绝预检；临时副本无论成功或失败均清理。正式恢复只接受JSON布尔 `confirm:true`，字符串或数值不能代替确认。

复制发现源文件持续增长时，在写入下一块前按已完成的声明字节数拒绝，不能超量暂存。JSON引用元数据受普通JSON限额约束，raw ZIP/multipart使用独立备份传输限额。

预检在目标 Vault 同一文件系统 staging 内归一化数据库，验证 Ledger 链，初始化配置并补齐未完成逐卡回执，再扫描题目。完成后刷盘并固定 staging 内容摘要及目录身份。正式恢复前再次核对。预检 ID 有效期一小时；同一世代之外的预检不得恢复。

旧 ZIP 仍能导入，但缺失的 WAL 或历史文件若没有可信清单，无法凭一个可打开的数据库证明完整；接口通过 `manifest_verified:false` 区分，不能称为已验证的完整历史快照。

## 目录交换与中断恢复

journal 使用原子替换与文件、目录刷盘，顺序为 `prepared → old_moved → new_installed → committed`。旧目录保存在同文件系统操作目录中，新目录安装后在可回退阶段初始化运行库、配置与当前参数投影，通过后才写提交标记。

提交标记前任何异常回旧目录；进程在 rename 与下次 journal 写入之间中断，也按目录身份恢复。提交后保留新目录；旧目录清理失败返回 `cleanup_pending`，journal 保留到下次启动重试。无法证明目录身份、存在目录冲突或损坏 journal 时拒绝启动，保留所有材料，不创建空题库掩盖问题。

CLI 在读取配置、初始化数据库、补齐回执和扫描之前调用目录启动恢复与题目写入恢复。只读正文盘点遇到待恢复 journal 拒绝执行。Schema 迁移后不能只回退源码；本次发布的升级与回滚演练及后续新增数据保留方式见计划目录中的发布材料。

目录交换前先废止当前库的未终结审批；新库安装后再废止备份带来的审批。统一审核库的运行中、待确认、已批准和执行中操作标为中断，旧 MCP 确认库的未终结操作标为冲突，错误均为 `vault_changed`。恢复失败回旧库也保留失效结果，旧许可不能重新批准。启动收束目录交换后同样执行该失效步骤，读取操作或运行记录不重放业务；正式题目旧世代 journal 不补写或回滚新库。

## 验证

`tests/test_backup_recovery.py` 验证独立库 WAL 已提交行、嵌套连接与跨进程屏障、旧任务世代、所有 journal 阶段、rename／fsync 故障、交换间隙进程中断、预检篡改、提交后清理失败与重试，以及恢复成功/失败后的旧审批失效。`tests/test_question_update.py` 验证题目中断写入的事实、文件所有权与旧世代边界。

容量命令：`python3 tests/bench_backup_runtime.py --vault <临时合成题库> --samples 5`。题库由 `tests/bench_data_runtime.py --keep` 生成，必须含真实 Markdown 与正文 blob。报告实际样本数、P50／P95、峰值 RSS 与冻结时间；禁止连接真实 Vault。

## 标记整理批次

备份冻结前先恢复标记整理 journal；已提交回执只清理材料，未提交且身份一致才回滚，冲突保留现场。恢复后的旧世代意图不能写新库。

## SVG 附件

全库快照按完整文件清单保存静态SVG原件及被旧正文引用的历史附件，恢复预览的image_files计数包含SVG。恢复不会重新编码或优化图形；正文恢复后由共享读取器继续核对格式与受管内容哈希。备份恢复字节一致性由 `tests/test_question_svg.py` 验证，规范见 `AI/question-svg.md`。

## 问题、附件与提醒

在线捕获遍历全部普通文件和SQLite，因此包含problems.db、problem-assets与Ledger内的Session提醒快照；问题写遵守同一生命周期屏障。整库恢复替换独立问题事实并增加世代，废止恢复前和备份中的AI待审核许可，不在普通GET中重放业务。问题读取和学习状态恢复彼此独立；回归见`tests/test_problem_store.py`。

错因正文随原题Markdown捕获，身份索引、关联、审计和幂等回执随problems.db捕获；Ledger同时保留正文历史。创建备份先收束`.omrs-maintenance/reflections/`的未完成写入，避免备份文件与回执处于半提交状态；恢复后旧世代意图不写新题库。错因归并与进程中断回归见`tests/test_reflection_markdown.py`。
