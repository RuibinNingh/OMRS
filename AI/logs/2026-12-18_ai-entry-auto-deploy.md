# 2026-12-18 自动录入与助手工具 v3.1.0 生产部署

> **任务**
> - 标识：ai-entry-auto-deploy
> - 状态：进行中

## 背景
用户原话：「快速部署生产」。所属计划 `AI/plans/ai-entry-auto/`，执行者 Codex，完整模式。生产原运行 v3.0.0 / `c09c86f`；功能候选为 v3.1.0 / `3ae5ff8`，Vault `/root/workspace/apps/OMRS`。生产切换与重启由本轮用户明确授权；不包含 GitHub 推送。

## 行为变化
部署后作业帮可把已选题目生成为待审核草稿，审核中心可换候选；AI 助手提供按需加载的作业帮检索、预览和录入任务工具。正式题目仍由用户在审核中心确认写入。

## 影响文件
- M `tests/app/create-zyb.test.mjs`：将候选说明断言同步到现有文案；部署候选的 Node 测试发现旧断言不匹配。
- M `AI/frontend/architecture.md`：登记该测试覆盖候选提示文案。
- M `AI/plans/ai-entry-auto/progress.md`、本日志及 `AI/logs/log.md`：记录部署进度与证据。
- M `AI/logs/2026-12-18_ai-entry-auto-e.md`：仅追加勘误，说明上一轮 Node 通过记录中的一项旧断言未通过。
- 生产外部变更待执行：只切换主站 `/etc/systemd/system/omrs.service.d/10-release.conf` 指向 v3.1.0；保留 Vault、网关 unit 与配置。

## 已执行验证
- 切换前状态：主站 active/running、`NRestarts=0`，真实 cwd 为 `omrs-c09c86f`，`/api/status` 返回 v3.0.0、419 题。SSD 挂载、UUID、设备及可用空间检查通过。
- 只读任务预检：助手运行 129 条全为 done；草稿任务 7 条全为 done，草稿提交阶段 183 条全为 done；审核库无 running、pending_confirmation、approved 或 applying 操作；runtime 调用记录保留 20 条 `pending_confirmation`，不是进行中写入。恢复 journal 和题目写入意图不存在。旧版本尚无 `entry_jobs` 表，启动迁移后另验。
- 首个精确候选 `3ae5ff8`：Python 单测 1207 项通过；自动录入真实 Chromium 24/24；UI 纪律零违规；对比度 58 组通过。Node 635 项中 634 通过、1 失败，失败为 `create-zyb.test.mjs` 仍期待旧提示「审核中心也可以再换」，而当前页面显示「录入采用首个结果，可在审核中心更换。」。已修正断言；修正后工作区 `node --test tests/app/*.test.mjs` 为 635/635。首次候选包及门禁记录位于 SSD 临时候选证据目录，重打候选后记录最终路径。

## 未执行验证
- v3.1.0 最终精确提交候选的门禁重跑、停服快照、生产切换及上线后 API／鉴权／数据库核对尚未执行，正在进行中。
- 未执行真实模型调用、真实作业帮搜题或正式题目写入；不推送 GitHub。

## 合入
无（完整模式）。
