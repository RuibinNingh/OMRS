# 前端：题库、筛选与标记

> **速查**
> - 职责：题目库页（表格 / 画廊、筛选抽屉、批量、视图预设）、`filterItems()` 筛选语义、标记组件接入
> - 入口：`assets/app/features/questions/`（`index.js` 控制器与页面契约、`state.js` 状态与纯函数、`view.js` 外壳模板、`list.js` 表格 / 画廊、`dialogs.js`、`questions.css`）；题目操作 `assets/app/domain/question/ops.js`；筛选语义 `assets/app/domain/items.js` 的 `filterItems()` / `filterAll()`；标记芯片与颜色在 `assets/app/domain/labels/`，选择器浮层和管理对话框分别在 `picker.js`、`manager.js`；录入表单从 `index.js` 的 `openCreateLabelPicker()` 打开共用浮层
> - 不变量：所有列表共用 `filterItems()`（经 `domain/items.js::filterAll`）；默认隐藏停用题；偏好与视图预设的 localStorage 键名沿用旧版；表格视图不拉题目详情
> - 必跑测试：`node --test tests/app/questions.test.mjs tests/app/entry-date.test.mjs`、`python3 tests/e2e/questions.py`、`python3 tests/e2e/library_cache.py`、`python3 tests/e2e/entry_date_filters.py`、`node --test tests/app/labels.test.mjs`、`tests/app/dashboard.test.mjs`
> - 相关：`AI/frontend.md`（索引）、`AI/frontend/qview.md`（题面渲染与弹窗）、`AI/frontend/architecture.md`（页面契约与模块分层）

## 题目库页（`assets/app/features/questions/`，P5 第 2 轮起）

页面契约 `{ id: 'questions', workbench: true, mount, actions, keys }`：`mount()` 读偏好、建控制器、在根上委托整行点击，
每次状态变化 `paint()` → `morph(#panel-questions, view(state, env))`，之后 `afterPaint()` 补 DOM 属性
（全选框半选态、双滑块填充条的 `--lo / --hi`——不写 `style=`，R6），画廊视图再把题面挂载点交给 domain 的 `qvRender()`。
动作一律 `data-action="questions.*"`（`data-change` / `data-input` 同命名空间），没有内联事件、没有 `innerHTML`。

**状态**（`state.js`，模块单例 + 纯函数，`tests/app/questions.test.mjs` 全覆盖）：`filters`（页面自己的数据，不读 DOM）、
`live`（双滑块拖动中的预览值：只更新命中数与文案，松手 `change` 才并进 `filters` 重排）、`quick`（计数条快捷筛选）、
`prefs`、`selected`（跨筛选保留）、`cursor`、`drawer`、`menu`。`toItemFilters()` 把 `filters` 翻成 `filterItems()` 的条件形状，
`activeFilters()` 把「用户设了什么」转成 chips（滑块在两端、下拉为空都算未设；每项带 `kind` 供 `clearFilter()` 单独撤销）。

**布局**：一张卡 = 工作栏（搜索 `/`、「筛选」带条件数徽标、排序、表格 / 画廊、「列 / 密度」或「列数 / 密度」浮层、仅图标的
「重新扫描」`app.scan`）→ 计数条（需复习 / 没掌握 / 待攻克 / 顽固题 / 停用快捷筛选，再点取消；顽固题是 `filterItems` 之后的后置过滤）
→ 条件 chips → 列表 | 抽屉。>1160 整屏工作台：卡片吃满剩余高度，只有列表与抽屉各自滚动，表头吸顶；≤1160 抽屉折到列表上方；
≤760 表格降级为卡片列表（D4：每格带 `data-label` 小标题，勾选 / 题目 / `⋯` 占第一行），全部可点目标 ≥40px，批量条铺满底部。

**筛选抽屉**：科目 / 分类 / 知识点下拉、标记芯片（点亮即选，≥2 个时出现「任一 / 全部命中」）、难度与掌握度双滑块
（`.qlb-dual`：两条 range 叠放，只有滑块本体可点；推一头越过另一头时带着走）、到期 / 状态 / 题目三组分段按钮、录入日期与视图预设（一键应用、存为视图）。
复习时间分为需复习、3 天内、7 天内、之后和新题。需复习按当前记忆预测低于调度目标筛选，新题按未练习判断。

**录入日期**支持全部、今天、最近 7 天、最近 30 天和自定义。快捷范围按上海业务日计算并包含今天。自定义点击「应用日期」后才更新结果，可只填一端；起止日倒置时提示错误并保留已生效结果。日期条件计入命中数，显示为可单独移除的筛选按钮。日期筛选或录入日期排序生效时，表格与画廊显示录入日。

