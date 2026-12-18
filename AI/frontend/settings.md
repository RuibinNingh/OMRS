# 前端：设置页

> **速查**
> - 职责：外观、访问与安全、AI 识别、AI 助手、AI 框选服务、作业帮服务、数据与存储、服务与运行八分区
> - 入口：`assets/app/features/settings/index.js`，挂载根 `omrs_dashboard.html` 的 `#st-app`
> - 不变量：重启只认新的 `instance_id`；只改免 PIN 网段不重启；AI Key 不回显；外观键名保持兼容
> - 必跑测试：`tests/app/settings.test.mjs`、`tests/app/reauth.test.mjs`、`tests/app/entry-quality.test.mjs`、`tests/app/settings-logs.test.mjs`、`tests/e2e/settings.py`、`tests/e2e/entry_quality.py`、`tests/e2e/settings_logs.py`、`tests/e2e/mcp.py`、`tests/e2e/pwa_login.py`、`tests/test_source_export.py`、`tests/test_log_export.py`
> - 相关：`AI/frontend/shell.md`、`AI/security.md`、`AI/api.md`、`AI/frontend/design-system.md`

## 页面结构与生命周期

`main.js` 注册 `settings` 页面契约；`index.js` 在 `#st-app` 渲染八个静态分区，使用页面动作代理分发按钮、输入和变更事件。`appearance.js`、`access.js`、`ai.js`、`agent.js`、`storage.js`、`service.js` 各管理一个分区；`boxdetect.js` 管理框选连接分区，`zuoyebang.js` 管理独立网关分区；`tuning.js` 管理数据分区的算法表单，`tuning-state.js` 保存参数范围与回执投影。进入时各区读取当前服务状态；离开时撤销事件监听和图片任务轮询，未保存的输入按原行为丢弃，不拦截切页。

左侧导航是 `tablist`，支持方向键、Home、End、焦点移动及 `aria-selected`；上次分区保存在 `localStorage('omrs-settings-section')`，非法值回退到外观。手机端导航横向滚动，分区正文单列。通用样式在 `settings.css`，MCP 区域与其弹窗样式在 `mcp-keys.css`，均使用设计 token。除仍被测试或外部调用的标识外，旧设置 DOM 的 ID 不作为兼容契约。

## 外观与显示

首张卡片「安装为应用」由 `core/pwa.js` 判断：已在应用窗口、非 HTTPS／localhost、或浏览器未给出安装提示时按钮禁用并说明原因；有提示时点击调用浏览器安装框，结果回写说明。

主题、密度与深色题图反相分别使用原有 `omrs-theme`、`omrs-density`、`omrs-invert-img` 本地键；修改后立刻更新 `<html>` 对应属性。首次主题沿用首帧脚本的深色默认值。Ledger 时区使用 `omrs-ledger-time-zone`，修改时发 `ledger:tz` 总线事件，历史记录与仪表盘最近动态按新时区显示；带时区偏移的时间戳才转换，旧的无偏移时间保留原墙上时间。

同一分区的「入口背景」卡片写入当前 Vault 的 `entry_background`：默认黑洞 WebGL 预设，也可切换到自定义并上传图片或视频。浏览器先本地预览，保存时才通过 `multipart/form-data` 上传；支持的文件由服务端再次校验，单文件上限 200MB。自定义模式首版提供「高斯模糊」，滑杆为 0–32px，保存值按0–32px夹取，完整档按保存值显示，其他入口档位最多8px。切回黑洞不会删除已保存媒体，卡片会显示当前文件类型和大小，并提示入口访问设备都能看到自定义背景。

入口动画强度提供自动、轻量、完整、静态，使用 `omrs-entry-quality` 浏览器本地键，修改立即保存，无需点击「保存入口背景」。设置页与入口使用同一纯规则，系统减少动态效果优先；手动重选清除短期自动降级记录。背景内容仍保存到Vault，不同设备的动画强度独立。静态模式下视频和GIF的设置预览显示压缩黑洞静态图，不启动媒体播放；切换强度时预览重绘并暂停旧视频。黑洞预算、自动降级阈值与生命周期见 `AI/frontend/shell.md`。

## 访问与安全

`access.js` 并行读取 `/api/config`、`/api/auth/session` 和 `/api/status`，用运行中 `listen_external` 判断当前暴露范围；读不到运行状态时退回已保存配置。概览显示本机 / 远端、PIN 和免 PIN 网段；保存 `allow_external` 与 `lan_pin_exempt_cidrs` 时，仅运行监听范围需要改变才请求重启。只改免 PIN 网段时立即生效。远端关闭局域网前先确认失联后果。

