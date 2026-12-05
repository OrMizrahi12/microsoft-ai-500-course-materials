"""Lesson 4.3: Live Azure API Management AI Gateway Federated MCP Client."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel

MCP_PROTOCOL_VERSION = "2025-03-26"
AUDIT_PATH = Path("artifacts/apim-gateway-audit.json")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")
GUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
SECRET_MARKERS = (
    "Ocp-Apim-Subscription-Key",
    "AccountKey=",
    "SharedAccessSignature=",
    "sig=",
    "?code=",
    "&code=",
    "x-functions-key",
    "Bearer ",
)


def assert_gateway_only_url(url: str, gateway_host: str) -> None:
    """Enforce that every runtime call traverses APIM with zero query secrets."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != gateway_host:
        raise ValueError(f"Blocked non-gateway host: {parts.netloc}")
    if "azurewebsites.net" in url or parts.query:
        raise ValueError("Direct backend URLs and query secrets are forbidden")


def save_checked_json(path: Path, text: str, runtime_secret: str) -> None:
    """Write audit JSON only after proving zero secrets, PII, or GUIDs."""
    for label, pattern in (("email", EMAIL_RE), ("phone", PHONE_RE), ("guid", GUID_RE)):
        if pattern.search(text):
            raise ValueError(f"Refusing to write {path}: detected {label}")
    for marker in SECRET_MARKERS:
        if marker.lower() in text.lower():
            raise ValueError(f"Refusing to write {path}: detected {marker}")
    if runtime_secret and runtime_secret in text:
        raise ValueError(f"Refusing to write {path}: detected subscription key")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")


class ApimGatewayAudit(BaseModel):
    """Single-screen 21-line audit proving live APIM AI Gateway governance."""

    lesson: str
    apim_gateway_host: str
    apim_sku: str
    credential_offload_mode: str
    client_backend_keys_held: int
    mcp_discovered_tools: int
    mcp_breaker_reading: str
    itsm_v1_deprecation_header: str
    itsm_v1_successor_header: str
    diag_destructive_mcp_http: int
    diag_itsm_dispatch_http: int
    protection_itsm_v2_http: int
    protection_itsm_ticket: str
    rate_limit_quota: str
    rate_limit_burst_http: int
    rate_limit_retry_after_s: int
    foundry_model_and_calls: str
    foundry_outputs: str
    secret_leaks_detected: int


