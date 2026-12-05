# 2026-12-05 侧栏分组与 v2.18.2 发布

> **任务**
> - 标识：sidebar-groups
> - 状态：进行中

## 背景

用户原话：“OMRS左侧栏感觉有点杂 有啥UI设计方案吗 可以打草稿”；确认推荐的分组导航后授权：“可以,执行修改 版本号+0.0.1 合并main上传GitHub部署生产”。执行者Codex，完整模式；独立任务，基线5705661，当前已在main。开工存在归档存储任务的8个已改或未跟踪文件，逐字节保全并保留，不纳入本次提交。私有发布证据位于/mnt/storage/archives/omrs/releases/OMRS-sidebar-v2182-95e3e3d6dad8。

## 行为变化

侧栏按学习、题目与整理、助手与录入、回顾分组；品牌与底部设置固定，矮窗仅导航滚动。桌面集中使用顶栏录入入口，手机抽屉保留入口以覆盖助手隐藏顶栏场景。折叠后隐藏组名、保留图标提示，待审角标与助手启用控制沿用。版本升级v2.18.2。

## 影响文件

已用git diff --name-status复核：omrs_dashboard.html、assets/app/styles/shell.css及shell.js实现导航；tests/e2e/shell_router.py覆盖真实布局与滚轮；omrs/version.py、README.md、AI/README.md与changelog.md同步版本，shell、design-system及architecture文档同步现行契约；日志索引由脚本生成。

## 已执行验证

开工git status、当前分支、最近提交与GitHub main读取完成，远端与本地基线5705661一致。读取有效systemd配置确认生产v2.18.1归档为omrs-48a0c79。SSD挂载身份与余量检查通过，发布证据目录经artifact_storage工具创建。尚未切换生产。

工作区实跑：node --test tests/app/*.test.mjs共665项通过；check_ui零违规，check_contrast通过58项；资产缓存与打包单测17项通过。shell_router首轮52通过／4失败，四项均因真实滚轮尚未到末尾就读取位置；只修正验收等待完整滚动与亚像素位移容差后，双主题1440／1024／390／320px及原主路径56／56通过，没有改业务断言或隐藏失败。文档门禁185份、0问题0提醒，git diff --check通过。

前后对比实跑python3 tests/visual/run.py --ref 5705661 --pages dashboard,questions：浅深主题、1440／390px共8场景，页面脚本错误0。桌面题库浅／深差异0.797%／0.782%，主页0.562%／0.551%，均来自分组顺序、组名、桌面去除重复录入、活动项去左线与版本；四项手机截图一致，因为抽屉关闭。抽屉展开、滚轮及录入另由56项外壳回归验证。报告位于私有证据visual/report.html，已目视检查深色桌面题库截图。

组件浏览器38项、全页面挂载集成6项均通过。

## 未执行验证

精确归档验证、GitHub推送、生产停服备份及切换尚待执行。实体iOS/Android和真实打印未验证，本次不改变打印或模型。
