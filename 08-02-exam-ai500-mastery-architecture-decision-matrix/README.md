# Lesson 8.2 — Exam AI-500 Expert Mastery: Architecture Decision Matrix, Case Studies & Exam Traps

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions
**Section 8 · All four exam domains:** this lesson closes Section 8 and turns the whole course into exam decisions: Domain 1 (architect, 15–20%), Domain 2 (develop, 30–35%), Domain 3 (evaluate, optimize and monitor, 20–25%) and Domain 4 (secure, govern and deploy, 20–25%).

---

## The headline deliverable: the Expert Architecture Decision Matrix & Final Study Cheat Sheet

`docs/exam-ai500-decision-matrix.md` is the sheet to keep. Open `docs/exam-ai500-decision-matrix.html` in any browser and print it to PDF for a paper copy.

- **Nine decision tables, 48 options, 23 course lessons cited.** Every row says when to *choose* an option and when to *avoid* it, and the number in brackets is the course lesson that built it. A **Signals** line under each table lists the words in a question that point to each pick, and a **Trap** or **Fix** line names the classic distractor.

| # | Table | Exam domains |
|---|---|---|
| 1 | Orchestration patterns | D1 D2 |
| 2 | Frameworks and hosting | D1 D2 |
| 3 | Protocols and integration | D1 D2 |
| 4 | Memory and knowledge stores | D1 D2 |
| 5 | Context window failures | D2 D3 |
| 6 | Caches and Model Router | D2 D3 |
| 7 | Identity, auth and secrets | D1 D4 |
| 8 | Guardrails and red teaming | D4 |
| 9 | Release and rollback | D4 |
| 10 | Final cheat sheet: exam facts, seven-day plan, renewal roadmap | all |

**The method:** find the constraint, match its signal words, cross out every option whose "avoid when" fits, then pick.

## Files in this kit

| File | Purpose |
|---|---|
| `docs/exam-ai500-decision-matrix.md` | The decision matrix and the final cheat sheet (section 10). |
| `docs/exam-ai500-decision-matrix.html` | The same sheet as a printable page (regenerate it with `--export-html`). |
| `src/opsgrid/exam/decision_drill.py` | The offline decision drill, the readiness check, the HTML export and the readiness audit with its leak scan. No model call and no Azure call. |
| `src/opsgrid/exam/scenarios.yaml` | Ten original practice scenarios, written for this course (none is copied from a real exam question): 7 case studies, 2 architecture diagrams and 1 Python code completion, covering D1 ×2, D2 ×3, D3 ×2 and D4 ×3. |
| `tests/unit/test_exam_drill.py` | Four offline unit tests: every scenario is complete, all domains and styles are covered, every screen fits the terminal, and every matrix row cites a lesson. |
| `artifacts/exam-ai500-readiness.json` | The 16-line readiness audit from the recorded run: 10/10, `D1 2/2 | D2 3/3 | D3 2/2 | D4 3/3`, 30 distractors explained, 0 model calls, 0 leaks, `EXAM AI-500 DRILL PASSED`. |

## Set up

1. **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/). The drill needs only PyYAML, which the Meridian OpsGrid project already uses.
2. **The Meridian OpsGrid repository from earlier lessons.** Copy this kit's folders into the repository root so `docs/`, `src/opsgrid/exam/`, `tests/unit/` and `artifacts/` line up. The readiness check reads `git log` to confirm that every lesson the matrix cites exists in your repository's history, so run it inside the repository you built during the course.

## Run the readiness check

```bash
uv run python src/opsgrid/exam/decision_drill.py --readiness
```

It answers in about a second and prints: the date Microsoft Learn was checked, the four domains with their weights and skill counts, the course lessons, matrix tables and drill scenarios behind each domain, the matrix statistics (9 tables, 48 options, 23 lessons cited, how many are found in your git history), the drill styles, the exam facts, the renewal facts and the gaps. It ends with `EXAM AI-500 READY TO DRILL` when no domain lacks lessons, tables or scenarios.

## Run the decision drill

```bash
uv run python src/opsgrid/exam/decision_drill.py
```

One scenario per screen. Read the constraint, type your letter at `your answer:` and press Enter. The verdict shows `CORRECT` or `MISSED`, why the answer wins, one reason per distractor, the signal words and the matrix table to review. Press Enter for the next scenario. The summary lists every pick with its domain, style and lesson, the score by domain, and writes `artifacts/exam-ai500-readiness.json` after a leak scan.

- **Run it twice:** once cold, and once after reviewing every miss. The second run shows what actually stuck.
- **A scripted run** (for a check after you edit the scenarios): `uv run python src/opsgrid/exam/decision_drill.py --answers BCDACBDABD`
- **Add your own scenarios** to `scenarios.yaml` with the same fields: `domain`, `style`, `lesson`, `matrix`, `scenario`, an optional `diagram`, `ask`, `options` A–D, `answer`, `short`, `why`, `fails` (one reason per distractor) and `signals`. Then run the tests:

```bash
uv run pytest tests/unit/test_exam_drill.py -q
```

## Use the seven-day plan

Section 10 of the matrix holds the plan. It front-loads Develop, the heaviest domain:

| Day | Focus | Do this |
|---|---|---|
| 1 | D2 Develop (30–35%), part 1 | Tables 2–4; rerun the 3.x and 4.x audits |
| 2 | D2 Develop, part 2 | Tables 1 and 6; rerun the 5.x audits |
| 3 | D3 Evaluate (20–25%) | Tables 5–6; read a trace and a scorecard |
| 4 | D4 Secure (20–25%) | Tables 7–9; replay a canary rollback |
| 5 | D1 Architect (15–20%) | Draw the capstone stack from memory (8.1) |
| 6 | Full simulation, timed | A Section 9 exam; map each miss to a table |
| 7 | Light review, logistics | Traps, signals, sandbox, ID check, sleep |

## Renewal roadmap

Expert certifications expire every year. Renewal is free: a short online assessment on Microsoft Learn, unproctored and open book. The window opens six months before expiry; pass it and the certification extends one year from the expiration date, and you can retry as often as needed until then. Each quarter, rerun the drill, reread the study guide's skills list and update any matrix row whose service changed.

## Official sources

The exam facts in the cheat sheet come from Microsoft Learn, checked on 2026-12-05. The AI-500 study guide was dated 2026-07-16 ("Last updated") when it was checked. Microsoft updates exams and their pages, so check them again before your exam date:

- Study guide for Exam AI-500: https://learn.microsoft.com/en-us/credentials/certifications/resources/study-guides/ai-500
- Exam AI-500: https://learn.microsoft.com/en-us/credentials/certifications/exams/ai-500/
- Microsoft Certified: Multi-Agent AI Solutions Expert: https://learn.microsoft.com/en-us/credentials/certifications/multi-agent-ai-solutions-expert/
- Exam duration and exam experience: https://learn.microsoft.com/en-us/credentials/support/exam-duration-exam-experience
- Exam scoring and score reports: https://learn.microsoft.com/en-us/credentials/certifications/exam-scoring-reports
- Retake policy: https://learn.microsoft.com/en-us/credentials/support/retake-policy
- Renew your Microsoft Certification: https://learn.microsoft.com/en-us/credentials/certifications/renew-your-microsoft-certification

Not stated by Microsoft, and not claimed here: the exact AI-500 question count and duration (only the role-based defaults), or which question types AI-500 uses. The drill's case-study, diagram and code-completion styles are practice styles, not the exam's announced format.