「已登录设备」卡片由 `devices.js`／`devices-view.js` 读 `GET /api/auth/devices`：每台显示设备名、当前设备／已记住／临时登录标记、最近活动、登录时间、最近 IP 与有效期，当前设备置顶；可改名（共享 `prompt`）、退出单台（共享 `confirm`，退出本机即回登录页）或「退出其他所有设备」。本机直连与免 PIN 网段访问不登录，不出现在列表。

长期会话距上次输入 PIN 满 12 小时后，备份导出／导入／恢复、源码下载、MCP Key 创建与改变局域网访问会先弹 `domain/reauth.js` 的 PIN 框，验证通过后自动继续原操作，取消则报「已取消」；PIN 错误在框内提示并计入失败次数。

访问与安全分区的“外部 AI / MCP”包含能力说明和密钥管理两个面板，由 `mcp-keys.js` 调用 `/api/mcp/keys`、`/api/mcp/keys/update` 和 `/api/mcp/keys/revoke`；结构与元数据投影分别在 `mcp-keys-view.js`、`mcp-keys-state.js`。首屏以可用密钥列表为主，显示名称、短前缀、权限、最近使用和到期时间；ID 与完整时间放在可展开的详情里。已吊销和已到期的密钥进入默认折叠的失效记录，到期时自动更新分组。时间按设备本地时区显示，当天简写为“今天 HH:mm”。刷新保留展开状态，读取失败保留上次成功列表并显示原因，迟到的旧读取结果不覆盖当前状态。

“创建密钥”使用共享 `ui/dialog`：名称可选，默认永不过期，也可指定未来时间；八项权限卡可整卡点击，至少选择一项，默认及依赖见下方「MCP 权限编辑」。请求进行中禁止重复提交与关闭，失败保留表单供重试。成功后同一窗口切换为一次性明文展示，提供复制反馈和“我已保存，完成”。明文只在当前控制器内存和窗口输入框中，关闭窗口、刷新页面或离开设置页时清空值及 `value` 属性，不写入浏览器存储、配置或普通日志；列表刷新仅读取元数据。

吊销窗口显示密钥名称与影响，默认聚焦“保留密钥”；失败可在原窗口重试，成功后密钥立即失效并移入失效记录，草稿和题库保留。写入成功先更新本地元数据，后续刷新失败仍显示已完成的状态。MCP 密钥不会改变 Web PIN、AI 模型密钥或普通 API 权限。

PIN 支持首次设置、更换、空闲分钟与长期登录时长修改、本机停用和远端登出。PIN 为 4–12 位数字，临时登录空闲时间为 5–240 整数分钟；记住的设备闲置 7–90 天、最长 30–365 天且闲置不超过最长，前端用 `state.js` 的 `rememberPolicyError` 与服务端同口径校验，随「保存 PIN 设置」提交；远端更换已有 PIN 须提供当前 PIN，成功后已登录远端跳回登录页。本机仍允许局域网访问时不能停用 PIN。网络或配置请求失败在所属分区显示原因；写操作进行中防重复提交。

## AI 识别

AI 地址、模型、区域提取与分类模型、思考与知识点限制开关经 `/api/config` 保存后立即生效。`ai_thinking` 默认关闭；使用 `deepseek-flash` 时，开启/关闭分别发送 `thinking:{type:"enabled"}` / `thinking:{type:"disabled"}`，覆盖提取、分类等 AI 识图请求及助手图片转述，不控制 AI 助手主模型。其它模型不附思考参数，遵循服务商默认行为。API Key 仅在输入非空时提交；服务端只返回 `ai_api_key_configured`，页面不回显密钥，留空表示保留。清除密钥需确认，单独提交 `clear_ai_api_key:true`。

## AI 助手

「厂商兼容」的 `openai` 显示为「OpenAI（Responses）」，主对话、工具与图片直传连接测试使用 Responses；「通用」、阿里云百炼和 DeepSeek 使用 Chat Completions。API 地址可填到 `/v1`，服务端按选项补全路径；OpenAI 选项也接受完整 `/responses` 或原完整 `/chat/completions` 地址。`agent_compat` 保存值保持 `openai`，协议适配与旧会话转换见 `AI/agent.md`。

