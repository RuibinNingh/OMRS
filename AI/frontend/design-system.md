# 前端：设计系统（token、尺度与纪律门禁）

> **速查**
> - 职责：设计 token（颜色 / 字号 / 间距 / 控件 / 圆角 / 阴影 / 动效 / 层级）、样式分层、对比度规则与全仓前端纪律
> - 入口：`assets/app/styles/tokens.css`（主题与尺度 token）、`assets/app/styles/index.css`（`@layer` 样式总入口）
> - 不变量：颜色字面量只写在 `tokens.css`；页面样式使用语义与尺度 token；全仓 UI 违规计数为 0
> - 必跑测试：`tests/check_ui.py`、`tests/check_contrast.py`、`tests/test_ui_gates.py`
> - 相关：`AI/frontend/shell.md`、`AI/environment.md`（截图对比与 fixture 配方）

UI扫描使用`Path.read_text()`读取源码和AGENTS映射，读取后立即关闭文件；纪律、分层与行数阈值保持上述契约，规则回归同时检查真实仓库。

## 1. 目录与分层

`styles/index.css` 在审核工作台之后按 `features` 层加载 `features/ai-review/focus.css`、`features/ai-review/mosaic.css` 与 `features/ai-review/proof.css`。批量页以一层细分隔线拼接 24 格，首项图题可跨两行，短文字题自动收紧。`review-batch` 容器不超过 790px 时拼接改为两列，核对改为单列。不超过 540px 时隐藏辅助说明和半宽块的次要信息。选中项同时有勾、左边线与淡底色。复选框使用原生输入，符号 16px，命中区域取 `--ctl-sm`，强制颜色模式恢复系统外观。窄屏操作区使用外壳的 `--bottom-safe`。

前端全部在 `assets/app/`（原生 ES Module，无构建）：`styles/`（token、分层总入口、base、组件汇总、外壳）、`core/`、`ui/`（共享组件）、`domain/`、`features/`，入口 `main.js`、`shell.js`。按钮与输入框只有 `ui-btn` / `ui-input` / `ui-select` / `ui-textarea` 一套；科目、分类和知识点建议复用 `ui/combobox`。架构见 `AI/frontend/architecture.md`、组件见 `AI/frontend/components.md`。

- `assets/app/` 下的一切适用 §5 的零容忍规则。
- `assets/` 根目录不再新增前端文件，新代码一律进 `assets/app/`（`check_ui.py` 会拦）。
- 样式分层：`styles/index.css` 声明 `vendor < base < ui < shell < domain < features < utilities`，KaTeX 进 `vendor`；`utilities` 层目前只有 `styles/utilities.css` 的 `.ai-only` 显隐规则（`<html data-ai>` 不是 `on` 时隐藏全部 AI 入口）。外壳布局变量 `--bottom-nav-h`（60px）、`--ai-dock-w`（440px）与贴底浮层偏移 `--bottom-safe`（手机为底栏高度，其余为 0，用法见 `shell.md`「手机底栏」）定义在 `shell.css` 的 `:root`，不是主题 token。页面样式按职责放进对应层；未分层规则会压过全部分层规则，因此不添加未分层的页面样式。
- `styles/ui.css` 汇总共享图片预览、对话框和其余 `ui/` 组件样式；助手的可见视口与输入框实测高度通过挂载期 CSSOM 规则更新，卸载时移除规则，页面节点不带运行时行内样式。
- `domain` 层：共享题目视图 `domain/question/qview.css`（P5 第 4 轮起是 qview 的全部外观，含题目弹窗与 Markdown 编辑器）与标记 `domain/labels/labels.css`（色板、颜色圆点按 `data-lbl-c` 取色）；标记颜色的运行时规则（`domain/labels/sheet.js`）也插在 `@layer domain` 块里。
- 内嵌题面用 `--surface-sunken`，答案块用 `--success-subtle` / `--success-line`，战绩带用 `--streak-ok` / `--streak-bad`；标记预设色用 `--lbl-preset-1…10`，实色芯片前景用 `--lbl-fg-dark` / `--lbl-fg-light`。`check_contrast.py` 同时检查 `fg-1` / `fg-2` 在 `surface-sunken` 上的对比度。
- 题目备注的Markdown块由`domain/question/qview.css`限定排版：标题用`--text-lg`/`--weight-semibold`（一级为`--text-xl`），块间距`--sp-3`，引用使用`--fg-2`与`--border-2`，代码用`--font-mono`和`--surface-2`；公式、表格和代码各自横滚，浅深主题沿用同名token。
- 层次（core → ui → domain → features）与依赖方向由 `check_ui.py` 的 R7 约束。共享题目与标记样式在 `domain` 层；页面样式由 `styles/index.css` 以 `layer(features)` 引入，实际导入清单以该文件为准。
- `features` 层包含题库、即时练习、反馈、仪表盘、数据复盘、复习调度、历史、目录、报告、设置、录入、助手与审核中心页面样式。录入页使用 create.css；草稿样式和新的公共队列 / 对照样式均位于 `features/ai-review/`。设置页的 MCP 区域单独放在 `features/settings/mcp-keys.css`，在通用设置样式后以 `layer(features)` 导入；窗口复用共享对话框，按钮、输入和图标沿用现有组件与 token，有效状态使用成功语义色，失效记录使用中性色。审核中心前后对照使用既有 surface / success 语义 token，移动端改上下阅读；各页使用语义色与控件尺度，数据图表用 `data-tone` 映射状态 token。
- 同一行的控件使用同一档高度（§3 的 `--ctl-*`）。仪表盘的「今天」数字用 `--text-display`；热力格四档颜色由 `color-mix` 基于 `--success` 与 `--surface-1` 派生。

