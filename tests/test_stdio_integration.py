"""Spawn the real server as a subprocess and talk MCP over stdio."""

import json
import os
import subprocess
import sys

import pytest

from conftest import EXAMPLES, ROOT

TOOL_NAMES = ["eval_agent_regression", "audit_llm_cost", "score_rag_retrieval", "lint_mcp_manifest"]


@pytest.fixture(scope="module")
def transcript():
    msgs = [
        {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
    ]
    for i, name in enumerate(TOOL_NAMES, start=10):
        args = json.loads((EXAMPLES / f"{name}.json").read_text())
        msgs.append({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}})
    msgs.append({"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": "nope"}})
    stdin = "".join(json.dumps(m) + "\n" for m in msgs) + "garbage\n"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    proc = subprocess.run([sys.executable, "-m", "agent_ci_mcp"], input=stdin, capture_output=True,
                          text=True, timeout=30, env=env, cwd=ROOT)
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == ""
    lines = proc.stdout.splitlines()
    return [json.loads(line) for line in lines]


def by_id(transcript, id_):
    return next(r for r in transcript if r.get("id") == id_)


def test_one_response_per_request(transcript):
    # initialize, tools/list, ping, 4 tool calls, unknown tool, parse error (notification gets no reply)
    assert len(transcript) == 9


def test_initialize_over_stdio(transcript):
    r = by_id(transcript, 0)["result"]
    assert r["protocolVersion"] == "2025-06-18" and r["serverInfo"]["name"] == "agent-ci-mcp"


def test_tools_list_over_stdio(transcript):
    assert [t["name"] for t in by_id(transcript, 1)["result"]["tools"]] == TOOL_NAMES


def test_ping_over_stdio(transcript):
    assert by_id(transcript, 2)["result"] == {}


@pytest.mark.parametrize("i,name", list(enumerate(TOOL_NAMES, start=10)))
def test_tool_call_over_stdio(transcript, i, name):
    r = by_id(transcript, i)["result"]
    assert r["isError"] is False
    assert json.loads(r["content"][0]["text"]) == r["structuredContent"]


def test_unknown_tool_over_stdio(transcript):
    assert by_id(transcript, 99)["error"]["code"] == -32602


def test_parse_error_over_stdio(transcript):
    assert transcript[-1]["error"]["code"] == -32700
