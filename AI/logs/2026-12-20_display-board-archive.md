# 2026-12-20 展示板源码归档

> **任务**
> - 标识：display-board-archive
> - 状态：已交付

## 背景

用户要求「直接在代码上归档」「扔到一个地方,反正新版本没有这个功能了」。Codex 完整模式，功能基线 c625afb，过程中其他维护任务已提交部署记录 bfa39cd。采用独立源码目录归档，原 Vault 数据保留。

## 行为变化

展示板专用实现和测试集中至 archive/display-board。新版去掉展示板页面、各页添加入口、快捷键、专用 HTTP 接口、MCP 工具及权限。普通题库、调度、反馈和 PDF/HTML 导出继续使用现有共用代码。旧路由回到仪表盘，旧导出格式返回业务错误。旧 Key 的展示板权限读取时忽略，其余授权保持可用。旧展示板审批启动先核对已有原生回执，无执行证据的活动审批取消；联合录入跳过尚未执行的展示板整理，已执行步骤可通过旧回执核对。存量文件随全库备份保留。

## 影响文件

- archive/display-board：专用模块、模板、测试及旧设计文档，按旧相对路径保存；README 记录功能基线和恢复边界。
- omrs：拆除专用 HTTP 与 MCP 注册，保留共用导出函数、审核查询以及历史兼容逻辑。
- assets/app、omrs_dashboard.html：移除主页面、样式及跨页入口，历史记录保留已有结果。
- tests：归档专用测试，调整混合回归、夹具、视觉对比页面和门禁发现范围，新增旧授权与联合录题兼容断言。pytest.ini 将默认发现限制在 tests/。
- README.md、AI 模块文档与生成路由表：同步当前行为和归档位置；历史 changelog 中被移动的代码路径指向归档副本。

## 已执行验证

全部实例使用临时 Vault 和随机端口。第一轮检查发现批量移除入口时误删页面登记或测试点击步骤，已修正再跑。Python 全量首轮 1146 项、1 项旧工具计数断言失败；调整计数后 MCP 等相关测试 110 项通过，旧授权和联合录题专项 16 项通过。最终 unittest discover 1153 项全部通过。

- node --test tests/app/*.test.mjs：506 通过。浏览器组件 38 通过。
- check_ui.py：五项计数全零。check_contrast.py：74 组通过。
- shell_router：51 通过；questions：112 通过；question_workflow：13/13；instant_workspace：79 通过；data：65 通过；ai_review_batch：22 通过。
- smoke_a4_print：11 通过；schedule_export：41 通过；math_delimiters：22/22；audit_identity：23/23；question_svg：19/19。
- 视觉门禁以 c625afb 为基线，比较 dashboard、questions、instant、create、data、history、feedback、settings 两主题两视口，共 32 张对照。无脚本错误。题库浅深桌面各 0.037%、浅深手机各 0.014% 的差异来自导航与展示板操作入口移除；其余 28 张无阈值以上差异。证据 /tmp/omrs-board-visual-verified/report.html。
- pytest 默认发现 1160 项，归档目录不参与。git diff --check 通过。

## 未执行验证

全部生产操作、部署和真实出纸不在本次授权范围内。未跑与展示板无直接关系的全部浏览器场景及历史版本升级总门禁。
