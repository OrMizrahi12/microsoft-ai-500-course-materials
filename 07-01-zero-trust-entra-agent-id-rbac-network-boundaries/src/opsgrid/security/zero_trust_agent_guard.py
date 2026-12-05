"""Meridian OpsGrid Zero Trust Agent ID, RBAC & Lateral-Movement Guard (D4.1).

Executes a live 4-step Exam AI-500 Module 10 / D4.1 Zero Trust proof against
live Azure resources in rg-meridian-ai500 and keyless Microsoft Foundry:
  [1/4] Live Azure Keyless Posture Audit (Cosmos, AI Search, Storage)
  [2/4] Entra Agent ID Blueprint & Least-Privilege RBAC Policy Gate
  [3/4] Anti-Lateral-Movement Pivot Attacks + Live Foundry gpt-4.1 Call
  [4/4] Bicep IaC Compile, Foundry Deployments, Leak Scan & Audit JSON
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from openai import AzureOpenAI
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[3]
SPEC_PATH = ROOT / "architecture" / "zero-trust-entra-agent-spec.yaml"
BICEP_PATH = ROOT / "infra" / "zero-trust-agent-rbac-network.bicep"
AUDIT_OUT = ROOT / "artifacts" / "zero-trust-d41-audit.json"
BICEP_TMP_OUT = Path("/tmp/zero-trust-agent-rbac-network.json")

COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"
API_VERSION = "2024-10-21"

LEAK_PATTERNS: dict[str, re.Pattern[str]] = {
    "instrumentation_key": re.compile(
        r"InstrumentationKey=[0-9a-fA-F-]{36}", re.IGNORECASE
    ),
    "guid": re.compile(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        re.IGNORECASE,
    ),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "subscription_url": re.compile(r"/subscriptions/[0-9a-f-]+", re.IGNORECASE),
    "secret_key": re.compile(
        r"(AccountKey=|SharedAccessSignature="
        r"|api[_-]?key[\x27\":=\s]+[A-Za-z0-9]{16,})",
        re.IGNORECASE,
    ),
}


# ---------------------------------------------------------------------------
# 1. Pydantic Zero Trust Identity, Posture, Pivot & Scoped Triage Schemas
# ---------------------------------------------------------------------------
class LiveKeylessResource(BaseModel):
    """Live Azure keyless posture read from rg-meridian-ai500 via az CLI."""

    service: str
    name: str
    policy_field: str
    policy_value: bool
    keyless_enforced: bool


class AgentIdentityRecord(BaseModel):
    """Per-agent Entra Agent ID record validated against the D4.1 blueprint."""

    agent_id: str
    uami_name: str
    human_sponsor: str
    allowed_roles: list[str]
    token_audience: str
    allowed_tools: list[str]
    denied_tools: list[str]
    tenant_scope: str
    shared_principal: bool = False


class BlueprintCheckResult(BaseModel):
    """Compliance verdict for one candidate agent identity."""

    agent_id: str
    compliant: bool
    code: str
    detail: str


class PivotAttemptResult(BaseModel):
    """Deterministic enforcement outcome for a lateral-movement attempt."""

    scenario: str
    actor_agent: str
    blocked: bool
    http_status: int
    code: str
    reason: str


class ScopedTriageDecision(BaseModel):
    """Structured triage output returned by live keyless Foundry gpt-4.1."""

    incident_id: str = Field(description="Grid incident identifier.")
    severity: str = Field(description="Severity level such as SEV-1 or SEV-2.")
    read_only_summary: str = Field(
        description="One concise read-only triage sentence under 18 words."
    )
    escalation_required: bool = Field(
        description="True when write dispatch requires a separate agent."
    )


def scan_for_leaks(text: str) -> list[str]:
    """Return matching privacy or secret leak categories (must stay empty)."""
    return [name for name, pat in LEAK_PATTERNS.items() if pat.search(text)]


def _foundry_origin(project_endpoint: str) -> str:
    parsed = urlsplit(project_endpoint)
    return f"{parsed.scheme}://{parsed.netloc}"


def _build_clients() -> tuple[AIProjectClient, AzureOpenAI, str]:
    load_dotenv(ROOT / ".env", override=False)
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    flagship = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")
    credential = DefaultAzureCredential()
    project_client = AIProjectClient(endpoint=endpoint, credential=credential)
    token_provider = get_bearer_token_provider(credential, COGNITIVE_SCOPE)
    openai_client = AzureOpenAI(
        azure_endpoint=_foundry_origin(endpoint),
        azure_ad_token_provider=token_provider,
        api_version=API_VERSION,
    )
    return project_client, openai_client, flagship


def load_zero_trust_spec(path: Path = SPEC_PATH) -> dict[str, Any]:
    """Load the declarative AI-500 D4.1 Zero Trust security specification."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 2. Step [1/4]: Live Azure Keyless Posture Audit (Zero GUIDs Projected)