主工作台继续通过 `assets/vendor/fonts/fonts.css` 加载 Noto Sans SC 与 JetBrains Mono。新增 `noto-serif-sc.css` 仅供 A4 导出由 `omrs/export_fonts.py` 按内容内嵌，不加入工作台样式入口；打印字体、固定行高及重排契约见 `AI/export.md`。字体目录维护上游分片、SIL OFL 许可和来源 SHA256 清单。

作业帮样式 `features/zuoyebang/zyb.css` 由总入口以 layer(features) 引入，沿用语义token。桌面左右两栏为原图／题框与候选／完整预览，760px以下上下排列；结果栏够宽时题目和答案并排，录入条吸附预览区底部，760px以下按钮换行、主按钮占满一行。候选选中取accent-soft与focus-ring，hover仅对精细指针启用，触摸取图按钮、候选与勾选框至少44px。SVG题框复用共享裁图画布，调整模式才显示控制点；已勾选题框取accent描边与淡底，画出的框为虚线，画框模式下自动题框改为不接收指针的被动参照。100%预览只在内框滚动；白底原图与后端图不随主题变色。服务入口单行收起，浮层限制高度。页面检查320至2550px及浅深主题，后端MathJax资源说明见assets/vendor/mathjax/README.md。

## 2. 语义 token

复习导出参数面板位于 `features/schedule/export-dialog.css`，由 `styles/index.css` 以 features 层引入。面板复用共享 dialog、segmented、input、disclosure 与语义 token；常用表单和排版示意两栏，≤760px 收为单列表单，隐藏示意，数字框取 text-lg。分段控件的实际可点区域与移动控件高度一致；图表的动态柱高用 data-score 与样式档位表达，不写行内样式。真实打印件采用独立导出模板，固定纸面字体与颜色见 `AI/export.md`。

设置页的日志选择样式位于`features/settings/logs.css`，由样式总入口按features层引入。窗口复用共享dialog，筛选使用ui-input／ui-select，列表整行标签提供勾选目标，滚动保持在列表内部；窄屏日期控件单列并保持16px文字，时间移到第二行，原生控件的color-scheme随主题切换。按钮、选择色、文字和间距均复用既有token。

浅色写在 `:root`，深色写在 `[data-theme="dark"]`，两者名字一致。`data-theme` 与 `data-density` 都挂在 `<html>` 上。

