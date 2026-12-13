import io
import json

import pytest

from agent_ci_mcp import __version__
from agent_ci_mcp.server import (
    INVALID_PARAMS, INVALID_REQUEST, LATEST_PROTOCOL_VERSION, METHOD_NOT_FOUND, PARSE_ERROR,
    JsonRpcError, Server, call_tool, list_tools, main, serve,
)


@pytest.fixture
def srv():
    return Server()


def req(method, params=None, id=1):
    m = {"jsonrpc": "2.0", "id": id, "method": method}
    if params is not None:
        m["params"] = params
    return m


def test_initialize_echoes_supported_version(srv):
    r = srv.handle_message(req("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}))
    assert r["result"]["protocolVersion"] == "2025-06-18"
    assert r["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert r["result"]["serverInfo"]["version"] == __version__


def test_initialize_unknown_version_falls_back_to_latest(srv):
    r = srv.handle_message(req("initialize", {"protocolVersion": "1999-01-01"}))
    assert r["result"]["protocolVersion"] == LATEST_PROTOCOL_VERSION


def test_initialize_requires_version(srv):
    assert srv.handle_message(req("initialize", {}))["error"]["code"] == INVALID_PARAMS


def test_initialized_notification_returns_nothing(srv):
    assert srv.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert srv.initialized is True


def test_unknown_notification_ignored(srv):
    assert srv.handle_message({"jsonrpc": "2.0", "method": "notifications/whatever"}) is None


def test_ping(srv):
    assert srv.handle_message(req("ping", id="p")) == {"jsonrpc": "2.0", "id": "p", "result": {}}


def test_tools_list(srv):
    tools = srv.handle_message(req("tools/list"))["result"]["tools"]
    assert [t["name"] for t in tools] == ["eval_agent_regression", "audit_llm_cost", "score_rag_retrieval", "lint_mcp_manifest"]
    for t in tools:
        assert t["inputSchema"]["type"] == "object" and t["description"]
        assert t["annotations"]["readOnlyHint"] is True


def test_method_not_found(srv):
    assert srv.handle_message(req("nope"))["error"]["code"] == METHOD_NOT_FOUND


@pytest.mark.parametrize("msg", [{"id": 1, "method": "ping"}, {"jsonrpc": "1.0", "id": 1, "method": "ping"}, 42])
def test_invalid_request(srv, msg):
    assert srv.handle_message(msg)["error"]["code"] == INVALID_REQUEST


@pytest.mark.parametrize("bad_id", [None, True, 1.5, {"a": 1}])
def test_invalid_id(srv, bad_id):
    assert srv.handle_message(req("ping", id=bad_id))["error"]["code"] == INVALID_REQUEST


def test_params_must_be_object(srv):
    assert srv.handle_message(req("ping", [1]))["error"]["code"] == INVALID_PARAMS


def test_parse_error(srv):
    r = json.loads(srv.handle_line("{not json"))
    assert r["error"]["code"] == PARSE_ERROR and r["id"] is None


def test_blank_line_ignored(srv):
    assert srv.handle_line("   \n") is None


def test_batch(srv):
    out = srv.handle_message([req("ping", id=1), {"jsonrpc": "2.0", "method": "notifications/initialized"}, req("ping", id=2)])
    assert [r["id"] for r in out] == [1, 2]


def test_empty_batch(srv):
    assert srv.handle_message([])["error"]["code"] == INVALID_REQUEST


def test_response_messages_ignored(srv):
    assert srv.handle_message({"jsonrpc": "2.0", "id": 9, "result": {}}) is None


def test_call_unknown_tool_is_protocol_error(srv):
    r = srv.handle_message(req("tools/call", {"name": "nope", "arguments": {}}))
    assert r["error"]["code"] == INVALID_PARAMS


def test_call_arguments_must_be_object():
    with pytest.raises(JsonRpcError):
        call_tool("ping", [])
    with pytest.raises(JsonRpcError):
        call_tool("audit_llm_cost", [])


def test_call_schema_violation_is_tool_error():
    r = call_tool("audit_llm_cost", {"calls": []})
    assert r["isError"] is True and "missing required property 'pricing'" in r["content"][0]["text"]


def test_call_semantic_error_is_tool_error():
    r = call_tool("score_rag_retrieval", {"cases": [{"id": "q", "retrieved": []}]})
    assert r["isError"] is True


def test_call_success_has_text_and_structured(example):
    r = call_tool("score_rag_retrieval", example("score_rag_retrieval"))
    assert r["isError"] is False
    assert json.loads(r["content"][0]["text"]) == r["structuredContent"]


@pytest.mark.parametrize("name", ["eval_agent_regression", "audit_llm_cost", "score_rag_retrieval", "lint_mcp_manifest"])
def test_examples_validate_against_schema(example, name):
    assert call_tool(name, example(name))["isError"] is False


def test_tool_calls_are_deterministic(example):
    a = call_tool("audit_llm_cost", example("audit_llm_cost"))
    b = call_tool("audit_llm_cost", example("audit_llm_cost"))
    assert a == b


def test_serve_writes_one_line_per_response():
    inp = io.StringIO(json.dumps(req("ping", id=1)) + "\n" + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
    out = io.StringIO()
    serve(inp, out)
    lines = out.getvalue().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["id"] == 1


def test_main_version(capsys):
    assert main(["--version"]) == 0
    assert __version__ in capsys.readouterr().out


def test_list_tools_matches_registry():
    assert len(list_tools()) == 4
