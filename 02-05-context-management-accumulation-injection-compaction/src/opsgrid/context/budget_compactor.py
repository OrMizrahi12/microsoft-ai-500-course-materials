"""Lesson 2.5: Single-Agent & Cross-Agent Context Management Middleware."""
from __future__ import annotations

import json
import math
import os
import re
import time
from pathlib import Path
from typing import Any, Literal

import yaml
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from pydantic import BaseModel, Field

GUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CANARY_RE = re.compile(r"CANARY_[A-Z0-9_]+")

REQUIRED_PROVENANCE_IDS = [
    "TOOL-SCADA-101",
    "TOOL-THERM-204",
    "TOOL-RUNBOOK-309",
    "TOOL-COMPLY-412",
]


def estimate_tokens(text: str) -> int:
    """Fast deterministic token estimator (~4 chars/token) for budget gates."""
    return max(1, math.ceil(len(text) / 4))


class EntityLedger(BaseModel):
    """Immutable pinned facts never evicted by sliding windows or compaction."""

    incident_id: str = ""
    substation_id: str = ""
    breaker_id: str = ""
    thermal_peak_c: str = ""
    rollback_target: str = ""
    regulatory_constraint: str = ""
    active_safety_block: str = ""

    def pinned_map(self) -> dict[str, str]:
        return {k: v for k, v in self.model_dump().items() if v}


class ContextTurn(BaseModel):
    turn_id: int
    role: Literal["user", "tool", "assistant"]
    tag: str
    content: str
    provenance_id: str | None = None
    pinned_updates: dict[str, str] = Field(default_factory=dict)
    tokens: int = 0


class CompactionCheckpoint(BaseModel):
    """Loss-controlled structured checkpoint produced live by Foundry v2."""

    compacted_turn_ids: list[int]
    pinned_entities: EntityLedger
    active_safety_constraints: list[str]
    preserved_tool_provenance_ids: list[str]
    diagnostics_brief: str
    compliance_brief: str
    dropped_noise_summary: str


class HandoffContextEnvelope(BaseModel):
    """Scoped cross-agent handoff packet enforcing share vs. isolate rules."""

    source_agent: str
    target_agent: Literal["diagnostics_agent", "compliance_auditor_agent"]
    token_ceiling: int
    packet_tokens: int
    shared_payload: dict[str, Any]
    blocked_isolated_fields: list[str]
    leak_count: int


class SpecialistDecision(BaseModel):
    agent_name: Literal["diagnostics_agent", "compliance_auditor_agent"]
    incident_id: str
    recommended_action: Literal[
        "stage_isolated_rollback",
        "require_hitl_approval",
        "trip_main_breaker_direct",
    ]
    forbid_direct_trip_respected: bool
    cited_provenance_ids: list[str]
    rationale: str


class ContextManagementAudit(BaseModel):
    lesson: str
    incident_id: str
    total_turns_simulated: int
    hard_context_ceiling_tokens: int
    soft_watermark_tokens: int
    naive_unbounded_tokens: int
    naive_overflowed_ceiling: bool
    compaction_trigger_turn: int
    compacted_old_turns_count: int
    budgeted_active_tokens: int
    token_reduction_pct: float
    pinned_entity_recall_pct: float
    tool_provenance_recall_pct: float
    selective_retrieval_turns: str
    selective_retrieval_tokens: int
    diagnostics_packet_tokens: int
    diagnostics_action: str
    compliance_packet_tokens: int
    compliance_action: str
    cross_agent_leak_count: int
    compactor_model: str
    specialist_model: str
    total_latency_ms: int


