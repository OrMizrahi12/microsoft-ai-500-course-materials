# Lesson 6.1: Multi-Agent Evaluation Frameworks in Microsoft Foundry — Memory, Knowledge, Tools & Prompts

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 6 / Exam Domain 3: Evaluate, Optimize, and Monitor Multi-Agent Solutions)  
**Exam Objectives:**
- **AI-500T00 Module 14:** Evaluation frameworks with Microsoft Foundry
- **D3.2:** Design and implement evaluations for memory, knowledge, tools, and prompts

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/multi-agent-eval-spec.yaml` | Declarative 52-line Exam AI-500 D3.2 evaluation contract pinning `azure-ai-evaluation==1.18.12`, `azure-ai-projects==2.11.0`, keyless `DefaultAzureCredential` (`gpt-4.1` judge), independent thresholds across all 4 layers (Prompts `>= 4.0`, Knowledge/RAG Groundedness & Retrieval `>= 4.0`, Tools `>= 4.0`, Memory retention `>= 0.90` & `0` cross-tenant leaks), comparative A/B release gate policy (`BLOCKED` vs `PASSED`), and 4 Exam AI-500 D3.2 decision rules |
| `evals/datasets/opsgrid_baseline_v1.jsonl` | 4 Meridian OpsGrid substation scenarios (`CASE-01`..`CASE-04`) representing an unhardened multi-agent candidate with realistic multi-layer failures (skipped `LOTO-HV-402` lockouts, irrelevant HVAC/billing/parking chunks, fabricated telemetry, invalid tool enum `oil_color`, negative `crew_size: -2`, dropped episodic constraints, and 3 cross-tenant memory leaks across East/West) |
| `evals/datasets/opsgrid_hardened_v2.jsonl` | Paired 4-case hardened candidate dataset with identical queries and `tool_definitions`, grounded `SOP-SF6-402` / `SOP-SF6-409` responses, schema-valid multi-tool calls, 100% episodic/semantic fact recall, and `0` cross-tenant leaks |
| `evals/run_multi_agent_eval.py` | Production Python evaluation runner implementing regex leak guards (`scan_text_for_leaks`, `save_checked_json`), `LayerSummary` Pydantic model, custom deterministic `MemoryRetentionEvaluator`, keyless `build_model_config` (`AzureOpenAIModelConfiguration`), `silence_sdk_noise` (suppressing verbose portal URLs in shared terminals), `sum_judge_tokens`, `run_layer_evaluation` wiring all 5 evaluators into `evaluate()`, live `AIProjectClient` deployment verification, and the 4-stage comparative release gate |
| `artifacts/foundry-eval-scorecard.json` | Sanitized Foundry-compatible comparative A/B delta scorecard (`baseline_v1` `BLOCKED` vs `hardened_v2` `PASSED`, exact layer deltas, `84,598` live `gpt-4.1` judge tokens, `0` leaks) |
| `artifacts/multi-agent-eval-audit.json` | Single-screen 20-line verification artifact proving all 4 D3.2 layers (`Prompts 1.50->5.00`, `Groundedness 1.00->5.00`, `Retrieval 1.00->5.00`, `Tools 1.75->4.25`, `Memory 0.08->1.00`, `Leaks 3->0`, `25.21s` runtime, `0` leaks) |

---

## Prerequisites

- Python 3.12+ managed with `uv`
- Azure CLI (`az login`) with access to a **Microsoft Foundry** project hosting a `gpt-4.1` deployment via keyless Microsoft Entra ID (`DefaultAzureCredential` — zero static API keys)
- Install the Azure AI Evaluation SDK into your project environment:

```bash
uv add azure-ai-evaluation
```

Verify the core packages (`azure-ai-evaluation==1.18.12`, `azure-ai-projects==2.11.0`, `azure-identity==1.27.1`, `openai==3.63.0`, `pydantic`, `pyyaml`, `python-dotenv`):

```bash
uv pip list | grep -E "^(azure-ai-evaluation|azure-ai-projects|azure-identity|openai)"
```

---

## Step 1 — Configure Local Keyless `.env` (Never Commit Secrets)

Keep `.env` in `.gitignore` and configure your Microsoft Foundry project endpoint and judge deployment (no API keys required):

```bash
AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
```

Run a quick keyless runtime readiness probe:

```bash
uv run python -c "import warnings; warnings.simplefilter('ignore'); from azure.identity import DefaultAzureCredential; from azure.ai.projects import AIProjectClient; from azure.ai.evaluation import evaluate, AzureOpenAIModelConfiguration, IntentResolutionEvaluator, GroundednessEvaluator, RetrievalEvaluator, ToolCallAccuracyEvaluator; print('Evaluators: Intent + Groundedness + Retrieval + ToolCallAccuracy'); print('D3.2 MULTI-AGENT EVALUATION RUNTIME READY')"
```

---

## Step 2 — Run the Live Four-Layer Comparative Evaluation Suite

```bash
uv run python evals/run_multi_agent_eval.py
```

The runner executes all 4 live proof stages end to end and writes `artifacts/foundry-eval-scorecard.json` and `artifacts/multi-agent-eval-audit.json`:

1. **`[1/4]` Baseline v1:** Evaluates `opsgrid_baseline_v1.jsonl` across all 5 evaluators — `Prompts=1.50`, `Groundedness=1.00`, `Retrieval=1.00`, `Tools=1.75`, `Memory=0.08`, `Leaks=3` -> **`RELEASE_GATE = BLOCKED (Prompts,RAG,Tools,Memory)`**.
2. **`[2/4]` Hardened v2:** Evaluates `opsgrid_hardened_v2.jsonl` across the identical rubric — `Prompts=5.00`, `Groundedness=5.00`, `Retrieval=5.00`, `Tools=4.25`, `Memory=1.00`, `Leaks=0` -> **`RELEASE_GATE = PASSED (4/4 layers clear)`**.
3. **`[3/4]` Scorecard:** Verifies live keyless `AIProjectClient` deployments on Microsoft Foundry, computes per-layer deltas (`Prompts +3.50`, `Groundedness +4.00`, `Retrieval +4.00`, `Tools +2.50`, `Memory +0.92`, `Leaks -3`), and saves `artifacts/foundry-eval-scorecard.json`.
4. **`[4/4]` Audit+Leaks:** Enforces zero-leak regex scanning (`0` GUIDs, `0` subscription IDs, `0` emails, `0` secrets) and writes single-screen 20-line `artifacts/multi-agent-eval-audit.json`.

---

## Exam AI-500 D3.2 Key Takeaways

1. **Gate All Four Layers Independently:** Evaluate **Prompts**, **Knowledge (RAG)**, **Tools**, and **Memory** separately so a single blended average never hides broken tool schemas or cross-tenant memory leaks.
2. **Pair Groundedness with Retrieval:** Always run `GroundednessEvaluator` alongside `RetrievalEvaluator` so fluent LLM answers generated from parametric memory on irrelevant search chunks fail immediately.
3. **Pass Full `tool_definitions` into Tool Accuracy:** Supply complete JSON tool schemas (`enum`, types, parameter bounds) to `ToolCallAccuracyEvaluator` so invalid enum names and out-of-bounds arguments are caught automatically.
4. **Enforce Deterministic Memory Recall & Zero Cross-Tenant Leaks:** Combine LLM judges with a custom `MemoryRetentionEvaluator` requiring `>= 0.90` episodic/semantic fact retention AND `0` forbidden cross-tenant tokens before any release promotes to production.
