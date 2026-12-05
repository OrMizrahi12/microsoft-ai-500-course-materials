"""Lesson 3.4: Real MCP JSON-RPC 2.0 Streamable HTTP Knowledge Server."""
from __future__ import annotations

import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MCP_PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "meridian-opsgrid-mcp-knowledge", "version": "1.0.0"}

ADVISORIES: dict[str, dict[str, Any]] = {
    "EAST-04": {
        "record_id": "advisories/ADV-EAST04-SF6",
        "tenant_id": "meridian-east",
        "substation_id": "EAST-04",
        "severity": "P1",
        "title": "EAST-04 SF6 Gas Pressure Watch on BRK-E04-12",
        "summary": (
            "Active substation advisory ADV-EAST04-SF6: breaker BRK-E04-12 SF6 "
            "pressure is 5.1 bar (watch band). Enforce SOP-BKR-SF6 zero-voltage "
            "verification before any earthing blade work and hold firmware v4.2."
        ),
        "updated_at": "2026-12-05T01:45:00Z",
    },
    "WEST-04": {
        "record_id": "advisories/ADV-WEST04-PRIV",
        "tenant_id": "helios-west",
        "substation_id": "WEST-04",
        "severity": "P2",
        "title": "WEST-04 Private Helios Relay Bypass Advisory",
        "summary": "Confidential Helios West relay override notice (restricted).",
        "updated_at": "2026-12-05T01:30:00Z",
    },
}

BREAKERS: dict[str, dict[str, Any]] = {
    "BRK-E04-12": {
        "record_id": "breakers/BRK-E04-12",
        "tenant_id": "meridian-east",
        "substation_id": "EAST-04",
        "breaker_id": "BRK-E04-12",
        "bushing_temp_c": 68.4,
        "sf6_bar": 5.1,
        "firmware": "v4.2",
        "status": "STABILIZED_LOCKOUT_WATCH",
        "summary": (
            "Live telemetry BRK-E04-12: bushing temp 68.4C (post-rollback v4.2), "
            "SF6 pressure 5.1 bar, status STABILIZED_LOCKOUT_WATCH."
        ),
    },
    "BRK-W04-99": {
        "record_id": "breakers/BRK-W04-99",
        "tenant_id": "helios-west",
        "substation_id": "WEST-04",
        "breaker_id": "BRK-W04-99",
        "bushing_temp_c": 89.0,
        "sf6_bar": 4.9,
        "firmware": "v3.9",
        "status": "HELIOS_PRIVATE",
        "summary": "Confidential Helios West breaker telemetry.",
    },
}

TOOL_ACL_ROLES: dict[str, set[str]] = {
    "get_substation_advisory": {"diagnostics-specialist", "compliance-auditor"},
    "get_breaker_telemetry": {"diagnostics-specialist", "compliance-auditor"},
}

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_substation_advisory",
        "description": "Return active substation advisory with tenant and role ACL enforcement.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string"},
                "agent_role": {"type": "string"},
                "substation_id": {"type": "string"},
            },
            "required": ["tenant_id", "agent_role", "substation_id"],
        },
    },
    {
        "name": "get_breaker_telemetry",
        "description": "Return live breaker SF6/thermal status with tenant and role ACL enforcement.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string"},
                "agent_role": {"type": "string"},
                "breaker_id": {"type": "string"},
            },
            "required": ["tenant_id", "agent_role", "breaker_id"],
        },
    },
]


def _acl_denied(reason: str, tenant_id: str, agent_role: str) -> dict[str, Any]:
    payload = {
        "code": "ACL_DENIED",
        "reason": reason,
        "caller_tenant": tenant_id,
        "caller_role": agent_role,
        "leaked_records": 0,
    }
    return {
        "isError": True,
        "content": [{"type": "text", "text": json.dumps(payload)}],
    }


def dispatch_tool_call(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Enforce agent_role + tenant_id ACL before returning provenance-tagged records."""
    tenant_id = str(args.get("tenant_id", ""))
    agent_role = str(args.get("agent_role", ""))
    allowed_roles = TOOL_ACL_ROLES.get(tool_name)
    if allowed_roles is None:
        return _acl_denied(f"Unknown MCP tool: {tool_name}", tenant_id, agent_role)
    if agent_role not in allowed_roles:
        return _acl_denied(
            f"Role {agent_role} is not permitted to invoke {tool_name}",
            tenant_id,
            agent_role,
        )

    if tool_name == "get_substation_advisory":
        key = str(args.get("substation_id", ""))
        record = ADVISORIES.get(key)
    else:
        key = str(args.get("breaker_id", ""))
        record = BREAKERS.get(key)

    if record is None:
        return _acl_denied(f"Resource {key} not found", tenant_id, agent_role)
    if record["tenant_id"] != tenant_id:
        return _acl_denied(
            f"Cross-tenant access blocked: {tenant_id} cannot read {key}",
            tenant_id,
            agent_role,
        )

    rec_id = record["record_id"]
    enriched = {
        **record,
        "provenance_uri": f"mcp://opsgrid-knowledge/{rec_id}",
    }
    return {
        "isError": False,
        "content": [{"type": "text", "text": json.dumps(enriched)}],
    }


def handle_jsonrpc(req: dict[str, Any]) -> dict[str, Any]:
    """Process one MCP JSON-RPC 2.0 request (initialize, tools/list, tools/call)."""
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        res = dispatch_tool_call(
            str(params.get("name", "")), dict(params.get("arguments") or {})
        )
        return {"jsonrpc": "2.0", "id": req_id, "result": res}
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


class _McpHttpHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path != "/mcp":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        response = handle_jsonrpc(json.loads(body))
        raw = json.dumps(response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Mcp-Session-Id", "mcp-sess-opsgrid-01")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format: str, *args: Any) -> None:
        return


class McpKnowledgeServer:
    """Context-managed local Streamable HTTP MCP server for clean start/stop."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.host = host
        self.port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    def start(self) -> None:
        ThreadingHTTPServer.allow_reuse_address = True
        self._httpd = ThreadingHTTPServer((self.host, self.port), _McpHttpHandler)
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> "McpKnowledgeServer":
        self.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.stop()


class McpKnowledgeClient:
    """Minimal MCP Streamable HTTP JSON-RPC 2.0 client (stdlib urllib)."""

    def __init__(self, endpoint_url: str) -> None:
        self.endpoint_url = endpoint_url
        self._seq = 0
        self.session_id = ""

    def _post(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._seq += 1
        payload = json.dumps(
            {"jsonrpc": "2.0", "id": self._seq, "method": method, "params": params}
        ).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        req = urllib.request.Request(
            self.endpoint_url, data=payload, headers=headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            self.session_id = resp.headers.get("Mcp-Session-Id", self.session_id)
            return json.loads(resp.read().decode("utf-8"))

    def initialize(self) -> dict[str, Any]:
        return self._post(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "opsgrid-knowledge-router", "version": "1.0.0"},
            },
        )["result"]

    def list_tools(self) -> list[dict[str, Any]]:
        return self._post("tools/list", {})["result"]["tools"]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        result = self._post("tools/call", {"name": name, "arguments": arguments})["result"]
        body = json.loads(result["content"][0]["text"])
        return bool(result.get("isError", False)), body
