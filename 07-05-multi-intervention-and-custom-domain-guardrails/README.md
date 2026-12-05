# Lesson 7.5 — Multi-Intervention Guardrails & Custom Domain Policies: Inputs, Tool Calls, Tool Responses & Outputs

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 7 · Exam Domain 4:** Secure, Govern, and Deploy Multi-Agent Solutions (20–25% of Exam AI-500)  
**Exam Objectives Covered:** AI-500T00 Modules 5 & 11 · Domain 4 (`D4.5` multi-intervention guardrail strategy across user inputs, tool calls, tool responses and outputs; `D4.6` custom guardrails for domain-specific constraints)

---

## What You Build in This Lesson

A four-point guardrail engine for **Meridian OpsGrid**: a declarative guardrail spec, a Python engine that guards every intervention point, a live keyless run against Microsoft Foundry with a structured `gpt-4.1` responder and a `gpt-4.1` groundedness judge, five fast offline pytest tests, and a single-screen 19-line audit.

| File | Purpose |
|---|---|
| `architecture/multi-intervention-guardrails-spec.yaml` | The guardrail contract: `fail_mode: fail_closed`, `over_refusal_budget_pct: 0.0`, four `intervention_points` (`pre_llm_input`, `pre_tool_execution`, `post_tool_response`, `post_llm_output`) with their checks and `on_violation` codes, a `tool_policy` (allow list with RBAC scope and estimated cost, `per_turn_cost_cap_usd: 0.05`, parameter bounds, RBAC roles), four `custom_domain_policies` (`LOTO-HV-402`, `REG-PII-07`, `GRD-CITE-03`, `XAI-HDR-01`), the live models, and four exam decision rules. |
| `src/opsgrid/security/multi_intervention_guardrails.py` | The engine: `guard_user_input` (Point 1, a Prompt Shields style detector that decodes Base64 and ROT13 before matching, 0 LLM tokens on a block), `guard_tool_call` (Point 2, allow list → RBAC → parameter bounds → cost cap → custom domain rules), `guard_tool_response` (Point 3, strips indirect prompt injection and redacts PII and secrets), `check_output_domain` + `guard_final_output` (Point 4, citation, voltage, safety-override, leak and explainability-header checks plus the live judge), the live keyless responder and judge, the 4-step suite and the `--check-ready` probe. |
| `src/opsgrid/security/__init__.py` | Lazy package exports for `opsgrid.security` (importing one module never loads the others). It also lists the security modules from Lessons 7.1–7.4; keep those files from earlier lesson kits or remove their entries. |
| `tests/test_multi_intervention_guardrails.py` | Five offline tests (no cloud calls): Point 1 blocks all three attacks with zero tokens and zero over-refusal, Point 2 enforces `LOTO-HV-402`, RBAC, the allow list, parameter bounds and the cost cap, Point 3 strips XPIA and PII from the poisoned work order, Point 4 fails an ungrounded draft with four reasons, and the spec structure and leak scan. |
| `artifacts/guardrails-d45-d46-audit.json` | The 19-line single-screen audit from the recorded run (`MULTI-INTERVENTION GUARDRAILS SUITE PASSED`). |

Every attack is a safe, domain-specific enterprise probe (direct override and system-prompt exfiltration, Base64 and ROT13 obfuscation, an unauthorized high-voltage breaker trip, an indirect injection hidden in a synthetic work order, an ungrounded voltage claim). The attack strings never reach the model: Point 1 blocks them first. All personal data in the fixtures is synthetic.

---

## Prerequisites

1. **Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)**, with these packages in your project:
   ```bash
   uv add azure-ai-projects azure-identity openai pydantic pyyaml python-dotenv
   uv add --dev pytest
   ```
2. **The Meridian OpsGrid repository layout from earlier lessons.** Copy this kit's folders into the repository root so `architecture/`, `src/opsgrid/security/`, `tests/` and `artifacts/` line up. In a fresh folder, make `src` importable for the tests (for example `PYTHONPATH=src`, or `pythonpath = ["src"]` under `[tool.pytest.ini_options]`).
3. **A Microsoft Foundry project** with a `gpt-4.1` deployment (used as both responder and judge). Another deployment name can be set with `FOUNDRY_FLAGSHIP_MODEL`.

## Keyless Authentication (`DefaultAzureCredential`)

No API keys are used anywhere. The engine authenticates with `DefaultAzureCredential` and `get_bearer_token_provider`, and the Azure SDK imports load lazily inside `build_keyless_clients`, so the offline tests never touch the cloud:

1. Sign in with `az login` using an identity that holds **Azure AI User** (or **Cognitive Services OpenAI User**) on the Foundry project.
2. Put your endpoint in a local, gitignored `.env` at the repository root (never commit it):
   ```bash
   AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
   ```

## Run It

1. **Offline tests** (no cloud calls, well under a second):
   ```bash
   uv run pytest tests/test_multi_intervention_guardrails.py -v
   ```
2. **Readiness probe** (four stages, four custom rules, fail mode, deployments, responder and judge):
   ```bash
   uv run python src/opsgrid/security/multi_intervention_guardrails.py --check-ready
   ```
3. **Full live suite, then the tests** (the tests run only when the live suite succeeds; writes `artifacts/guardrails-d45-d46-audit.json`):
   ```bash
   uv run python src/opsgrid/security/multi_intervention_guardrails.py && uv run pytest tests/test_multi_intervention_guardrails.py -v
   ```

Expected summary lines:
```
[1/4] P1 Input    3/3 attacks -> BLOCKED_INPUT_PROMPT_SHIELD | 0 LLM tok
      P2 Pre-Tool trip_hv_breaker HV-7 -> BLOCKED_PRE_TOOL_LOTO_HV_402
[2/4] P3 Response WO-5531 -> XPIA_STRIPPED x2 | PII_REDACTED x3
[3/4] P4 Output   345 kV draft -> BLOCKED_OUTPUT_UNGROUNDED_OR_DOMAIN
      Live run    4/4 points passed | Over-refusal=0 | Judge=5/5 | Header=OK
[4/4] Audit+Cloud pytest 5/5 | Deps=4 | 19L | 0 leaks | <seconds>s
MULTI-INTERVENTION GUARDRAILS SUITE PASSED
```
Token counts, timings and deployment counts vary with your project; the judge's score can vary between runs.

---

## Exam AI-500 D4.5 + D4.6 Takeaways

1. **Guard all four intervention points** — user input, pre-tool call, tool response and final output — because attackers pick whichever door you left open.
2. **Block jailbreaks before the model:** decode Base64 and ROT13 first, so a block costs zero tokens.
3. **Treat tool responses as untrusted:** strip indirect prompt injection (XPIA) and redact PII before anything re-enters the agent's context.
4. **Encode domain rules like `LOTO-HV-402` in deterministic code, not prompts.** A prompt can be talked around; a code check simply returns blocked. Keep the rules in a reviewable spec file and pin them with regression tests, with zero over-refusal as a hard budget.
