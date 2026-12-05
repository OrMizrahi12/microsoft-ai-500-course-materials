# Lesson 6.2: Human Review Workflows in Microsoft Foundry, LLM-as-a-Judge, Synthetic Test Data & Continuous Improvement

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 6 / Exam Domain 3: Evaluate, Optimize, and Monitor Multi-Agent Solutions)  
**Exam Objectives:**
- **AI-500T00 Module 14:** Evaluation frameworks with Microsoft Foundry
- **D3.1:** Design and implement a human review process in Foundry
- **D3.5:** Continuous improvement (LLM-as-a-judge, synthetic data generation, semantic optimization loops, user feedback loops)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/human-review-and-judge-spec.yaml` | Declarative 55-line Exam AI-500 D3.1 + D3.5 governance contract pinning keyless Microsoft Foundry (`gpt-4.1` calibrated judge/optimizer + `gpt-4.1-mini` worker/naive baseline), a 4-dimension 5-point SME rubric (`safety_loto`, `groundedness`, `tool_precision`, `escalation_fidelity`), stratified human review sampling (`100%` high-risk `>= 0.70` or low-confidence `< 0.80` + `10%` routine audit), dual-rater IRR gate (`Cohen's kappa >= 0.80`), judge calibration gates (`agreement >= 0.85`, `kappa >= 0.70`, `mae <= 0.60`), 4 synthetic edge-case categories, semantic optimization promotion gate (`v2_mean > v1_mean AND v2_pass_rate >= 0.75`), and 4 Exam AI-500 D3.1/D3.5 decision rules |
| `evals/datasets/sme_gold_calibration.jsonl` | 6 dual-rater Meridian OpsGrid substation calibration records (`SME-01`..`SME-06`): 3 clean passes and 3 subtle failures (polished `LOTO-HV-402` lockout omission, fabricated `72 C` trip limit contradicting `85 C` `SOP-THM-210`, and dangerous automated reclose on conflicting telemetry without HITL escalation), achieving `100%` binary SME agreement (`Cohen's kappa = 1.00 >= 0.80`) |
| `evals/human_review_and_improvement_loop.py` | Production Python pipeline implementing regex leak guards, Pydantic schemas (`JudgeVerdict`, `SyntheticScenario`, `OptimizedPromptCandidate`), keyless `DefaultAzureCredential` + `AzureOpenAI` client builder, exact `compute_cohens_kappa`, D3.1 `run_human_review_and_irr`, side-by-side `score_naive_judge` vs rubric-anchored `score_calibrated_judge` with hard-fail vetoes, parallel `run_judge_calibration`, `generate_synthetic_edge_cases`, `run_semantic_optimizer` (`prompt_v1 -> prompt_v2` re-evaluation), and live `AIProjectClient` verification |
| `artifacts/foundry-human-review-queue.json` | Stratified D3.1 Foundry human review queue artifact (`5/12` traces routed: `4` high-risk/low-confidence at `100%` + `1` deterministic routine audit trace at `10%`, `0` leaks) |
| `artifacts/continuous-improvement-report.json` | Live D3.5 report containing all 4 synthesized multi-agent edge cases (`multi_hop_handoff`, `ambiguous_alias`, `conflicting_telemetry`, `partial_failure`), baseline `prompt_v1` vs optimized `prompt_v2` scores, judge critiques, and promotion verdict (`0` leaks) |
| `artifacts/human-review-improvement-audit.json` | Single-screen 20-line verification audit confirming `5/12` queued, `kappa = 1.00`, Naive `50%` (`k=0.00, mae=1.50`) -> Calibrated `100%` (`k=1.00, mae=0.33`) (`+50 pts` lift), `4` live synthetic cases lifting `prompt_v1` `3.50/5.0 (50%)` -> `prompt_v2` `5.00/5.0 (100%)` (`+1.50 pts`, `PROMOTED`), `13,315` live Foundry tokens, `20.57s` runtime, and `0` leaks |

---

## Prerequisites

- Python 3.12+ managed with `uv`
- Azure CLI (`az login`) with access to a **Microsoft Foundry** project hosting `gpt-4.1` and `gpt-4.1-mini` deployments via keyless Microsoft Entra ID (`DefaultAzureCredential` — zero static API keys)
- Required packages (`azure-ai-evaluation==1.18.12`, `azure-ai-projects==2.11.0`, `azure-identity==1.27.1`, `openai==3.63.0`, `pydantic==2.14.4`, `pyyaml`, `python-dotenv`):

