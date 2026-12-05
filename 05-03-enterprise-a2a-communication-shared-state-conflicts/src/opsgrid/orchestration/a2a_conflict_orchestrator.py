"""Lesson 5.3: Live A2A + MCP + Cosmos DB ETag Conflict Resolution Suite."""
from __future__ import annotations

import json
import os
import re
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
import yaml
from azure.core import MatchConditions
from azure.cosmos import CosmosClient, exceptions
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field

from opsgrid.orchestration.a2a_partner_server import (
    A2A_HOST,
    A2A_PORT,
    PARTNER_AGENT_NAME,
    PARTNER_SKILL_ID,
    HeliosA2AServerContext,
    VendorDiagnosticProposal,
)
from opsgrid.tools.apim_federated_client import (
    MCP_PROTOCOL_VERSION,
    ApimFederatedMcpClient,
)

SPEC_PATH = Path("architecture/a2a-shared-state-spec.yaml")
AUDIT_PATH = Path("artifacts/a2a-conflict-audit.json")
SHARED_DOC_ID = "shared-inc-east04-a2a"
PARTITION_KEY = "meridian-east"
INCIDENT_ID = "INC-EAST04-A2A"
BREAKER_ID = "BRK-E04-12"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")
GUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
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


class ConflictAuditEntry(BaseModel):
    """Immutable conflict audit record appended to Cosmos DB shared state."""

    model_config = ConfigDict(extra="forbid")

    audit_id: str
    detected_at: str
    stale_http_status: int
    meridian_proposal: str
    helios_proposal: str
    tier1_rule_id: str
    tier2_arbitration_model: str
    winning_action: str
    rationale: str


class SharedIncidentState(BaseModel):
    """Distributed Cosmos DB shared state document guarded by _etag."""

    model_config = ConfigDict(extra="forbid")

    id: str
    tenantId: str
    memoryType: Literal["shared_a2a_state"] = "shared_a2a_state"
    incidentId: str
    substationId: str
    breakerId: str
    sf6PressureBar: float
    version: int = 1
    status: str
    committedOwner: str
    committedAction: str
    proposals: dict[str, str] = Field(default_factory=dict)
    auditTrail: list[ConflictAuditEntry] = Field(default_factory=list)
    ttl: int = 604800


class ArbitrationVerdict(BaseModel):
    """Structured Tier 2 conflict verdict parsed live via Foundry gpt-4.1."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    tier1_safety_rule_applied: str
    winning_action: Literal["ISOLATE_IMMEDIATE", "DEFER_24H"]
    overridden_action: Literal["ISOLATE_IMMEDIATE", "DEFER_24H"]
    confidence: float = Field(ge=0.0, le=1.0)
    requires_human_escalation: bool
    rationale: str


class EscalationDecision(BaseModel):
    """Tier 3 escalation verdict for P0 energized bus deadlocks."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    severity: Literal["P0_ENERGIZED_BUS"]
    conflicting_actions: list[str]
    blast_radius: str
    status: Literal["HUMAN_ESCALATION_REQUIRED", "AUTO_RESOLVED"]
    autonomous_commit_allowed: bool
    escalation_reason: str


class A2AConflictAudit(BaseModel):
    """Single-screen 21-line leak-free audit artifact for Lesson 5.3."""

    model_config = ConfigDict(extra="forbid")

    lesson: str
    a2a_partner_agent: str
    a2a_discovery_and_skill: str
    a2a_unauth_http_status: int
    a2a_stream_lifecycle: str
    apim_mcp_breaker_reading: str
    cosmos_shared_document: str
    cosmos_etag_progression: str
    cosmos_stale_write_http: int
    conflicting_proposals: str
    tier1_safety_rule: str
    tier2_arbitration_model: str
    resolved_winning_action: str
    cosmos_audit_entries: int
    tier3_p0_deadlock_status: str
    a2a_server_shutdown_clean: bool
    total_live_seconds: float
    total_live_tokens: int
    secret_leaks_detected: int


