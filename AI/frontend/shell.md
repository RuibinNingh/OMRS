# 前端：外壳、布局与主题

> **速查**
> - 职责：页面外壳：`assets/` 文件划分与加载顺序、两级导航（侧栏一级入口＋顶栏二级标签）、命令面板、手机底栏、hash 路由的外壳一侧、整屏工作台布局、主题 token 与深色对比度
> - 入口：`omrs_dashboard.html`、`assets/app/entry-background.js`、`assets/app/theme-boot.js`、`assets/app/main.js`、`assets/app/shell.js`、`assets/app/mobile-nav.js`、`assets/app/features/palette/`、`assets/app/styles/shell.css`、`assets/app/styles/utilities.css`、`assets/app/styles/tokens.css`、`assets/app/styles/index.css`
> - 不变量：`main.js` 装配页面契约与领域服务后启动路由；外壳负责面板生命周期、侧栏和顶栏状态；颜色一律走 token，不在规则里写死浅色值
> - 必跑测试：`tests/e2e/shell_router.py`、`tests/e2e/ai_dock.py`、`tests/app/ai-dock.test.mjs`、`tests/e2e/entry_quality.py`、`tests/e2e/catalog.py`、`tests/app/entry-quality.test.mjs`、`tests/app/settings.test.mjs`、`tests/e2e/settings.py`
> - 相关：`AI/frontend.md`（索引）

## 文件组织（assets/）
```
omrs_dashboard.html   ← 页面骨架，加载主题启动脚本、样式、KaTeX 与模块入口
assets/
├── app/main.js       ← ES Module 启动入口，登记页面并加载共享快照
├── app/shell.js      ← 页面生命周期、两级导航高亮、全局动作
├── app/mobile-nav.js ← 手机底栏高亮、「拍照」「更多」面板、「建议在电脑上使用」提示
├── app/core/         ← 路由、请求、事件、状态、总线等底座
├── app/ui/           ← 无业务通用组件
├── app/domain/       ← 跨页面的题目、标记、Session 等领域模块
├── app/features/     ← 仪表盘、题库、展示板、复习、录入等页面
├── app/styles/       ← token、基础样式、外壳样式与分层总入口
└── vendor/           ← 本地字体与 KaTeX
```

工作台侧栏页脚的版本号与 `omrs/version.py` 及 `GET /api/status` 的版本一致。

首次打开 `/` 或 `/login` 时，服务端返回独立锁屏入口，先显示黑洞静态背景与访问区域。背景控制器等待会话检查完成，再按浏览器偏好延后启动装饰背景；PIN 输入、解锁与工作台跳转独立于动画。启用 PIN 且没有有效会话时输入 4–12 位数字，表单下「记住此设备」默认勾选（公用电脑可取消）；已有会话（`session_active`）或未启用且来源有权限时点击「进入 OMRS」，带 hash 或 `?source=pwa` 时自动进入；解锁交接地址带当前进程 token，Hash 路由保留。工作台 HTML 为 `no-store`。入口只读取会话状态和当前背景，不读取题库。

入口和「设置 → 外观与显示」都提供自动、轻量、完整、静态四个选择，保存到当前浏览器的 `omrs-entry-quality`。系统减少动态效果始终使用静态；自动模式遇到省流量、可见逻辑核数不超过2或近似内存不超过2GB时静态，其余从轻量开始，信息缺失也从轻量开始。手动轻量／完整覆盖这些设备初选线索，WebGL失败仍回退静态。入口保留既有黑洞、吸积环、公式与星尘排版，动态档支持滚动镜头、指针与点击交互。

轻量黑洞目标30 FPS，像素比不超过1、总渲染像素不超过100万、长边不超过2048，公式贴图1024×768；关闭泛光，减少粒子和几何。完整档上限60 FPS、像素比1.5、总像素300万、长边2560，贴图2048×1536，保留泛光；GPU偏好分别为 `low-power` 与 `default`，只是浏览器提示。限帧保留时间余量，避免40／75／144Hz等刷新率造成不必要的整倍数降帧。

自动黑洞按实际渲染帧采样：预热2秒后，每3秒一窗口，连续两窗口低于目标的80%才切静态；本次不自动升级。后台、闲置与恢复重置采样；前台极慢长帧仍算掉帧。降级时间保存在 `omrs-entry-quality-fallback`，30分钟内自动静态，过期重新初选；手动重选清除记录。动效闲置15秒暂停，键盘、指针或滚动恢复；切后台暂停，切静态与离开时销毁上下文、纹理、媒体和监听。异步导入或资源准备完成时核对代次，防止迟到场景复活。

