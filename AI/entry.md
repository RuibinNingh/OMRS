# 自动录入任务（entry）

> **速查**
> - 职责：作业帮选题后按固定步骤生成待审核草稿；审核时换候选
> - 入口：`omrs/entry_jobs.py`（任务与执行器）、`omrs/http/entry.py`（`/api/entry/*`）、`omrs/cli.py`（启动恢复）
> - 不变量：只建草稿不写题库；同一搜题位置或同一画框只录一次；任务完成与草稿创建同一事务
> - 必跑测试：`tests/test_entry_jobs.py`、`tests/e2e/entry_jobs.py`
> - 相关：`AI/drafts.md`、`AI/zuoyebang.md`、`AI/frontend/zuoyebang.md`、`AI/frontend/ai-review.md`、`AI/api/extensions.md`、`AI/data/storage.md`

## 1. 流程

用户在作业帮页选中题框后提交 `/api/entry/submit`，每道题生成一个录入项。执行器是每个 Vault 一个后台线程，按创建顺序串行处理，作业帮渲染和模型提取不会并发。模型只作为函数调用（保真提取与科目分类），流程本身不由 Agent 决定。

录入项分三种：

- `candidate`：有候选的题。先按作业帮题框用 `jobs.render_source` 裁出原图截图，再用 `jobs.render` 渲染所选候选（未指定时取该位置的第一个候选），最后 `jobs.extract` 提取题干、答案并识别科目分类。
- `crop`：位置没有候选，或用户在原图上画框。只裁图并提取题干，草稿备注写「待补答案」。
- `switch`：审核时换候选，见第 3 节。

## 2. 草稿内容

草稿 `source_channel=entry`，对话编号为 `entry-<job_id>`，状态直接为 `review`。整图块坐标为 0/0/1/1、`box_origin=original`。

- 提取判定可转文字时生成文字块（成对 LaTeX 定界符转美元公式），否则保留完整渲染图块；答案为空时不生成答案块。
- 来源图依次为原图截图、题目渲染图、答案渲染图，按内容哈希去重。
- 科目或分类识别缺失时填「待定」，知识点最多 8 个；难度沿用默认 5，错因留空。
- `drafts.entry_json` 记录 job_id、item_id、search_id、location、bounds、candidate_index、render_id、crop_render_id 与 crop_sha，供审核中心对照和换候选。

图片写入、草稿创建、`entry_json` 与录入项完成在同一个 drafts.db 事务里提交；失败时回滚并只删除本次新建的图片文件。

## 3. 换候选

`/api/entry/switch` 需带草稿当前 revision，候选必须属于同一位置。后台重新渲染、提取后按题目、答案两节替换：某节有块被人工改过（`draft_manual_edits` 的 `block:<id>`），整节保留原块；否则整节换成新内容。完成后 revision 加 1，录入项结果的 `kept_sections` 列出被保留的节。来源图换成原图截图、新候选渲染图，以及保留的块仍引用的旧图；旧候选其余渲染图解除关联（文件按草稿清理规则处理）。草稿已入库或丢弃时，换候选项失败并说明原因。

## 4. 状态、幂等与恢复

录入项状态为 queued、running、done、failed、dismissed。幂等键为 `search_id:loc:<位置>`，画框题为 `search_id:box:x,y,w,h`（取整像素）；重复提交返回已有项，只有被 dismiss 的项允许再次提交。失败项保留错误原因，可 retry 回到队列，也可 dismiss。

服务启动时 `resume` 把遗留的 running 项放回队列并唤醒执行器；草稿库尚不存在时不建库。每项在 `lifecycle.task` 内执行，整库恢复后旧世代的项不会写入新库。

助手可将用户在对话中明确选择的搜题位置提交给同一执行器，审核仍在审核中心完成。重复提交的批次用 drafts.db 的 `entry_job_reuses` 关联既有录入项；按新批次编号查询也能看到复用项的实时进度。
