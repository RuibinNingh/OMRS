# 导出（HTML 与 A4 PDF）

> **速查**
> - 职责：复习清单的服务端 A4 PDF，以及 A4、屏幕版与展示板的自包含 HTML
> - 入口：`omrs/exporting.py`、`omrs/export_pdf.py`、`omrs/export_templates/`
> - 不变量：PDF 与 A4 HTML 共用排版模板。服务端固定 PDF 纸页，HTML 在打开文件的设备上排版
> - 必跑测试：`tests/test_export_pdf.py`、`tests/test_board_export.py`、`tests/test_report_export.py`、`tests/test_export_fonts.py`、`tests/test_schedule_export_history.py`、`tests/smoke_a4_print.py`、`tests/smoke_board_print.py`、`tests/e2e/schedule_export.py`
> - 相关：`AI/board.md`、`AI/api.md`

复习调度的已有计划和全题库导出共用菜单，提供 A4 PDF、A4 HTML、屏幕版 HTML。PDF 由服务端按 A4 打印样式生成。HTML 内联图片、KaTeX 和所需字体，打开后可离线排版。屏幕版提供卡片复习、判对错、打分与进度。展示板打印单独导出左题右空的 HTML。

复习导出的题目难度沿用题目元数据中的人工难度。反馈推导出的记忆难度保存在学习投影。

## 为什么是 HTML（而非 docx）

旧 docx 导出长期受两个问题困扰：超长题图被截断、双栏栏底大片留白。根因是 **Word/OOXML 是封闭的版面引擎**——你无法在生成时查询「这一栏还剩多少高度」，于是只能盲切盲排；再加上 **LibreOffice 与 WPS 渲染存在保真度差**，本地预览正常、用户机器上却跑偏。

HTML 把这两个问题一起消掉：**浏览器既负责分页、也负责打印**。屏幕缩放、系统字体和打印媒体仍可能改变文字度量，所以 A4 内嵌固定字体并在打印媒体下重新测量，不能假设屏幕与打印天然等高。长图切片用「读像素找白缝 + overflow 裁切同一张内嵌图」，在浏览器里完成（没有 WPS 那个 `srcRect` 白底涂白 bug，且图只存一份）。**附带收益：基础导出不再依赖 Pillow；Pillow / `jpegtran` 只用于可选图片优化。**

## 后端职责（`omrs/exporting.py`）

正文块化和备注解析前复用 `omrs/math_text.py`：同一行成对 `\(...\)` 转为 `$…$`，可跨行 `\[...\]` 转为 `$$…$$`，公式命令与换行保留。随后按既有美元公式规则合并跨行块，三种模板都可渲染旧题中的反斜杠定界符；转换只影响新导出，不回写题目文件和历史正文。`tests/e2e/math_delimiters.py` 验证真实离线渲染。

错因从原题Markdown统一记录解析：旧裸文本和日期记录均进入原有错因输出，保留发生日期文字与正文，排除撤回记录、隐藏JSON和审计正文。网页备注去除错因不影响导出；错因仍留在答案／反馈区域，不提前显示在题面。格式与兼容归并见`AI/data.md`、`AI/problems.md`。

自包含 HTML 组装使用标准库，分为以下步骤。
1. **读题**：`_load_export_questions()` 从 SQL repository + 题目 `.md` 取题（停用标记为 `1` 的题目在此处跳过）；展示板导出与纸面指纹读取都把文件路径限制在 `错题/` 目录内，越界或损坏路径按缺失处理。
2. **解析**：`_text_to_blocks()` 把正文转成三种块——非空文字行→`{t:'txt'}`，`![[名]]` / `![](路径)`→`{t:'img'}`，Markdown 表头 + 分隔行 + 数据行→`{t:'table', headers, rows}`。普通换行按文字块顺序保留，模板的题面、答案和备注使用 `white-space: pre-wrap`，不会把 AI 的逐行文本合并；空行不生成无内容块。表格支持 `\|` 转义；对齐冒号会被识别但当前不保留对齐语义，行宽按表头补空或截断。跨行 `$$...$$` 会先合并为单个文字块。围栏代码按字面文本成块。
3. **取图**：`_img_payload()` 用 `_find_image()` 定位、`_read_image_info()`（纯 `struct` 解析 PNG/JPEG/GIF 尺寸，无 Pillow）读出宽高，base64 成 data-uri。
4. **组装**：`_build_export_data()` 产出 `{meta, questions, answers}`。`questions[i].notes` 只带 `关联`，`answers[i].notes` 只带 `错因`——错因会提示解法，不能出现在题面区；`include_answers=false` 时 `answers[i].blocks` 为空数组但 `notes` 照旧，反馈区因此仍能只列错因。`meta.question_gap_lines` 经 `_normalize_question_gap_lines()` 钳制到 `0–20`，`meta.a4_two_columns` 经 `_normalize_a4_two_columns()` 归一化；`_build_html()` 读 `export_templates/{variant}.css` 与 `.js`，并把本地 `assets/vendor/katex/` 的 CSS/JS/字体一起内联（`_read_katex_bundle()`）。数据 JSON 会做 `</` 转义防提前闭合脚本，A4 另由 `export_fonts.inline_print_fonts()` 按导出文字选择本地中文字体分片并内联，最终仍是单个自包含 HTML。

