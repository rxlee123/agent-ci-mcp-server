# Agent CI MCP Server

[![CI](https://github.com/rxlee123/agent-ci-mcp-server/actions/workflows/ci.yml/badge.svg)](https://github.com/rxlee123/agent-ci-mcp-server/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rxlee123/agent-ci-mcp-server)](https://github.com/rxlee123/agent-ci-mcp-server/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-rxlee123-agent-ci-mcp-server-bfa4571b/badge.svg)](https://www.tensorblock.co/mcp/servers/github-rxlee123-agent-ci-mcp-server-bfa4571b)


A [Model Context Protocol](https://modelcontextprotocol.io) server with four offline CI checks for AI agents. It has no third-party dependencies and makes no network calls. The same input always gives the same output, so you can use it in CI or ask Claude, Cursor or Windsurf to run it during a chat.

| Tool | What it does |
| --- | --- |
| `eval_agent_regression` | Compares a baseline and a candidate agent eval run. Reports pass-rate delta, cost delta %, p95 latency, and regressed / fixed / new-failing / missing case IDs, then gives a pass/fail verdict against your thresholds. |
| `audit_llm_cost` | Prices LLM call traces with your price sheet. Reports per-model cost, prompt-cache savings, retry ratio, retry waste and retry storms in USD. |
| `score_rag_retrieval` | Computes Recall@k, Precision@k, HitRate@k, MRR and nDCG@k with binary or graded relevance. Lists zero-hit queries and applies optional metric gates. |
| `lint_mcp_manifest` | Checks a `tools/list` manifest for contract and JSON Schema errors. With a baseline manifest it also reports breaking drift: removed tools or properties, new required params, and narrowed types or enums. |

All tools are read-only and idempotent. You pass the data inline as JSON arguments.

## Install

Requires Python 3.10+.

```bash
pipx install git+https://github.com/rxlee123/agent-ci-mcp-server@v1.0.0
# or: uvx --from git+https://github.com/rxlee123/agent-ci-mcp-server@v1.0.0 agent-ci-mcp
```

Docker:

```bash
docker build -t agent-ci-mcp https://github.com/rxlee123/agent-ci-mcp-server.git#v1.0.0
docker run --rm -i agent-ci-mcp
```

## Client setup

**Claude Desktop**: `claude_desktop_config.json`

```json
{
  "mcpServers": {
    "agent-ci": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/rxlee123/agent-ci-mcp-server@v1.0.0", "agent-ci-mcp"]
    }
  }
}
```

**Cursor**: `.cursor/mcp.json`

```json
{
  "mcpServers": {
    "agent-ci": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/rxlee123/agent-ci-mcp-server@v1.0.0", "agent-ci-mcp"]
    }
  }
}
```

If you installed with `pipx`, use `"command": "agent-ci-mcp"` and `"args": []`. Windsurf uses the same `mcpServers` block in `~/.codeium/windsurf/mcp_config.json`.

## Examples

From a checkout of this repository, run the following after installing `agent-ci-mcp`. It sends the MCP handshake and a retrieval check over stdio, using the same example data as the integration tests.

```bash
python3 - <<'PY' | agent-ci-mcp
import json
def send(**message):
    print(json.dumps({"jsonrpc": "2.0", **message}))

send(id=1, method="initialize", params={
    "protocolVersion": "2025-06-18", "capabilities": {},
    "clientInfo": {"name": "example", "version": "1"},
})
send(method="notifications/initialized")
with open("examples/score_rag_retrieval.json") as f:
    send(id=2, method="tools/call", params={
        "name": "score_rag_retrieval", "arguments": json.load(f),
    })
PY
```

In the second response, `result.structuredContent` shows `status: "pass"`, `metrics.mrr: 0.625` and one zero-hit query, `q-warranty`. A valid check can also return `status: "fail"` with `isError: false`: the data failed a gate, not the tool call. See [`examples/`](examples/) for arguments for all four tools.

## Protocol

The server uses newline-delimited JSON-RPC 2.0 over stdio. It implements `initialize`, `notifications/initialized`, `ping`, `tools/list` and `tools/call`, and accepts protocol versions `2025-11-25`, `2025-06-18`, `2025-03-26` and `2024-11-05`. Tool results include `structuredContent` and a JSON text block. Invalid arguments return `isError: true` with the schema errors, and an unknown tool returns JSON-RPC error `-32602`.

## Development

```bash
python3 -m pip install -e ".[test]"
python3 -m pytest -q
```

## Links and disclosure

RannyX maintains this free, MIT-licensed server and sells the optional kits below. No purchase, account or API key is required. You can also try [RannyX's free browser tools](https://rxlee123.github.io/).

The [AI Agent & MCP Engineering Suite ($39)](https://rxlee3.gumroad.com/l/qklfjg) includes all five kits. Individual kits on Gumroad:

- Agent regression testing: [AgentEval CI](https://rxlee3.gumroad.com/l/zslfej)
- Cost analysis: [LLM Cost & Retry-Storm Profiler](https://rxlee3.gumroad.com/l/qnrdk)
- Retrieval scoring: [RAG & Chunking Eval](https://rxlee3.gumroad.com/l/svysul)
- MCP development: [MCP Guard & Eval](https://rxlee3.gumroad.com/l/qbytca) and [MCP Server Production Starter Kit](https://rxlee3.gumroad.com/l/cjxqmp)

## License

[MIT](LICENSE)
