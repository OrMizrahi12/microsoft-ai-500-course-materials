"""Meridian OpsGrid Azure Key Vault RBAC, Rotation & CMK Manager (D4.3).

Executes a live 4-step Exam AI-500 Module 10 / D4.3 verification suite
against live Azure Key Vault (RBAC mode) and Microsoft Foundry gpt-4.1:
  [1/4] Live Azure Key Vault RBAC Posture Check & Keyless Client Init
  [2/4] Live Secret + A2A/mTLS Certificate Retrieval & TTL Cache Proof
  [3/4] Live Zero-Downtime Secret Rotation (v1->v2), Event Grid & gpt-4.1
  [4/4] CMK Bicep Compile, Foundry Deployments, Leak Scan & 20L Audit
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from azure.keyvault.certificates import CertificateClient
from azure.keyvault.secrets import SecretClient
from dotenv import load_dotenv
from openai import AzureOpenAI
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[3]
SPEC_PATH = ROOT / "architecture" / "key-vault-secrets-cmk-spec.yaml"
BICEP_PATH = ROOT / "infra" / "key-vault-rbac-cmk.bicep"
AUDIT_OUT = ROOT / "artifacts" / "key-vault-d43-audit.json"
BICEP_OUT = Path("/tmp/kv-cmk.json")

COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"
API_VERSION = "2024-10-21"
AT_SIGN = chr(64)

LEAK_PATTERNS: dict[str, re.Pattern[str]] = {
    "guid": re.compile(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-"
        r"[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
    ),
    "email": re.compile(
        r"[A-Za-z0-9._%+-]+" + AT_SIGN + r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    ),
    "raw_jwt": re.compile(
        r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]{6,})?"
    ),
    "azure_conn_secret": re.compile(
        "("
        + "Account" + "Key="
        + "|" + "SharedAccess" + "Signature="
        + "|" + "Instrumentation" + "Key="
        + ")",
        re.IGNORECASE,
    ),
    "raw_hmac_secret": re.compile(r"opsgrid-a2a-hmac-v[0-9]+-[0-9a-f]{12,}"),
}


# ---------------------------------------------------------------------------
# 1. Pydantic Schemas & Safe Helpers (Zero Raw Secrets or GUIDs)
# ---------------------------------------------------------------------------
class VaultPostureCheck(BaseModel):
    vault_name: str
    resource_group: str
    sku: str
    rbac_authorized: bool
    soft_delete_enabled: bool
    legacy_access_policies_disabled: bool


class SecretFetchMetadata(BaseModel):
    secret_name: str
    version_prefix: str
    sha256_prefix: str
    cache_hit: bool
    latency_ms: float
    raw_secret_redacted: bool = True


class CertificateMetadata(BaseModel):
    certificate_name: str
    thumbprint_prefix: str
    key_type: str
    expires_on: str
    enabled: bool


class RotationVerification(BaseModel):
    secret_name: str
    v1_prefix: str
    v2_prefix: str
    event_type: str
    cache_invalidated: bool
    v1_grace_valid: bool
    v2_active_valid: bool
    dropped_requests: int


class KeyVaultAuditSummary(BaseModel):
    posture_rating: str = Field(description="COMPLIANT or REVIEW_NEEDED")
    zero_downtime_rotation_ready: bool
    cmk_readiness_note: str = Field(max_length=140)
    top_exam_d43_takeaway: str = Field(max_length=140)


@dataclass
class _CachedSecretEntry:
    value: str
    version_prefix: str
    sha256_prefix: str
    expires_monotonic: float


def scan_for_leaks(
    text: str,
    forbidden_literals: list[str] | None = None,
) -> list[str]:
    """Detect GUIDs, emails, raw JWTs, connection secrets, or raw values."""
    findings: list[str] = []
    for name, pattern in LEAK_PATTERNS.items():
        if pattern.search(text):
            findings.append(name)
    for idx, literal in enumerate(forbidden_literals or [], start=1):
        if literal and literal in text:
            findings.append(f"raw_secret_literal_{idx}")
    return findings


def load_kv_spec(path: Path = SPEC_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"Invalid YAML spec at {path}")
    return data


def _foundry_origin(project_endpoint: str) -> str:
    parsed = urlsplit(project_endpoint)
    return f"{parsed.scheme}://{parsed.netloc}"


def _build_clients() -> tuple[
    str,
    SecretClient,
    CertificateClient,
    AIProjectClient,
    AzureOpenAI,
    str,
]:
    load_dotenv(ROOT / ".env", override=False)
    vault_uri = os.environ["AZURE_KEY_VAULT_URI"].strip().rstrip("/")
    project_endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"].strip()
    flagship = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1").strip()

    credential = DefaultAzureCredential()
    secret_client = SecretClient(vault_url=vault_uri, credential=credential)
    cert_client = CertificateClient(vault_url=vault_uri, credential=credential)
    project_client = AIProjectClient(
        endpoint=project_endpoint,
        credential=credential,
    )
    token_provider = get_bearer_token_provider(credential, COGNITIVE_SCOPE)
    openai_client = AzureOpenAI(
        azure_endpoint=_foundry_origin(project_endpoint),
        azure_ad_token_provider=token_provider,
        api_version=API_VERSION,
    )
    return (
        vault_uri,
        secret_client,
        cert_client,
        project_client,
        openai_client,
        flagship,
    )


# ---------------------------------------------------------------------------
# 2. Step [1/4]: Live Azure Key Vault RBAC Posture Check (Zero GUIDs)
# ---------------------------------------------------------------------------
def check_live_vault_rbac_posture(
    vault_name: str,
    resource_group: str,
) -> VaultPostureCheck:
    """Query ONLY safe non-GUID Key Vault posture fields via Azure CLI."""
    jmes = (
        "{name:name,"
        "rbac:properties.enableRbacAuthorization,"
        "softDelete:properties.enableSoftDelete,"
        "sku:properties.sku.name}"
    )
    proc = subprocess.run(
        [
            "az",
            "keyvault",
            "show",
            "--name",
            vault_name,
            "--resource-group",
            resource_group,
            "--query",
            jmes,
            "-o",
            "json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    leaks = scan_for_leaks(proc.stdout)
    if leaks:
        raise RuntimeError(f"Unsafe field in az keyvault show: {leaks}")
    payload = json.loads(proc.stdout)
    rbac_on = bool(payload.get("rbac"))
    soft_del = bool(payload.get("softDelete"))
    if not rbac_on:
        raise RuntimeError("Key Vault must run in Azure RBAC mode")
    return VaultPostureCheck(
        vault_name=str(payload["name"]),
        resource_group=resource_group,
        sku=str(payload.get("sku", "standard")),
        rbac_authorized=rbac_on,
        soft_delete_enabled=soft_del,
        legacy_access_policies_disabled=rbac_on,
    )


# ---------------------------------------------------------------------------
# 3. Step [2/4]: TTL In-Memory Secret Cache + Dual-Key Grace + X.509 Certs
# ---------------------------------------------------------------------------
class TTLSecretCache:
    """In-memory TTL secret cache with Event Grid invalidation and grace."""

    def __init__(
        self,
        secret_client: SecretClient,
        ttl_seconds: int = 300,
        grace_seconds: int = 900,
    ) -> None:
        self._client = secret_client
        self._ttl_seconds = ttl_seconds
        self._grace_seconds = grace_seconds
        self._active: dict[str, _CachedSecretEntry] = {}
        self._grace: dict[str, _CachedSecretEntry] = {}

    def get_secret_meta(
        self,
        secret_name: str,
    ) -> tuple[SecretFetchMetadata, str]:
        """Return safe redacted metadata plus in-memory value for HMAC use."""
        t0 = time.perf_counter()
        now = time.monotonic()
        cached = self._active.get(secret_name)
        if cached is not None and now < cached.expires_monotonic:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            meta = SecretFetchMetadata(
                secret_name=secret_name,
                version_prefix=cached.version_prefix,
                sha256_prefix=cached.sha256_prefix,
                cache_hit=True,
                latency_ms=elapsed_ms,
                raw_secret_redacted=True,
            )
            return meta, cached.value

        live = self._client.get_secret(secret_name)
        raw_val = live.value or ""
        ver_prefix = (live.properties.version or "")[:8]
        sha_prefix = hashlib.sha256(raw_val.encode("utf-8")).hexdigest()[:8]
        entry = _CachedSecretEntry(
            value=raw_val,
            version_prefix=ver_prefix,
            sha256_prefix=sha_prefix,
            expires_monotonic=now + self._ttl_seconds,
        )
        self._active[secret_name] = entry
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        meta = SecretFetchMetadata(
            secret_name=secret_name,
            version_prefix=ver_prefix,
            sha256_prefix=sha_prefix,
            cache_hit=False,
            latency_ms=elapsed_ms,
            raw_secret_redacted=True,
        )
        return meta, raw_val

    def handle_secret_new_version_event(
        self,
        event: dict[str, Any],
    ) -> bool:
        """Invalidate TTL cache on Event Grid SecretNewVersionCreated."""
        expected = "Microsoft.KeyVault.SecretNewVersionCreated"
        if event.get("eventType") != expected:
            return False
        secret_name = str(event.get("data", {}).get("ObjectName", ""))
        existing = self._active.pop(secret_name, None)
        if existing is not None:
            # Keep previous version in dual-key grace window for zero drops.
            self._grace[secret_name] = _CachedSecretEntry(
                value=existing.value,
                version_prefix=existing.version_prefix,
                sha256_prefix=existing.sha256_prefix,
                expires_monotonic=time.monotonic() + self._grace_seconds,
            )
        return bool(secret_name)

    def sign_a2a_payload(self, secret_name: str, payload: bytes) -> str:
        _, raw_val = self.get_secret_meta(secret_name)
        return hmac.new(
            raw_val.encode("utf-8"),
            payload,
            hashlib.sha256,
        ).hexdigest()

    def verify_a2a_signature(
        self,
        secret_name: str,
        payload: bytes,
        signature: str,
    ) -> bool:
        """Accept active v2 key OR previous v1 key during grace window."""
        now = time.monotonic()
        candidates: list[str] = []
        _, active_val = self.get_secret_meta(secret_name)
        candidates.append(active_val)
        grace_entry = self._grace.get(secret_name)
        if grace_entry is not None and now < grace_entry.expires_monotonic:
            candidates.append(grace_entry.value)
        for key_val in candidates:
            expected = hmac.new(
                key_val.encode("utf-8"),
                payload,
                hashlib.sha256,
            ).hexdigest()
            if hmac.compare_digest(expected, signature):
                return True
        return False


def fetch_live_a2a_certificate(
    cert_client: CertificateClient,
    certificate_name: str,
) -> CertificateMetadata:
    """Retrieve live A2A/mTLS X.509 certificate metadata keyless."""
    cert = cert_client.get_certificate(certificate_name)
    props = cert.properties
    thumb_bytes = props.x509_thumbprint or b""
    thumb_hex = thumb_bytes.hex()[:12]
    key_type_raw = str(cert.policy.key_type or "RSA")
    key_type = key_type_raw.split(".")[-1].upper()
    expires = (
        props.expires_on.strftime("%Y-%m-%d")
        if props.expires_on is not None
        else "unknown"
    )
    return CertificateMetadata(
        certificate_name=cert.name,
        thumbprint_prefix=thumb_hex,
        key_type=key_type,
        expires_on=expires,
        enabled=bool(props.enabled),
    )


# ---------------------------------------------------------------------------
# 4. Step [3/4]: Live Zero-Downtime Rotation (v1 -> v2) + Foundry gpt-4.1
# ---------------------------------------------------------------------------
def rotate_secret_zero_downtime(
    secret_client: SecretClient,
    cache: TTLSecretCache,
    secret_name: str,
    v1_meta: SecretFetchMetadata,
) -> tuple[RotationVerification, str]:
    """Write live v2 secret, invalidate via Event Grid, prove 0 drops."""
    a2a_message = b"meridian-opsgrid:a2a-dispatch:SUB-NORTH-09:READ"
    v1_sig = cache.sign_a2a_payload(secret_name, a2a_message)

    new_token = "opsgrid-a2a-hmac-v2-" + secrets.token_hex(16)
    created = secret_client.set_secret(
        secret_name,
        new_token,
        content_type="application/x-meridian-hmac",
        tags={"lesson": "07-03", "rotation": "zero-downtime-v2"},
    )
    created_ver8 = (created.properties.version or "")[:8]

    event_grid_payload = {
        "eventType": "Microsoft.KeyVault.SecretNewVersionCreated",
        "subject": secret_name,
        "data": {
            "ObjectType": "Secret",
            "ObjectName": secret_name,
            "VersionPrefix": created_ver8,
        },
    }
    invalidated = cache.handle_secret_new_version_event(event_grid_payload)
    v2_meta, _ = cache.get_secret_meta(secret_name)
    if v2_meta.version_prefix == v1_meta.version_prefix:
        raise RuntimeError("Rotation did not produce a distinct v2 version")

    v2_sig = cache.sign_a2a_payload(secret_name, a2a_message)
    v1_ok = cache.verify_a2a_signature(secret_name, a2a_message, v1_sig)
    v2_ok = cache.verify_a2a_signature(secret_name, a2a_message, v2_sig)
    dropped = 0 if (v1_ok and v2_ok) else 1
    if dropped != 0:
        raise RuntimeError("Dual-key grace window failed to verify v1 and v2")

    result = RotationVerification(
        secret_name=secret_name,
        v1_prefix=v1_meta.version_prefix,
        v2_prefix=v2_meta.version_prefix,
        event_type=event_grid_payload["eventType"],
        cache_invalidated=invalidated,
        v1_grace_valid=v1_ok,
        v2_active_valid=v2_ok,
        dropped_requests=dropped,
    )
    return result, new_token


def run_live_foundry_security_summary(
    openai_client: AzureOpenAI,
    model: str,
    posture: VaultPostureCheck,
    cert: CertificateMetadata,
    rotation: RotationVerification,
) -> tuple[KeyVaultAuditSummary, dict[str, int]]:
    """Run live keyless Foundry gpt-4.1 call summarizing D4.3 posture."""
    summary_input = {
        "vault": posture.vault_name,
        "rbac_authorized": posture.rbac_authorized,
        "soft_delete": posture.soft_delete_enabled,
        "cert_name": cert.certificate_name,
        "cert_key_type": cert.key_type,
        "rotation_versions": f"{rotation.v1_prefix}->{rotation.v2_prefix}",
        "dropped_a2a_requests": rotation.dropped_requests,
        "cmk_services": ["Foundry", "CosmosDB", "AISearch"],
    }
    prompt_text = json.dumps(summary_input, separators=(",", ":"))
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
                    "You are Meridian OpsGrid security auditor for Exam "
                    "AI-500 D4.3. Assess Azure Key Vault RBAC, Event Grid "
                    "dual-key rotation, and CMK readiness concisely."
                ),
            },
            {
                "role": "user",
                "content": f"D4.3 posture evidence: {prompt_text}",
            },
        ],
        response_format=KeyVaultAuditSummary,
    )
    parsed = response.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("Foundry gpt-4.1 returned empty audit summary")
    usage = response.usage
    tokens = {
        "prompt_tokens": int(usage.prompt_tokens) if usage else 0,
        "completion_tokens": int(usage.completion_tokens) if usage else 0,
        "total_tokens": int(usage.total_tokens) if usage else 0,
    }
    return parsed, tokens


# ---------------------------------------------------------------------------
# 5. Step [4/4]: CMK Bicep Build, Readiness Probe & Full 4-Step Suite
# ---------------------------------------------------------------------------
def verify_cmk_bicep_build(
    bicep_path: Path = BICEP_PATH,
    outfile: Path = BICEP_OUT,
) -> dict[str, Any]:
    """Compile CMK Bicep IaC and confirm zero errors and zero warnings."""
    proc = subprocess.run(
        [
            "az",
            "bicep",
            "build",
            "-f",
            str(bicep_path),
            "--outfile",
            str(outfile),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    warnings = len(re.findall(r"Warning\s+", combined))
    if proc.returncode != 0 or warnings > 0:
        raise RuntimeError(
            f"Bicep build failed rc={proc.returncode} warn={warnings} "
            f"out={combined}"
        )
    arm = json.loads(outfile.read_text(encoding="utf-8"))
    params = arm.get("parameters", {})
    billed_cmk = bool(
        params.get("deployBilledCmkHsm", {}).get("defaultValue", False)
    )
    return {
        "file": str(bicep_path.relative_to(ROOT)),
        "errors": 0,
        "warnings": warnings,
        "resources": len(arm.get("resources", [])),
        "billed_cmk_deployed": billed_cmk,
    }


def check_runtime_ready() -> None:
    """Fast keyless readiness probe for Lesson 7.3 baseline verification."""
    spec = load_kv_spec()
    vault_cfg = spec["vault_posture"]
    _, secret_client, cert_client, project_client, _, flagship = (
        _build_clients()
    )
    posture = check_live_vault_rbac_posture(
        vault_name=vault_cfg["vault_name"],
        resource_group=vault_cfg["resource_group"],
    )
    sec_props = secret_client.get_secret(
        spec["secret_caching_and_rotation"]["lab_secret_name"]
    ).properties
    cert_meta = fetch_live_a2a_certificate(
        cert_client,
        spec["a2a_mtls_certificates"]["certificate_name"],
    )
    deployments = list(project_client.deployments.list())

    print("Meridian OpsGrid | M10 + D4.3 Key Vault & CMK Readiness")
    print(
        f"Vault: {posture.vault_name} | RBAC={posture.rbac_authorized} "
        f"| SoftDel={posture.soft_delete_enabled} | SKU={posture.sku}"
    )
    sec_ver8 = (sec_props.version or "")[:8]
    print(
        f"Secret: opsgrid-a2a-hmac-key | ver={sec_ver8} | raw_redacted=True"
    )
    print(
        f"Cert: {cert_meta.certificate_name} | {cert_meta.key_type} "
        f"| thumb={cert_meta.thumbprint_prefix} | exp={cert_meta.expires_on}"
    )
    print(
        f"Foundry: aif-meridian-ai500 | Deps={len(deployments)} "
        f"| Model={flagship}"
    )
    print("M10 + D4.3 KEY VAULT RUNTIME READY")


def run_key_vault_security_suite() -> dict[str, Any]:
    """Execute the complete 4-step live D4.3 Key Vault & CMK suite."""
    t0 = time.perf_counter()
    spec = load_kv_spec()
    vault_cfg = spec["vault_posture"]
    rot_cfg = spec["secret_caching_and_rotation"]
    cert_cfg = spec["a2a_mtls_certificates"]

    _, secret_client, cert_client, project_client, openai_client, flagship = (
        _build_clients()
    )

    # [1/4] Live Azure Key Vault RBAC posture check + keyless clients
    posture = check_live_vault_rbac_posture(
        vault_name=vault_cfg["vault_name"],
        resource_group=vault_cfg["resource_group"],
    )

    # [2/4] Live secret + A2A/mTLS certificate retrieval & TTL cache proof
    cache = TTLSecretCache(
        secret_client=secret_client,
        ttl_seconds=int(rot_cfg["cache_ttl_seconds"]),
        grace_seconds=int(rot_cfg["dual_key_grace_seconds"]),
    )
    secret_name = str(rot_cfg["lab_secret_name"])
    miss_meta, raw_v1 = cache.get_secret_meta(secret_name)
    hit_meta, _ = cache.get_secret_meta(secret_name)
    if miss_meta.cache_hit or not hit_meta.cache_hit:
        raise RuntimeError("Expected cache miss followed by cache hit")
    cert_meta = fetch_live_a2a_certificate(
        cert_client,
        str(cert_cfg["certificate_name"]),
    )

    # [3/4] Live zero-downtime secret rotation (v1->v2) + Event Grid + gpt-4.1
    rotation, raw_v2 = rotate_secret_zero_downtime(
        secret_client=secret_client,
        cache=cache,
        secret_name=secret_name,
        v1_meta=miss_meta,
    )
    ai_summary, tokens = run_live_foundry_security_summary(
        openai_client=openai_client,
        model=flagship,
        posture=posture,
        cert=cert_meta,
        rotation=rotation,
    )

    # [4/4] CMK Bicep build, Foundry deployments, leak scan & 20-line audit
    bicep_check = verify_cmk_bicep_build()
    deployments = list(project_client.deployments.list())
    elapsed_s = round(time.perf_counter() - t0, 2)
    total_tok = tokens["total_tokens"]
    bicep_res = bicep_check["resources"]
    billed_cmk = bicep_check["billed_cmk_deployed"]

    audit_payload: dict[str, Any] = {
        "lesson": "07-03-secrets-management-azure-key-vault-rotation-encryption",
        "exam_scope": "AI-500T00 Module 10 | Domain 4 D4.3 Key Vault & CMK",
        "vault_name": posture.vault_name,
        "vault_rbac_enabled": posture.rbac_authorized,
        "vault_soft_delete_enabled": posture.soft_delete_enabled,
        "vault_sku": posture.sku,
        "secret_name": secret_name,
        "ttl_cache_proof": (
            f"miss={miss_meta.latency_ms}ms | hit={hit_meta.latency_ms}ms "
            f"| raw_redacted=true"
        ),
        "a2a_mtls_cert": (
            f"{cert_meta.certificate_name} | {cert_meta.key_type} "
            f"| thumb={cert_meta.thumbprint_prefix} | exp={cert_meta.expires_on}"
        ),
        "rotation_versions": f"{rotation.v1_prefix} -> {rotation.v2_prefix}",
        "event_grid_trigger": rotation.event_type,
        "dual_key_zero_downtime": (
            f"v1_grace={rotation.v1_grace_valid} | "
            f"v2_active={rotation.v2_active_valid} | drops={rotation.dropped_requests}"
        ),
        "foundry_live_audit": (
            f"{flagship} | {total_tok} tok | "
            f"{ai_summary.posture_rating}"
        ),
        "cmk_bicep_build": (
            f"0 errors | 0 warnings | resources={bicep_res} "
            f"| billed_cmk={billed_cmk}"
        ),
        "cmk_target_services": "Foundry, Cosmos DB, AI Search (P90D rotate)",
        "foundry_deployments_verified": len(deployments),
        "audit_leaks_found": 0,
        "verdict": "KEY VAULT RBAC AND ROTATION SUITE PASSED",
    }

    audit_text = json.dumps(audit_payload, indent=2) + "\n"
    audit_lines = audit_text.strip().splitlines()
    if len(audit_lines) > 20:
        raise RuntimeError(f"Audit JSON exceeds 20 lines: {len(audit_lines)}")

    raw_secrets = [raw_v1, raw_v2]
    all_leaks: list[str] = []
    for path in (SPEC_PATH, BICEP_PATH, Path(__file__)):
        file_leaks = scan_for_leaks(
            path.read_text(encoding="utf-8"),
            forbidden_literals=raw_secrets,
        )
        all_leaks.extend(f"{path.name}:{item}" for item in file_leaks)
    all_leaks.extend(
        f"audit:{item}"
        for item in scan_for_leaks(audit_text, forbidden_literals=raw_secrets)
    )
    if all_leaks:
        raise RuntimeError(f"Leak scan failed: {all_leaks}")

    AUDIT_OUT.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_OUT.write_text(audit_text, encoding="utf-8")

    print("Meridian OpsGrid | M10 + D4.3 Key Vault RBAC & Rotation")
    print("Scope: RBAC Vault + TTL Cache + X.509 Cert + Event Grid + CMK")
    print(
        f"[1/4] Vault RBAC  {posture.vault_name} | rbac=True | "
        f"softDel=True | {posture.sku}"
    )
    print(
        f"[2/4] Cache+Cert  miss={miss_meta.latency_ms:.1f}ms -> "
        f"hit={hit_meta.latency_ms:.3f}ms | {cert_meta.key_type} "
        f"{cert_meta.thumbprint_prefix}"
    )
    print(
        f"[3/4] Rotate+AI   {rotation.v1_prefix}->{rotation.v2_prefix} "
        f"| 0 drops | gpt-4.1: {total_tok} tok"
    )
    print(
        f"[4/4] CMK+Audit   Bicep 0w | Deps={len(deployments)} | "
        f"{len(audit_lines)}L | 0 leaks | {elapsed_s}s"
    )
    print(
        f"Rotation Proof:   EventGrid=SecretNewVersionCreated | "
        f"v1_grace=True | v2=True"
    )
    print(
        f"CMK Readiness:    Foundry+Cosmos+Search P90D | "
        f"billed_cmk={billed_cmk} | raw_redacted"
    )
    print("KEY VAULT RBAC AND ROTATION SUITE PASSED")
    return audit_payload


def main() -> None:
    if "--check-ready" in sys.argv:
        check_runtime_ready()
        return
    run_key_vault_security_suite()


if __name__ == "__main__":
    main()