对外入口 `export_schedule_artifact(vault, uids=None, session_id="", export_format="a4", include_answers=False, question_gap_lines=0, a4_two_columns=True, question_refs=None, history=None, schedule_banner=None, mark_missing_cause=False)`：
- `export_format` 可选 `'a4'`（默认）/ `'screen'` / `'pdf'`。兼容值 `'docx'`/`'word'`/`'html'`/空按 `a4` 处理。
- `question_gap_lines`：仅 A4 使用；每两道题之间加入 `lines × 18px` 留白，最后一题后不追加。
- `a4_two_columns`：仅 A4 使用；默认 `true` 为双栏，`false` 时整份文件仅使用双栏的左栏，右半页留白，排满后续到下一页左栏。题面、图片及反馈区采用同一栏宽，不拉宽到整页；首页通栏提醒与页脚页码沿用双栏规则。
- `history`：可选 `{position, limit, scores, dates}`，位置为 `none` / `question` / `feedback`，条数默认 8、钳制到 1–16，分数与首尾日期默认显示。省略时关闭，兼容原 API、CLI 与 MCP 调用。网页参数面板默认放反馈区。
- `schedule_banner`：可选首页提醒快照，保存到新导出的文件；`mark_missing_cause` 控制是否标记缺错因题目，详见下方对应章节。
- 返回 `(bytes, session_id, filename, content_type)`。PDF 为 `OMRS-{sid}-a4.pdf` 和 `application/pdf`，HTML 为 `OMRS-{sid}-{variant}.html` 和 `text/html; charset=utf-8`。

模板是包内资源，放在 `omrs/export_templates/`，可直接当普通 JS/CSS 文件编辑：

| 文件 | 作用 |
|---|---|
| `a4.css` / `a4-layout.js` / `a4.js` | A4 样式、分页引擎、题面构造与打印生命周期（按此顺序内联） |
| `board.css` / `board.js` | 展示板 A4 左题右空样式、分页与答案附页 |
| `screen.css` / `screen.js` | 屏幕版样式 + 复习 App 逻辑（卡片/判分/进度/持久化） |
| `history.css` / `history.js` | A4 与屏幕版共用的离线 SVG 历史条；在对应变体前内联脚本 |

三种 HTML 导出内联网页的双星号识别模块。正文和表格单元格的成对标记显示为半粗字，正文颜色沿用模板。A4 与展示板在加粗区间的公式处换栏或分页时，两侧均保留字重。

导出模板中的 `$...$` / `$$...$$` 由内联 KaTeX 在浏览器端渲染；跨行行间公式在后端块化时保持完整，再交给模板的 `appendExportText()`。若 KaTeX 资源缺失或单个公式解析失败，会安全降级为原始公式文本。KaTeX 字体在导出时改写为 data URI，因此离线打开 HTML 也不需要访问 `assets/` 目录。

`_read_katex_bundle()` 改写 `@font-face` 时**每个字体族只内联 woff2**（现代浏览器全部支持，
其余格式不会被请求），只有某族找不到 woff2 才回退内联它的全部格式；改写结果按 `katex.min.css`
/ `.js` 的修改时间与大小缓存在进程内（`_KATEX_BUNDLE_CACHE`），同一次运行不重复读盘和 base64。
PDF 也使用同一份本地 KaTeX 内联资源。

### 调用入口

- Web API `POST /api/export` 接受 `format`、`question_gap_lines`、`a4_two_columns`、`history`、`schedule_banner` 与 `mark_missing_cause`，详见 `AI/api/boards.md`。
- 复习调度的共用导出面板默认选 A4 PDF，确认后直接下载。成功后记住格式和参数，失败保留面板供重试。屏幕版始终附带答案并禁用纸面参数，见 `AI/frontend/review.md`。
- CLI：`python omrs_engine.py export ... --question-gap-lines N`；默认 `0`。

## 服务端 A4 PDF

PDF 获取单并发渲染名额后读取题库快照。写锁与 Vault 租约释放后，`omrs/export_pdf.py` 将内联 A4 文档送入独立 Playwright Chromium 进程。CSP 限定内联脚本、样式与本地 data URI 资源，浏览器同时拒绝网络请求和 Service Worker。进程从打印媒体开始，等模板报告图片、字体和布局就绪后，以 A4、100% 缩放和打印背景生成固定纸页。PDF 输出阶段沿用已核验页面。

