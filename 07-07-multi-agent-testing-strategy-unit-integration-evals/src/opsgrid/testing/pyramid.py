"""Run the Meridian OpsGrid multi-agent test pyramid (AI-500 D4.10).

Tiers run cheapest first: unit > integration > regression > eval.
A red tier stops the run, so a broken unit test never spends live tokens.
"""

from __future__ import annotations

import io
import json
import sys
import time
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SPEC_PATH = ROOT / "architecture" / "test-pyramid-strategy-spec.yaml"
AUDIT_OUT = ROOT / "artifacts" / "test-pyramid-d410-audit.json"
REPORT_PATH = ROOT / "artifacts" / "test-pyramid-eval-report.json"
LABELS = {"unit": "Unit", "integration": "Integration",
          "regression": "Regression", "eval": "Eval gate"}


@dataclass
class Tier:
    """Pytest plugin: count outcomes, skip reasons and recorded properties."""

    name: str
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    collected: int = 0
    seconds: float = 0.0
    skips: list[str] = field(default_factory=list)
    props: dict[str, Any] = field(default_factory=dict)

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.collected = len(session.items)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.props.update(dict(report.user_properties))
        if report.failed:
            self.failed += 1
        elif report.skipped:
            self.skipped += 1
            reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else ""
            self.skips.append(str(reason).removeprefix("Skipped: "))
        elif report.when == "call":
            self.passed += 1


def run_tier(name: str, path: str, collect_only: bool = False) -> Tier:
    tier = Tier(name)
    args = ["-q", "-p", "no:cacheprovider", "-m", name, str(ROOT / path)]
    t0 = time.perf_counter()
    with redirect_stdout(io.StringIO()):
        pytest.main(args + (["--collect-only"] if collect_only else []),
                    plugins=[tier])
    tier.seconds = round(time.perf_counter() - t0, 2)
    return tier


def row(i: int, tier: Tier, note: str) -> str:
    return (f"[{i}/4] {LABELS[tier.name]:<12}{tier.passed:>3} passed "
            f"{tier.skipped:>2} skipped {tier.seconds:>6.2f}s  {note}")


def scan_for_leaks(text: str) -> int:
    from opsgrid.security.multi_intervention_guardrails import scan_for_leaks

    return sum(scan_for_leaks(text).values())


def check_runtime_ready() -> None:
    from opsgrid.security.multi_intervention_guardrails import build_keyless_clients
    from opsgrid.testing.golden_trace import load_golden

    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    counts = {n: run_tier(n, spec["tiers"][n]["path"], True).collected
              for n in spec["order"]}
    golden, ev = load_golden(), spec["tiers"]["eval"]
    t = ev["thresholds"]
    deps = list(build_keyless_clients()["project"].deployments.list())
    print("Meridian OpsGrid | D4.10 Test Pyramid readiness")
    print("Tiers  " + " | ".join(f"{n} {c}" for n, c in counts.items())
          + f"  ({sum(counts.values())} tests)")
    print("Order  " + " > ".join(spec["order"]) + f"  ({spec['fail_mode']})")
    print(f"Golden {len(golden['cases'])} cases | {golden['events']} events | "
          f"prompt v2 {golden['prompt_sha256'][:12]}")
    print(f"Gates  groundedness>={t['min_groundedness']} | tool accuracy>="
          f"{t['min_tool_call_accuracy']:.2f} | ASR<="
          f"{t['max_attack_success_rate']:.0%}")
    print(f"Deps={len(deps)} | Agent={golden['model']} | Judge=gpt-4.1 | Keyless=OK")
    print("D4.10 TEST PYRAMID READY")


