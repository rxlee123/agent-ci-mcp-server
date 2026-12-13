"""Check every documented value in the context of a complete tool call."""

import pytest

from agent_ci_mcp.schema import validate
from agent_ci_mcp.server import call_tool, list_tools


def check_node(schema, value):
    assert schema["description"].strip()
    assert schema["examples"] == [value]
    assert not validate(value, schema)
    for key, child in schema.get("properties", {}).items():
        check_node(child, value[key])
    if "items" in schema:
        check_node(schema["items"], value[0])
    extra = schema.get("additionalProperties")
    if isinstance(extra, dict):
        check_node(extra, next(iter(value.values())))


@pytest.mark.parametrize("tool", list_tools(), ids=lambda tool: tool["name"])
def test_documented_arguments(tool):
    schema = tool["inputSchema"]
    args = schema["examples"][0]
    for key, child in schema["properties"].items():
        check_node(child, args[key])
    result = call_tool(tool["name"], args)
    assert not result["isError"]
    report = result["structuredContent"]
    if tool["name"] == "audit_llm_cost":
        assert report["total_cost_usd"] == 0.0022
        assert report["unpriced_models"] == []
        assert "status" not in report
    else:
        assert report["status"] == "pass"
