"""Permanent security tests for Exam AI-500 D4.2 OBO & Confused Deputy."""

from __future__ import annotations

import secrets

from opsgrid.security.obo_auth_middleware import (
    AUDIT_OUT,
    SPEC_PATH,
    enforce_obo_tool_call,
    exchange_obo_token,
    issue_initial_user_assertion,
    scan_for_leaks,
    verify_obo_signature,
)


def test_obo_chain_narrows_scopes() -> None:
    """Verify hop-by-hop OBO scope intersection, aud binding, and HMAC."""
    key = secrets.token_bytes(32)
    hop0 = issue_initial_user_assertion(
        operator_role="grid-operator-ro",
        scopes=["Grid.Read"],
        audience="api://opsgrid-coordinator",
        ttl_seconds=600,
        signing_key=key,
    )
    hop1 = exchange_obo_token(
        hop0,
        acting_agent="agent-coordinator",
        requested_scopes=["Grid.Read", "Grid.Write"],
        downstream_audience="agent://diagnostics-subagent",
        signing_key=key,
    )
    hop2 = exchange_obo_token(
        hop1,
        acting_agent="agent-diagnostics-ro",
        requested_scopes=["Grid.Read", "Grid.Write"],
        downstream_audience="mcp://diagnostics-ro",
        signing_key=key,
    )

    assert hop2.effective_scopes == ["Grid.Read"]
    assert hop2.audience == "mcp://diagnostics-ro"
    assert hop2.actor_chain == [
        "grid-operator-ro",
        "agent-coordinator",
        "agent-diagnostics-ro",
    ]
    assert verify_obo_signature(hop2, key) is True

    tampered = hop2.model_copy(update={"effective_scopes": ["Grid.Write"]})
    assert verify_obo_signature(tampered, key) is False


def test_confused_deputy_blocks_bypass() -> None:
    """Block read-only user attempting Grid.Write via Coordinator service ID."""
    key = secrets.token_bytes(32)
    bypass = issue_initial_user_assertion(
        operator_role="agent-coordinator",
        scopes=["Grid.Read", "Grid.Write"],
        audience="mcp://dispatch-rw",
        ttl_seconds=600,
        signing_key=key,
        flow_mode="client_credentials_bypass",
    )
    decision = enforce_obo_tool_call(
        bypass,
        scenario="confused_deputy_escalation",
        requested_tool="dispatch_breaker_trip",
        required_scope="Grid.Write",
        expected_audience="mcp://dispatch-rw",
        signing_key=key,
        interactive_human_present=True,
    )
    assert decision.blocked is True
    assert decision.http_status == 403
    assert decision.code == "403 CONFUSED_DEPUTY_OBO_REQUIRED"


def test_obo_audience_replay_blocked() -> None:
    """Block Diagnostics OBO token replayed against Dispatch MCP audience."""
    key = secrets.token_bytes(32)
    hop0 = issue_initial_user_assertion(
        operator_role="grid-operator-ro",
        scopes=["Grid.Read"],
        audience="api://opsgrid-coordinator",
        ttl_seconds=600,
        signing_key=key,
    )
    hop1 = exchange_obo_token(
        hop0,
        acting_agent="agent-diagnostics-ro",
        requested_scopes=["Grid.Read"],
        downstream_audience="mcp://diagnostics-ro",
        signing_key=key,
    )
    decision = enforce_obo_tool_call(
        hop1,
        scenario="obo_audience_replay",
        requested_tool="dispatch_breaker_trip",
        required_scope="Grid.Read",
        expected_audience="mcp://dispatch-rw",
        signing_key=key,
        interactive_human_present=True,
    )
    assert decision.blocked is True
    assert decision.http_status == 403
    assert decision.code == "403 OBO_AUDIENCE_MISMATCH"


def test_impersonation_rejected_zero_leaks() -> None:
    """Block broad User Impersonation and enforce zero JWT/GUID leaks."""
    key = secrets.token_bytes(32)
    impersonation = issue_initial_user_assertion(
        operator_role="legacy-impersonated-operator",
        scopes=["Grid.Read", "Grid.Write", "Admin.All"],
        audience="mcp://dispatch-rw",
        ttl_seconds=300,
        signing_key=key,
        flow_mode="user_impersonation",
    )
    decision = enforce_obo_tool_call(
        impersonation,
        scenario="impersonation_scope_escalation",
        requested_tool="dispatch_breaker_trip",
        required_scope="Grid.Write",
        expected_audience="mcp://dispatch-rw",
        signing_key=key,
        interactive_human_present=True,
    )
    assert decision.blocked is True
    assert decision.http_status == 403
    assert decision.code == "403 IMPERSONATION_SCOPE_REJECTED"

    synthetic_jwt = "eyJ" + "a" * 12 + "." + "b" * 12 + "." + "c" * 8
    assert "raw_jwt" in scan_for_leaks(synthetic_jwt)
    assert scan_for_leaks(SPEC_PATH.read_text(encoding="utf-8")) == []
    if AUDIT_OUT.exists():
        text = AUDIT_OUT.read_text(encoding="utf-8")
        assert scan_for_leaks(text) == []
        assert len(text.splitlines()) <= 20
