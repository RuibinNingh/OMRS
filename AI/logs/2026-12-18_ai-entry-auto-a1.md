# 2026-12-18 自动录入：阶段 0 与 A1 录入任务领域层

> **任务**
> - 标识：ai-entry-auto-a1
> - 状态：已交付

## 背景
执行计划 `AI/plans/ai-entry-auto/exec-2026-12-18.md` 的阶段 0 与 A1。用户原话：「你直接做吧」。Claude Code 本机完整模式，基线 ca1cd68。

阶段 0 复核：`jobs.render_source`、`jobs.render`、`jobs.extract`、`jobs.image` 只依赖 Vault 与服务配置快照，不需要页面会话，可由后台线程调用；`extract` 内部已调用 `recognize_question`（只用题目图）填 `classification`；草稿领域 `create_draft(_db=)`、`_mcp_image_entries`、`_mcp_write_images` 可在外层事务内组合；`locking.write_lock` 与 `drafts._LOCK` 均可重入。停止条件均未触发。

与执行说明的实现偏差（目标与契约不变）：
- 未新增 `create_entry_draft`：复用 `create_draft` 并新增 `entry` 渠道，来源信息写入新列 `drafts.entry_json`；对话编号用 `entry-<job_id>`，以便复用来源图 IMG-n 机制。
- 执行器不经 `jobs.start_job` 的页面队列，而是每个 Vault 一个串行后台线程直接调用作业函数；作业帮调用同样串行，且重启恢复由 entry_items 自身承担。

## 行为变化
- 新增 `/api/entry/submit|items|candidates|switch|retry|dismiss`；前端尚未接入（A2、A3）。
- drafts.db 新增 entry_jobs、entry_items 表与 drafts.entry_json 列（增量迁移，不改已有行）。
- `create_draft` 的图片块可带显式 `box`（校验 0–1 与最小尺寸，`box_origin=ai`），整图渠道（mcp、entry）默认 0/0/1/1；助手工具暂未暴露该参数（B 期）。
- 服务启动时恢复 running 录入项；草稿库不存在时不建库。

## 影响文件
- A `omrs/entry_jobs.py`、`omrs/http/entry.py`、`tests/test_entry_jobs.py`、`AI/entry.md`。
- M `omrs/drafts.py`（表、渠道、显式 box、entry_json）、`omrs/http/registry.py`、`omrs/server.py`、`omrs/cli.py`。
- M `AGENTS.md`（映射表）、`AI/README.md`、`AI/api/extensions.md`、`AI/data/storage.md`、`AI/drafts.md`、`AI/routes.md`（脚本生成）、`AI/plans/ai-entry-auto/progress.md`；A 本日志；M `AI/logs/log.md`（脚本生成）。

## 已执行验证
- `tests/test_entry_jobs.py` 9 项：单题（原图截图 + 渲染图来源、文字/图片块）、多题默认首个候选与幂等、画框与无候选位置、越界框、失败重试、dismiss 后可重提、重启恢复、换候选保留人工改过的节、HTTP 路由与 409/404。
- 首轮全量发现启动恢复会提前建出 drafts.db（`test_ai_review_http`、`test_mcp_protocol` 各 1 项），已修正。
- 项目虚拟环境全量 unittest：1192 通过（基线 1183 + 9）。
- `python3 tests/check_docs.py --write-routes`；`python3 tests/check_docs.py --diff HEAD`，退出码 0。

## 未执行验证
- 未改前端，未跑 node、浏览器与视觉门禁（A2、A3 跑）。
- 未用替身网关做端到端（A2 的 `tests/e2e/entry_jobs.py` 覆盖）。