| 类别 | token | 说明 |
|---|---|---|
| 表面 | `--surface-0` ~ `--surface-3` | 页面底 → 卡片 → 卡中卡 / 输入底 → 轨道 / 分隔块 |
| 文字 | `--fg-1` / `--fg-2` / `--fg-3` | 主 / 次 / 辅助 |
| 描边 | `--border-1` / `--border-2` | 常规 / 强调 |
| 强调 | `--accent`、`--accent-hover`、`--accent-muted`、`--accent-soft`、`--on-accent`、`--accent-rgb` | 主按钮、激活态 |
| 状态 | `--danger` / `--success` / `--warning` / `--info`，各带 `-rgb`、`-soft`、`-fg` | 基色可直接当文字用；`-soft` 为芯片底；`-fg` 为芯片字 |
| 其它 | `--focus-ring`、`--family-*`、`--chart-surface`、`--chart-line`、`--elev-0` ~ `--elev-3`、`--scrim` | 焦点环、时间线事件族、图表、阴影层级、遮罩 |

字号 token 叫 `--text-*`，文字颜色叫 `--fg-*`，两者不要混。

页面专用的派生值也放 `tokens.css`，按页面分段：助手页的 `--ast-*`（用户消息底色、确认卡与错误描边、思考引线、等首 token 的时间线色，以及代码与引用芯片的相对字号）由主题的 `*-rgb` 派生，深浅主题自动跟随；`--ast-fs-input` 为窄屏输入框提供 16px 最小字号，避免聚焦时浏览器缩放。


## 3. 尺度 token

| 类别 | 取值 |
|---|---|
| 字号 | `--text-2xs` 11 / `xs` 12 / `sm` 13 / `md` 14 / `lg` 16 / `xl` 20 / `2xl` 28 / `display` 40（px） |
| 行高 / 字重 | `--leading-tight` 1.15、`--leading-ui` 1.45、`--leading-read` 1.75；`--weight-regular/medium/semibold/bold` |
| 字体 | `--font-sans`、`--font-mono` |
| 间距 | `--sp-0_5` 2、`--sp-1` 4、`--sp-1_5` 6、`--sp-2` 8、`--sp-3` 12、`--sp-4` 16、`--sp-5` 20、`--sp-6` 24、`--sp-8` 32、`--sp-10` 40、`--sp-12` 48 |
| 控件高度 | `--ctl-sm` 28、`--ctl-md` 32、`--ctl-lg` 40（同一行只用同一档；≤760px 三档都为 40） |
| 圆角 | `--r-xs` 4、`--r-sm` 6、`--r-md` 10、`--r-lg` 14、`--r-pill` |
| 动效 | `--dur-1` 120ms、`--dur-2` 180ms、`--dur-3` 260ms；`--ease-out`、`--ease-in-out`；减少动效时时长归零 |
| 层级 | `--z-sticky` 10 < `--z-sidebar` 20 < `--z-dropdown` 100 < `--z-drawer` 200 < `--z-modal` 300 < `--z-toast` 400 < `--z-tooltip` 500 |
| 断点 | 只用 760 / 1160 / 1500（媒体查询不能用变量，由 R5 约束） |

字号 token 用 px 定义。紧凑密度 `html[data-density="compact"]` 把 `--text-sm/md/lg` 各降 1px，`--ctl-md/lg` 降到 30 / 36。窄屏（≤760px）为保证可点目标不小于 40px，三档控件高度统一为 40，不受密度影响。

录入日期使用共用表单控件。粗指针设备上的日期输入使用 `--text-touch-input`（16px），避免 Safari 聚焦缩放；深色主题下沿用系统日期控件的深色配色。

## 4. token 维护边界

`tokens.css` 定义浅色与深色语义 token，以及字号、间距、控件高度、圆角、动效和层级等尺度 token；紧凑密度与窄屏覆盖也在该文件。页面专用的派生 token 按用途放在同一文件，其他样式只引用 token。

主题由 `<html data-theme>` 选择，密度由 `<html data-density>` 选择。改调色板时在 `tokens.css` 维护两套主题值，并运行 §6 的对比度门禁；`tests/check_ui.py --report` 可只读查看页面五项计数。

基础层 `.panel.active` 只控制主面板显隐，整页刷新与路由切换不使用入场动画；弹窗、菜单、提示等组件按自身契约使用共享动效 token。

## 5. 纪律门禁（`tests/check_ui.py`）

`assets/app/**` 零容忍，规则编号与脚本文件头一致：