**表格**：默认列勾选、UID / 科目·分类（顽固题标「顽固」）、标记（芯片 + 「＋」开标记选择器）、掌握度、价值、到期、状态、`⋯`；

叠在题目对话框上时，标记选择器通过 `ui/overlay.js` 的 `hostGuest()` 托管到活动对话框，避免被 inert；Esc 由 overlay 处理。标记管理使用 `ui/dialog.js` 的原生对话框。主模块的 global 键处理也会关闭当前打开的选择器或标记管理。
难度、稳定度、次数、上次复习 在列设置里打开；行密度舒适 / 紧凑。状态去掉 `状态/` 前缀；击杀题保留复核档位说明，到期显示逾期／今日／未来或M/D复核
（`title` 写明档位、间隔、实际复核日期及累计击杀次数，缺日期显示「待复核」；停用题不出）。**表格不拉题目详情**（一屏几十行各发一次 `/api/question` 不值），
「次数」列保持纯数字。整行点击（跳过勾选框、按钮、标记格）进题目弹窗，弹窗 ←/→ 翻页顺序就是当前列表顺序（`qvSetContext('q', uids)`）。行 / 画廊卡是 `tabindex=-1`（不进 Tab 序列）：弹窗关闭后游标移到最后看的那一题，焦点回到它的行（`viewQ(uid, 'q', {returnFocus})`）；聚焦的总是游标行，游标描边就是可见焦点。

**画廊**：默认桌面4列，旧auto或1–6列、密度与元数据偏好保留；≤1160最多3列、≤760单列。左侧4px掌握度色条按原值分为新题灰、低于40%红、低于80%黄、其余绿；停用用虚线，状态同时有文字。脚注固定掌握度短条／整数或新题、到期、价值，值0有效。击杀徽标为“已击杀 · M/D复核”，缺日期明确未记录，完整档位／间隔／累计成绩在说明中。

舒适且元数据关闭时桌面卡208px、手机176px；同排等高。手机题干最多3行，搜索和排序同行，快捷chips单行横滚，390首屏至少3张完整卡。正文与点击目标保持既有字号和40px要求。图片／公式在受限预览中显示，点击进入完整题面。预览复用qview缓存，挂载点data-morph=skip，准备完成标记data-preview-ready=1；切换密度／身份才重挂。

元数据开关打开后才显示难度、次数、录入日与战绩带；默认脚注不被战绩替换。标签最多3枚，其余显示数量，新增／编辑标记由⋯菜单访问。题库“创建日期”排序优先created_at、回退entry_date，缺失最后并按UID稳定收尾。

**按需挂载**（v3.5.1 起）：`index.js` 用 `IntersectionObserver` 只挂载可见范围上下 400px 内的卡片题面，其余卡片保留空预览。已有详情缓存的立即挂载，需要请求的每 80ms 合并一次，只取届时仍在范围内的卡片。`data-qv-for` 在真正挂载时写入，切页返回沿用旧 DOM 时未挂载的卡片会重新登记。浏览器不支持 `scrollMargin` 时退为进入可见范围才挂载。浏览器自带的页内查找因此只能找到已挂载卡片的题干。统计数据到达前列表显示「正在加载题库…」。

**行内 `⋯` 菜单**（`ui/menu`）：查看详情 / 打标记 / 编辑 Markdown / 迁移分类 / 停用·恢复 / 删除。菜单项在 `setTimeout(0)`
之后执行——`domain/labels/picker.js` 的标记选择器在 document 上监听点击关闭，同一次点击里打开会被立刻关掉。

**批量条**（fixed 底部）：打标记（`L`，`ui/dialog`：勾选添加 / 移除，另可当场新建一个标记并添加）、
停用 / 恢复（逐题，失败计数）、导出 A4（不含答案）、「AI 归类」（`.ai-only`，助手启用才显示：把选中的题作为引用、在 AI 侧栏新对话里请 AI 按错因或知识点给分组与标记建议，写入仍走整批打标记的审批；超过 20 道只附前 20 道并在提示词里注明）、清空（`Esc`）。

**键盘**（`core/keys.js` 作用域 `questions`）：`/` 聚焦搜索（搜索框里 `Esc` 先清空再失焦）、`F` 抽屉、`V` 视图、`[ ]` 画廊列数、
`↑↓` 行游标、Space 勾选游标行、Enter 打开、`L` 批量、`Esc` 依次关浮层 → 清空勾选 → 关抽屉。标记选择器打开时全部让位；
焦点在按钮上时 Space / Enter 交给按钮本身。

