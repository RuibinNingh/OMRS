# 作业帮官方服务客户端

> **速查**
> - 职责：调用 Key 存储、唯一服务地址、状态与搜题网络边界
> - 入口：`omrs/zuoyebang/service_config.py`、`omrs/zuoyebang/targets.py`、`omrs/zuoyebang/gateway.py`
> - 不变量：只连官方地址，不回显 Key，服务配置或库世代变化后旧任务不发布
> - 必跑测试：`tests/test_zuoyebang_service.py`、`tests/test_zuoyebang_service_http.py`、`tests/test_zuoyebang_service_jobs.py`、`tests/e2e/zuoyebang_service.py`
> - 相关：`AI/zuoyebang.md`、`AI/security.md`、`AI/frontend/settings.md`

## 连接与配置

OFFICIAL_URL 固定为 `https://home.ruibin-ningh.top:8472/zuoyebang`。所有客户端使用同一构建。设备会话、签名、账号与上游协议由独立服务管理。客户端只使用 GET /api/v1/status 和 POST /api/v1/search，路径追加在官方前缀之后。状态仅保留白名单字段和最近 100 个脱敏事件。

私有文件规则见 `AI/data/storage.md`，Web 接口见 `AI/zuoyebang.md`。只读操作忽略旧地址、模式和私网信任选项，不改写磁盘。提交这些字段返回 400。Key 缺失时不发起网络请求，状态与搜题均提示先配置。

## 网络与发布

目标必须逐字匹配常量。DNS 最多等待 3 秒，拒绝空结果、超过 32 项、任一非公网地址或错误端口。固定首个合规地址，TLS 校验原域名。网络与 DNS 分别限制为 4 路并发。不使用环境代理，不自动重试，拒绝重定向。连接、握手、读取共享截止时间。状态为 10 秒及 128 KiB，搜题为 45 秒及 24 MiB，拒绝非 identity 编码及不完整响应。

请求在锁外执行。快照记录 Key、revision 与 Vault 世代，发布前重新核对。服务错误不转发原文。搜题将原件编码后随年级发送，客户端保存来源、渲染题图并经人工核对创建。图片资源下载另按 `AI/security.md` 处理。
