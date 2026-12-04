# Lesson 2.1 — Stateful Agentic Loops with Foundry Agent Service v2, Reflection & Fork-Based Sessions

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions (Section 2 / Domain 2)

## Exam Objectives Covered
- **AI-500T00 Module 1:** Stateful agentic loops with Microsoft Foundry Agent Service v2 and fork-based sessions
- **D2.2:** Implement context-aware multi-agent behaviors
- **D2.4:** Manage context accumulation and token budgets
- **D2.5:** Implement stateful and fork-based session management

## What Is Included
- `architecture/foundry-v2-session-spec.yaml` — Machine-readable specification mapping legacy Assistants v1 (`/assistants`, `/threads`, `/runs` polling loops and mutable locked threads) to Microsoft Foundry Agent Service v2 (unified `/openai/v1/responses`, durable `Conversations` API, immutable chainable `previous_response_id` DAG, zero-copy forks, keyless `DefaultAzureCredential`), plus loop guardrails (`gpt-4.1-mini` planner, `gpt-4.1` reflector, `max_turns: 6`, `token_ceiling: 8000`, `max_reflection_cycles: 2`, `convergence_threshold: 0.85`) and fork isolation policy.
- `src/opsgrid/agents/__init__.py` — Initializes the `opsgrid.agents` Python package.
- `src/opsgrid/agents/planner_loop.py` — Production `OpsGridPlannerAgent` implementing:
  1. **Stateful `Plan -> Act -> Observe` Tool Loop** via `responses.create(store=True, previous_response_id=..., tools=...)`.
  2. **Bounded Reflection & Deterministic Exit Gates** (`_within_budget()` checking `MAX_TURNS` and `TOKEN_CEILING`, plus typed `CritiqueVerdict` grading on `gpt-4.1` with `store=False`).
  3. **Parallel Fork-Based Branching & Live Isolation Proof** via `ThreadPoolExecutor(max_workers=2)` from the converged `checkpoint_id`, verifying `previous_response_id == checkpoint_id`, probing `primary_conv_id` for zero branch pollution, discarding the weak branch, and committing only the winning branch.
- `artifacts/planner-session-audit.json` — Sample privacy-checked audit output from a live Microsoft Foundry v2 run (`INC-3102`, `5/6` turns, `4,618/8,000` tokens, reflection `[0.45, 0.98] -> CONVERGED`, `branch_b_firmware` `0.95` winner vs. `branch_a_network` `0.10` discarded, `primary_isolation_verified: true`).

## Running Locally
Ensure you are signed in with Microsoft Entra ID (`az login`), have the `Cognitive Services OpenAI User` role on your Microsoft Foundry project, and configure your `.env` with `PROJECT_ENDPOINT` (plus optional `FOUNDRY_FAST_MODEL` and `FOUNDRY_FLAGSHIP_MODEL` overrides):

```bash
uv run python src/opsgrid/agents/planner_loop.py
```

The script authenticates using keyless `DefaultAzureCredential`, runs the stateful loop, bounded reflection, parallel forks, live isolation check, and winning-branch commit, and writes the privacy-verified audit record to `artifacts/planner-session-audit.json`.
