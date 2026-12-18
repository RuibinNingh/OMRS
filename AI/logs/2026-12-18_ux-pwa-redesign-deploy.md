# 2026-12-18 UI 便捷性重设计与 PWA v2.20.0 生产部署

> **任务**
> - 标识：ux-pwa-redesign-deploy
> - 状态：进行中

## 背景

用户要求：「上线生产我看看」。所属计划 `AI/plans/ux-pwa-redesign/`，部署 P1–P4 的 v2.20.0。执行者 Codex，完整模式；生产发布与重启已由用户明确授权。生产开工版本 v2.19.0，源码归档 `omrs-fb29adb`，真实 Vault `/root/workspace/apps/OMRS`，主站端口 8471。代码基线 `abb2157`；P2 已先提交 `ff9f46d`，其余阶段提交与发布提交在本日志完成后补记。

## 行为变化

上线后主站提供长期登录与设备管理、二次验证、PWA 安装和分享接收、作业帮原生搜题体验、AI 侧栏与页面上下文、两级导航和手机底部主路径。作业帮 AI 识别仍在点击「加入错题本」后启动，并须人工确认。

## 影响文件

- v2.20.0 功能提交：作业帮体验、PWA 与长期登录、AI 侧栏与导航/手机体验，详见后续提交哈希。
- `AI/environment.md`、`AI/plans/ux-pwa-redesign/progress.md`、`AI/plans/README.md`、本日志和生成的 `AI/logs/log.md`：记录生产版本、发布事实、计划状态与验收。
- 生产配置只切换主站发布归档；真实 Vault、端口、Nginx、作业帮网关和框选服务按预检结果处理，不更改模型与业务数据。

## 已执行验证

- `git status --short`、`git diff --check`、`python3 tests/check_docs.py --diff HEAD`：开工核对完成；文档检查 191 份、0 处问题，README 有一条既有体积提醒。
- `python3 deploy/artifact_storage.py check`：SSD 挂载、UUID、设备与可用空间检查通过。
- 生产发布前、切换中与上线后的实测结果待补。

## 未执行验证

- 生产切换、停服数据快照、真实主站/邻接服务健康与公网只读验收尚未执行。
- Android 实体设备验收不在本轮生产切换中执行，需用户部署后体验并反馈。