`agent.js` 并行读取 `/api/config` 与 `/api/agent/status`：开关、地址、模型、厂商兼容、最大输出 Token（默认 10240，留空恢复默认，允许 1–65536）、三项预算（留空用默认，输入会被夹到默认上限以内）、请求日志开关，以及「主 AI 支持图片」`agent_vision`。输出上限用于助手每轮模型请求，不控制 AI 识别或连接测试；非整数与越界值在页面原地拒绝。开时图片直接发给主模型；关时先用「AI 识别」的转录模型转文字。助手密钥同样只提交不回显，状态行说明是单独配置还是沿用「AI 识别」的密钥；清除提交 `clear_agent_api_key:true`。启用时模型名必填（进程用假模型时除外，此时分区顶部有提示）。保存后发总线事件 `agent:config`，侧栏入口随之显示或隐藏。「测试连接」先保存，再请求 `/api/agent/test`，显示耗时、工具调用结果与图片直传探测的 `vision_ok`（视觉开时）。

「AI 录题方式」可选静默草稿或确认入库，默认 silent；保存 draft_mode 后工具注册表随配置更新。该设置不改变模型或密钥配置，也不把静默录题解释为自动写题库。

## AI 框选服务

`boxdetect.js` / `boxdetect-view.js`管理本机／外部服务、地址、调用Key和私网信任；默认框选提供方单独保存。保存连接不覆盖提供方，空Key保留、显式清除；成功后输入清空，离页清空凭据并使在途回调失效。测试只读取已保存连接，显示真实模型及历史保留说明。

管理链接固定为主站 `/boxdetect/`，面板与检测API共用已有端口；管理员密码在独立面板输入。仅精确登记的本机固定服务显示启动／停止／重启，均需确认；模型切换、Key和历史在面板管理，训练实验另在 `/train`。完整接口与权限见 `AI/boxdetect.md`，浏览器回归为 `tests/e2e/boxdetect_panel.py`、历史文件 traincontrol.py。

## 作业帮服务

`zuoyebang.js` / `zuoyebang-view.js`提供本地／外部独立网关、地址、调用Key、显式信任私网、保存、重新读取、测试已保存连接与打开面板。地址可含安全反代前缀，管理链接保留前缀且不带Key。调用 `GET/POST /api/zuoyebang/service`、`POST /api/zuoyebang/service/test`；本地为OMRS服务器的回环网关，默认8745端口，连接与地址安全契约见 `AI/zuoyebang-service.md`。

输入为密码框，留空保存保留Key；成功后清空，清除须二次确认，离页清空输入及使在途回调失效。面板在新标签页打开，链接不带Key且使用noopener。请求失败保留编辑；运行中禁重复写入。账号观察绑定非敏感服务身份，切换或重新读取其它配置时清空旧观察，同一配置的暂态连接失败可保留最近观察。保存／清除成功发 `zuoyebang:service-changed`，录入页通过domain模块读取设置目标，不跨feature导入。

## 数据与存储

`storage.js` 从 `/api/optimize/summary` 读取数据链、题目文件和图片占用，`storage-state.js` 投影比例与候选大小。Pillow 不可用时禁用扫描与压缩。扫描、压缩均经 `/api/optimize/job?id=` 轮询；任务中显示进度并防重复启动，离开页面暂停本页轮询，再进入时继续查询仍有效的任务。压缩开始前须二次确认，已导出备份的 token 可随请求提供。

备份导出由 `/api/backup/export` 下载 ZIP。导入先确认上传，再向 `/api/backup/import` 取预览，第二次确认后才向 `/api/backup/restore` 发覆盖请求；取消不改变数据。恢复成功后刷新统计和存储摘要。下载、导入和任务错误在数据分区原地显示。

调度页的容量提示可跳至数据与存储分区，学习参数读取结束后定位调度题量设置卡。

## 服务与运行

运行状态取自 `/api/status`。重启前读取 `/api/auth/session` 的 `instance_id`；读不到则不请求重启。发出 `/api/restart` 后每 500ms 探测新实例，最长 90 秒；旧实例仍响应、连接暂断或探测超时都不会刷新。只有读到不同的 `instance_id` 才刷新页面。E2E 用 `page.route` 拦截重启请求，隔离实例移除 `OMRS_SYSTEMD_SERVICE`。

脱敏源码下载直接调用 `/api/source/export`，完成后由 `core/download.js` 下载 ZIP。测试实例的 Vault 是临时空目录，E2E 用固定 ZIP 响应核对前端下载路径；服务端真实打包契约由 `tests/test_source_export.py` 验证，源码包包含可选 `requirements-mcp.txt`，排除 Vault 中的 MCP Key 摘要与明文。

「日志导出」由 `logs.js`、`logs-view.js` 和 `logs.css` 管理。点击「导出日志」打开共享对话框，从 `/api/logs` 读取运行日志与 AI 请求日志的文件名、大小及更新时间。按文件名、类型和北京时间的更新日期组合筛选；日期区间包含首尾日，导出始终保留完整文件。列表初始不选，支持逐项勾选、全选／取消当前筛选结果、重置筛选和清空选择。筛选保留已有勾选，并明确显示筛选外的已选数。

