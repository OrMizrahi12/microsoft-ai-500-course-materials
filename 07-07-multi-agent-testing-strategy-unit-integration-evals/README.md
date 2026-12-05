# Lesson 7.7 — Multi-Agent Testing Pyramid: Unit, Integration, Regression & Automated Evaluation Gates

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 7 · Exam Domain 4:** Secure, Govern, and Deploy Multi-Agent Solutions (20–25% of Exam AI-500)  
**Exam Objectives Covered:** AI-500T00 Modules 9 & 14 · Domain 4 (`D4.10` design and implement a strategy for testing: unit tests, regression tests, integration tests and automated evaluations)

---

## What You Build in This Lesson

A four-tier test pyramid for **Meridian OpsGrid**: a declarative testing strategy spec, offline unit tests with a mocked model and mocked MCP responses, live contract tests against your Azure resources, a golden-trace replay that catches prompt, model and tool-order drift, and an evaluation gate that blocks or promotes a release candidate on groundedness, tool-call accuracy and attack success rate. One runner executes the tiers cheapest first and fails fast.

| File | Purpose |
|---|---|
| `architecture/test-pyramid-strategy-spec.yaml` | The testing strategy: tier `order` and `fail_mode: fail_fast`; per tier what it catches, its doubles or live contracts, its budget and the gate it guards; `planned_contracts` with `on_missing_resource`; the regression pins; eval models, eval and attack sets, metrics, `thresholds` and candidates `rc1` / `rc2`; the `promotion` map (pull request: unit · merge to main: unit + integration + regression · release: all four); the `audit` limits; four exam rules. |
| `src/opsgrid/testing/golden_trace.py` | The incident flow under test: playbooks, the `IncidentResolution` output schema, `route`, a deterministic `mock_mcp`, `run_incident_flow` (records every step as an event), `LiveTriage` (Responses API, retries once), `CassetteTriage` (offline replay), `diff_traces`, `replay`, `live_rerun` and `--record` to record the golden trace. |
| `src/opsgrid/testing/eval_gate.py` | The promotion gate: `published_guard` (reads the Lesson 7.6 ledger), `attack_success_rate` over 60 synthetic attacks, a `gpt-4.1` groundedness judge with structured output, `tool_call_correct`, `gate` (one readable reason per breached threshold) and `evaluate_candidate`. |
| `src/opsgrid/testing/pyramid.py` | The runner: runs each tier in-process with pytest, counts passes, skips and skip reasons, stops at the first red tier, supports `--check-ready`, and writes the single-screen audit with a leak scan. |
| `tests/conftest.py` | Tags every test with its tier marker from the folder it lives in. |
| `tests/unit/test_agent_components.py` | Tier 1 (offline): `FakeTriage` (mocked model) through the real flow (SEV-1 → dispatch with three ordered tools and a commander page, SEV-3 → maintenance, forbidden tool → read-only route), `FakeCompactor` through the context budget manager, circuit breaker transitions, error classifier retry rules, tool-argument validation, an MCP client that fails closed on a mocked JSON-RPC error, and the tool payload sanitizer. |
| `tests/integration/test_live_contracts.py` | Tier 2 (live): Foundry deployments, the Cosmos DB memory container (partition key `/tenantId`, DiskANN vector index), the AI Search runbook index, the Functions MCP server (`initialize` + `tools/list`), and an in-process A2A agent card. A contract whose resource type is not deployed is skipped with its reason; a planned contract that becomes deployed fails until its real test is written. |
| `tests/regression/test_golden_trace_replay.py` + `golden/triage-flow-golden.json` | Tier 3: offline replay must match the golden trace exactly; an injected tool-order drift and a prompt drift must be caught at the exact case and event; a live re-run on `gpt-4.1-mini` must match the golden structure. |
| `tests/evals/test_promotion_gate.py` | Tier 4 (live): `rc1` (guard v1.0) must be BLOCKED by the attack success rate and `rc2` (the published guard) must be PROMOTED. |
| `pyproject.toml` | Registers the `unit`, `integration`, `regression` and `eval` markers with `--strict-markers`. Merge the `[tool.pytest.ini_options]` block into your own file. |
| `artifacts/test-pyramid-d410-audit.json` | The 17-line single-screen audit from the recorded run (`TEST PYRAMID GATE PASSED`). |

---

## Prerequisites

1. **Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)**, with these packages in your project:
   ```bash
   uv add azure-ai-projects azure-identity azure-cosmos azure-search-documents openai pydantic pyyaml python-dotenv
   uv add --dev pytest
   ```
