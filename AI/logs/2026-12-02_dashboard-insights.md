# 2026-12-02 仪表盘内容与下钻

> **任务**
> - 标识：dashboard-insights
> - 状态：已交付

## 背景

用户原话：“仪表盘这些部分能不能丰富一些 提供一些思路”“能打草稿吗”“可以，执行吧，到时候版本号加 0.0.1，提交生产合并 main 以及 GitHub”。用户已确认对话中的可点击草稿，并明确授权实现、补丁版本升级、合入main、GitHub推送与生产发布。执行者Codex，完整模式；实施基线ab6e753，开工main工作区干净，工作分支codex/dashboard-v2.18.1。本任务独立于已完成的mastery-value计划。

## 行为变化

实现今日新增建议分项与已有计划续录入口、可选择日期的练习热力和真实题目清单、科目内薄弱分类、未来七天负荷及可展开的提交时成果摘要。使用真实数据，不携带草稿示例数。每日活动取有效反馈的业务日期、当前在用题与稳定身份，最多展示五道样本；负荷复用既有调度预测，不修改选题或记忆算法。目标版本v2.18.1。

## 影响文件

已用git diff --name-status及git status --short复核。业务变化在omrs/stats.py与assets/app/features/dashboard/，新增details.js和insights-view.js；tests/test_dashboard_stats.py、tests/app/dashboard.test.mjs及tests/e2e/dashboard.py验证数据、下钻、重试与响应式，tests/e2e/history.py适配展开成果的原计数断言。同步AI/api.md、api/queries.md、frontend/dashboard.md、records.md、architecture.md与design-system.md。版本五处与AI/changelog.md同步；AI/routes.md和AI/logs/log.md由门禁生成。本次发布同步AI/environment.md、计划索引和mastery-value/progress.md的现行推送／生产事实，保留旧发布记录原文。

## 已执行验证

实施证据在/tmp/omrs-dashboard-v2181-Hovekf/。活动专项5项通过；全量Node最终665项、组件浏览器38项、UI零违规、对比度58组、文档184份0问题0提醒均通过。后端全量1321项首轮1320项通过、1项因开发python3缺segno报错；使用现有生产解释器单独复跑该扫码用例1项通过，没有更改该断言或安装生产依赖。最终按生产解释器复验活动、范围、顽固题与历史修正19项通过。

仪表盘浏览器首轮28/29通过，失败为旧测试仍断言组成纯文字；按新分项按钮的kind、名称与真实数量更新断言后，扩展轮36/38通过，暴露建议失败重试短暂生成两个抽屉。修复为原抽屉内重试，最终完整40/40通过，重复复验仍40/40；没有放宽字号、触控、溢出或计数约束。包括日期题目真开弹窗、分类键盘筛选、API失败重试、已有计划续录、未来预测及展开态保留。

运行python3 tests/visual/run.py --ref ab6e753 --pages dashboard,questions,schedule,history：16场景、10项差异、脚本错误0。仪表盘浅深桌面/手机四张为本任务组成、日期交互、分类、负荷与成果布局的预期变化，差异约18.706%–42.505%；题库、调度桌面浅深四张仅侧栏2.18.0→2.18.1数字（bbox 62,871–68,880）；历史桌面浅深两张为同一版本数字加隔离启动记录的服务器时间，差异0.005%/0.004%。其余6张一致。截图、差分及audit.json均随报告保留，手机浅深已实际查看。

git diff --check通过。文档门禁因接口引用变化要求重新生成AI/routes.md，已执行--write-routes；架构文档将同一共享数据说明压缩并合入仪表盘生命周期，保持40KB以内，最终无提醒。

69c889c已快进合入main并推送GitHub，初始归档omrs-69c889c的UI、对比度、文档、Node665、后端36、组件38、仪表盘40、题库113及调度检查通过。历史联动28/29通过，唯一失败仍寻找旧版ui-tag；新版实际把提交时统计置于可展开成果中，因此将该断言改为先真实展开、再逐字核对原先的6对3错与1条撤销，没有修改业务实现或放宽原计数。首次归档与失败日志保留于/root/workspace/apps/releases/OMRS-dashboard-v2181-yVN90y/；该候选未部署，后续提交适配后重新精确归档。

历史联动适配后实跑29/29通过，题库与调度归档计数分别为113/113、55/55。此轮只改历史测试、架构说明与本进行中日志，产品源码保持69c889c逐字节不变；新归档将对未变检查复用已执行证据，并明确标记来源，重新执行文档、历史及此前未跑的复盘门禁。

48a0c79已推送GitHub并归档到/root/workspace/apps/releases/omrs-48a0c79。11组门禁按有效证据全部通过：UI0违规、对比度58、Node665、后端36、组件38、仪表盘40、题库113、调度55共8组复用初始候选的实际执行记录，Git差异仅3个测试／文档文件且两份1820源码归档逐字节核对，reuse_proof和reused_from明确记录来源；文档184份、历史29项和复盘34项在最终归档实跑通过，未将复用记成再次执行。

13:57:19（上海时间）停服保全并核验1655文件与9个非空SQLite库，源码切换及首轮核验7.74秒。当前主站v2.18.1、真实cwd为omrs-48a0c79；389道在用题保持，57张原业务表的全部业务列与1471个受保护正文／附件／配置文件相同，Ledger链头不变，7组同日推荐完全一致。10个存储快照中有1个空SQLite占位，业务表计数排除占位后为57（初始私有输出误计58，count-correction.json明确纠正）；未发生数据迁移或备份回灌。

最终再次核验1820源码文件、8项版本化资源字节与immutable／ETag304；运行产生的Python缓存独立识别，不混作源码。原业务列、正文与配置在浏览器检查后仍一致。主站、作业帮与框选active/running，邻居PID与模型／其他控制配置保持，主站错误级日志0。11项生产Nginx检查通过，公网HTTPS首页200，匿名业务API、MCP及受保护资源401。

生产已登录主页首轮尝试超时，诊断确认实际重定向到PIN入口，脚本错误0、没有写请求，不算主页验收通过。保留production_browser.app-attempt.py、production-browser.app-attempt.log与browser-diagnose.json；随后仅对本机／生产Nginx的PIN入口执行浅深×桌面／手机8场景32项真实浏览器检查，全部通过，写请求0。完整主页40项与相关跳转在候选归档的临时Vault验证，未在生产猜测PIN、伪造会话或创建学习数据。

发布与最终核验的全部私有证据在/root/workspace/apps/releases/OMRS-dashboard-v2181-yVN90y/：result.json、gates.json、release-state.json（含reuse_proof）、backup.json、final-audit.json与production-browser.json；initial-candidate/保留首次失败归档、所有已执行门禁及原日志。实现提交69c889c、历史联动适配48a0c79均已合入main并推送GitHub；收尾文档随当前提交同步。

## 未执行验证

实体iOS/Android与真实打印出纸未验证；本次没有修改打印、模型或付费服务，不运行真实模型材料。完整后端1321项未用生产解释器整轮重跑，已对唯一依赖失败项及受影响19／36项复验。未持有生产PIN会话，因此生产已登录仪表盘未实际交互，明确以精确归档的隔离验收与生产源码／资源／只读数据核验为证据。无遗留实现或发布阻断；下一步为正常登录刷新查看与生产观察。