class ApimFederatedMcpClient:
    """Federated MCP & ITSM client talking exclusively to Azure API Management."""

    def __init__(self, gateway_url: str, subscription_key: str) -> None:
        self.gateway_url = gateway_url.rstrip("/")
        self.gateway_host = urlsplit(self.gateway_url).netloc
        self._subscription_key = subscription_key
        assert_gateway_only_url(f"{self.gateway_url}/mcp", self.gateway_host)

    def _post_json(
        self,
        route: str,
        payload: dict[str, Any],
        agent_role: str,
        rate_key: str | None = None,
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        url = f"{self.gateway_url}{route}"
        assert_gateway_only_url(url, self.gateway_host)
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Ocp-Apim-Subscription-Key": self._subscription_key,
            "X-Agent-Role": agent_role,
        }
        if rate_key:
            headers["X-Rate-Key"] = rate_key
        req = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                body = json.loads(raw) if raw.strip() else {}
                return resp.status, body, hdrs
        except HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            hdrs = {k.lower(): v for k, v in exc.headers.items()}
            try:
                body = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError:
                body = {"raw_error": raw[:200]}
            return exc.code, body, hdrs

    def mcp_rpc(
        self,
        method: str,
        params: dict[str, Any],
        agent_role: str,
        rpc_id: int = 1,
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        payload = {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "method": method,
            "params": params,
        }
        return self._post_json("/mcp", payload, agent_role=agent_role)

    def dispatch_itsm(
        self,
        version: str,
        ticket_payload: dict[str, Any],
        agent_role: str,
        rate_key: str,
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        return self._post_json(
            f"/itsm/{version}/dispatch",
            ticket_payload,
            agent_role=agent_role,
            rate_key=rate_key,
        )


def build_foundry_openai_client() -> tuple[OpenAI, str]:
    """Authenticate keyless to Microsoft Foundry v2 Responses API via Entra ID."""
    project_endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"].rstrip("/")
    model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")
    host = urlsplit(project_endpoint).netloc.replace(
        ".services.ai.azure.com", ".openai.azure.com"
    )
    token_provider = get_bearer_token_provider(
        DefaultAzureCredential(exclude_managed_identity_credential=True),
        "https://cognitiveservices.azure.com/.default",
    )
    client = OpenAI(
        base_url=f"https://{host}/openai/v1/",
        api_key=token_provider,
    )
    return client, model


def build_federated_foundry_tools(mcp_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert APIM-discovered MCP tools plus /itsm/v2/dispatch into strict schemas."""
    tools: list[dict[str, Any]] = []
    for item in mcp_tools:
        schema = dict(item.get("inputSchema", {}))
        schema["additionalProperties"] = False
        tools.append(
            {
                "type": "function",
                "name": item["name"],
                "description": item["description"],
                "parameters": schema,
                "strict": True,
            }
        )
    tools.append(
        {
            "type": "function",
            "name": "create_itsm_dispatch_ticket",
            "description": "Dispatch an ITSM ticket via APIM /itsm/v2/dispatch.",
            "parameters": {
                "type": "object",
                "properties": {
                    "substation_id": {"type": "string"},
                    "breaker_id": {"type": "string"},
                    "severity": {"type": "string"},
                    "summary": {"type": "string"},
                },
                "required": ["substation_id", "breaker_id", "severity", "summary"],
                "additionalProperties": False,
            },
            "strict": True,
        }
    )
    return tools


def run_foundry_agent_via_apim(
    apim: ApimFederatedMcpClient,
    foundry_tools: list[dict[str, Any]],
    run_id: str,
) -> dict[str, Any]:
    """Run live Foundry v2 gpt-4.1 orchestrating all calls strictly through APIM."""
    client, model = build_foundry_openai_client()
    prompt = (
        "Incident alert on substation EAST-04: execute all three federated APIM "
        "steps in order. First call get_substation_breaker_state for EAST-04. "
        "Second call issue_grid_isolation_advisory for EAST-04 and BRK-E04-12 "
        "with reason SF6 stage 1 pressure drop. Third call "
        "create_itsm_dispatch_ticket for EAST-04, BRK-E04-12, severity P1, "
        "and a one-sentence summary citing the advisory ID. Reply concisely."
    )
    response = client.responses.create(
        model=model,
        instructions=(
            "You are Meridian OpsGrid grid-protection-agent operating behind "
            "Azure API Management AI Gateway. Call every required tool."
        ),
        input=prompt,
        tools=foundry_tools,
    )
    mcp_calls = 0
    itsm_calls = 0
    advisory_id = ""
    ticket_id = ""
    rpc_seq = 100

    for _ in range(6):
        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            break
        outputs: list[dict[str, Any]] = []
        for call in calls:
            args = json.loads(call.arguments)
            if call.name == "create_itsm_dispatch_ticket":
                status, data, _ = apim.dispatch_itsm(
                    "v2",
                    args,
                    agent_role="grid-protection-agent",
                    rate_key=f"foundry-agent-{run_id}",
                )
                assert status == 200, f"Foundry ITSM v2 failed: {status} {data}"
                itsm_calls += 1
                ticket_id = str(data.get("ticket_id", ""))
                result_payload = data
            else:
                rpc_seq += 1
                status, rpc_resp, _ = apim.mcp_rpc(
                    "tools/call",
                    {"name": call.name, "arguments": args},
                    agent_role="grid-protection-agent",
                    rpc_id=rpc_seq,
                )
                assert status == 200, f"Foundry MCP call failed: {status} {rpc_resp}"
                mcp_calls += 1
                text_out = rpc_resp["result"]["content"][0]["text"]
                result_payload = json.loads(text_out)
                if "advisory_id" in result_payload:
                    advisory_id = str(result_payload["advisory_id"])
            outputs.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(result_payload),
                }
            )
        response = client.responses.create(
            model=model,
            previous_response_id=response.id,
            input=outputs,
            tools=foundry_tools,
        )

    assert mcp_calls == 2 and itsm_calls == 1, f"Unexpected calls: {mcp_calls}/{itsm_calls}"
    assert advisory_id.startswith("ADV-EAST-04-"), f"Missing advisory: {advisory_id}"
    assert ticket_id == "INC-EAST-04-8842", f"Missing ticket: {ticket_id}"
    return {
        "model": model,
        "mcp_calls": mcp_calls,
        "itsm_calls": itsm_calls,
        "total_calls": mcp_calls + itsm_calls,
        "advisory_id": advisory_id,
        "ticket_id": ticket_id,
    }


def main() -> None:
    load_dotenv()
    t0 = time.perf_counter()
    run_id = str(int(time.time()))

    gateway_url = os.environ["APIM_GATEWAY_URL"]
    subscription_key = os.environ["APIM_SUBSCRIPTION_KEY"]
    apim_sku = os.environ.get("APIM_SKU_NAME", "BasicV2")
    apim = ApimFederatedMcpClient(gateway_url=gateway_url, subscription_key=subscription_key)

    # [1/4] Federated Discovery, Credential Offloading & v1->v2 Semantic Governance
    st_init, init_body, init_hdrs = apim.mcp_rpc(
        "initialize",
        {"protocolVersion": MCP_PROTOCOL_VERSION},
        agent_role="diagnostics-specialist",
        rpc_id=1,
    )
    assert st_init == 200, f"MCP initialize failed: {st_init} {init_body}"
    offload_mode = init_hdrs.get("x-credential-offload", "apim-named-value")

    st_list, list_body, _ = apim.mcp_rpc(
        "tools/list", {}, agent_role="diagnostics-specialist", rpc_id=2
    )
    assert st_list == 200, f"MCP tools/list failed: {st_list}"
    mcp_tools = list_body["result"]["tools"]
    assert len(mcp_tools) == 2

    st_read, read_body, _ = apim.mcp_rpc(
        "tools/call",
        {"name": "get_substation_breaker_state", "arguments": {"substation_id": "EAST-04"}},
        agent_role="diagnostics-specialist",
        rpc_id=3,
    )
    assert st_read == 200, f"Read-only MCP tool failed: {st_read} {read_body}"
    breaker_data = json.loads(read_body["result"]["content"][0]["text"])
    breaker_reading = f"{breaker_data["sf6_pressure_bar"]} bar"

    sample_ticket = {
        "substation_id": "EAST-04",
        "breaker_id": "BRK-E04-12",
        "severity": "P1",
        "summary": "SF6 stage 1 pressure drop verified via APIM gateway",
    }
    st_v1, _, v1_hdrs = apim.dispatch_itsm(
        "v1",
        sample_ticket,
        agent_role="grid-protection-agent",
        rate_key=f"ver-check-{run_id}",
    )
    assert st_v1 == 200, f"v1 deprecation check failed: {st_v1}"
    deprecation_hdr = v1_hdrs.get("deprecation", "")
    successor_hdr = v1_hdrs.get("x-successor-version", "")
    assert deprecation_hdr.lower() == "true", f"Missing Deprecation header: {v1_hdrs}"
    assert successor_hdr == "/itsm/v2/dispatch", f"Missing successor header: {v1_hdrs}"

    # [2/4] Per-Agent Allow-List & Destructive-Tool Deny-List Enforcement
    st_deny_mcp, _, _ = apim.mcp_rpc(
        "tools/call",
        {
            "name": "issue_grid_isolation_advisory",
            "arguments": {
                "substation_id": "EAST-04",
                "breaker_id": "BRK-E04-12",
                "reason": "Unauthorized diagnostics specialist attempt",
            },
        },
        agent_role="diagnostics-specialist",
        rpc_id=4,
    )
    assert st_deny_mcp == 403, f"Expected APIM 403 on destructive MCP tool, got {st_deny_mcp}"

    st_deny_itsm, _, _ = apim.dispatch_itsm(
        "v2",
        sample_ticket,
        agent_role="diagnostics-specialist",
        rate_key=f"diag-deny-{run_id}",
    )
    assert st_deny_itsm == 403, f"Expected APIM 403 on ITSM route, got {st_deny_itsm}"

    st_allow_itsm, allow_body, v2_hdrs = apim.dispatch_itsm(
        "v2",
        sample_ticket,
        agent_role="grid-protection-agent",
        rate_key=f"prot-allow-{run_id}",
    )
    assert st_allow_itsm == 200 and v2_hdrs.get("x-tool-version") == "v2"
    direct_ticket_id = str(allow_body["ticket_id"])
    assert direct_ticket_id == "INC-EAST-04-8842"

    # [3/4] APIM Rate Limiting (HTTP 429) & Live Foundry v2 gpt-4.1 Execution
    burst_key = f"burst-probe-{run_id}"
    burst_status = 0
    burst_hit_call = 0
    retry_after_s = 0
    for attempt in range(1, 9):
        st_b, _, b_hdrs = apim.dispatch_itsm(
            "v2",
            sample_ticket,
            agent_role="grid-protection-agent",
            rate_key=burst_key,
        )
        if st_b == 429:
            burst_status = st_b
            burst_hit_call = attempt
            retry_after_s = int(b_hdrs.get("retry-after", "60"))
            break
        assert st_b == 200, f"Unexpected burst status on call {attempt}: {st_b}"
    assert burst_status == 429, f"Expected APIM HTTP 429 during burst, got {burst_status}"

    foundry_tools = build_federated_foundry_tools(mcp_tools)
    agent_run = run_foundry_agent_via_apim(apim, foundry_tools, run_id=run_id)

    # [4/4] Single-Screen 21-Line Audit Artifact & Secret Hygiene Check
    audit = ApimGatewayAudit(
        lesson="04-03-azure-api-management-ai-gateway-federated-mcp",
        apim_gateway_host=apim.gateway_host,
        apim_sku=apim_sku,
        credential_offload_mode=offload_mode,
        client_backend_keys_held=0,
        mcp_discovered_tools=len(mcp_tools),
        mcp_breaker_reading=breaker_reading,
        itsm_v1_deprecation_header=deprecation_hdr,
        itsm_v1_successor_header=successor_hdr,
        diag_destructive_mcp_http=st_deny_mcp,
        diag_itsm_dispatch_http=st_deny_itsm,
        protection_itsm_v2_http=st_allow_itsm,
        protection_itsm_ticket=direct_ticket_id,
        rate_limit_quota="3 calls / 60s per X-Rate-Key",
        rate_limit_burst_http=burst_status,
        rate_limit_retry_after_s=retry_after_s,
        foundry_model_and_calls=(
            f"{agent_run["model"]} ({agent_run["total_calls"]} APIM calls: "
            f"{agent_run["mcp_calls"]} /mcp + {agent_run["itsm_calls"]} /itsm/v2)"
        ),
        foundry_outputs=f"{agent_run["advisory_id"]} + {agent_run["ticket_id"]}",
        secret_leaks_detected=0,
    )
    save_checked_json(
        AUDIT_PATH,
        json.dumps(audit.model_dump(), indent=2),
        runtime_secret=subscription_key,
    )

    elapsed_s = time.perf_counter() - t0
    print(f"MERIDIAN OPSGRID - APIM AI GATEWAY FEDERATED MCP ({elapsed_s:.1f}s)")
    print("[1/4] Federated Discovery, Credential Offload & v1->v2 Governance")
    print(f"  Gateway:   {apim.gateway_host} ({apim_sku}, 0 backend keys)")
    print(f"  MCP Live:  tools={len(mcp_tools)} | breaker={breaker_reading} | offload={offload_mode}")
    print(f"  Version:   /itsm/v1/dispatch -> Deprecation={deprecation_hdr} -> {successor_hdr}")
    print("[2/4] Per-Agent Allow-List & Destructive-Tool Deny-List (APIM Policy)")
    print(f"  Diag->Adv: POST /mcp issue_grid_isolation_advisory -> APIM HTTP {st_deny_mcp}")
    print(f"  Diag->Ops: POST /itsm/v2/dispatch (diagnostics)    -> APIM HTTP {st_deny_itsm}")
    print(f"  Prot->Ops: POST /itsm/v2/dispatch (protection)     -> HTTP {st_allow_itsm} {direct_ticket_id}")
    print("[3/4] APIM Rate Limiting (429) & Live Foundry v2 gpt-4.1 Federation")
    print(f"  RateLimit: 3/60s burst -> call #{burst_hit_call} APIM HTTP {burst_status} (Retry-After={retry_after_s}s)")
    print(f"  Agent Run: {agent_run["total_calls"]} live APIM calls (2 /mcp + 1 /itsm/v2) via {agent_run["model"]}")
    print(f"  Outputs:   {agent_run["advisory_id"]} + {agent_run["ticket_id"]} (zero direct hosts)")
    print("[4/4] Audit Artifact & Zero-Secret Hygiene Verification")
    print("  Audit:     artifacts/apim-gateway-audit.json (0 leaks, 0 GUIDs)")
    print("  Security:  APIM Named Values | Managed Identity | zero backend keys")
    print("APIM AI GATEWAY PASSED: FEDERATED MCP + 403 POLICY + 429 LIMIT + GPT-4.1")


if __name__ == "__main__":
    main()
