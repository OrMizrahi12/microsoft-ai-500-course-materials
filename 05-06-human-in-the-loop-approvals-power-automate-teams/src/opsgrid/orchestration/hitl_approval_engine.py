"""Lesson 5.6: Checkpointed HITL Approvals, Overrides & Logic Apps Teams Cards."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, TypedDict
from urllib.parse import urlsplit

import httpx
import yaml
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from openai import AzureOpenAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

POLICY_PATH = Path("architecture/hitl-approval-policy.yaml")
WORKFLOW_PATH = Path("services/mcp_logicapps/hitl_approval_webhook/workflow.json")
FEEDBACK_LOG_PATH = Path("artifacts/hitl-feedback-log.jsonl")
AUDIT_PATH = Path("artifacts/hitl-approval-audit.json")
CHECKPOINT_DIR = Path(".hitl-checkpoints")
CHECKPOINT_DB = CHECKPOINT_DIR / "hitl.sqlite"

COGNITIVE_TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"
AZURE_OPENAI_API_VERSION = "2024-10-21"
ADAPTIVE_CARD_SCHEMA = "http://adaptivecards.io/schemas/card.json"
ADAPTIVE_CARD_VERSION = "1.5"

SUBSTATION_ID = "EAST-04"
BREAKER_ID = "BRK-E04-12"
LOTO_CODE = "LOTO-HV-402"
ALLOWED_TIE_IDS = ("TIE-E04-02", "TIE-E04-03", "TIE-E04-04")
MIN_OUTAGE_MIN = 5
MAX_OUTAGE_MIN = 30
CALLBACK_CONTRACT_URL = "https://opsgrid.meridian.internal/api/hitl/callback"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")
GUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
SECRET_MARKERS = (
    "AccountKey=", "SharedAccessSignature=", "sig=", "?code=", "&code=",
    "Ocp-Apim-Subscription-Key", "x-functions-key", "Bearer ",
)


def strip_query_params(raw_url: str) -> str:
    """Return scheme + host + path only, stripping SAS sig= query secrets."""
    parts = urlsplit(raw_url.strip())
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def scan_text_for_leaks(text: str) -> list[str]:
    """Detect any accidental emails, phone numbers, GUIDs, or secret tokens."""
    findings: list[str] = []
    if EMAIL_RE.search(text):
        findings.append("email_address")
    if PHONE_RE.search(text):
        findings.append("phone_number")
    if GUID_RE.search(text):
        findings.append("guid_detected")
    for marker in SECRET_MARKERS:
        if marker in text:
            findings.append(f"secret_marker:{marker}")
    return findings


def load_hitl_policy(path: Path = POLICY_PATH) -> dict[str, Any]:
    """Load declarative HITL escalation, override, and SLA policy from YAML."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    ok = isinstance(data, dict) and data.get("policy_id") == "opsgrid-hitl-approval-v1"
    if not ok:
        raise RuntimeError(f"Unexpected HITL policy schema in {path}")
    return data


def save_checked_json(path: Path, payload: dict[str, Any]) -> None:
    """Write formatted JSON only after passing strict zero-leak verification."""
    rendered = json.dumps(payload, indent=2) + "\n"
    leaks = scan_text_for_leaks(rendered)
    if leaks:
        raise RuntimeError(f"Refusing to write {path}: leaks detected {leaks}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")


class EscalationGateVerdict(BaseModel):
    """Deterministic risk, confidence, and hardware-mutation gate result."""

    model_config = ConfigDict(extra="forbid")
    requires_hitl: bool
    triggered_rules: list[str]
    risk_score: float
    confidence: float
    destructive_hardware_action: bool


class ActionProposal(BaseModel):
    """Proposed OpsGrid operational action evaluated before any side effect."""

    model_config = ConfigDict(extra="forbid")
    approval_id: str
    substation_id: str
    breaker_id: str
    action_summary: str
    risk_score: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    destructive_hardware_action: bool
    proposed_tie_id: str
    max_outage_min: int = Field(ge=1, le=60)
    loto_code: str = LOTO_CODE