导出将全部勾选的稳定文件标识交给 `POST /api/logs/export`，通过 `core/download.js` 下载 ZIP；服务端限制单次1000份、原始总量256MiB，窗口按清单限额提前禁用超限下载。读取失败可原地重试，刷新失败保留上次列表；刷新发现所选文件缺失时移除并提示。打包失败保留勾选；导出进行中禁重复提交和关闭，离页释放弹窗、取消在途下载并使旧回调失效。关闭后再次打开使用新列表与空选择，不保存浏览器偏好。日志包含现有原文，AI 请求内容的记录开关仍在助手分区；AI维护任务文档不进入此列表。端点及文件范围见 `AI/api/queries.md` 和 `AI/api/mutations.md`。

源码包也包含requirements-zuoyebang.txt和services/zuoyebang的运行源码、测试、安装与vendor清单，不扫描其它services目录；排除网关私有目录、临时目录、数据库与管理员密码。Windows打包脚本保留AI/logs，但同样排除服务运行数据；入口与限制见根README。


## MCP 权限编辑

`session:create` 显示为“创建正式复习计划”，必须同时授予查询；新建密钥默认不勾选，编辑已有密钥按服务端权限原样回显，不自动扩权。能力说明同时列出提交计划审核与查询反馈进度，批准前不创建正式计划。

创建弹窗保留查询/创建草稿两项默认，修订草稿、创建复习计划、保存报告、管理板、删除板和提交题目修改六项默认关闭，说明读权限依赖与网页确认边界。有效密钥提供“权限”按钮，在共享弹窗编辑当前勾选项，经 /api/mcp/keys/update 实时更新；不修改密钥明文、到期和吊销状态。已失效记录不提供编辑入口，服务端也拒绝复活。

## 配置发布回执

配置保存响应含 `revision` 与 `mirror_pending`。普通保存即时发布；调参响应成功时历史已经按新策略完整重算并原子发布。镜像文件同步失败时活动配置仍有效，相关分区显示「配置已生效，配置镜像待同步」，不宣称配置未保存。服务端在启动前处理待同步或冲突，契约见 `AI/data.md`。

「数据与存储」的学习算法参数卡从 `GET /api/config` 读取有效配置。基本参数包括工作日与周末题量、目标回忆范围、新题比例范围。高级区包含 19 项记忆参数和评分、重练、稳定度档位等设置。「恢复默认」从后端默认值填入记忆参数，保存后生效。题量和控制器参数保存后立即参与排期。记忆和评分参数变化时读写侧随历史重放一起发布。

网络错误、超时或服务端异常响应后，表单通过GET核验完整有效参数、发布版本及完成回执；未确认时显示「结果待确认」并保留输入，不断言保存失败。用户可点「核验当前状态」继续核验；明确请求拒绝时保留错误和输入。离开页面后的在途回包不再写入卸载控件。行为回归在 `tests/app/settings-tuning.test.mjs`，真实等待、调参即时生效、拒绝保留、镜像待同步及断连核验在 `tests/e2e/settings.py`。

备份 ZIP 先经 `core/uploads.js` 原字节分块暂存，再用 `{upload_ref}` 调 `/api/backup/import` 校验；上传或校验失败保留当前库，覆盖恢复仍需用户核对预览后明确确认。备份包括完整领域数据库、配置、附件与 Ledger，恢复后的界面重新读取统计和存储占用。

`question:propose` 显示为「提交题目修改提案」，新密钥默认不勾选，须同时有查询权限；允许提交正式题目有限字段提案，批准与人工修订在审核中心进行，MCP 密钥不能批准自己的提案。设置页只显示服务端权限元数据，旧密钥不自动扩权。

## 标记整理工具

MCP 创建与权限编辑窗口提供「整理标记与题目归类」「合并与删除标记」两个复选框，默认均不选中；保存原样授予，服务端检查组合依赖。

## 调度提醒

外观与显示底部「调度提醒」卡片提供「管理提醒素材」直达复习调度的素材标签；生成、导入、删除和默认选择统一在素材库管理。revision保护默认并发保存；已有Session与本次导出选用见`AI/export.md`。MCP高级权限包含问题查询、问题写审核与「新增提醒素材」三项，均不默认勾选；提醒权限不能删除或改默认。

## 掌握度与价值口径

算法设置的目标区间文案使用“目标记忆预测”，键target_recall_min/max和校验数值范围保持原有契约，与答案掌握度独立。

录入页链接 settings?section=access&focus=mcp 将焦点放在 MCP 密钥创建按钮上。

草稿配图在审核中心手动画框。助手设置不需要填写框选策略。