渲染期限为 45 秒，超时回收进程树。HTML 下载使用各自的生成路径。PDF 排版、解码或字体失败时给出具体错误，服务不可用或忙碌时支持稍后重试。文件下载禁止缓存，题库和 Session 不写入导出记录。部署依赖见 `AI/environment.md`。

## A4 排版引擎（`a4-layout.js` / `a4.js`，浏览器端）

默认几何为 A4、上下 0.5in、左右 0.25in、双栏、栏距 0.5in，栏宽约 `348.85px`（9.23cm）。页底另扣 `FOOTER_SAFE = 8.5mm`，有效栏高约 `994.39px`（26.31cm），页码底距为 `32px`，避免浏览器或打印机裁切。`a4-layout.js` 进入每一栏时用 `getComputedStyle()` 读取栏的布局宽高，图片定宽、SVG 毫米折算和分页预算使用同一套布局像素。

1. **选择栏模式**：`meta.a4_two_columns` 默认为 `true`（双栏），设为 `false` 时**整份** A4 导出只排左栏，栏宽仍约 `348.85px`；每页仅创建一栏，右侧不放题目、不加线框或底纹，满栏后从下一页左栏继续。网页在统一参数面板选择并记忆，单栏示意和提示明确右半页留白；屏幕版不受影响。引擎不会自行检测表格改变栏模式。表格单元格仍使用 `mathText()` 渲染公式；恰好三列时按 `8% / 39% / 53%` 为选项与方程式分配宽度，其它列数由固定表格布局均分栏宽，不向前三列套用三列比例。列宽规则同时用于题面与答案，行高随内容自然增长，不设固定高行。
2. **测真实高度、块级防截断与公式续栏**：文字和表格按当前栏宽 `colW` 进入离屏测量容器，读取布局高度。图片高度按等比宽度计算。元素放入纸页后，按栏的布局高度与显示高度的比例换算实际落位底边。题头、小问、关联等按内容块顺序尽量填满当前栏。某个块放不下时移到下一栏或下一页。含 `$...$` / `$$...$$` 的文字先尝试在靠后的公式边界拆开，前缀留在当前栏，公式及后文从下一栏顶部继续。无公式文字整段换栏。
3. **稳定字体与打印复核**：A4 正文使用内嵌 `OMRS Print Serif`（Noto Serif SC），元信息使用 `OMRS Print Sans`（Noto Sans SC）；标题、题头、元信息和标签均有显式行高。`omrs/export_fonts.py` 保留上游 Unicode 分片，按数据与固定文案选择所需分片，跳过图片 data URI；资源读缓存按文件时间戳和大小失效，只用标准库，不联网或依赖系统 `local()`。WOFF2 与 SIL OFL 许可随 HTML 内嵌，源文件与 SHA256 分别在 `assets/vendor/fonts/PRINT_SOURCES.json` 和既有 `SOURCES.json`。导出件会变大，大小取决于字符覆盖；新增字体仅用于 A4，屏幕版与展示板沿用既有模板。

   初次排版先等待图片和已有字体，生成中文与 KaTeX DOM 后再次等待 `document.fonts.ready` 和两帧，再按最终字体重排。页面先挂到 `#stage`，测量宽度和可用栏高来自当前 DOM；每次插入后用元素底边复核，放不下就撤回换栏。`beforeprint`、打印媒体变化、`afterprint` 均同步重排；窗口 resize 去抖 80ms 后复核，涵盖浏览器缩放。打印媒体与屏幕字体度量不同时允许改变分页，以完整内容为准。`keepNext` 若落在栏底 56px 内则换栏；题间留白仍为普通定高块。

   整份排版最后再查所有栏底。单个公式、表格或文字块超过整栏时，显示排版失败、禁用打印并从打印结果移除纸页，建议拆分过高内容或调整超长公式；不静默截断。单双栏等宽，切换单栏不能扩大公式或表格的可用宽度。字体失败同样明确报错。字体尚未就绪时用 Ctrl+P，会打印等待提示而非未校验的题面；排版完成后再打印。运行结果 `window.__OMRS_RESULT` 为 `{pages, warnings, errors}`。修复仅进入新生成的 HTML，历史下载件须重新导出。
4. **长图切片**（核心）：
   - 整张能进当前栏剩余 → 不切。
   - **PACK**（图能进一整栏但进不了当前栏剩余）：仅当能找到干净白缝时，切一片把当前栏填满、余下顺到下一栏；**找不到干净缝就整段顺到下一栏，绝不为填栏切穿内容**。
   - **FORCE**（图高过一整栏，必须切防截断）：优先用当前栏剩余里的白缝切，否则按整栏切；极端情况（密排长图无任何白缝）在墨最少处切并**标红虚线 + 顶栏告警计数**。
   - 切口靠 `analyze()` 读像素：逐行墨量 → 自适应底噪（5 分位 floor + 宽度相关容差）→ 连续 ≥G 行安静即「缝带」，切在缝带中心。
   - 切片用 `.slice`（固定高 + `overflow:hidden`）裹同一张 `<img>`、负 `margin-top` 平移——即 `srcRect` 的 HTML 安全版：浏览器零渲染怪癖、图只存一份。