入口背景内容仍按当前 Vault 配置为黑洞或自定义图片／视频，静态强度不改 Vault。静态档不加载WebGL；视频与GIF不赋媒体地址，显示1024×768、约61KB的黑洞静态背景。其他自定义图片只取一帧绘入不超过100万像素的画布，读取和解码仍使用原文件。视频动态档静音循环，后台／闲置暂停；媒体失败回退静态。完整档按保存的0–32px模糊值显示，其他档位最多8px。动态视频按原编码播放，不在浏览器转码或保证30 FPS；持续帧率降级目前用于黑洞。静态布局无长滚动旅程，窄屏访问区可独立滚动，隐藏装饰页脚以免覆盖入口控件。

**加载约定：**
- 锁屏入口内联既有 OMRS SVG favicon，避免浏览器额外请求不存在的默认图标；工作台继续复用原图标文件。
- PWA：入口、工作台与 `/m` 的 `<head>` 链接公开的 `/manifest.webmanifest`（名称「OMRS 错题重构系统」、`start_url /?source=pwa`、`display standalone`、深色 `#141311` 底与 192／512／maskable 图标，另有「今日复习」「拍照上传」「作业帮搜题」三个快捷方式，对应手机的三条主路径）。只在安全上下文（HTTPS 或 localhost）注册 `/sw.js`，HTTP 局域网访问没有 SW 和安装能力，其余照常。SW 导航只走网络、断网回退 `/offline`；只缓存 `/assets/_v/` 内容寻址资产，HTML 与 `/api/` 不缓存；系统分享经 SW 暂存后由 `/m` 上传。桌面图标启动且会话有效时由服务端直接交接进工作台。
- `<head>` 先运行 `assets/app/theme-boot.js` 读取主题、密度、侧栏与图片反色偏好；随后加载本地字体、`tokens.css`、`index.css` 和 KaTeX 脚本。`index.css` 用 `@layer` 引入 KaTeX 样式、基础样式、组件、领域与页面样式。
- 页面底部仅以 `<script type="module">` 加载 `assets/app/main.js`。它安装共享组件，创建外壳和页面路由，连接领域服务，先进入当前 hash 页面，再并行读取初始标签、统计与 Session；详见 `AI/frontend/architecture.md` §2。
- 题目 Markdown 的 HTML 由 `domain/question/markdown.js` 统一生成，`domain/question/qview.css` 提供题面块与换行样式；普通换行默认逐行显示，空行仍分段。题库显示设置可显式切回简略模式，测试见 `tests/app/question.test.mjs`。
- 后端由 `/assets/<file>` 通用静态路由提供资源（`server.py` → `_serve_asset()`，含路径穿越防护与按扩展名的 content-type）。页面样式放在对应的 `features/<页>/`；外壳样式在 `app/styles/shell.css`，组件样式在 `app/ui/`，颜色与尺度在 `app/styles/tokens.css`。

服务端在 HTML 响应中将资源引用转换为内容版本地址，提前加载模块依赖并合并主样式，文本按需 gzip；源码中的相对 import 和 CSS 分层保持，缓存契约见 `AI/frontend/architecture.md` §7。侧栏版本由页面页脚声明，发布时与 `omrs/version.py` 同步，不在本分册另存版本号。

设置页的六个分区由 `tests/e2e/settings.py` 在桌面与手机、浅色与深色下逐一审计；访问与安全分区还包含 MCP Key 的一次性明文展示与元数据列表，助手分区同时验证最大输出 Token 的输入、保存和回读。

页面切换或卸载后的异步响应由各页面控制器按请求序号和当前身份核对，不反写外壳的现有路由选择。`tests/e2e/assistant_race.py`、`tests/app/create-inbox.test.mjs`、`annotate.test.mjs` 与 `board-locked.test.mjs` 覆盖迟到响应、未保存编辑和目标读取失败时的页面状态；入口与具体契约见对应页面分册。

录入页的可搜索建议层挂在 body，页面控制器卸载时移除，不由外壳持有；手机端依据 VisualViewport 可见高度贴在键盘上方。快速录入的迟到识别结果只在当前题目和图片版本仍匹配时应用。

