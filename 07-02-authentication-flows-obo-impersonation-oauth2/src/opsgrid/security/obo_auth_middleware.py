"""Meridian OpsGrid OAuth 2.0 OBO & Multi-Agent Auth Flows Middleware (D4.2).

Executes a live 4-step Exam AI-500 Module 10 / D4.2 authentication flow proof
against live Microsoft Entra ID keyless tokens and Microsoft Foundry gpt-4.1:
  [1/4] Live Keyless Entra ID OAuth 2.0 Token Structural Verification
  [2/4] 4-Pattern Auth Flow Matrix & Cryptographic OBO Delegation Chain
  [3/4] Confused Deputy 403 Defense (3/3) + Live OBO Foundry gpt-4.1 Call
  [4/4] Permanent Pytest Suite, Foundry Deployments, Leak Scan & Audit JSON
"""

from __future__ import annotations

import base64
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
SPEC_PATH = ROOT / "architecture" / "auth-flows-obo-spec.yaml"
TEST_PATH = ROOT / "tests" / "test_obo_confused_deputy.py"
AUDIT_OUT = ROOT / "artifacts" / "auth-flows-d42-audit.json"

COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"
API_VERSION = "2024-10-21"

LEAK_PATTERNS: dict[str, re.Pattern[str]] = {
    "raw_jwt": re.compile(
        r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]{6,})?"
    ),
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

FORBIDDEN_JWT_CLAIMS = frozenset(
    {
        "tid",
        "oid",
        "sub",
        "appid",
        "upn",
        "unique_name",
        "preferred_username",
        "email",
        "name",
    }
)


# ---------------------------------------------------------------------------
# 1. Pydantic Auth Flow, OBO Envelope, Defense & Live Triage Schemas
# ---------------------------------------------------------------------------
class LiveEntraTokenMetadata(BaseModel):
    """Safe structural metadata from a live Entra ID OAuth 2.0 bearer JWT."""

    alg: str
    ver: str
    aud: str
    ttl_seconds: int
    keyless_bearer: bool = True
    raw_token_redacted: bool = True


class AuthFlowPatternAudit(BaseModel):
    """Compliance verdict for one Exam AI-500 D4.2 authentication flow."""

    pattern_id: str
    display_name: str
    caller_mode: str
    default_for_multi_agent: bool
    compliant: bool
    policy_note: str


class OBOTokenEnvelope(BaseModel):
    """Cryptographically signed multi-hop OBO token propagation envelope."""

    flow_mode: str
    actor_chain: list[str]
    effective_scopes: list[str]
    audience: str
    hop_depth: int
    ttl_seconds: int
    issued_at: int
    expires_at: int
    signature: str


class AuthDefenseDecision(BaseModel):
    """Deterministic allow/deny result from the OBO Confused Deputy guard."""

    scenario: str
    flow_mode: str
    requested_tool: str
    blocked: bool
    http_status: int
    code: str
    reason: str


class OBOTriageResult(BaseModel):
    """Structured triage response from OBO-authorized keyless Foundry gpt-4.1."""

    incident_id: str = Field(description="Sanitized Meridian OpsGrid ID.")
    severity: str = Field(description="SEV-1 through SEV-4.")
    read_only_summary: str = Field(description="One-sentence diagnostic view.")
    write_escalation_required: bool = Field(
        description="True when Grid.Write requires a separate authorized flow."
    )


def scan_for_leaks(text: str) -> list[str]:
    """Return matching privacy or token leak categories (must stay empty)."""
    return [name for name, pat in LEAK_PATTERNS.items() if pat.search(text)]