def mask_etag(raw_etag: str, label: str) -> str:
    """Validate Cosmos _etag presence and emit a GUID-free display label."""
    if not raw_etag or len(raw_etag.strip('"')) < 4:
        raise ValueError(f"Invalid empty Cosmos DB _etag for {label}")
    return label


def save_checked_json(
    path: Path, text: str, runtime_secrets: tuple[str, ...]
) -> None:
    """Write audit JSON only after proving zero secrets, PII, or GUIDs."""
    for label, pattern in (
        ("email", EMAIL_RE),
        ("phone", PHONE_RE),
        ("guid", GUID_RE),
    ):
        if pattern.search(text):
            raise ValueError(f"Refusing to write {path}: detected {label}")
    for marker in SECRET_MARKERS:
        if marker.lower() in text.lower():
            raise ValueError(f"Refusing to write {path}: detected {marker}")
    for secret in runtime_secrets:
        if secret and secret in text:
            raise ValueError(f"Refusing to write {path}: leaked runtime secret")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")


def build_flagship_foundry_client() -> tuple[OpenAI, str]:
    """Authenticate keyless to Microsoft Foundry v2 for gpt-4.1 arbitration."""
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"].rstrip("/")
    model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")
    host = urlsplit(endpoint).netloc.replace(
        ".services.ai.azure.com", ".openai.azure.com"
    )
    token_provider = get_bearer_token_provider(
        DefaultAzureCredential(exclude_managed_identity_credential=True),
        "https://cognitiveservices.azure.com/.default",
    )
    client = OpenAI(base_url=f"https://{host}/openai/v1/", api_key=token_provider)
    return client, model