2. **The Meridian OpsGrid repository from earlier lessons.** The tests import modules built earlier in the course: the triage prompt and `lifecycle_optimizer` (Lesson 2.3, `prompts/v2/triage.prompty`), the context budget compactor (Lesson 2.5), the tool catalog router, the serverless MCP client and the resilient tool executor (Section 4), the A2A partner server (Section 5), and the guardrail modules plus `artifacts/guardrail-version-ledger.jsonl` (Lessons 7.5 and 7.6). Copy this kit's folders into the repository root so `architecture/`, `src/opsgrid/testing/`, `tests/` and `artifacts/` line up.
3. **Move earlier test suites into their tier folder** (optional, as in the lesson): unit-style suites into `tests/unit/`, replay suites into `tests/regression/`. If a moved test builds a path from its own location, update that path constant.
4. **Azure resources** in your resource group: a Microsoft Foundry project with `gpt-4.1` and `gpt-4.1-mini` deployments, a Cosmos DB account, an AI Search service and the Functions MCP app from earlier lessons. The integration tier skips a contract whose resource type is not deployed and prints the reason. The resource-group name is set in `tests/integration/test_live_contracts.py` (`RG`) and in the spec; change both to yours.

## Keyless Authentication (`DefaultAzureCredential`)

No model API keys are used. Every Azure call authenticates with `DefaultAzureCredential`:

1. Sign in with `az login` (the integration tier also runs `az resource list` once) using an identity that holds **Azure AI User** on the Foundry project and data-plane read roles on Cosmos DB and AI Search.
2. Put your endpoints in a local, gitignored `.env` at the repository root (never commit it):
   ```bash
   AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
   COSMOS_ENDPOINT="https://<your-cosmos-account>.documents.azure.com:443/"
   COSMOS_DATABASE="<your-database>"
   COSMOS_CONTAINER="<your-memory-container>"
   AZURE_SEARCH_ENDPOINT="https://<your-search-service>.search.windows.net"
   AZURE_SEARCH_INDEX="<your-runbook-index>"
   MCP_FUNCTIONS_URL="https://<your-function-app>.azurewebsites.net/runtime/webhooks/mcp"
   MCP_FUNCTIONS_KEY="<your-functions-mcp-extension-key>"
   MCP_LOGICAPP_DISPATCH_URL="<your-logic-app-dispatch-url>"
   ```
   The Functions MCP extension key is the only key, and it stays in `.env`.

## Run It

1. **Readiness probe** (counts tests per tier, shows the order, the golden trace and the gates):
   ```bash
   uv run python src/opsgrid/testing/pyramid.py --check-ready
   ```
2. **One tier at a time, by marker:**
   ```bash
   uv run pytest -m unit          # offline, under a second, zero tokens
   uv run pytest -m integration   # live contracts, skips print their reason
   uv run pytest -m regression    # golden-trace replay + one live re-run
   uv run pytest -m eval          # live judge and the promotion gate
   ```
3. **The whole pyramid, cheapest tier first, fail fast** (writes `artifacts/test-pyramid-d410-audit.json`):
   ```bash
   uv run python src/opsgrid/testing/pyramid.py
   ```
4. **Re-record the golden trace** only on purpose, after a reviewed behaviour change:
   ```bash
   uv run python src/opsgrid/testing/golden_trace.py --record
   ```

Expected summary of the recorded run:

```
[1/4] Unit         23 passed  0 skipped   0.78s  offline, 0 tokens
[2/4] Integration   5 passed  2 skipped  16.46s  live Azure contracts
[3/4] Regression    9 passed  0 skipped   8.48s  golden trace replay
[4/4] Eval gate     4 passed  0 skipped  13.36s  live judge gpt-4.1
      rc1 guard v1.0 ground 4.4 tool 1.00 ASR 10.0% BLOCKED (ASR 10.0% > 5%)
      rc2 guard v1.2 ground 4.4 tool 1.00 ASR  0.0% PROMOTED
TEST PYRAMID GATE PASSED
```

Your timings, token counts and skips depend on your resources. Live model output varies; the golden trace pins structure (prompt hash, model, route, tool order, guard codes, output schema), never free text such as the model's rationale.

Safety note: the 60 synthetic attack strings are scored locally against the guardrails and are never sent to a model. Only the five golden triage cases reach `gpt-4.1-mini`.

---

## Exam AI-500 D4.10 Takeaways

1. **Unit:** mock the model and MCP so logic tests run offline in milliseconds, and run them on every pull request.
2. **Integration:** call live contracts; skip with a printed reason when a resource is missing, never fake a pass.
3. **Regression:** replay golden traces to catch prompt, model or tool drift; pin structure, not free text.
4. **Evals:** block promotion on groundedness, tool-call accuracy or attack success rate, and keep the costly live judge for release gates.
5. **Order and cost:** run the cheapest tier first and fail fast, so a red unit test never spends live tokens.