**偏好与视图预设**（只存本机，不上传）：视图 `omrs-q-view`、密度 `omrs-qb-density`、元数据 `omrs-qb-gallery-detail`、战绩带
`omrs-qb-streak`（缺省开）、列数 `omrs-qb-gallery-cols`、列 `omrs-qb-columns`；「恢复默认显示」保留视图、其余回默认。命名视图存
`omrs-question-views`，格式沿用旧版（`fields` 以旧元素 id `q-search`、`q-filter-subj`… 为键 + `labels` + 视图 / 列 / 密度 / 列数 /
战绩带 / 元数据 / 题面换行），旧版存下的视图照样能用；当前条件与某个视图一致时该视图按钮高亮。题面换行（简略 / 完整）是全站 qview
共用的偏好，归 `domain/question/markdown.js`（`omrs-qb-md-mode`），在浮层里切换后 `qvRerenderAll()`。视图预设也保存录入日期模式或固定端点；相对范围每次按当天展开，旧预设缺少日期字段时等同「全部」。

**页面联动**：题库挂载期间订阅 bus 的 `questions:render` 重绘列表；收到 `questions:preset` 时先清空筛选条件，再应用预设，并保留视图与列设置。仪表盘切页后发送预设；停用筛选不会残留。

### 题目操作（`domain/question/ops.js`）

迁移分类（`POST /api/question/move`，后端按目标分类已有 UID 的最小缺口分配新 UID，`question_id` 与历史保留）、停用 / 恢复
（`POST /api/question/suspend` / `POST /api/question/resume`；停用题不进调度、统计与数据分析，列表里灰色虚线弱化）、删除（`/api/question/delete`，二次确认写明
删除 Markdown 正文、只保留 Ledger 归档与历史反馈、附件图片不删）、批量停用 / 恢复、批量导出 A4。确认与输入走 `ui/dialog`，结果走
`ui/toast`；成功后清详情缓存 → `reloadData()` → 失效重绘挂着该题的 qview → 刷新历史动态。题库页、题目弹窗与各处 qview 的工具按钮共用。

**Markdown 编辑器**在 `assets/app/domain/question/editor.js`（`ui/dialog`，P5 第 3 轮起；打开、保存与焦点规则见 `AI/frontend/qview.md` §4.2）：`GET /api/question/raw` 打开纯文本，保存 `POST /api/question/markdown`；只改正文时后端只更新 fingerprint，改 YAML 结构化字段写 metadata update commit。

### 通用 Markdown / LaTeX 渲染
- `renderMd()` 只允许三类受控 HTML：图片 `<img>`、KaTeX 输出、降级公式 `<span class="math">`；普通文本始终先转义。默认 `full` 保留每一处普通换行，空行仍按 Markdown 段落处理；只有用户在显示设置中选「简略」时才合并单个换行。
- 支持 Obsidian 图片 `![[name.png]]`、`![[name.png|300]]` 和 Markdown 图片 `![alt](path)`，图片名统一取 basename 后走 `/api/image?name=...`。
- 题图加载失败时，捕获 `img[data-omrs-image]` 的 `error` 事件并用 `textContent` 显示缺图文件名；图片名不进入内联 JavaScript。
- 支持行内 `$...$` 和行间 `$$...$$`，包括跨多行的 `$$` 块（先合并后再交给 KaTeX，`cases` 等环境不会被按行拆散）。KaTeX 加载成功时使用 `katex.renderToString(..., {throwOnError:false})`；加载失败时保留公式内容并加 `.math` 样式。
- 各页面从 `assets/app/domain/question/` 导入 `renderMd()`；题目弹窗、调度 / 推荐预览、即时练习与题库画廊都复用它，需要图片或公式的字段统一使用这一入口。

- 支持带表头和分隔行的 Markdown 表格（分隔单元格匹配 `:?-{3,}:?`，`\|` 表示单元格内竖线）。`renderMd()` 逐行识别后输出 `.md-table-wrap > table.md-table`，缺失单元格补空、超出表头的单元格忽略。
- 表格单元格继续走 `renderMdInline()`，因此文本先转义，图片和 LaTeX 仍遵循同一安全规则；小屏通过 `.md-table-wrap` 横向滚动。这里不是通用 Markdown 引擎，标题、粗体、列表等语法仍按普通文本显示。

## 筛选控件（`filterItems()`）

全局筛选，题库页（`state.js::toItemFilters()` 翻译条件）、调度页和即时练习页共用：

到期天数由 `domain/items.js::dueDays(item, today)` 计算，`today` 只接受有效的 `Date`；未传或被 `map` / `filter` 传入数组下标时按当前上海业务日期计算，非法日期返回 `null`。

| 控件 | 对应字段 |
|---|---|
| 搜索词 | UID / 科目 / 分类 / 标签模糊匹配 |
| 科目 | `subject` |
| 分类 | `category` |
| 状态标签 | `tag` |
| 知识标签 | `knowledge_tags` |
| 难度上下限 | `difficulty`；未指定时使用 0–10 |
| 掌握度上下限 | `mastery`（启用条件时排除null） |
| 录入日期 | `entry_date`；缺失或无效时回退到 `created_at` 对应的上海日期 |
| 排序 | 多种排序方式 |

