# 检测服务运维与受管安装

> **速查**
> - 职责：本机 `omrs-boxdetect.service` 的运行参数、资源限制与回退，受管检测服务的安装登记、候选预检与隔离门禁
> - 入口：`services/boxdetect/`、`tools/boxdetect/README.md`、`deploy/` 下的检测 unit 模板
> - 不变量：检测服务与主服务分开运行；未登记实例不提供控制能力；隔离验证一律去掉 `OMRS_SYSTEMD_SERVICE`
> - 必跑测试：`env -u OMRS_SYSTEMD_SERVICE python3 -m unittest tests.test_traincontrol -q`、`env -u OMRS_SYSTEMD_SERVICE python3 tests/e2e/traincontrol.py`
> - 相关：`AI/environment.md`、`AI/training/README.md`、`AI/boxdetect.md`

## 本机检测生产服务

`omrs-boxdetect.service` 与主服务分开，开机自启、失败 3 秒后重启，使用训练 venv 的 onnxruntime，在同仓发布别名的 services/boxdetect 执行 `-m boxdetect_service serve`；只监听 127.0.0.1:18766。受管模型入口为 `/root/omrs-train/managed/active`；当前实际在线 `v2-20260929-b`，SHA-256 为 `f62581b7c28353d5d7799973018a6986e706cd7dcf4fb43ccd10972be4a4c7c3`，输入 640、置信度 0.1，独立内容验收状态为 missing。服务启动加载一次，不热加载训练目录的 current；主服务本次发布没有切换此模型。

资源限制：ORT内部3线程、systemd CPUQuota=200%、MemoryHigh=512M、MemoryMax=1G、Nice=10。`systemctl status omrs-boxdetect.service`查状态，`journalctl -u omrs-boxdetect.service`查错误；`systemctl start/stop/restart omrs-boxdetect.service`会影响线上框选，仅在获得授权后操作。主应用提供方保持local_http，独立连接为http://127.0.0.1:18766并保存主站Key，旧URL配置保持但不再用于新协议；浏览器仅连接主站 `/boxdetect/`，不需Nginx增加路由。

检测unit额外传入 `--data-dir /var/lib/omrs-boxdetect --models-dir /root/omrs-train/managed/snapshots`，StateDirectoryMode=0700、ReadWritePaths仅该私有目录；没有启用legacy-loopback，旧匿名接口返回401。允许外部调用的开关持久化在框选库，unit不强制覆盖；通过既有HTTPS调用仍需Key，内部监听保持127.0.0.1。仓库 `deploy/boxdetect.service` 同样要求显式私有目录，避免ProtectSystem/ProtectHome使默认家目录状态不可写。

三服务代码回退恢复本次源码别名及必要检测unit，执行daemon-reload后按原服务状态启动；受管模型指针独立保持，不随代码回退切换。保留最新Vault、框选私有库、Key与独立连接，不能用旧备份覆盖新增题目或历史；候选的内容验收状态仍须在服务操作历史中核对。

## 受管检测服务安装与验证

安装登记、初始化映射及unit调整步骤见tools/boxdetect/README.md；未登记实例不提供控制能力。候选预检使用systemd-run独立临时单元，MemoryMax=768M、RuntimeMaxSec=30、CPUQuota=200%；结束后清理临时单元，主程序不导入训练框架。要求有效可用内存至少2GiB，并与training.lock互斥。

隔离门禁：`env -u OMRS_SYSTEMD_SERVICE python3 -m unittest tests.test_traincontrol -q`；`env -u OMRS_SYSTEMD_SERVICE python3 tests/e2e/traincontrol.py`。浏览器脚本只注入测试后端，不操作生产unit。正式服务仍限1GiB，登记精确绑定真实Vault，避免隔离实例继承环境误操作。

部署登记使用 `OMRS_BOXDETECT_CONTROL=/etc/omrs-boxdetect-control.json`精确绑定固定unit、Vault与端口；当前生产 `/train`只提供实验和内容复核，设置保留固定进程启停，独立面板拥有模型状态。新版连接已启用，旧模型控制器停用；原managed/active、state.json及其revision保持，不由新的进程重启控制修改。后续生产变更仍须用户授权。

框选流程视觉对比使用 `python3 tests/visual/run.py --ref <基线> --pages create --create-stage process`，会在临时 fixture 中放入一张合成题图与题目／答案两个待提取框，基线和当前使用完全相同的数据；提取结果态由录入 E2E 的四档截图及审计覆盖。
