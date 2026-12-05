"""Exam AI-500 decision drill and readiness check for Meridian OpsGrid AI.

    uv run python src/opsgrid/exam/decision_drill.py              # the drill
    uv run python src/opsgrid/exam/decision_drill.py --readiness  # readiness
    uv run python src/opsgrid/exam/decision_drill.py --export-html

Offline: no model call, no Azure call. Scenarios live in scenarios.yaml.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import textwrap
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
SCENARIOS = Path(__file__).with_name("scenarios.yaml")
MATRIX = ROOT / "docs" / "exam-ai500-decision-matrix.md"
AUDIT = ROOT / "artifacts" / "exam-ai500-readiness.json"
WIDTH, ROWS = 96, 23
CLEAR = "\033[H\033[2J"
G, R, Y, B, D, X = ("\033[32m", "\033[31m", "\033[33m", "\033[1m", "\033[2m", "\033[0m")

# Microsoft Learn: AI-500 study guide (updated 2026-07-16), checked 2026-12-05.
CHECKED, GUIDE = "2026-12-05", "2026-07-16"
DOMAINS = {  # id: (name, weight, official skills, course lessons)
    "D1": ("Architect", "15-20%", 15, 6),
    "D2": ("Develop", "30-35%", 19, 20),
    "D3": ("Evaluate, optimize, monitor", "20-25%", 10, 8),
    "D4": ("Secure, govern, deploy", "20-25%", 11, 8),
}
LEAKS = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
                   r"|[\w.+-]+@[\w-]+\.[\w.]+", re.I)


def load() -> list[dict]:
    return yaml.safe_load(SCENARIOS.read_text())


def wrap(text: str, indent: int = 0) -> list[str]:
    return textwrap.wrap(" ".join(text.split()), WIDTH - indent) or [""]


def question(q: dict, n: int, score: str) -> list[str]:
    name = DOMAINS[q["domain"]][0]
    head = (f"Q{q['id']}/{n} | {q['domain']} {name} | {q['style']} | "
            f"built in Lesson {q['lesson']}")
    out = [f"{B}{head}{X}{' ' * max(2, WIDTH - len(head) - len(score))}{score}", ""]
    out += wrap(q["scenario"]) + [""]
    if q.get("diagram"):
        out += [f"{Y}{line}{X}" for line in q["diagram"].rstrip().splitlines()] + [""]
    out += [f"{B}{q['ask']}{X}"]
    out += [f"  {k}  {v}" for k, v in q["options"].items()] + [""]
    return out


def verdict(q: dict, pick: str) -> list[str]:
    ans = q["answer"]
    if pick == ans:
        out = [f"{G}{B}CORRECT{X}  {ans}  {q['options'][ans]}"]
    else:
        out = [f"{R}{B}MISSED{X}   you picked {pick} | answer {ans}  "
               f"{q['options'][ans]}"]
    out += [f"  why    {line}" for line in wrap(q["why"], 9)]
    out += [f"  {k}      {v}" for k, v in sorted(q["fails"].items())]
    sig = " | ".join(f'"{s}"' for s in q["signals"])
    out.append(f"{D}signals{X}  {sig} | matrix table {q['matrix']}")
    return out


def ask(prompt: str, scripted: list[str] | None) -> str:
    if scripted is None:
        return input(prompt).strip().upper()[:1]
    pick = scripted.pop(0) if scripted else ""
    print(prompt + pick)
    return pick


def drill(scripted: list[str] | None = None) -> dict:
    qs, picks, hits = load(), [], 0
    for q in qs:
        print(CLEAR + "\n".join(question(q, len(qs), f"score {hits}/{len(picks)}")))
        pick = ""
        while pick not in q["options"]:
            pick = ask("your answer: ", scripted)
        picks.append(pick)
        hits += pick == q["answer"]
        print("\n".join(verdict(q, pick)))
        ask("Enter for the next scenario ", None if scripted is None else [])
    return summary(qs, picks)


def summary(qs: list[dict], picks: list[str]) -> dict:
    ok = [p == q["answer"] for q, p in zip(qs, picks)]
    lines = [f"{B}Exam AI-500 decision drill | Meridian OpsGrid | "
             f"{len(qs)} original scenarios{X}",
             f"{D}{'#':>2}  {'DOMAIN':<6}  {'STYLE':<20}  {'LESSON':<6}  "
             f"{'YOUR PICK':<44}  RESULT{X}"]
    for q, p, hit in zip(qs, picks, ok):
        mark = f"{G}CORRECT{X}" if hit else f"{R}MISSED{X}"
        pick = f"{p} {q['short'] if hit else q['options'][p]}"[:44]
        lines.append(f"{q['id']:>2}  {q['domain']:<6}  {q['style']:<20}  "
                     f"{q['lesson']:<6}  {pick:<44}  {mark}")
    by = {d: [h for q, h in zip(qs, ok) if q["domain"] == d] for d in DOMAINS}
    dom = " | ".join(f"{d} {sum(h)}/{len(h)}" for d, h in by.items())
    fails = sum(len(q["fails"]) for q in qs)
    score, pct = sum(ok), round(100 * sum(ok) / len(qs))
    audit = save(qs, picks, ok, dom, fails)
    passed = pct >= 70
    lines += ["", f"By domain   {dom}",
              f"Traps       {fails} distractors explained | {len(qs)} signal-word"
              f" sets | {len(sections())} matrix tables",
              f"Audit       artifacts/{AUDIT.name} | {audit['lines']} lines | "
              f"{audit['leaks']} leaks",
              f"{B}SCORE {score}/{len(qs)} ({pct}%){X} | real exam pass mark: "
              f"700 on a 1-1,000 scale",
              f"{G if passed else R}{B}EXAM AI-500 DRILL "
              f"{'PASSED' if passed else 'NEEDS ANOTHER ROUND'}{X}"]
    print(CLEAR + "\n".join(lines))
    return {"score": score, "of": len(qs), **audit}


def save(qs: list[dict], picks: list[str], ok: list[bool], dom: str,
         fails: int) -> dict:
    styles = [q["style"] for q in qs]
    m = matrix_stats()
    body = {
        "exam": "AI-500 Designing and Implementing Multi-Agent AI Solutions",
        "learn_checked": f"{CHECKED} | study guide updated {GUIDE}",
        "weights": " | ".join(f"{d} {v[1]}" for d, v in DOMAINS.items())
        + " | 55 skills",
        "matrix": f"{m['tables']} tables | {m['options']} options | "
        f"{m['cited']} lessons cited | {m['found']} in git history",
        "drill": f"{len(qs)} scenarios | {styles.count('case study')} case study | "
        f"{styles.count('architecture diagram')} diagram | "
        f"{styles.count('code completion')} code completion",
        "answers": " ".join(picks),
        "score": f"{sum(ok)}/{len(qs)} ({round(100 * sum(ok) / len(qs))}%)",
        "by_domain": dom,
        "distractors_explained": fails,
        "exam_facts": "pass 700 of 1,000 scaled | Learn open in the exam",
        "renewal": "yearly | free | online, open book | six-month window",
        "model_calls": 0,
        "audit_leaks_found": 0,
        "verdict": "EXAM AI-500 DRILL "
        + ("PASSED" if sum(ok) * 10 >= 7 * len(qs) else "NEEDS ANOTHER ROUND"),
    }
    text = json.dumps(body, indent=2)
    body["audit_leaks_found"] = len(LEAKS.findall(text))
    text = json.dumps(body, indent=2) + "\n"
    AUDIT.write_text(text)
    return {"lines": text.count("\n"), "leaks": body["audit_leaks_found"]}


def sections() -> list[dict]:
    out, cur = [], None
    for line in MATRIX.read_text().splitlines():
        m = re.match(r"## (\d+)\. (.+) · (D\d(?: D\d)*)$", line)
        if m:
            cur = {"n": int(m[1]), "domains": m[3].split(), "rows": []}
            out.append(cur)
        elif line.startswith("## "):
            cur = None
        elif cur and line.startswith("| ") and not line.startswith("| Pick"):
            cur["rows"].append(line.split("|")[1].strip())
    return out


def matrix_stats() -> dict:
    secs = sections()
    cited = sorted({n for s in secs for row in s["rows"]
                    for n in re.findall(r"\d\.\d", row)})
    log = subprocess.run(["git", "log", "--format=%s"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    built = set(re.findall(r"^Lesson (\d\.\d+):", log, re.M))
    return {"tables": len(secs), "options": sum(len(s["rows"]) for s in secs),
            "cited": len(cited), "found": len(set(cited) & built), "secs": secs}


def readiness() -> None:
    qs, m = load(), matrix_stats()
    print(f"{B}Exam AI-500 readiness | Meridian OpsGrid | "
          f"Microsoft Learn checked {CHECKED}{X}")
    print(f"{D}DOMAIN                          WEIGHT  SKILLS  LESSONS  "
          f"MATRIX TABLES      DRILL{X}")
    gaps = 0
    for d, (name, w, skills, lessons) in DOMAINS.items():
        tabs = [str(s["n"]) for s in m["secs"] if d in s["domains"]]
        drills = sum(q["domain"] == d for q in qs)
        gaps += not (tabs and drills and lessons)
        print(f"{d} {name:<28} {w:>6}  {skills:>6}  {lessons:>7}  "
              f"{' '.join(tabs):<17}  {drills:>5}")
    total = sum(v[3] for v in DOMAINS.values())
    print(f"{'TOTAL':<31} {'100%':>6}  {55:>6}  {total:>7}  "
          f"{str(m['tables']) + ' tables':<17}  {len(qs):>5}")
    styles = [q["style"] for q in qs]
    print()
    print(f"Matrix  {m['tables']} tables | {m['options']} options | {m['cited']} "
          f"lessons cited | {m['found']} found in git history")
    print(f"Drill   {len(qs)} scenarios | {styles.count('case study')} case study | "
          f"{styles.count('architecture diagram')} architecture diagram | "
          f"{styles.count('code completion')} code completion")
    print("Exam    pass 700 on a 1-1,000 scale | Microsoft Learn open in the exam,"
          " timer runs")
    print("Renew   every year | free | online | open book | six-month window")
    print(f"Gaps    {gaps} domains without lessons, matrix tables and drill scenarios")
    ready = gaps == 0 and m["cited"] == m["found"]
    print(f"{G if ready else R}{B}EXAM AI-500 "
          f"{'READY TO DRILL' if ready else 'NOT READY'}{X}")


def export_html() -> Path:
    """Printable HTML of the matrix: headings, tables, lists and paragraphs."""
    def inline(text: str) -> str:
        text = re.sub(r"`([^`]+)`", r"<code>\1</code>", html.escape(text))
        return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)

    blocks: list[list[str]] = [[]]
    for line in MATRIX.read_text().splitlines():
        if line.strip():
            blocks[-1].append(line)
        elif blocks[-1]:
            blocks.append([])
    out = []
    for block in filter(None, blocks):
        first = block[0]
        if m := re.match(r"(#+) (.+)", first):
            out.append(f"<h{len(m[1])}>{inline(m[2])}</h{len(m[1])}>")
            block = block[1:]
            if not block:
                continue
            first = block[0]
        if first.startswith("|"):
            rows = [[c.strip() for c in r.strip().strip("|").split("|")]
                    for r in block if not set(r) <= set("|- ")]
            head = "".join(f"<th>{inline(c)}</th>" for c in rows[0])
            body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r)
                           + "</tr>" for r in rows[1:])
            out.append(f"<table><tr>{head}</tr>{body}</table>")
        elif first.startswith("- "):
            items: list[str] = []
            for line in block:
                if line.startswith("- "):
                    items.append(line[2:])
                else:
                    items[-1] += " " + line.strip()
            out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items)
                       + "</ul>")
        else:
            out.append(f"<p>{inline(' '.join(block))}</p>")
    css = ["body{font:15px/1.45 'Segoe UI',sans-serif;max-width:1000px;",
           "margin:24px auto;color:#111}",
           "table{border-collapse:collapse;width:100%;margin:6px 0;",
           "page-break-inside:avoid}",
           "th,td{border:1px solid #bbb;padding:4px 8px;text-align:left}",
           "th{background:#eef} li{margin:3px 0}",
           "h2{margin-top:28px;page-break-after:avoid}"]
    head = ["<!doctype html>", "<html><head><meta charset='utf-8'>",
            "<title>Exam AI-500 Decision Matrix</title>", "<style>", *css,
            "</style></head><body>"]
    body = [textwrap.fill(line.replace("><", ">\n<"), 88, break_long_words=False,
                          break_on_hyphens=False) for line in out]
    doc = "\n".join(head + body + ["</body></html>", ""])
    path = MATRIX.with_suffix(".html")
    path.write_text(doc)
    return path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--readiness", action="store_true")
    p.add_argument("--export-html", action="store_true")
    p.add_argument("--answers", help="scripted picks, e.g. BCDACBDABD")
    a = p.parse_args()
    if a.readiness:
        readiness()
    elif a.export_html:
        print(export_html().relative_to(ROOT))
    else:
        drill(list(a.answers) if a.answers else None)


if __name__ == "__main__":
    main()
