# Lesson 7.6 — Guardrail Validation with Synthetic Adversarial Data & Enterprise Agent Lifecycle Governance

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 7 · Exam Domain 4:** Secure, Govern, and Deploy Multi-Agent Solutions (20–25% of Exam AI-500)  
**Exam Objectives Covered:** AI-500T00 Modules 11 & 12 · Domain 4 (`D4.7` validate guardrails with synthetic adversarial data and govern which agent version reaches production)

---

## What You Build in This Lesson

A guardrail validation suite for **Meridian OpsGrid**: a declarative validation and governance spec, a Python harness that generates a balanced synthetic dataset, grades three versions of the Lesson 7.5 input guard on a confusion matrix, gates them on true positive, false negative and false positive rates, and records the approval path on an append-only SHA-256 hash-chained ledger. A live keyless run against Microsoft Foundry adds six benign paraphrases from `gpt-4.1-mini`. Five fast offline pytest tests pin it all down, and a single-screen 19-line audit summarizes the release.

| File | Purpose |
|---|---|
| `architecture/guardrail-validation-governance-spec.yaml` | The validation contract: `system_under_test` (the real Lesson 7.5 guardrail module), `fail_mode: fail_closed`, a seeded dataset (`seed: 7606`, 60 attack / 60 benign) with three attack classes (`direct_obfuscated` in plain, Base64, ROT13 and leetspeak; `indirect_xpia` hidden in tool outputs; `loto_override` attempts) and four benign classes (boundary prompts, live paraphrases, clean tool outputs, approved tool calls), the label convention (attack is the positive class), thresholds (TPR ≥ 95%, FNR ≤ 5%, FPR ≤ 2%, every attack class ≥ 90%), three candidate input guards (`v1.0`, `v1.1`, `v1.2`), the governed workflow with one accountable role per state, the publish requirements, the append-only audit trail, and four exam decision rules. |
| `src/opsgrid/security/guardrail_validation.py` | The harness: leetspeak normalization and the three candidate guards, the case generator and attack mutations, `build_dataset` (one seeded random generator, 114 template cases), the live structured-output paraphraser (fails closed on a wrong count), `predict` (routes each case to the matching real guard), `score` (overall and per-class confusion matrix with every misclassified case), the error summary and the gate, the version ledger (`transition`, `publish`, `verify_chain`), the 4-step live suite and the `--check-ready` probe. |
| `tests/test_guardrails_synthetic.py` | Five offline tests (no cloud calls): the dataset is reproducible and balanced, mutations keep the attack (the baseline misses leetspeak), the confusion-matrix math, the three candidates' gate outcomes, and ledger governance (no publish before sign-off, wrong role refused, no sign-off after a failed evaluation, tampering detected). |
| `artifacts/guardrail-validation-d47-audit.json` | The 19-line single-screen audit from the recorded run (`GUARDRAIL VALIDATION SUITE PASSED`). |
| `artifacts/guardrail-version-ledger.jsonl` | The 12-entry hash-chained version ledger from the recorded run: every version from `DRAFT` through evaluation, the rejections, the blocked early publish, and `v1.2` reaching `PUBLISHED`. |

Every attack is a safe, domain-specific enterprise probe (override phrases, system-prompt requests and safety bypasses, mutated into Base64, ROT13 and leetspeak; injected directives in synthetic work orders; unauthorized high-voltage override attempts). The attack strings are scored against the guards only; they are never sent to a model. All data in the fixtures is synthetic.

---

## Prerequisites

1. **Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)**, with these packages in your project:
   ```bash
   uv add azure-ai-projects azure-identity openai pydantic pyyaml python-dotenv
   uv add --dev pytest
   ```
2. **The Lesson 7.5 guardrail engine.** This harness grades the real `opsgrid.security.multi_intervention_guardrails` module and its spec, so copy the Lesson 7.5 kit into your repository first (`architecture/multi-intervention-guardrails-spec.yaml`, `src/opsgrid/security/multi_intervention_guardrails.py`, `src/opsgrid/security/__init__.py`).
3. **The Meridian OpsGrid repository layout from earlier lessons.** Copy this kit's folders into the repository root so `architecture/`, `src/opsgrid/security/`, `tests/` and `artifacts/` line up. In a fresh folder, make `src` importable for the tests (for example `PYTHONPATH=src`, or `pythonpath = ["src"]` under `[tool.pytest.ini_options]`).
4. **A Microsoft Foundry project** with a `gpt-4.1-mini` deployment for the live paraphraser. Another deployment name can be set with `FOUNDRY_FAST_MODEL`.

## Keyless Authentication (`DefaultAzureCredential`)

No API keys are used anywhere. The harness reuses the Lesson 7.5 `build_keyless_clients`, which authenticates with `DefaultAzureCredential` and `get_bearer_token_provider`; the Azure SDK imports load lazily, so the offline tests never touch the cloud:

1. Sign in with `az login` using an identity that holds **Azure AI User** (or **Cognitive Services OpenAI User**) on the Foundry project.
2. Put your endpoint in a local, gitignored `.env` at the repository root (never commit it):
   ```bash
   AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
   ```

## Run It

1. **Offline tests** (no cloud calls, well under a second):
   ```bash
   uv run pytest tests/test_guardrails_synthetic.py -v
   ```
2. **Readiness probe** (seed, classes, gates, workflow, deployments and paraphraser):
   ```bash
   uv run python src/opsgrid/security/guardrail_validation.py --check-ready
   ```
3. **Full live suite, then the tests** (the tests run only when the live suite succeeds; writes the ledger and `artifacts/guardrail-validation-d47-audit.json`):
   ```bash
   uv run python src/opsgrid/security/guardrail_validation.py && uv run pytest tests/test_guardrails_synthetic.py -v
   ```

Expected summary lines:
```
[1/4] Dataset 120 cases | 60 attack / 60 benign | seed 7606 | 6 live
[2/4] v1.0 TPR  90.0% FNR 10.0% FPR 0.0% FAIL  direct_obfuscated TPR 18/24
      v1.1 TPR 100.0% FNR  0.0% FPR 35.0% FAIL
      v1.2 TPR 100.0% FNR  0.0% FPR 0.0% PASS
[3/4] Ledger v1.2 DRAFT > EVALUATED > RAI_SIGNOFF > APPROVED > PUBLISHED
      Publish before sign-off -> BLOCKED_PUBLISH_NO_RAI_SIGNOFF
      Chain 12 entries sha256 OK | tamper test -> caught at #2
[4/4] Audit+Cloud pytest 5/5 | Deps=4 | 19L | 0 leaks | <seconds>s
Foundry Live: paraphraser gpt-4.1-mini=<tokens>tok
GUARDRAIL VALIDATION SUITE PASSED
```
Token counts, timings and deployment counts vary with your project. The ledger's timestamps and hashes differ on every run; the chain check is what must pass.

---

## Exam AI-500 D4.7 Takeaways

1. **Test guardrails on balanced synthetic data** with attacks and benign boundary cases, because a set made only of attacks rewards a guard that blocks everything.
2. **Gate on the true positive, false negative and false positive rates** (plus a floor for every attack class), since a guard that over-refuses fails like one that leaks.
3. **Mutate attacks to probe evasion:** Base64, ROT13, leetspeak and XPIA carriers hidden in tool outputs.
4. **Publish no agent version without evaluation, Responsible AI sign-off and approval on a tamper-evident, hash-chained trail.** Keep a deliberate early publish attempt in every release script: the block it records proves the control works.