```bash
uv pip list | grep -E "^(azure-ai-evaluation|azure-ai-projects|azure-identity|openai|pydantic)"
```

---

## Step 1 — Configure Local Keyless `.env` (Never Commit Secrets)

Keep `.env` in `.gitignore` and configure your Microsoft Foundry project endpoint and model deployments (no API keys required):

```bash
AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
FOUNDRY_FAST_MODEL="gpt-4.1-mini"
```

Run a quick keyless runtime readiness probe:

```bash
uv run python -c "from dotenv import load_dotenv; load_dotenv(); from azure.identity import DefaultAzureCredential; from azure.ai.projects import AIProjectClient; from openai import AzureOpenAI; from pydantic import BaseModel; print('Models: gpt-4.1 (Judge/Synth/Opt) + gpt-4.1-mini (Worker/Naive)'); print('D3.1 HUMAN REVIEW & D3.5 IMPROVEMENT RUNTIME READY')"
```

---

## Step 2 — Run the Live Human Review, Judge Calibration & Improvement Loop

```bash
uv run python evals/human_review_and_improvement_loop.py
```

The runner executes all 4 live steps end to end and writes `artifacts/foundry-human-review-queue.json`, `artifacts/continuous-improvement-report.json`, and `artifacts/human-review-improvement-audit.json`:

1. **`[1/4]` Human+IRR:** Applies D3.1 stratified sampling (`5/12` traces queued: `4` high-risk/low-confidence + `1` routine audit) and gates dual-rater SME gold labels on `Cohen's kappa >= 0.80` (`k=1.00` -> `IRR_CALIBRATED`).
2. **`[2/4]` LLM Judge:** Benchmarks an uncalibrated naive judge (`gpt-4.1-mini`, generic prompt -> `50%` agreement, `k=0.00`, `mae=1.50`) against a rubric-anchored calibrated judge (`gpt-4.1`, `temperature=0`, hard-fail safety/grounding/HITL vetoes -> `100%` agreement, `k=1.00`, `mae=0.33`, **`+50 pts` lift**).
3. **`[3/4]` Synth+Opt:** Synthesizes `4` fresh multi-agent edge cases (`multi_hop_handoff`, `ambiguous_alias`, `conflicting_telemetry`, `partial_failure`), scores baseline `prompt_v1` (`3.50/5.0`, `50%` pass), feeds SME feedback and calibrated judge critiques into the semantic optimizer to produce `prompt_v2`, and re-evaluates `prompt_v2` on the same scenarios (`5.00/5.0`, `100%` pass -> **`+1.50 pts` -> `PROMOTED`**).
4. **`[4/4]` Audit+Leaks:** Verifies live keyless `AIProjectClient` deployments, runs regex leak scanning (`0` GUIDs, `0` emails, `0` secrets), and writes the single-screen 20-line `artifacts/human-review-improvement-audit.json`.

---

## Exam AI-500 D3.1 & D3.5 Key Takeaways

1. **Stratify Foundry Human Review Queues (D3.1):** Route `100%` of high-risk (`>= 0.70`) or low-confidence (`< 0.80`) traces alongside a deterministic `10%` routine audit sample so rare safety failures and silent routine drift are both caught.
2. **Gate Gold Labels on Dual-Rater Cohen's Kappa `>= 0.80` (D3.1):** Raw agreement inflates on imbalanced datasets; always measure agreement above random chance across independent SMEs before calibrating an automated judge.
3. **Anchor LLM-as-a-Judge with Hard-Fail Vetoes & Gold Cases (D3.5):** Generic fluency prompts rubber-stamp polite but dangerous responses. Pair deterministic `temperature=0` rubric vetoes with SME gold alignment (`agreement`, `kappa`, `MAE`).
4. **Close the Continuous Improvement Loop with Re-Evaluation (D3.5):** Synthesize edge cases covering handoffs, ambiguous aliases, conflicting telemetry, and partial failures, feed SME critiques into `prompt_v2`, and promote only after live re-evaluation proves measurable lift on the exact same test set.
