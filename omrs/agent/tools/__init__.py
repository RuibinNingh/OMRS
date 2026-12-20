"""OMRS 工具注册表。权限级别见 omrs/agent/policy.py；不注册的能力模型无从调用。"""
from . import problems, drafts, read, taxonomy, write, labeling, reminders, entry, groups, queries, workflow
from .. import practice


class ToolDef:
    def __init__(self, name, level, description, schema, run, preview=None, result_cap=None, model_result=None, waits_for_job=False):
        self.name, self.level, self.description, self.schema = name, level, description, schema
        self.run, self.preview, self.result_cap = run, preview, result_cap
        self.model_result = model_result
        self.waits_for_job = waits_for_job

    def openai_schema(self):
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.schema}}


class Registry:
    def __init__(self, tools):
        self._tools = {t.name: t for t in tools}
        self.active_groups = None

    def scope(self, names):
        self.active_groups = list(dict.fromkeys(name for name in names if name in groups.GROUPS))

    def describe_groups(self, names):
        return [{"group": name, "rules": groups.RULES[name],
                 "tools": [{"name": tool, "description": self._tools[tool].description}
                           for tool in groups.GROUPS[name] if tool in self._tools]}
                for name in names]

    def get(self, name):
        return self._tools.get(name)

    def schemas(self):
        if self.active_groups is None:
            return [t.openai_schema() for t in self._tools.values()]
        names = dict.fromkeys(groups.CORE)
        for group in self.active_groups:
            names.update(dict.fromkeys(groups.GROUPS[group]))
        return [self._tools[name].openai_schema() for name in names if name in self._tools]

    def names(self):
        return list(self._tools)

    def levels(self):
        return {t.name: t.level for t in self._tools.values()}


def load_tools(ctx, args):
    return ctx["load_tool_groups"](args["groups"])


_LOAD = ("load_tools", "prepare", "加载所选工具组。工具和规则从下一轮开始可用。",
         {"type": "object", "required": ["groups"], "additionalProperties": False,
          "properties": {"groups": {"type": "array", "minItems": 1, "maxItems": len(groups.GROUPS),
                                    "items": {"type": "string", "minLength": 1}}}},
         load_tools, None, 18000)


def build_registry(settings=None):
    specs = (problems.SPECS + read.SPECS + drafts.SPECS + taxonomy.SPECS + write.SPECS + practice.SPECS
             + labeling.SPECS + reminders.SPECS + entry.SPECS + queries.SPECS + workflow.SPECS + [_LOAD])
    if (settings or {}).get("draft_mode") != "confirm":
        specs = [spec for spec in specs if spec[0] != "commit_draft"]
    tools = [ToolDef(*spec) for spec in specs]
    return Registry(tools)
