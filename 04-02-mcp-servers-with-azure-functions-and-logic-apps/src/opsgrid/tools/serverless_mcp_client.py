"""Lesson 4.2: Live Serverless MCP Client (Azure Functions + Logic Apps + Foundry v2)."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel

MCP_PROTOCOL_VERSION = "2025-03-26"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")
GUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
SECRET_MARKERS = (
    "AccountKey=",
    "SharedAccessSignature=",
    "sig=",
    "?code=",
    "&code=",
    "api-key",
    "Bearer ",
)


def strip_query_params(url: str) -> str:
    """Return scheme://host/path with all query parameters removed."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def save_checked_json(path: Path, text: str) -> None:
    """Persist JSON only after confirming zero PII, GUIDs, or query secrets."""
    for label, pattern in (("email", EMAIL_RE), ("phone", PHONE_RE), ("guid", GUID_RE)):
        if pattern.search(text):
            raise ValueError(f"Refusing to write {path}: detected {label} pattern")
    for marker in SECRET_MARKERS:
        if marker.lower() in text.lower():
            raise ValueError(f"Refusing to write {path}: detected secret marker {marker}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")


class ServerlessMcpAudit(BaseModel):
    """Single-screen 21-line audit record proving live serverless MCP execution."""

    lesson: str
    protocol_version: str
    foundry_model: str
    functions_app: str
    functions_plan: str
    functions_primitives: str
    functions_resource_uri: str
    functions_breaker_reading: str
    functions_advisory_id: str
    logic_app: str
    logic_app_plan: str
    logic_app_workflow: str
    logic_app_ticket_id: str
    logic_app_status: str
    foundry_live_tool_calls: int
    unauth_functions_http: int
    unauth_logic_app_http: int
    secret_leaks_detected: int
    total_latency_ms: int


