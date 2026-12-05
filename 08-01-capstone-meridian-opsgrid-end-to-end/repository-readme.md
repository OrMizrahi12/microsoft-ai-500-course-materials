# Meridian OpsGrid AI

A multi-agent grid-operations platform on Microsoft Foundry and Azure: a coordinator,
specialist agents, MCP tools, an A2A partner, human approval, guardrails, tracing
and evaluations. One command runs a live incident through every hop.

```bash
uv sync --frozen
uv run python src/opsgrid/capstone/run_incident.py --check-ready
uv run python src/opsgrid/capstone/run_incident.py
```

## Repository layout

```text
src/opsgrid/
  capstone/        one incident across every hop, readiness probe, trace view
  orchestration/   coordinator, handoffs, A2A partner, HITL, Hugging Face hybrid
  agents/          stateful planner loop with fork-based sessions
  rag/             Foundry IQ hybrid search + semantic rerank, knowledge router
  memory/          Cosmos DB DiskANN memory, lifecycle and tenant isolation
  tools/           MCP clients for Functions, Logic Apps and the APIM gateway
  security/        Zero Trust, OBO auth, Key Vault, guardrails, red teaming
  observability/   OpenTelemetry tracing, reliability and drift monitoring
  governance/      cost quotas, allocations and chargebacks
  release/         canary controller, approval gate, release probe
  testing/         test pyramid, golden traces, evaluation gate
services/          MCP servers: Azure Functions app and Logic Apps workflows
infra/             Bicep for every Azure resource, plus APIM policies
architecture/      specs, ADRs and capstone-map.yaml (hop > exam objective)
prompts/           versioned .prompty assets and the prompt registry
evals/             evaluation suites and datasets
tests/             unit, integration, regression and eval tiers
.github/workflows/ keyless OIDC CI/CD: test tiers, DTAP, canary, rollback
monitoring/ ops/   KQL packs and the incident replay debugger
artifacts/         audit JSON written by real runs, leak-scanned
```

## Deploy and run it yourself

1. Sign in keyless with `az login`; no keys are needed for Foundry, Search or Cosmos.
2. Copy `.env.example` to `.env` and point it at your own resources.
3. Deploy what you need from `infra/`; run `what-if` before every deploy.
4. Run the readiness probe, then the capstone; read `artifacts/capstone-audit.json`.

## Live or local

- Live on Azure: Foundry models, AI Search, Cosmos DB, APIM with the Functions MCP
  server, Logic Apps, Application Insights.
- Local by design: the open-weight NER and cross-encoder run on CPU; the A2A partner
  is an in-process server whose model call is live; the HITL decision is typed in
  the terminal while the Adaptive Card comes from Logic Apps.