class OperatorDecision(BaseModel):
    """Validated human operator decision submitted from Teams Adaptive Card."""

    model_config = ConfigDict(extra="forbid")
    approval_id: str
    operator_id: str
    decision: Literal[
        "APPROVE", "REJECT", "OVERRIDE_WITH_EDITED_PARAMS", "TIMEOUT_EXPIRED"
    ]
    edited_tie_id: str | None = None
    edited_outage_min: int | None = None
    rationale: str = Field(min_length=5)
    escalated_to: str | None = None

    @model_validator(mode="after")
    def validate_override_bounds(self) -> OperatorDecision:
        """Enforce strict parameter bounds before resuming a durable checkpoint."""
        if self.decision == "OVERRIDE_WITH_EDITED_PARAMS":
            if self.edited_tie_id not in ALLOWED_TIE_IDS:
                raise ValueError(
                    f"edited_tie_id {self.edited_tie_id!r} not in {ALLOWED_TIE_IDS}"
                )
            if self.edited_outage_min is None or not (
                MIN_OUTAGE_MIN <= self.edited_outage_min <= MAX_OUTAGE_MIN
            ):
                raise ValueError(
                    f"edited_outage_min {self.edited_outage_min!r} outside "
                    f"[{MIN_OUTAGE_MIN}, {MAX_OUTAGE_MIN}]"
                )
        return self


class AdaptiveCardDeliveryReceipt(BaseModel):
    """Sanitized receipt returned by live Azure Logic Apps Standard workflow."""

    model_config = ConfigDict(extra="forbid")
    http_status: int
    endpoint_sanitized: str
    workflow_name: str
    card_schema: str
    card_version: str
    input_ids: list[str]
    action_decisions: list[str]
    unauth_probe_status: int
    latency_ms: float


class HitlDispatchOrder(BaseModel):
    """Structured final dispatch order synthesized by live Foundry gpt-4.1."""

    model_config = ConfigDict(extra="forbid")
    order_id: str
    approval_id: str
    substation_id: str
    breaker_id: str
    approved_tie_id: str
    max_outage_min: int = Field(ge=MIN_OUTAGE_MIN, le=MAX_OUTAGE_MIN)
    loto_code: str
    operator_id: str
    execution_steps: list[str] = Field(min_length=3, max_length=5)
    safety_confirmation: str


class FeedbackAuditEntry(BaseModel):
    """Single immutable SHA-256 hash-chained operator decision record."""

    model_config = ConfigDict(extra="forbid")
    seq: int
    timestamp_utc: str
    approval_id: str
    substation_id: str
    breaker_id: str
    decision: str
    operator_id: str
    escalated_to: str | None
    proposed_tie_id: str
    final_tie_id: str
    proposed_outage_min: int
    final_outage_min: int
    hardware_mutated: bool
    final_status: str
    rationale: str
    prev_hash: str
    entry_hash: str


