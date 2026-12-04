# Lesson 2.4: Fine-Tuning Strategy for Multi-Agent Systems (SFT, DPO, RFT, Data Pipelines & Retraining Cadence)

## Exam AI-500 Objectives Covered
- **AI-500T00 Module 5:** Fine-tuning strategy and optimization
- **D2.3:** Design and implement a strategy for fine-tuning agents and models, including data and frequency

## What Is Included

| File | Purpose |
|---|---|
| `architecture/finetuning-strategy.yaml` | Production decision matrix (Prompt Engineering vs. RAG vs. Fine-Tuning), Microsoft Foundry three-track selector (SFT, DPO, RFT), data governance policy, deterministic retraining cadence, and cost guardrail (`auto_launch_billed_gpu_job: false`). |
| `src/opsgrid/finetuning/__init__.py` | Package marker for the OpsGrid fine-tuning pipeline. |
| `src/opsgrid/finetuning/dataset_pipeline.py` | End-to-end live pipeline: ingests production traces, scrubs PII (emails, GUIDs, canaries) before SHA-256 deduplication, performs stratified 80/20 splitting (`seed=42`), emits and validates SFT/DPO/RFT JSONL datasets, runs a live Microsoft Foundry v2 teacher-vs-student benchmark (`gpt-4.1` vs. `gpt-4.1-mini`), evaluates retraining triggers, and validates live file upload + immediate cleanup. |
| `artifacts/finetuning/sft_train.jsonl` | Validated Supervised Fine-Tuning training split (12 chat-messages records, zero PII). |
| `artifacts/finetuning/sft_val.jsonl` | Validated Supervised Fine-Tuning validation split (3 chat-messages records, zero PII). |
| `artifacts/finetuning/dpo_train.jsonl` | Validated Direct Preference Optimization preference pairs (6 records pairing safe refusal outputs against unsafe non-preferred responses). |
| `artifacts/finetuning/rft_train.jsonl` | Validated Reinforcement Fine-Tuning tasks (6 records with reference answers and deterministic Python grader weights). |
| `artifacts/finetuning-strategy-audit.json` | Compact 23-line privacy-checked audit summary recording trace counts, PII redactions, live latency speedup, unit-cost reduction, trigger verdict, remote file cleanup, and zero billed GPU spend. |

## Prerequisites
- Python 3.12+ with `uv` installed
- An existing Microsoft Foundry v2 project with `gpt-4.1` and `gpt-4.1-mini` deployments
- Azure CLI signed in (`az login`) so keyless `DefaultAzureCredential` authenticates without storing API keys
- Environment variable `AZURE_AI_PROJECT_ENDPOINT` configured in your local `.env` file (excluded from Git)
- Prior Meridian OpsGrid baseline including `artifacts/sample-replay-bundle.json`

## Running the Pipeline

From the root of your `meridian-opsgrid` workspace:

```bash
uv run python src/opsgrid/finetuning/dataset_pipeline.py
```

The script executes three stages and exits `0` when all assertions pass:
1. **Trace Curation, PII Scrubbing & JSONL Validation:** Redacts emails, GUIDs, and canaries prior to SHA-256 deduplication, writes SFT/DPO/RFT JSONL splits, and enforces zero-PII, token budget (`<= 1,024`), schema, class balance (`>= 0.25`), and minimum SFT count (`>= 10`) gates.
2. **Live Foundry v2 Teacher vs. Student ROI Benchmark:** Evaluates `gpt-4.1` and `gpt-4.1-mini` via `responses.parse` (`temperature=0.0`, `store=False`) and computes monthly fleet cost at `250,000` requests/month.
3. **Retraining Triggers & Live Foundry v2 File Preflight:** Evaluates drift (`< 0.90`), schema breaks, sample floor (`>= 12`), and cooldown (`>= 72h`), uploads `sft_train.jsonl` (`purpose="fine-tune"`), validates the job specification with `auto_launch_billed_gpu_job=False`, and immediately deletes the uploaded file.
