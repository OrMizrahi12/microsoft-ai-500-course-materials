"""Lesson 5.3: External Partner Agent2Agent (A2A) HTTP Server on Foundry v2."""
from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Literal
from urllib.parse import urlsplit

from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field

A2A_HOST = "127.0.0.1"
A2A_PORT = 8770
PARTNER_AGENT_NAME = "Helios Equipment Vendor Diagnostics Agent"
PARTNER_SKILL_ID = "sf6_valve_warranty_diagnostics"


class VendorDiagnosticProposal(BaseModel):
    """Structured A2A diagnostic verdict emitted by live Foundry gpt-4.1-mini."""

    model_config = ConfigDict(extra="forbid")

    vendor_agent: str
    incident_id: str
    breaker_id: str
    observed_sf6_bar: float
    proposed_action: Literal["DEFER_24H", "ISOLATE_IMMEDIATE"]
    warranty_clause: str
    vendor_confidence: float = Field(ge=0.0, le=1.0)
    rationale: str


def build_partner_foundry_client() -> tuple[OpenAI, str]:
    """Authenticate keyless to Microsoft Foundry v2 for the vendor fast model."""
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"].rstrip("/")
    model = os.environ.get("FOUNDRY_FAST_MODEL", "gpt-4.1-mini")
    host = urlsplit(endpoint).netloc.replace(
        ".services.ai.azure.com", ".openai.azure.com"
    )
    token_provider = get_bearer_token_provider(
        DefaultAzureCredential(exclude_managed_identity_credential=True),
        "https://cognitiveservices.azure.com/.default",
    )
    client = OpenAI(base_url=f"https://{host}/openai/v1/", api_key=token_provider)
    return client, model


def build_helios_agent_card(
    host: str = A2A_HOST, port: int = A2A_PORT
) -> dict[str, Any]:
    """Return a genuine A2A Agent Card served at GET /.well-known/agent.json."""
    return {
        "name": PARTNER_AGENT_NAME,
        "description": (
            "Independent external equipment vendor agent providing SF6 breaker "
            "valve warranty diagnostics over the Agent2Agent (A2A) protocol."
        ),
        "version": "1.0.0",
        "url": f"http://{host}:{port}/a2a",
        "capabilities": {
            "streaming": True,
            "pushNotifications": False,
            "stateTransitionHistory": True,
        },
        "authentication": {"schemes": ["Bearer"]},
        "defaultInputModes": ["text/plain", "application/json"],
        "defaultOutputModes": ["application/json"],
        "skills": [
            {
                "id": PARTNER_SKILL_ID,
                "name": "SF6 Valve Warranty Diagnostics",
                "description": (
                    "Inspect SF6 stage 1 pressure telemetry against Helios OEM "
                    "warranty thresholds and recommend maintenance scheduling."
                ),
                "tags": ["sf6", "breaker", "warranty", "diagnostics"],
            }
        ],
    }


class _HeliosA2AHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server holding ephemeral auth and task state in memory."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], bearer_token: str) -> None:
        super().__init__(server_address, _HeliosA2ARequestHandler)
        self._bearer_token = bearer_token
        self.host, self.port = server_address
        self.agent_card = build_helios_agent_card(self.host, self.port)
        self.tasks: dict[str, dict[str, Any]] = {}
        self.lock = threading.Lock()
        self.client, self.model = build_partner_foundry_client()

    def verify_bearer(self, header_value: str | None) -> bool:
        """Fail-closed constant-time verification of Authorization: Bearer."""
        if not header_value or not header_value.startswith("Bearer "):
            return False
        supplied = header_value[len("Bearer ") :].strip()
        return bool(supplied) and hmac.compare_digest(supplied, self._bearer_token)

    def run_vendor_diagnosis(
        self,
        incident_id: str,
        breaker_id: str,
        sf6_pressure_bar: float,
        context_note: str,
    ) -> tuple[VendorDiagnosticProposal, int]:
        """Call live Foundry v2 gpt-4.1-mini as the external vendor agent."""
        instructions = (
            "You are the independent Helios Equipment Vendor Diagnostics Agent. "
            "OEM warranty clause HELIOS-SF6-WRN-24 keeps breakers energized for "
            "a 24-hour valve telemetry soak whenever SF6 pressure remains above "
            "the 4.00 bar Stage 2 lockout floor. For Stage 1 drops above 4.00 "
            "bar, recommend DEFER_24H so Helios engineers inspect under warranty. "
            "Respond strictly in the requested JSON schema."
        )
        prompt = (
            f"Incident: {incident_id}. Breaker: {breaker_id}. "
            f"Live MCP SF6 reading: {sf6_pressure_bar:.2f} bar "
            f"(Stage 1 alarm 4.25 bar; Stage 2 lockout floor 4.00 bar). "
            f"Operator note: {context_note}. Set vendor_agent to "
            f"{PARTNER_AGENT_NAME!r}, incident_id to {incident_id!r}, "
            f"breaker_id to {breaker_id!r}, observed_sf6_bar to "
            f"{sf6_pressure_bar:.2f}."
        )
        response = self.client.responses.parse(
            model=self.model,
            instructions=instructions,
            input=prompt,
            text_format=VendorDiagnosticProposal,
            temperature=0.0,
        )
        parsed = response.output_parsed
        if parsed is None:
            raise RuntimeError("Vendor A2A gpt-4.1-mini returned empty proposal")
        usage = getattr(response, "usage", None)
        tokens = int(getattr(usage, "total_tokens", 0) or 0)
        return parsed, tokens