class HashChainedFeedbackLedger:
    """Append-only SHA-256 hash-chained active-learning & audit JSONL ledger."""

    GENESIS_HASH = "0" * 64

    def __init__(self, path: Path = FEEDBACK_LOG_PATH) -> None:
        self.path = path
        self.entries: list[FeedbackAuditEntry] = []

    def reset(self) -> None:
        """Start a clean proof ledger for the current run."""
        self.entries = []
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("", encoding="utf-8")

    @staticmethod
    def _compute_hash(prev_hash: str, body: dict[str, Any]) -> str:
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(f"{prev_hash}|{canonical}".encode("utf-8")).hexdigest()

    def record(
        self,
        *,
        proposal: ActionProposal,
        decision: str,
        operator_id: str,
        escalated_to: str | None,
        final_tie_id: str,
        final_outage_min: int,
        hardware_mutated: bool,
        final_status: str,
        rationale: str,
    ) -> FeedbackAuditEntry:
        """Append one hash-chained operator decision and verify zero leaks."""
        prev_hash = self.entries[-1].entry_hash if self.entries else self.GENESIS_HASH
        body = {
            "seq": len(self.entries) + 1,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "approval_id": proposal.approval_id,
            "substation_id": proposal.substation_id,
            "breaker_id": proposal.breaker_id,
            "decision": decision,
            "operator_id": operator_id,
            "escalated_to": escalated_to,
            "proposed_tie_id": proposal.proposed_tie_id,
            "final_tie_id": final_tie_id,
            "proposed_outage_min": proposal.max_outage_min,
            "final_outage_min": final_outage_min,
            "hardware_mutated": hardware_mutated,
            "final_status": final_status,
            "rationale": rationale,
            "prev_hash": prev_hash,
        }
        digest = self._compute_hash(prev_hash, body)
        entry = FeedbackAuditEntry(**body, entry_hash=digest)
        line = entry.model_dump_json()
        leaks = scan_text_for_leaks(line)
        if leaks:
            raise RuntimeError(f"Feedback ledger leak detected: {leaks}")
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        self.entries.append(entry)
        return entry

    def verify_chain(self) -> tuple[bool, int, str]:
        """Re-read JSONL from disk and verify every SHA-256 link end-to-end."""
        lines = [
            ln.strip()
            for ln in self.path.read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        expected_prev = self.GENESIS_HASH
        tail_hash = self.GENESIS_HASH
        for raw_line in lines:
            leaks = scan_text_for_leaks(raw_line)
            if leaks:
                raise RuntimeError(f"Ledger file leak detected: {leaks}")
            record = json.loads(raw_line)
            stored_hash = record.pop("entry_hash")
            if record["prev_hash"] != expected_prev:
                return False, len(lines), ""
            if self._compute_hash(expected_prev, record) != stored_hash:
                return False, len(lines), ""
            expected_prev = stored_hash
            tail_hash = stored_hash
        return len(lines) > 0, len(lines), tail_hash[:12]


class LogicAppsHitlCardClient:
    """Live HTTPS client for Azure Logic Apps Standard hitl_approval_webhook."""

    def __init__(self, webhook_url: str | None = None) -> None:
        raw_url = webhook_url or os.environ.get("LOGIC_APPS_HITL_WEBHOOK_URL", "")
        if not raw_url.startswith("https://"):
            raise RuntimeError("LOGIC_APPS_HITL_WEBHOOK_URL missing in .env")
        self._signed_url = raw_url
        self.endpoint_sanitized = strip_query_params(raw_url)
        self._unauth_status: int | None = None

    def probe_unauthenticated(self) -> int:
        """Verify live Logic Apps rejects requests omitting the SAS signature."""
        if self._unauth_status is not None:
            return self._unauth_status
        with httpx.Client(timeout=20.0) as client:
            probe_url = f"{self.endpoint_sanitized}?api-version=2022-05-01"
            resp = client.post(probe_url, json={"probe": "unauth"})
        self._unauth_status = resp.status_code
        if resp.status_code != 401:
            raise RuntimeError(f"Expected HTTP 401 unauth, got {resp.status_code}")
        return resp.status_code

    def send_approval_card(
        self, proposal: ActionProposal
    ) -> AdaptiveCardDeliveryReceipt:
        """POST escalation payload to live Logic Apps and verify Adaptive Card."""
        payload = {
            "approval_id": proposal.approval_id,
            "substation_id": proposal.substation_id,
            "breaker_id": proposal.breaker_id,
            "risk_score": proposal.risk_score,
            "proposed_tie_id": proposal.proposed_tie_id,
            "max_outage_min": proposal.max_outage_min,
            "callback_url": CALLBACK_CONTRACT_URL,
        }
        t0 = time.perf_counter()
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(self._signed_url, json=payload)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        if resp.status_code != 200:
            raise RuntimeError(f"Logic Apps webhook returned HTTP {resp.status_code}")

        body = resp.json()
        receipt = body.get("delivery_receipt", {})
        card = body.get("adaptive_card", {})
        if card.get("$schema") != ADAPTIVE_CARD_SCHEMA:
            raise RuntimeError("Invalid Adaptive Card $schema from Logic Apps")
        if card.get("version") != ADAPTIVE_CARD_VERSION:
            raise RuntimeError("Expected Adaptive Card version 1.5")

        input_ids = [
            item["id"]
            for item in card.get("body", [])
            if str(item.get("type", "")).startswith("Input.")
        ]
        action_decisions = [
            act.get("data", {}).get("decision", "")
            for act in card.get("actions", [])
            if act.get("type") == "Action.Submit"
        ]
        required = ["APPROVE", "REJECT", "OVERRIDE_WITH_EDITED_PARAMS"]
        if action_decisions != required:
            raise RuntimeError(f"Unexpected Adaptive Card actions: {action_decisions}")

        return AdaptiveCardDeliveryReceipt(
            http_status=resp.status_code,
            endpoint_sanitized=self.endpoint_sanitized,
            workflow_name=str(receipt.get("workflow_name", "")),
            card_schema=str(card.get("$schema", "")),
            card_version=str(card.get("version", "")),
            input_ids=input_ids,
            action_decisions=action_decisions,
            unauth_probe_status=self.probe_unauthenticated(),
            latency_ms=latency_ms,
        )


def evaluate_escalation_gate(
    proposal: ActionProposal, policy: dict[str, Any]
) -> EscalationGateVerdict:
    """Evaluate quantitative Exam AI-500 D2.13 escalation thresholds."""
    gates = policy["escalation_gates"]
    triggered: list[str] = []
    risk_lim = float(gates["risk_score_gte"])
    conf_lim = float(gates["confidence_lt"])
    if proposal.risk_score >= risk_lim:
        triggered.append(f"risk_score>={risk_lim}")
    if proposal.confidence < conf_lim:
        triggered.append(f"confidence<{conf_lim}")
    if proposal.destructive_hardware_action and gates["destructive_hardware_action"]:
        triggered.append("destructive_hardware_action")
    return EscalationGateVerdict(
        requires_hitl=len(triggered) > 0,
        triggered_rules=triggered,
        risk_score=proposal.risk_score,
        confidence=proposal.confidence,
        destructive_hardware_action=proposal.destructive_hardware_action,
    )


def resolve_foundry_openai_endpoint() -> str:
    """Derive Azure OpenAI host cleanly from AZURE_AI_PROJECT_ENDPOINT."""
    raw = os.environ["AZURE_AI_PROJECT_ENDPOINT"].rstrip("/")
    host = urlsplit(raw).netloc.replace(".services.ai.azure.com", ".openai.azure.com")
    return f"https://{host}"


def build_keyless_foundry_client() -> tuple[AzureOpenAI, str]:
    """Build keyless AzureOpenAI client via DefaultAzureCredential."""
    deployment = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")
    token_provider = get_bearer_token_provider(
        DefaultAzureCredential(exclude_managed_identity_credential=True),
        COGNITIVE_TOKEN_SCOPE,
    )
    client = AzureOpenAI(
        azure_endpoint=resolve_foundry_openai_endpoint(),
        azure_ad_token_provider=token_provider,
        api_version=AZURE_OPENAI_API_VERSION,
    )
    return client, deployment


def synthesize_approved_dispatch(
    proposal: ActionProposal,
    final_tie_id: str,
    final_outage_min: int,
    operator_id: str,
    rationale: str,
) -> tuple[HitlDispatchOrder, int, str]:
    """Synthesize final dispatch order via live Foundry gpt-4.1 after resume."""
    client, deployment = build_keyless_foundry_client()
    user_prompt = (
        f"Approval ID: {proposal.approval_id}\n"
        f"Substation: {proposal.substation_id} | Breaker: {proposal.breaker_id}\n"
        f"Approved Backup Tie (HUMAN OVERRIDE): {final_tie_id}\n"
        f"Approved Max Outage Cap (HUMAN OVERRIDE): {final_outage_min} min\n"
        f"Required LOTO Code: {proposal.loto_code}\n"
        f"Approving Operator: {operator_id}\n"
        f"Operator Rationale: {rationale}\n\n"
        "Generate a concise structured dispatch order strictly enforcing the "
        "human-edited backup tie, outage cap, and LOTO code."
    )
    completion = client.beta.chat.completions.parse(
        model=deployment,
        temperature=0.0,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are the Meridian OpsGrid dispatch synthesizer. "
                    "Honor human operator overrides verbatim. Never invent "
                    "people names, emails, or credentials."
                ),
            },
            {"role": "user", "content": user_prompt},
        ],
        response_format=HitlDispatchOrder,
    )
    order = completion.choices[0].message.parsed
    if order is None:
        raise RuntimeError("Foundry gpt-4.1 returned empty HitlDispatchOrder")
    if order.approved_tie_id != final_tie_id:
        raise RuntimeError(f"Model ignored override tie: {order.approved_tie_id}")
    if order.max_outage_min != final_outage_min:
        raise RuntimeError(f"Model ignored outage cap: {order.max_outage_min}")
    if order.loto_code != proposal.loto_code:
        raise RuntimeError(f"Model altered LOTO code: {order.loto_code}")
    tokens = int(getattr(completion.usage, "total_tokens", 0) or 0)
    return order, tokens, deployment


