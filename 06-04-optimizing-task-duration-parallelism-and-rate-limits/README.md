# Lesson 6.4: Optimizing Multi-Agent Latency, Parallelism, Rate Limits, Model Router & Token Usage

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 6 / Exam Domain 3: Evaluate, Optimize, and Monitor Multi-Agent Solutions)  
**Exam Objectives:**
- **AI-500T00 Module 15:** Performance & cost optimization
- **D3.3:** Optimize task duration (parallelism & rate limits)
- **D3.8:** Optimize token usage (token limits, loop controls, tool calls)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/latency-token-optimization-spec.yaml` | Declarative 52-line Exam AI-500 D3.3 + D3.8 performance contract pinning keyless Microsoft Foundry (`gpt-4.1` baseline chain & safety synthesis + `gpt-4.1-mini` parallel branches & HTTP 429 spillover), bounded `asyncio.gather` DAG parallelism (3 specialist branches + concurrency cap `3`, target `>= 45%` wall-time cut), `P0 > P2` priority queue + RPM/TPM token-bucket pacing (`rpm=60, tpm=80000`) + jittered `Retry-After` spillover (`0` `P0` drops), Microsoft Foundry Model Router policy (`Balanced` / `Cost` / `Quality` + `session_affinity: true`), D3.8 token & loop controls (`branch_turn: 55`, `synthesis_turn: 80`, `workflow_token_ceiling: 2000`, `max_repeats: 2 -> LOOP_ABORTED`, in-turn `ToolCallDeduplicator`), 22-line zero-leak audit cap, and 4 Exam AI-500 decision rules |
| `src/opsgrid/performance/__init__.py` | Package exports for the Meridian OpsGrid performance optimization module (`FoundryModelRouter`, `RouteDecision`, `AdaptiveRateLimiter`, `ToolCallDeduplicator`, `LoopCircuitBreaker`, `TokenBudgetGuard`, `run_latency_token_optimization`) |
| `src/opsgrid/performance/latency_token_optimizer.py` | Production async Python optimizer (`AsyncAzureOpenAI` + keyless `azure.identity.aio.DefaultAzureCredential` + `AIProjectClient`) implementing all 4 live D3.3 + D3.8 proof stages: sequential frontier baseline vs bounded parallel DAG + `FoundryModelRouter`, `AdaptiveRateLimiter` (`asyncio.PriorityQueue`, RPM/TPM token buckets, jittered HTTP `429` spillover to live `gpt-4.1-mini`), deterministic D3.8 code guards (`ToolCallDeduplicator`, `LoopCircuitBreaker`, `TokenBudgetGuard`), and leak-checked audit emission |
| `artifacts/latency-token-optimization-audit.json` | Single-screen 18-line verification audit confirming `9.79s -> 5.01s (-48.8%)` wall time, `1,474 -> 730 (-50.5%)` tokens, `-81.2%` estimated USD cost, `P0` preemption with `0.32s` jittered `429` spillover to `gpt-4.1-mini` (`0` `P0` drops), `5 -> 1 (-80%)` tool deduplication, Cycle 2 `LOOP_ABORTED`, `BUDGET_EXCEEDED` (`0` cloud tokens spent), `4` live deployments, `2,365` total live tokens, `20.24s` runtime, and `0` leaks |

---

## Prerequisites

- Python 3.12+ managed with `uv`
- Azure CLI (`az login`) with access to a **Microsoft Foundry** project hosting `gpt-4.1` and `gpt-4.1-mini` deployments via keyless Microsoft Entra ID (`DefaultAzureCredential` — zero static API keys)
- Required packages (`azure-ai-projects==2.11.0`, `azure-identity==1.27.1`, `openai==3.63.0`, `pydantic==2.14.4`, `pyyaml`, `python-dotenv`):

```bash
uv pip list | grep -E "^(azure-ai-projects|azure-identity|openai|pydantic)"
```

---

## Step 1 — Configure Local Keyless `.env` (Never Commit Secrets)

Keep `.env` in `.gitignore` and configure your Microsoft Foundry project endpoint and deployments (no static API keys required):

```bash
AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
FOUNDRY_FAST_MODEL="gpt-4.1-mini"
```

Run the built-in keyless readiness probe:

```bash
uv run python src/opsgrid/performance/latency_token_optimizer.py --check-ready
```

---

## Step 2 — Run the Live Latency, Rate-Limit & Token Optimization Suite

```bash
uv run python src/opsgrid/performance/latency_token_optimizer.py
```

The runner executes all 4 live steps end to end and writes `artifacts/latency-token-optimization-audit.json`:

1. **`[1/4]` DAG+Router:** Benchmarks a sequential 4-stage `gpt-4.1` chain (`max_completion_tokens=135`) against a bounded `asyncio.gather` parallel DAG (`3` concurrent specialist branches routed via `FoundryModelRouter(mode="Balanced", session_affinity=True)` to `gpt-4.1-mini` with `55`-token caps + `gpt-4.1` `80`-token safety synthesis), cutting wall time **`9.79s -> 5.01s (-48.8%)`**, tokens **`1,474 -> 730 (-50.5%)`**, and estimated cost **`-81.2%`**.
2. **`[2/4]` RateLimit:** Enqueues two `P2` routine jobs ahead of `P0-emergency` with simulated HTTP `429` (`Retry-After=0.25s`). `AdaptiveRateLimiter` preempts `P2` so `P0-emergency` runs first, applies `0.32s` jittered backoff, spills cleanly onto live `gpt-4.1-mini`, and completes with `0` `P0` drops.
3. **`[3/4]` D3.8 Guard:** Proves deterministic Python middleware controls outside the prompt: `ToolCallDeduplicator` (`5 -> 1`, `-80%`), `LoopCircuitBreaker` (unchanged Cycle 2 -> `LOOP_ABORTED`), and `TokenBudgetGuard` (`1850 + 600 > 2000` -> `BUDGET_EXCEEDED`, `0` cloud tokens spent).
4. **`[4/4]` Audit:** Verifies live keyless `AIProjectClient` deployments (`4`), scans for leaks (`0` GUIDs, `0` emails, `0` secrets), and writes the single-screen 18-line `artifacts/latency-token-optimization-audit.json` (`LATENCY AND TOKEN OPTIMIZATION PASSED`).

---

## Exam AI-500 D3.3 & D3.8 Key Takeaways

1. **Collapse Critical-Path Latency with Bounded `asyncio.gather` (D3.3):** Widening quota alone never fixes additive serial wait. Fan out independent specialist branches concurrently behind an explicit semaphore cap before the fan-in synthesis barrier.
2. **Preempt `P0` Traffic & Spill HTTP `429` Cleanly (D3.3):** Put emergencies in a higher-priority lane ahead of routine `P2` batch work, pace bursts with RPM/TPM token buckets, and pair jittered `Retry-After` backoff with secondary deployment spillover so urgent workflows never drop.
3. **Route Workloads Across Tiers with Microsoft Foundry Model Router (D3.3 + D3.8):** Default production fleets to `Balanced` mode with `session_affinity: true`, routing routine triage and extraction to `gpt-4.1-mini` while reserving `gpt-4.1` for complex multi-branch synthesis.
4. **Enforce Token & Loop Controls in Middleware, Not Just Prompts (D3.8):** Looping agents ignore polite prompt instructions. Enforce per-turn `max_completion_tokens`, in-turn `ToolCallDeduplicator`, `LoopCircuitBreaker`, and pre-dispatch `TokenBudgetGuard` in deterministic code.
