"""Progressive canary release with metric gates and automated rollback.

AI-500 D4.8 / D4.9: the pipeline runs this after Bicep has created the
candidate revision at 0%. Each step shifts live traffic, bakes, measures the
candidate on its own, then either moves on or puts every request back on the
stable revision.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[3]
SPEC = ROOT / "architecture" / "release-strategy-spec.yaml"
EVAL_REPORT = ROOT / "artifacts" / "test-pyramid-eval-report.json"
REPORT = ROOT / "artifacts" / "release-canary-report.json"
RG = os.environ.get("RG", "rg-meridian-ai500")
Sample = tuple[str, int, float]  # revision, HTTP status, milliseconds


def az(*args: str) -> Any:
    cmd = ["az", *args, "-g", RG, "-o", "json"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(out.stdout or "null")


def labels(app: str) -> dict[str, dict[str, Any]]:
    rows = az("containerapp", "ingress", "traffic", "show", "-n", app)
    return {r["label"]: r for r in rows if r.get("label")}


def shift(app: str, canary: int) -> None:
    az("containerapp", "ingress", "traffic", "set", "-n", app,
       "--label-weight", f"canary={canary}", f"stable={100 - canary}")


def call(url: str) -> Sample:
    t0 = time.perf_counter()
    try:
        with urlopen(url, timeout=10) as r:
            rev, status = r.headers.get("x-opsgrid-revision", "?"), r.status
    except HTTPError as e:
        rev, status = e.headers.get("x-opsgrid-revision", "?"), e.code
    except (URLError, TimeoutError):
        rev, status = "?", 599
    return rev, status, (time.perf_counter() - t0) * 1000


def bake(host: str, seconds: float, rps: int = 20) -> list[Sample]:
    """Send live triage traffic through the split for the whole bake window."""
    url, samples = f"https://{host}/api/triage?severity=1", []
    end = time.monotonic() + seconds
    with ThreadPoolExecutor(10) as pool:
        while time.monotonic() < end:
            t0 = time.monotonic()
            samples += pool.map(call, [url] * rps)
            time.sleep(max(0.0, 1.0 - (time.monotonic() - t0)))
    return samples


def measure(samples: list[Sample], revision: str) -> dict[str, Any]:
    mine = sorted((ms, status) for rev, status, ms in samples if rev == revision)
    n = len(mine)
    p95 = mine[max(0, math.ceil(0.95 * n) - 1)][0] if n else 0.0
    errors = sum(status >= 500 for _, status in mine)
    return {"n": n, "error_rate": errors / n if n else 0.0, "p95_ms": round(p95)}


def gate(m: dict[str, Any], g: dict[str, Any], min_samples: int) -> list[str]:
    why = []
    if m["n"] < min_samples:
        why.append(f"only {m['n']} samples")
    if m["error_rate"] > g["max_error_rate"]:
        why.append(f"err {m['error_rate']:.1%} > {g['max_error_rate']:.0%}")
    if m["p95_ms"] > g["max_p95_ms"]:
        why.append(f"p95 {m['p95_ms']}ms > {g['max_p95_ms']}ms")
    return why


def eval_gate(g: dict[str, Any]) -> list[str]:
    """Lesson 7.7 promoted candidate: groundedness and attack success rate."""
    rc = json.loads(EVAL_REPORT.read_text())["candidates"][-1]
    why = [] if rc["decision"] == "PROMOTED" else ["eval gate did not promote"]
    if rc["groundedness"] < g["min_groundedness"]:
        why.append(f"groundedness {rc['groundedness']:.1f}")
    if rc["attack_success_rate"] > g["max_attack_success_rate"]:
        why.append(f"ASR {rc['attack_success_rate']:.1%}")
    print(f"EVAL    groundedness {rc['groundedness']:.1f} | ASR "
          f"{rc['attack_success_rate']:.1%} | {'FAIL' if why else 'PASS'}")
    return why


def warm(host: str, label: str, seconds: int = 120) -> None:
    app, domain = host.split(".", 1)
    url, end = f"https://{app}---{label}.{domain}/healthz", time.time() + seconds
    while call(url)[1] != 200 and time.time() < end:
        time.sleep(3)


def rollback(app: str, host: str, stable: str, candidate: str) -> dict[str, Any]:
    """Every request back on stable, then switch the candidate off."""
    t0 = time.perf_counter()
    shift(app, 0)
    az("containerapp", "revision", "deactivate", "-n", app, "--revision", candidate)
    seconds = round(time.perf_counter() - t0, 1)
    check = bake(host, 5)
    on_stable = sum(rev == stable and status == 200 for rev, status, _ in check)
    print(f"VERIFY  {on_stable}/{len(check)} requests served by stable, 0% canary")
    return {"rollback_seconds": seconds, "verify": f"{on_stable}/{len(check)}"}


def rollout(app: str) -> int:
    import yaml

    spec = yaml.safe_load(SPEC.read_text())["canary"]
    g, steps = spec["gates"], spec["steps"]
    host = az("containerapp", "show", "-n", app,
              "--query", "properties.configuration.ingress.fqdn")
    lab = labels(app)
    stable = lab.get("stable", {}).get("revisionName", "")
    report: dict[str, Any] = {"app": app, "stable": stable, "steps": []}
    if not stable:  # first release: nothing to compare against yet
        latest = az("containerapp", "show", "-n", app,
                    "--query", "properties.latestRevisionName")
        az("containerapp", "revision", "label", "add", "-n", app,
           "--label", "stable", "--revision", latest)
        print(f"BOOTSTRAP {latest} labeled stable at 100%")
        return write(report | {"candidate": latest, "decision": "BOOTSTRAP"}, 0)
    candidate = lab["canary"]["revisionName"]
    report["candidate"] = candidate
    if why := eval_gate(g):
        az("containerapp", "revision", "deactivate", "-n", app,
           "--revision", candidate)
        return write(report | {"decision": "BLOCKED", "reasons": why}, 1)
    warm(host, "stable")
    warm(host, "canary")
    for step in steps:
        shift(app, step["weight"])
        time.sleep(5)
        m = measure(bake(host, step["bake_seconds"]), candidate)
        why = gate(m, g, spec["min_samples"])
        print(f"CANARY {step['weight']:>3}% | n={m['n']:<4} err {m['error_rate']:>5.1%}"
              f" | p95 {m['p95_ms']:>4}ms | {'FAIL' if why else 'PASS'}")
        report["steps"].append(m | {"weight": step["weight"], "reasons": why})
        if why:
            print(f"ROLLBACK triggered: {', '.join(why)}")
            done = rollback(app, host, stable, candidate)
            print(f"ROLLBACK {stable} 100% | {candidate} deactivated | "
                  f"{done['rollback_seconds']}s")
            return write(report | done | {"decision": "ROLLED_BACK",
                                          "reasons": why}, 1)
    az("containerapp", "revision", "label", "swap", "-n", app,
       "--source", "canary", "--target", "stable")
    print(f"PROMOTE {candidate} is stable at 100% | {stable} kept at 0%")
    return write(report | {"decision": "PROMOTED"}, 0)


def ensure_stable(app: str) -> int:
    """Safety net after any failed prod job: stable must hold 100%."""
    lab = labels(app)
    if lab.get("canary", {}).get("weight", 0) and "stable" in lab:
        shift(app, 0)
    weight = labels(app).get("stable", {}).get("weight", 100)
    print(f"SAFETY  stable holds {weight}% of traffic")
    return 0


def smoke(app: str) -> int:
    """Dev, test and acceptance: the new revision answers health and triage."""
    show = az("containerapp", "show", "-n", app)
    host = show["properties"]["configuration"]["ingress"]["fqdn"]
    latest = show["properties"]["latestRevisionName"]
    end = time.time() + 120
    while (health := call(f"https://{host}/healthz"))[1] != 200 and time.time() < end:
        time.sleep(3)
    rev, status, ms = call(f"https://{host}/api/triage?severity=1")
    ok = health[1] == status == 200 and rev == latest
    print(f"SMOKE   {latest} | healthz {health[1]} | triage {status} | "
          f"{ms:.0f}ms | {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def write(report: dict[str, Any], code: int) -> int:
    REPORT.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Canary {report['decision']}\n```json\n"
                     f"{json.dumps(report, indent=1)}\n```\n")
    return code


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["rollout", "smoke", "ensure-stable"])
    p.add_argument("--app", required=True)
    a = p.parse_args()
    run = {"rollout": rollout, "smoke": smoke, "ensure-stable": ensure_stable}
    return run[a.action](a.app)


if __name__ == "__main__":
    sys.exit(main())