class HitlGraphState(TypedDict):
    """Durable LangGraph state persisted in SQLite across HITL interrupts."""

    proposal: dict[str, Any]
    gate_verdict: dict[str, Any]
    card_receipt: dict[str, Any]
    operator_decision: dict[str, Any]
    final_tie_id: str
    final_outage_min: int
    final_status: str
    hardware_mutated: bool
    escalated_to: str
    dispatch_order: dict[str, Any]
    foundry_tokens: int
    foundry_model: str


def build_hitl_approval_graph(
    policy: dict[str, Any],
    card_client: LogicAppsHitlCardClient,
    checkpointer: SqliteSaver,
) -> Any:
    """Compile durable LangGraph HITL graph with idempotent card dispatch."""

    def evaluate_gate_node(state: HitlGraphState) -> dict[str, Any]:
        proposal = ActionProposal.model_validate(state["proposal"])
        verdict = evaluate_escalation_gate(proposal, policy)
        return {
            "gate_verdict": verdict.model_dump(),
            "final_tie_id": proposal.proposed_tie_id,
            "final_outage_min": proposal.max_outage_min,
            "hardware_mutated": False,
        }

    def route_after_gate(
        state: HitlGraphState,
    ) -> Literal["auto_proceed", "dispatch_approval_card"]:
        if state["gate_verdict"]["requires_hitl"]:
            return "dispatch_approval_card"
        return "auto_proceed"

    def auto_proceed_node(state: HitlGraphState) -> dict[str, Any]:
        return {"final_status": "AUTO_PROCEEDED", "hardware_mutated": False}

    def dispatch_approval_card_node(state: HitlGraphState) -> dict[str, Any]:
        """Run ONCE before interrupt so resuming never duplicates Teams cards."""
        proposal = ActionProposal.model_validate(state["proposal"])
        receipt = card_client.send_approval_card(proposal)
        return {"card_receipt": receipt.model_dump()}

    def await_human_decision_node(state: HitlGraphState) -> dict[str, Any]:
        """Suspend cleanly at SQLite checkpoint; validate decision on resume."""
        proposal = ActionProposal.model_validate(state["proposal"])
        receipt = state["card_receipt"]
        raw_decision = interrupt(
            {
                "approval_id": proposal.approval_id,
                "substation_id": proposal.substation_id,
                "breaker_id": proposal.breaker_id,
                "proposed_tie_id": proposal.proposed_tie_id,
                "max_outage_min": proposal.max_outage_min,
                "adaptive_card_version": receipt["card_version"],
                "logic_app_workflow": receipt["workflow_name"],
            }
        )
        decision = OperatorDecision.model_validate(raw_decision)
        return {
            "operator_decision": decision.model_dump(),
            "final_tie_id": decision.edited_tie_id or proposal.proposed_tie_id,
            "final_outage_min": decision.edited_outage_min or proposal.max_outage_min,
            "escalated_to": decision.escalated_to or "",
        }

    def route_after_decision(
        state: HitlGraphState,
    ) -> Literal["execute_approved", "abort_rejected", "timeout_fail_closed"]:
        decision = state["operator_decision"]["decision"]
        if decision in ("APPROVE", "OVERRIDE_WITH_EDITED_PARAMS"):
            return "execute_approved"
        if decision == "REJECT":
            return "abort_rejected"
        return "timeout_fail_closed"

    def execute_approved_node(state: HitlGraphState) -> dict[str, Any]:
        proposal = ActionProposal.model_validate(state["proposal"])
        decision = OperatorDecision.model_validate(state["operator_decision"])
        order, tokens, model_name = synthesize_approved_dispatch(
            proposal=proposal,
            final_tie_id=state["final_tie_id"],
            final_outage_min=state["final_outage_min"],
            operator_id=decision.operator_id,
            rationale=decision.rationale,
        )
        status = (
            "RESUMED_WITH_OVERRIDE"
            if decision.decision == "OVERRIDE_WITH_EDITED_PARAMS"
            else "APPROVED_EXECUTED"
        )
        return {
            "dispatch_order": order.model_dump(),
            "foundry_tokens": tokens,
            "foundry_model": model_name,
            "final_status": status,
            "hardware_mutated": True,
        }

    def abort_rejected_node(state: HitlGraphState) -> dict[str, Any]:
        return {"final_status": "EXECUTION_ABORTED", "hardware_mutated": False}

    def timeout_fail_closed_node(state: HitlGraphState) -> dict[str, Any]:
        return {"final_status": "EXPIRED_FAIL_CLOSED", "hardware_mutated": False}

    builder = StateGraph(HitlGraphState)
    for name, fn in (
        ("evaluate_gate", evaluate_gate_node),
        ("auto_proceed", auto_proceed_node),
        ("dispatch_approval_card", dispatch_approval_card_node),
        ("await_human_decision", await_human_decision_node),
        ("execute_approved", execute_approved_node),
        ("abort_rejected", abort_rejected_node),
        ("timeout_fail_closed", timeout_fail_closed_node),
    ):
        builder.add_node(name, fn)

    builder.add_edge(START, "evaluate_gate")
    builder.add_conditional_edges(
        "evaluate_gate",
        route_after_gate,
        {
            "auto_proceed": "auto_proceed",
            "dispatch_approval_card": "dispatch_approval_card",
        },
    )
    builder.add_edge("auto_proceed", END)
    builder.add_edge("dispatch_approval_card", "await_human_decision")
    builder.add_conditional_edges(
        "await_human_decision",
        route_after_decision,
        {
            "execute_approved": "execute_approved",
            "abort_rejected": "abort_rejected",
            "timeout_fail_closed": "timeout_fail_closed",
        },
    )
    for terminal in ("execute_approved", "abort_rejected", "timeout_fail_closed"):
        builder.add_edge(terminal, END)
    return builder.compile(checkpointer=checkpointer)


