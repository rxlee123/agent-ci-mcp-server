# Agent CI MCP Server

[![CI](https://github.com/rxlee123/agent-ci-mcp-server/actions/workflows/ci.yml/badge.svg)](https://github.com/rxlee123/agent-ci-mcp-server/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rxlee123/agent-ci-mcp-server)](https://github.com/rxlee123/agent-ci-mcp-server/releases)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-io.github.rxlee123%2Fagent--ci--mcp--server-blue)](https://registry.modelcontextprotocol.io/v0.1/servers?search=agent-ci-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-rxlee123-agent-ci-mcp-server-bfa4571b/badge.svg)](https://www.tensorblock.co/mcp/servers/github-rxlee123-agent-ci-mcp-server-bfa4571b)


A [Model Context Protocol](https://modelcontextprotocol.io) server with four offline CI checks for AI agents. It has no third-party dependencies and makes no network calls. The same input always gives the same output, so you can use it in CI or ask Claude, Cursor or VS Code to run it during a chat.

**Listed in the Official MCP Registry** as [`io.github.rxlee123/agent-ci-mcp-server`](https://registry.modelcontextprotocol.io/v0.1/servers?search=agent-ci-mcp) — install it in one command, no account, build step or API key:

```bash
docker run -i --rm ghcr.io/rxlee123/agent-ci-mcp-server:1.0.3
```

| Tool | What it does |
| --- | --- |
| `eval_agent_regression` | Compares a baseline and a candidate agent eval run. Reports pass-rate delta, cost delta %, p95 latency, and regressed / fixed / new-failing / missing case IDs, then gives a pass/fail verdict against your thresholds. |
| `audit_llm_cost` | Prices LLM call traces with your price sheet. Reports per-model cost, prompt-cache savings, retry ratio, retry waste and retry storms in USD. |
| `score_rag_retrieval` | Computes Recall@k, Precision@k, HitRate@k, MRR and nDCG@k with binary or graded relevance. Lists zero-hit queries and applies optional metric gates. |
| `lint_mcp_manifest` | Checks a `tools/list` manifest for contract and JSON Schema errors. With a baseline manifest it also reports breaking drift: removed tools or properties, new required params, and narrowed types or enums. |

All tools are read-only and idempotent. You pass the data inline as JSON arguments.

## Glama listing

[![rxlee123/agent-ci-mcp-server MCP server](https://glama.ai/mcp/servers/rxlee123/agent-ci-mcp-server/badges/score.svg)](https://glama.ai/mcp/servers/rxlee123/agent-ci-mcp-server)

Deploy or inspect the server from its Glama listing, or try it without installing anything in the [MCP Inspector](https://glama.ai/mcp/inspector).

## Install

The published OCI image is the fastest path and is the artifact the Official MCP Registry resolves to:

```bash
docker run -i --rm ghcr.io/rxlee123/agent-ci-mcp-server:1.0.3
```

Requires Python 3.10+ for the source installs:

```bash
pipx install git+https://github.com/rxlee123/agent-ci-mcp-server@v1.0.3
# or: uvx --from git+https://github.com/rxlee123/agent-ci-mcp-server@v1.0.3 agent-ci-mcp
```

Build the image yourself:

```bash
docker build -t agent-ci-mcp https://github.com/rxlee123/agent-ci-mcp-server.git#v1.0.3
docker run --rm -i agent-ci-mcp
```

## Client setup

To configure multiple servers at once, select `agent-ci` and your other servers in the [MCP Multi-Client Config Generator](https://rxlee123.github.io/tools/mcp-client-config-generator.html), then copy the JSON for your client.

Paste one of these blocks. Each one runs the published `ghcr.io` image, so there is nothing to install.

**Claude Desktop**: `claude_desktop_config.json`

```json
{
  "mcpServers": {
    "agent-ci": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/rxlee123/agent-ci-mcp-server:1.0.3"]
    }
  }
}
```

**Cursor**: `.cursor/mcp.json`

```json
{
  "mcpServers": {
    "agent-ci": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/rxlee123/agent-ci-mcp-server:1.0.3"]
    }
  }
}
```

**VS Code** (GitHub Copilot agent mode): `.vscode/mcp.json` or a workspace `.mcp.json`

```json
{
  "servers": {
    "agent-ci": {
      "type": "stdio",
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/rxlee123/agent-ci-mcp-server:1.0.3"]
    }
  }
}
```

Windsurf uses the same `mcpServers` block as Claude Desktop in `~/.codeium/windsurf/mcp_config.json`. If you installed from source instead, swap `command`/`args` for `"command": "uvx"` and `"args": ["--from", "git+https://github.com/rxlee123/agent-ci-mcp-server@v1.0.3", "agent-ci-mcp"]`, or `"command": "agent-ci-mcp"` with `"args": []` for a `pipx` install.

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

### Combine all four checks in CI

Each `tools/list` entry includes runnable `inputSchema.examples[0]` arguments. The script below runs them against the installed server. In CI, replace those arguments with your own runs, trace, retrieval cases and manifest. Set thresholds and the USD budget in your pipeline.

- `eval_agent_regression` fails on regressed cases or exceeded pass-rate, cost-growth or latency limits.
- `score_rag_retrieval` fails when a configured mean metric falls below its minimum.
- `lint_mcp_manifest` fails on errors, breaking changes against the baseline, or warnings when `fail_on_warnings` is true.
- `audit_llm_cost` returns a report without `status`. The example blocks release if any model lacks pricing or the reported total exceeds the budget. Equality passes. Retry storms are diagnostic.

Send usage in `calls` and rates in `pricing`. Keep `budget_usd` in the caller. For each attempt, multiply uncached input, cached input and output token counts by their respective USD-per-million rates, then divide the sum by one million. In the example, `(800 × 2 + 200 × 1 + 100 × 4) / 1,000,000` costs **$0.0022**. The total includes retries. Subtracting retry waste or cache savings again would understate spend.

```bash
python3 - <<'PY'
import json, subprocess

budget_usd = 0.01
with subprocess.Popen(['agent-ci-mcp'], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
    def send(method, params, request_id=None):
        msg = dict(jsonrpc='2.0', method=method, params=params)
        if request_id is not None:
            msg['id'] = request_id
        print(json.dumps(msg), file=server.stdin, flush=True)
        if request_id is not None:
            return json.loads(server.stdout.readline())['result']  # RPC errors stop the build

    send('initialize', dict(protocolVersion='2025-06-18', capabilities={},
                            clientInfo=dict(name='ci', version='1')), 1)
    send('notifications/initialized', {})
    results = {}
    for i, tool in enumerate(send('tools/list', {}, 2)['tools'], 3):
        name = tool['name']
        args = tool['inputSchema']['examples'][0]
        result = send('tools/call', dict(name=name, arguments=args), i)
        if result['isError']:
            raise SystemExit(result['content'][0]['text'])
        results[name] = result['structuredContent']
    server.stdin.close()

cost = results['audit_llm_cost']
checks = ['eval_agent_regression', 'score_rag_retrieval', 'lint_mcp_manifest']
passed = all(results[name]['status'] == 'pass' for name in checks)
within_budget = cost['unpriced_models'] == [] and cost['total_cost_usd'] <= budget_usd
raise SystemExit(0 if passed and within_budget else 1)
PY
```

## Protocol

The server uses newline-delimited JSON-RPC 2.0 over stdio. It implements `initialize`, `notifications/initialized`, `ping`, `tools/list` and `tools/call`, and accepts protocol versions `2025-11-25`, `2025-06-18`, `2025-03-26` and `2024-11-05`. Tool results include `structuredContent` and a JSON text block. Invalid arguments return `isError: true` with the schema errors, and an unknown tool returns JSON-RPC error `-32602`.

For a live CI check, the [MCP Stdio Health Probe CLI](https://gist.github.com/rxlee123/e3f600e66ce439f06cbd54da51618377) reports cold-start and `tools/list` timings as JSON and exits nonzero on failure.

Check a saved stdio exchange for unmatched IDs and malformed errors in the [MCP JSON-RPC Debugger](https://rxlee123.github.io/tools/mcp-jsonrpc-debugger.html) or [lint the JSONL trace in CI with Python](https://gist.github.com/rxlee123/b56d9a56025f1196ecb3f33c78b92141).

## Development

```bash
python3 -m pip install -e ".[test]"
python3 -m pytest -q
```

## Links and disclosure

RannyX maintains this free, MIT-licensed server and sells the optional kits below. No purchase, account or API key is required to use the server.

**Try the checks in your browser first.** Seven interactive tools run these same checks client-side — no install, no signup, no CDN, no network calls, and they work offline:

- [Agent eval diff](https://rxlee123.github.io/tools/agent-eval-diff.html)
- [RAG eval sandbox](https://rxlee123.github.io/tools/rag-eval-sandbox.html)
- [LLM cost calculator](https://rxlee123.github.io/tools/llm-cost-calculator.html)
- [Agent trace waterfall](https://rxlee123.github.io/tools/agent-trace-waterfall.html)
- [MCP schema linter](https://rxlee123.github.io/tools/mcp-schema-linter.html)
- [MCP migration diff](https://rxlee123.github.io/tools/mcp-migration-diff.html)
- [Prompt diff sandbox](https://rxlee123.github.io/tools/prompt-diff-sandbox.html)

All seven, plus the purchase-free guides, are indexed at **[rxlee123.github.io/tools](https://rxlee123.github.io/tools/)**.

To review the examples and parameter descriptions exposed by `tools/list`, use the [MCP TDQS Scorer](https://rxlee123.github.io/tools/mcp-tdqs-scorer.html) in your browser or run the [offline Python audit](https://gist.github.com/rxlee123/2a8983b7045db001c60e654a8358eb1c) on saved JSON.

Before increasing CI parallelism, estimate MCP worker demand with [mcp_concurrency_audit.py](https://gist.github.com/rxlee123/141a40d74fc64af9a9d3bf39735cdded).
Compare worker limits in the [MCP Concurrency & Timeout Planner](https://rxlee123.github.io/tools/mcp-latency-concurrency-planner.html).

Optional kits on Gumroad:

- **[MCP Guard & Eval ($15)](https://rxlee3.gumroad.com/l/qbytca)** — manifest linter config, breaking-drift baselines and a CI gate for MCP servers.
- **[AI Agent & MCP Engineering Suite ($39)](https://rxlee3.gumroad.com/l/qklfjg)** — all five kits in one bundle.
- **[7-in-1 All-Access Suite ($49)](https://rxlee3.gumroad.com/l/memccg)** — adds AgentTrace and PromptDiff. Save $80 compared with buying all seven kits separately.

Individual kits:

- Agent regression testing: [AgentEval CI](https://rxlee3.gumroad.com/l/zslfej)
- Cost analysis: [LLM Cost & Retry-Storm Profiler](https://rxlee3.gumroad.com/l/qnrdk)
- Retrieval scoring: [RAG & Chunking Eval](https://rxlee3.gumroad.com/l/svysul)
- MCP development: [MCP Guard & Eval](https://rxlee3.gumroad.com/l/qbytca) and [MCP Server Production Starter Kit](https://rxlee3.gumroad.com/l/cjxqmp)

## License

[MIT](LICENSE)