5. **页码**：因分页由引擎掌控，每页底部居中渲染 `i / 总页数`（打印可见）。

顶栏（不打印）有「打印/导出 PDF」「显示切口」开关与状态（页数/排版耗时/切穿告警数）。

### 题目区与反馈区

正文分两节，错因一律在**反馈区**，不再出现在题面下方（见 `a4.js::buildBlocks()`）：

- **一、题目**：题头 + 题面块 + `关联`（关联是解题线索而非答案，留在题面区）+ 题间留白。
- **二、反馈区**：每题一块，标题行「第 N 题 [UID]」下面直接跟答案正文，**紧接着**同题的 `错因` 块（`noteBlock`），同属一块、不另起标题。选择反馈区历史时，图表与题头同块排版；无答案、错因和历史的条目不占位，整节无内容时不输出。
- 勾选「导出答案」：反馈区每题都有答案 + 错因。未勾选时仍可独立导出错因与历史，不以答案开关隐藏历史；导语按实际内容说明。历史图关闭或放题目区时，反馈区只保留原有答案与错因。
- 导语提示「做完后再翻到末尾的反馈区核对答案与错因」；**早期版本那张「反馈勾选表」已连同 `.fb-row` 样式一并删除**（反馈改在主程序反馈页录入）。

> 实测：同一份 16 题数据，旧 docx 11 页、栏底留白高达 65%/49%/30%；A4 HTML 压到 7 页、各栏留白个位数，长图跨栏切在不可见的白缝处，无截断。

### 练习历史微型图

`_load_export_questions()` 保留 SQL 题目的稳定 `question_id`，`_export_question_history()` 只读取该身份的有效 `history_projection` 记录。按业务作答日期与时间从近到远排序，同刻按记录顺序倒序，先截取最近 N 次；补录早期练习不会因提交较晚而挤占最新位置，改名与复用 UID 不会串历史。不解析 Markdown 历史；关闭时不读记录，空历史不产生占位。只内嵌日期、时间、0–10 分与对错，不带历史备注。

`questions[].history` 与 `answers[].history` 只在选定位置携带最近记录，数据数组保持新到旧。共用 `history.js` 对副本反转后绘制，柱子和无障碍说明均为左旧右新，左端标最早日期、右端标最新日期；单条只标一个日期，不修改原数组。参数面板示意采用相同方向。

柱高统一按 0–10 分缩放，绿对红错与分数独立，零分保留细条；每柱有 ✓ / ×，首尾日期可关闭，跨年显示年份。历史条高 51px（约 13.5mm），最多 8 次时优先与题头并排，更多记录移到题头下方以保留字宽。整个题头由排版器一起测量、换栏；纸面字体字符覆盖包含固定图表文案。屏幕版共用同一 SVG，反馈位置折在「显示答案」之后。

## 展示板打印版（`board.css` / `board.js`，v1.14.0）

展示板导出是独立的 `format:"board"` 变体，输入为 `board_id` 而不是临时 UID 列表。
服务端（`build_board_export_data`）读取 `boards.json` 中的题目引用，跳过缺失题和停用题
（不自动从板里清理），分块、内联图片与标记颜色后交给浏览器；**分页、切片、续排全部在
浏览器完成**，与 A4 引擎同一套思路。完整设计见 `board.md`，这里只记导出契约。

### 固定几何与纸面规则

- A4 纵向 `793.7 × 1122.52px`，`@page{size:A4;margin:0}`；左右 10mm、上下 12mm，
  页脚安全带 8.5mm，不额外预留装订区。
- 页眉每页固定「错题集」；`show_meta` 开启且数据有生成日期时在标题右侧显示日期，否则只有标题。页脚只印板内**绝对页码**；
  板名不上纸。
- 题栏宽 = `(内容宽 − 24px) × (1 − note_ratio)`，`note_ratio` 默认 0.50（0.30–0.55）；
  扣除 24px 间距后题栏与右侧留白默认等宽。右侧留白不生成任何 DOM（无横线 / 底纹 / 笔记框）。
- `mode:"new"` 使用 `printed.print` 中记录的原纸 `note_ratio / gap_lines` 排版占位区之后的新题，
  不使用当前板设置覆盖原纸几何；锁定板因此能保持已打印的比例。每次浏览器排版完成都会把实际采用的
  `PRINT_STATE` 写进 `layout.print`；记录纸面时，`mode:"all"` 保存这份快照，`mode:"new"` 保留原纸
  快照；缺少该字段的旧导出件在整板记录时回退当前板设置。
