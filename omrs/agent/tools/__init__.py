"""OMRS 工具注册表。权限级别见 omrs/agent/policy.py；不注册的能力模型无从调用。"""
from . import problems, drafts, read, taxonomy, write, labeling, reminders, entry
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

    def get(self, name):
        return self._tools.get(name)

    def schemas(self):
        return [t.openai_schema() for t in self._tools.values()]

    def names(self):
        return list(self._tools)

    def levels(self):
        return {t.name: t.level for t in self._tools.values()}


def build_registry(settings=None):
    specs = problems.SPECS + read.SPECS + drafts.SPECS + taxonomy.SPECS + write.SPECS + practice.SPECS + labeling.SPECS + reminders.SPECS + entry.SPECS
    if (settings or {}).get("draft_mode") != "confirm":
        specs = [spec for spec in specs if spec[0] != "commit_draft"]
    tools = [ToolDef(*spec) for spec in specs]
    return Registry(tools)
