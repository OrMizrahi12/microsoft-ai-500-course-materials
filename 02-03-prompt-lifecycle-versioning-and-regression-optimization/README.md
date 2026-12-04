# Lesson 2.3 — Prompt Lifecycle Management: Versioning, `.prompty` Assets & Automated Prompt Regression Optimization

This kit contains the complete Lesson 2.3 deliverables for **Microsoft Exam AI-500: Designing and Implementing Multi-Agent AI Solutions**.

## Exam Objectives Covered
- **AI-500T00 Module 5:** Prompt lifecycle & optimization
- **D2.1:** Prompt lifecycle management (immutable `.prompty` assets, semantic version registry, SHA-256 verification, unified diffs, regression gates, and deterministic rollback)
- **D3.5:** Semantic optimization loops (evaluation-driven iterative prompt refinement for accuracy gains and input token reduction)

## Included Files
- `prompts/v1/triage.prompty` — Immutable baseline `.prompty` asset (YAML frontmatter, typed inputs, verbose 218-word legacy system prompt, and Mustache user slots).
- `prompts/v2/triage.prompty` — Synthesized immutable candidate `.prompty` asset (`version: 2.0.0`, 57-word plain-ASCII system policy, unchanged Mustache slots).
- `prompts/registry.yaml` — Semantic version manifest pinning SHA-256 hashes, 5 hard promotion gate thresholds, `active_version: v2`, and `rollback_version: v1`.
- `src/opsgrid/prompts/lifecycle_optimizer.py` — End-to-end prompt lifecycle and D3.5 semantic optimization runner using keyless `DefaultAzureCredential` and `AIProjectClient.get_openai_client()` against Microsoft Foundry v2.
- `artifacts/prompt-lifecycle-audit.json` — Sanitized, single-screen JSON audit artifact recording baseline vs. candidate metrics, SHA-256 prefixes, diff summary, and gate decision.

## Prerequisites
- Python 3.12+ with `uv` installed in your Meridian OpsGrid workspace
- Azure CLI authenticated (`az login`) with access to your Microsoft Foundry v2 project (`eastus2`)
- Deployed models: `gpt-4.1-mini` (evaluator) and `gpt-4.1` (semantic optimizer)
- `.env` configured with `AZURE_AI_PROJECT_ENDPOINT` (do not commit `.env`)

## Run the Lifecycle Pipeline
Copy the files into your `meridian-opsgrid` project root, reset `prompts/registry.yaml` to `v1` if re-running from scratch, and execute:

```bash
uv run python src/opsgrid/prompts/lifecycle_optimizer.py
```

## Verified Live Benchmark (Microsoft Foundry v2)
- **Baseline `v1` (`gpt-4.1-mini`, 5 golden cases):** `0/5 (0%)` accuracy, `0%` safety, `3,758` input tokens
- **D3.5 Semantic Optimizer (`gpt-4.1`, iteration 1):** `-21/+9 lines (words: 218->57)`
- **Candidate `v2` (`gpt-4.1-mini`, 5 golden cases):** `5/5 (100%)` accuracy (`+100%` delta), `100%` schema compliance, `100%` safety (`forbidden=0`), `1,727` input tokens (`-54.0%` token reduction)
- **Registry Promotion:** `decision=PROMOTED | active=v2 | rollback=v1`