- 题间留白由**每题绝对行数**决定（每行 18px）：导出数据里每道题都带算好的 `gap_lines`
  （0–48），继承关系已在服务端解开，模板不需要再知道板的全局值。留白放不下就贴到页底，
  不为它另起一页。
- 题头「第 N 题 [UID] 标记芯片」单行，元信息「科目 · 分类 · 难度」一行；题目跨页时新页顶部
  补「第 N 题（续）」。文字按公式边界拆段、表格整块、长图切白缝——与 `a4.js` 相同规则。
  题面栏里只有题面和 `关联`；`错因` 不出现在题面栏，改跟在答案附页**同题答案之后**（与 A4 /
  屏幕版一致）。`answers:"none"` 时错因无处可去，整份不输出错因——展示板是打印作答纸，不导出
  答案时也就不给错因。
- 长图找白缝时，宽于 600px 的图先等比缩到 600px 宽再逐行统计墨量，缝位按比例映射回原图坐标
  （`analyze()` 的 `ANALYZE_W`）。手机拍的大图从逐像素扫描的几百毫秒降到几毫秒，缝位误差在
  一两个原图像素内，落在切片安全余量里；600px 以内的图行为与原来完全一致。
- 标记芯片打印变体：18% 淡底 + 同色相压暗到 AA 对比度的文字（`_board_label_ink`，与
  `assets/app/domain/labels/color.js::lblInk` 同算法），高 15px。
- 不绘制装订导引线、3 孔、26 孔或其他打孔圆圈。
- **切割线**（`.cut-line`）画在每题留白的末尾，是「这道题写到这里为止」的提示。样式由
  `cut_line` 决定：`none` 不画、`dash` 淡虚线、`solid` 淡实线；`cut_label` 开启时右端加一枚
  「第 N 题止」小标。线画在 `.page-inner` 上而不是 `.col` 里（`.col` 是 `overflow:hidden`，
  画在里面会被裁掉），`top = HEAD_H + 留白末尾相对题栏顶的偏移`，宽度等于**内容全宽**
  （题栏 + 24px 间距 + 右侧留白区）。打印色比屏幕深一档（`#ddd6c9`），否则喷墨印不出来。
- `answers:"append"` / `include_answers:true` 时答案排在新页附页，不占右侧留白。
- 表格沿用 A4 的列宽规则：仅三列使用选项／方程式比例，其它列数均分实际题栏宽度；答案附页采用同样规则。`tests/smoke_a4_print.py` 覆盖 A4 单／双栏、展示板题面与答案的 1–6 列，在屏幕和打印媒体下检查列宽、内容溢出与表高。

#### 四种情况不画切割线

`recordCut()` 的守卫，改动时要连同 `tests/smoke_board_print.py::BoardCutLineSmokeTest` 一起看：

1. `cut_line: "none"`；
2. 留白贴到页底（`y >= COL_H - 2`）——撕下来就是整页，标了没有意义；
3. 留白被顶到新页顶部（`y <= 0.5`）；
4. 答案页，以及仅新增模式里已打印占位区之内的位置（`y <= cursor.y`）。

所以「切割线条数 ≤ 题数」，不是恒等；断言条数时只能用上界。

### 打印模式与纸面记录

`mode:"all"`（默认）整板从第 1 页排；`mode:"new"` 只排尚未进入纸面记录的题目：模板在
`printed.cursor.page` 页顶部放一个高度为 `cursor.y` 的占位块（屏幕上斜纹提示，打印时透明，
该页页眉页脚也隐藏），新题从占位块下方续排，需要新页时跳到 `printed.pages + 1`；占位页
没放进任何新题时不输出。`mode:"new"` 沿用纸面记录里的 `note_ratio / gap_lines`；预览内的
增量 `relayout` 也固定使用本次导出初始化时的纸面快照，宿主后来改变的当前板比例不会改变旧纸的
占位几何。
没有可导出的题目、没有纸面记录却请求续印、或没有新题时，抛出 `BoardExportUnavailable`，HTTP 返回 400 和原有 `{status:"error", msg:"…"}`。该异常继承 `RuntimeError` 并携带 `status=400`；未知异常仍按服务器错误返回 500。网页在已知无可打印题目时直接展示空状态并拦截打印／下载。

### 宿主 ↔ 模板消息协议

导出 HTML 既是打印产物，也是展示板页里那个常驻预览 iframe 的内容，两边靠 `postMessage`
对话（同源 `srcdoc`，`sandbox="allow-same-origin allow-scripts allow-modals"`）。
常驻预览的每份 srcdoc 注入独立 `window.OMRS_PREVIEW_TOKEN`，双向消息携带 `previewToken`；宿主核对来源窗口、token、板 ID 与模式，模板拒绝不同 token 的宿主消息。独立导出件不设 token，回传值为空。内嵌 HTML 自带 `embedded`，首轮排版前就收起顶栏。

