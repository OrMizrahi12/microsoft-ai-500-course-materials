"""Meridian OpsGrid capstone: one live incident across the whole platform.

  uv run python src/opsgrid/capstone/run_incident.py --check-ready
  uv run python src/opsgrid/capstone/run_incident.py            # live run
  uv run python src/opsgrid/capstone/run_incident.py --summary  # one screen
  uv run python src/opsgrid/capstone/run_incident.py --trace    # waterfall
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import time
from typing import Any

from dotenv import load_dotenv

from opsgrid.capstone import hops
from opsgrid.capstone.hops import Hop
from opsgrid.security.multi_intervention_guardrails import scan_for_leaks

ART = hops.ROOT / "artifacts"
RUN_OUT, TRACE_OUT = ART / "capstone-run.json", ART / "capstone-trace.json"
SCORE_OUT, AUDIT_OUT = ART / "capstone-scorecard.json", ART / "capstone-audit.json"
WHERE = {"azure": "AZURE", "local": "LOCAL", "both": "BOTH"}


def start(no: int) -> None:
    hop = hops.load_map()["hops"][no - 1]
    print(f"HOP {no:<2} {hop['hop']:<22} {WHERE[hop['where']]:<6} "
          f"{hop['from']:<10} {hop['exam']}", flush=True)


def done(hop: Hop, ran: list[Hop]) -> Hop:
    ok = "ok" if hop.data.get("ok", True) else "FAIL"
    secs = f"{hop.ms / 1000:.1f}s"
    print(f"       {secs:<5} {hop.tokens:>6,} tok | {hop.result} | {ok}")
    ran.append(hop)
    return hop


def run() -> int:
    meter, trace, key = hops.TokenMeter(), hops.Trace(), secrets.token_bytes(32)
    meter.install()
    spec, ran, t0 = hops.guard_spec(), [], time.perf_counter()
    print(f"MERIDIAN OPSGRID CAPSTONE | {hops.INCIDENT} | {hops.SITE} {hops.BREAKER}")
    with trace.span("incident.INC-2026-E04-8841") as root:
        start(1)
        ids = done(hops.intake(trace, key), ran).data["identities"]
        start(2)
        local = done(hops.open_weight(trace), ran).data
        start(3)
        done(hops.coordinator(trace, meter, local["report"]), ran)
        start(4)
        done(hops.planning(trace, meter, local["top_sop"]), ran)
        start(5)
        diag = done(hops.diagnostics(trace, meter, ids, key), ran)
        start(6)
        disp = done(hops.dispatch(trace, meter, spec), ran)
        state, advisory = disp.data["state"], disp.data["advisory"]
        start(7)
        done(hops.vendor(trace, meter, state["sf6_pressure_bar"]), ran)
        start(8)
        hitl = done(hops.approval(trace, meter, spec, advisory, ids, key), ran)
        start(9)
        out = done(hops.output_guard(trace, meter, spec, state,
                                     hitl.data["order"], hitl.data["ticket"]), ran)
        root.set_attribute("gen_ai.usage.total", meter.total)
    start(10)
    t_trace = time.perf_counter()
    spans = trace.export()
    done(Hop(10, "trace", "azure", f"{len(spans['spans'])} spans | "
             f"{spans['trace_ids']} trace id | {spans['pii_scrubbed']} name scrubbed"
             f" | {spans['export_status']}", (time.perf_counter() - t_trace) * 1000,
             data={"ok": spans["trace_ids"] == 1 and spans["export_status"]
                   == "SUCCESS"}), ran)
    start(11)
    score = done(hops.scorecard(meter, diag, disp, out), ran)
    seconds = time.perf_counter() - t0 - hitl.data["waited_s"]
    passed = all(h.data.get("ok", True) for h in ran)
    save(ran, spans, score, seconds, meter, passed)
    print(f"TOTAL  {len(ran)} hops | {seconds:.1f}s without the human wait | "
          f"{meter.total:,} tokens | {meter.calls} model calls")
    print("MERIDIAN OPSGRID CAPSTONE " + ("PASSED" if passed else "FAILED"))
    return 0 if passed else 1


def save(ran: list[Hop], spans: dict, score: Hop, seconds: float,
         meter: hops.TokenMeter, passed: bool) -> None:
    by = {h.no: h for h in ran}
    where = [h.where for h in ran]
    TRACE_OUT.write_text(json.dumps(spans, indent=1) + "\n")
    SCORE_OUT.write_text(json.dumps({"incident": hops.INCIDENT, "min": 4.0,
                                     "scores": score.data["scores"],
                                     "judge_tokens": score.tokens}, indent=1) + "\n")
    RUN_OUT.write_text(json.dumps([{k: getattr(h, k) for k in (
        "no", "key", "where", "result", "ms", "tokens")} for h in ran],
        indent=1) + "\n")
    audit = {
        "capstone": f"{hops.INCIDENT} | {hops.SITE} {hops.BREAKER}",
        "hops": f"{len(ran)} run | {sum(h.data.get('ok', True) for h in ran)} ok"
                f" | {where.count('azure')} azure, {where.count('local')} local, "
                f"{where.count('both')} both",
        "coordinator": by[3].result, "planning": by[4].result,
        "diagnostics": by[5].result, "dispatch_mcp": by[6].result,
        "vendor_a2a": by[7].result, "hitl_itsm": by[8].result,
        "guardrails": "P1 P2 P3 P4 PASS | LOTO-HV-402 blocked until approved"
        if by[8].data["before"].endswith("LOTO_HV_402") else "LOTO NOT ENFORCED",
        "zero_trust": by[1].result.split("| ", 1)[1] + " | 2 scoped calls "
        + "/".join(str(by[n].data["zt"].http_status) for n in (5, 8)),
        "trace": by[10].result, "scorecard": by[11].result,
        "totals": f"{seconds:.1f}s | {meter.total:,} tokens | {meter.calls} calls",
        "stand_ins": "A2A server local | HITL typed | agent IDs in process",
        "audit_leaks_found": 0,
        "verdict": "MERIDIAN OPSGRID CAPSTONE " + ("PASSED" if passed else "FAILED"),
    }
    text = json.dumps(audit, indent=2) + "\n"
    if any(scan_for_leaks(text + TRACE_OUT.read_text()).values()):
        raise SystemExit("leak scan failed: audit not written")
    AUDIT_OUT.write_text(text)


def summary() -> int:
    ran = json.loads(RUN_OUT.read_text())
    audit = json.loads(AUDIT_OUT.read_text())
    print(f"Meridian OpsGrid | Capstone {hops.INCIDENT} | Exam Domains 1-4")
    for h in ran:
        print(f"{h['no']:<2} {h['key']:<14} {WHERE[h['where']]:<5} "
              f"{h['result']:<52} {h['ms'] / 1000:5.1f}s")
    print(f"Total  {audit['totals']}")
    lines = len(AUDIT_OUT.read_text().splitlines())
    print(f"Audit  {lines} lines | {audit['audit_leaks_found']} leaks | "
          f"{audit['stand_ins']}")
    print(audit["verdict"])
    return 0


def trace_view() -> int:
    data, card = json.loads(TRACE_OUT.read_text()), json.loads(SCORE_OUT.read_text())
    spans = data["spans"]
    total = max(s["start_ms"] + s["ms"] for s in spans)
    tid = data["trace_id"]
    print(f"TRACE {tid[:8]}..{tid[-4:]} | {len(spans)} spans | {data['trace_ids']} "
          f"trace id | {data['pii_scrubbed']} name scrubbed before export")
    print(f"{'SPAN':<28}{'START':>7}{'MS':>7}{'KIDS':>5}  0s {'-' * 30} "
          f"{total / 1000:.0f}s")
    for s in spans:
        if s["parent"] and not s["parent"].startswith("incident"):
            continue
        kids = sum(1 for c in spans if c["parent"] == s["span"])
        a, b = int(s["start_ms"] / total * 36), int(s["ms"] / total * 36)
        name = s["span"].replace("hop", "  hop", 1).replace(".", " ", 1)
        name = name.replace("_", " ")[:27]
        print(f"{name:<28}{s['start_ms']:>7}{s['ms']:>7}{kids:>5}  "
              f"{' ' * a}{'#' * max(b, 1)}")
    rows = app_insights_rows(tid)
    print(f"App Insights  {data['exported']} spans exported | KQL finds {rows} "
          f"rows for this operation id")
    scores = " | ".join(f"{k.replace('_', ' ')} {v:.0f}"
                        for k, v in card["scores"].items())
    print(f"SCORECARD  {scores} | min {card['min']:.0f}")
    ok = all(v >= card["min"] for v in card["scores"].values())
    print(f"EVAL {'PASS' if ok else 'FAIL'} | judge tokens {card['judge_tokens']:,}"
          f" | trace {'MATCHES' if rows == data['exported'] else 'PENDING'}")
    return 0 if ok else 1


def app_insights_rows(trace_id: str) -> int:
    conn = dict(p.split("=", 1) for p in os.environ[
        "APPLICATIONINSIGHTS_CONNECTION_STRING"].split(";") if "=" in p)
    query = (f"union requests, dependencies | where operation_Id == "
             f"'{trace_id}' | count")
    out = subprocess.run(
        ["az", "monitor", "app-insights", "query", "--app", conn["ApplicationId"],
         "--analytics-query", query, "-o", "json"],
        capture_output=True, text=True, timeout=120)
    if out.returncode:
        return -1
    return int(json.loads(out.stdout)["tables"][0]["rows"][0][0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-ready", action="store_true")
    mode.add_argument("--summary", action="store_true")
    mode.add_argument("--trace", action="store_true")
    args = parser.parse_args()
    load_dotenv(hops.ROOT / ".env")
    if args.check_ready:
        from opsgrid.capstone.readiness import check_ready

        raise SystemExit(check_ready())
    raise SystemExit(summary() if args.summary else trace_view() if args.trace
                     else run())
