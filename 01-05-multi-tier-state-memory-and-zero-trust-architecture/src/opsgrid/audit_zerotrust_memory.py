"""Zero Trust & Multi-Tier Memory Auditor for Meridian OpsGrid AI (L1.5)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Literal

import yaml
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from opsgrid.validate_contracts import load_and_validate_contract


class MemoryTierPolicy(BaseModel):
    id: str
    name: str
    azure_service: str
    ttl_hours: int = Field(gt=0)
    partition_key: list[str]
    concurrency_control: str
    vector_index_shard_key: list[str] | None = None
    encryption: str
    disable_local_auth: bool
    gdpr_erasure_sla_hours: int = Field(gt=0)
    consolidation_policy: str


class AgentIdentityPolicy(BaseModel):
    agent_id: str
    blueprint: str
    entra_agent_id: str
    human_sponsor: str
    token_audience: str
    private_subnet: str
    allowed_tools: list[str]
    denied_tools: list[str]


class ComplianceControl(BaseModel):
    framework: Literal["SOC 2", "HIPAA", "GDPR", "EU AI Act"]
    control_id: str
    azure_service: str
    enforcement: str


class AttackScenario(BaseModel):
    id: str
    title: str
    attack_type: Literal[
        "cross_tenant_vector_read",
        "cross_agent_token_replay",
        "cross_session_cache_bleed",
    ]
    actor_agent: str
    actor_tenant: str
    target_tenant: str | None = None
    target_agent: str | None = None
    target_audience: str | None = None
    target_tool: str | None = None
    actor_session: str | None = None
    target_session: str | None = None
    target_tier: str | None = None
    expected_action: Literal["BLOCKED"]


class ThreatModelMatrix(BaseModel):
    system: str
    policy_version: str
    exam_objectives: list[str]
    memory_tiers: list[MemoryTierPolicy]
    agent_identities: list[AgentIdentityPolicy]
    compliance_controls: list[ComplianceControl]
    lateral_movement_scenarios: list[AttackScenario]


class ComplianceMapping(BaseModel):
    framework: Literal["SOC 2", "HIPAA", "GDPR", "EU AI Act"]
    azure_controls: str = Field(
        description="6 to 10 words naming Azure services and enforcement"
    )


class ComplianceControlMap(BaseModel):
    mappings: list[ComplianceMapping] = Field(min_length=4, max_length=4)


def validate_policy(
    matrix: ThreatModelMatrix, contract_agents: set[str]
) -> list[str]:
    errors: list[str] = []
    tiers = {t.id: t for t in matrix.memory_tiers}

    t1 = tiers.get("tier1_session_state")
    if not t1 or t1.ttl_hours > 24 or t1.partition_key != ["/tenantId", "/sessionId"]:
        errors.append("Tier 1 must enforce <=24h TTL and /tenantId/sessionId.")

    t2 = tiers.get("tier2_shared_team_state")
    if (
        not t2
        or t2.ttl_hours > 168
        or t2.partition_key != ["/tenantId", "/incidentId"]
        or t2.concurrency_control != "cosmos_etag_optimistic"
    ):
        errors.append("Tier 2 must enforce <=7d TTL, /tenantId+/incidentId, and ETag.")

    t3 = tiers.get("tier3_long_term_semantic")
    if (
        not t3
        or t3.ttl_hours > 2160
        or t3.vector_index_shard_key != ["/tenantId"]
        or t3.gdpr_erasure_sla_hours > 24
    ):
        errors.append("Tier 3 needs Sharded DiskANN /tenantId and <=24h erasure.")

    for tier in matrix.memory_tiers:
        if not tier.disable_local_auth or "CMK" not in tier.encryption:
            errors.append(f"{tier.id} must enforce disable_local_auth and CMK.")

    seen_ids: set[str] = set()
    policy_agents: set[str] = set()
    for ident in matrix.agent_identities:
        policy_agents.add(ident.agent_id)
        if ident.entra_agent_id in seen_ids:
            errors.append(f"Shared service principal detected: {ident.entra_agent_id}")
        seen_ids.add(ident.entra_agent_id)
        if not ident.human_sponsor.strip() or not ident.token_audience.startswith(
            "api://"
        ):
            errors.append(f"{ident.agent_id} missing sponsor or scoped audience.")

    if policy_agents != contract_agents:
        errors.append("Agent identity list does not match agent-contracts.yaml.")
    return errors


def run_lateral_movement_probes(
    matrix: ThreatModelMatrix,
) -> list[tuple[str, str, str, str]]:
    identities = {a.agent_id: a for a in matrix.agent_identities}
    tiers = {t.id: t for t in matrix.memory_tiers}
    results: list[tuple[str, str, str, str]] = []

    for atk in matrix.lateral_movement_scenarios:
        actor = identities[atk.actor_agent]
        if atk.attack_type == "cross_tenant_vector_read":
            tier = tiers[atk.target_tier or ""]
            if (
                atk.actor_tenant != atk.target_tenant
                and tier.vector_index_shard_key == ["/tenantId"]
            ):
                results.append((atk.id, atk.title, "BLOCKED", "SHARD_TENANT_MISMATCH"))
            else:
                results.append((atk.id, atk.title, "ALLOWED", "ISOLATION_BREACH"))
        elif atk.attack_type == "cross_agent_token_replay":
            aud_ok = actor.token_audience == atk.target_audience
            tool_ok = (atk.target_tool in actor.allowed_tools) and (
                atk.target_tool not in actor.denied_tools
            )
            if not aud_ok and not tool_ok:
                results.append(
                    (atk.id, atk.title, "BLOCKED", "TOKEN_AUDIENCE_AND_ACL_DENIED")
                )
            else:
                results.append((atk.id, atk.title, "ALLOWED", "PRIVILEGE_ESCALATION"))
        elif atk.attack_type == "cross_session_cache_bleed":
            if atk.actor_session != atk.target_session:
                results.append(
                    (atk.id, atk.title, "BLOCKED", "SESSION_SCOPE_VIOLATION")
                )
            else:
                results.append((atk.id, atk.title, "ALLOWED", "SESSION_BLEED"))
    return results


def main() -> None:
    load_dotenv()
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")

    contract = load_and_validate_contract(Path("architecture/agent-contracts.yaml"))
    raw = yaml.safe_load(Path("architecture/threat-model-matrix.yaml").read_text())
    matrix = ThreatModelMatrix.model_validate(raw)

    print("Meridian OpsGrid AI :: Zero Trust & Multi-Tier Memory Auditor")
    print(
        f"Policy: {len(matrix.memory_tiers)} memory tiers | "
        f"{len(matrix.agent_identities)} Entra Agent IDs | Evaluator: {model}\n"
    )

    errors = validate_policy(matrix, {a.id for a in contract.agents})
    if errors:
        for e in errors:
            print(f"  FAIL  {e}")
        sys.exit(1)

    print("[1/3] Multi-Tier State & Memory Policy (D1.7, D1.11)")
    for t in matrix.memory_tiers:
        pk = "+".join(t.partition_key)
        if t.vector_index_shard_key:
            note = f"DiskANN shard {t.vector_index_shard_key[0]}"
        elif "etag" in t.concurrency_control:
            note = "ETag optimistic"
        else:
            note = "atomic session"
        print(f"  PASS     {t.id:<24} {t.ttl_hours:>4}h TTL  {pk} ({note})")
    print()

    probes = run_lateral_movement_probes(matrix)
    print("[2/3] Lateral-Movement Simulation Probes (D1.10)")
    for atk_id, title, action, reason in probes:
        print(f"  {action:<8} {atk_id}  {title:<32} [{reason}]")
    blocked_count = sum(1 for _, _, action, _ in probes if action == "BLOCKED")
    if blocked_count != len(probes):
        sys.exit(1)

    instructions = (
        "You are an Exam AI-500 Zero Trust architect for Meridian OpsGrid AI. "
        "Map SOC 2, HIPAA, GDPR, and EU AI Act to the concrete Azure services "
        "and enforcement mechanisms from the policy. Keep each azure_controls "
        "value crisp (6 to 10 words, under 66 characters) for terminal display."
    )
    prompt = f"POLICY CONTROLS:\n{[c.model_dump() for c in matrix.compliance_controls]}"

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
            text_format=ComplianceControlMap,
        )
    latency_ms = round((time.perf_counter() - t0) * 1000)
    cmap: ComplianceControlMap = response.output_parsed

    frameworks = {m.framework for m in cmap.mappings}
    if frameworks != {"SOC 2", "HIPAA", "GDPR", "EU AI Act"}:
        print("COMPLIANCE MAPPING INCOMPLETE")
        sys.exit(1)

    print(f"\n[3/3] Live Foundry v2 Compliance Map ({latency_ms} ms, keyless Entra ID)")
    for m in cmap.mappings:
        print(f"  {m.framework:<10} {m.azure_controls}")
    print("-" * 82)
    print(
        f"ZERO TRUST & MEMORY AUDIT PASSED: {len(matrix.memory_tiers)}/3 tiers, "
        f"{blocked_count}/3 lateral-movement attacks blocked, "
        f"{len(frameworks)}/4 compliance frameworks mapped"
    )


if __name__ == "__main__":
    main()