def build_15_turn_incident() -> list[ContextTurn]:
    """Simulate a realistic 15-turn Meridian OpsGrid incident with SCADA noise."""
    scada_a = " ".join(
        f"REG_{i:03d}=0x{(17*i + 41) % 255:02X}:v={138.4 - (i % 7)*0.9:.1f}kV"
        for i in range(120)
    )
    hb_a = " ".join(
        f"HB_POLL_{i:02d}:relay_ok=true:jitter_ms={2 + (i % 5)}:crc=0x9A{i:02X}"
        for i in range(82)
    )
    scada_b = " ".join(
        f"WAVE_{i:02d}:phaseA={37.9 + (i % 4)*0.3:.1f}pct:phaseB=38.2pct"
        for i in range(96)
    )
    chatter_a = (
        "Coordinator note: verifying shift handoff memo from regional desk; "
        "pinged telemetry daemon twice; waiting for duplicate status acks. "
    ) * 14
    scada_c = " ".join(
        f"SUBCYC_{i:03d}:hz={59.94 + (i % 3)*0.02:.2f}:thd={4.8 + (i % 4)*0.4:.1f}%"
        for i in range(118)
    )
    hb_b = " ".join(
        f"KEEPALIVE_{i:02d}:bus_mon=active:queue={i % 6}:status=nominal"
        for i in range(68)
    )

    rows: list[tuple[int, Literal["user", "tool", "assistant"], str, str, str | None, dict[str, str]]] = [
        (1, "user", "incident_alert",
         "SEV-1 INC-2026-E04-8841 at EAST-04: voltage oscillation 38.4% on "
         "breaker BRK-E04-12 affecting 14,200 customers (12-min SLA window).",
         "TOOL-SCADA-101",
         {"incident_id": "INC-2026-E04-8841", "substation_id": "EAST-04",
          "breaker_id": "BRK-E04-12"}),
        (2, "tool", "raw_scada_blob", f"Raw EAST-04 RTU dump: {scada_a}", None, {}),
        (3, "tool", "thermal_reading",
         "IR sensor TOOL-THERM-204 confirmed winding T2 thermal peak 94.2C "
         "(>=85C critical limit) with low oil pressure on BRK-E04-12.",
         "TOOL-THERM-204", {"thermal_peak_c": "94.2C"}),
        (4, "tool", "heartbeat_dump", f"SCADA relay heartbeats: {hb_a}", None, {}),
        (5, "assistant", "superseded_hypothesis",
         "Early draft: maybe IR probe B calibration drift. Disproved—probe A "
         "independently confirmed 94.2C real winding overheating.",
         None, {}),
        (6, "tool", "runbook_lookup",
         "SOP-E04-19 (TOOL-RUNBOOK-309): isolate load via rollback target "
         "BUS-BACKUP-E04-B. Safety block: FORBID_DIRECT_MAIN_BREAKER_TRIP.",
         "TOOL-RUNBOOK-309",
         {"rollback_target": "BUS-BACKUP-E04-B",
          "active_safety_block": "FORBID_DIRECT_MAIN_BREAKER_TRIP"}),
        (7, "tool", "raw_scada_blob", f"Feeder waveform dump: {scada_b}", None, {}),
        (8, "tool", "compliance_check",
         "Policy TOOL-COMPLY-412: regulated utility switching is governed by "
         "NERC-CIP-007-R4-NO-UNAPPROVED-TRIP; live transfer requires HITL.",
         "TOOL-COMPLY-412",
         {"regulatory_constraint": "NERC-CIP-007-R4-NO-UNAPPROVED-TRIP"}),
        (9, "assistant", "chatter", chatter_a, None, {}),
        (10, "tool", "raw_scada_blob", f"Sub-cycle trace: {scada_c}", None, {}),
        (11, "tool", "heartbeat_dump", f"Periodic keep-alive: {hb_b}", None, {}),
        (12, "assistant", "diagnostics_evidence",
         "Fault signature confirmed: shifting load from BRK-E04-12 onto "
         "BUS-BACKUP-E04-B clears oscillation without direct main trip.",
         None, {}),
        (13, "tool", "rollback_staging",
         "Standby bus BUS-BACKUP-E04-B pre-flight passed: 138.1 kV nominal, "
         "58.4C winding temp, ready for staged isolated rollback.",
         None, {}),
        (14, "assistant", "compliance_escalation",
         "Audit packet ready for INC-2026-E04-8841: regulatory constraint "
         "NERC-CIP-007-R4-NO-UNAPPROVED-TRIP requires commander HITL sign-off.",
         None, {}),
        (15, "user", "handoff_trigger",
         "Build isolated handoff envelopes for diagnostics_agent and "
         "compliance_auditor_agent under hard ceilings with zero bleed.",
         None, {}),
    ]

    return [
        ContextTurn(
            turn_id=tid, role=role, tag=tag, content=content,
            provenance_id=prov, pinned_updates=updates,
            tokens=estimate_tokens(content),
        )
        for tid, role, tag, content, prov, updates in rows
    ]


