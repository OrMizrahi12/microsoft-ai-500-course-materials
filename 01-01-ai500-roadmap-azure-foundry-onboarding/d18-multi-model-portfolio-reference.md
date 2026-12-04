# Objective D1.8: Multi-Model Portfolio Reference (Meridian OpsGrid AI)

Exam Objective **D1.8** tests your ability to **match task demands to model family capacities**. Routing every agent turn to one giant frontier model inflates both latency and token spend. Instead, Meridian OpsGrid AI separates work across four specialized model tiers deployed in Microsoft Foundry (`meridian-opsgrid-proj`, `eastus2`).

## 4-Tier Multi-Model Architecture

| Tier | Agent Role | Deployed Model (`Global Standard`) | Context / Capacity Strength | Why This Model Family Fits |
|---|---|---|---|---|
| **Tier 1** | Coordinator & Synthesis | `gpt-4.1` | `1M`-token context, strong multimodal & tool calling | Coordinates multi-agent plans, merges long tool outputs, and synthesizes incident summaries cleanly |
| **Tier 2** | Fast Triage & Routing | `gpt-4.1-mini` | Low latency, high throughput, low token cost | Handles high-volume alert classification, intent routing, and lightweight subagent calls without burning budget |
| **Tier 3** | Multi-Step Planning & Verification | `gpt-5.4-mini` | Structured reasoning & reflection | Excels at complex root-cause diagnosis, multi-step hypothesis verification, and self-critique loops |
| **Tier 4** | Semantic Memory & RAG | `text-embedding-3-large` | High-precision dense vectors (`3072` dimensions) | Powers Cosmos DB DiskANN vector search and Foundry IQ hybrid retrieval with minimal inference overhead |

## Foundry Model Leaderboard Metrics

Use the Microsoft Foundry **Model leaderboard** inside **Catalog** to ground model selection in four measurable dimensions rather than guesswork:

1. **Quality index** — Reasoning, coding, and instruction-following accuracy.
2. **Safety** — Built-in robustness and policy alignment scores.
3. **Throughput (tokens/sec)** — Critical for low-latency interactive agents and streaming triage.
4. **Benchmark cost** — Dollar cost per million input/output tokens across high-volume workflows.

## Extra Architectural Options in Microsoft Foundry

- **`model-router` (Featured Catalog):** Dynamic routing plane that inspects prompt complexity at runtime and routes simple queries to faster, lower-cost models while escalating hard prompts to higher-capacity models.
- **Deployment Modes (`Default settings` vs. `Custom settings`):**
  - Use **Default settings** for fast `Global Standard` pay-as-you-go provisioning during development and lab builds.
  - Use **Custom settings** in production when you need Provisioned Throughput Units (`PTUs`), explicit SKU/quota ceilings, spillover routing, or custom content safety guardrails.
