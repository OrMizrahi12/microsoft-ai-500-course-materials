# Lesson 8.1 — Flagship Capstone: Operating Meridian OpsGrid AI End-to-End on Microsoft Foundry & Azure

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions
**Section 8 · All four exam domains:** this capstone pulls Domain 1 (architect), Domain 2 (develop), Domain 3 (evaluate, optimize and monitor) and Domain 4 (secure, govern and deploy) into one live run.
**Objectives exercised, hop by hop** (from `architecture/capstone-map.yaml`): intake D4.1 D4.5 · open-weight D2.18 · coordinator D1.1 D2.15 · planning forks D1.2 D2.2 · diagnostics D2.5 D2.6 · dispatch D2.8 D2.9 · vendor A2A D2.16 · HITL + ITSM D2.13 D4.6 · output guard D4.5 D4.6 · trace D3.10 · evaluation D3.2

---

## What the capstone wires together

One grid incident (`INC-2026-E04-8841`: a bus oscillation at the East 04 substation plus an SF6 alarm on breaker BRK-E04-12) runs through eleven hops, inside one root span, so every hop shares one W3C trace:

| # | Hop | Where it runs | What it proves |
|---|---|---|---|
| 1 | Intake guard | local | P1 input guard and the agent-ID blueprint; lateral pivots get a 403 |
| 2 | Open-weight classifier | local (CPU) | Names redacted before any cloud call; 0 bytes out |
| 3 | Coordinator | Azure (Foundry) | The incident split into subtasks with HMAC-signed, scoped handoffs |
| 4 | Planning forks | Azure (Foundry) | Two hypotheses scored with forked responses; the strongest wins |
| 5 | Diagnostics | Azure (AI Search, Cosmos DB) | Hybrid search with semantic rerank, DiskANN recall, grounded answer |
| 6 | Dispatch | Azure (APIM, Functions MCP) | A tool loop through API Management, P2 before and P3 after every call |
| 7 | Vendor A2A | both | Agent card, signed calls, SSE task states; ETag conflict on Cosmos DB; safety beats warranty |
| 8 | HITL + ITSM | Azure (Logic Apps, APIM) | Durable checkpoint, real Adaptive Card, typed decision, ITSM ticket after approval |
| 9 | Output guard | Azure (Foundry) | P4 plus an LLM judge on the final order |
| 10 | Trace | Azure (Application Insights) | One trace ID, PII scrubbed before export, KQL row count matches |
| 11 | Evaluation | Azure (Foundry) | Groundedness, retrieval, intent resolution, tool call accuracy; minimum 4 |

## Files in this kit

