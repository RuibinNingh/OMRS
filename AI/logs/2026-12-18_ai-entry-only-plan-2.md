# 2026-12-18 录入收敛计划：补充生产图片清理

> **任务**
> - 标识：ai-entry-only-plan-2
> - 状态：已交付

## 背景
承接同日 `ai-entry-only-plan` 规划。用户原话：「可以,维护好计划」「顺便一提,你可以用sudo提权」「然后生产记得帮我清理点没用的图片」。Claude Code 本机完整模式，基线 28d9b0e；只做只读盘点与计划维护，不执行任何生产删除。

## 行为变化
无。只更新计划文档。

## 影响文件
- M `AI/plans/ai-entry-only/plan.md`：原话 U8、分期 H4、默认决策 6、验收补充。
- M `AI/plans/ai-entry-only/exec-2026-12-18.md`：生产盘点实测、sudo 使用约定、H4 规则与验收。
- M `AI/plans/ai-entry-only/progress.md`：H4 状态、计划变更登记、盘点摘要。
- M `AI/plans/README.md`：计划行补充说明。
- A 本日志。

## 已执行验证
- 用 sudo 只读统计生产 Vault：`du` 分目录大小与图片数量；只读 URI 打开 `drafts.db` 统计草稿状态、训练任务与图片引用；比对 `附件/` 文件名与全部题目 Markdown，得到 20 个未引用文件（1.3MB）。数据已写入执行说明 §2。
- `python3 tests/check_docs.py --diff HEAD`，结果见交付回复。

## 未执行验证
- 未核对 `附件/` 未引用文件是否被 Ledger 内容历史引用，列为 H4 步骤。
- 未确认助手历史缺图时的页面兜底，列为 C2 要求。
- 未删除任何生产数据；H3、H4 待用户授权。