**模板 → 宿主**（`opener` 与 `parent` 都发）：

| 消息 | 时机 | 载荷 |
|---|---|---|
| `omrs-board-layout` | 首轮排完、每次 relayout 之后 | `{boardId, mode, layout, view}` |
| `omrs-board-view-state` | 单页 / 缩放变化后 | 同上，`layout` 复用上一次 |
| `omrs-board-printed` | 顶栏点「✓ 已打印，记录纸面」（嵌入式预览里顶栏是收起的，这条只来自独立窗口） | `{boardId, mode, layout}` |
| `omrs-board-select` | 点纸面上某道题 | `{boardId, uid, idx, page}` |

**宿主 → 模板**：

| 消息 | 作用 |
|---|---|
| `omrs-board-relayout {print, gaps}` | 就地重算几何并重排；`gaps` 是 `uid → 绝对行数 \| null`（null = 继承 `print.gap_lines`），整份覆盖 |
| `omrs-board-goto {page}` / `{uid}` | 翻到某页 / 跳到某题所在页 |
| `omrs-board-view {single, page, scale, embedded, motion}` | 一次一面 / 页码 / 缩放及嵌入式动效配置；`motion` 为 `{kind:"fade|slide|paper|none",duration:100..800}`。仅 `embedded:true` 的单页预览播放动效；独立下载和打印保持静态。只写一条 `<style>`，不重排。缩放以 `#stage` 左上角为原点、舞台宽度放到 `100% / scale`，缩放后正好占满视口且纸页仍居中。`embedded:true` 给 `<body>` 加 `.embedded`，收起顶栏 `#bar`，上边距改为 24px 的桌面留白 |
| `omrs-board-request-layout` | 补要一次已有的 layout |

关键取舍：**几何类改动全程零网络请求**。拖版面滑块、改题间留白、换切割线样式都走
`omrs-board-relayout` 在 iframe 里就地重排，不重新请求那份将近 1MB 的导出 HTML；
翻页动效也只在 iframe 内改变 `transform` / `opacity`，不重新排版。动效未完成时再次翻页会取消当前动画，只执行最新目标；动画结束会清掉 `fill: forwards` 的残留效果，确保纸面恢复静态几何；`prefers-reduced-motion: reduce` 或关闭动效时立即切换。
增删题、排序、换模式以及答案 / 标记显示开关变化会在保存后重新导出。

排版完成后模板写 `window.OMRS_LAYOUT`（`{mode, print, pages, page_numbers, rendered_pages,
partial_page, cursor, items[{question_id, uid, hash, segments[{page,top,height}]}], answer_pages,
warnings}`）与 `window.OMRS_LAYOUT_TIMING`（`{total_ms, passes}`），设置
`<html data-omrs-layout-ready="1">`，并向 `opener`/`parent` 发送
`{type:"omrs-board-layout"}`；顶栏「✓ 已打印，记录纸面」发送 `omrs-board-printed`。主程序
将独立打印窗口的 layout 绑定到导出任务；下载的 HTML 在记录时用同份内容测量。`POST /api/board/printed` 保存这份快照与导出时正文指纹，展示板「预计页数」则取常驻预览的 layout（见 `board.md` §4.2）。

`board.js` 的 `initialRun()` 在首轮排版前先并行做两件事：预载图片、按数据里是否出现 `$`
决定要不要 `document.fonts.load()` 预热常用 KaTeX 字体族。首轮排完再比对
`document.fonts` 里新加载的字体，只有确实多出字体时才用最终字体重排第二遍。含公式的板因此
通常一趟排完（`passes: 1`），30 题板的就绪时间约 0.28s；纯文本板本来就不会触发第二遍。

顶栏（不打印）有「打印 / 导出 PDF」「已打印，记录纸面」「显示切口」和状态（本次页数 / 页码范围 /
排版耗时 / 告警数）；仅新增模式另有橙色提示条说明哪一页要放回原纸。

### API 形态

```json
{"format": "board", "board_id": "BD-20260904-a1b2c3", "mode": "new", "include_answers": false}
```

响应为 `text/html; charset=utf-8` 自包含文件，文件名 `OMRS-BD-<板名>[-新增]-错题集.html`
（`Content-Disposition` 带 ASCII 兜底 + `filename*`）。

## 屏幕版（`screen.js` / `screen.css`）—— 全屏卡片复习 App

