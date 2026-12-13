# Install Agent CI MCP Server in Cline

Agent CI provides four deterministic, offline checks for agent evaluation regressions, LLM cost/retry traces, RAG retrieval quality, and MCP tool-manifest compatibility. It has no API keys, network calls, or runtime dependencies.

Add this server to Cline's MCP settings (`cline_mcp_settings.json`):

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

Docker must be installed and the GHCR image accessible. Alternatively, with Python 3.10+:

```bash
python -m pip install git+https://github.com/rxlee123/agent-ci-mcp-server.git
```

Then configure the MCP server with `"command": "agent-ci-mcp"` and `"args": []`. The Python package has no third-party runtime dependencies. Restart Cline after saving settings. The server communicates over stdio and exposes `eval_agent_regression`, `audit_llm_cost`, `score_rag_retrieval`, and `lint_mcp_manifest`.