录入日期条件与其它条件取交集。日期未知的题在不限制日期时保留；日期排序时置后，同日按 UID 升序。题库原有「创建日期 ↑ / ↓」仍按 Ledger 时间排序。

### 用户标记筛选

`filterItems()` 额外接受 `labels: string[]` 与 `labelMode: 'any'|'all'`。
全文搜索同时匹配标记名；`any` 为命中任一标记，`all` 要求全部命中。题库（经 `domain/items.js::filterAll`）、推荐、
导出选题、即时练习都复用这份筛选语义。

### 标记组件与接入

芯片由 `assets/app/domain/labels/chips.js` 生成（`index.js` 的 `labelChip()` / `labelChips()` 将字符串模板包装为 `raw()` 片段），`<=>` 双尖形，变体 soft（默认）/ solid / print，高 20 / 24（`lg`）/ 18px。颜色只写 `data-lbl-c="rrggbb"`：`sheet.js` 为每种用到的颜色往 `<style id="omrs-label-colors">` 的 `@layer domain` 块登记一条规则（`--lbl-c` / `--lbl-fg` / `--lbl-rgb` / `--lbl-ink-l` / `--lbl-ink-d`），模板不写 `style=`。`color.js::lblInk()` 按主题钳亮度保证 AA 对比度，`labelFg()` 为 solid 选 `--lbl-fg-dark` / `--lbl-fg-light`；预设色是 `tokens.css` 的 `--lbl-preset-1…10`（第 9 个灰色也是缺色时的默认）。选择器与管理的数据部分（排序、增改、候选、最近使用、快速区、下一个颜色、批量增删、表单规范化）在 `model.js`，都是纯函数（`tests/app/labels.test.mjs`）；芯片本身的形状与淡底由 `assets/app/domain/labels/labels.css` 的 `.lbl` 定义。

标记接入录入表单、题库、题目 Modal、反馈、即时练习、推荐、导出、
数据复盘和仪表盘。数据页显示按标记正确率/平均分，仪表盘显示活动题目的
标记分布。

直接进入题库 hash 路由时，页面先挂载，再收到初始统计快照；挂载订阅 data 事件重绘列表，确保初始题库数据可用。

## 稳定选择与写入

批量勾选以 `question_id` 为键，当前 UID 只作为行游标和展示。停用／恢复、删除、移动、Markdown、单题／批量标记、导出均在打开菜单或确认框前冻结稳定引用；新写入只发 ID，批量使用有序 `question_refs`。题目移动后操作仍指向原题，归档或未知身份明确失败，不根据复用的 UID 改写新题。

批量标记请求完成后，本地列表也按请求冻结的 ID 找回当前题目再更新标记；等待期间发生移动或快照重载时，不使用请求前的 UID 修改复用编号的新题。

日期解析及天差统一由 `core/date.js` 提供，业务「今天」为 Asia/Shanghai；推荐的 `sort:none` 保留服务端顺序，不执行回忆兜底排序。

## 整批标记归类

标记整理的定义和题目引用一批完成后，统一刷新题库统计、筛选和题面缓存；合并迁移并去重，删除仅摘除引用，正文及其他标记保留。

## 掌握度与价值口径

默认业务列为掌握度、价值、到期、状态，记忆预测使用独立recall可选列。默认掌握度升序、新题在前；满区间不启用掌握度过滤，显式0范围有效，快捷“没掌握”为已练在用且严格小于40%。价值排序先review、new、early，再池内rank，界面给出池内比较说明。新默认画廊4列；已有视图、密度与1–6列保留。omrs-qb-mastery-value-version与snapshot.masteryValueVersion持久化一次迁移，旧列含stability且缺value才补列，用户随后主动隐藏不会被再次补回；保存失败保留筛选与选择。

布局菜单打开时Escape优先关闭菜单并还焦点给布局按钮，即使焦点在元数据复选框也生效；菜单外输入框仍保留原Esc语义。浏览器测试显式聚焦复选框核对菜单关闭、aria-expanded和返回焦点，元数据测试结束恢复表格视图。

## AI 侧栏上下文

题库挂载时经 `domain/ai-context.js::provideAiContext('questions', …)` 登记当前筛选：把筛选芯片文字（搜索、科目、分类、知识点、标记、难度、掌握度、到期等）拼成一条 `filter` 引用（≤200 字），没有筛选时不附带。AI 侧栏的芯片、发送契约与就地动作见 `AI/frontend/assistant.md`「AI 侧栏」。

题库无内容时使用公共空状态与 tray 图标。
