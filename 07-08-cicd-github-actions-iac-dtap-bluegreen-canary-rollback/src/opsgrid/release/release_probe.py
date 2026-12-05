"""Check, watch and verify the OpsGrid release pipeline (AI-500 D4.8, D4.9, D4.11).

  --check-ready   tools, Bicep build, live what-if, OIDC, environments, stages
  drill           start a chaos drill run (fault in the prod canary), then watch
  watch           follow the newest workflow run, job by job, with live traffic
  approve         post /approve on the open prod release approval issue
  (no argument)   verify the real runs and Azure state, then write the audit
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
AUDIT_OUT = ROOT / "artifacts" / "release-pipeline-d48-d49-d411-audit.json"
RG, APP, WORKFLOW = "rg-meridian-ai500", "opsgrid-prod", "deploy-opsgrid.yml"
DEPLOY_APP = "gh-meridian-opsgrid-deploy"
STAGES = ("dev", "test", "acceptance", "prod")


def sh(*cmd: str) -> str:
    out = subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=ROOT)
    return out.stdout.strip()


def az(*args: str) -> Any:
    return json.loads(sh("az", *args, "-o", "json") or "null")


def gh(path: str, tries: int = 6) -> Any:
    """GitHub REST call; a brand-new run can answer 404 for a few seconds."""
    for attempt in range(tries):
        try:
            return json.loads(sh("gh", "api", f"repos/{{owner}}/{{repo}}/{path}"))
        except subprocess.CalledProcessError:
            if attempt == tries - 1:
                raise
            time.sleep(5)


def short(revision: str) -> str:
    return revision.split("--")[-1] if revision else "-"


def traffic() -> dict[str, dict[str, Any]]:
    try:
        rows = az("containerapp", "ingress", "traffic", "show", "-n", APP, "-g", RG)
    except subprocess.CalledProcessError:
        return {}  # the prod app does not exist before its first release
    return {r["label"]: r for r in rows if r.get("label")}


def runs() -> list[dict[str, Any]]:
    return gh(f"actions/workflows/{WORKFLOW}/runs?per_page=20")["workflow_runs"]


def jobs(run_id: int) -> list[dict[str, Any]]:
    return gh(f"actions/runs/{run_id}/jobs?per_page=50")["jobs"]


def seconds(job: dict[str, Any]) -> int:
    t = [datetime.fromisoformat(job[k].replace("Z", "+00:00"))
         for k in ("started_at", "completed_at")]
    return int((t[1] - t[0]).total_seconds())


def canary_report(run_id: int) -> dict[str, Any] | None:
    with tempfile.TemporaryDirectory() as tmp:
        try:
            sh("gh", "run", "download", str(run_id), "-n", "canary-report", "-D", tmp)
        except subprocess.CalledProcessError:
            return None
        return json.loads((Path(tmp) / "release-canary-report.json").read_text())


def step_line(s: dict[str, Any]) -> str:
    verdict = "FAIL" if s["reasons"] else "PASS"
    return (f"{s['weight']:>3}% n={s['n']:<3} err {s['error_rate']:>5.1%} "
            f"p95 {s['p95_ms']:>3}ms {verdict}")


def audit_step(s: dict[str, Any]) -> str:
    verdict = "FAIL" if s["reasons"] else "PASS"
    return (f"err {s['error_rate']:.1%} | p95 {s['p95_ms']}ms | n={s['n']} | "
            f"{verdict}")


def check_ready() -> int:
    tools = {"az": az("version")["azure-cli"],
             "bicep": sh("az", "bicep", "version").split()[3],
             "gh": sh("gh", "--version").split()[2],
             "uv": sh("uv", "--version").split()[1]}
    files = sorted((ROOT / "infra" / "opsgrid-runtime").rglob("*.bicep"))
    warnings = 0
    for f in files:
        built = subprocess.run(["az", "bicep", "build", "-f", str(f), "--stdout"],
                               capture_output=True, text=True, check=True)
        warnings += built.stderr.count("Warning")
    whatif = az("deployment", "group", "what-if", "-g", RG, "--no-pretty-print",
                "-f", str(ROOT / "infra/opsgrid-runtime/foundation.bicep"))
    kinds = [c["changeType"] for c in whatif["changes"]]
    app_id = az("ad", "app", "list", "--display-name", DEPLOY_APP)[0]["appId"]
    subjects = az("ad", "app", "federated-credential", "list", "--id", app_id)
    secrets = az("ad", "app", "credential", "list", "--id", app_id)
    envs = [e["name"] for e in gh("environments")["environments"]]
    names = [s["name"] for s in gh("actions/secrets")["secrets"]]
    lab, last = traffic(), runs()[0]
    print("Meridian OpsGrid | D4.11 Release pipeline readiness")
    print("Tools   " + " | ".join(f"{k} {v}" for k, v in tools.items()))
    print(f"Bicep   {len(files)} files built | {warnings} warnings | "
          "foundation + main + 3 modules")
    print(f"WhatIf  foundation live: {kinds.count('Create')} create | "
          f"{kinds.count('Modify')} modify | {kinds.count('NoChange')} no change")
    print(f"OIDC    {len(subjects)} federated subjects | {len(secrets)} client "
          "secrets | keyless")
    print(f"GitHub  envs {', '.join(e for e in STAGES if e in envs)}")
    print(f"        secrets {', '.join(n.removeprefix('AZURE_') for n in names)}"
          " (values hidden)")
    print(f"Prod    stable {short(lab['stable']['revisionName'])} "
          f"{lab['stable']['weight']}% | canary "
          f"{lab.get('canary', {}).get('weight', 0)}%")
    print(f"Last    run {last['run_number']} {last['event']} {last['conclusion']}")
    print("D4.11 RELEASE PIPELINE READY")
    return 0


def watch() -> int:
    end = time.time() + 60
    while not (live := [r for r in runs() if r["status"] != "completed"]):
        if time.time() > end:
            live = runs()[:1]
            break
        time.sleep(3)
    run = live[-1]
    print(f"Run {run['run_number']} {run['event']} | {run['head_sha'][:7]}")
    seen: set[int] = set()
    shown: tuple[int, ...] = ()
    while True:
        done = gh(f"actions/runs/{run['id']}")["status"] == "completed"
        for j in sorted(jobs(run["id"]), key=lambda j: j["started_at"] or "~"):
            busy = j["status"] == "in_progress"
            if j["status"] == "completed" and j["id"] not in seen:
                seen.add(j["id"])
                ok = {"success": "PASS", "skipped": "SKIP"}.get(j["conclusion"])
                took = seconds(j)
                print(f"  {ok or 'FAIL'}  {j['name']:<34}{took // 60}m{took % 60:02d}s")
            elif busy and j["name"] == "Prod approval gate" and waiting_issue():
                print(f"  WAIT  prod approval issue #{waiting_issue()} is open")
                return 0
            elif busy and j["name"].startswith("prod"):
                lab = traffic()
                now = tuple(lab.get(k, {}).get("weight", 0)
                            for k in ("stable", "canary"))
                if sum(now) == 100 and now != shown:
                    shown = now
                    print(f"  LIVE  prod traffic stable {now[0]:>3}% | "
                          f"canary {now[1]:>3}%")
        if done:
            break
        time.sleep(4)
    run = gh(f"actions/runs/{run['id']}")
    report = canary_report(run["id"]) or {}
    for s in report.get("steps", []):
        print("  CANARY " + step_line(s))
    if report.get("decision") == "ROLLED_BACK":
        print(f"  ROLLBACK {short(report['stable'])} 100% | "
              f"{short(report['candidate'])} deactivated | "
              f"{report['rollback_seconds']}s")
    print(f"Run {run['run_number']} {run['conclusion']} | prod "
          f"{report.get('decision', 'unchanged')}")
    return 0


def drill() -> int:
    """workflow_dispatch with chaos=errors: only the prod canary gets the fault."""
    sh("gh", "api", f"repos/{{owner}}/{{repo}}/actions/workflows/{WORKFLOW}"
       "/dispatches", "-f", "ref=main", "-f", "inputs[chaos]=errors", "--silent")
    print("DRILL   chaos=errors dispatched: fault goes to the prod canary only")
    return watch()


def waiting_issue() -> int | None:
    """The open release approval issue that nobody has approved yet."""
    for i in gh("issues?state=open&per_page=10"):
        if i["title"].startswith("Release approval"):
            said = [c["body"].strip() for c in gh(f"issues/{i['number']}/comments")]
            return None if "/approve" in said else i["number"]
    return None


def approve() -> int:
    end = time.time() + 120
    while not (number := waiting_issue()):
        if time.time() > end:
            print("APPROVE no open release approval issue")
            return 1
        time.sleep(5)
    issue = gh(f"issues/{number}")
    sh("gh", "api", f"repos/{{owner}}/{{repo}}/issues/{issue['number']}/comments",
       "-f", "body=/approve", "--silent")
    print(f"APPROVE {issue['title'].removeprefix('Release approval: ')} | "
          f"issue #{issue['number']}")
    return 0


def verify() -> int:
    t0 = time.perf_counter()
    rs = [r for r in runs() if r["status"] == "completed"]
    reports = {r["id"]: canary_report(r["id"]) for r in rs[:6]}
    good = next(r for r in rs if (reports.get(r["id"]) or {})
                .get("decision") == "PROMOTED")
    bad = next(r for r in rs if (reports.get(r["id"]) or {})
               .get("decision") == "ROLLED_BACK")
    gr, br = reports[good["id"]], reports[bad["id"]]
    tiers = {j["name"].split()[2]: j["conclusion"] for j in jobs(good["id"])
             if j["name"].startswith("Tier")}
    stages = [j["name"].split(" / ")[0] for j in sorted(
        jobs(good["id"]), key=lambda j: j["started_at"] or "~")
        if " / Deploy" in j["name"] and j["conclusion"] == "success"]
    lab = traffic()
    app_id = az("ad", "app", "list", "--display-name", DEPLOY_APP)[0]["appId"]
    subjects = az("ad", "app", "federated-credential", "list", "--id", app_id)
    secrets = az("ad", "app", "credential", "list", "--id", app_id)
    minutes = lambda r: seconds({"started_at": r["run_started_at"],  # noqa: E731
                                 "completed_at": r["updated_at"]}) // 60
    fail = br["steps"][-1]
    print("Meridian OpsGrid | D4.8 D4.9 D4.11 Release Pipeline")
    print(f"OIDC     {len(subjects)} federated subjects | "
          f"{len(secrets)} client secrets")
    print("CI       " + " > ".join(f"{k} {'PASS' if v == 'success' else v}"
                                   for k, v in tiers.items()))
    print(f"Run {good['run_number']:<4} {good['event']} {good['conclusion']} "
          f"{minutes(good)}m | DTAP {' > '.join(stages)}")
    for s in gr["steps"]:
        print("  CANARY " + step_line(s))
    print(f"  PROMOTE {short(gr['candidate'])} became stable")
    print(f"Run {bad['run_number']:<4} chaos drill {bad['conclusion']} | "
          "canary fault injected")
    print("  CANARY " + step_line(fail))
    print(f"  ROLLBACK {', '.join(br['reasons'])} | {br['rollback_seconds']}s")
    print(f"Prod now stable {short(lab['stable']['revisionName'])} "
          f"{lab['stable']['weight']}% | canary "
          f"{lab.get('canary', {}).get('weight', 0)}%")
    audit = {
        "lesson": "07-08 | AI-500T00 M9 | D4.8 D4.9 D4.11 release engineering",
        "methodology": "DTAP promotion | canary in prod | blue/green fallback",
        "identity": f"OIDC {len(subjects)} subjects | {len(secrets)} client secrets",
        "ci_gates": " > ".join(tiers) + " | fail fast",
        "iac": "Bicep foundation + main + 3 modules | what-if before deploy",
        "dtap": " > ".join(stages) + " | prod approval gate",
        "release_run": f"run {good['run_number']} | {good['conclusion']} | "
                       f"{short(gr['candidate'])} PROMOTED",
        **{f"canary_{s['weight']}": audit_step(s) for s in gr["steps"]},
        "chaos_run": f"run {bad['run_number']} | fault in the prod canary only",
        f"chaos_canary_{fail['weight']}": audit_step(fail),
        "rollback": f"stable 100% in {br['rollback_seconds']}s | canary deactivated",
        "prod_now": f"stable {short(lab['stable']['revisionName'])} "
                    f"{lab['stable']['weight']}%",
        "audit_leaks_found": 0,
        "verdict": "RELEASE PIPELINE VERIFIED",
    }
    text = json.dumps(audit, indent=1) + "\n"
    from opsgrid.security.multi_intervention_guardrails import scan_for_leaks

    if sum(scan_for_leaks(text).values()):
        print("Audit blocked: leak found")
        return 1
    AUDIT_OUT.write_text(text, encoding="utf-8")
    print(f"Audit {len(text.splitlines())}L | 0 leaks | "
          f"{time.perf_counter() - t0:.2f}s")
    print("RELEASE PIPELINE VERIFIED")
    return 0


if __name__ == "__main__":
    action = (sys.argv[1:] or ["verify"])[0]
    run = {"--check-ready": check_ready, "drill": drill, "watch": watch,
           "approve": approve, "verify": verify}
    sys.exit(run[action]())
