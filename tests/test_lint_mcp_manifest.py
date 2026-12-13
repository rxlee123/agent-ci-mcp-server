import pytest

from agent_ci_mcp.server import list_tools
from agent_ci_mcp.tools import ToolInputError, lint_mcp_manifest


def tool(name="t", props=None, required=None, desc="Does a thing"):
    schema = {"type": "object", "properties": props if props is not None else {"q": {"type": "string", "description": "Q"}}}
    if required is not None:
        schema["required"] = required
    t = {"name": name, "inputSchema": schema}
    if desc is not None:
        t["description"] = desc
    return t


def test_example_detects_errors_and_drift(example):
    r = lint_mcp_manifest(example("lint_mcp_manifest"))
    assert r["status"] == "fail"
    assert "tool 'get_doc' was removed" in r["breaking_changes"]
    assert "tool 'search_docs': new required property 'tenant'" in r["breaking_changes"]
    assert any("type changed" in b for b in r["breaking_changes"])
    assert any("'style' is not defined" in e for e in r["errors"])


def test_own_manifest_is_clean():
    r = lint_mcp_manifest({"manifest": {"tools": list_tools()}, "fail_on_warnings": True})
    assert r["status"] == "pass", r
    assert r["tool_count"] == 4


def test_bare_array_accepted():
    assert lint_mcp_manifest({"manifest": [tool()]})["status"] == "pass"


def test_object_without_tools_rejected():
    with pytest.raises(ToolInputError):
        lint_mcp_manifest({"manifest": {"nope": []}})


@pytest.mark.parametrize("name", ["has space", "", "x" * 129, "bad/slash"])
def test_invalid_names(name):
    assert lint_mcp_manifest({"manifest": [tool(name=name)]})["errors"]


def test_duplicate_names():
    r = lint_mcp_manifest({"manifest": [tool(), tool()]})
    assert any("duplicate" in e for e in r["errors"])


def test_non_object_tool():
    assert lint_mcp_manifest({"manifest": ["x"]})["errors"] == ["tools[0]: tool must be an object"]


def test_missing_input_schema():
    r = lint_mcp_manifest({"manifest": [{"name": "t", "description": "d"}]})
    assert r["errors"] == ["tool 't': missing inputSchema"]


def test_schema_type_must_be_object():
    r = lint_mcp_manifest({"manifest": [{"name": "t", "description": "d", "inputSchema": {"type": "array"}}]})
    assert any("must be 'object'" in e for e in r["errors"])


def test_invalid_property_type():
    r = lint_mcp_manifest({"manifest": [tool(props={"q": {"type": "str", "description": "x"}})]})
    assert any("invalid type" in e for e in r["errors"])


def test_untyped_property_warns():
    r = lint_mcp_manifest({"manifest": [tool(props={"q": {"description": "x"}})]})
    assert r["status"] == "pass" and any("no type" in w for w in r["warnings"])


def test_enum_without_type_ok():
    r = lint_mcp_manifest({"manifest": [tool(props={"q": {"enum": ["a"], "description": "x"}})]})
    assert r["warnings"] == []


def test_missing_description_warns_and_fail_on_warnings():
    m = [tool(desc=None)]
    assert lint_mcp_manifest({"manifest": m})["status"] == "pass"
    assert lint_mcp_manifest({"manifest": m, "fail_on_warnings": True})["status"] == "fail"


def test_duplicate_required():
    r = lint_mcp_manifest({"manifest": [tool(required=["q", "q"])]})
    assert any("duplicates" in e for e in r["errors"])


def test_property_removed_is_breaking():
    r = lint_mcp_manifest({"baseline": [tool()], "manifest": [tool(props={})]})
    assert r["breaking_changes"] == ["tool 't': property 'q' was removed"]


def test_optional_property_added_is_additive():
    props = {"q": {"type": "string", "description": "Q"}, "n": {"type": "integer", "description": "N"}}
    r = lint_mcp_manifest({"baseline": [tool()], "manifest": [tool(props=props)]})
    assert r["status"] == "pass" and r["additive_changes"] == ["tool 't': optional property 'n' was added"]


def test_became_required_is_breaking():
    r = lint_mcp_manifest({"baseline": [tool()], "manifest": [tool(required=["q"])]})
    assert r["breaking_changes"] == ["tool 't': property 'q' became required"]


def test_enum_narrowing_is_breaking():
    b = tool(props={"q": {"type": "string", "enum": ["a", "b"], "description": "Q"}})
    c = tool(props={"q": {"type": "string", "enum": ["a"], "description": "Q"}})
    r = lint_mcp_manifest({"baseline": [b], "manifest": [c]})
    assert any("enum values removed" in x for x in r["breaking_changes"])


def test_type_widening_not_breaking():
    c = tool(props={"q": {"type": ["string", "null"], "description": "Q"}})
    assert lint_mcp_manifest({"baseline": [tool()], "manifest": [c]})["breaking_changes"] == []
