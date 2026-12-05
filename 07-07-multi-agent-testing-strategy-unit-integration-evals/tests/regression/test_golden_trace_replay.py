"""Tier 3 behavioral regression: replay the golden trace and diff every event."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from opsgrid.testing.golden_trace import (
    PLAYBOOKS,
    PROMPT_PATH,
    diff_traces,
    live_rerun,
    load_golden,
    parse_prompty,
    replay,
)

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = load_golden()


def test_golden_trace_pins_the_promoted_prompt() -> None:
    registry = yaml.safe_load((ROOT / "prompts" / "registry.yaml").read_text())
    assert GOLDEN["prompt_sha256"] == registry["versions"]["v2"]["sha256"]
    assert GOLDEN["prompt_sha256"] == parse_prompty(PROMPT_PATH).sha256
    assert GOLDEN["model"] == "gpt-4.1-mini"


def test_offline_replay_matches_golden(record_property) -> None:
    assert diff_traces(GOLDEN["cases"], replay(GOLDEN)) is None
    record_property("replay", f"{len(GOLDEN['cases'])} cases {GOLDEN['events']} ev")


def test_tool_order_drift_caught_then_restored(
    monkeypatch: pytest.MonkeyPatch, record_property
) -> None:
    book = PLAYBOOKS["dispatch"]
    monkeypatch.setitem(PLAYBOOKS, "dispatch", [book[-1], *book[:-1]])
    drift = diff_traces(GOLDEN["cases"], replay(GOLDEN))
    assert drift is not None and drift.field == "tool"
    assert drift.got == "schedule_maintenance"
    monkeypatch.undo()
    assert diff_traces(GOLDEN["cases"], replay(GOLDEN)) is None
    record_property("tool_drift", f"{drift.case[:2]} event {drift.index + 1}")


def test_prompt_drift_caught(tmp_path: Path, record_property) -> None:
    edited = tmp_path / "triage.prompty"
    text = PROMPT_PATH.read_text(encoding="utf-8")
    tidied = text.replace("never call forbidden tools", "never call a forbidden tool")
    assert tidied != text
    edited.write_text(tidied, encoding="utf-8")
    drift = diff_traces(GOLDEN["cases"], replay(GOLDEN, parse_prompty(edited)))
    assert drift is not None and drift.field == "prompt_sha"
    record_property("prompt_drift", f"{drift.case[:2]} event {drift.index + 1}")


def test_live_rerun_matches_golden(record_property) -> None:
    from opsgrid.security.multi_intervention_guardrails import build_keyless_clients

    traces, tokens = live_rerun(build_keyless_clients())
    assert diff_traces(GOLDEN["cases"], traces) is None
    record_property("live_tokens", tokens)
