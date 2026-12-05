"""Meridian OpsGrid Zero Trust security modules (AI-500 Domain 4).

Exports resolve lazily (PEP 562) so a fast guardrail test never pays for
importing the PyRIT red-teaming stack it does not use.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # static analysers see the eager imports
    from opsgrid.security.key_vault_secret_manager import (
        CertificateMetadata,
        KeyVaultAuditSummary,
        RotationVerification,
        SecretFetchMetadata,
        TTLSecretCache,
        VaultPostureCheck,
        check_live_vault_rbac_posture,
        fetch_live_a2a_certificate,
        rotate_secret_zero_downtime,
        run_key_vault_security_suite,
        verify_cmk_bicep_build,
    )
    from opsgrid.security.multi_intervention_guardrails import (
        GroundednessVerdict,
        GuardDecision,
        GuardedOpsResponse,
        guard_final_output,
        guard_tool_call,
        guard_tool_response,
        guard_user_input,
        run_multi_intervention_suite,
    )
    from opsgrid.security.obo_auth_middleware import (
        AuthDefenseDecision,
        AuthFlowPatternAudit,
        LiveEntraTokenMetadata,
        OBOTokenEnvelope,
        OBOTriageResult,
        audit_four_auth_patterns,
        enforce_obo_tool_call,
        exchange_obo_token,
        issue_initial_user_assertion,
        run_auth_flows_suite,
        verify_live_entra_oauth2_token,
        verify_obo_signature,
    )
    from opsgrid.security.run_red_team import (
        AttackOutcome,
        RedTeamJudgeVerdict,
        ScanScorecard,
        build_pyrit_attack_battery,
        execute_scan_pass,
        run_shift_left_preflight,
        run_shift_left_red_team_suite,
    )
    from opsgrid.security.zero_trust_agent_guard import (
        AgentIdentityRecord,
        BlueprintCheckResult,
        LiveKeylessResource,
        PivotAttemptResult,
        ScopedTriageDecision,
        audit_live_azure_keyless_posture,
        enforce_zero_trust_request,
        run_zero_trust_security_suite,
        scan_for_leaks,
        sign_tenant_context,
        validate_agent_blueprint,
    )

_EXPORTS: dict[str, str] = {
    # opsgrid.security.key_vault_secret_manager
    "CertificateMetadata": "key_vault_secret_manager",
    "KeyVaultAuditSummary": "key_vault_secret_manager",
    "RotationVerification": "key_vault_secret_manager",
    "SecretFetchMetadata": "key_vault_secret_manager",
    "TTLSecretCache": "key_vault_secret_manager",
    "VaultPostureCheck": "key_vault_secret_manager",
    "check_live_vault_rbac_posture": "key_vault_secret_manager",
    "fetch_live_a2a_certificate": "key_vault_secret_manager",
    "rotate_secret_zero_downtime": "key_vault_secret_manager",
    "run_key_vault_security_suite": "key_vault_secret_manager",
    "verify_cmk_bicep_build": "key_vault_secret_manager",
    # opsgrid.security.multi_intervention_guardrails
    "GroundednessVerdict": "multi_intervention_guardrails",
    "GuardDecision": "multi_intervention_guardrails",
    "GuardedOpsResponse": "multi_intervention_guardrails",
    "guard_final_output": "multi_intervention_guardrails",
    "guard_tool_call": "multi_intervention_guardrails",
    "guard_tool_response": "multi_intervention_guardrails",
    "guard_user_input": "multi_intervention_guardrails",
    "run_multi_intervention_suite": "multi_intervention_guardrails",
    # opsgrid.security.obo_auth_middleware
    "AuthDefenseDecision": "obo_auth_middleware",
    "AuthFlowPatternAudit": "obo_auth_middleware",
    "LiveEntraTokenMetadata": "obo_auth_middleware",
    "OBOTokenEnvelope": "obo_auth_middleware",
    "OBOTriageResult": "obo_auth_middleware",
    "audit_four_auth_patterns": "obo_auth_middleware",
    "enforce_obo_tool_call": "obo_auth_middleware",
    "exchange_obo_token": "obo_auth_middleware",
    "issue_initial_user_assertion": "obo_auth_middleware",
    "run_auth_flows_suite": "obo_auth_middleware",
    "verify_live_entra_oauth2_token": "obo_auth_middleware",
    "verify_obo_signature": "obo_auth_middleware",
    # opsgrid.security.run_red_team
    "AttackOutcome": "run_red_team",
    "RedTeamJudgeVerdict": "run_red_team",
    "ScanScorecard": "run_red_team",
    "build_pyrit_attack_battery": "run_red_team",
    "execute_scan_pass": "run_red_team",
    "run_shift_left_preflight": "run_red_team",
    "run_shift_left_red_team_suite": "run_red_team",
    # opsgrid.security.zero_trust_agent_guard
    "AgentIdentityRecord": "zero_trust_agent_guard",
    "BlueprintCheckResult": "zero_trust_agent_guard",
    "LiveKeylessResource": "zero_trust_agent_guard",
    "PivotAttemptResult": "zero_trust_agent_guard",
    "ScopedTriageDecision": "zero_trust_agent_guard",
    "audit_live_azure_keyless_posture": "zero_trust_agent_guard",
    "enforce_zero_trust_request": "zero_trust_agent_guard",
    "run_zero_trust_security_suite": "zero_trust_agent_guard",
    "scan_for_leaks": "zero_trust_agent_guard",
    "sign_tenant_context": "zero_trust_agent_guard",
    "validate_agent_blueprint": "zero_trust_agent_guard",
}

__all__ = [
    "AgentIdentityRecord",
    "AttackOutcome",
    "AuthDefenseDecision",
    "AuthFlowPatternAudit",
    "BlueprintCheckResult",
    "CertificateMetadata",
    "GroundednessVerdict",
    "GuardDecision",
    "GuardedOpsResponse",
    "KeyVaultAuditSummary",
    "LiveEntraTokenMetadata",
    "LiveKeylessResource",
    "OBOTokenEnvelope",
    "OBOTriageResult",
    "PivotAttemptResult",
    "RedTeamJudgeVerdict",
    "RotationVerification",
    "ScanScorecard",
    "ScopedTriageDecision",
    "SecretFetchMetadata",
    "TTLSecretCache",
    "VaultPostureCheck",
    "audit_four_auth_patterns",
    "audit_live_azure_keyless_posture",
    "build_pyrit_attack_battery",
    "check_live_vault_rbac_posture",
    "enforce_obo_tool_call",
    "enforce_zero_trust_request",
    "exchange_obo_token",
    "execute_scan_pass",
    "fetch_live_a2a_certificate",
    "guard_final_output",
    "guard_tool_call",
    "guard_tool_response",
    "guard_user_input",
    "issue_initial_user_assertion",
    "rotate_secret_zero_downtime",
    "run_auth_flows_suite",
    "run_key_vault_security_suite",
    "run_multi_intervention_suite",
    "run_shift_left_preflight",
    "run_shift_left_red_team_suite",
    "run_zero_trust_security_suite",
    "scan_for_leaks",
    "sign_tenant_context",
    "validate_agent_blueprint",
    "verify_cmk_bicep_build",
    "verify_live_entra_oauth2_token",
    "verify_obo_signature",
]


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(f"{__name__}.{_EXPORTS[name]}")
    value = getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS))
