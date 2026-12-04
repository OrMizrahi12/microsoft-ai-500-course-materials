# Lesson 2.5: Single-Agent & Cross-Agent Context Management

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 2 Finale)  
**Exam Objective:** **D2.4** — Design and implement context management in single agents and between agents (accumulation, selective retrieval, injection, and compaction)

## Overview

This lesson completes Section 2 of the Meridian OpsGrid reference architecture by wrapping multi-agent workflows in deterministic token budgets, an immutable pinned Entity Ledger, noise-filtered selective retrieval, live Microsoft Foundry v2 loss-controlled compaction, and allow-listed cross-agent handoff envelopes.

## Deliverables

- `architecture/context-management-spec.yaml` — Declarative single-agent and cross-agent context contract:
  - `token_budget`: `4,000`-token hard ceiling, `70%` (`2,800`-token) soft compaction watermark, `1,600`-token post-compaction target, `600`-token system/ledger reserve, and `4`-turn recent sliding window.
  - `entity_ledger_schema`: `never_evict_pinned_entities` policy across 7 immutable incident fields (`incident_id`, `substation_id`, `breaker_id`, `thermal_peak_c`, `rollback_target`, `regulatory_constraint`, `active_safety_block`).
  - `selective_retrieval`: hybrid lexical + provenance + recency retrieval (`top_k_turns: 3`, `max_retrieved_tokens: 700`) excluding `heartbeat_dump`, `raw_scada_blob`, and `chatter`.
  - `compaction_middleware`: `gpt-4.1-mini` structured compaction with `gpt-4.1` specialist verification preserving 100% of pinned entities, active safety constraints, and tool provenance IDs.
  - `cross_agent_handoff_matrix`: explicit share-vs-isolate allow-lists for `coordinator_to_diagnostics` (`1,200`-token ceiling) and `coordinator_to_compliance_auditor` (`900`-token ceiling).
- `src/opsgrid/context/__init__.py` — Context middleware package marker.
- `src/opsgrid/context/budget_compactor.py` — End-to-end runnable module implementing `EntityLedger`, `ContextBudgetManager`, `ContextCompactor`, `CrossAgentContextFilter`, and live Microsoft Foundry v2 execution (`DefaultAzureCredential` + `AIProjectClient.get_openai_client()`).
- `artifacts/handoff-envelopes-preview.json` — Verified side-by-side `diagnostics_envelope` (`271/1200` tokens, 4 blocked fields, 0 leaks) and `compliance_envelope` (`108/900` tokens, 4 blocked fields, 0 leaks).
- `artifacts/context-compaction-audit.json` — 25-line single-screen audit report confirming `-81.7%` token reduction (`5,687 -> 1,043` tokens), `100.0%` entity & provenance recall, `96`-token selective retrieval (`T6, T3, T1`), and `0` cross-agent leaks.

## Running Locally

Ensure you have signed into Azure (`az login`) with access to your Microsoft Foundry project (`AZURE_AI_PROJECT_ENDPOINT` configured in `.env`, never committed to Git), then run from the Meridian OpsGrid project root:

```bash
uv run python src/opsgrid/context/budget_compactor.py
```

## Key Terms

- **Entity Ledger:** Immutable pinned facts that are never evicted by sliding windows or compaction passes.
- **Selective Retrieval:** Noise-filtered, budget-capped retrieval of high-signal archived turns by lexical overlap, provenance boost, and recency.
- **Context Compaction:** Loss-controlled structured summarization verified deterministically for 100% pinned entity and provenance recall.
- **Context Isolation:** Explicit allow-listed cross-agent handoff envelopes preventing private state or raw telemetry bleed between specialists.