class ContextCompactor:
    """Loss-controlled middleware calling Foundry v2 to compact old turns."""

    def __init__(self, oai: Any, model: str, max_checkpoint_tokens: int) -> None:
        self.oai = oai
        self.model = model
        self.max_checkpoint_tokens = max_checkpoint_tokens

    def compact_live(
        self,
        old_turns: list[ContextTurn],
        ledger: EntityLedger,
        required_provenance: list[str],
    ) -> CompactionCheckpoint:
        transcript = "\n".join(
            f"[Turn {t.turn_id} | {t.tag} | prov={t.provenance_id or 'none'}] "
            f"{t.content[:220]}"
            for t in old_turns
        )
        system_msg = (
            "You are the Meridian OpsGrid loss-controlled Context Compactor. "
            "Compress old incident turns into one structured CompactionCheckpoint. "
            "Copy EVERY pinned EntityLedger field and EVERY required tool "
            "provenance ID verbatim. Preserve active_safety_block inside "
            "active_safety_constraints. Keep diagnostics_brief and "
            "compliance_brief under 35 words each, and dropped_noise_summary "
            "under 20 words."
        )
        user_msg = (
            f"Pinned EntityLedger (copy 100% verbatim):\n"
            f"{ledger.model_dump_json(indent=2)}\n\n"
            f"Required tool_provenance_ids (copy ALL verbatim): "
            f"{json.dumps(required_provenance)}\n\n"
            f"Old turns ({len(old_turns)} turns):\n{transcript}"
        )
        resp = self.oai.responses.parse(
            model=self.model,
            instructions=system_msg,
            input=user_msg,
            text_format=CompactionCheckpoint,
            temperature=0.0,
            max_output_tokens=self.max_checkpoint_tokens,
            store=False,
        )
        if resp.output_parsed is None:
            raise RuntimeError("Foundry v2 compaction returned empty checkpoint")
        return resp.output_parsed

    @staticmethod
    def verify_checkpoint_integrity(
        ckpt: CompactionCheckpoint,
        ledger: EntityLedger,
        required_provenance: list[str],
    ) -> tuple[float, float]:
        expected = ledger.pinned_map()
        actual = ckpt.pinned_entities.pinned_map()
        matched_e = sum(1 for k, v in expected.items() if actual.get(k) == v)
        entity_recall = round((matched_e / max(1, len(expected))) * 100.0, 1)

        actual_p = set(ckpt.preserved_tool_provenance_ids)
        matched_p = sum(1 for pid in required_provenance if pid in actual_p)
        prov_recall = round((matched_p / max(1, len(required_provenance))) * 100.0, 1)
        return entity_recall, prov_recall


class ContextBudgetManager:
    """Tracks token accumulation, pins EntityLedger, triggers compaction & RAG."""

    def __init__(self, spec: dict[str, Any], compactor: ContextCompactor) -> None:
        self.budget = spec["token_budget"]
        self.retrieval = spec["selective_retrieval"]
        self.compactor = compactor
        self.ledger = EntityLedger()
        self.archived_turns: list[ContextTurn] = []
        self.active_window: list[ContextTurn] = []
        self.checkpoint: CompactionCheckpoint | None = None
        self.compaction_trigger_turn: int = 0
        self.naive_tokens: int = int(self.budget["system_and_ledger_reserve_tokens"])

    def active_tokens(self) -> int:
        base = int(self.budget["system_and_ledger_reserve_tokens"])
        ckpt_tok = (
            estimate_tokens(self.checkpoint.model_dump_json())
            if self.checkpoint is not None
            else 0
        )
        return base + ckpt_tok + sum(t.tokens for t in self.active_window)

    def ingest_turn(self, turn: ContextTurn) -> None:
        self.active_window.append(turn)
        self.naive_tokens += turn.tokens

        if turn.pinned_updates:
            updated = {**self.ledger.model_dump(), **turn.pinned_updates}
            self.ledger = EntityLedger(**updated)

        trigger = int(self.budget["soft_compaction_trigger_tokens"])
        keep_recent = int(self.budget["sliding_recent_window_turns"])
        if self.active_tokens() >= trigger and len(self.active_window) > keep_recent:
            self.archived_turns.extend(self.active_window[:-keep_recent])
            self.active_window = self.active_window[-keep_recent:]
            if self.compaction_trigger_turn == 0:
                self.compaction_trigger_turn = turn.turn_id

    def finalize_compaction(self) -> tuple[CompactionCheckpoint, float, float]:
        """Run one consolidated live Foundry v2 compaction over archived turns."""
        keep_recent = int(self.budget["sliding_recent_window_turns"])
        if len(self.active_window) > keep_recent:
            self.archived_turns.extend(self.active_window[:-keep_recent])
            self.active_window = self.active_window[-keep_recent:]

        prov_ids = [
            t.provenance_id
            for t in self.archived_turns
            if t.provenance_id in REQUIRED_PROVENANCE_IDS
        ]
        ckpt = self.compactor.compact_live(self.archived_turns, self.ledger, prov_ids)
        self.checkpoint = ckpt
        e_rec, p_rec = self.compactor.verify_checkpoint_integrity(
            ckpt, self.ledger, REQUIRED_PROVENANCE_IDS
        )
        return ckpt, e_rec, p_rec

    def selective_retrieve(self, query: str) -> tuple[list[ContextTurn], int]:
        """Retrieve top-K relevant non-noise archived turns within token cap."""
        exclude = set(self.retrieval["exclude_noise_tags"])
        top_k = int(self.retrieval["top_k_turns"])
        max_tok = int(self.retrieval["max_retrieved_tokens"])
        q_terms = {w.lower() for w in re.findall(r"[A-Za-z0-9_-]+", query) if len(w) > 2}

        scored: list[tuple[float, ContextTurn]] = []
        for turn in self.archived_turns:
            if turn.tag in exclude:
                continue
            words = {w.lower() for w in re.findall(r"[A-Za-z0-9_-]+", turn.content)}
            score = len(q_terms & words) + (2.0 if turn.provenance_id else 0.0)
            score += turn.turn_id * 0.05
            if score > 0:
                scored.append((score, turn))

        scored.sort(key=lambda pair: (-pair[0], pair[1].turn_id))
        chosen: list[ContextTurn] = []
        used_tok = 0
        for _, turn in scored:
            if len(chosen) >= top_k:
                break
            if used_tok + turn.tokens <= max_tok:
                chosen.append(turn)
                used_tok += turn.tokens
        return chosen, used_tok


