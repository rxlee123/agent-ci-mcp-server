# Agent CI MCP Server

[![CI](https://github.com/rxlee123/agent-ci-mcp-server/actions/workflows/ci.yml/badge.svg)](https://github.com/rxlee123/agent-ci-mcp-server/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rxlee123/agent-ci-mcp-server)](https://github.com/rxlee123/agent-ci-mcp-server/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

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
# or: uvx --from git+https://github.com/rxlee123/agent-ci-mcp-server agent-ci-mcp
```

Docker:

```bash
docker build -t agent-ci-mcp https://github.com/rxlee123/agent-ci-mcp-server.git#v1.0.0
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

`examples/` holds one ready-to-use arguments file per tool. Run one over stdio without a client:

```bash
python - <<'PY' | agent-ci-mcp
import json
args = json.load(open("examples/score_rag_retrieval.json"))
print(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "score_rag_retrieval", "arguments": args}}))
PY
```

In a chat you can say: *"Run eval_agent_regression on baseline.json and candidate.json and tell me which cases regressed."*

## Protocol

The server uses newline-delimited JSON-RPC 2.0 over stdio. It implements `initialize`, `notifications/initialized`, `ping`, `tools/list` and `tools/call`, and accepts protocol versions `2025-11-25`, `2025-06-18`, `2025-03-26` and `2024-11-05`. Tool results include `structuredContent` and a JSON text block. Invalid arguments return `isError: true` with the schema errors, and an unknown tool returns JSON-RPC error `-32602`.

## Development

```bash
python -m pip install -e ".[test]"
python -m pytest -q
```

## Links and disclosure

This project is maintained by RannyX, an independent studio. It is MIT-licensed and free to use. The maintainer also sells related tools. That is the only commercial tie, and you do not need it to use this server.

- Studio site and free browser tools: https://rxlee123.github.io/
- Paid: the Complete 5-in-1 Suite ($39) on Gumroad: https://rxlee3.gumroad.com/l/qklfjg

## License

[MIT](LICENSE)