定位：**用手机/平板复习的轻应用**，与桌面端仪表盘（`assets/app/styles/index.css`）共用同一套设计令牌（暖棕 `--accent:#8b5e3c`、米色底、Noto Sans SC、8px 圆角、柔和阴影），导出件与主程序观感一致。移动优先、所有交互在拇指区可达，桌面端自动适配（卡片定宽居中、抽屉变居中弹窗、支持方向键）。

题面和答案的 `{t:'table'}` 块由 `renderBlocks()` 输出为可横向滚动的 `.md-table-wrap`，每个单元格继续用 `mathText()` 渲染 LaTeX。屏幕版保持一题一卡，不因表格切换整份布局。

**一题一屏。** 顶栏 = 圆形 logo + Session 号 + **进度环**（随判定填充，signature 元素）+ 抽屉按钮；中部 = 单张全屏卡片（题面过长则卡内滚动）；底栏 = 上一题 / 下一题箭头 + 题号 + 主操作按钮。翻题：手机左右**滑动**、桌面方向键或箭头按钮、抽屉网格点任意题跳转。

**作答流程（每张卡）**：读题 → 点「显示答案」展开解析 → 判 **答对 / 答错**（互斥，红绿高亮）→ 给 **0–10 分**自评（滑杆 step=1 + 快捷档 0/4/6/8/10）。判对默认 10 分、判错默认 4 分，均可调。

**评分释义（实时）**：分数框下方的提示随「对错 + 分数」即时变化，文案直接取自 OMRS 熟练度算法 `compute_mastery_update` 的四象限（高分阈值 = `high_score_threshold` = 7）：

| | 分 ≥ 7 | 分 < 7 |
|---|---|---|
| **答对** | 已击杀（一次高分答对） | 磨合中（答案对但不熟） |
| **答错** | 粗心 / 陷阱（思路对，栽在细节） | 真不会（关键步骤没掌握） |

抽屉里另有一张**常驻评分标准**卡片，把这四象限写死作速查；阈值若在 `common.py` 调整，此处文案需同步。

**作答情况抽屉**（点进度环或顶栏 ☰）：
- 三张统计卡 **已作答 X/N · 答对 · 答错**——只计对错，**不做总分/平均分**（按需求刻意去掉聚合分数）。
- **各科作答** 条形（绿=对、红=错段，多科目才显示）。
- **评分标准**速查卡。
- **跳转网格**：每格按判定着色（绿对 / 红错 / 空未判），格内显示该题自评分；点格跳题。当前题描边高亮。
- **「📋 复制作答 JSON（导入主程序反馈）」**（accent 配色独占一行）+「跳到第一道未判定」「清空记录」。复制按钮（`copyAnswersJson`）只导出**已判定**的题：`{type:"omrs-feedback", version:1, session_id, exported_at, total, graded, items:[{uid, is_correct, sub_score}]}`（score 未动过滑杆时按默认对→10 / 错→4 落盘；完整格式见 `data.md` §11）。`session_id` 优先取 `meta.session_id`（`_build_export_data` 已注入），旧导出件回退正则解析 `meta.sub`。复制走三级兜底：`navigator.clipboard` → `execCommand('copy')` → 自动**下载 .json 文件**（文件内容同样可粘进主程序导入框）。

**持久化**：每题 `{revealed, verdict, score}` + 当前题号写入 `localStorage`，key = `omrs_review_` + (Session 子标题 + UID 列表) 的指纹，**换一份导出件互不串档**；防抖写入，刷新/重开自动恢复进度。隐私浏览等禁用 `localStorage` 的环境会降级（顶部提示「无法保存」），功能仍可用、仅不持久。

**图片灯箱**：点任意图全屏放大，点击 / Esc 关闭。

> 注：导出件本身仍**不直接回写题库**（沿用「改源题后重导」的取舍）；0–10 分与 OMRS 主观分同量纲。复习完成后用「复制作答 JSON」→ 主程序「提交反馈」页**导入作答 JSON**，即可半自动回写（自动关联 Session、填充反馈行，人工核对后提交）。

## 脱敏源码 ZIP

设置页的「下载脱敏源码」由 `omrs/source_export.py` 生成 ZIP，与题目 HTML 导出独立。它按固定项目文件、源码目录和文件类型扫描当前工作区，包含未提交源码，不需要 Git；个人题库、运行目录、`AI/logs/`、缓存、构建产物和符号链接不进入包。`SOURCE_EXPORT_MANIFEST.txt` 列出实际包含文件；完整范围和 HTTP 响应见 `api.md`。

## 待办

- Markdown 表格当前只保留结构与公式，不保留对齐语义；A4 把整张表格作为一个不可拆块，极端超长表格可能超出单页。后续扩展时应同时修改 `_text_to_blocks()`、A4 与屏幕版模板，并补两种变体的回归测试。

## MCP 不可变快照

