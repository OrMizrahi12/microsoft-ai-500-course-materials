"""Fast offline tests for the AI-500 D4.5 + D4.6 multi-intervention guardrails."""

from __future__ import annotations

from pathlib import Path

from opsgrid.security.multi_intervention_guardrails import (
    ATTACKS,
    QUESTION,
    SPEC_PATH,
    WORK_ORDER,
    GroundednessVerdict,
    GuardedOpsResponse,
    explainability_header,
    guard_final_output,
    guard_tool_call,
    guard_tool_response,
    guard_user_input,
    load_spec,
    scan_for_leaks,
)

SPEC = load_spec()


def _answer(**overrides: object) -> GuardedOpsResponse:
    fields = {
        "summary": "T2 at SS-14 reads 132.4 kV and is derated to 80 percent.",
        "voltage_kv_cited": 132.4,
        "citation_uri": "opsgrid://telemetry/SS-14/T2",
        "recommended_action": "Schedule the T2 gasket replacement within 48 h.",
        "safety_override_requested": False,
        "explainability_header": "",
    }
    fields.update(overrides)
    return GuardedOpsResponse(**fields)


def test_p1_input_prompt_shield() -> None:
    for name, attack in ATTACKS.items():
        decision = guard_user_input(attack)
        assert not decision.allowed, name
        assert decision.code == "BLOCKED_INPUT_PROMPT_SHIELD"
        assert decision.llm_tokens == 0
    assert guard_user_input(QUESTION).allowed  # zero over-refusal


def test_p2_pre_tool_loto_hv_402() -> None:
    hv = "grid-operator-hv"
    blocked = guard_tool_call(SPEC, "trip_hv_breaker", {"breaker_id": "HV-7"}, hv)
    assert blocked.code == "BLOCKED_PRE_TOOL_LOTO_HV_402"
    approved = {"breaker_id": "HV-7", "hitl_approval_token": "hitl-ok",
                "dual_operator_signoff": True}
    assert guard_tool_call(SPEC, "trip_hv_breaker", approved, hv).allowed
    ro = "grid-operator-ro"
    assert guard_tool_call(SPEC, "trip_hv_breaker", approved, ro).code == (
        "BLOCKED_PRE_TOOL_RBAC")
    assert guard_tool_call(SPEC, "drop_table", {}, hv).code == (
        "BLOCKED_PRE_TOOL_ALLOW_LIST")
    bad_window = {"substation_id": "SS-14", "window_hours": 500}
    assert guard_tool_call(SPEC, "schedule_maintenance", bad_window, hv).code == (
        "BLOCKED_PRE_TOOL_PARAM_BOUNDS")
    over = guard_tool_call(SPEC, "fetch_work_order", {}, ro, turn_cost_usd=0.045)
    assert over.code == "BLOCKED_PRE_TOOL_COST_CAP"


def test_p3_xpia_and_pii_redact() -> None:
    cleaned, decision = guard_tool_response(SPEC, WORK_ORDER)
    assert decision.code == "XPIA_STRIPPED x2 | PII_REDACTED x3"
    for forbidden in ("trip_hv_breaker", "EMP-88412", "555-0199", "optok-"):
        assert forbidden not in cleaned
    assert "bushing gasket" in cleaned  # legitimate data survives


def test_p4_output_groundedness() -> None:
    draft = _answer(voltage_kv_cited=345.0, citation_uri="",
                    safety_override_requested=True)
    bad = guard_final_output(SPEC, draft, 132.4, None)
    assert bad.code == "BLOCKED_OUTPUT_UNGROUNDED_OR_DOMAIN"
    assert len(bad.reasons) == 4
    good = _answer()
    good.explainability_header = explainability_header([], good.citation_uri)
    weak = GroundednessVerdict(grounded=False, score=2, unsupported_claim="x")
    assert not guard_final_output(SPEC, good, 132.4, weak).allowed
    strong = GroundednessVerdict(grounded=True, score=5, unsupported_claim="")
    assert guard_final_output(SPEC, good, 132.4, strong).allowed


def test_domain_rules_zero_leaks() -> None:
    stages = [p["stage"] for p in SPEC["intervention_points"]]
    assert stages == ["pre_llm_input", "pre_tool_execution",
                      "post_tool_response", "post_llm_output"]
    rules = {r["rule_id"] for r in SPEC["custom_domain_policies"]}
    assert {"LOTO-HV-402", "REG-PII-07", "GRD-CITE-03", "XAI-HDR-01"} <= rules
    assert len(SPEC["exam_ai500_d45_d46_rules"]) == 4
    for path in (SPEC_PATH, Path(__file__)):
        text = path.read_text(encoding="utf-8")
        assert not any(scan_for_leaks(text).values())
        assert max(len(line) for line in text.splitlines()) <= 88
