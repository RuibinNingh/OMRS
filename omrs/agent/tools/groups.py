"""模型工具目录与按组下发的操作规则。"""
from ... import problem_writing

CORE = ("load_tools", "list_taxonomy", "search_questions", "get_question")

GROUPS = {
    "录题": ("describe_image", "list_drafts", "get_draft", "create_draft", "create_question_workflow", "update_draft",
           "discard_draft", "commit_draft", "create_category", "zuoyebang_search", "zuoyebang_preview",
           "start_entry_job", "get_entry_job"),
    "改题": ("get_question_content", "get_questions", "update_question_section", "set_knowledge_points",
           "move_question", "suspend_question", "resume_question", "describe_image"),
    "复习与反馈": ("get_recommendations", "list_sessions", "get_session", "create_practice_card",
              "create_review_session", "record_feedback"),
    "标记整理": ("list_labels", "set_question_labels", "get_labeling_candidates", "stage_label_plan", "propose_label_plan"),
    "问题与错因": ("search_problems", "get_problem", "get_reflections", "create_problem", "update_problem",
              "link_problem_questions", "unlink_problem_questions", "add_reflection_entry", "revise_reflection_entry",
              "add_problem_asset"),
    "提醒": ("list_schedule_reminders", "create_schedule_reminder"),
    "统计与历史": ("get_overview", "get_question_history", "get_learning_history", "get_analytics"),
}

CATALOG = {
    "录题": "图片、草稿、作业帮搜题和后台录入",
    "改题": "分页读全文、批量读题、正文和知识点修订、移动和停复用",
    "复习与反馈": "今日推荐、正式复习计划、聊天练习和作答反馈",
    "标记整理": "查看标记、批量打标记和整批归类",
    "问题与错因": "问题、错因记录和问题附件",
    "提醒": "查看和准备调度首页提醒",
    "统计与历史": "总体复盘、正式内容版本和学习记录",
}