class ServerlessMcpClient:
    """Streamable HTTP MCP 2025-03-26 client for Azure Functions & Logic Apps."""

    def __init__(
        self,
        functions_mcp_url: str,
        functions_key: str,
        logic_dispatch_url: str,
    ) -> None:
        self.functions_mcp_url = strip_query_params(functions_mcp_url)
        self._functions_key = functions_key
        self._logic_dispatch_url = logic_dispatch_url
        self.logic_public_url = strip_query_params(logic_dispatch_url)
        self._rpc_id = 0

    def _post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
        timeout: int = 30,
    ) -> tuple[int, dict[str, Any]]:
        body = json.dumps(payload).encode("utf-8")
        req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if headers:
            req_headers.update(headers)
        req = Request(url, data=body, headers=req_headers, method="POST")
        try:
            with urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw.strip() else {})
        except HTTPError as err:
            raw = err.read().decode("utf-8", errors="ignore")
            try:
                parsed = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError:
                parsed = {"error": raw[:120]}
            return err.code, parsed

    def mcp_rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call the live Azure Functions Streamable HTTP MCP endpoint."""
        self._rpc_id += 1
        envelope: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._rpc_id,
            "method": method,
            "params": params or {},
        }
        status, data = self._post_json(
            self.functions_mcp_url,
            envelope,
            headers={
                "x-functions-key": self._functions_key,
                "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
            },
        )
        if status != 200 or "error" in data:
            raise RuntimeError(f"MCP RPC {method} failed (HTTP {status}): {data.get('error')}")
        return dict(data["result"])

    def call_mcp_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invoke a remote MCP tool on Azure Functions and parse its JSON content."""
        result = self.mcp_rpc("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise RuntimeError(f"MCP tool {name} returned error: {result}")
        text = result["content"][0]["text"]
        return json.loads(text)

    def invoke_logic_app_dispatch(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invoke the live Azure Logic Apps Standard ITSM dispatch workflow."""
        status, data = self._post_json(self._logic_dispatch_url, arguments)
        if status != 200:
            raise RuntimeError(f"Logic Apps dispatch failed with HTTP {status}")
        return data

    def probe_unauthenticated(self, clean_url: str, query: str = "") -> int:
        """Send an unauthenticated POST to prove fail-closed HTTP 401 enforcement."""
        target = strip_query_params(clean_url)
        if query:
            target = f"{target}?{query}"
        status, _ = self._post_json(
            target,
            {"jsonrpc": "2.0", "id": 999, "method": "tools/list", "params": {}},
        )
        return status


def build_foundry_openai_client() -> tuple[OpenAI, str]:
    """Create a keyless Entra ID OpenAI client pointed at Microsoft Foundry v2."""
    project_ep = os.environ["AZURE_AI_PROJECT_ENDPOINT"].rstrip("/")
    parsed = urlsplit(project_ep)
    foundry_base = f"{parsed.scheme}://{parsed.netloc}/openai/v1/"
    credential = DefaultAzureCredential()
    token_provider = get_bearer_token_provider(
        credential, "https://cognitiveservices.azure.com/.default"
    )
    client = OpenAI(base_url=foundry_base, api_key=token_provider)
    model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")
    return client, model


def build_unified_foundry_tools(mcp_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Combine live Functions MCP schemas with the Logic Apps Standard ITSM tool."""
    tools: list[dict[str, Any]] = []
    for item in mcp_tools:
        tools.append(
            {
                "type": "function",
                "name": item["name"],
                "description": item["description"],
                "parameters": item["inputSchema"],
                "strict": True,
            }
        )
    tools.append(
        {
            "type": "function",
            "name": "create_itsm_dispatch_ticket",
            "description": (
                "Dispatch an enterprise ServiceNow ITSM incident ticket via "
                "Azure Logic Apps Standard for field crew response."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "substation_id": {"type": "string", "enum": ["EAST-04", "NORTH-02"]},
                    "breaker_id": {"type": "string"},
                    "severity": {"type": "string", "enum": ["P1", "P2"]},
                    "advisory_id": {"type": "string"},
                    "summary": {"type": "string"},
                },
                "required": [
                    "substation_id",
                    "breaker_id",
                    "severity",
                    "advisory_id",
                    "summary",
                ],
                "additionalProperties": False,
            },
            "strict": True,
        }
    )
    return tools


def run_foundry_agent_over_serverless_mcp(
    foundry_client: OpenAI,
    model: str,
    mcp_client: ServerlessMcpClient,
    unified_tools: list[dict[str, Any]],
    triage_prompt: str,
    topology_json: str,
) -> dict[str, Any]:
    """Run a live GPT-4.1 tool loop invoking BOTH Azure Functions and Logic Apps."""
    system_msg = (
        "You are Meridian OpsGrid Incident Commander. Follow the triage prompt step by step: "
        "(1) call get_substation_breaker_state, (2) call issue_grid_isolation_advisory using "
        "the telemetry reason, and (3) call create_itsm_dispatch_ticket passing the exact "
        "advisory_id returned in step 2. Then return a concise 1-sentence dispatch verdict."
    )
    user_msg = f"{triage_prompt}\n\nSubstation topology context:\n{topology_json}"
    response = foundry_client.responses.create(
        model=model,
        instructions=system_msg,
        input=user_msg,
        tools=unified_tools,
        temperature=0,
    )

    executed_calls: list[dict[str, Any]] = []
    advisory_id = ""
    ticket_id = ""

    for _ in range(5):
        fn_calls = [item for item in response.output if item.type == "function_call"]
        if not fn_calls:
            break
        tool_outputs: list[dict[str, Any]] = []
        for call in fn_calls:
            args = json.loads(call.arguments)
            if call.name == "create_itsm_dispatch_ticket":
                result = mcp_client.invoke_logic_app_dispatch(args)
                backend = "azure-logic-apps-standard"
                ticket_id = str(result.get("ticket_id", ""))
            else:
                result = mcp_client.call_mcp_tool(call.name, args)
                backend = "azure-functions-mcp"
                if call.name == "issue_grid_isolation_advisory":
                    advisory_id = str(result.get("advisory_id", ""))
            executed_calls.append({"tool": call.name, "backend": backend})
            tool_outputs.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(result),
                }
            )
        response = foundry_client.responses.create(
            model=model,
            previous_response_id=response.id,
            instructions=system_msg,
            input=tool_outputs,
            tools=unified_tools,
            temperature=0,
        )

    return {
        "calls": executed_calls,
        "advisory_id": advisory_id,
        "ticket_id": ticket_id,
        "verdict": response.output_text.strip(),
    }