录入导航的作业帮工作区由页面控制器管理，离开工作区或整个录入页均关闭摄像头并取消扫码轮询；后台搜题/渲染/提取记录仍可重新读取。旧草稿导航目标继续由领域跳转进入审核中心，不由外壳删除草稿能力。

## 侧栏、顶栏与路由（`assets/app/styles/shell.css`、`assets/app/shell.js`）

- 地址形如 `#/questions`：刷新停在原页，浏览器前进后退可用，页面可以直接用链接打开。路由与页面契约见 `AI/frontend/architecture.md` §3。
- 主面板显示和浏览器刷新直接呈现内容，不播放整页淡入、位移或缩放；页面自身的加载状态由对应控制器负责。
- 页面 `<head>` 注册 `assets/app/omrs-favicon.svg` 作为 16–32px 标签页图标，注册 `assets/app/omrs-icon.svg` 作为 48px 以上与触控主屏图标；侧栏左上角 32px 品牌位使用小尺寸图标，旁边保留 OMRS 名称与中文副标题。
- 两级导航（v2.20.0 起）：侧栏只有 5 个一级入口 `<a class="nav-primary" data-group>`——今天、录入、题库、回顾、设置（设置贴底）。二级页面是顶栏 `.subnav` 里的 `<a class="tab" data-tab href="#/页面">`，分组见下表；外壳按当前页所属分组只显示该组标签。hash 路由与页面契约不变，旧链接照常可用。
- 高亮：当前二级标签带 `aria-current="page"`（选中胶囊样式），所属一级入口带 `aria-current="true"` 与强调浅底。分组里不止一页时顶栏 `data-subnav`，标签代替标题，`<h1 id="topbar-title">` 只留给读屏；`document.title` 仍是页面名。
- 记忆：点一级入口回到该组上次停留的页面（外壳同步改写 `a[data-group]` 的 `href`，新标签页打开也去那里），首次进入是组内第一页。AI 助手整页不属于任何分组，入口是顶栏 AI 键、AI 侧栏「在助手页展开」与命令面板。

| 一级 | 二级标签（页面 id） |
|---|---|
| 今天 | 仪表盘 dashboard、复习调度 schedule、即时练习 instant、反馈录入 feedback |
| 录入 | 录入题目 create、作业帮 zuoyebang、审核中心 ai-review |
| 题库 | 题目库 questions、问题 problems、展示板 board、目录 catalog |
| 回顾 | 数据复盘 data、报告 reports、历史记录 history |
| 设置 | 设置 settings |

- 侧栏页脚在 `omrs_dashboard.html` 声明当前版本号，与 `omrs/version.py`、根 `README.md` 和 `AI/README.md` 保持同步；运行中 `/api/status` 返回同一版本。纯版本更新的截图差异应限于页脚数字，手机上侧栏收起、页脚不可见。发布验证同时核对接口版本、实际页面页脚和生产资源与发布归档的字节一致性；助手权限菜单等新增模块也须核验其运行资源，版本变更摘要只写在 `AI/changelog.md`。
- 源码发布在隔离实例核对页脚，并以 GitHub main 分支头核对提交；生产使用同一提交的精确归档，版本号、工作区未提交内容与在线运行目录分别核对，发布结果单独记录。
- 侧栏一级入口、折叠按钮的图标都引用页面内的 `#i-*` SVG sprite；`.nav-ico` 统一设置 `currentColor` 描边、无填充、圆角线帽和 18px 盒子，避免 symbol 缺少外观规则时退回浏览器默认填充。
- 折叠：侧栏按钮的 `data-action="app.collapse"` 更新 `<html data-sidebar>` 和 localStorage，侧栏收成 58px 图标栏；入口文字淡出，外壳给一级入口挂 `data-tooltip`（分组名），审核角标缩到图标右上角。
- 顶栏：标题是 `<h1 id="topbar-title">`，由外壳按页面登记写入，同时写 `document.title`。右侧依次是「搜索或问 AI」（打开命令面板，Ctrl/⌘+K）、AI 键（`assistant.dock`，`.ai-only`，Ctrl/⌘+J；运行中显示活动点、等确认时警示色角点）与全局「录入题目」（`app.create`，`.topbar-action`，进入录入页带 `aria-current="page"`）。各页的「重新扫描」按钮走 `app.scan`：外壳调用 `domain/scan.js::scanVault()`，期间相关按钮置忙；在目录页扫描成功时发 `catalog:refresh`，使目录控制器重读磁盘树。
- 手机（≤760px）：侧栏与汉堡键收起，改用底栏（见下节「手机底栏」）；顶栏保留二级标签（可横向滚动）、搜索图标键与 40×40 的「录入题目」图标键（文字对读屏保留）。
- 助手整页在手机上给 `.content` 加 `is-assistant`，外壳顶栏与底栏都隐藏，助手头部的主导航键（`app.drawer`）在窄屏打开「更多」面板；其页面高度与输入框增长由助手控制器按可见视口调整，具体见 `AI/frontend/assistant.md`。
- 助手的用量弹层和圆环指标属于助手页面状态，模式偏好在浏览器本地存储；切换外壳页面或刷新后仍按该偏好呈现，具体语义见 `AI/frontend/assistant.md`。

