"""文档元数据不能改变现有工具参数的接受范围。"""
import tempfile
import unittest
from unittest.mock import patch

try:
    from omrs.mcp.server import build_server
except ImportError:
    build_server = None


def validation_schema(value):
    """去掉说明、示例及无校验作用的空字段声明，比较实际约束。"""
    if isinstance(value, list):
        return [validation_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    clean = {key: validation_schema(item) for key, item in value.items()
             if key not in ('description', 'examples')}
    if 'properties' in clean:
        clean['properties'] = {key: item for key, item in clean['properties'].items() if item}
        if not clean['properties']:
            clean.pop('properties')
    return clean


@unittest.skipIf(build_server is None, '缺少可选 MCP 依赖')
class MCPToolDocsTests(unittest.TestCase):
    def test_problem_guidance_is_shared_by_assistant_and_mcp(self):
        from omrs import problem_writing
        from omrs.agent.tools import build_registry, groups
        from omrs.mcp import tool_docs
        with tempfile.TemporaryDirectory() as vault:
            tools = {t.name: t for t in build_server(vault)._tool_manager.list_tools()}
        registry = build_registry()
        self.assertIn(problem_writing.RULES, tool_docs.SERVER_INSTRUCTIONS)
        for group in ('问题与错因', '录题'):
            self.assertIn(problem_writing.RULES, groups.for_prompt([group]))
        for name in ('create_problem', 'update_problem', 'create_question_workflow'):
            self.assertIn(problem_writing.RULES, tools[name].description)
            for schema in (tools[name].parameters, registry.get(name).schema):
                props = schema['properties']
                if name == 'create_question_workflow':
                    self.assertIn('最多 16 字', props['problem']['description'])
                    self.assertIn('最多 120 字', props['problem']['description'])
                else:
                    self.assertIn('最多 16 字', props['title']['description'])
                    self.assertIn('最多 120 字', props['description_md']['description'])
        self.assertNotIn('manage_problem_links', tools)
        self.assertIsNone(registry.get('manage_problem_links'))

    def test_descriptions_preserve_validation_contracts(self):
        with tempfile.TemporaryDirectory(prefix='omrs-mcp-tool-docs-') as vault:
            with patch('omrs.mcp.server.apply_parameter_docs'):
                original = {t.name: validation_schema(t.parameters)
                            for t in build_server(vault)._tool_manager.list_tools()}
            documented = {t.name: validation_schema(t.parameters)
                          for t in build_server(vault)._tool_manager.list_tools()}
        self.assertEqual(documented, original)