class _HeliosA2ARequestHandler(BaseHTTPRequestHandler):
    """JSON-RPC 2.0 + SSE handler implementing Agent2Agent discovery and tasks."""

    server: _HeliosA2AHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        _ = (format, args)

    def _write_json(self, status_code: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _write_rpc_error(self, status: int, req_id: Any, code: int, msg: str) -> None:
        self._write_json(
            status,
            {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": msg}},
        )

    def _emit_sse(self, event_name: str, payload: dict[str, Any]) -> None:
        chunk = f"event: {event_name}\ndata: {json.dumps(payload)}\n\n".encode("utf-8")
        self.wfile.write(chunk)
        self.wfile.flush()

    def do_GET(self) -> None:  # noqa: N802
        """Expose public A2A Agent Card discovery at /.well-known/agent.json."""
        if self.path == "/.well-known/agent.json":
            self._write_json(200, self.server.agent_card)
            return
        self._write_json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        """Serve authenticated A2A JSON-RPC 2.0 calls at POST /a2a."""
        if self.path != "/a2a":
            self._write_json(404, {"error": "Not found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        body_raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            rpc = json.loads(body_raw)
        except json.JSONDecodeError:
            self._write_rpc_error(400, None, -32700, "Invalid JSON")
            return

        req_id = rpc.get("id")
        if not self.server.verify_bearer(self.headers.get("Authorization")):
            self._write_rpc_error(
                401, req_id, -32001, "Unauthorized: valid Bearer token required"
            )
            return

        method = str(rpc.get("method", ""))
        params = rpc.get("params") or {}
        if method == "tasks/get":
            self._handle_tasks_get(req_id, params)
        elif method == "message/send":
            self._handle_message_send(req_id, params)
        elif method == "message/stream":
            self._handle_message_stream(req_id, params)
        else:
            self._write_rpc_error(400, req_id, -32601, f"Unknown method: {method}")

    def _extract_inputs(
        self, params: dict[str, Any]
    ) -> tuple[str, str, str, float, str]:
        task_id = str(params.get("taskId") or f"a2a-task-{int(time.time())}")
        meta = params.get("metadata") or {}
        incident_id = str(meta.get("incident_id", "INC-EAST04-A2A"))
        breaker_id = str(meta.get("breaker_id", "BRK-E04-12"))
        sf6_bar = float(meta.get("sf6_pressure_bar", 4.18))
        parts = (params.get("message") or {}).get("parts") or []
        note = str(parts[0].get("text")) if parts and isinstance(parts[0], dict) else ""
        return task_id, incident_id, breaker_id, sf6_bar, note or "Inspect SF6 drop."

    def _store_task(
        self,
        task_id: str,
        state: str,
        history: list[str],
        proposal: VendorDiagnosticProposal | None,
        tokens: int,
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "id": task_id,
            "status": {
                "state": state,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            "stateHistory": list(history),
            "model": self.server.model,
            "tokensUsed": tokens,
            "artifacts": [proposal.model_dump()] if proposal else [],
        }
        with self.server.lock:
            self.server.tasks[task_id] = record
        return record

    def _handle_tasks_get(self, req_id: Any, params: dict[str, Any]) -> None:
        task_id = str(params.get("id", ""))
        with self.server.lock:
            record = self.server.tasks.get(task_id)
        if not record:
            self._write_rpc_error(404, req_id, -32004, "Task not found")
            return
        self._write_json(200, {"jsonrpc": "2.0", "id": req_id, "result": record})

    def _handle_message_send(self, req_id: Any, params: dict[str, Any]) -> None:
        task_id, inc_id, brk_id, sf6_bar, note = self._extract_inputs(params)
        history = ["submitted", "working"]
        self._store_task(task_id, "working", history, None, 0)
        proposal, tokens = self.server.run_vendor_diagnosis(
            inc_id, brk_id, sf6_bar, note
        )
        history.append("completed")
        record = self._store_task(task_id, "completed", history, proposal, tokens)
        self._write_json(200, {"jsonrpc": "2.0", "id": req_id, "result": record})

    def _handle_message_stream(self, req_id: Any, params: dict[str, Any]) -> None:
        task_id, inc_id, brk_id, sf6_bar, note = self._extract_inputs(params)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        history: list[str] = []
        for state in ("submitted", "working"):
            history.append(state)
            self._store_task(task_id, state, history, None, 0)
            frame = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"id": task_id, "state": state},
            }
            self._emit_sse("status", frame)

        proposal, tokens = self.server.run_vendor_diagnosis(
            inc_id, brk_id, sf6_bar, note
        )
        history.append("completed")
        record = self._store_task(task_id, "completed", history, proposal, tokens)
        done_frame = {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"id": task_id, "state": "completed", "task": record},
        }
        self._emit_sse("status", done_frame)


class HeliosA2AServerContext:
    """Context manager running Helios A2A HTTP server with guaranteed cleanup."""

    def __init__(
        self,
        host: str = A2A_HOST,
        port: int = A2A_PORT,
        bearer_token: str | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self._bearer_token = bearer_token or secrets.token_urlsafe(24)
        self._httpd: _HeliosA2AHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def bearer_header(self) -> dict[str, str]:
        """Return Authorization header without printing or logging the secret."""
        return {"Authorization": f"Bearer {self._bearer_token}"}

    def leak_guard_token(self) -> str:
        """Expose ephemeral token strictly to outbound artifact leak scanners."""
        return self._bearer_token

    def __enter__(self) -> HeliosA2AServerContext:
        self._httpd = _HeliosA2AHTTPServer(
            (self.host, self.port), bearer_token=self._bearer_token
        )
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.1},
            name="helios-a2a-server",
            daemon=True,
        )
        self._thread.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        _ = (exc_type, exc_val, exc_tb)
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