## 命令面板（`assets/app/features/palette/`）

顶栏「搜索或问 AI」或 Ctrl/⌘+K（输入框里、对话框上也生效；面板开着时再按关闭）打开 `<dialog class="cmdk">`，经 `ui/overlay` 获得焦点陷阱与 Esc 关闭。输入即用本地快照匹配：页面（标题、id、分组名）、题目（题号、科目、分类、状态、知识点、标记，题号开头的排前面，最多 6 道）、常用动作（录入题目、作业帮搜题、开始即时练习、打开手机上传页 `/m`、打开 AI 侧栏）。助手启用且有输入时最后一行固定为「问 AI：<输入>」。

↑↓ 选择、Enter 打开、Ctrl/⌘+Enter 直接问 AI；对话框关闭动画结束后才执行，题目弹窗与 AI 侧栏能拿到焦点。题目在弹窗里打开，翻页序列是整个题库。面板不请求接口、不调模型；结果组装是纯函数 `paletteResults`，单测见 `tests/app/ai-dock.test.mjs`。

## 手机底栏（`assets/app/mobile-nav.js`）

≤760px 时 `.bottom-nav` 固定在视口底部（留出 safe-area），内容区底部让出底栏高度：

- **今天**：`a[data-group="today"]`，与侧栏一级入口一样回到今天分组上次停留的页面；
- **搜题**：题目库（窄屏卡片列表与题目弹窗）；
- **AI**：中间凸起的圆键（`.ai-only`），打开全屏 AI 侧栏；
- **拍照**：底部面板，选「拍照上传到收件箱」（`/m`）、「作业帮拍题搜索」或「完整录入题目」；
- **更多**：底部面板，按顶栏二级导航分组列出全部页面，另有 AI 助手整页入口。

高亮由 `syncMobileChrome` 在切页时设置：题目库亮「搜题」，今天与录入分组各亮对应键，其余亮「更多」。不适合手机的展示板在窄屏顶部显示 `#mobile-hint`「建议在电脑上使用」，仍可进入；独立的标注页与训练面板在各自 HTML 里有同样的静态提示。两个面板复用 `ui/drawer`（窄屏自动贴底），选中后先关面板再跳转。

贴底浮层统一让出底栏：`shell.css` 的 `--bottom-safe` 平时为 0，≤760px 时等于底栏高度加 safe-area，助手整页（底栏隐藏）回到 0。题库批量条、录入收件箱批量条、通知堆叠的 `bottom`（含各自的窄屏覆盖）加上它；作业帮确认条、审核决定条与批量页脚、草稿页脚、即时练习操作条、复习调度选择条这些 `position: sticky` 的贴底条以它为 `bottom`。新增贴底浮层同样要用它，否则在手机上会被底栏挡住点不到。

## 整屏工作台布局（`.is-workbench`）

多栏工作台按页面契约启用整屏布局：

1. 外壳（`assets/app/shell.js`）按页面登记表的 `workbench` 字段给 `.content` 切 `.is-workbench` 类，由各页契约登记：
   `questions` / `feedback` / `create` / `board` / `instant` / `assistant` / `ai-review`。
2. `assets/app/styles/shell.css` 在大于 1160px 时让 `.content.is-workbench` 变成
   `height:100dvh; overflow:hidden` 的 flex 列（保留 `100vh` 回退），`.topbar` 不收缩，`.panel.active` 拿走剩余高度。