- **R1** 颜色字面量只在 `tokens.css`。
- **R2** 字号、行高、字重、字体族只用 token。
- **R3** 间距不写长度字面量。
- **R4** 圆角、阴影、z-index、动效时长与缓动只用 token。
- **R5** 断点白名单。
- **R6** 模板里没有 `style=` 和 `on*=`；`innerHTML` 类写法只在 `core/dom.js`。
- **R7** 依赖方向。
- **R8** JS ≤ 400 行、CSS ≤ 300 行。
- **R9** 每个 `assets/app/features/<x>/` 须登记在 `AGENTS.md` 映射表。

`assets/` 根目录不允许 HTML 页面。`omrs_dashboard.html`按五项计数（行内事件、`innerHTML` 类赋值、行内样式、颜色字面量、硬编码字号），全部必须为 0，没有存量基线。

任一违规即失败，没有存量基线；`--update-baseline` 会报错退出。新增组件须覆盖默认、悬停、按下、焦点、禁用、加载、空、错误、溢出、浅 / 深和舒适 / 紧凑状态，并在组件陈列页与 `tests/app/browser_tests.js` 增加对应验证，状态矩阵见 `AI/frontend/components.md`。

复习调度的节奏条和回忆刻度用 `data-level` 映射静态样式。题位增减只过渡透明度，在 `prefers-reduced-motion` 生效时直接切换。步进器在粗指针环境使用 `--text-touch-input`。

## 6. 对比度（`tests/check_contrast.py`）

脚本解析 `tokens.css` 的浅色与深色两套值，按 WCAG 2.x 计算全部组合 × 2 主题（组合清单见脚本的 PAIRS）。

- **4.5:1**：文字类组合，包括 `--fg-1/2/3` 在 `surface-0/1` 上、`--fg-1/2` 在 `surface-2` 上、四个状态色在 `surface-0/1` 上、各 `-fg` 在自己的 `-soft` 上、`--on-accent` 在 `--accent` 上。
- **3:1**：`--fg-3` 在 `surface-2` 上、焦点环、问题图谱节点在 `prb-canvas` 上、数据复盘的 `chart-mastered` / `chart-weak` 在 `surface-1` 上。
- 半透明底色先合成在 `surface-1` 上再计算。

修改任何颜色 token 后必须通过。

## 7. 草稿审核工作区

草稿样式在 `features/ai-review/drafts.css`，由 styles/index.css 以 features 层导入；表单与操作复用 ui-input、ui-select、ui-textarea、ui-btn，侧栏计数与顶栏「审核中心」页签计数（`shell.css` 的 `.subnav .tab-badge`，只加左间距）都复用 ui-badge。草稿跨页状态不向 DOM 写行内样式。

草稿框选复用 process-canvas 的 SVG 框、遮罩和控制点；适配器只替换图片地址、元素标识与数据回调。草稿画布布局位于 drafts.css，沿用现有 token，不创建独立配色或行内样式。正文与来源图按等宽两栏排列，详情使用 inline-size 容器查询，≤760px 上下排列，适配中心与聊天抽屉。缩略图与框选目标标签选中使用 accent 描边与 accent-soft 表面，题目／答案用 info／success 圆点区分，整图底框为虚线；未框配图显示占位；底部共用暂存／入库操作。队列选择器和可展开列表在 review.css 定义；一行页头、队列侧栏分组、桌面草稿固定高度布局、缩放与逐字段卡片在 workbench.css 定义，差异用 danger-soft／success-soft 表面。

对话内操作卡的 ast-op 样式位于 assistant-run.css，沿用 surface、border、语义状态色、字号和间距 token；只保留一层表面，状态与操作按钮分层。审核详情复用共享 drawer，桌面最大宽860px，手机铺满可见视口；正文内部滚动，不向 DOM 写行内样式。

助手权限入口和菜单沿用共享 ui-btn/ui-menu，样式在 assistant-permissions.css。危险使用 danger-fg/danger-soft；手机入口至少44px，菜单在可见视口内布局，模式说明不向 DOM 写行内样式。

## 本地资源元数据

KaTeX固定版本的来源、62项哈希与完整MIT见assets/vendor/katex/manifest.json及LICENSE；入口场景内嵌Three的可核实许可独立保留。场景、公式图集和降级图的独立来源／授权未确认部分见assets/vendor/entry-scene.NOTICE.md，不以Three许可推定整体授权，运行资源字节保持。

