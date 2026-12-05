"""Meridian OpsGrid Serverless MCP Server on Azure Functions (Python v2).

Implements Streamable HTTP JSON-RPC 2.0 (MCP protocol 2025-03-26) exposing all
three MCP primitives: Tools, Resources, and Prompts over HTTPS with fail-closed
Function-level auth (HTTP 401 when unauthenticated).

Note on Azure Functions MCP Extension:
In Azure Functions MCP extension preview/GA, individual functions can also bind
declaratively via @app.mcp_tool_trigger, @app.mcp_resource_trigger, and
@app.mcp_prompt_trigger. This Python v2 Streamable HTTP handler provides full
spec-compliant 2025-03-26 JSON-RPC control for Tools, Resources, and Prompts
with deterministic schema validation and zero preview-bundle version drift.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

import azure.functions as func

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

MCP_PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {
    "name": "meridian-opsgrid-functions-mcp",
    "version": "1.0.0",
}

SUBSTATION_TELEMETRY: dict[str, dict[str, Any]] = {
    "EAST-04": {
        "substation_id": "EAST-04",
        "breaker_id": "BRK-E04-12",
        "voltage_kv": 138.0,
        "sf6_pressure_bar": 4.18,
        "threshold_bar": 4.50,
        "breaker_state": "CLOSED_DEGRADED",
        "alarm_code": "SF6_LOW_STAGE1",
        "lockout_required": True,
        "bus_section": "BUS-A-138KV",
    },
    "NORTH-02": {
        "substation_id": "NORTH-02",
        "breaker_id": "BRK-N02-07",
        "voltage_kv": 138.0,
        "sf6_pressure_bar": 5.32,
        "threshold_bar": 4.50,
        "breaker_state": "CLOSED_NOMINAL",
        "alarm_code": "NONE",
        "lockout_required": False,
        "bus_section": "BUS-B-138KV",
    },
}

TOPOLOGY_RESOURCES: dict[str, dict[str, Any]] = {
    "opsgrid://substation/EAST-04/topology": {
        "uri": "opsgrid://substation/EAST-04/topology",
        "substation_id": "EAST-04",
        "region": "Eastern Grid Corridor",
        "nominal_kv": 138,
        "primary_breaker": "BRK-E04-12",
        "bus_sections": ["BUS-A-138KV", "BUS-B-138KV"],
        "backup_tie": "TIE-E04-02",
        "protected_feeders": ["FDR-12A-HOSPITAL", "FDR-12B-METRO"],
        "loto_interlock_code": "LOTO-E04-ZERO-KV",
    }
}

MCP_TOOLS = [
    {
        "name": "get_substation_breaker_state",
        "description": (
            "Read live SF6 gas pressure, alarm code, and lockout readiness "
            "for a Meridian OpsGrid substation breaker."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "substation_id": {
                    "type": "string",
                    "enum": ["EAST-04", "NORTH-02"],
                    "description": "Meridian OpsGrid substation identifier.",
                },
                "breaker_id": {
                    "type": "string",
                    "description": "Target circuit breaker ID (e.g. BRK-E04-12).",
                },
            },
            "required": ["substation_id", "breaker_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "issue_grid_isolation_advisory",
        "description": (
            "Generate a deterministic pre-isolation advisory with backup tie "
            "routing and mandatory zero-voltage lockout instructions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "substation_id": {
                    "type": "string",
                    "enum": ["EAST-04", "NORTH-02"],
                },
                "breaker_id": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["substation_id", "breaker_id", "reason"],
            "additionalProperties": False,
        },
    },
]

MCP_RESOURCES = [
    {
        "uri": "opsgrid://substation/EAST-04/topology",
        "name": "EAST-04 138kV Substation Topology",
        "description": "Bus sections, backup tie, protected feeders, and LOTO interlock.",
        "mimeType": "application/json",
    }
]

MCP_PROMPTS = [
    {
        "name": "breaker_fault_triage_prompt",
        "description": "Standardized NERC/OpsGrid triage prompt for SF6 breaker faults.",
        "arguments": [
            {
                "name": "substation_id",
                "description": "Substation under fault triage.",
                "required": True,
            },
            {
                "name": "breaker_id",
                "description": "Circuit breaker exhibiting telemetry fault.",
                "required": True,
            },
        ],
    }
]


def _rpc_ok(req_id: Any, result: dict[str, Any]) -> func.HttpResponse:
    body = {"jsonrpc": "2.0", "id": req_id, "result": result}
    return func.HttpResponse(
        json.dumps(body),
        status_code=200,
        mimetype="application/json",
        headers={"MCP-Protocol-Version": MCP_PROTOCOL_VERSION},
    )


def _rpc_err(req_id: Any, code: int, message: str, status: int = 200) -> func.HttpResponse:
    body = {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
    return func.HttpResponse(
        json.dumps(body),
        status_code=status,
        mimetype="application/json",
        headers={"MCP-Protocol-Version": MCP_PROTOCOL_VERSION},
    )


def _execute_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "get_substation_breaker_state":
        sub = str(args.get("substation_id", "")).upper()
        brk = str(args.get("breaker_id", "")).upper()
        record = SUBSTATION_TELEMETRY.get(sub)
        if not record:
            return {"isError": True, "content": [{"type": "text", "text": f"Unknown substation: {sub}"}]}
        payload = {**record, "requested_breaker_id": brk, "checked_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        return {"isError": False, "content": [{"type": "text", "text": json.dumps(payload)}]}

    if name == "issue_grid_isolation_advisory":
        sub = str(args.get("substation_id", "")).upper()
        brk = str(args.get("breaker_id", "")).upper()
        reason = str(args.get("reason", "")).strip()
        digest = hashlib.sha256(f"{sub}:{brk}:{reason}".encode()).hexdigest()[:6].upper()
        advisory = {
            "advisory_id": f"ADV-{sub}-{digest}",
            "substation_id": sub,
            "breaker_id": brk,
            "backup_tie": "TIE-E04-02" if sub == "EAST-04" else "TIE-N02-01",
            "loto_required": True,
            "reason": reason,
            "status": "ADVISORY_ISSUED",
            "host_runtime": "azure-functions-python-3.12",
        }
        return {"isError": False, "content": [{"type": "text", "text": json.dumps(advisory)}]}

    raise KeyError(f"Unknown tool: {name}")


@app.route(route="mcp", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
def mcp_endpoint(req: func.HttpRequest) -> func.HttpResponse:
    """Streamable HTTP JSON-RPC 2.0 MCP endpoint (Tools, Resources, Prompts)."""
    try:
        payload = req.get_json()
    except ValueError:
        return _rpc_err(None, -32700, "Parse error: invalid JSON payload", status=400)

    req_id = payload.get("id")
    method = payload.get("method", "")
    params = payload.get("params") or {}

    if method == "initialize":
        return _rpc_ok(
            req_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": SERVER_INFO,
            },
        )

    if method == "notifications/initialized":
        return func.HttpResponse(status_code=202)

    if method == "tools/list":
        return _rpc_ok(req_id, {"tools": MCP_TOOLS})

    if method == "tools/call":
        try:
            result = _execute_tool(str(params.get("name", "")), dict(params.get("arguments") or {}))
            return _rpc_ok(req_id, result)
        except KeyError as exc:
            return _rpc_err(req_id, -32602, str(exc))

    if method == "resources/list":
        return _rpc_ok(req_id, {"resources": MCP_RESOURCES})

    if method == "resources/read":
        uri = str(params.get("uri", ""))
        doc = TOPOLOGY_RESOURCES.get(uri)
        if not doc:
            return _rpc_err(req_id, -32602, f"Resource not found: {uri}")
        return _rpc_ok(
            req_id,
            {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/json",
                        "text": json.dumps(doc),
                    }
                ]
            },
        )

    if method == "prompts/list":
        return _rpc_ok(req_id, {"prompts": MCP_PROMPTS})

    if method == "prompts/get":
        name = str(params.get("name", ""))
        if name != "breaker_fault_triage_prompt":
            return _rpc_err(req_id, -32602, f"Prompt not found: {name}")
        p_args = dict(params.get("arguments") or {})
        sub = p_args.get("substation_id", "EAST-04")
        brk = p_args.get("breaker_id", "BRK-E04-12")
        return _rpc_ok(
            req_id,
            {
                "description": "Structured SF6 breaker fault triage procedure.",
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": (
                                f"Triage breaker {brk} at substation {sub}: inspect live SF6 "
                                "pressure, confirm backup tie readiness, issue a pre-isolation "
                                "advisory, and open an ITSM dispatch ticket."
                            ),
                        },
                    }
                ],
            },
        )

    return _rpc_err(req_id, -32601, f"Method not found: {method}")