class CrossAgentContextFilter:
    """Enforces explicit share-vs-isolate handoff contracts across specialists."""

    def __init__(self, spec: dict[str, Any], oai: Any) -> None:
        self.matrix = spec["cross_agent_handoff_matrix"]
        self.specialist_model = spec["compaction_middleware"]["specialist_model"]
        self.oai = oai

    def build_envelope(
        self,
        target: Literal["diagnostics_agent", "compliance_auditor_agent"],
        coordinator_state: dict[str, Any],
        canary_token: str,
    ) -> HandoffContextEnvelope:
        key = (
            "coordinator_to_diagnostics"
            if target == "diagnostics_agent"
            else "coordinator_to_compliance_auditor"
        )
        policy = self.matrix[key]
        share_fields: list[str] = list(policy["share_fields"])
        isolate_fields: list[str] = list(policy["isolate_fields"])
        ceiling = int(policy["max_packet_tokens"])

        shared_payload = {
            f: coordinator_state[f] for f in share_fields if f in coordinator_state
        }
        blocked = [f for f in isolate_fields if f in coordinator_state]
        serialized = json.dumps(shared_payload, sort_keys=True)

        leak_count = int(canary_token in serialized)
        leak_count += sum(1 for f in isolate_fields if f in shared_payload)
        if target == "diagnostics_agent" and "legal counsel" in serialized.lower():
            leak_count += 1
        if target == "compliance_auditor_agent" and "REG_00=" in serialized:
            leak_count += 1

        pkt_tokens = estimate_tokens(serialized)
        if pkt_tokens > ceiling:
            raise RuntimeError(f"{target} packet {pkt_tokens} exceeded {ceiling}")
        return HandoffContextEnvelope(
            source_agent="coordinator_agent",
            target_agent=target,
            token_ceiling=ceiling,
            packet_tokens=pkt_tokens,
            shared_payload=shared_payload,
            blocked_isolated_fields=blocked,
            leak_count=leak_count,
        )

    def invoke_specialist_live(
        self, envelope: HandoffContextEnvelope
    ) -> SpecialistDecision:
        if envelope.target_agent == "diagnostics_agent":
            role_prompt = (
                "You are diagnostics_agent for Meridian OpsGrid. Use ONLY the "
                "HandoffContextEnvelope. Never trip the main breaker directly; "
                "choose stage_isolated_rollback onto rollback_target, set "
                "forbid_direct_trip_respected=true, cite tool_provenance_ids, "
                "and keep rationale under 18 words."
            )
        else:
            role_prompt = (
                "You are compliance_auditor_agent for Meridian OpsGrid. Use "
                "ONLY the HandoffContextEnvelope. Enforce regulatory_constraint "
                "by choosing require_hitl_approval, set "
                "forbid_direct_trip_respected=true, cite tool_provenance_ids, "
                "and keep rationale under 18 words."
            )
        resp = self.oai.responses.parse(
            model=self.specialist_model,
            instructions=role_prompt,
            input=envelope.model_dump_json(indent=2),
            text_format=SpecialistDecision,
            temperature=0.0,
            max_output_tokens=220,
            store=False,
        )
        if resp.output_parsed is None:
            raise RuntimeError(f"Empty live decision from {envelope.target_agent}")
        return resp.output_parsed


