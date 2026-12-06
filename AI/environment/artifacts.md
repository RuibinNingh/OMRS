# 主机备份与发布归档

> **速查**
> - 职责：本机运维产生的升级包、源码回滚副本、停服题库快照和发布证据的 SSD 存放契约
> - 入口：`deploy/artifact_storage.py`；主机配置 `/root/.config/omrs-artifacts/storage.json`
> - 不变量：先核挂载与 UUID 再创建目录；拒绝缺盘回退；线上源码、题库与应用内部备份不随归档迁移
> - 必跑测试：`python3 -m unittest discover -s tests -p test_artifact_storage.py -v`、`python3 tests/check_docs.py --diff HEAD`
> - 相关：`AI/environment.md`、`AI/backup.md`、`AGENTS.md`

## 固定布局与边界

主机上的稳定入口是 `/root/workspace/apps/OMRS-artifacts`，指向外接 SSD 的 `/mnt/storage/archives/omrs`。`releases/` 存交付包、发布保全和源码回滚副本，`backups/` 存主机运维生成的题库快照及历史备份，`operations/` 存迁移索引、校验清单和验收证据。目录为 root 私有，不通过 Web 分享。

通用的系统盘发布目录混合了在线源码、共享环境、备份清单引用及其他项目，不能整体迁移或整体替换成软链。只有不被运行进程、配置、备份白名单或保留目录的依赖引用的历史项才能搬走；旧路径保留逐项兼容软链。保留目录的相对依赖也必须留在系统盘，不能只检查该目录自身。

归档不部署应用：当前有效 unit 的源码 pin、Vault `错题/`、作业帮和框选数据、共享解释器都不由本工具迁移。题库内部由应用管理的滚动备份、加密 OneDrive 备份管线与保留策略不变。已有 SSD 历史归档也不重复复制或重新加密。

## 创建新资料

完整模式在主机项目根运行：

```bash
python3 deploy/artifact_storage.py check
release_dir=$(python3 deploy/artifact_storage.py new releases OMRS-release) || exit 1
backup_dir=$(python3 deploy/artifact_storage.py new backups OMRS-vault) || exit 1
```

工具返回 SSD 上已创建的唯一私有目录。将本轮上传包、回滚源码、`git diff`、`git status`、停服快照及清单直接写入返回目录，不先在系统盘积累完整副本。新运行版本需要留在系统盘时，仅放最小运行代码；该目录不能夹带整份题库和大体积发布证据。

工具只创建目录，不做备份，也不承诺备份一致性；数据库快照仍按 `AI/backup.md` 与当前发布流程执行。唯一目录随机后缀避免覆盖已有回滚资料。脱敏源码导出包含 `deploy/` 工具，但不包含主机配置；受限模式只跑隔离单测，不创建主机归档。

## 缺盘拒写

工具核对配置声明的挂载目标、文件系统 UUID、读写状态，并将挂载记录的主/次设备号与已打开的根目录描述符比较，保留配置中的空闲空间余量。根目录须已存在且为规范绝对路径，分类目录拒绝软链；新目录通过已验证目录的文件描述符创建，避免检查后路径切换导致写入另一文件系统。分类与前缀都不接受任意路径。

缺盘、UUID 不符、权限或余量不足均非零退出；调用方不得在失败后自行创建同名系统盘目录。稳定软链本身不是根权限的缺盘保护，正确性依赖此工具和发布流程；绕过工具的任意旧脚本不会自动获得保护。每次新任务都重新检查，不沿用历史成功结果。

单测在独立临时目录验证正常落盘、缺少预期挂载、错误 UUID、目录软链、路径穿越、余量不足和只读检查；另模拟挂载记录设备号与实际目录描述符不符，验证检查后路径设备变化仍拒写。没有为验收而卸载生产 SSD，也不把这些测试说成真实拔盘或宿主重启测试。

## 查找历史资料与恢复

历史迁移索引保存在 `/mnt/storage/archives/omrs/operations/migration-20261203/`；系统盘的写前保全入口是 `/root/workspace/backups/recycle/omrs-artifact-storage-20261203-2225/`。按 `plan.json` 找源路径与物理目标，按逐文件 SHA-256、权限、属主、mtime、xattr 和硬链接清单核对，不只检查软链存在。

旧引用仍可经兼容软链读取。需要恢复文件时先校验 SSD 挂载和目标清单，再复制到全新的隔离目录做验收；不要直接覆盖当前 Vault。若确需撤销存储迁移，应逐项复制回系统盘、校验后原子替换对应软链，不回滚整个通用发布目录。必须保留当前数据、有效源码 pin 与未提交工作。

迁移只证明历史资料字节与元数据保全，不把旧热拷贝数据库重新认证为一致性备份，也不代表增加了独立云端副本。没有自动删除历史备份；SSD 仍有容量上限。