| File | Purpose |
|---|---|
| `src/opsgrid/capstone/run_incident.py` | The capstone runner: `start`/`done` hop printers, `run()` (token meter, trace, a fresh signing key, the guardrail spec, the hop chain, the trace hop, the scorecard, the human-wait subtraction, `save` and the verdict), `--check-ready`, `--summary` and `--trace` (the span waterfall, the Application Insights KQL match and the scorecard). |
| `src/opsgrid/capstone/hops.py` | The incident constants, the `Hop` record, `TokenMeter` (wraps the OpenAI client's request method, sync and async, and adds the real `usage.total_tokens` of every response), `Trace` (OpenTelemetry with the PII-redacting span processor and the Azure Monitor exporter), `guard_spec`, and one function per hop. |
| `src/opsgrid/capstone/readiness.py` | The readiness probe: 11 parallel checks against the real services, printed as LIVE, LOCAL (the stand-ins, by name) or OFF, ending with `secrets printed: 0`. |
| `architecture/capstone-map.yaml` | The map: the incident, the single run command, the 11-hop table (where, exam objectives, the lesson that built it), the honesty block that names every stand-in, the coordinator playbook, the planning forks, the diagnostics question, the real MCP tools added to the P2 policy, the pass gates and four exam rules. |
| `repository-readme.md` | The repository guide shown in the lesson: three commands, the repository layout, deploy-it-yourself steps and the live-or-local split. |
| `artifacts/capstone-audit.json` | The 18-line audit of the recorded run (leak-scanned, 0 leaks, `MERIDIAN OPSGRID CAPSTONE PASSED`). |
| `artifacts/capstone-run.json`, `capstone-trace.json`, `capstone-scorecard.json` | The full run record, the span list of the one trace, and the evaluation scorecard from the same run. |

## Live on Azure vs local stand-ins

Live: Foundry models (gpt-4.1, gpt-4.1-mini, text-embedding-3-large), AI Search (hybrid + semantic ranker), Cosmos DB (DiskANN vector memory, ETag concurrency), API Management (MCP gateway in front of the Azure Functions MCP server, and the ITSM v2 API), Logic Apps (the Adaptive Card webhook), Application Insights.

Local by design, and named on screen every time:
- the open-weight NER model and cross-encoder run on CPU (no managed compute is deployed);
- the A2A partner is a server on the loopback address inside the process, while its model call is a live gpt-4.1-mini call;
- the human decision is typed in the terminal, while the Adaptive Card really comes from Logic Apps;
- the agent-ID blueprint is enforced in process, and every Azure call uses one keyless sign-in.

## Prerequisites (from earlier lessons)

The capstone imports the modules you built across the course, so copy this kit into the root of your Meridian OpsGrid repository (`src/opsgrid/capstone/`, `architecture/`, `artifacts/`):
- `opsgrid.security.multi_intervention_guardrails` (Lesson 7.5) and `opsgrid.security.zero_trust_agent_guard` (Lesson 7.1);
- `opsgrid.orchestration.huggingface_hybrid_pipeline` (5.5), `adaptive_decomposer` (5.2), `a2a_conflict_orchestrator` and `a2a_partner_server` (5.3), `hitl_approval_engine` (5.6);
- `opsgrid.agents.planner_loop` (2.1), `opsgrid.rag.foundry_iq_rag` (3.3), `opsgrid.memory.cosmos_memory_service` (3.1);
- `opsgrid.tools.apim_federated_client` (4.3) and the deployed Functions MCP server (4.2);
- `opsgrid.observability.otel_distributed_tracing` (6.5) and the evaluation setup from Lesson 6.1.

Tools: Azure CLI (`az login`), Python 3.12+ and `uv`.

## Configure and run (keyless)

1. Sign in with `az login`. Foundry, AI Search, Cosmos DB and Storage use your Entra identity; no account keys.
2. In your `.env`, set your own values for `AZURE_AI_PROJECT_ENDPOINT`, `FOUNDRY_FLAGSHIP_MODEL`, `FOUNDRY_FAST_MODEL`, `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_INDEX`, `COSMOS_ENDPOINT`, `APIM_GATEWAY_URL`, `APIM_SUBSCRIPTION_KEY` and `APPLICATIONINSIGHTS_CONNECTION_STRING` (plus the Logic Apps settings from Lesson 5.6). The APIM key and the Logic Apps callback URL are read at runtime and never printed.
3. `readiness.py` looks resources up in the resource group `rg-meridian-ai500`: change `RG` to your own resource group.
4. Run:
   ```bash
   uv sync --frozen
   uv run python src/opsgrid/capstone/run_incident.py --check-ready
   uv run python src/opsgrid/capstone/run_incident.py            # type approve at the gate
   uv run python src/opsgrid/capstone/run_incident.py --summary
   uv run python src/opsgrid/capstone/run_incident.py --trace
   ```
5. Read `artifacts/capstone-audit.json`. The run passes only when every hop is ok, every evaluator scores at least 4 and the leak scan finds 0.

The recorded run: 11 hops in 84.8 s without the human wait, 18,167 tokens, 19 model calls, 23 spans under one trace ID, scores 5 / 5 / 5 / 5, 0 leaks. Your numbers will differ a little; the gates should not.

## Capstone exam takeaways

1. **The coordinator decomposes; specialists get signed, scoped handoffs**, never the whole context.
2. **Guard all four points (P1 input, P2 tool call, P3 tool response, P4 output) and check identity on every hop**: a tool call needs both P2 and Zero Trust.
3. **Hold destructive actions at a durable human checkpoint**: safety beats a vendor's request, and the lockout rule blocks the ticket until approval.
4. **Prove it**: one W3C trace across every hop, a cloud copy that matches it, and evaluator scores of 4 or higher. Subtract human waiting time before you judge latency; sample evaluations in production, check the trace on every incident.

## Key terms

- **Signed Handoff**: a scoped subtask the coordinator signs for one specialist.
- **Durable Checkpoint**: graph state saved before a risky step, resumed after the human decides.
- **Four-Point Guardrails**: P1 input, P2 tool call, P3 tool response, P4 output.
- **W3C Trace Context**: one trace ID carried across every hop and service.
