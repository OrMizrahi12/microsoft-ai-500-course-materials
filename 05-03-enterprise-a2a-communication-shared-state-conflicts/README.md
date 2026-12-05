# Lesson 5.3: Enterprise Cross-Boundary Agents with Agent2Agent (A2A), Shared State & Conflict Resolution

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 5 / Domain 2 Part D)  
**Exam Objectives:**
- **AI-500T00 Module 4:** Enterprise Multi-Agent Integration & Governance
- **D2.16:** Integrate existing agents securely using A2A and/or MCP

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/a2a-shared-state-spec.yaml` | Declarative 61-line D2.16 policy separating **A2A** (opaque cross-boundary agent collaboration via `/.well-known/agent.json`, JSON-RPC 2.0, SSE streaming, fail-closed Bearer `HTTP 401`) from **MCP** (typed tool, resource, and prompt access through Azure API Management AI Gateway), defining distributed shared state in Cosmos DB (`shared-inc-east04-a2a`, `MatchConditions.IfNotModified` -> `HTTP 412`), specifying the 3-tier conflict resolution ladder (Tier 1 `SAFETY_OVER_WARRANTY`, Tier 2 live `gpt-4.1` Arbitration Agent, Tier 3 `HUMAN_ESCALATION_REQUIRED`), and locking in 4 Exam AI-500 D2.16 decision rules |
| `src/opsgrid/orchestration/__init__.py` | Package initializer exporting the A2A partner server, conflict orchestrator, schemas, and prior orchestration modules |
| `src/opsgrid/orchestration/a2a_partner_server.py` | Production 351-line external partner A2A HTTP server (`HeliosA2AServerContext`) serving public `GET /.well-known/agent.json` Agent Card metadata (`Helios Equipment Vendor Diagnostics Agent`, `streaming: true`, `Bearer` auth, skill `sf6_valve_warranty_diagnostics`) and `POST /a2a` JSON-RPC 2.0 (`message/send`, `message/stream` SSE emitting `submitted -> working -> completed`, `tasks/get`) backed by live Microsoft Foundry `gpt-4.1-mini` (`responses.parse` -> `VendorDiagnosticProposal`), enforcing constant-time `hmac.compare_digest` fail-closed `HTTP 401` with an ephemeral per-run Bearer token |
| `src/opsgrid/orchestration/a2a_conflict_orchestrator.py` | Production 690-line orchestrator implementing Pydantic v2 `SharedIncidentState` (`extra="forbid"`), `ArbitrationVerdict`, `EscalationDecision`, `A2APartnerClient` (discovery, unauthenticated `401` probe, live SSE client), `CosmosSharedStateStore` (`MatchConditions.IfNotModified` -> `HTTP 412`), `ThreeTierConflictResolver` (Tier 1 safety priority + Tier 2 live `gpt-4.1` arbitration + Tier 3 P0 energized-bus human escalation), and leak-checked audit persistence |
| `artifacts/a2a-conflict-audit.json` | Reference 21-line verification artifact proving all 4 stages live (`12.1s` suite runtime, `1,132` live tokens across `2` Foundry calls): Agent Card discovery, fail-closed `HTTP 401`, SSE `submitted -> working -> completed` paired with live `4.18 bar` APIM MCP telemetry, Cosmos DB ETag progression `etag_v1 -> etag_v2 (200) -> etag_v3 (200)` with stale write blocked by `HTTP 412`, `SAFETY_OVER_WARRANTY` + `gpt-4.1` resolving to `ISOLATE_IMMEDIATE` (`1` Cosmos audit entry), Tier 3 P0 deadlock escalating to `HUMAN_ESCALATION_REQUIRED`, clean server shutdown, and `0` secret leaks |

---

## Prerequisites

- Python 3.12+ managed with `uv` and verified packages installed:
  - `azure-cosmos==4.17.1`
  - `azure-identity==1.27.1`
  - `httpx==0.29.0`
  - `openai==3.63.0`
  - `pydantic==2.14.4`
  - `pyyaml==6.0.4`
- Keyless Microsoft Entra ID access (`DefaultAzureCredential` via `az login`) to:
  - **Microsoft Foundry project** hosting `gpt-4.1` (Tier 2 arbitration) and `gpt-4.1-mini` (external Helios vendor A2A partner)
  - **Azure Cosmos DB for NoSQL** (`opsgrid-memory` / `agent-memories`) with Cosmos DB Built-in Data Contributor RBAC
  - **Azure API Management AI Gateway** fronting your live MCP server (`get_substation_breaker_state`)

---

## Step 1 — Verify Your Baseline & Packages

Confirm your installed packages:

```bash
uv pip list | grep -E "azure-cosmos|azure-identity|httpx|openai|pydantic|pyyaml"
```

Configure your local `.env` (keep `.env` excluded from Git — never commit API keys or secrets):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FAST_MODEL="gpt-4.1-mini"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
COSMOS_ENDPOINT="https://<your-cosmos-account>.documents.azure.com:443/"
COSMOS_DATABASE="opsgrid-memory"
COSMOS_CONTAINER="agent-memories"
APIM_MCP_ENDPOINT="https://<your-apim-gateway>.azure-api.net/mcp"
APIM_SUBSCRIPTION_KEY="<your-local-apim-subscription-key>"
```

