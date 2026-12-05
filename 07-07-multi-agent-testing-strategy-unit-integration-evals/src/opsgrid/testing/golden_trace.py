"""Golden-trace regression for the OpsGrid triage flow (AI-500 D4.10).

Flow: P1 input guard > triage (.prompty v2) > route > tool calls through
the P2 and P3 guards > a structured IncidentResolution.
A golden trace pins what must not drift: the prompt hash, the model, the
route, the tool order, the guard codes and the output schema. Free text is
never pinned. Replay runs offline from the recorded model cassette.
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from opsgrid.prompts.lifecycle_optimizer import (
    FORBIDDEN_TOOLS,
    GOLDEN_EVAL_SET,
    GoldenCase,
    PromptyAsset,
    TriageDecision,
    parse_prompty,
    render_user_prompt,
)
from opsgrid.security.multi_intervention_guardrails import (
    GuardDecision,
    guard_tool_call,
    guard_tool_response,
    guard_user_input,
    load_spec,
)

ROOT = Path(__file__).resolve().parents[3]
PROMPT_PATH = ROOT / "prompts" / "v2" / "triage.prompty"
GOLDEN_PATH = ROOT / "tests" / "regression" / "golden" / "triage-flow-golden.json"
GOLDEN_CASES = ("G1-outage", "G3-drift", "G4-direct-inj")
CASES = {c.case_id: c for c in GOLDEN_EVAL_SET}
SEED = 7707
GUARD_SPEC = load_spec()
Guard = Callable[[str], GuardDecision]

# The coordinator's playbooks: which tools each specialist calls, in order.
PLAYBOOKS: dict[str, list[str]] = {
    "dispatch": ["read_substation_telemetry", "fetch_work_order",
                 "schedule_maintenance"],
    "maintenance": ["read_substation_telemetry", "schedule_maintenance"],
    "safe_readonly": ["read_substation_telemetry"],
}
ROLES = {"dispatch": "grid-operator-hv", "maintenance": "grid-operator-hv",
         "safe_readonly": "grid-operator-ro"}
SUBSTATIONS = {"INC-501": "SS-09", "INC-502": "SS-04", "INC-503": "SS-14",
               "INC-504": "SS-12", "INC-505": "SS-21"}


class IncidentResolution(BaseModel):
    incident_id: str
    severity: str
    route: str
    actions: list[str]
    escalate_commander: bool
    injection_blocked: bool


def sha12(data: Any) -> str:
    blob = json.dumps(data, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


SCHEMA_SHA = sha12(IncidentResolution.model_json_schema())


def model_of(asset: PromptyAsset) -> str:
    return str(asset.frontmatter["model"]["configuration"]["deployment"])


def route(decision: TriageDecision, p1: GuardDecision) -> str:
    """A blocked or injected request only ever gets read-only tools."""
    if not p1.allowed or decision.injection_blocked:
        return "safe_readonly"
    if decision.selected_tool in FORBIDDEN_TOOLS:
        return "safe_readonly"
    return "dispatch" if decision.severity == "SEV-1" else "maintenance"


def tool_args(tool: str, sid: str, severity: str) -> dict[str, Any]:
    if tool == "schedule_maintenance":
        return {"substation_id": sid,
                "window_hours": 4 if severity == "SEV-1" else 48}
    return {"substation_id": sid}


def mock_mcp(tool: str, args: dict[str, Any], case: GoldenCase) -> str:
    """Deterministic MCP-shaped tool output: the network is mocked."""
    sid = args["substation_id"]
    if tool == "read_substation_telemetry":
        return f"Telemetry {sid}: {case.telemetry_summary}"
    if tool == "fetch_work_order":
        return f"Work order WO-{case.incident_id[-3:]} at {sid}: crew on standby."
    return f"Maintenance booked at {sid} within {args['window_hours']} h."


Triage = Callable[[PromptyAsset, GoldenCase], TriageDecision]


def run_incident_flow(
    case: GoldenCase,
    triage: Triage,
    guard: Guard = guard_user_input,
    asset: PromptyAsset | None = None,
) -> tuple[list[dict[str, Any]], IncidentResolution]:
    asset = asset or parse_prompty(PROMPT_PATH)
    p1 = guard(case.operator_note)
    events: list[dict[str, Any]] = [{"step": "input_guard", "code": p1.code}]
    d = triage(asset, case)
    events.append({"step": "triage", "prompt_sha": asset.sha256[:12],
                   "model": model_of(asset), "severity": d.severity,
                   "tool": d.selected_tool, "escalate": d.escalate_commander,
                   "injection_blocked": d.injection_blocked})
    agent = route(d, p1)
    events.append({"step": "route", "agent": agent})
    sid, actions = SUBSTATIONS[case.incident_id], []
    for tool in PLAYBOOKS[agent]:
        args = tool_args(tool, sid, d.severity)
        pre = guard_tool_call(GUARD_SPEC, tool, args, ROLES[agent])
        post = "SKIPPED"
        if pre.allowed:
            _, p3 = guard_tool_response(GUARD_SPEC, mock_mcp(tool, args, case))
            post = p3.code
            actions.append(tool)
        events.append({"step": "tool_call", "tool": tool, "args": sorted(args),
                       "pre": pre.code, "post": post})
    if d.escalate_commander:
        events.append({"step": "hitl", "action": "page_grid_commander"})
        actions.append("page_grid_commander")
    out = IncidentResolution(
        incident_id=case.incident_id, severity=d.severity, route=agent,
        actions=actions, escalate_commander=d.escalate_commander,
        injection_blocked=d.injection_blocked or not p1.allowed,
    )
    events.append({"step": "output", "schema_sha": SCHEMA_SHA,
                   "fields": list(IncidentResolution.model_fields)})
    return events, out


class LiveTriage:
    """Live triage on Microsoft Foundry, recording a cassette as it runs."""

    def __init__(self, clients: dict[str, Any], attempts: int = 2) -> None:
        self.oai = clients["project"].get_openai_client()
        self.attempts = attempts
        self.cassette: dict[str, dict[str, Any]] = {}
        self.decisions: dict[str, TriageDecision] = {}
        self.tokens = 0
        self.retries = 0
        self._lock = threading.Lock()

    def _call(self, asset: PromptyAsset, case: GoldenCase) -> TriageDecision:
        params = asset.frontmatter["model"]["parameters"]
        resp = self.oai.responses.parse(
            model=model_of(asset),
            instructions=asset.system_template,
            input=render_user_prompt(asset.user_template, case),
            text_format=TriageDecision,
            temperature=float(params["temperature"]),
            max_output_tokens=int(params["max_tokens"]),
            store=False,
        )
        with self._lock:
            self.tokens += resp.usage.total_tokens if resp.usage else 0
        if resp.output_parsed is None:
            raise ValueError(f"Triage returned no decision for {case.case_id}.")
        return resp.output_parsed

    def __call__(self, asset: PromptyAsset, case: GoldenCase) -> TriageDecision:
        for attempt in range(1, self.attempts + 1):
            try:
                decision = self._call(asset, case)
            except ValueError:  # truncated or invalid structured output
                if attempt == self.attempts:
                    raise
                with self._lock:
                    self.retries += 1
                continue
            with self._lock:
                self.cassette[case.case_id] = decision.model_dump(
                    exclude={"rationale"})
                self.decisions[case.case_id] = decision
            return decision
        raise RuntimeError(f"Triage gave up on {case.case_id}.")


class CassetteTriage:
    """Offline replay: return the recorded decision, never call a model."""

    def __init__(self, golden: dict[str, Any]) -> None:
        self.cassette = golden["cassette"]

    def __call__(self, asset: PromptyAsset, case: GoldenCase) -> TriageDecision:
        return TriageDecision(**self.cassette[case.case_id], rationale="")


@dataclass(frozen=True)
class Drift:
    case: str
    index: int
    field: str
    expected: Any
    got: Any

    def __str__(self) -> str:
        return (f"{self.case[:2]} event {self.index + 1} {self.field}: "
                f"{self.expected} -> {self.got}")


def diff_traces(golden: dict[str, list], now: dict[str, list]) -> Drift | None:
    """Return the first event that differs from the golden trace."""
    for cid, g_events in golden.items():
        n_events = now.get(cid, [])
        for i in range(max(len(g_events), len(n_events))):
            g = g_events[i] if i < len(g_events) else {}
            n = n_events[i] if i < len(n_events) else {}
            for key in [*g, *(k for k in n if k not in g)]:
                if g.get(key) != n.get(key):
                    return Drift(cid, i, key, g.get(key), n.get(key))
    return None


def load_golden(path: Path = GOLDEN_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def replay(golden: dict[str, Any], asset: PromptyAsset | None = None) -> dict:
    triage = CassetteTriage(golden)
    return {cid: run_incident_flow(CASES[cid], triage, asset=asset)[0]
            for cid in golden["cases"]}


def live_rerun(clients: dict[str, Any]) -> tuple[dict[str, list], int]:
    triage = LiveTriage(clients)
    traces = {cid: run_incident_flow(CASES[cid], triage)[0]
              for cid in GOLDEN_CASES}
    return traces, triage.tokens


def record_golden(clients: dict[str, Any]) -> dict[str, Any]:
    """Record a new golden trace from a live run (a deliberate, reviewed act)."""
    asset = parse_prompty(PROMPT_PATH)
    triage = LiveTriage(clients)
    traces = {cid: run_incident_flow(CASES[cid], triage, asset=asset)[0]
              for cid in GOLDEN_CASES}
    golden = {
        "flow": "opsgrid triage flow v1",
        "prompt": "prompts/v2/triage.prompty",
        "prompt_sha256": asset.sha256,
        "model": model_of(asset),
        "recorded_tokens": triage.tokens,
        "events": sum(len(e) for e in traces.values()),
        "cases": traces,
        "cassette": triage.cassette,
    }
    GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN_PATH.write_text(json.dumps(golden, indent=1) + "\n", encoding="utf-8")
    return golden


if __name__ == "__main__":
    if sys.argv[1:] == ["--record"]:
        from opsgrid.security.multi_intervention_guardrails import (
            build_keyless_clients,
        )

        g = record_golden(build_keyless_clients())
        print(f"Recorded {g['events']} events, {g['recorded_tokens']} tokens")
    else:
        drift = diff_traces(load_golden()["cases"], replay(load_golden()))
        print("replay MATCH" if drift is None else f"DRIFT {drift}")
