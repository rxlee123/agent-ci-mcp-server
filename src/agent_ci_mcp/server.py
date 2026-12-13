"""Model Context Protocol server over stdio (newline-delimited JSON-RPC 2.0).

Zero third-party dependencies. Implements the lifecycle (``initialize`` /
``notifications/initialized``), ``ping``, ``tools/list`` and ``tools/call``.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from . import __version__
from .schema import validate
from .tools import TOOLS, ToolInputError

SUPPORTED_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

SERVER_INFO = {"name": "agent-ci-mcp", "title": "Agent CI MCP Server", "version": __version__}
INSTRUCTIONS = (
    "Deterministic, offline CI checks for AI agents: eval regression, LLM cost/retry audit, "
    "RAG retrieval scoring and MCP manifest linting. Pass data inline as JSON arguments."
)


class JsonRpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def list_tools() -> list[dict]:
    return [
        {
            "name": name,
            "title": spec["title"],
            "description": spec["description"],
            "inputSchema": spec["inputSchema"],
            "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
        }
        for name, spec in TOOLS.items()
    ]


def call_tool(name: Any, arguments: Any) -> dict:
    """Execute a tool. Unknown tools raise JSON-RPC errors; bad input returns ``isError``."""
    if not isinstance(name, str) or name not in TOOLS:
        raise JsonRpcError(INVALID_PARAMS, f"Unknown tool: {name}")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise JsonRpcError(INVALID_PARAMS, "tools/call 'arguments' must be an object")
    spec = TOOLS[name]
    errors = validate(arguments, spec["inputSchema"], "arguments")
    if errors:
        return _tool_error("Invalid arguments:\n" + "\n".join(f"- {e}" for e in errors))
    try:
        result = spec["handler"](arguments)
    except ToolInputError as exc:
        return _tool_error(f"Invalid arguments: {exc}")
    return {
        "content": [{"type": "text", "text": json.dumps(result, indent=2, sort_keys=True)}],
        "structuredContent": result,
        "isError": False,
    }


def _tool_error(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}], "isError": True}


class Server:
    def __init__(self) -> None:
        self.initialized = False
        self.protocol_version: str | None = None

    # -- method handlers -------------------------------------------------
    def _initialize(self, params: dict) -> dict:
        requested = params.get("protocolVersion")
        if not isinstance(requested, str):
            raise JsonRpcError(INVALID_PARAMS, "initialize requires string 'protocolVersion'")
        version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION
        self.protocol_version = version
        return {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
        }

    def _tools_list(self, params: dict) -> dict:
        return {"tools": list_tools()}

    def _tools_call(self, params: dict) -> dict:
        return call_tool(params.get("name"), params.get("arguments"))

    def _ping(self, params: dict) -> dict:
        return {}

    METHODS = {
        "initialize": _initialize,
        "ping": _ping,
        "tools/list": _tools_list,
        "tools/call": _tools_call,
    }

    # -- dispatch --------------------------------------------------------
    def handle_message(self, message: Any) -> dict | list | None:
        """Handle one decoded JSON value. Returns a response (or None for notifications)."""
        if isinstance(message, list):
            # JSON-RPC batch (accepted for compatibility with 2025-03-26 clients).
            if not message:
                return _error(None, INVALID_REQUEST, "Empty batch")
            responses = [r for r in (self._handle_single(m) for m in message) if r is not None]
            return responses or None
        return self._handle_single(message)

    def _handle_single(self, msg: Any) -> dict | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return _error(msg.get("id") if isinstance(msg, dict) else None, INVALID_REQUEST, "Invalid JSON-RPC 2.0 message")
        if "method" not in msg:
            return None  # a response to a server request; we never send any, so ignore
        method = msg["method"]
        is_notification = "id" not in msg
        req_id = msg.get("id")
        if not is_notification and (isinstance(req_id, bool) or not isinstance(req_id, (str, int))):
            return _error(None, INVALID_REQUEST, "Request id must be a string or integer")
        if not isinstance(method, str):
            return None if is_notification else _error(req_id, INVALID_REQUEST, "Method must be a string")

        if is_notification:
            if method == "notifications/initialized":
                self.initialized = True
            return None  # unknown notifications are ignored per spec

        params = msg.get("params", {})
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _error(req_id, INVALID_PARAMS, "params must be an object")
        handler = self.METHODS.get(method)
        if handler is None:
            return _error(req_id, METHOD_NOT_FOUND, f"Method not found: {method}")
        try:
            result = handler(self, params)
        except JsonRpcError as exc:
            return _error(req_id, exc.code, exc.message, exc.data)
        except Exception as exc:  # pragma: no cover - defensive
            return _error(req_id, INTERNAL_ERROR, f"Internal error: {type(exc).__name__}")
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def handle_line(self, line: str) -> str | None:
        line = line.strip()
        if not line:
            return None
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            return json.dumps(_error(None, PARSE_ERROR, f"Parse error: {exc.msg}"))
        response = self.handle_message(message)
        return None if response is None else json.dumps(response, separators=(",", ":"))


def _error(req_id: Any, code: int, message: str, data: Any = None) -> dict:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def serve(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    server = Server()
    for line in stdin:
        out = server.handle_line(line)
        if out is not None:
            stdout.write(out + "\n")
            stdout.flush()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("--version", "-V"):
        print(f"agent-ci-mcp {__version__}")
        return 0
    if argv and argv[0] in ("--help", "-h"):
        print("agent-ci-mcp: MCP stdio server. Launch it from an MCP client (Claude Desktop, Cursor, Windsurf).")
        return 0
    # Make stdio line-buffered UTF-8 regardless of platform defaults.
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        serve()
    except KeyboardInterrupt:  # pragma: no cover
        pass
    return 0