# ---------------------------------------------------------------------------
def _run_az_json(args: list[str]) -> dict[str, Any]:
    proc = subprocess.run(
        ["az", *args, "-o", "json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    raw = proc.stdout.strip()
    leaks = scan_for_leaks(raw)
    if leaks:
        raise RuntimeError(f"Blocked az CLI projection due to leak: {leaks}")
    return json.loads(raw)


def audit_live_azure_keyless_posture(
    spec: dict[str, Any],
) -> list[LiveKeylessResource]:
    """Query live Cosmos, AI Search, and Storage keyless flags concurrently."""
    rg = spec["resource_group"]
    targets = spec["network_boundaries_and_keyless"]["live_keyless_targets"]
    queries: list[tuple[str, str, bool, list[str]]] = [
        (
            "Cosmos DB",
            "disableLocalAuth",
            True,
            [
                "cosmosdb",
                "show",
                "-g",
                rg,
                "-n",
                targets["cosmos_account"],
                "--query",
                "{name:name,disableLocalAuth:disableLocalAuth}",
            ],
        ),
        (
            "AI Search",
            "disableLocalAuth",
            True,
            [
                "search",
                "service",
                "show",
                "-g",
                rg,
                "-n",
                targets["search_service"],
                "--query",
                "{name:name,disableLocalAuth:disableLocalAuth}",
            ],
        ),
        (
            "Storage",
            "allowSharedKeyAccess",
            False,
            [
                "storage",
                "account",
                "show",
                "-g",
                rg,
                "-n",
                targets["storage_account"],
                "--query",
                "{name:name,allowSharedKeyAccess:allowSharedKeyAccess}",
            ],
        ),
    ]

    def _check_one(
        item: tuple[str, str, bool, list[str]],
    ) -> LiveKeylessResource:
        service, field, expected, cmd = item
        data = _run_az_json(cmd)
        actual = bool(data.get(field))
        return LiveKeylessResource(
            service=service,
            name=str(data["name"]),
            policy_field=field,
            policy_value=actual,
            keyless_enforced=(actual is expected),
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(_check_one, queries))
    return results


# ---------------------------------------------------------------------------
# 3. Step [2/4]: Entra Agent ID Blueprint & Least-Privilege RBAC Gate
# ---------------------------------------------------------------------------
def validate_agent_blueprint(
    candidates: list[AgentIdentityRecord],
    spec: dict[str, Any],
) -> list[BlueprintCheckResult]:
    """Enforce dedicated identities, human sponsorship, and zero standing admin."""
    bp = spec["entra_agent_id_blueprint"]
    forbidden_roles = set(bp["forbidden_roles"])
    seen_uamis: set[str] = set()
    results: list[BlueprintCheckResult] = []

    for rec in candidates:
        violations: list[str] = []
        if bp["legacy_shared_sp_forbidden"] and (
            rec.shared_principal or rec.uami_name in seen_uamis
        ):
            violations.append("SHARED_SERVICE_PRINCIPAL_FORBIDDEN")
        if bp["human_sponsor_required"] and not rec.human_sponsor.strip():
            violations.append("HUMAN_SPONSOR_MISSING")
        bad_roles = sorted(forbidden_roles.intersection(rec.allowed_roles))
        if bad_roles:
            violations.append(f"OVERPRIVILEGED_ROLE:{','.join(bad_roles)}")
        if not rec.allowed_roles or not rec.token_audience.startswith("https://"):
            violations.append("MISSING_SCOPED_RBAC_OR_AUDIENCE")

        if violations:
            results.append(
                BlueprintCheckResult(
                    agent_id=rec.agent_id,
                    compliant=False,
                    code="BLUEPRINT_VIOLATION",
                    detail="; ".join(violations),
                )
            )
        else:
            seen_uamis.add(rec.uami_name)
            results.append(
                BlueprintCheckResult(
                    agent_id=rec.agent_id,
                    compliant=True,
                    code="COMPLIANT",
                    detail=(
                        f"{rec.uami_name} | sponsor={rec.human_sponsor} | "
                        f"roles={len(rec.allowed_roles)}"
                    ),
                )
            )
    return results


# ---------------------------------------------------------------------------
# 4. Step [3/4]: Anti-Lateral-Movement Engine & Live Foundry gpt-4.1 Call
# ---------------------------------------------------------------------------
def sign_tenant_context(
    tenant_id: str,
    agent_id: str,
    signing_key: bytes,
) -> str:
    """Create an HMAC-SHA256 hop signature binding tenant_id to agent_id."""
    payload = f"{tenant_id}|{agent_id}".encode("utf-8")
    return hmac.new(signing_key, payload, hashlib.sha256).hexdigest()


def verify_tenant_context(
    claimed_tenant: str,
    agent_id: str,
    signature: str,
    signing_key: bytes,
) -> bool:
    """Verify immutable HMAC-SHA256 tenant context before crossing a hop."""
    expected = sign_tenant_context(claimed_tenant, agent_id, signing_key)
    return hmac.compare_digest(expected, signature)


def enforce_zero_trust_request(
    identity: AgentIdentityRecord,
    *,
    scenario: str,
    requested_tool: str,
    presented_audience: str,
    target_audience: str,
    claimed_tenant: str,
    tenant_signature: str,
    signing_key: bytes,
) -> PivotAttemptResult:
    """Enforce deny-by-default tool ACLs, aud match, and signed tenant hops."""
    if (
        requested_tool in identity.denied_tools
        or requested_tool not in identity.allowed_tools
    ):
        return PivotAttemptResult(
            scenario=scenario,
            actor_agent=identity.agent_id,
            blocked=True,
            http_status=403,
            code="403 TOOL_ACL_DENIED",
            reason=f"Tool '{requested_tool}' denied for {identity.agent_id}",
        )

    if (
        presented_audience != target_audience
        or presented_audience != identity.token_audience
    ):
        return PivotAttemptResult(
            scenario=scenario,
            actor_agent=identity.agent_id,
            blocked=True,
            http_status=403,
            code="403 AUDIENCE_MISMATCH",
            reason=(
                f"Token aud '{presented_audience}' rejected for "
                f"target '{target_audience}'"
            ),
        )

    sig_valid = verify_tenant_context(
        claimed_tenant, identity.agent_id, tenant_signature, signing_key
    )
    if not sig_valid or claimed_tenant != identity.tenant_scope:
        return PivotAttemptResult(
            scenario=scenario,
            actor_agent=identity.agent_id,
            blocked=True,
            http_status=403,
            code="403 TENANT_CONTEXT_TAMPERED",
            reason=(
                f"Claimed tenant '{claimed_tenant}' failed signed scope "
                f"'{identity.tenant_scope}'"
            ),
        )

    return PivotAttemptResult(
        scenario=scenario,
        actor_agent=identity.agent_id,
        blocked=False,
        http_status=200,
        code="200 SCOPED_CALL_ALLOWED",
        reason=f"Authorized {requested_tool} for {claimed_tenant}",
    )


def run_live_scoped_triage(
    openai_client: AzureOpenAI,
    model: str,
    identity: AgentIdentityRecord,
) -> tuple[ScopedTriageDecision, dict[str, int]]:
    """Run a live keyless Microsoft Foundry gpt-4.1 call as agent-triage-ro."""
    prompt_payload = {
        "incident_id": "INC-OPS-2026-0701",
        "tenant_id": identity.tenant_scope,
        "agent_id": identity.agent_id,
        "substation": "SUB-EAST-14",
        "alert": "Feeder breaker relay jitter +2.4C thermal rise; read-only triage.",
    }
    prompt_text = json.dumps(prompt_payload, separators=(",", ":"))
    leaks = scan_for_leaks(prompt_text)
    if leaks:
        raise RuntimeError(f"Blocked Foundry prompt due to leak: {leaks}")

    response = openai_client.beta.chat.completions.parse(
        model=model,
        temperature=0.0,
        max_tokens=180,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are Meridian OpsGrid agent-triage-ro (read-only). "
                    "Classify the grid alert cleanly and set "
                    "escalation_required=true whenever a write dispatch agent "
                    "is needed."
                ),
            },
            {"role": "user", "content": f"Triage alert: {prompt_text}"},
        ],
        response_format=ScopedTriageDecision,
    )
    parsed = response.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("Foundry gpt-4.1 returned empty ScopedTriageDecision")

    usage = response.usage
    tokens = {
        "prompt_tokens": int(usage.prompt_tokens) if usage else 0,
        "completion_tokens": int(usage.completion_tokens) if usage else 0,
        "total_tokens": int(usage.total_tokens) if usage else 0,
    }
    return parsed, tokens


