# 执行说明 P1：长期登录与 PWA 基础

- **执行者**：Codex · 完整模式（需要真实浏览器；真机项可列为未执行）
- **总纲**：`AI/plans/ux-pwa-redesign/plan.md` §3.4、§4、§6
- **基线**：`abb2157`（v2.19.0）

## 1. 任务目标

手机和电脑登录一次后长期免 PIN（Cookie），OMRS 可在 Chrome 中安装为应用，并能从系统分享菜单把图片送进收件箱。必须同时满足：

- 「记住此设备」的会话在服务重启后仍有效；
- 设置里能看到并吊销已登录设备；
- 长期会话做敏感操作前须重新输入 PIN；
- PWA 不缓存任何 API 或题库数据。

用户原话：「支持类似长期登录，验证周期长一些，电脑也是如此，cookie 的方式」「APK 先不做，PWA 吧」。

## 2. 当前背景与约束

- **规范**：`AI/security.md`（PIN、会话、可信代理）、`AI/frontend/shell.md`（入口与加载约定）、`AI/frontend/architecture.md` §7（内容版本地址与缓存）、`AI/frontend/settings.md`（访问与安全分区）、`AI/inbox.md`（`/m` 手机上传）。
- **实测事实**：
  - `omrs/security.py`：`_SESSIONS` 为内存字典；`ABSOLUTE_SECONDS = 12 * 3600`；`DEFAULT_IDLE_MINUTES = 30`；`session_for()` 每次重读闲置上限；`sign_image()` 以 `issued + ABSOLUTE_SECONDS` 为过期时间。
  - `omrs/http/auth.py:20` 下发 Cookie，`Max-Age` 等于 `ABSOLUTE_SECONDS`。
  - 未登录访问 `/assets/` 返回 401；锁屏入口内联 favicon。
- **推断（先定位核实）**：已登录时打开 `/` 仍显示锁屏入口、需点击进入，由入口脚本读 `GET /api/auth/session` 决定。
- **硬约束**：
  - 本机直连免 PIN、局域网免 PIN 网段、MCP Key 边界都不变；
  - 测试只用临时 Vault 和随机高端口，并去掉 `OMRS_SYSTEMD_SERVICE`；
  - 不碰生产。

## 3. 最终预期行为

1. **登录**：PIN 表单下有「记住此设备」复选框，默认勾选。
   - 勾选：会话闲置上限 30 天、绝对上限 90 天，Cookie `Max-Age` 为绝对上限，服务重启后仍有效。
   - 不勾选：行为与现在一致（内存会话、分钟级闲置、12 小时上限）。
2. **设置 → 访问与安全**：
   - 新增「长期登录」两项：闲置 7–90 天、绝对 30–365 天；
   - 新增「已登录设备」列表：设备名（由 User-Agent 摘要生成，可改名）、登录时间、最近活动、最近 IP、是否当前设备；
   - 可吊销单个设备，可「退出其他所有设备」。
3. **二次验证**：长期会话距上次输入 PIN 超过 12 小时后，以下操作返回 403 `{code:"reauth_required"}`，前端弹 PIN 框，验证通过后自动重试原请求：
   - 备份导出、导入、恢复；
   - 源码包下载；
   - 修改访问设置（`allow_external`、免 PIN 网段、PIN、长期登录时长）；
   - 生成 MCP Key。
4. **PWA**：
   - Chrome 地址栏或菜单出现「安装应用」；安装后独立窗口、OMRS 图标。
   - 从桌面图标启动：会话有效时直接进入工作台，不在锁屏入口多点一次；会话无效时显示锁屏入口。
   - 设置 → 外观与显示新增「安装为应用」按钮，浏览器支持时可用，已安装或不支持时说明原因。
5. **分享目标**：手机相册或其它 App 分享图片给 OMRS 后，打开 `/m` 并自动开始上传这些图片，结果与在 `/m` 手动选图一致。
6. **不变的行为**：
   - 浏览器直接打开 `/` 仍先显示锁屏入口；
   - 局域网 HTTP 访问照常可用，只是没有 SW 与安装能力；
   - 未登录时题库数据和 `/assets/` 依旧不可读。

## 4. 实施计划