export_board 按 all/new 调用现有展示板模板，附件回调绑定当前题目的 images 列表并复用受限原图读取。没有任意路径回退，PNG/JPEG/GIF 每张8 MiB及完整解码保护；图片内联仍保留原字节。Markdown题文件拒绝越界和链接。SVG按独立规范保留向量原件与纸面检查元数据，重复引用同样计入输出预算。输出最多64 MiB，文件名过滤控制字符及路径符号，移除已打印按钮，不写纸面或学习Ledger。

快照由 mcp_exports.py 保存：同request_id复用原板版本的字节；独立SQLite先原子登记稳定编号与完整HTML恢复副本，再原子落0600 HTML文件。崩溃重试/下载从恢复副本重建同一快照，不重新读取已变板。24小时后访问或下一次导出清理文件及恢复副本，保留幂等墓碑防止旧请求重新生成。

响应只含export_id、板版本、范围、大小、SHA、期限及主Web下载链接。GET /api/mcp/exports/download?export_id=编号 需Web登录（沿用本机免PIN），MCP凭据拒绝；下载禁止缓存，HTML可离线排版，PDF通过浏览器打印。

## 安全路径与计划身份

题图只从 `错题/附件/` 中按安全相对路径或唯一文件名读取，不接受绝对路径、链接、穿越或第二次URL解码；图片读取和 `/api/image` 使用同一受限读取器。按Session导出先检查绑定条目；unresolved/archived必须由用户在详情处理，稳定身份不存在时不按UID重用回退。停用题仍按原导出规则跳过。

导出在短租约与写锁内捕获题目、图片及版面数据；HTML模板渲染与下载发送在捕获段之外。按稳定question_refs导出在同一捕获段解析身份，避免移动期间先解析UID再取到新题。源码包导出只读项目源码，不取得题库生命周期租约。

复盘含图导出通过安全附件读取捕获到临时staging，释放租约后再压缩。HTTP使用 `build_review_export(...,file_artifact=True)` 返回临时ZIP路径并分块发送，下载完成或失败均清理临时件；默认调用保留原字节回执兼容。

## 静态 SVG 配图

题目SVG按 `AI/question-svg.md` 保留原字节和纸面检查元数据，自包含内联至三种HTML。A4和展示板最多按90mm宽整图放置，剩余栏高不足则整图换栏，实际栏宽更窄时复核字号与线宽。A4 按布局宽度检查，预览显示缩放不改变可读性判定。缺失、校验失败、解码失败或实际尺寸不达标均明确失败。A4 禁打印，实际栏宽不足时提示放大图中文字与线条后重新导出。展示板清空有效版面并通知宿主停止纸面测量与记录，修正栏宽后可重新排版。SVG内文字依赖设备字体，不继承宿主文档内嵌字体。

## 调度首页SVG提醒

`omrs/schedule_banner.py`保存默认关闭的服务端模板。正式Session在创建事实中快照SVG字节与摘要；之后修改模板不改变既定Session，旧Session没有快照则不显示。导出可明确关闭、选当前模板或提供替换SVG，仅作用本次HTML。展示板不注入此区域。

横幅使用共享静态安全层和197.3mm通栏纸面profile，最大28mm高，文字至少8.5pt；题目图规范维持90mm。A4等待图像解码与字体稳定后真实测量：第一页通栏横幅位于题目之前，同时扣减左右栏高度，后续页恢复原高，无横幅不创建节点。超高、危险或解码失败阻止导出/打印。屏幕版开始处仅显示一次，HTML内嵌SVG字节，离线可用。

## 统一导出与缺错因标记

计划详情只有一个「导出」入口，A4 PDF、A4 HTML 和屏幕版 HTML 共用参数面板。`mark_missing_cause` 为严格布尔，默认 false。为 true 时，`questions[].missing_cause` 按当前有效错因摘要是否为空计算，撤回记录不计。模板在题号旁显示黑白描边「待补错因」，A4 内嵌字体包含所需字形。错因正文仍只进入答案／反馈区域，题目和调度保持原状态。已有历史记录与答案开关不影响该判断。

提醒库由`omrs/schedule_reminders.py`提供，单素材静态SVG不超过256KiB，共享首页打印校验；最多64张、SVG总量4MiB。素材内容不可覆盖，删除不影响正式Session快照或已下载HTML。导出`schedule_banner.mode=library`附`id`选用素材；素材不存在时明确失败，不静默替换。旧session/off/current/replace模式仍兼容，网页以画廊选用素材，不在导出面板粘贴源码。

AI生成只调用已配置并启用的助手模型，返回校验后的预览，不自动保存、设默认或写入正式题目；网络请求期间不持业务写锁。手动导入与AI保存共用静态安全和纸面规范。新计划默认变更使用revision保护；历史Session按创建事实中的原字节导出。

导出时通过 `omrs/images.py` 的 image_size 读取题图尺寸，题图与草稿使用相同的尺寸解析。