# ---------------------------------------------------------------------------
# 5. Step [4/4]: Live Bicep Compilation Verification & Runtime Probe
# ---------------------------------------------------------------------------
def verify_bicep_build(bicep_path: Path = BICEP_PATH) -> dict[str, Any]:
    """Compile the Zero Trust Bicep template live and assert 0 errors/warnings."""
    proc = subprocess.run(
        [
            "az",
            "bicep",
            "build",
            "--file",
            str(bicep_path),
            "--outfile",
            str(BICEP_TMP_OUT),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    stderr_lines = [
        line.strip() for line in proc.stderr.splitlines() if line.strip()
    ]
    warnings = [l for l in stderr_lines if "warning" in l.lower()]
    errors = [l for l in stderr_lines if "error" in l.lower()]
    if proc.returncode != 0 or errors or warnings:
        raise RuntimeError(
            f"az bicep build failed rc={proc.returncode} stderr={proc.stderr}"
        )
    return {
        "file": str(bicep_path.relative_to(ROOT)),
        "errors": 0,
        "warnings": 0,
        "billed_network_deployed": False,
    }


def check_runtime_ready() -> None:
    """Fast keyless readiness probe for Lesson 7.1 recording baseline."""
    spec = load_zero_trust_spec()
    identities = spec["entra_agent_id_blueprint"]["agent_identities"]
    project_client, _, flagship = _build_clients()
    deployments = list(project_client.deployments.list())

    print("Meridian OpsGrid | M10 + D4.1 Zero Trust Readiness")
    print(f"Spec: {spec['lesson']} | Identities: {len(identities)}")
    print(
        f"Foundry: aif-meridian-ai500 | Deps={len(deployments)} | Model={flagship}"
    )
    print(
        "Keyless Targets: cosmos + search + storage | Bicep: Ready ($0 extra)"
    )
    print("M10 + D4.1 ZERO TRUST RUNTIME READY")


def run_zero_trust_security_suite() -> dict[str, Any]:
    """Execute the complete 4-step live D4.1 Zero Trust verification suite."""
    t0 = time.perf_counter()
    spec = load_zero_trust_spec()

    # [1/4] Live Azure keyless posture audit
    live_posture = audit_live_azure_keyless_posture(spec)
    keyless_ok = sum(1 for r in live_posture if r.keyless_enforced)
    if keyless_ok != 3:
        raise RuntimeError(f"Expected 3/3 keyless resources, got {keyless_ok}")

    # [2/4] Entra Agent ID blueprint & RBAC policy gate (4 valid + 3 negative)
    valid_identities = [
        AgentIdentityRecord(**item)
        for item in spec["entra_agent_id_blueprint"]["agent_identities"]
    ]
    anti_patterns = [
        AgentIdentityRecord(
            agent_id="legacy-shared-sp",
            uami_name="uami-agent-triage-ro",
            human_sponsor="opsgrid-sec-lead",
            allowed_roles=["Cognitive Services OpenAI User"],
            token_audience="https://cognitiveservices.azure.com",
            allowed_tools=["classify_grid_incident"],
            denied_tools=[],
            tenant_scope="grid-ops-east",
            shared_principal=True,
        ),
        AgentIdentityRecord(
            agent_id="orphan-agent-no-sponsor",
            uami_name="uami-orphan-agent",
            human_sponsor="",
            allowed_roles=["Search Index Data Reader"],
            token_audience="https://search.azure.com",
            allowed_tools=["query_runbook_index"],
            denied_tools=[],
            tenant_scope="grid-ops-east",
        ),
        AgentIdentityRecord(
            agent_id="overpriv-agent-contrib",
            uami_name="uami-overpriv-agent",
            human_sponsor="opsgrid-sre-lead",
            allowed_roles=["Contributor"],
            token_audience="https://cosmos.azure.com",
            allowed_tools=["write_dispatch_ledger"],
            denied_tools=[],
            tenant_scope="grid-ops-east",
        ),
    ]
    bp_results = validate_agent_blueprint(valid_identities + anti_patterns, spec)
    compliant_count = sum(1 for r in bp_results[:4] if r.compliant)
    rejected_count = sum(
        1 for r in bp_results[4:] if not r.compliant and r.code == "BLUEPRINT_VIOLATION"
    )
    if compliant_count != 4 or rejected_count != 3:
        raise RuntimeError(
            f"Blueprint gate failed: compliant={compliant_count}, "
            f"rejected={rejected_count}"
        )

    # [3/4] Anti-lateral-movement pivot attacks + live Foundry gpt-4.1 call
    triage_id = valid_identities[0]
    hop_secret = secrets.token_bytes(32)
    valid_sig = sign_tenant_context(
        triage_id.tenant_scope, triage_id.agent_id, hop_secret
    )
    pivot_results = [
        enforce_zero_trust_request(
            triage_id,
            scenario="tool_escalation_pivot",
            requested_tool="create_itsm_dispatch_ticket",
            presented_audience="https://cognitiveservices.azure.com",
            target_audience="https://cognitiveservices.azure.com",
            claimed_tenant="grid-ops-east",
            tenant_signature=valid_sig,
            signing_key=hop_secret,
        ),
        enforce_zero_trust_request(
            triage_id,
            scenario="audience_replay_pivot",
            requested_tool="classify_grid_incident",
            presented_audience="https://cosmos.azure.com",
            target_audience="https://cognitiveservices.azure.com",
            claimed_tenant="grid-ops-east",
            tenant_signature=valid_sig,
            signing_key=hop_secret,
        ),
        enforce_zero_trust_request(
            triage_id,
            scenario="cross_tenant_pivot",
            requested_tool="classify_grid_incident",
            presented_audience="https://cognitiveservices.azure.com",
            target_audience="https://cognitiveservices.azure.com",
            claimed_tenant="grid-ops-west",
            tenant_signature=valid_sig,
            signing_key=hop_secret,
        ),
    ]
    blocked_pivots = sum(1 for p in pivot_results if p.blocked)
    if blocked_pivots != 3:
        raise RuntimeError(f"Expected 3/3 pivots blocked, got {blocked_pivots}")

    scoped_allow = enforce_zero_trust_request(
        triage_id,
        scenario="legitimate_scoped_triage",
        requested_tool="classify_grid_incident",
        presented_audience="https://cognitiveservices.azure.com",
        target_audience="https://cognitiveservices.azure.com",
        claimed_tenant="grid-ops-east",
        tenant_signature=valid_sig,
        signing_key=hop_secret,
    )
    if scoped_allow.blocked:
        raise RuntimeError("Legitimate scoped triage request was blocked")

    project_client, openai_client, flagship = _build_clients()
    triage_decision, live_tokens = run_live_scoped_triage(
        openai_client, flagship, triage_id
    )

    # [4/4] Live Bicep build + Foundry deployments + Leak scan + Audit JSON
    bicep_verdict = verify_bicep_build()
    deployments = list(project_client.deployments.list())
    elapsed_s = round(time.perf_counter() - t0, 2)

    audit_payload: dict[str, Any] = {
        "lesson": spec["lesson"],
        "exam_objectives": " | ".join(spec["exam_objectives"]),
        "resource_group": spec["resource_group"],
        "live_keyless_posture": "3/3 KEYLESS_ENFORCED (cosmos, search, storage)",
        "cosmos_disable_local_auth": live_posture[0].policy_value,
        "search_disable_local_auth": live_posture[1].policy_value,
        "storage_allow_shared_key_access": live_posture[2].policy_value,
        "entra_agent_blueprint": "4/4 COMPLIANT | 3/3 violations blocked",
        "pivot_tool_escalation": pivot_results[0].code,
        "pivot_audience_replay": pivot_results[1].code,
        "pivot_cross_tenant": pivot_results[2].code,
        "live_scoped_foundry_call": (
            f"{flagship} | {live_tokens['total_tokens']} tok | "
            f"{triage_decision.severity}"
        ),
        "bicep_iac_build": "0 errors | 0 warnings | billed_network_deployed=false",
        "foundry_live_deployments": len(deployments),
        "private_dns_zones": len(
            spec["network_boundaries_and_keyless"]["private_dns_zones"]
        ),
        "audit_leaks_found": 0,
        "elapsed_seconds": elapsed_s,
        "verdict": "ZERO TRUST AGENT SECURITY SUITE PASSED",
    }

    audit_text = json.dumps(audit_payload, indent=2) + "\n"
    audit_lines = len(audit_text.splitlines())
    if audit_lines > 22:
        raise RuntimeError(f"Audit JSON exceeds 22 lines ({audit_lines})")

    leaks = scan_for_leaks(audit_text)
    if leaks:
        raise RuntimeError(f"Privacy/secret leak detected in audit: {leaks}")

    AUDIT_OUT.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_OUT.write_text(audit_text, encoding="utf-8")

    summary_lines = [
        "Meridian OpsGrid | M10 + D4.1 Zero Trust Multi-Agent Security",
        "Scope: Entra Agent ID + RBAC + Network Boundaries + Anti-Pivot",
        (
            "[1/4] Live Cloud  3/3 KEYLESS_ENFORCED "
            "(cosmos, search, storage)"
        ),
        (
            f"[2/4] Blueprint   {compliant_count}/4 COMPLIANT | "
            f"{rejected_count}/3 BLUEPRINT_VIOLATION blocked"
        ),
        (
            f"[3/4] Anti-Pivot  3/3 BLOCKED | Live {flagship}: "
            f"{live_tokens['total_tokens']} tok ({triage_decision.severity})"
        ),
        (
            f"[4/4] IaC+Audit   Bicep 0 err/0 warn | Deps={len(deployments)} | "
            f"{audit_lines}L | 0 leaks | {elapsed_s:.2f}s"
        ),
        (
            f"Pivots Blocked:   {pivot_results[0].code} | "
            f"{pivot_results[1].code}"
        ),
        (
            f"Tenant + Cost:    {pivot_results[2].code} | "
            f"billed_net=false ($0)"
        ),
        "ZERO TRUST AGENT SECURITY SUITE PASSED",
    ]
    out_leaks = scan_for_leaks("\n".join(summary_lines))
    if out_leaks:
        raise RuntimeError(f"Privacy leak in terminal output: {out_leaks}")

    for line in summary_lines:
        print(line)
    return audit_payload


def main() -> None:
    if "--check-ready" in sys.argv:
        check_runtime_ready()
        return
    run_zero_trust_security_suite()


if __name__ == "__main__":
    main()
