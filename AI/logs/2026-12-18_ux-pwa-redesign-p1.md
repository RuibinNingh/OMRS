# 2026-12-18 长期登录、设备管理、二次验证与 PWA（v2.20.0）

> **任务**
> - 标识：ux-pwa-redesign-p1
> - 状态：已交付

## 背景

用户原话：「支持类似长期登录，验证周期长一些，电脑也是如此，cookie 的方式，APK 先不做，PWA 吧」；继续执行时指出「你好像漏了我之前的计划？」，要求补齐 P1、P3、P4。另说明「就是加入错题本后才开始，这个不用改」：作业帮的 AI 识别仍在点「加入错题本」后启动，本任务不动作业帮。

所属计划 `AI/plans/ux-pwa-redesign/`（P1），执行说明 `exec-2026-12-17-p1-login-pwa.md`。运行模式：Claude Code，完整模式工作区。基线 `abb2157`（v2.19.0）。开工时工作区已有 P2（作业帮，v2.20.0）的未提交改动；本任务在其上继续，版本仍记 v2.20.0（同一版本未提交），不另升版本号。

阶段 0 复核：
- 说明 §2 的实测事实与代码一致；
- 推断「已登录时打开 `/` 仍显示锁屏、需再输 PIN」属实：入口 `show()` 只要 `pin_configured` 就显示 PIN 表单，即使会话有效；
- 内容版本地址为 `/assets/_v/<指纹>/`（`omrs/web_assets.py` 的 `PREFIX`）；
- `/m` 的上传入口是内联脚本里 `#f` 的 change 处理。

没有触发停止条件：PWA 直达复用 `unlocked` 交接，不放宽授权；备份只在清单里多排除一个文件，格式不变；MCP Key 与可信代理语义未动。

## 行为变化

- **登录**：
  - PIN 表单新增「记住此设备」，默认勾选，`POST /api/auth/login` 带 `remember`。
  - 长期会话闲置 30 天、最长 90 天（设置页可调 7–90／30–365 天），Cookie `Max-Age` 等于绝对上限；
  - 不勾选保持 30 分钟／12 小时的内存会话。
  - 已登录时打开入口只需点「进入 OMRS」，带 hash 或 `?source=pwa` 时自动进入；本机访问同样适用。
- **会话持久化**：`错题/.omrs/sessions.json`（0600、原子替换）只存令牌 SHA-256 与元数据，首次访问时读入；`last_activity` 至少间隔 5 分钟落盘；改／停 PIN、整库恢复清空；损坏当作空并写诊断日志；时钟回拨或世代不符的视为失效。全库备份清单排除此文件。
- **设备管理**：`GET /api/auth/devices`、`POST /api/auth/devices/revoke`（`id` 或 `others`）、`/api/auth/devices/rename`。设置页新增「已登录设备」卡片，设备名由 UA 摘要为「系统 · 浏览器」。
- **二次验证**：远端会话距上次输入 PIN 满 12 小时后，以下操作返回 403 `reauth_required`：
  - 备份导出、导入、恢复；
  - 源码包下载；
  - 创建 MCP Key；
  - 改变 `allow_external` 或免 PIN 网段。
  `core/api` 统一弹 PIN 框（`domain/reauth.js`），通过 `POST /api/auth/reauth` 后重放一次；下载类改用 `fetchWithReauth`。远端 `/api/auth/pin` 已校验当前 PIN，视同重新验证。
- **PWA**：
  - 公开路由：`/manifest.webmanifest`、`/sw.js`、`/offline`、`/pwa/icon-{192,512,maskable-512}.png`，文件在 `assets/app/pwa/`；
  - `/?source=pwa` 会话有效时 302 交接进工作台；
  - SW 导航只走网络、离线回退 `/offline`，只缓存 `/assets/_v/`；
  - 分享 POST 由 SW 暂存后 303 到 `/m?shared=<id>`，`/m` 自动上传，完成后删除暂存；服务端兜底 `POST /share-target` 303 到 `/m?shared=unavailable`；
  - 设置 → 外观与显示新增「安装为应用」。
- 图标新增 `phone`、`monitor`、`camera`（共 64 个）。

## 影响文件

- 后端：
  - `omrs/security.py`：长期会话、持久化、设备、二次验证、时长策略、`sign_image` 过期；
  - `omrs/http/auth.py`：登录 `remember`、会话状态字段、设备与 reauth 接口、`_reauth_blocked`；
  - 新增 `omrs/http/pwa.py`；
  - `omrs/http/registry.py`：4 条新路由；
  - `omrs/server.py`：PWA 公开路由、`/?source=pwa` 交接、GET／POST 二次验证闸门、分享兜底，以及锁屏入口的复选框、会话感知、manifest 与 SW 注册；
  - `omrs/backup_store.py`：清单排除 `sessions.json`。
- 前端：
  - `assets/app/core/api.js`：reauth 处理、`fetchWithReauth`；
  - 新增 `assets/app/core/pwa.js`、`assets/app/domain/reauth.js`、`assets/app/pwa/`（manifest、sw、offline、3 枚 PNG 图标，由 `omrs-icon.svg` 经 Chromium 渲染）；
  - `assets/app/main.js`；
  - `assets/app/ui/icon.js`；
  - `assets/app/features/settings/`：`access.js`、`access-view.js`、`appearance.js`、`appearance-view.js`、`index.js`、`state.js`、`storage.js`、`service.js`、`settings.css`，新增 `devices.js`、`devices-view.js`；
  - `omrs_dashboard.html`：manifest 链接；
  - `assets/inbox_mobile.html`：manifest、SW 注册、分享接收。