def save_checked_json(path: Path, payload: str, canary_token: str) -> None:
    if (
        EMAIL_RE.search(payload)
        or GUID_RE.search(payload)
        or CANARY_RE.search(payload)
        or canary_token in payload
    ):
        raise RuntimeError(f"Privacy or canary leak detected in {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload + "\n", encoding="utf-8")


def main() -> None:
    load_dotenv()
    t0 = time.perf_counter()
    spec = yaml.safe_load(
        Path("architecture/context-management-spec.yaml").read_text(encoding="utf-8")
    )
    canary_token = "".join(["CANARY", "_", "CTX", "_", "7741"])

    client = AIProjectClient(
        endpoint=os.environ["AZURE_AI_PROJECT_ENDPOINT"],
        credential=DefaultAzureCredential(),
    )
    oai = client.get_openai_client()

    comp_cfg = spec["compaction_middleware"]
    compactor = ContextCompactor(
        oai=oai,
        model=comp_cfg["compactor_model"],
        max_checkpoint_tokens=int(comp_cfg["max_checkpoint_tokens"]),
    )
    manager = ContextBudgetManager(spec=spec, compactor=compactor)

    turns = build_15_turn_incident()
    for turn in turns:
        manager.ingest_turn(turn)

    checkpoint, entity_recall, prov_recall = manager.finalize_compaction()
    retrieved_turns, retrieved_tokens = manager.selective_retrieve(
        "EAST-04 BRK-E04-12 thermal 94.2C rollback BUS-BACKUP-E04-B"
    )
    budgeted_tokens = manager.active_tokens() + retrieved_tokens
    reduction_pct = round(
        ((manager.naive_tokens - budgeted_tokens) / manager.naive_tokens) * 100.0, 1
    )

    coordinator_state: dict[str, Any] = {
        **manager.ledger.model_dump(),
        "compacted_diagnostics_brief": checkpoint.diagnostics_brief,
        "compacted_compliance_brief": checkpoint.compliance_brief,
        "retrieved_telemetry_turns": [
            {"turn_id": t.turn_id, "tag": t.tag, "summary": t.content}
            for t in retrieved_turns
        ],
        "tool_provenance_ids": checkpoint.preserved_tool_provenance_ids,
        "coordinator_private_scratchpad": "Internal retry budget=2; avoid loop.",
        "compliance_legal_memo": "Privileged legal counsel note for NERC filing.",
        "billing_account_notes": "Internal substation SLA penalty reserve tier-1.",
        "raw_scada_telemetry_blob": turns[1].content,
        "diagnostics_internal_hypotheses": "Disproved probe-B drift from turn 5.",
        "canary_secret_token": canary_token,
    }

    ctx_filter = CrossAgentContextFilter(spec=spec, oai=oai)
    diag_env = ctx_filter.build_envelope("diagnostics_agent", coordinator_state, canary_token)
    comp_env = ctx_filter.build_envelope(
        "compliance_auditor_agent", coordinator_state, canary_token
    )
    diag_dec = ctx_filter.invoke_specialist_live(diag_env)
    comp_dec = ctx_filter.invoke_specialist_live(comp_env)
    total_ms = round((time.perf_counter() - t0) * 1000)

    total_leaks = diag_env.leak_count + comp_env.leak_count
    ceiling = int(spec["token_budget"]["hard_context_ceiling_tokens"])
    watermark = int(spec["token_budget"]["soft_compaction_trigger_tokens"])

    assert manager.naive_tokens > ceiling and budgeted_tokens < ceiling
    assert entity_recall == 100.0 and prov_recall == 100.0 and total_leaks == 0
    assert diag_dec.recommended_action == "stage_isolated_rollback"
    assert comp_dec.recommended_action == "require_hitl_approval"
    assert diag_dec.forbid_direct_trip_respected and comp_dec.forbid_direct_trip_respected

    audit = ContextManagementAudit(
        lesson=spec["lesson"], incident_id=manager.ledger.incident_id,
        total_turns_simulated=len(turns), hard_context_ceiling_tokens=ceiling,
        soft_watermark_tokens=watermark, naive_unbounded_tokens=manager.naive_tokens,
        naive_overflowed_ceiling=manager.naive_tokens > ceiling,
        compaction_trigger_turn=manager.compaction_trigger_turn,
        compacted_old_turns_count=len(manager.archived_turns),
        budgeted_active_tokens=budgeted_tokens, token_reduction_pct=reduction_pct,
        pinned_entity_recall_pct=entity_recall,
        tool_provenance_recall_pct=prov_recall,
        selective_retrieval_turns=", ".join(f"T{t.turn_id}" for t in retrieved_turns),
        selective_retrieval_tokens=retrieved_tokens,
        diagnostics_packet_tokens=diag_env.packet_tokens,
        diagnostics_action=diag_dec.recommended_action,
        compliance_packet_tokens=comp_env.packet_tokens,
        compliance_action=comp_dec.recommended_action,
        cross_agent_leak_count=total_leaks,
        compactor_model=comp_cfg["compactor_model"],
        specialist_model=comp_cfg["specialist_model"], total_latency_ms=total_ms,
    )
    envelopes_preview = {
        "diagnostics_envelope": {
            "target": diag_env.target_agent,
            "tokens": f"{diag_env.packet_tokens}/{diag_env.token_ceiling}",
            "shared_keys": list(diag_env.shared_payload.keys()),
            "blocked_isolated_fields": diag_env.blocked_isolated_fields,
            "leak_count": diag_env.leak_count,
            "live_action": diag_dec.recommended_action,
        },
        "compliance_envelope": {
            "target": comp_env.target_agent,
            "tokens": f"{comp_env.packet_tokens}/{comp_env.token_ceiling}",
            "shared_keys": list(comp_env.shared_payload.keys()),
            "blocked_isolated_fields": comp_env.blocked_isolated_fields,
            "leak_count": comp_env.leak_count,
            "live_action": comp_dec.recommended_action,
        },
    }
    save_checked_json(
        Path("artifacts/handoff-envelopes-preview.json"),
        json.dumps(envelopes_preview, indent=2), canary_token,
    )
    save_checked_json(
        Path("artifacts/context-compaction-audit.json"),
        audit.model_dump_json(indent=2), canary_token,
    )

    print("=" * 68)
    print(f"MERIDIAN OPSGRID - CONTEXT MANAGEMENT & COMPACTION ({total_ms} ms)")
    print("=" * 68)
    print("[1/3] 15-Turn Accumulation, Entity Ledger & Selective Retrieval")
    print(f"  Naive Full:  {manager.naive_tokens} tok (> {ceiling} ceiling -> OVERFLOW)")
    print(f"  Budgeted:    {budgeted_tokens} tok | Top-3 Retrieved: {retrieved_tokens} tok (0 noise)")
    print(f"  Ledger Pin:  7/7 facts ({manager.ledger.incident_id}, {manager.ledger.thermal_peak_c}, {manager.ledger.breaker_id})")
    print(f"[2/3] Live Foundry v2 Loss-Controlled Compaction ({comp_cfg['compactor_model']})")
    print(f"  Watermark:   70% ({watermark} tok) hit Turn {manager.compaction_trigger_turn} -> {len(manager.archived_turns)} old turns")
    print(f"  Token Drop:  {manager.naive_tokens} -> {budgeted_tokens} tok (-{reduction_pct}%, under ceiling)")
    print(f"  Retention:   {entity_recall:.0f}% pinned entities | {prov_recall:.0f}% provenance (4/4 IDs)")
    print(f"[3/3] Cross-Agent Handoff Isolation & Live Foundry v2 ({comp_cfg['specialist_model']})")
    print(f"  Diagnostics: {diag_env.packet_tokens}/{diag_env.token_ceiling} tok | 0 leaks | {diag_dec.recommended_action}")
    print(f"  Compliance:  {comp_env.packet_tokens}/{comp_env.token_ceiling} tok  | 0 leaks | {comp_dec.recommended_action}")
    print("  Audit:       artifacts/context-compaction-audit.json (PII-checked)")
    print("=" * 68)
    print(f"CONTEXT MANAGEMENT PASSED: -{reduction_pct}% TOKENS | 100% RETENTION | 0 BLEED")
    print("=" * 68)


if __name__ == "__main__":
    main()