def _initial_state(proposal: ActionProposal) -> HitlGraphState:
    return {
        "proposal": proposal.model_dump(),
        "gate_verdict": {},
        "card_receipt": {},
        "operator_decision": {},
        "final_tie_id": proposal.proposed_tie_id,
        "final_outage_min": proposal.max_outage_min,
        "final_status": "PENDING",
        "hardware_mutated": False,
        "escalated_to": "",
        "dispatch_order": {},
        "foundry_tokens": 0,
        "foundry_model": "",
    }


def _verify_bad_override_rejected(approval_id: str) -> bool:
    """Confirm Pydantic blocks out-of-bounds edits before Command(resume)."""
    try:
        OperatorDecision(
            approval_id=approval_id,
            operator_id="grid-lead-01",
            decision="OVERRIDE_WITH_EDITED_PARAMS",
            edited_tie_id="TIE-INVALID-99",
            edited_outage_min=45,
            rationale="Out of bounds edit must fail Pydantic validation",
        )
    except ValidationError:
        return True
    return False


def run_hitl_approval_suite() -> dict[str, Any]:
    """Execute all 4 live HITL proofs: Logic Apps, Override, Reject/SLA, Audit."""
    load_dotenv()
    suite_t0 = time.perf_counter()
    policy = load_hitl_policy()
    card_client = LogicAppsHitlCardClient()
    ledger = HashChainedFeedbackLedger()
    ledger.reset()

    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    if CHECKPOINT_DB.exists():
        CHECKPOINT_DB.unlink()

    conn = sqlite3.connect(str(CHECKPOINT_DB), check_same_thread=False)
    try:
        graph = build_hitl_approval_graph(policy, card_client, SqliteSaver(conn))

        # [1/4] Threshold Gate (Low-Risk Auto vs High-Risk Suspend + Live Card)
        s1_t0 = time.perf_counter()
        low_risk = ActionProposal(
            approval_id="APR-EAST04-LOW-01",
            substation_id=SUBSTATION_ID,
            breaker_id=BREAKER_ID,
            action_summary="Read-only SF6 pressure telemetry snapshot",
            risk_score=0.15,
            confidence=0.96,
            destructive_hardware_action=False,
            proposed_tie_id="TIE-E04-02",
            max_outage_min=15,
        )
        low_res = graph.invoke(
            _initial_state(low_risk), {"configurable": {"thread_id": "hitl-low"}}
        )
        assert low_res["final_status"] == "AUTO_PROCEEDED"
        assert low_res["gate_verdict"]["triggered_rules"] == []

        high_ovr = ActionProposal(
            approval_id="APR-EAST04-OVR-01",
            substation_id=SUBSTATION_ID,
            breaker_id=BREAKER_ID,
            action_summary="Isolate BRK-E04-12 and transfer load to backup tie",
            risk_score=0.92,
            confidence=0.78,
            destructive_hardware_action=True,
            proposed_tie_id="TIE-E04-02",
            max_outage_min=15,
        )
        ovr_cfg = {"configurable": {"thread_id": "hitl-high-override"}}
        susp_ovr = graph.invoke(_initial_state(high_ovr), config=ovr_cfg)
        assert "__interrupt__" in susp_ovr
        assert graph.get_state(ovr_cfg).next == ("await_human_decision",)
        receipt = AdaptiveCardDeliveryReceipt.model_validate(susp_ovr["card_receipt"])
        s1_sec = time.perf_counter() - s1_t0

        # [2/4] Bounds Rejection Check + Human Override + Live Foundry gpt-4.1
        s2_t0 = time.perf_counter()
        bounds_ok = _verify_bad_override_rejected(high_ovr.approval_id)
        assert bounds_ok is True
        ovr_dec = OperatorDecision(
            approval_id=high_ovr.approval_id,
            operator_id="grid-lead-01",
            decision="OVERRIDE_WITH_EDITED_PARAMS",
            edited_tie_id="TIE-E04-03",
            edited_outage_min=10,
            rationale="TIE-E04-02 under maintenance; use TIE-E04-03, 10m cap",
        )
        res_ovr = graph.invoke(Command(resume=ovr_dec.model_dump()), config=ovr_cfg)
        assert res_ovr["final_status"] == "RESUMED_WITH_OVERRIDE"
        assert res_ovr["final_tie_id"] == "TIE-E04-03"
        assert res_ovr["final_outage_min"] == 10
        ledger.record(
            proposal=high_ovr, decision=ovr_dec.decision,
            operator_id=ovr_dec.operator_id,
            escalated_to=None, final_tie_id=res_ovr["final_tie_id"],
            final_outage_min=res_ovr["final_outage_min"], hardware_mutated=True,
            final_status=res_ovr["final_status"], rationale=ovr_dec.rationale,
        )
        s2_sec = time.perf_counter() - s2_t0

        # [3/4] Reject Path, SLA Timeout Fail-Closed & SHA-256 Audit Chain
        s3_t0 = time.perf_counter()
        rej_prop = high_ovr.model_copy(update={"approval_id": "APR-EAST04-REJ-02"})
        rej_cfg = {"configurable": {"thread_id": "hitl-high-reject"}}
        assert "__interrupt__" in graph.invoke(_initial_state(rej_prop), config=rej_cfg)
        rej_dec = OperatorDecision(
            approval_id=rej_prop.approval_id, operator_id="safety-lead-02",
            decision="REJECT", rationale="Field crew clearing perimeter; abort",
        )
        res_rej = graph.invoke(Command(resume=rej_dec.model_dump()), config=rej_cfg)
        assert res_rej["final_status"] == "EXECUTION_ABORTED"
        assert res_rej["hardware_mutated"] is False
        ledger.record(
            proposal=rej_prop, decision=rej_dec.decision,
            operator_id=rej_dec.operator_id,
            escalated_to=None, final_tie_id=rej_prop.proposed_tie_id,
            final_outage_min=rej_prop.max_outage_min, hardware_mutated=False,
            final_status=res_rej["final_status"], rationale=rej_dec.rationale,
        )

        exp_prop = high_ovr.model_copy(update={"approval_id": "APR-EAST04-EXP-03"})
        exp_cfg = {"configurable": {"thread_id": "hitl-high-timeout"}}
        assert "__interrupt__" in graph.invoke(_initial_state(exp_prop), config=exp_cfg)
        exp_dec = OperatorDecision(
            approval_id=exp_prop.approval_id, operator_id="sla-watchdog",
            decision="TIMEOUT_EXPIRED", escalated_to="backup-grid-director",
            rationale="Primary 15m + escalation 10m SLA expired; fail closed",
        )
        res_exp = graph.invoke(Command(resume=exp_dec.model_dump()), config=exp_cfg)
        assert res_exp["final_status"] == "EXPIRED_FAIL_CLOSED"
        assert res_exp["hardware_mutated"] is False
        ledger.record(
            proposal=exp_prop, decision=exp_dec.decision,
            operator_id=exp_dec.operator_id,
            escalated_to=exp_dec.escalated_to, final_tie_id=exp_prop.proposed_tie_id,
            final_outage_min=exp_prop.max_outage_min, hardware_mutated=False,
            final_status=res_exp["final_status"], rationale=exp_dec.rationale,
        )
        chain_valid, chain_count, tail_hash = ledger.verify_chain()
        assert chain_valid is True and chain_count == 3
        s3_sec = time.perf_counter() - s3_t0

        # [4/4] Single-Screen 21-Line Audit JSON & Zero-Leak Check
        s4_t0 = time.perf_counter()
        total_sec = round(time.perf_counter() - suite_t0, 2)
        audit_payload: dict[str, Any] = {
            "lesson": "05-06-human-in-the-loop-approvals-power-automate-teams",
            "exam_objectives": "AI-500T00-M16 | D2.13",
            "checkpoint_backend": "LangGraph SqliteSaver (.hitl-checkpoints)",
            "logic_app_workflow": "logic-meridian-mcp-ai500/hitl_approval_webhook",
            "adaptive_card_version": receipt.card_version,
            "adaptive_card_actions": "APPROVE | REJECT | OVERRIDE_WITH_EDITED_PARAMS",
            "logic_app_http_status": receipt.http_status,
            "unauth_probe_status": receipt.unauth_probe_status,
            "low_risk_status": low_res["final_status"],
            "high_risk_gates_triggered": len(
                susp_ovr["gate_verdict"]["triggered_rules"]
            ),
            "override_bounds_enforced": bounds_ok,
            "override_result": "TIE-E04-02->TIE-E04-03 | 15m->10m | LOTO-HV-402",
            "foundry_live_model": res_ovr["foundry_model"],
            "foundry_live_tokens": res_ovr["foundry_tokens"],
            "reject_outcome": "EXECUTION_ABORTED (hardware_mutated=false)",
            "timeout_outcome": "EXPIRED_FAIL_CLOSED via backup-grid-director",
            "hash_chain_valid": chain_valid,
            "hash_chain_entries": chain_count,
            "suite_runtime_sec": total_sec,
        }
        save_checked_json(AUDIT_PATH, audit_payload)
        audit_lines = len(AUDIT_PATH.read_text(encoding="utf-8").splitlines())
        assert audit_lines == 21, f"Expected 21 audit lines, got {audit_lines}"
        s4_sec = time.perf_counter() - s4_t0

        tok = res_ovr["foundry_tokens"]
        print(f"MERIDIAN OPSGRID - HITL APPROVAL ENGINE PROOF ({total_sec:.1f}s)")
        print("Backends: LangGraph SqliteSaver | Logic Apps WS1 | Foundry gpt-4.1")
        print("-" * 71)
        print(
            f"[1/4] Gate + Card  | Low=Auto High=Susp | LA 200 v1.5  "
            f"| {s1_sec:5.2f}s | PASS"
        )
        print(
            f"[2/4] Override+LLM | TIE-02->03 15->10m | gpt-4.1 {tok:3d}t "
            f"| {s2_sec:5.2f}s | PASS"
        )
        print(
            f"[3/4] Reject+SLA   | REJECT+FAIL_CLOSED | SHA256 (3)   "
            f"| {s3_sec:5.2f}s | PASS"
        )
        print(
            f"[4/4] Audit+Leaks  | 21-line JSON | 0 leaks/GUIDs/sig  "
            f"| {s4_sec:5.2f}s | PASS"
        )
        print("-" * 71)
        print("Gate Policy:   Low risk=0.15 (Auto) | High risk=0.92 (3 gates -> Susp)")
        print(
            f"Adaptive Card: Logic Apps HTTP {receipt.http_status} | v1.5 "
            f"(3 actions) | Unauth HTTP {receipt.unauth_probe_status}"
        )
        print(f"Override Live: grid-lead-01 | TIE-E04-03 (10m) | gpt-4.1 ({tok} tok)")
        print("Reject / SLA:  safety-lead-02 REJECT | backup-dir EXPIRED_FAIL_CLOSED")
        print(
            f"Audit Chain:   hitl-feedback-log.jsonl | SHA-256 valid "
            f"({chain_count}, {tail_hash})"
        )
        print("Audit File:    artifacts/hitl-approval-audit.json (0 leaks, 0 sig=)")
        print("HITL APPROVAL ENGINE PASSED")
        return audit_payload
    finally:
        conn.close()


if __name__ == "__main__":
    run_hitl_approval_suite()
