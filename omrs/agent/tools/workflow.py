"""助手任务级录题工具。"""
from ... import problem_writing


def _run(_ctx, _args):
    raise ValueError("组合录题通过审核中心执行")


SPECS = [
    ("create_question_workflow", "confirm",
     "联合送审题目草稿和问题关联。",
     {"type": "object", "required": ["subject", "category", "blocks"], "additionalProperties": False,
      "properties": {
          "subject": {"type": "string", "minLength": 1},
          "category": {"type": "string", "minLength": 1},
          "difficulty": {"type": "integer", "minimum": 1, "maximum": 10},
          "knowledge_points": {"type": "array", "maxItems": 8, "items": {"type": "string"}},
          "labels": {"type": "array", "maxItems": 64, "items": {"type": "string"}},
          "images": {"type": "array", "maxItems": 12, "items": {"type": "string", "pattern": "^IMG-[0-9]+$"}},
          "blocks": {"type": "array", "minItems": 1, "maxItems": 20,
                     "items": {"type": "object", "required": ["section", "kind"]}},
          "cause": {"type": "string"}, "cause_statement": {"type": "string"},
          "problem": {"type": "object", "description": (
              f"existing_problem_id 或 new_problem，title {problem_writing.SHORT_TITLE}，"
              f"description_md {problem_writing.SHORT_DESCRIPTION}。")},
          "reflection": {"type": "object", "description": "content_md、occurred_at、recurrence_of。"},
          "problem_asset": {"type": "object", "description": "image（IMG-n）或 svg。"},
          "post_actions": {"type": "object", "description": "labels、review。"},
      }},
     _run)
]
