# Lesson 6.3: Diagnosing Context Window Failures — Sliding-Window Amnesia, Summary Drift, Vector-Only Recall & Entity Continuity

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 6 / Exam Domain 3: Evaluate, Optimize, and Monitor Multi-Agent Solutions)  
**Exam Objective:**
- **D3.4:** Diagnose context window issues (sliding-window amnesia, summary drift, vector-only recall, entity continuity issues)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/context-diagnostics-spec.yaml` | Declarative 46-line Exam AI-500 D3.4 diagnostic contract pinning keyless Microsoft Foundry (`gpt-4.1`, `gpt-4.1-mini`, `text-embedding-3-large`), all 4 failure modes (`mode_1_sliding_window_amnesia`, `mode_2_summary_drift`, `mode_3_vector_only_recall_blindness`, `mode_4_entity_continuity_breakdown`) with symptom signatures, root causes, deterministic architectural fixes, success gates, audit line cap (`max_audit_lines: 22`), privacy leak guard, and 4 Exam AI-500 D3.4 decision rules |
| `src/opsgrid/diagnostics/__init__.py` | Package exports for the Meridian OpsGrid context window diagnostics lab |
| `src/opsgrid/diagnostics/context_window_lab.py` | Production 4-mode context diagnostics lab reproducing, diagnosing, fixing, and verifying all 4 Exam AI-500 D3.4 failure modes concurrently (`ThreadPoolExecutor`) against live keyless Microsoft Foundry models, with strict Pydantic fix contracts (`PinnedWorkingMemory`, `AnchoredHandoffState`, `EntityRegistry`, `HandoffEnvelope`), Hybrid BM25 + exact-ID filter + negation boost + RRF fusion, live `AIProjectClient` deployment verification, and regex zero-leak audit guard |
| `artifacts/context-diagnostics-audit.json` | Single-screen 17-line verification artifact recording all 4 before/after recoveries (`0/2 -> 2/2`, `1/4 -> 4/4`, `DOC-DECOY-1 -> DOC-TARGET`, `0/3 -> 3/3`), `4/4 (100%)` recovery, `2,247` live Foundry tokens, `0` leaks, and `6.97s` runtime |

---

## Prerequisites

- Python 3.12+ managed with `uv`
- Azure CLI (`az login`) with access to a **Microsoft Foundry** project hosting `gpt-4.1`, `gpt-4.1-mini`, and `text-embedding-3-large` via keyless Microsoft Entra ID (`DefaultAzureCredential` — zero static API keys)
- Verify core installed packages (`azure-ai-projects`, `azure-identity`, `openai`, `pydantic`, `pyyaml`, `python-dotenv`):

```bash
uv pip list | grep -iE "^(openai|azure-identity|azure-ai-projects|pydantic|pyyaml)"
```

---

## Step 1 — Configure Local Keyless `.env` (Never Commit Secrets)

Keep `.env` in `.gitignore` and configure your Microsoft Foundry project endpoint and deployments (no API keys required):

```bash
AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
FOUNDRY_MINI_MODEL="gpt-4.1-mini"
FOUNDRY_EMBEDDING_MODEL="text-embedding-3-large"
```

Verify keyless runtime readiness:

```bash
uv run python -c "from dotenv import load_dotenv; load_dotenv(); from azure.identity import DefaultAzureCredential; from azure.ai.projects import AIProjectClient; from openai import AzureOpenAI; import yaml; from pydantic import BaseModel; print('Models: gpt-4.1 + gpt-4.1-mini + text-embedding-3-large'); print('D3.4 CONTEXT WINDOW DIAGNOSTICS RUNTIME READY')"
```

---

## Step 2 — Run the Live Four-Mode Context Window Diagnostics Lab

```bash
uv run python src/opsgrid/diagnostics/context_window_lab.py
```

The runner executes all 4 live Reproduce -> Diagnose -> Fix -> Verify modes concurrently against Microsoft Foundry and writes `artifacts/context-diagnostics-audit.json`:

1. **`[1/4]` Sliding-Window Amnesia (`gpt-4.1`):** 12-turn incident session where Turn 1 sets lockout tag `LOTO-HV-402` and `max_outage_min=10`. Naive FIFO `last_4` window evicts Turn 1 (`0/2 BROKEN`); prepending immutable `PinnedWorkingMemory` (`evictable=False`) recovers **`2/2 (100%)`**.
2. **`[2/4]` Summary Drift (`gpt-4.1-mini`):** 3 sequential prose re-summarization hops erode exact operational invariants (`4.18 bar`, `BRK-E04-12`, `TIE-E04-03`, `LOTO-HV-402`) to `1/4 (DRIFT)`; carrying structured invariants and an immutable SCADA `source_pointer` inside `AnchoredHandoffState` recovers **`4/4 (0 drift)`**.
3. **`[3/4]` Vector-Only Recall Blindness (`text-embedding-3-large`):** Pure dense cosine similarity promotes high-overlap positive decoy `DOC-DECOY-1` (`BRK-E04-19` / `TIE-E04-02`) to `#1 (BLIND)`; combining an exact breaker ID metadata filter (`BRK-E04-12`), lexical BM25, safety negation boost (`DO NOT`), and Reciprocal Rank Fusion (RRF) elevates `DOC-TARGET` to **`#1`**.
4. **`[4/4]` Entity Continuity Breakdown (`gpt-4.1`):** Raw alias handoff (`"unit 4's tripped breaker via the alternate tie"`) across three Unit-4 substations returns `0/3 (BROKEN)`; shipping a canonical shared `EntityRegistry` inside a typed `HandoffEnvelope` (`SUB-EAST-04`, `BRK-E04-12`, `TIE-E04-03`) recovers **`3/3 (100%)`**.

---

## Exam AI-500 D3.4 Four-Mode Diagnostic Matrix

| Failure Mode | Production Trace Symptom | Root Cause | Deterministic Fix |
|---|---|---|---|
| **1. Sliding-Window Amnesia** | Agent follows recent telemetry but drops shift-start safety rules (`LOTO-HV-402`, outage cap) | Fixed FIFO rolling window silently evicts oldest turns | **Pinned Working-Memory Slot** (`evictable=False`) prepended outside FIFO |
| **2. Summary Drift** | Decimal readings (`4.18 bar`) and equipment codes disappear after multi-hop handoffs | Iterative free-text paraphrasing compounds lossy compression | **Anchored Structured State** (typed JSON invariants + immutable `source_pointer`) |
| **3. Vector-Only Recall Blindness** | High-overlap decoy ranks `#1` over exact equipment ID or `DO NOT` safety rule | Dense embeddings blur neighboring IDs and weaken negations | **Hybrid BM25 + Exact-ID Metadata Filter + Negation Boost + RRF Fusion** |
| **4. Entity Continuity Breakdown** | Downstream specialist targets the wrong asset or flags `AMBIGUOUS` on pronouns/aliases | Unresolved aliases (`unit 4`, `tripped breaker`) cross agent boundaries without IDs | **Canonical Shared `EntityRegistry`** inside every typed `HandoffEnvelope` |