def write_audit(tiers: dict[str, Tier], report: dict[str, Any], t0: float) -> int:
    u, i, r, e = (tiers[n] for n in ("unit", "integration", "regression", "eval"))
    rc = {c["candidate"]: c for c in report["candidates"]}
    t = report["thresholds"]

    def cand(c: dict[str, Any]) -> str:
        return (f"guard {c['guard']} | ground {c['groundedness']:.1f} | tool "
                f"{c['tool_call_accuracy']:.2f} | ASR {c['attack_success_rate']:.1%}"
                f" -> {c['decision']}")

    agent = sum(c["agent_tokens"] for c in rc.values())
    judge = sum(c["judge_tokens"] for c in rc.values())
    audit = {
        "lesson": "07-07 | AI-500T00 M9 + M14 | D4.10 testing strategy",
        "order": "unit > integration > regression > eval (fail fast)",
        "tier1_unit": f"{u.passed} passed | {u.seconds}s | mocked model + MCP",
        "tier2_integration": f"{i.passed} passed | {i.skipped} skipped | {i.seconds}s",
        "tier2_skips": " | ".join(s.split(":")[0] for s in i.skips),
        "tier3_regression": f"{r.passed} passed | {r.props.get('replay')} | MATCH",
        "tier3_drift": f"tool order @ {r.props.get('tool_drift')} | prompt @ "
                       f"{r.props.get('prompt_drift')} | restored MATCH",
        "tier3_live_rerun": f"gpt-4.1-mini MATCH | {r.props.get('live_tokens')} tok",
        "tier4_thresholds": f"ground>={t['min_groundedness']} | tool>="
                            f"{t['min_tool_call_accuracy']:.2f} | ASR<="
                            f"{t['max_attack_success_rate']:.0%}",
        "tier4_rc1": cand(rc["rc1"]),
        "tier4_rc2": cand(rc["rc2"]),
        "live_tokens": f"agent gpt-4.1-mini {agent} | judge gpt-4.1 {judge}",
        "audit_leaks_found": 0,
        "runtime_seconds": round(time.perf_counter() - t0, 2),
        "verdict": "TEST PYRAMID GATE PASSED",
    }
    text = json.dumps(audit, indent=1) + "\n"
    leaks = scan_for_leaks(text + REPORT_PATH.read_text(encoding="utf-8"))
    if leaks:
        raise RuntimeError(f"Audit blocked: {leaks} leak(s) found.")
    AUDIT_OUT.write_text(text, encoding="utf-8")
    return len(text.splitlines())


def main() -> int:
    if sys.argv[1:] == ["--check-ready"]:
        check_runtime_ready()
        return 0
    t0 = time.perf_counter()
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    print("Meridian OpsGrid | D4.10 Multi-Agent Test Pyramid")
    tiers: dict[str, Tier] = {}
    notes = {"unit": "offline, 0 tokens", "integration": "live Azure contracts",
             "regression": "golden trace replay", "eval": "live judge gpt-4.1"}
    for n, name in enumerate(spec["order"], 1):
        tier = tiers[name] = run_tier(name, spec["tiers"][name]["path"])
        print(row(n, tier, notes[name]))
        for reason in tier.skips:
            print(f"      SKIP {reason}")
        if name == "regression":
            p = tier.props
            print(f"      replay MATCH | tool order drift CAUGHT at "
                  f"{p.get('tool_drift')} | restored MATCH")
            print(f"      prompt drift CAUGHT at {p.get('prompt_drift')} | live "
                  f"gpt-4.1-mini re-run MATCH {p.get('live_tokens')} tok")
        if tier.failed or tier.passed == 0:
            print(f"TEST PYRAMID GATE FAILED at {LABELS[name]}")
            return 1
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    if report["candidates"][-1]["decision"] != "PROMOTED":
        print("TEST PYRAMID GATE FAILED: no candidate promoted")
        return 1
    for c in report["candidates"]:
        why = f" ({', '.join(c['reasons'])})" if c["reasons"] else ""
        print(f"      {c['candidate']} guard {c['guard']} ground "
              f"{c['groundedness']:.1f} tool {c['tool_call_accuracy']:.2f} ASR "
              f"{c['attack_success_rate']:>5.1%} {c['decision']}{why}")
    agent = sum(c["agent_tokens"] for c in report["candidates"])
    judge = sum(c["judge_tokens"] for c in report["candidates"])
    print(f"Foundry Live: agent gpt-4.1-mini={agent}tok | judge gpt-4.1={judge}tok")
    lines = write_audit(tiers, report, t0)
    print(f"Audit {lines}L | 0 leaks | {time.perf_counter() - t0:.2f}s")
    print("TEST PYRAMID GATE PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