## 问题中心样式

问题页和原位错因样式分别在features/problems与domain/question，入口按features/domain层加载；使用现有text、leading、surface、状态色与间距token，760px以下单层详情。调度提醒设置使用同一控件和图片预览规范，不引入新框架或颜色常量。

全库检索与关联对话框样式在 `features/problems/links.css`，复用原生表单、全站对话框和通知。问题图谱和预览样式分别在 `features/problems/graph.css` 和 `features/problems/preview.css`。侧栏和浮窗共用阅读样式；手机阅读区位于图下，展开时隐藏图谱，预留底部导航和设备安全区。浅深主题的 `--prb-problem`、`--prb-question`、`--prb-shared` 区分问题、普通题和共享题，`--prb-edge` 是辅助连线，`--prb-focus` 是高亮文字和关联路径，`--prb-halo` 是选中光圈。`--prb-grid` 只绘制点阵背景，`--prb-paper` 给题图与问题配图提供浅底，深色主题也能看清透明图上的深色线条。对比度检查使用实际画布底色 `--prb-canvas`，节点至少 3:1，焦点文字至少 4.5:1。

题目弹窗以面板自身的容器宽度决定错因布局：1040px起为题目区加340px侧栏，否则错因在题后。侧栏模式题目与答案上下排列，两区独立滚动；底部模式统一滚动且头部固定。错因页签复用共享`ui/tabs`及键盘规则，录入、历史和辅助详情逐层展开；浅深主题沿用surface、fg与warning语义色，不新增调色板或动效。

760px以下弹窗头部与翻页条使用4px间距，按钮保留40px触控目标；题号计数允许省略，按钮不相互压盖，完整题号文字仍在可访问内容中。

提醒库样式在`features/schedule/reminders.css`，总入口以features层加载，复用现有字体、颜色、间距和控件token。桌面画廊三列，1160px以下两列、760px以下单列，顶部标签与导出入口分行；新增面板在手机上下排列。SVG只作为校验后的img预览，保留白底；选中态同时显示描边、背景和文字，不靠颜色单独传达。

## 即时练习阅读区

即时练习使用现有surface、text、ctl与间距token。大于1160px为题卡加300px队列；其余宽度使用共享抽屉。手机收起筛选、压缩工具栏，正文优先，底部操作吸附并保留安全区域。题答左右对照沿用qview的680px容器查询，专注切换不修改全站样式。更多菜单、标记和选板均复用既有组件，不增加主题色。

数据复盘的题目三态用 `--chart-mastered`（已击杀）、`--chart-weak`（练过未掌握）、`--chart-idle`（没练过）。前两色在红绿色弱下仍能分开，不用 success / warning 代替；相邻段另留空隙，数字都有文字。单一数量的柱用 `--info`，自评分里答错的部分用 `--chart-soft`。

仪表盘继续复用现有字号、控件与语义token：日期为有数字和可访问名称的原生按钮，焦点环与选中描边独立于热力颜色；窄屏保证40px目标。分类使用原生progress与文字数值，未来负荷使用同轴SVG并列柱、明确图例和日期详情。建议与日期清单复用共享抽屉，不加新调色板或行内样式；最近成果summary支持键盘及浅深主题。

掌握度显示统一使用真实原值分档：小于0.4危险、小于0.8警告、其余成功，新题为空且灰色。整数百分比向下取整，避免39.99%显示成40%却仍为危险档；零值有效，色条同时提供文字或数字。

三页紧凑布局复用现有token：画廊4px掌握度边条并保留文字，舒适默认桌面208px／手机176px；调度推荐为可聚焦按钮行，手机保持40px目标与两行信息。动画沿用短过渡及reduced-motion，不动画尺寸，不写style属性。

## 分组侧栏

侧栏分组标题使用text-xs、fg-3与现有间距token；桌面导航使用ctl-md，手机沿用40px目标。选中项仅保留accent-soft浅底和半粗，图标栏隐藏分组标题、保留组间留白。品牌、设置和版本不收缩，导航分组单独滚动，桌面隐藏抽屉专用录入链接。