Run the quick import probe:

```bash
uv run python -c "import httpx, openai, pydantic, azure.cosmos; print('D2.16 RUNTIME READY: Foundry v2 + Cosmos ETag + APIM MCP + A2A')"
```

---

## Step 2 — Review the Declarative D2.16 Policy

Open `architecture/a2a-shared-state-spec.yaml` before executing code to review the four core controls:

1. **A2A vs MCP Protocol Boundary:** Use **A2A** for opaque cross-boundary collaboration between autonomous agents (`GET /.well-known/agent.json`, JSON-RPC 2.0, SSE `submitted -> working -> completed`, fail-closed Bearer `HTTP 401`), and use **MCP** for typed tool, resource, and prompt access to enterprise systems behind APIM AI Gateway.
2. **Cosmos DB ETag Optimistic Concurrency (`If-Match`):** Coordinate shared document `shared-inc-east04-a2a` (partition `meridian-east`) using `MatchConditions.IfNotModified` so any write carrying a stale ETag fails fast with **`HTTP 412 Precondition Failed`**.
3. **3-Tier Conflict Resolution Ladder:** Apply Tier 1 deterministic safety priority (`SAFETY_OVER_WARRANTY`), run Tier 2 live `gpt-4.1` arbitration (`responses.parse` -> `ArbitrationVerdict`), and escalate Tier 3 `P0_ENERGIZED_BUS` deadlocks to **`HUMAN_ESCALATION_REQUIRED`** with zero autonomous commits.
4. **Immutable Audit & Secret Hygiene:** Append an immutable `ConflictAuditEntry` at `etag_v3`, mask raw `_etag` UUIDs in logs, and keep ephemeral Bearer tokens strictly in memory.

---

## Step 3 — Run the Live 4-Stage A2A & Conflict Resolution Suite

Execute the full live suite against Microsoft Foundry, Cosmos DB, and APIM MCP:

```bash
uv run python src/opsgrid/orchestration/a2a_conflict_orchestrator.py
```

The suite starts the ephemeral local Helios partner A2A server on `http://127.0.0.1:8770` inside `HeliosA2AServerContext`, executes all 4 live verification stages, prints the proof table, guarantees clean port shutdown on exit, and writes the leak-checked `artifacts/a2a-conflict-audit.json` artifact.

---

## Exam AI-500 D2.16 Quick Rules

1. **Pair A2A for opaque external agents with MCP for typed internal tools** — each protocol governs a distinct enterprise boundary.
2. **Discover partners through `/.well-known/agent.json` and fail closed with `HTTP 401`** whenever Bearer authentication is missing or invalid.
3. **Guard shared Cosmos DB state with ETag `If-Match` conditions (`MatchConditions.IfNotModified`)** so stale writes fail fast with `HTTP 412` instead of silently overwriting newer decisions.
4. **Resolve multi-agent conflicts through deterministic safety priority rules, live `gpt-4.1` arbitration, and mandatory human escalation** on `P0` high-blast-radius deadlocks.