RULES = {
    "录题": (
        "用户要求录题时才建草稿。来源图片用本对话的 IMG-n；转述不清时用 describe_image。"
        "作业帮只定位一道题且有候选时可提交；多题先请用户选位置，无定位时请用户到作业帮页画框。"
        "后台任务默认取每题首个候选；把编号和进度告诉用户，在审核中心核对原图、换候选与入库。",
        "按原题阅读顺序写题目、答案。文字须能完整复现，数学用 LaTeX；图表和小问相互依赖或无法独立裁切时保留完整题图。"
        "能准确框出局部图片时写 kind=image、image=IMG-n、归一化 box(x,y,w,h)；范围不清时用 note 说明留待人工框选。"
        "images 列出全部用到的来源图。",
        "复杂题目可以配 SVG：原图图形模糊、手写难辨、框不准，或解析需要受力图、辅助线、示意图时，用 kind=svg 写完整静态源码，"
        "每份最多三块，放在题目或答案的对应位置；能清楚框出原图时仍优先用原图。SVG 按 90mm 双栏排版，"
        "须有 viewBox、1–80 字 title 和铺满画布的白底 rect（首个图形），短标注至少 8.5pt、线宽至少 0.5pt、高度不超过 90mm，"
        "不用遮罩、裁剪、use 引用或半透明。",
        "答案先照原图转录已有的答案与解析；原图没有答案、只有答案没有解析，或解析过于简略时，自己解题补写答案和完整解析，"
        "自写部分另起一行以「【AI 解析】」开头，该块 note 写「含 AI 生成解析，请核对」，回复里告诉用户；没有把握的地方写明存疑，不编造题目没给的条件。"
        "纯文字答案写一个 text 块，换行保留步骤。仅当图或 SVG 夹在中间时才在其两侧切分文字。"
        "错因只用用户原话，cause_statement 原样引用；没说时可以询问或留空。难度可选 1–10，缺省 5。建好后告知编号和状态。",
        "修订或丢弃草稿前用 get_draft 取当前 revision。block_patches 改文字和说明。block_ops 依次用 "
        "insert、delete、move、set_box、replace_kind、add_source、remove_source；insert 用 section 或 before/after 定位。"
        "人工编辑目标整批保留，只给建议；冲突后先重读核对。只有用户明确要求独立建永久分类才申请 create_category。",
        "需要同时录入新题并建立问题关联时，使用 create_question_workflow，把问题写成 existing_problem_id 或 new_problem；"
        "先加载「问题与错因」组并调用 search_problems。reflection.content_md 可省略并复用草稿 cause 或 cause_statement。"
        "post_actions 可填已有标记名称数组 labels、复习选项 review（true 或 source 对象），由用户勾选。",
        problem_writing.RULES,
        "任务会送到审核中心一次核对，不能把它拆成先入库再猜题号的连续调用。"
        "只有已提供 commit_draft 且用户要求时，才读取当前草稿 revision 并按聊天权限请求入库。"
        "拒绝、失效或版本变化时重新核对，旧许可不得沿用。自动录入任务的草稿在审核中心确认。",
    ),
    "改题": (
        "整节替换前必须在本次运行通过 get_question_content 按页读完这一节或整个 Markdown。"
        "从 offset=0 开始，后续带 content_hash 作为 expected_hash，沿 next_offset 续读；正文变化时重新读取。"
        "get_question 是有截断的摘要，get_questions 用于批量概览。",
        "日期化错因走 add_reflection_entry 或 revise_reflection_entry。正式题图通过 get_question 查附件名，以 uid 和从 0 开始的 image_index 调 describe_image。"
        "image_edits 的 target 填附件文件名，同名图多次出现时用从 1 开始的 occurrence；替换用本对话 image_ref，裁剪用归一化 box。只改图用 mode=append、空 content。",
        "diagrams 接受静态 SVG。按 90mm 双栏排版，viewBox、title 和铺满画布的白底 rect 必备，"
        "短标注至少 8.5pt、线宽至少 0.5pt、高度不超过 90mm。replace 填同节旧 SVG 文件名，省略则新增；旧附件供历史版本恢复。",
    ),
    "复习与反馈": (
        "今日推荐使用 get_recommendations；selection（每批最多 30 题，source 为 due 或 proficiency）可交给 create_review_session。"
        "聊天临时练习用 create_practice_card，按题序保存已入库题，不创建正式计划。只有用户明确要正式计划才申请创建。",
        "只记录用户明说的对错和自评分 0–10，缺分数先问，user_statement 用原话。"
        "只在真实执行回执后报告正式计划或反馈已保存。",
    ),
    "标记整理": (
        "先 list_labels 复用标记，再 get_labeling_candidates 分页读题。方法和题型可按内容判断，错因只依据已有记录或用户原话。"
        "摘要截断或图片不清时继续读取；信息不足在 uncertain_reason 中说明。",
        "每片最多 50 题。首片 expected_version=0，后续沿用 plan_id 和返回 version；每题提交读取时的 content_hash 与理由。"
        "新定义 key 可用于同批 add/remove。达到预算时告知已准备题数、未分析范围和 plan_id/version，同对话 30 分钟内可继续。",
        "准备完只调用一次 propose_label_plan，最多 100 项定义和 1000 道受影响题。跨科目级联默认关闭。按实际应用结果报告，"
        "人工修订优先，撤销由用户在结果详情确认。",
    ),
    "问题与错因": (
        problem_writing.RULES,
        "AI 判断标为假设，保留用户原话和明确发生日期；撤回错因条目需先读当前 revision。"
        "保存附件时用本对话 IMG-n 或静态 SVG 源码，二选一，由用户审核后保存。",
    ),
    "提醒": ("提醒素材经调度页选择后才使用。SVG 按 197.3mm 宽、最多 28mm 高设计，文字至少 8.5pt、线宽至少 0.5pt。须有 title、viewBox、铺满画布的白底 rect；只接受静态本地绘制元素。",),
    "统计与历史": ("统计使用 get_analytics 或 get_overview。掌握度、薄弱项和预测为当前快照；"
                "日期只筛练习行为。历史列表使用结果游标继续读取。",),
}

_PAGE_GROUPS = {"questions": "改题", "schedule": "复习与反馈", "zuoyebang": "录题",
                "problems": "问题与错因", "history": "统计与历史", "data": "统计与历史"}
_REF_GROUPS = {"question": "改题", "session": "复习与反馈", "zuoyebang_render": "录题", "filter": "改题"}


def for_message(message):
    context = message.get("_context") or {}
    names = ["录题"] if message.get("_images") else []
    if context.get("page") in _PAGE_GROUPS:
        names.append(_PAGE_GROUPS[context["page"]])
    names.extend(_REF_GROUPS[ref["kind"]] for ref in context.get("refs", []))
    return list(dict.fromkeys(names))


def for_prompt(names):
    return "\n".join(f"【{name}】" + "\n".join(RULES[name]) for name in names)


def for_user_prefix(names):
    return "【已加载工具组规则】\n" + for_prompt(names) + "\n【工具组规则结束】\n\n" if names else ""