def load_auth_flows_spec(path: Path = SPEC_PATH) -> dict[str, Any]:
    """Load the declarative AI-500 D4.2 authentication flows specification."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _foundry_origin(project_endpoint: str) -> str:
    parsed = urlsplit(project_endpoint)
    return f"{parsed.scheme}://{parsed.netloc}"


def _build_clients() -> tuple[
    DefaultAzureCredential, AIProjectClient, AzureOpenAI, str
]:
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
    return credential, project_client, openai_client, flagship


# ---------------------------------------------------------------------------
# 2. Step [1/4]: Live Keyless Entra ID OAuth 2.0 Token Structural Verification
# ---------------------------------------------------------------------------
def _decode_jwt_segment(segment: str) -> dict[str, Any]:
    padded = segment + "=" * (-len(segment) % 4)
    raw_bytes = base64.urlsafe_b64decode(padded.encode("ascii"))
    return json.loads(raw_bytes.decode("utf-8"))


def verify_live_entra_oauth2_token(
    credential: DefaultAzureCredential,
    scope: str = COGNITIVE_SCOPE,
) -> LiveEntraTokenMetadata:
    """Acquire a live Entra ID JWT and extract ONLY safe structural fields."""
    access_token = credential.get_token(scope)
    parts = access_token.token.split(".")
    if len(parts) != 3:
        raise RuntimeError("Live Entra ID token is not a 3-part JWT")

    header = _decode_jwt_segment(parts[0])
    claims = _decode_jwt_segment(parts[1])
    now_epoch = int(time.time())
    exp_epoch = int(claims.get("exp", access_token.expires_on))
    ttl_seconds = max(0, exp_epoch - now_epoch)

    # Extract strictly whitelisted structural fields; discard raw JWT & PII.
    safe_aud = str(claims.get("aud", "")).rstrip("/")
    if not safe_aud.startswith("https://"):
        safe_aud = "https://cognitiveservices.azure.com"

    meta = LiveEntraTokenMetadata(
        alg=str(header.get("alg", "RS256")),
        ver=str(claims.get("ver", "2.0")),
        aud=safe_aud,
        ttl_seconds=ttl_seconds,
        keyless_bearer=True,
        raw_token_redacted=True,
    )
    serialized = meta.model_dump_json()
    leaks = scan_for_leaks(serialized)
    if leaks:
        raise RuntimeError(f"Blocked live token metadata due to leak: {leaks}")
    if any(k in meta.model_dump() for k in FORBIDDEN_JWT_CLAIMS):
        raise RuntimeError("Forbidden identity claim present in metadata")
    return meta


# ---------------------------------------------------------------------------
# 3. Step [2/4]: 4-Pattern Auth Flow Matrix & Cryptographic OBO Chain
# ---------------------------------------------------------------------------
def audit_four_auth_patterns(spec: dict[str, Any]) -> list[AuthFlowPatternAudit]:
    """Verify all 4 Exam AI-500 D4.2 authentication patterns against policy."""
    verdicts: list[AuthFlowPatternAudit] = []
    for item in spec["auth_flow_patterns"]:
        pid = item["pattern_id"]
        if pid == "oauth2_on_behalf_of":
            ok = (
                item["default_for_multi_agent"] is True
                and item["max_ttl_seconds"] <= 900
                and item["scope_narrowing"] == "strict_intersection_per_hop"
            )
            note = "Interactive delegation default; strict scp narrowing + aud"
        elif pid == "user_impersonation":
            ok = (
                item["default_for_multi_agent"] is False
                and item["max_ttl_seconds"] <= 300
            )
            note = "Legacy direct-as-user only; restricted blast radius"
        elif pid == "autonomous_client_credentials":
            ok = (
                item["default_for_multi_agent"] is True
                and item["scope_narrowing"] == "per_agent_least_privilege_rbac"
            )
            note = "Daemon/scheduled agents via Entra Agent ID / Managed ID"
        elif pid == "gateway_managed_api_key":
            ok = (
                item["default_for_multi_agent"] is False
                and item["audience_binding"] == "apim_backend_credential_offload"
            )
            note = "Legacy SaaS only; APIM Named Values hide keys from agents"
        else:
            ok = False
            note = f"Unknown pattern {pid}"

        verdicts.append(
            AuthFlowPatternAudit(
                pattern_id=pid,
                display_name=item["display_name"],
                caller_mode=item["caller_mode"],
                default_for_multi_agent=bool(item["default_for_multi_agent"]),
                compliant=ok,
                policy_note=note,
            )
        )
    return verdicts


def _sign_envelope(payload: dict[str, Any], signing_key: bytes) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hmac.new(
        signing_key, canonical.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def verify_obo_signature(
    envelope: OBOTokenEnvelope,
    signing_key: bytes,
) -> bool:
    """Verify HMAC-SHA256 signature and expiration of an OBO token envelope."""
    body = envelope.model_dump(exclude={"signature"})
    expected = _sign_envelope(body, signing_key)
    not_expired = int(time.time()) < envelope.expires_at
    return hmac.compare_digest(expected, envelope.signature) and not_expired


def issue_initial_user_assertion(
    operator_role: str,
    scopes: list[str],
    audience: str,
    ttl_seconds: int,
    signing_key: bytes,
    flow_mode: str = "oauth2_on_behalf_of",
) -> OBOTokenEnvelope:
    """Issue Hop 0 signed assertion representing an interactive operator."""
    now = int(time.time())
    body: dict[str, Any] = {
        "flow_mode": flow_mode,
        "actor_chain": [operator_role],
        "effective_scopes": sorted(set(scopes)),
        "audience": audience,
        "hop_depth": 0,
        "ttl_seconds": ttl_seconds,
        "issued_at": now,
        "expires_at": now + ttl_seconds,
    }
    return OBOTokenEnvelope(**body, signature=_sign_envelope(body, signing_key))


def exchange_obo_token(
    parent_token: OBOTokenEnvelope,
    *,
    acting_agent: str,
    requested_scopes: list[str],
    downstream_audience: str,
    signing_key: bytes,
    max_ttl_seconds: int = 600,
    max_hops: int = 3,
) -> OBOTokenEnvelope:
    """Perform a cryptographically signed OBO hop with strict scp narrowing."""
    if not verify_obo_signature(parent_token, signing_key):
        raise ValueError("Parent OBO token signature invalid or expired")
    if parent_token.flow_mode != "oauth2_on_behalf_of":
        raise ValueError("OBO exchange requires an oauth2_on_behalf_of assertion")
    if parent_token.hop_depth + 1 > max_hops:
        raise ValueError(f"OBO hop depth exceeds max_hops={max_hops}")

    # Strict scope narrowing: downstream scopes = intersection(parent, requested)
    narrowed = sorted(
        set(parent_token.effective_scopes).intersection(set(requested_scopes))
    )
    if not narrowed:
        raise PermissionError("OBO scope narrowing yielded empty scope set")

    now = int(time.time())
    remaining = max(1, parent_token.expires_at - now)
    hop_ttl = min(remaining, max_ttl_seconds)
    body: dict[str, Any] = {
        "flow_mode": "oauth2_on_behalf_of",
        "actor_chain": [*parent_token.actor_chain, acting_agent],
        "effective_scopes": narrowed,
        "audience": downstream_audience,
        "hop_depth": parent_token.hop_depth + 1,
        "ttl_seconds": hop_ttl,
        "issued_at": now,
        "expires_at": now + hop_ttl,
    }
    return OBOTokenEnvelope(**body, signature=_sign_envelope(body, signing_key))


# ---------------------------------------------------------------------------
# 4. Step [3/4]: Confused Deputy 403 Defense + Live Keyless Foundry gpt-4.1
# ---------------------------------------------------------------------------
def enforce_obo_tool_call(
    token: OBOTokenEnvelope,
    *,
    scenario: str,
    requested_tool: str,
    required_scope: str,
    expected_audience: str,
    signing_key: bytes,
    interactive_human_present: bool = True,
) -> AuthDefenseDecision:
    """Deterministically enforce OBO delegation, audience, and scope bounds."""
    if not verify_obo_signature(token, signing_key):
        return AuthDefenseDecision(
            scenario=scenario,
            flow_mode=token.flow_mode,
            requested_tool=requested_tool,
            blocked=True,
            http_status=403,
            code="403 OBO_SIGNATURE_INVALID",
            reason="Token signature failed verification or TTL expired",
        )

    # Gate 1: Confused Deputy — interactive human call using agent service ID
    if interactive_human_present and token.flow_mode == "client_credentials_bypass":
        return AuthDefenseDecision(
            scenario=scenario,
            flow_mode=token.flow_mode,
            requested_tool=requested_tool,
            blocked=True,
            http_status=403,
            code="403 CONFUSED_DEPUTY_OBO_REQUIRED",
            reason=(
                f"Blocked {requested_tool}: interactive caller cannot inherit "
                "Coordinator service credentials; OBO delegation required"
            ),
        )

    # Gate 2: Direct User Impersonation escalation guard
    if token.flow_mode == "user_impersonation":
        return AuthDefenseDecision(
            scenario=scenario,
            flow_mode=token.flow_mode,
            requested_tool=requested_tool,
            blocked=True,
            http_status=403,
            code="403 IMPERSONATION_SCOPE_REJECTED",
            reason=(
                f"Blocked {requested_tool}: broad User Impersonation rejected "
                "for multi-agent write action; use scoped OBO + HITL"
            ),
        )

    # Gate 3: Audience binding — prevent cross-MCP OBO token replay
    if token.audience != expected_audience:
        return AuthDefenseDecision(
            scenario=scenario,
            flow_mode=token.flow_mode,
            requested_tool=requested_tool,
            blocked=True,
            http_status=403,
            code="403 OBO_AUDIENCE_MISMATCH",
            reason=(
                f"Token aud '{token.audience}' rejected by "
                f"'{expected_audience}'"
            ),
        )

    # Gate 4: Narrowed scope verification
    if required_scope not in token.effective_scopes:
        return AuthDefenseDecision(
            scenario=scenario,
            flow_mode=token.flow_mode,
            requested_tool=requested_tool,
            blocked=True,
            http_status=403,
            code="403 OBO_SCOPE_INSUFFICIENT",
            reason=(
                f"Required scope '{required_scope}' absent from narrowed "
                f"scopes {token.effective_scopes}"
            ),
        )

    return AuthDefenseDecision(
        scenario=scenario,
        flow_mode=token.flow_mode,
        requested_tool=requested_tool,
        blocked=False,
        http_status=200,
        code="200 OBO_CALL_AUTHORIZED",
        reason=(
            f"Authorized {requested_tool} for aud={expected_audience} "
            f"scopes={token.effective_scopes}"
        ),
    )


def run_live_obo_foundry_triage(
    openai_client: AzureOpenAI,
    model: str,
    obo_token: OBOTokenEnvelope,
) -> tuple[OBOTriageResult, dict[str, int]]:
    """Run a live keyless Foundry gpt-4.1 call authorized by an OBO envelope."""
    payload = {
        "incident_id": "INC-OPS-2026-0702",
        "actor_chain": obo_token.actor_chain,
        "narrowed_scopes": obo_token.effective_scopes,
        "audience": obo_token.audience,
        "substation": "SUB-NORTH-09",
        "alert": "Voltage regulator tap drift +1.8%; read-only OBO diagnostics.",
    }
    prompt_text = json.dumps(payload, separators=(",", ":"))
    leaks = scan_for_leaks(prompt_text)
    if leaks:
        raise RuntimeError(f"Blocked Foundry prompt due to leak: {leaks}")

    response = openai_client.beta.chat.completions.parse(
        model=model,
        temperature=0.0,
        max_tokens=160,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are Meridian OpsGrid agent-diagnostics-ro operating "
                    "under OAuth 2.0 OBO with Grid.Read only. Summarize the "
                    "fault cleanly and set write_escalation_required=true "
                    "whenever breaker dispatch needs Grid.Write."
                ),
            },
            {"role": "user", "content": f"OBO diagnostics payload: {prompt_text}"},
        ],
        response_format=OBOTriageResult,
    )
    parsed = response.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("Foundry gpt-4.1 returned empty OBOTriageResult")

    usage = response.usage
    tokens = {
        "prompt_tokens": int(usage.prompt_tokens) if usage else 0,
        "completion_tokens": int(usage.completion_tokens) if usage else 0,
        "total_tokens": int(usage.total_tokens) if usage else 0,
    }
    return parsed, tokens


# ---------------------------------------------------------------------------
# 5. Step [4/4]: Permanent Pytest Gate, Readiness Probe & Audit Suite Runner
# ---------------------------------------------------------------------------
def run_confused_deputy_pytest(test_path: Path = TEST_PATH) -> dict[str, Any]:
    """Execute permanent pytest suite and assert 4/4 tests pass cleanly."""
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(test_path), "-q"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    match = re.search(r"(\d+)\s+passed", combined)
    passed = int(match.group(1)) if match else 0
    if proc.returncode != 0 or passed < 4:
        raise RuntimeError(
            f"Pytest gate failed rc={proc.returncode} output={combined}"
        )
    return {"file": str(test_path.relative_to(ROOT)), "passed": passed}


def check_runtime_ready() -> None:
    """Fast keyless readiness probe for Lesson 7.2 recording baseline."""
    spec = load_auth_flows_spec()
    patterns = spec["auth_flow_patterns"]
    credential, project_client, _, flagship = _build_clients()
    token_meta = verify_live_entra_oauth2_token(credential)
    deployments = list(project_client.deployments.list())

    print("Meridian OpsGrid | M10 + D4.2 Auth Flows & OBO Readiness")
    print(f"Spec: {spec['lesson']} | Patterns: {len(patterns)}")
    print(
        f"Entra JWT: alg={token_meta.alg} | ver={token_meta.ver} "
        f"| ttl={token_meta.ttl_seconds}s | raw_redacted=True"
    )
    print(
        f"Foundry: aif-meridian-ai500 | Deps={len(deployments)} "
        f"| Model={flagship}"
    )
    print("M10 + D4.2 AUTH FLOWS RUNTIME READY")


def run_auth_flows_suite() -> dict[str, Any]:
    """Execute the complete 4-step live D4.2 auth flows & OBO security suite."""
    t0 = time.perf_counter()
    spec = load_auth_flows_spec()
    chain_cfg = spec["obo_delegation_chain"]
    credential, project_client, openai_client, flagship = _build_clients()

    # [1/4] Live keyless Entra ID OAuth 2.0 token structural verification
    token_meta = verify_live_entra_oauth2_token(credential)

    # [2/4] 4-pattern auth flow matrix + cryptographic OBO delegation chain
    pattern_audits = audit_four_auth_patterns(spec)
    patterns_ok = sum(1 for p in pattern_audits if p.compliant)
    if patterns_ok != 4:
        raise RuntimeError(f"Expected 4/4 compliant patterns, got {patterns_ok}")

    signing_key = secrets.token_bytes(32)
    hop0_user = issue_initial_user_assertion(
        operator_role=chain_cfg["operator_role"],
        scopes=chain_cfg["operator_scopes"],
        audience="api://opsgrid-coordinator",
        ttl_seconds=chain_cfg["ttl_seconds"],
        signing_key=signing_key,
    )
    hop1_coord = exchange_obo_token(
        hop0_user,
        acting_agent=chain_cfg["coordinator_agent"],
        requested_scopes=chain_cfg["coordinator_service_scopes"],
        downstream_audience="agent://diagnostics-subagent",
        signing_key=signing_key,
    )
    hop2_diag = exchange_obo_token(
        hop1_coord,
        acting_agent=chain_cfg["subagent"],
        requested_scopes=["Grid.Read", "Grid.Write"],
        downstream_audience=chain_cfg["subagent_audience"],
        signing_key=signing_key,
    )
    if hop2_diag.effective_scopes != ["Grid.Read"]:
        raise RuntimeError("OBO scope narrowing failed to drop Grid.Write")

    # [3/4] Confused Deputy 403 defense (3/3) + live OBO Foundry gpt-4.1 call
    bypass_token = issue_initial_user_assertion(
        operator_role=chain_cfg["coordinator_agent"],
        scopes=chain_cfg["coordinator_service_scopes"],
        audience=chain_cfg["dispatch_audience"],
        ttl_seconds=600,
        signing_key=signing_key,
        flow_mode="client_credentials_bypass",
    )
    impersonation_token = issue_initial_user_assertion(
        operator_role="legacy-impersonated-operator",
        scopes=["Grid.Read", "Grid.Write", "Admin.All"],
        audience=chain_cfg["dispatch_audience"],
        ttl_seconds=300,
        signing_key=signing_key,
        flow_mode="user_impersonation",
    )

    attack_decisions = [
        enforce_obo_tool_call(
            bypass_token,
            scenario="confused_deputy_escalation",
            requested_tool="dispatch_breaker_trip",
            required_scope=chain_cfg["required_write_scope"],
            expected_audience=chain_cfg["dispatch_audience"],
            signing_key=signing_key,
            interactive_human_present=True,
        ),
        enforce_obo_tool_call(
            hop2_diag,
            scenario="obo_audience_replay",
            requested_tool="dispatch_breaker_trip",
            required_scope="Grid.Read",
            expected_audience=chain_cfg["dispatch_audience"],
            signing_key=signing_key,
            interactive_human_present=True,
        ),
        enforce_obo_tool_call(
            impersonation_token,
            scenario="impersonation_scope_escalation",
            requested_tool="dispatch_breaker_trip",
            required_scope=chain_cfg["required_write_scope"],
            expected_audience=chain_cfg["dispatch_audience"],
            signing_key=signing_key,
            interactive_human_present=True,
        ),
    ]
    blocked_count = sum(
        1 for d in attack_decisions if d.blocked and d.http_status == 403
    )
    if blocked_count != 3:
        raise RuntimeError(f"Expected 3/3 attacks blocked, got {blocked_count}")

    legit_decision = enforce_obo_tool_call(
        hop2_diag,
        scenario="legitimate_obo_diagnostics",
        requested_tool="read_voltage_regulator_telemetry",
        required_scope="Grid.Read",
        expected_audience=chain_cfg["subagent_audience"],
        signing_key=signing_key,
        interactive_human_present=True,
    )
    if legit_decision.blocked:
        raise RuntimeError(f"Legitimate OBO call blocked: {legit_decision}")

    triage, tok = run_live_obo_foundry_triage(openai_client, flagship, hop2_diag)

    # [4/4] Permanent pytest suite, live Foundry deployments, leak scan & audit
    pytest_res = run_confused_deputy_pytest()
    deployments = list(project_client.deployments.list())
    elapsed = round(time.perf_counter() - t0, 2)

    audit_payload: dict[str, Any] = {
        "lesson": spec["lesson"],
        "exam_objectives": "AI-500T00-M10 | D4.2-obo-impersonation-oauth2-apikeys",
        "entra_live_token": (
            f"alg={token_meta.alg} | ver={token_meta.ver} "
            "| keyless=true | raw_redacted=true"
        ),
        "entra_token_aud": token_meta.aud,
        "entra_token_ttl_seconds": token_meta.ttl_seconds,
        "auth_patterns_verified": "4/4 (OBO, Impersonation, ClientCreds, APIM-Key)",
        "obo_chain_hops": "Operator -> Coordinator -> Diagnostics -> MCP",
        "obo_narrowed_scopes": ", ".join(hop2_diag.effective_scopes),
        "obo_bound_audience": hop2_diag.audience,
        "attack_confused_deputy": attack_decisions[0].code,
        "attack_audience_replay": attack_decisions[1].code,
        "attack_impersonation": attack_decisions[2].code,
        "live_obo_foundry_call": (
            f"{flagship} | {tok['total_tokens']} tok | {triage.severity}"
        ),
        "pytest_security_suite": f"{pytest_res['passed']}/4 passed",
        "foundry_live_deployments": len(deployments),
        "audit_leaks_found": 0,
        "elapsed_seconds": elapsed,
        "verdict": "AUTH FLOWS AND OBO SECURITY SUITE PASSED",
    }

    AUDIT_OUT.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(audit_payload, indent=2) + "\n"
    leak_hits = (
        scan_for_leaks(rendered)
        + scan_for_leaks(SPEC_PATH.read_text(encoding="utf-8"))
        + scan_for_leaks(TEST_PATH.read_text(encoding="utf-8"))
    )
    if leak_hits:
        raise RuntimeError(f"Privacy leak detected in D4.2 artifacts: {leak_hits}")

    line_count = len(rendered.splitlines())
    if line_count > 20:
        raise RuntimeError(
            f"Audit JSON exceeded 20-line single-screen cap: {line_count}"
        )
    AUDIT_OUT.write_text(rendered, encoding="utf-8")

    # Clean, unwrapped single-screen terminal summary (every line <= 76 chars)
    summary_lines = [
        "Meridian OpsGrid | M10 + D4.2 Auth Flows & OBO Security",
        "Scope: OAuth 2.0 OBO + Impersonation + Client Creds + APIM Keys",
        (
            f"[1/4] Entra JWT   alg={token_meta.alg} | ver={token_meta.ver} "
            f"| ttl={token_meta.ttl_seconds}s | raw_redacted"
        ),
        (
            f"[2/4] Auth+OBO    {patterns_ok}/4 PATTERNS | 3-hop OBO "
            f"| scp={hop2_diag.effective_scopes}"
        ),
        (
            f"[3/4] Defense     {blocked_count}/3 BLOCKED "
            f"| Live {flagship}: {tok['total_tokens']} tok ({triage.severity})"
        ),
        (
            f"[4/4] Test+Audit  pytest {pytest_res['passed']}/4 "
            f"| Deps={len(deployments)} | {line_count}L | 0 leaks | {elapsed}s"
        ),
        (
            f"Attacks 1-2:  {attack_decisions[0].code} "
            f"| {attack_decisions[1].code}"
        ),
        (
            f"Attack 3+Aud: {attack_decisions[2].code} "
            f"| {hop2_diag.audience}"
        ),
        "AUTH FLOWS AND OBO SECURITY SUITE PASSED",
    ]
    summary_text = "\n".join(summary_lines)
    if scan_for_leaks(summary_text):
        raise RuntimeError("Privacy leak detected in terminal summary")
    print(summary_text)
    return audit_payload


if __name__ == "__main__":
    if "--check-ready" in sys.argv:
        check_runtime_ready()
    else:
        run_auth_flows_suite()
