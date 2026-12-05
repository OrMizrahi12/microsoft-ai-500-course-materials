# Lesson 5.2: Dynamic Task Decomposition, Reliable Handoffs & Controlled Concurrent Spawning/Batching

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 5 / Domain 2 Part D)  
**Exam Objectives:**
- **AI-500T00 Modules 2 & 3:** Multi-Agent Orchestration & Scaling Controls
- **D2.15:** Scaling and control of multi-agent spawning, batching, and concurrent execution

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/decomposition-scaling-spec.yaml` | Declarative 61-line D2.15 policy comparing deterministic prompt chaining against dynamic adaptive decomposition, setting strict granularity bounds (`min_subtasks: 2`, `max_subtasks: 6`), defining the 7-field Pydantic v2 `HandoffEnvelope` (`extra="forbid"`) with SHA-256 `context_digest` verification and idempotent replay (`REPLAY_IDEMPOTENT`), specifying concurrency caps (`max_subagents: 6`, `semaphore_concurrency: 3`, `batch_size: 3`, `asyncio.gather(*batch, return_exceptions=True)` barriers), and documenting 4 Exam AI-500 D2.15 decision rules |
| `src/opsgrid/orchestration/__init__.py` | Package initializer exporting the adaptive decomposition runner, contracts, broker, and bounded spawner |
| `src/opsgrid/orchestration/adaptive_decomposer.py` | Production 821-line runner built on Microsoft Agent Framework (`FoundryChatClient`, `ChatMiddleware`) and Pydantic v2 implementing `ScalingTokenMiddleware`, `SubtaskSpec`, `HandoffEnvelope` + `verify_digest` (`hmac.compare_digest`), `GranularityGuard` (`UNDER_DECOMPOSED_REJECTED` / `OVER_FRAGMENTED_REJECTED`), `AdaptiveIncidentDecomposer`, `IdempotentHandoffBroker` (async-locked ledger + isolated transient retry), `BoundedSubagentSpawner` (`asyncio.Semaphore(3)` + fixed batch barriers + peak in-flight tracking), and deterministic sorted `gpt-4.1` barrier fan-in |
| `artifacts/decomposition-scaling-audit.json` | Reference 21-line verification artifact proving all 4 stages live (`19.1s` suite runtime, `2,310` live tokens across `8` calls): `6` bounded subtasks `[2..6]` accepted, `14`-subtask over-fragmented probe and `1`-subtask monolithic probe rejected, `6/6` SHA-256 digests verified, duplicate replay returning `REPLAY_IDEMPOTENT` (`0` duplicate runs), `ST-04` transient fault recovered `1/1` (`5/5` siblings unaffected), `2` batches of `3` under `Semaphore(3)` with `peak 3/3 in-flight`, `0` HTTP 429 bursts, `63.8%` wall-time speedup (`6.24s` concurrent vs `17.25s` serial sum), and `0` secret leaks |

---

## Prerequisites

- Python 3.12+ managed with `uv` and GA Microsoft Agent Framework + Pydantic v2 packages installed:
  - `agent-framework-core==1.26.0`
  - `agent-framework-foundry==1.16.2`
  - `agent-framework-orchestrations==1.4.2`
  - `azure-identity==1.27.1`
  - `pydantic==2.14.4`
- A Microsoft Foundry project accessible via keyless Microsoft Entra ID (`DefaultAzureCredential` with `Cognitive Services OpenAI User` / `Azure AI User` permissions) hosting `gpt-4.1` (adaptive planner & barrier fan-in) and `gpt-4.1-mini` (specialist subagents).
- Authenticated Azure CLI session (`az login`).

---

## Step 1 — Verify Your SDK & Runtime Baseline

Confirm your installed packages:

```bash
uv pip list | grep -E "agent-framework|pydantic|azure-identity"
```

Configure your local `.env` (keep `.env` excluded from Git — never commit API keys or secrets):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FAST_MODEL="gpt-4.1-mini"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
```

Run the quick import probe:

```bash
uv run python -c "import importlib.metadata as m, agent_framework.foundry, pydantic; print('D2.15 RUNTIME READY | core', m.version('agent-framework-core'), '| foundry', m.version('agent-framework-foundry'), '| pydantic', m.version('pydantic'), '| gpt-4.1 + gpt-4.1-mini')"
```

---

## Step 2 — Review the Declarative D2.15 Scaling Policy

Open `architecture/decomposition-scaling-spec.yaml` to review the four architectural controls before running code:

1. **Dynamic Adaptive Decomposition (`GranularityGuard`):** Enforces `min_subtasks: 2` and `max_subtasks: 6` behind the `gpt-4.1` planner so both monolithic 1-prompt collapse (`UNDER_DECOMPOSED_REJECTED`) and micro-task thrash (`OVER_FRAGMENTED_REJECTED`) fail fast.
2. **Signed Handoff Envelope (`HandoffEnvelope`):** Enforces 7 required fields with `ConfigDict(extra="forbid")` and verifies a 64-character SHA-256 `context_digest` via `hmac.compare_digest` before any subagent runs.
3. **Idempotent Replay Ledger & Fault Isolation (`IdempotentHandoffBroker`):** Uses an `asyncio.Lock`-protected ledger so duplicate handoff keys return `REPLAY_IDEMPOTENT` with `0` extra LLM calls, while transient failures retry in isolation within `retry_budget` without disrupting healthy siblings.
4. **Bounded Concurrency & Batch Barriers (`BoundedSubagentSpawner`):** Enforces `max_subagents: 6`, `asyncio.Semaphore(3)`, and 2 fixed batches of 3 synchronized by `asyncio.gather(*batch, return_exceptions=True)` so peak in-flight stays capped at `3/3` with `0` HTTP 429 bursts.

---

## Step 3 — Run the Live 4-Stage Adaptive Decomposition & Scaling Suite

Execute the full live suite against Microsoft Foundry:

```bash
uv run python src/opsgrid/orchestration/adaptive_decomposer.py
```

The runner executes all 4 live proofs against multi-substation storm incident `INC-2026-STM-9104` (`EAST-04`, `EAST-07`, `NORTH-02`), prints the 4-stage scaling table and comparative proofs, verifies every contract/granularity/idempotency/concurrency assertion, and writes the leak-checked `artifacts/decomposition-scaling-audit.json` artifact.

---

## Exam AI-500 D2.15 Quick Rules

1. Choose **dynamic adaptive decomposition** for variable multi-site incidents; reserve **deterministic prompt chaining** for fixed linear SOPs.
2. Enforce strict **`min_subtasks` / `max_subtasks` bounds** behind an LLM planner to block both monolithic 1-prompt collapse and micro-fragmentation thrash.
3. Sign every handoff envelope with **`extra="forbid"`**, a **SHA-256 `context_digest`**, and a deterministic **`idempotency_key`** so duplicate deliveries stay deduplicated (`REPLAY_IDEMPOTENT`) and tampering fails immediately.
4. Cap concurrent fan-out with **`asyncio.Semaphore`**, **fixed batch slices**, and **barrier `asyncio.gather(..., return_exceptions=True)`** so rate-limit HTTP 429 bursts never cascade in production.