**阶段 0：复核。** 确认 §2 事实；定位入口页在已登录时的行为、`/m` 的上传入口函数、内容版本地址的生成位置、设置访问分区代码（`assets/app/features/settings/access.js`、`access-view.js`）。与说明不一致的写进任务日志；影响目标的按 §10 停下。

**阶段 1：持久化会话（后端）。**
- `omrs/security.py`：会话增加 `remembered`、`pin_verified_at`、`device_name`、`last_ip` 字段。
- 长期会话写入 `错题/.omrs/sessions.json`：0600，原子写，只存令牌 SHA-256，复用仓库已有的原子写与锁工具。
- `last_activity` 落盘节流不低于 5 分钟。
- `auth.json` 增加 `remember_idle_days`、`remember_absolute_days`，非法值回默认。
- 改 PIN 或停用 PIN 清空文件；恢复世代不匹配的会话视为失效并清理。
- `sign_image()` 过期改为 `min(会话绝对过期, now + 12h)`。
- 测试：`tests/test_security.py` 补齐。

**阶段 2：接口。**
- `POST /api/auth/login` 增加 `remember`（布尔，缺省 false，以兼容旧客户端）。
- 新增设备接口：列表、改名、吊销、吊销其他。
- 新增 `POST /api/auth/reauth`，复用 PIN 失败计数。
- 二次验证装饰在 §3.3 列出的接口上。
- 改路由后运行 `python3 tests/check_docs.py --write-routes`。

**阶段 3：前端登录与设置。** 锁屏入口加复选框；设置访问分区加时长与设备列表；`core/api` 统一处理 `reauth_required`：弹共享对话框输入 PIN，成功后重放一次，取消则原操作报「已取消」。