3. 各页把自己的滚动容器标成 `flex:1; min-height:0; overflow-y:auto`。

因此高度是从 `.content` 一路分下去的，**不再出现 `calc(100vh - 魔数)`**；页头加减工具栏无需重算。

| 页面 | 撑高的容器 | 各自滚动的区域 |
|---|---|---|
| 题目库 | `.qlb` → `.qlb-card` → `.qlb-body`（`features/questions/questions.css`） | `.qlb-main` 里的表格 / 画廊、`.qlb-drawer` |
| 反馈录入 | `.fb-work`（`grid-template-rows:minmax(0,1fr)`） | `.fb-rail` / `.fb-stage` / `.fb-panel` 三栏独立 |
| 录入题目 | `#create-app` → `.ib-stage.on`；处理页额外 `#ib-stage-process.on` → `.ib-proc` | 上传、处理、录入与 AI 训练各工作区按自身布局滚动；处理区的成功状态写在右侧标题下，不占用全局 toast 层 |
| 展示板 | `.brd` → `.brd-main` → `.brd-work` | 板列表、纸面桌面、题目面板各自滚动 |
| 即时练习 | `.inst-work`（`features/instant/instant.css`） | `.inst-main` / `.inst-queue__list` |
| 作业帮 | `.zyb-workspace`（`features/zuoyebang/zyb.css`） | 大于1160px时整卷工作区统一纵向滚动；窄屏使用文档滚动 |

配套：题库表头 `position:sticky; top:0`，列表再长表头也在；抽屉不 sticky（父级已经限高，自己滚）。

**公共规则只在大于1160px生效**。展示板在自身 `board.css` 的大于760px规则中补齐外壳和活动面板的同一条高度链，适配中等宽度浮窗；该规则只在展示板活动时生效。其它页窄屏沿用原有响应式：反馈工作台仍走 1160 / 820 两档重排，
题库抽屉 ≤1160 落到列表上方，都不受影响。

改这几页时的注意点：
- 新增的滚动容器必须同时写 `min-height:0`，否则 flex 子项按内容撑开，`overflow` 不生效。
- 往工作台页面加新的顶部工具栏，记得给它 `flex-shrink:0`，否则会被压扁。
- 新增工作台型页面时，在页面契约里写 `workbench: true`，不需要动 CSS 结构。

## 主题与对比度（`assets/app/styles/tokens.css`）

`assets/app/theme-boot.js` 在样式加载前读取 `omrs-theme`、`omrs-density`、`omrs-sidebar-collapsed` 和 `omrs-invert-img`，分别设置 `<html>` 的 `data-theme`、`data-density`、`data-sidebar` 和 `data-invert-img`。未设置主题时默认深色，密度默认紧凑。切换控件与持久化见 `AI/frontend/settings.md`「外观与显示」。

浅色语义 token 定义在 `:root`，深色覆盖定义在 `[data-theme="dark"]`；包括表面、文字、描边、强调、状态和图表颜色。外壳与各页只引用这些 token，字号、间距和控件尺度也由 `tokens.css` 统一给出。`index.css` 的分层顺序是 `vendor < base < ui < shell < domain < features < utilities`，其中 `shell.css` 负责侧栏、顶栏及工作台布局。浅色与深色的对比度由 `tests/check_contrast.py` 校验；约束见 `AI/frontend/design-system.md`。

## 审核中心入口与角标

审核中心是一级「录入」下的二级标签，`#nav-review-count` 挂在「录入」一级入口上，显示服务端去重待审总数，包含两来源操作和原生草稿；超过 99 显示 99+，零时设 hidden，外壳的同 id CSS 强制隐藏角标盒子。角标由 `domain/ai-review.js` 拥有，助手关闭仍可审核旧草稿。录入页原「AI 草稿」工作区按钮只负责兼容跳转，导航不再重复草稿角标。

审核中心按 `workbench:true` 使用桌面整屏布局，手机在公共列表与详情间切换；返回列表还原焦点。入库、丢弃与跨页修改通过统一事件刷新角标，原草稿能力详见 `AI/frontend/ai-review.md`。

## 问题入口

「问题」是一级「题库」下题目库之后的二级标签，对应 panel-problems 与 #/problems；顶栏标题与主题继续由页面契约驱动。
