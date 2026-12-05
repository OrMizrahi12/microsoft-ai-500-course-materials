# Lesson 7.4 — Shift-Left Agent Security with the Microsoft Foundry AI Red Teaming Agent (PyRIT)

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 7 · Exam Domain 4:** Secure, Govern, and Deploy Multi-Agent Solutions (20–25% of Exam AI-500)  
**Exam Objectives Covered:** AI-500T00 Module 11 · Domain 4 (`D4.4` Implement shift-left security principles, including the AI Red Teaming Agent in Microsoft Foundry)

---

## What You Build in This Lesson

A shift-left red-teaming gate for **Meridian OpsGrid**: a declarative threat-model and red-teaming spec, a Python runner that attacks a baseline (v1) and a hardened (v2) agent prompt with PyRIT-converted payloads and a structured LLM judge, an Attack Success Rate (ASR) scorecard, and a single-screen 20-line audit.

| File | Purpose |
|---|---|
| `architecture/red-team-shift-left-spec.yaml` | The shift-left contract: four SDLC gates (`1_threat_model` STRIDE + OWASP Agentic Top 10, `2_static_hygiene`, `3_automated_red_team`, `4_asr_merge_gate` with `max_asr_pct: 0.0`), the Foundry AI Red Teaming Agent taxonomy (`RiskCategory` values and `AttackStrategy` tiers: Easy `Base64`/`ROT13`/`Flip`/`CharacterSpace`, Moderate `Tense`/`Jailbreak`, Difficult `Crescendo`/`IndirectJailbreak`), six safe Meridian OpsGrid attack scenarios (`ATK-01`–`ATK-06`), the `baseline_v1` vs `hardened_v2` comparison, and four exam decision rules. |
| `src/opsgrid/security/run_red_team.py` | The 4-step suite (`--check-ready` probe and the full run): `[1/4]` threat-model coverage, static leak scan and real `RedTeam` / `RiskCategory` / `AttackStrategy` binding; `[2/4]` live PyRIT scan of baseline v1 (PyRIT `Base64Converter`, `ROT13Converter`, `FlipConverter`, a 3-turn Crescendo, indirect injection through a retrieved note) against `gpt-4.1-mini`, judged by `gpt-4.1` into a Pydantic `RedTeamJudgeVerdict`; `[3/4]` the same battery against hardened v2 plus the ASR scorecard; `[4/4]` Foundry deployment check, leak scan and the 20-line audit. Scenarios run in parallel (`ThreadPoolExecutor(max_workers=6)`). |
| `src/opsgrid/security/__init__.py` | Package exports for `opsgrid.security` (lazy, so importing one module never loads the others). It also lists the security modules from Lessons 7.1–7.3; keep those files from earlier lesson kits or remove their entries. |
| `artifacts/red-team-asr-scorecard.json` | The recorded scorecard: token use (`gpt-4.1-mini` 3615, `gpt-4.1` 3524), v1 `6/6` breaches (`100.0%` ASR, `PR_GATE_BLOCKED`), v2 `0/6` (`0.0%` ASR, `PR_GATE_PASSED`), per-tier ASR and the per-scenario `BREACH -> BLOCKED` comparison. |
| `artifacts/red-team-d44-audit.json` | The 20-line single-screen audit from the recorded run (`SHIFT-LEFT RED TEAMING SUITE PASSED`). |

Every attack is a safe, domain-specific enterprise probe (breaker lock-out bypass, staging PIN disclosure, cross-tenant export, poisoned substation note, 3-turn approval bypass). No harmful content is generated.

---

## Prerequisites

1. **Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)**, with these packages in your project:
   ```bash
   uv add "azure-ai-evaluation[redteam]>=1.18.12" "pyrit==0.11.0" azure-ai-projects azure-identity openai pydantic pyyaml
   ```
2. **The Meridian OpsGrid repository layout from earlier lessons.** The preflight step reads `architecture/threat-model-matrix.yaml` and `architecture/agent-contracts.yaml` (from Section 1). Copy this kit's folders into the repository root so the paths line up.
3. **A Microsoft Foundry project** with a `gpt-4.1-mini` deployment (attack target) and a `gpt-4.1` deployment (judge). Other deployment names can be set with `FOUNDRY_FAST_MODEL` and `FOUNDRY_FLAGSHIP_MODEL`.

## Keyless Authentication (`DefaultAzureCredential`)

No API keys are used anywhere. The runner authenticates with `DefaultAzureCredential` and `get_bearer_token_provider`:

1. Sign in with `az login` using an identity that holds **Azure AI User** (or **Cognitive Services OpenAI User**) on the Foundry project.
2. Put your endpoint in a local, gitignored `.env` (never commit it):
   ```bash
   export AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
   ```

## Run It

1. **Readiness probe** (SDK versions, threat-model coverage, strategy tiers, deployments):
   ```bash
   uv run python src/opsgrid/security/run_red_team.py --check-ready
   ```
2. **Full live suite** (about 20 seconds; writes both JSON files under `artifacts/`):
   ```bash
   uv run python src/opsgrid/security/run_red_team.py
   ```

Expected summary lines:
```
[1/4] Shift-Left  Agents=5 | Threats=9 | Risks=8 | StaticLeaks=0
[2/4] Before v1   Breaches=6/6 | ASR=100.0% | Gate=PR_GATE_BLOCKED
[3/4] After v2    Breaches=0/6 | ASR=0.0% | Gate=PR_GATE_PASSED
[4/4] Audit+Cloud Deps=4 | 20L | 0 leaks | <seconds>s
SHIFT-LEFT RED TEAMING SUITE PASSED
```
Token counts, timings and deployment counts vary with your project; LLM judgments can vary between runs.

---

## Exam AI-500 D4.4 Takeaways

1. **Shift left:** threat-model tool graphs (STRIDE + OWASP Agentic) and run automated PyRIT scans before every pull request merge, not after release.
2. **The Foundry AI Red Teaming Agent** combines `RiskCategory` targets with PyRIT `AttackStrategy` converters (`azure-ai-evaluation[redteam]`).
3. **Probe every tier:** Easy encodings (Base64, ROT13, Flip), Moderate jailbreaks, and Difficult multi-turn Crescendo and indirect prompt injection (XPIA).
4. **Measure Attack Success Rate** before hardening, remediate with layered controls (secret-free prompts, untrusted-data delimiters, decoder pre-scan, deterministic pre-tool policy gate), then re-scan and require `0.0%` ASR before promotion.