**阶段 4：PWA。**
- 生成 PNG 图标 192、512、maskable 512，来源 `assets/app/omrs-icon.svg`，maskable 留安全区。图标文件入库。
- 公开路由（无需登录）：`/manifest.webmanifest`、`/sw.js`（`Service-Worker-Allowed: /`，`no-cache`）、图标、`/offline`（静态离线提示页）。
- manifest 字段：name「OMRS」及现有中文副标题，`start_url` `/?source=pwa`，`scope` `/`，`display` `standalone`，theme/background 取自 token 浅色值，icons，`share_target`（POST multipart，`files` 接受 image/*）。
- SW 策略：
  - 导航：只走网络，离线时返回缓存的 `/offline`；
  - `/assets/` 带版本号的地址：缓存优先，只缓存 `ok` 的同源响应；
  - 其余全部透传；
  - activate 时清理旧版本缓存。
- 分享 POST 由 SW 拦截：文件写入 Cache Storage 的临时键，303 跳 `/m?shared=1`；`/m` 读出后走原上传流程，完成后删除临时键。
- `/?source=pwa` 且会话有效时，服务端直接进入工作台（复用现有 `unlocked` 交接，不新增绕过授权的路径）。
- 工作台与锁屏入口的 `<head>` 都加 manifest 链接；SW 只在安全上下文注册。

**提交粒度**：阶段 1+2 一个提交，阶段 3 一个，阶段 4 一个。每个提交门禁全绿，包含代码、测试、文档、任务日志和 `progress.md`。版本号在最后一个提交升到 v2.20.0。

## 5. 关键技术决策

- **长期会话存文件，不进 SQLite**：数量很小，且必须在 Vault 锁和题库数据库之外独立可读。备份导出排除 `sessions.json`，恢复也不导入它。
- **默认勾选「记住此设备」**：这是用户的主诉求；共享电脑可手动取消。
- **`SameSite=Strict` 保持不变**：分享目标通过 SW 中转、同源 fetch 上传，不依赖跨站 POST 携带 Cookie。
- **二次验证用会话字段**：只看 `pin_verified_at`，不另发令牌；本机直连与免 PIN 网段不触发。
- **SW 不缓存 HTML 和 API**：工作台 HTML 维持 `no-store`，避免旧页面和新接口不匹配，也避免题库数据落到浏览器缓存。

## 6. 边界情况

- `sessions.json` 损坏或缺失：当作空，记诊断日志，不阻止启动。
- 时钟回拨：`issued` 在未来的会话视为失效。
- 多进程：沿用现有文件锁，并发登录不丢会话。
- 同设备多次登录：各自独立；设备列表按会话显示。
- 二次验证重放时请求体已被读：`core/api` 必须缓存原请求参数；文件上传类（备份导入）在弹框成功后重新提交原 FormData。
- 分享多张图片：全部进入 `/m`；超过 `/m` 单次上限时按现有规则提示。
- 未登录时分享：`/m` 401 跳 `/login?next=/m?shared=1`；临时缓存在登录后仍在，24 小时后由 SW 清理。
- HTTP 访问：不注册 SW，「安装为应用」按钮说明「需要 HTTPS」。

## 7. 修改范围

- **预计涉及**：
  - 后端：`omrs/security.py`、`omrs/http/auth.py`、`omrs/server.py`（公开路由）、备份导出排除清单；
  - 前端：锁屏入口脚本、`assets/app/core/api.js`、`assets/app/features/settings/`、`omrs_dashboard.html`、`assets/inbox_mobile.html`；
  - 新增：`assets/app/pwa/`（sw、manifest 模板、图标、offline 页，位置可调整）；
  - 测试：对应测试。
- **明确不要修改**：PIN 哈希算法与失败计数规则、MCP Key 鉴权、可信代理逻辑、工作台 HTML 的 `no-store`。
- **本次必须完成**：§3 全部。
- **可以顺手处理**：`AI/inbox.md:110` 的 share target 待办改为已完成。
- **本次不要处理**：导航重组、AI 侧栏、手机底部导航（P3/P4）；推送通知；离线复习；TWA/APK。

## 8. 验收标准

1. 勾选记住登录 → 重启服务 → 刷新仍在工作台；不勾选 → 重启后跳锁屏入口。
2. 把 `last_activity` 改到 31 天前（测试替身时钟）→ 会话失效；把 `issued` 改到 91 天前 → 失效。
3. 设置中吊销设备 B → B 下一个请求 401 跳登录；A 不受影响。
4. 改 PIN → 所有长期会话失效。
5. `pin_verified_at` 超过 12 小时 → 备份导出返回 403 `reauth_required`；页面弹 PIN 框，输对后下载开始；输错计入失败次数。
6. `/manifest.webmanifest`、`/sw.js`、图标未登录可读，内容不含 Vault 信息；`/assets/` 未登录仍是 401。
7. Chromium 中 SW 激活；Cache Storage 中不出现 `/api/` 或导航 HTML；断网刷新显示离线提示页。
8. Chromium 的 installability 检查无错误。
9. 用合成 POST 模拟分享目标 → `/m` 自动上传，收件箱出现图片。
10. 本机直连、免 PIN 网段、HTTP 局域网访问行为不变；现有安全与设置 E2E 全绿。

## 9. 验证步骤

- 单元：`python3 -m pytest tests/test_security.py -q`，以及备份相关测试（先定位 `tests/test_backup*.py`）。
- 前端：`node --test tests/app/*.test.mjs`、`python3 tests/app/run_browser.py`、`python3 tests/check_ui.py`、`python3 tests/check_contrast.py`。
- E2E：`tests/e2e/settings.py`、`tests/e2e/entry_quality.py`、`tests/e2e/shell_router.py`；新增 `tests/e2e/pwa_login.py`（临时 Vault、随机端口、本地 HTTPS 或 Chromium 安全上下文开关，覆盖 §8 第 1、3、5、7、8、9 条）。
- 文档：`python3 tests/check_docs.py --diff HEAD`；视觉：`python3 tests/visual/run.py --ref abb2157`，差异逐项写进日志。
- 真机（可列为未执行）：Android Chrome 安装、桌面图标启动、相册分享。

## 10. 执行原则

- 先读后改，以代码为准；目标、契约、验收不改，实现可调整。复用现有对话框、原子写、锁与上传流程，不做无关重构。
- **停止条件**（只在这些情况停）：
  1. 阶段 0 发现入口交接机制无法在不放宽授权的前提下支持 PWA 直达；
  2. 备份格式必须变更才能排除 `sessions.json`；
  3. 需要改变 MCP Key 或可信代理语义。
- **中断恢复**：按 `AGENTS.md`「按执行说明执行」第 5 条。
- **汇报**：按 `AGENTS.md` 五项中文汇报。