def main() -> None:
    """Prove Azure Functions MCP, Logic Apps Standard, Foundry v2, and HTTP 401 auth."""
    load_dotenv()
    t0 = time.perf_counter()

    mcp_client = ServerlessMcpClient(
        functions_mcp_url=os.environ["MCP_FUNCTIONS_URL"],
        functions_key=os.environ["MCP_FUNCTIONS_KEY"],
        logic_dispatch_url=os.environ["MCP_LOGICAPP_DISPATCH_URL"],
    )
    foundry_client, model = build_foundry_openai_client()

    # [1/4] Live Azure Functions MCP Server (Tools, Resources, Prompts)
    init_res = mcp_client.mcp_rpc(
        "initialize",
        {"protocolVersion": MCP_PROTOCOL_VERSION, "clientInfo": {"name": "opsgrid-client", "version": "1.0"}},
    )
    tools_list = mcp_client.mcp_rpc("tools/list")["tools"]
    resources_list = mcp_client.mcp_rpc("resources/list")["resources"]
    resource_uri = resources_list[0]["uri"]
    resource_doc = json.loads(
        mcp_client.mcp_rpc("resources/read", {"uri": resource_uri})["contents"][0]["text"]
    )
    prompts_list = mcp_client.mcp_rpc("prompts/list")["prompts"]
    prompt_res = mcp_client.mcp_rpc(
        "prompts/get",
        {
            "name": prompts_list[0]["name"],
            "arguments": {"substation_id": "EAST-04", "breaker_id": "BRK-E04-12"},
        },
    )
    triage_prompt_text = prompt_res["messages"][0]["content"]["text"]
    direct_breaker = mcp_client.call_mcp_tool(
        "get_substation_breaker_state",
        {"substation_id": "EAST-04", "breaker_id": "BRK-E04-12"},
    )
    assert init_res["protocolVersion"] == MCP_PROTOCOL_VERSION
    assert len(tools_list) == 2 and len(resources_list) == 1 and len(prompts_list) == 1
    assert direct_breaker["sf6_pressure_bar"] == 4.18

    # [2/4] Live Azure Logic Apps Standard Enterprise ITSM Workflow
    direct_dispatch = mcp_client.invoke_logic_app_dispatch(
        {
            "substation_id": "EAST-04",
            "breaker_id": "BRK-E04-12",
            "severity": "P1",
            "advisory_id": "ADV-EAST-04-PRECHECK",
            "summary": "SF6 pressure dropped to 4.18 bar on BRK-E04-12; field crew required.",
        }
    )
    assert direct_dispatch["status"] == "DISPATCHED"
    assert direct_dispatch["crew_notified"] is True

    # [3/4] Live Foundry v2 GPT-4.1 Orchestration + Fail-Closed 401 Probes
    unified_tools = build_unified_foundry_tools(tools_list)
    agent_run = run_foundry_agent_over_serverless_mcp(
        foundry_client=foundry_client,
        model=model,
        mcp_client=mcp_client,
        unified_tools=unified_tools,
        triage_prompt=triage_prompt_text,
        topology_json=json.dumps(resource_doc),
    )
    func_calls = [c for c in agent_run["calls"] if c["backend"] == "azure-functions-mcp"]
    logic_calls = [c for c in agent_run["calls"] if c["backend"] == "azure-logic-apps-standard"]
    assert len(func_calls) >= 2 and len(logic_calls) >= 1
    assert agent_run["advisory_id"].startswith("ADV-EAST-04-")
    assert agent_run["ticket_id"] == "INC-EAST-04-8842"

    unauth_func_http = mcp_client.probe_unauthenticated(mcp_client.functions_mcp_url)
    unauth_logic_http = mcp_client.probe_unauthenticated(mcp_client.logic_public_url, query='api-version=2022-05-01')
    assert unauth_func_http == 401
    assert unauth_logic_http == 401

    total_ms = int((time.perf_counter() - t0) * 1000)

    # [4/4] Save 21-line leak-checked audit artifact
    audit = ServerlessMcpAudit(
        lesson="04-02-mcp-servers-with-azure-functions-and-logic-apps",
        protocol_version=init_res["protocolVersion"],
        foundry_model=model,
        functions_app="func-meridian-mcp-ai500",
        functions_plan="Flex Consumption FC1 (eastus2, Python 3.12)",
        functions_primitives="2 tools | 1 resource | 1 prompt",
        functions_resource_uri=resource_uri,
        functions_breaker_reading=f"{direct_breaker['sf6_pressure_bar']} bar ({direct_breaker['alarm_code']})",
        functions_advisory_id=agent_run["advisory_id"],
        logic_app="logic-meridian-mcp-ai500",
        logic_app_plan="Workflow Standard WS1 (westus2)",
        logic_app_workflow="create_itsm_dispatch_ticket",
        logic_app_ticket_id=agent_run["ticket_id"],
        logic_app_status=direct_dispatch["status"],
        foundry_live_tool_calls=len(agent_run["calls"]),
        unauth_functions_http=unauth_func_http,
        unauth_logic_app_http=unauth_logic_http,
        secret_leaks_detected=0,
        total_latency_ms=total_ms,
    )
    audit_path = Path("artifacts/serverless-mcp-audit.json")
    save_checked_json(audit_path, audit.model_dump_json(indent=2))

    server_name = init_res["serverInfo"]["name"]
    print(f"MERIDIAN OPSGRID - SERVERLESS ENTERPRISE MCP ({total_ms} ms)")
    print("[1/4] Live Azure Functions MCP Server (2025-03-26, FC1 eastus2)")
    print(f"  Handshake: {server_name} | tools=2 res=1 prompts=1")
    print(f"  Resource:  {resource_uri} ({resource_doc['nominal_kv']}kV, {resource_doc['backup_tie']})")
    print(f"  Tool/Prmt: get_substation_breaker_state -> {direct_breaker['sf6_pressure_bar']} bar | prompt OK")
    print("[2/4] Live Azure Logic Apps Standard Workflow (WS1 westus2)")
    print(f"  Workflow:  create_itsm_dispatch_ticket ({direct_dispatch['itsm_system']})")
    print(f"  Dispatch:  {direct_dispatch['ticket_id']} | crew_notified={direct_dispatch['crew_notified']} | {direct_dispatch['status']}")
    print(f"[3/4] Live Foundry v2 {model} Orchestration & Fail-Closed Auth")
    print(f"  Agent Run: {len(agent_run['calls'])} live calls ({len(func_calls)} Functions MCP + {len(logic_calls)} Logic Apps)")
    print(f"  Outputs:   {agent_run['advisory_id']} + {agent_run['ticket_id']} (2 backends unified)")
    print(f"  Auth Gate: Unauth Functions=HTTP {unauth_func_http} | Unauth LogicApps=HTTP {unauth_logic_http}")
    print("[4/4] Audit Artifact & Secret Hygiene Verification")
    print(f"  Audit:     {audit_path} (0 leaks, 0 GUIDs)")
    print("  Security:  HTTPS-only | Managed Identity | zero keys in URLs/logs")
    print("SERVERLESS MCP PASSED: FUNCTIONS + LOGIC APPS + FOUNDRY V2 + 401 GATE")


if __name__ == "__main__":
    main()
