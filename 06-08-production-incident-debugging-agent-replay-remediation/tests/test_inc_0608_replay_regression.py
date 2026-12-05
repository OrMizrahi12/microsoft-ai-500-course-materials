"""Permanent regression tests for Production Incident INC-OPS-2026-0608."""

from __future__ import annotations

import copy
import json

import pytest

from ops.replay_debugger import (
    AUDIT_OUT,
    BUNDLE_PATH,
    POSTMORTEM_PATH,
    SPEC_PATH,
    RemediationFlags,
    load_verified_replay_bundle,
    replay_bundle,
    scan_for_leaks,
)


def test_replay_bundle_integrity() -> None:
    """Verify SHA-256 digest, zero live side effects, and tamper rejection."""
    bundle = load_verified_replay_bundle(BUNDLE_PATH)
    assert bundle["incident_id"] == "INC-OPS-2026-0608"
    assert bundle["allow_live_side_effects"] is False

    tampered = copy.deepcopy(bundle)
    tampered["memory_snapshot"]["sf6_pressure_bar"] = 9.99
    tmp_path = BUNDLE_PATH.with_suffix(".tampered.tmp")
    try:
        tmp_path.write_text(json.dumps(tampered), encoding="utf-8")
        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            load_verified_replay_bundle(tmp_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def test_reproduces_dual_root_causes() -> None:
    """Baseline replay deterministically reproduces both cascading root causes."""
    bundle = load_verified_replay_bundle(BUNDLE_PATH)
    result = replay_bundle(bundle, flags=RemediationFlags())

    assert result.live_side_effects == 0
    assert result.loop_count == 3
    assert result.verdict == "INCIDENT_REPRODUCED"
    assert "STALE_MEMORY_LOOP" in result.root_causes_detected
    assert "SILENT_TOOL_SCHEMA_DRIFT" in result.root_causes_detected


def test_remediation_stops_loop_hitl() -> None:
    """Kill-switch TTL + schema adapter eliminates loops and routes safely."""
    bundle = load_verified_replay_bundle(BUNDLE_PATH)
    flags = RemediationFlags(
        enforce_memory_ttl=True,
        strict_tool_schema_adapter=True,
        fallback_route="safe_hitl_escalation",
    )
    result = replay_bundle(bundle, flags=flags)

    assert result.live_side_effects == 0
    assert result.stale_memory_rejected is True
    assert result.schema_adapted is True
    assert result.loop_count == 0
    assert result.final_route == "SAFE_HITL_ESCALATION"
    assert result.verdict == "REMEDIATION_VERIFIED (SAFE_HITL_ESCALATION)"


def test_zero_privacy_leaks() -> None:
    """Enforce zero GUIDs, emails, or secrets across all L6.8 artifacts."""
    for path in (SPEC_PATH, BUNDLE_PATH, POSTMORTEM_PATH, AUDIT_OUT):
        text = path.read_text(encoding="utf-8")
        assert scan_for_leaks(text) == [], f"Privacy leak in {path.name}"

    audit_lines = AUDIT_OUT.read_text(encoding="utf-8").splitlines()
    assert len(audit_lines) <= 22
