# Lesson 9.2 — Full Exam AI-500 Simulation #2

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions
**Section 9 · Extra: full-length exam simulations.** Simulation #2 leans on production work: agent composition, A2A tasks, open-weight models on managed compute, the four context-window failure modes, tracing and telemetry cost, Zero Trust identity, red teaming and release.

---

## What is in this kit

| File | Purpose |
|---|---|
| `exam_sim_2.html` | The timed simulator: 50 questions, a 100-minute practice timer, flags, a question navigator, Check Answer explanations and the final mastery report. One self-contained file that runs offline. |
| `exam_sim_2_rationale_guide.md` | All 50 questions with the answer, why it wins, why every distractor fails, and the course lesson to review. Read it after your timed run. |
| `exam_sim_2_questions.json` | The same 50 questions as structured data (domain, objective, type, options, answer, explanations, review lessons), handy for your own flashcards or tools. |

## Honest scope

- These are **original exam-style practice questions written for this course**. They are not taken from any real exam.
- Microsoft does not publish the real exam's question count or question formats, so this simulation is **exam-style, not the real exam's count or format**.
- The 1000-point score is simply your **raw score × 20** (50 correct = 1000), compared against the 700 pass mark. It is not Microsoft's scaled scoring.
- Skills are mapped to the Exam AI-500 study guide (skills measured as of July 16, 2026):

| Domain | Skill area | Weight | Questions |
|---|---|---|---|
| D1 | Architect multi-agent solutions | 15–20% | 10 (Q01–Q10) |
| D2 | Develop multi-agent solutions in Azure | 30–35% | 16 (Q11–Q26) |
| D3 | Evaluate, optimize, and monitor multi-agent solutions | 20–25% | 12 (Q27–Q38) |
| D4 | Secure, govern, and deploy multi-agent solutions | 20–25% | 12 (Q39–Q50) |

Question types: 10 case-study questions in two case studies (Corvane Robotics / ServiceForge, Q01–Q05; Aerovale Airlines / CrewDesk, Q41–Q45), 10 code completions, 8 choose-two items, 3 ordering problems and 19 single-answer questions. Both companies are fictional.

## Take the simulation offline

1. Download this folder and double-click `exam_sim_2.html` (any modern browser: Chrome, Edge, Firefox or Safari). No internet connection, account or installation is needed.
2. Press **Start Exam Simulation #2**. The 100-minute timer starts at once: that is two minutes per question.
3. For each question, select your answer (two options for a choose-two item, the correct sequence for an ordering problem) and click **Check Answer** to lock it and see why it wins and why each distractor fails.
4. On a case-study question, read the case brief and its numbered requirements first: each of the five questions in a case tests one requirement.
5. Use **Flag** for anything that takes more than about three minutes, and come back to it from the **Navigator**.
6. After the last question, the **Final Mastery Report** shows your raw score, the practice score (raw × 20, pass 700) and your result per domain.
7. **Review Any Question** reopens any question with its explanation; **Retake Timed Exam** starts a fresh timed run.

Your answers stay in your browser tab only; closing or reloading the page starts over.

## How to use the rationale guide

1. Take the timed run first, with the guide closed, so the score shows what you really know.
2. Then read the guide for **every** question, including the ones you got right: each distractor fails for a reason you can reuse on another question.
3. For every miss, note the constraint words you skipped, then rewatch the course lesson named after the question.
4. Any domain below 70% tells you which section to rewatch first.
5. Retake the simulation in a day or two with the rationales closed, and compare your domain scores before you move on to Simulation #3.

## The method used in the lesson

Find the constraint, cross out every option that breaks it, and the answer is the option left standing.