- 测试：
  - 新增 `tests/test_auth_devices.py`（14 项）、`tests/app/reauth.test.mjs`（6 项）、`tests/e2e/pwa_login.py`（21 项）；
  - `tests/app/settings.test.mjs`：沙箱补 `URL`／`URLSearchParams`，新增 1 项。
- 文档：
  - `AI/security.md`、`AI/api/mutations.md`、`AI/api/queries.md`、`AI/routes.md`（脚本生成）；
  - `AI/data.md`、`AI/backup.md`、`AI/inbox.md`；
  - `AI/frontend/shell.md`、`AI/frontend/settings.md`、`AI/frontend/architecture.md`、`AI/frontend/components.md`；
  - `AI/frontend/trainpanel.md`（承接从 architecture.md 移来的训练面板测试段，architecture.md 回到 40KB 以内）；
  - `AI/environment.md`（备份排除说明；检测服务运维两节移到新分册 `AI/environment/boxdetect-service.md`，原文不变，`AI/README.md` 索引加一行），使其回到 40KB 以内；
  - `README.md`、`AI/changelog.md`（v2.20.0 段追加三条）；
  - 计划 `progress.md`。

偏差（实现细节，目标与验收不变）：
- manifest 的 `theme_color`／`background_color` 取深色 token `#141311`，而不是说明里写的浅色值：首次打开默认深色，锁屏也是深色，启动画面才不闪白。
- 分享暂存键用随机 id（`/m?shared=<id>`），不用固定的 `shared=1`，多次分享互不覆盖。
- 安装提示不调用 `preventDefault`，保留 Chrome 自带的安装入口。
- 二次验证同样作用于未勾选记住的远端会话：它们 12 小时绝对过期，正常不会触发。

## 已执行验证

全部在临时 Vault、随机端口下运行，已去掉 `OMRS_SYSTEMD_SERVICE` 与 `OMRS_BOXDETECT_CONTROL`。浏览器用 `/tmp/omrs-pw-venv`。

- `python3 -m unittest tests.test_security tests.test_auth_devices`：14＋14 项全部通过。
- 全量 `python3 -m unittest discover -s tests -p 'test_*.py' -q`：Ran 1345，failures=1、errors=15、skipped=2。
  - 与 P2 基线（1331 项）的 16 项相同，都缺 Playwright／segno／渲染依赖；
  - 新增 14 项全部通过。
- `node --test tests/app/*.test.mjs`：
  - 第一次 3 项失败：`/m` 测试沙箱没有 `URLSearchParams`，另外 change 处理不再返回上传 Promise；
  - 补沙箱、恢复返回值后 691/691。
- `tests/app/run_browser.py`：38/38。
- `check_ui`：0 处问题；`check_contrast`：58 组，0 组不达标。
- `tests/e2e/pwa_login.py`：21/21。覆盖说明 §8 第 1、3、5、7、8、9 条，以及：
  - 重启后长期会话仍有效，不勾选则回锁屏；
  - 浏览器直开 `/` 仍是锁屏；
  - 断网显示离线页；
  - Chromium `Page.getInstallabilityErrors` 与 `getAppManifest` 均无错误。
- 回归 E2E：`settings.py` 84/84、`entry_quality.py` 30/30、`shell_router.py` 56/56。
- `python3 tests/visual/run.py --ref HEAD --pages settings,dashboard --settings-section appearance|access`：
  - 无页面脚本错误；
  - 外观分区差异 14.2%–29.8%：顶部新增「安装为应用」卡片，下方内容整体下移；
  - 访问分区差异 22.5%–28.9%：PIN 卡新增两项长期登录时长，新增「已登录设备」卡片，局域网与 MCP 卡片下移；
  - dashboard 差异 0.002%–0.004%，为侧栏页脚版本号（基线 v2.19.0）；
  - 审计：字号集合不变，桌面访问分区新增 28px 高度（设备卡「刷新」小按钮），无小触控目标、无横向溢出。
- `python3 tests/check_docs.py --diff HEAD`：
  - 第一次报「改了 omrs/backup_store.py，但必更文档 AI/environment.md 未更新」；
  - 补写后 environment.md 超过 40KB，拆出分册后退出码 0；
  - 剩一条提醒：`README.md` 42KB（基线 40923 字节，P2 与本任务的用户说明使其超过 40KB，未拆分）。
- 预览截图在维护者本机 `~/omrs-previews/p1/`（设备列表、二次验证框、分享后的 `/m`），不入库。

## 未执行验证

- 真机：Android Chrome 安装、桌面图标启动、相册分享未测（说明 §9 允许列为未执行），只做了 Chromium 桌面与合成分享 POST。
- 未在真实 HTTPS 反代（Nginx）后验证 `Secure` Cookie 与 SW；本机 localhost 作为安全上下文代替。
- 未提交、未部署、未推送：用户未要求提交，生产部署和重启需另行授权。
