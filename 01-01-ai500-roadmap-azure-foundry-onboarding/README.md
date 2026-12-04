# Lesson 1.1: Exam AI-500 Blueprint, Certification Path & Clean Azure / Microsoft Foundry Workspace

Welcome to Lesson 1.1 of **Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions**.

In this lesson, you map the official Microsoft Exam AI-500 blueprint and build the clean, cost-guarded Azure and Microsoft Foundry foundation for **Meridian OpsGrid AI**—our enterprise multi-agent incident-command platform.

## What You Built in This Lesson

1. **Mapped the Exam AI-500 Certification Path:** Prerequisite `Exam AI-103` (Azure AI Apps and Agents Developer Associate) -> `Exam AI-500` (Designing and Implementing Multi-Agent AI Solutions, passing score `700`) -> `Microsoft Certified: Multi-Agent AI Solutions Expert`.
2. **Created an Isolated Resource Group:** `rg-meridian-ai500` in `(US) East US 2` (`eastus2`) so access control, cost tracking, and clean teardown stay scoped to one solution.
3. **Configured a Cost Management Budget Guardrail:** `meridian-ai500-budget` (`$75.00/month`) scoped to `rg-meridian-ai500` with three early alert thresholds:
   - Actual cost at **50%** (`$37.50`)
   - Actual cost at **80%** (`$60.00`)
   - Forecasted cost at **100%** (`$75.00`)
4. **Provisioned Microsoft Foundry & Default Project:**
   - Foundry resource: `aif-meridian-ai500` (`eastus2`)
   - Default project: `meridian-opsgrid-proj`
   - Automatic observability companion: Application Insights + Log Analytics workspace (wired for distributed OpenTelemetry tracing)
   - Default Zero Trust posture: System-assigned Managed Identity enabled and Microsoft Entra ID RBAC (`Foundry User` role for agent creation)
5. **Deployed and Smoke-Tested a 4-Tier Multi-Model Portfolio (Objective D1.8):**
   - `gpt-4.1` — Coordinator & Synthesis (`1M` context, multimodal tool orchestration)
   - `gpt-4.1-mini` — Fast Triage & Routing (low latency, high throughput, low token cost)
   - `gpt-5.4-mini` — Multi-Step Planning & Verification (reasoning capacity for root-cause diagnosis)
   - `text-embedding-3-large` — Semantic Memory & RAG (dense vectors for Cosmos DB DiskANN & Foundry IQ)

## Included Reference Materials

- [exam-ai500-blueprint-cheat-sheet.md](exam-ai500-blueprint-cheat-sheet.md) — Certification path, passing score, 4 domain weights, and official technology stack.
- [d18-multi-model-portfolio-reference.md](d18-multi-model-portfolio-reference.md) — Objective D1.8 decision matrix comparing all four deployed model families plus `model-router`.
- [azure-workspace-budget-checklist.md](azure-workspace-budget-checklist.md) — End-to-end Azure Portal verification checklist and clean teardown steps.

## Playground Smoke-Test Prompt (`gpt-4.1`)

Use this exact prompt inside the Microsoft Foundry Playground (`meridian-opsgrid-proj` -> `Models` -> `gpt-4.1` -> `Open in playground`) to test live inference and evaluate architectural judgment:

```text
Map these four Meridian OpsGrid AI agent roles to their ideal model families in four concise bullets: 1) Coordinator & Synthesis, 2) Fast Triage Router, 3) Multi-Step Root-Cause Planner, 4) Semantic Memory Indexer.
```

### Architectural Review Tip

Compare what the generalist chat model suggests against Exam AI-500 best practices:
- **Coordinator & Fast Triage:** Flagship multimodal LLM (`gpt-4.1`) for orchestration and a compact fast mini model (`gpt-4.1-mini`) for high-volume triage.
- **Root-Cause Planner:** Prefer a dedicated reasoning model (`gpt-5.4-mini`) rather than a generic reinforcement learning model.
- **Semantic Memory Indexer:** Pair hybrid RAG retrieval explicitly with a high-precision dense embedding model (`text-embedding-3-large`).