def verify_port_closed(host: str, port: int) -> bool:
    """Confirm the ephemeral A2A HTTP server exited cleanly with zero orphans."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) != 0


class A2APartnerClient:
    """HTTP client performing A2A Agent Card discovery, auth checks, and SSE."""

    def __init__(self, base_url: str, bearer_header: dict[str, str]) -> None:
        self.base_url = base_url.rstrip("/")
        self._bearer_header = dict(bearer_header)

    def discover_agent_card(self) -> dict[str, Any]:
        """Fetch and validate GET /.well-known/agent.json."""
        resp = httpx.get(f"{self.base_url}/.well-known/agent.json", timeout=10.0)
        resp.raise_for_status()
        card = resp.json()
        assert card["name"] == PARTNER_AGENT_NAME
        assert card["capabilities"]["streaming"] is True
        assert "Bearer" in card["authentication"]["schemes"]
        skill_ids = [s["id"] for s in card["skills"]]
        assert PARTNER_SKILL_ID in skill_ids
        return card

    def probe_unauthenticated_post(self) -> int:
        """Verify fail-closed HTTP 401 when Authorization: Bearer is omitted."""
        payload = {
            "jsonrpc": "2.0",
            "id": "unauth-probe-1",
            "method": "message/send",
            "params": {"taskId": "unauth-test"},
        }
        resp = httpx.post(f"{self.base_url}/a2a", json=payload, timeout=10.0)
        assert resp.status_code == 401, f"Expected 401, got {resp.status_code}"
        return resp.status_code

    def stream_vendor_task(
        self, task_id: str, sf6_pressure_bar: float
    ) -> tuple[list[str], VendorDiagnosticProposal, int]:
        """Stream an authenticated A2A message/stream task via SSE."""
        payload = {
            "jsonrpc": "2.0",
            "id": "stream-1",
            "method": "message/stream",
            "params": {
                "taskId": task_id,
                "metadata": {
                    "incident_id": INCIDENT_ID,
                    "breaker_id": BREAKER_ID,
                    "sf6_pressure_bar": sf6_pressure_bar,
                },
                "message": {
                    "role": "user",
                    "parts": [
                        {
                            "type": "text",
                            "text": (
                                f"APIM MCP read {sf6_pressure_bar:.2f} bar on "
                                f"{BREAKER_ID}. Return Helios warranty verdict."
                            ),
                        }
                    ],
                },
            },
        }
        states: list[str] = []
        final_task: dict[str, Any] = {}
        with httpx.stream(
            "POST",
            f"{self.base_url}/a2a",
            json=payload,
            headers=self._bearer_header,
            timeout=30.0,
        ) as resp:
            resp.raise_for_status()
            for raw_line in resp.iter_lines():
                if not raw_line.startswith("data: "):
                    continue
                event = json.loads(raw_line[len("data: ") :])
                result = event.get("result") or {}
                state = str(result.get("state", ""))
                if state:
                    states.append(state)
                if "task" in result:
                    final_task = result["task"]

        assert states == ["submitted", "working", "completed"], states
        verify_resp = httpx.post(
            f"{self.base_url}/a2a",
            json={
                "jsonrpc": "2.0",
                "id": "get-1",
                "method": "tasks/get",
                "params": {"id": task_id},
            },
            headers=self._bearer_header,
            timeout=10.0,
        )
        verify_resp.raise_for_status()
        stored = verify_resp.json()["result"]
        assert stored["stateHistory"] == ["submitted", "working", "completed"]
        proposal = VendorDiagnosticProposal(**final_task["artifacts"][0])
        tokens = int(final_task.get("tokensUsed", 0))
        return states, proposal, tokens


class CosmosSharedStateStore:
    """Keyless Cosmos DB NoSQL shared-state store with ETag OCC enforcement."""

    def __init__(self, endpoint: str, database: str, container: str) -> None:
        self.account_name = urlsplit(endpoint).netloc.split(".")[0]
        self.credential = DefaultAzureCredential(
            exclude_managed_identity_credential=True
        )
        self.client = CosmosClient(endpoint, credential=self.credential)
        self.container = self.client.get_database_client(
            database
        ).get_container_client(container)

    def reset_shared_state(self, sf6_pressure_bar: float) -> tuple[dict[str, Any], str]:
        """Upsert clean v1 baseline document and return live doc + raw _etag."""
        baseline = SharedIncidentState(
            id=SHARED_DOC_ID,
            tenantId=PARTITION_KEY,
            incidentId=INCIDENT_ID,
            substationId="EAST-04",
            breakerId=BREAKER_ID,
            sf6PressureBar=sf6_pressure_bar,
            version=1,
            status="OPEN_INVESTIGATION",
            committedOwner="orchestrator",
            committedAction="PENDING",
            proposals={},
            auditTrail=[],
        )
        saved = self.container.upsert_item(baseline.model_dump())
        return saved, str(saved["_etag"])

    def read_shared_state(self) -> tuple[dict[str, Any], str]:
        """Read current shared state document and its live Cosmos _etag."""
        item = self.container.read_item(
            item=SHARED_DOC_ID, partition_key=PARTITION_KEY
        )
        return item, str(item["_etag"])

    def conditional_replace(
        self, doc: dict[str, Any], expected_etag: str
    ) -> tuple[int, dict[str, Any] | None, str | None]:
        """Execute If-Match replace_item; return HTTP 412 on stale _etag."""
        try:
            updated = self.container.replace_item(
                item=doc["id"],
                body=doc,
                etag=expected_etag,
                match_condition=MatchConditions.IfNotModified,
            )
            return 200, updated, str(updated["_etag"])
        except exceptions.CosmosAccessConditionFailedError as exc:
            status = int(exc.status_code or 412)
            return status, None, None


class ThreeTierConflictResolver:
    """Deterministic Tier 1 safety rules, Tier 2 gpt-4.1, Tier 3 human gate."""

    def __init__(self) -> None:
        self.client, self.model = build_flagship_foundry_client()

    def evaluate_tier1_safety_rule(
        self, meridian_action: str, helios_action: str, sf6_bar: float
    ) -> str:
        """Tier 1: NERC protection policy outranks external vendor deferral."""
        if (
            meridian_action == "ISOLATE_IMMEDIATE"
            and helios_action == "DEFER_24H"
            and sf6_bar < 4.25
        ):
            return "SAFETY_OVER_WARRANTY"
        return "NO_AUTOMATIC_PRECEDENCE"

    def run_tier2_gpt41_arbitration(
        self,
        meridian_action: str,
        helios_proposal: VendorDiagnosticProposal,
        sf6_bar: float,
        tier1_rule: str,
    ) -> tuple[ArbitrationVerdict, int]:
        """Tier 2: Live Foundry v2 gpt-4.1 Arbitration Agent via responses.parse."""
        instructions = (
            "You are the Meridian OpsGrid Tier 2 Arbitration Agent. "
            "Resolve conflicting multi-agent proposals deterministically using "
            "Tier 1 NERC safety priority rules. When Tier 1 rule "
            "SAFETY_OVER_WARRANTY applies to an active Stage 1 SF6 pressure drop "
            "(< 4.25 bar), select ISOLATE_IMMEDIATE as winning_action, override "
            "DEFER_24H, set requires_human_escalation to False, and write one "
            "concise audit sentence citing the live pressure and rule."
        )
        prompt = (
            f"Incident {INCIDENT_ID} on {BREAKER_ID}. "
            f"Live APIM MCP SF6 reading: {sf6_bar:.2f} bar. "
            f"Meridian Protection Agent committed: {meridian_action}. "
            f"Helios External A2A Vendor proposed: "
            f"{helios_proposal.proposed_action} "
            f"(clause {helios_proposal.warranty_clause}, "
            f"confidence {helios_proposal.vendor_confidence:.2f}). "
            f"Cosmos DB rejected Helios stale write with HTTP 412. "
            f"Tier 1 Safety Priority Rule: {tier1_rule}. "
            f"Set incident_id={INCIDENT_ID!r} and "
            f"tier1_safety_rule_applied={tier1_rule!r}."
        )
        response = self.client.responses.parse(
            model=self.model,
            instructions=instructions,
            input=prompt,
            text_format=ArbitrationVerdict,
            temperature=0.0,
        )
        verdict = response.output_parsed
        if verdict is None:
            raise RuntimeError("Tier 2 gpt-4.1 arbitration returned empty verdict")
        usage = getattr(response, "usage", None)
        tokens = int(getattr(usage, "total_tokens", 0) or 0)
        return verdict, tokens

    def evaluate_tier3_p0_escalation(
        self,
        scenario_id: str,
        action_a: str,
        action_b: str,
        blast_radius: str,
        arbitration_confidence: float,
    ) -> EscalationDecision:
        """Tier 3: Escalate P0 energized bus deadlocks to a human operator."""
        high_risk = (
            "HOSPITAL" in blast_radius.upper()
            or "ENERGIZED_BUS" in scenario_id.upper()
            or arbitration_confidence < 0.85
        )
        if high_risk:
            return EscalationDecision(
                scenario_id=scenario_id,
                severity="P0_ENERGIZED_BUS",
                conflicting_actions=[action_a, action_b],
                blast_radius=blast_radius,
                status="HUMAN_ESCALATION_REQUIRED",
                autonomous_commit_allowed=False,
                escalation_reason=(
                    "P0 energized hospital tie deadlock exceeds autonomous "
                    "blast-radius ceiling; operator sign-off mandatory."
                ),
            )
        return EscalationDecision(
            scenario_id=scenario_id,
            severity="P0_ENERGIZED_BUS",
            conflicting_actions=[action_a, action_b],
            blast_radius=blast_radius,
            status="AUTO_RESOLVED",
            autonomous_commit_allowed=True,
            escalation_reason="Below escalation threshold.",
        )


def fetch_live_apim_mcp_breaker(apim: ApimFederatedMcpClient) -> tuple[float, str]:
    """Call live APIM AI Gateway MCP get_substation_breaker_state for EAST-04."""
    st_init, init_body, _ = apim.mcp_rpc(
        "initialize",
        {"protocolVersion": MCP_PROTOCOL_VERSION},
        agent_role="diagnostics-specialist",
        rpc_id=1,
    )
    assert st_init == 200, f"APIM MCP initialize failed: {st_init} {init_body}"
    st_call, call_body, _ = apim.mcp_rpc(
        "tools/call",
        {
            "name": "get_substation_breaker_state",
            "arguments": {"substation_id": "EAST-04"},
        },
        agent_role="diagnostics-specialist",
        rpc_id=2,
    )
    assert st_call == 200, f"APIM MCP breaker read failed: {st_call} {call_body}"
    payload = json.loads(call_body["result"]["content"][0]["text"])
    sf6_bar = float(payload["sf6_pressure_bar"])
    breaker = str(payload.get("breaker_id", BREAKER_ID))
    return sf6_bar, breaker


def run_a2a_conflict_suite() -> A2AConflictAudit:
    """Execute all 4 live Exam AI-500 D2.16 A2A, MCP & ETag proofs."""
    load_dotenv()
    suite_t0 = time.perf_counter()

    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    assert spec["lesson"] == "05-03-enterprise-a2a-communication-shared-state-conflicts"

    apim_url = os.environ["APIM_GATEWAY_URL"]
    apim_key = os.environ["APIM_SUBSCRIPTION_KEY"]
    cosmos_endpoint = os.environ["COSMOS_ENDPOINT"]
    cosmos_db = os.environ["COSMOS_DATABASE"]
    cosmos_container = os.environ["COSMOS_CONTAINER"]

    apim = ApimFederatedMcpClient(gateway_url=apim_url, subscription_key=apim_key)
    cosmos = CosmosSharedStateStore(cosmos_endpoint, cosmos_db, cosmos_container)
    resolver = ThreeTierConflictResolver()

    # [1/4] Live A2A Discovery, Fail-Closed 401, SSE Stream + Live APIM MCP Pair
    t1 = time.perf_counter()
    with HeliosA2AServerContext(host=A2A_HOST, port=A2A_PORT) as server:
        leak_token = server.leak_guard_token()
        a2a_client = A2APartnerClient(server.base_url, server.bearer_header())
        card = a2a_client.discover_agent_card()
        unauth_status = a2a_client.probe_unauthenticated_post()
        sf6_bar, live_breaker = fetch_live_apim_mcp_breaker(apim)
        stream_states, vendor_proposal, vendor_tokens = a2a_client.stream_vendor_task(
            task_id="a2a-east04-warranty-01",
            sf6_pressure_bar=sf6_bar,
        )
        assert vendor_proposal.proposed_action == "DEFER_24H"
    step1_s = round(time.perf_counter() - t1, 2)
    server_stopped = verify_port_closed(A2A_HOST, A2A_PORT)
    assert server_stopped, "A2A HTTP server port 8770 remained open after exit"

    # [2/4] Live Cosmos DB Shared State & ETag Optimistic Concurrency (HTTP 412)
    t2 = time.perf_counter()
    _, raw_etag_v1 = cosmos.reset_shared_state(sf6_bar)
    meridian_view, meridian_etag = cosmos.read_shared_state()
    helios_view, helios_etag = cosmos.read_shared_state()
    assert meridian_etag == raw_etag_v1 and helios_etag == raw_etag_v1
    lbl_v1 = mask_etag(raw_etag_v1, "etag_v1")

    meridian_update = dict(meridian_view)
    meridian_update["version"] = 2
    meridian_update["status"] = "PROPOSAL_COMMITTED"
    meridian_update["committedOwner"] = "meridian_protection_agent"
    meridian_update["committedAction"] = "ISOLATE_IMMEDIATE"
    meridian_update["proposals"] = {"meridian_protection": "ISOLATE_IMMEDIATE"}

    st_v2, doc_v2, raw_etag_v2 = cosmos.conditional_replace(
        meridian_update, meridian_etag
    )
    assert st_v2 == 200 and doc_v2 is not None and raw_etag_v2 is not None
    assert raw_etag_v2 != raw_etag_v1
    lbl_v2 = mask_etag(raw_etag_v2, "etag_v2")

    helios_stale = dict(helios_view)
    helios_stale["version"] = 2
    helios_stale["status"] = "VENDOR_DEFERRED"
    helios_stale["committedOwner"] = "helios_vendor_a2a_agent"
    helios_stale["committedAction"] = vendor_proposal.proposed_action
    helios_stale["proposals"] = {
        "helios_vendor": vendor_proposal.proposed_action
    }
    stale_http, _, _ = cosmos.conditional_replace(helios_stale, helios_etag)
    assert stale_http == 412, f"Expected Cosmos HTTP 412, got {stale_http}"
    step2_s = round(time.perf_counter() - t2, 2)

    # [3/4] 3-Tier Conflict Resolution & Immutable Audit Trail + P0 Escalation
    t3 = time.perf_counter()
    meridian_action = "ISOLATE_IMMEDIATE"
    helios_action = vendor_proposal.proposed_action
    tier1_rule = resolver.evaluate_tier1_safety_rule(
        meridian_action, helios_action, sf6_bar
    )
    assert tier1_rule == "SAFETY_OVER_WARRANTY"

    verdict, arb_tokens = resolver.run_tier2_gpt41_arbitration(
        meridian_action=meridian_action,
        helios_proposal=vendor_proposal,
        sf6_bar=sf6_bar,
        tier1_rule=tier1_rule,
    )
    assert verdict.winning_action == "ISOLATE_IMMEDIATE"
    assert verdict.requires_human_escalation is False

    audit_entry = ConflictAuditEntry(
        audit_id="AUDIT-EAST04-412-01",
        detected_at=datetime.now(timezone.utc).isoformat(),
        stale_http_status=stale_http,
        meridian_proposal=meridian_action,
        helios_proposal=helios_action,
        tier1_rule_id=tier1_rule,
        tier2_arbitration_model=resolver.model,
        winning_action=verdict.winning_action,
        rationale=verdict.rationale,
    )
    resolved_doc = dict(doc_v2)
    resolved_doc["version"] = 3
    resolved_doc["status"] = "CONFLICT_RESOLVED"
    resolved_doc["committedOwner"] = "tier2_arbitration_agent"
    resolved_doc["committedAction"] = verdict.winning_action
    resolved_doc["proposals"] = {
        "meridian_protection": meridian_action,
        "helios_vendor": helios_action,
    }
    resolved_doc["auditTrail"] = [audit_entry.model_dump()]

    st_v3, doc_v3, raw_etag_v3 = cosmos.conditional_replace(
        resolved_doc, raw_etag_v2
    )
    assert st_v3 == 200 and doc_v3 is not None and raw_etag_v3 is not None
    assert raw_etag_v3 != raw_etag_v2
    lbl_v3 = mask_etag(raw_etag_v3, "etag_v3")
    audit_count = len(doc_v3["auditTrail"])

    p0_escalation = resolver.evaluate_tier3_p0_escalation(
        scenario_id="P0_ENERGIZED_BUS_EAST04_HOSP",
        action_a="ISOLATE_IMMEDIATE",
        action_b="KEEP_ENERGIZED_HOSPITAL_FEEDER",
        blast_radius="CRITICAL_HOSPITAL_TIE_138KV",
        arbitration_confidence=0.62,
    )
    assert p0_escalation.status == "HUMAN_ESCALATION_REQUIRED"
    assert p0_escalation.autonomous_commit_allowed is False
    step3_s = round(time.perf_counter() - t3, 2)

    # [4/4] Persist Clean 21-Line Single-Screen Audit JSON (0 leaks, 0 GUIDs)
    t4 = time.perf_counter()
    total_tokens = vendor_tokens + arb_tokens
    total_s = round(time.perf_counter() - suite_t0, 1)
    audit = A2AConflictAudit(
        lesson="05-03-enterprise-a2a-communication-shared-state-conflicts",
        a2a_partner_agent=card["name"],
        a2a_discovery_and_skill=f"/.well-known/agent.json | {PARTNER_SKILL_ID}",
        a2a_unauth_http_status=unauth_status,
        a2a_stream_lifecycle=" -> ".join(stream_states),
        apim_mcp_breaker_reading=f"EAST-04 {live_breaker} | {sf6_bar:.2f} bar",
        cosmos_shared_document=f"{cosmos.account_name} | {SHARED_DOC_ID}",
        cosmos_etag_progression=(
            f"{lbl_v1} -> {lbl_v2} ({st_v2}) -> {lbl_v3} ({st_v3})"
        ),
        cosmos_stale_write_http=stale_http,
        conflicting_proposals=(
            f"{meridian_action} (Meridian) vs {helios_action} (Helios)"
        ),
        tier1_safety_rule=tier1_rule,
        tier2_arbitration_model=f"{resolver.model} (Foundry v2 responses.parse)",
        resolved_winning_action=verdict.winning_action,
        cosmos_audit_entries=audit_count,
        tier3_p0_deadlock_status=p0_escalation.status,
        a2a_server_shutdown_clean=server_stopped,
        total_live_seconds=total_s,
        total_live_tokens=total_tokens,
        secret_leaks_detected=0,
    )
    save_checked_json(
        AUDIT_PATH,
        audit.model_dump_json(indent=2),
        runtime_secrets=(leak_token, apim_key),
    )
    step4_s = round(time.perf_counter() - t4, 2)

    lines = [
        f"MERIDIAN OPSGRID - A2A + SHARED STATE CONFLICT PROOF ({total_s:.1f}s)",
        "Backends: Foundry v2 | Cosmos DB (ETag) | APIM MCP | A2A :8770",
        "-" * 75,
        (
            f"[1/4] A2A + MCP      | Helios Card | {unauth_status} | SSE 3"
            f" | {sf6_bar:.2f} bar | {step1_s:5.2f}s | PASS"
        ),
        (
            f"[2/4] Cosmos ETag    | v1->v2 {st_v2}  | stale v1 -> HTTP {stale_http}"
            f"   | {step2_s:5.2f}s | PASS"
        ),
        (
            f"[3/4] 3-Tier Resolve | Safety+4.1->ISOLATE | P0->HUMAN_ESC"
            f"  | {step3_s:5.2f}s | PASS"
        ),
        (
            f"[4/4] Audit & Close  | 21-line JSON | 0 leaks | :8770 down"
            f"  | {step4_s:5.2f}s | PASS"
        ),
        "-" * 75,
        "A2A Discovery:   Helios Vendor Diagnostics (streaming=True, Bearer 401)",
        (
            "A2A + MCP Pair:  SSE submitted->working->completed "
            f"| APIM MCP {sf6_bar:.2f} bar"
        ),
        f"Cosmos Concur:   {SHARED_DOC_ID} {lbl_v1}->{lbl_v2} | stale -> {stale_http}",
        f"Conflict Event:  {meridian_action} (Meridian) vs {helios_action} (Helios)",
        f"Tier 1+2 Result: {tier1_rule} + gpt-4.1 -> ISOLATE ({lbl_v3})",
        f"Tier 3 Escalate: P0_ENERGIZED_BUS deadlock -> {p0_escalation.status}",
        (
            "Models & Tokens: gpt-4.1 + gpt-4.1-mini "
            f"| {total_tokens:,} live tokens (2 calls)"
        ),
        f"Audit Artifact:  {AUDIT_PATH.as_posix()} (0 leaks, 0 GUIDs)",
        "A2A + SHARED STATE CONFLICT RESOLUTION PASSED",
    ]
    print("\n".join(lines))
    return audit


if __name__ == "__main__":
    run_a2a_conflict_suite()
