"""Observability, Replay Capture & Drift Remediation Verifier (L1.6)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Literal

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from opsgrid.validate_contracts import load_and_validate_contract

W3C_TRACEPARENT_RE = re.compile(r"^00-[0-9a-f]{32}-[0-9a-f]{16}-0[01]$")
GUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

RemediationAction = Literal[
    "ROLLBACK_PROMPT_VERSION",
    "TRIP_CIRCUIT_BREAKER",
    "SHIFT_TRAFFIC_FALLBACK_MODEL",
    "ESCALATE_HITL_ONLY",
]


class ObservabilitySink(BaseModel):
    application_insights: str
    log_analytics_workspace: str
    foundry_tracing_enabled: bool
    otel_exporter: str
    auth_mode: str


class PropagatedHop(BaseModel):
    service: str
    protocol: str


class TraceCorrelationSpec(BaseModel):
    standard: str
    traceparent_pattern: str
    mandatory_headers: list[str]
    propagated_hops: list[PropagatedHop]
    genai_semantic_conventions: list[str]


class ReplayBundleSpec(BaseModel):
    storage_tier: str
    deterministic_offline_replay: bool
    allow_live_side_effects_during_replay: bool
    required_fields: list[str]


class ReasoningReplaySpec(BaseModel):
    structured_log_format: str
    pii_redaction_enforced: bool
    redacted_classes: list[str]
    required_reasoning_fields: list[str]
    replay_bundle: ReplayBundleSpec


class RemediationPlaybook(BaseModel):
    failure_pattern: str
    metric: str
    threshold: float = Field(gt=0)
    action: RemediationAction
    cooldown_seconds: int = Field(ge=60)
    auto_execute: bool


class MonitoringRemediationSpec(BaseModel):
    coordination_slis: dict[str, float]
    drift_thresholds: dict[str, float]
    remediation_playbooks: list[RemediationPlaybook]


class TelemetryContract(BaseModel):
    contract_version: str
    platform: str
    exam_objectives: list[str]
    azure_observability_sink: ObservabilitySink
    trace_correlation: TraceCorrelationSpec
    reasoning_logs_and_replay: ReasoningReplaySpec
    monitoring_and_remediation: MonitoringRemediationSpec


class TraceSpanRecord(BaseModel):
    hop_index: int
    service: str
    traceparent: str
    parent_span_id: str | None
    correlation_id: str
    gen_ai_attributes: dict[str, str | int]
    reasoning_log: dict[str, str | float]


class AgentReplayBundle(BaseModel):
    bundle_id: str
    trace_id: str
    correlation_id: str
    prompt_version_sha: str
    memory_snapshot_digest: str
    allow_live_side_effects: bool
    pii_redacted: bool
    ordered_spans: list[TraceSpanRecord]
    recorded_tool_stubs: dict[str, dict[str, str | float]]


class FoundryRemediationStep(BaseModel):
    action: RemediationAction
    rationale: str


class FoundryRemediationPlan(BaseModel):
    root_cause_summary: str
    ordered_actions: list[FoundryRemediationStep]
    replay_verification_step: str


def validate_contract(contract: TelemetryContract, agent_ids: set[str]) -> list[str]:
    errors: list[str] = []
    tc = contract.trace_correlation
    for hdr in ("traceparent", "tracestate", "opsgrid.correlation_id"):
        if hdr not in tc.mandatory_headers:
            errors.append(f"Missing mandatory header: {hdr}")
    required_genai = {
        "gen_ai.system",
        "gen_ai.request.model",
        "gen_ai.usage.input_tokens",
        "gen_ai.usage.output_tokens",
        "gen_ai.agent.name",
        "gen_ai.tool.name",
    }
    missing_genai = required_genai - set(tc.genai_semantic_conventions)
    if missing_genai:
        errors.append(f"Missing GenAI OTel attributes: {sorted(missing_genai)}")

    hop_services = {h.service for h in tc.propagated_hops}
    for core_agent in ("coordinator_agent", "triage_classifier", "diagnostics_agent", "compliance_auditor_agent"):
        if core_agent not in hop_services or core_agent not in agent_ids:
            errors.append(f"Agent hop parity failed for: {core_agent}")

    rr = contract.reasoning_logs_and_replay
    if not rr.pii_redaction_enforced:
        errors.append("PII redaction must be enforced on structured reasoning logs")
    if rr.replay_bundle.allow_live_side_effects_during_replay:
        errors.append("Replay bundle must forbid live production side effects")
    if not rr.replay_bundle.deterministic_offline_replay:
        errors.append("Replay bundle must enforce deterministic offline replay")

    patterns = {p.failure_pattern for p in contract.monitoring_and_remediation.remediation_playbooks}
    expected_patterns = {
        "groundedness_regression",
        "coordination_loop_storm",
        "token_cost_runaway",
        "tool_accuracy_degradation",
    }
    if patterns != expected_patterns:
        errors.append(f"Remediation playbooks incomplete: {sorted(expected_patterns - patterns)}")
    return errors


def _sha_short(payload: str) -> str:
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def build_and_save_replay_bundle(out_path: Path) -> AgentReplayBundle:
    # Standard W3C Trace Context spec example trace ID (32 lowercase hex, no hyphens)
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    corr_id = "corr-inc-2048"
    prompt_sha = "sha256:9d4f2c18e7b1"
    mem_digest = _sha_short("cosmos-diskann-tenant-alpha-v42")

    hops = [
        ("coordinator_agent", "00f067aa0ba902b7", None, "gpt-4.1", 420, 145, "delegate_subagent", "Decompose substation alert and route to triage", 0.96),
        ("triage_classifier", "a1b2c3d4e5f60102", "00f067aa0ba902b7", "gpt-4.1-mini", 310, 72, "read_telemetry_snapshot", "Classify SEV-1 voltage oscillation on feeder B4", 0.94),
        ("diagnostics_agent", "a1b2c3d4e5f60203", "a1b2c3d4e5f60102", "gpt-4.1", 890, 260, "query_foundry_iq_runbooks", "Correlate runbook SOP-44 with Cosmos incident memory", 0.71),
        ("apim_mcp_gateway", "a1b2c3d4e5f60304", "a1b2c3d4e5f60203", "mcp-router", 120, 48, "mcp_fetch_breaker_state", "Enforce agent ACL and return sanitized telemetry", 0.99),
        ("compliance_auditor_agent", "a1b2c3d4e5f60405", "a1b2c3d4e5f60304", "gpt-4.1-mini", 280, 95, "write_audit_decision", "Hold autonomous mutation; log policy check result", 0.97),
    ]

    spans: list[TraceSpanRecord] = []
    for idx, (svc, sid, parent, model, in_tok, out_tok, tool, rationale, conf) in enumerate(hops, start=1):
        tp = f"00-{trace_id}-{sid}-01"
        if not W3C_TRACEPARENT_RE.match(tp):
            raise ValueError(f"Invalid W3C traceparent generated: {tp}")
        spans.append(
            TraceSpanRecord(
                hop_index=idx,
                service=svc,
                traceparent=tp,
                parent_span_id=parent,
                correlation_id=corr_id,
                gen_ai_attributes={
                    "gen_ai.system": "azure.ai.foundry",
                    "gen_ai.request.model": model,
                    "gen_ai.usage.input_tokens": in_tok,
                    "gen_ai.usage.output_tokens": out_tok,
                    "gen_ai.agent.name": svc,
                    "gen_ai.tool.name": tool,
                },
                reasoning_log={
                    "decision_rationale": rationale,
                    "prompt_version_sha": prompt_sha,
                    "tool_args_hash": _sha_short(f"{svc}:{tool}:{corr_id}"),
                    "memory_snapshot_digest": mem_digest,
                    "confidence_score": conf,
                },
            )
        )

    bundle = AgentReplayBundle(
        bundle_id="replay-opsgrid-inc-2048",
        trace_id=trace_id,
        correlation_id=corr_id,
        prompt_version_sha=prompt_sha,
        memory_snapshot_digest=mem_digest,
        allow_live_side_effects=False,
        pii_redacted=True,
        ordered_spans=spans,
        recorded_tool_stubs={
            "read_telemetry_snapshot": {"feeder": "B4", "voltage_kv": 118.4, "status": "oscillating"},
            "mcp_fetch_breaker_state": {"breaker": "BRK-09", "state": "CLOSED", "load_pct": 89.2},
        },
    )

    serialized = json.dumps(bundle.model_dump(), indent=2) + "\n"
    if GUID_RE.search(serialized) or EMAIL_RE.search(serialized):
        raise ValueError("Privacy guard failed: GUID or email detected in replay bundle")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(serialized, encoding="utf-8")
    return bundle


def evaluate_drift_incident(contract: TelemetryContract) -> list[tuple[str, str, str, int]]:
    # Post-rollout telemetry incident on diagnostics_agent (prompt sha256:9d4f2c18e7b1)
    observed = {
        "groundedness_drop_pct": round((0.94 - 0.71) / 0.94 * 100.0, 1),   # 24.5% drop
        "loop_abort_rate_pct": 14.5,                                        # up from 1.2%
        "tokens_per_incident_spike_pct": round((6426 - 4200) / 4200 * 100.0, 1),  # +53.0%
        "tool_call_accuracy_drop_pct": round((0.96 - 0.95) / 0.96 * 100.0, 1),    # 1.0% (OK)
    }
    triggered: list[tuple[str, str, str, int]] = []
    for pb in contract.monitoring_and_remediation.remediation_playbooks:
        val = observed[pb.metric]
        if val > pb.threshold:
            triggered.append((pb.failure_pattern, f"{val:.1f}% > {pb.threshold:.1f}%", pb.action, pb.cooldown_seconds))
    return triggered


def main() -> None:
    load_dotenv()
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")

    agent_spec = load_and_validate_contract(Path("architecture/agent-contracts.yaml"))
    agent_ids = {a.id for a in agent_spec.agents}
    contract = TelemetryContract.model_validate_json(
        Path("architecture/telemetry-contract.json").read_text(encoding="utf-8")
    )

    errors = validate_contract(contract, agent_ids)
    if errors:
        for err in errors:
            print(f"  FAIL  {err}")
        sys.exit(1)

    bundle = build_and_save_replay_bundle(Path("artifacts/sample-replay-bundle.json"))
    print("[1/3] Observability & Replay Bundle (D1.13)")
    print(f"  PASS  Sink: {contract.azure_observability_sink.application_insights} (Entra ID OTel)")
    print(f"  PASS  W3C Trace: {bundle.trace_id} ({len(bundle.ordered_spans)} correlated hops)")
    print(f"  PASS  Replay saved: artifacts/sample-replay-bundle.json (PII redacted, offline)")

    alerts = evaluate_drift_incident(contract)
    print("\n[2/3] Drift & Regression -> Automated Remediation (D1.14)")
    for pattern, detail, action, cooldown in alerts:
        print(f"  ALERT {pattern:<25} {detail:<14} -> {action} ({cooldown}s)")
    if len(alerts) != 3:
        sys.exit(1)

    instructions = (
        "You are an Exam AI-500 observability architect for Meridian OpsGrid AI. "
        "Given 3 triggered drift alerts after diagnostics_agent prompt rollout sha256:9d4f2c18e7b1, "
        "return the exact ordered remediation steps using only the triggered actions, plus a crisp "
        "root_cause_summary (under 70 chars) and replay_verification_step naming offline replay of "
        "sample-replay-bundle.json (under 70 chars)."
    )
    prompt = json.dumps({"bundle_id": bundle.bundle_id, "triggered_alerts": alerts})

    t0 = time.perf_counter()
    with (
        DefaultAzureCredential() as credential,
        AIProjectClient(endpoint=endpoint, credential=credential) as project_client,
        project_client.get_openai_client() as openai_client,
    ):
        response = openai_client.responses.parse(
            model=model,
            instructions=instructions,
            input=prompt,
            text_format=FoundryRemediationPlan,
        )
    latency_ms = round((time.perf_counter() - t0) * 1000)
    plan: FoundryRemediationPlan = response.output_parsed

    planned_actions = {step.action for step in plan.ordered_actions}
    expected_actions = {a[2] for a in alerts}
    if not expected_actions.issubset(planned_actions):
        print("REMEDIATION PLAN INCOMPLETE")
        sys.exit(1)

    print(f"\n[3/3] Live Foundry v2 Remediation Plan ({latency_ms} ms, keyless Entra ID)")
    print(f"  Root cause: {plan.root_cause_summary}")
    print(f"  Sequence:   {' -> '.join(s.action for s in plan.ordered_actions)}")
    print(f"  Replay QA:  {plan.replay_verification_step}")
    print("-" * 88)
    print(
        f"OBSERVABILITY & REMEDIATION CONTRACT PASSED: {len(bundle.ordered_spans)}-hop W3C trace, "
        f"replay bundle captured, {len(alerts)}/3 drift alerts mapped to automated remediation"
    )


if __name__ == "__main__":
    main()
