# Lesson 5.4: Multi-Framework Orchestration — Building Stateful Cyclic Multi-Agent Graphs with LangGraph & LangChain on Foundry

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 5 / Domain 2 Part D)  
**Exam Objectives:**
- **AI-500T00 Module 2:** Multi-Agent Orchestration Frameworks
- **D2.17:** Implement multi-agent orchestration frameworks (Agent Framework, LangChain, LangGraph)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/langgraph-framework-spec.yaml` | Declarative 61-line D2.17 specification comparing **Microsoft Agent Framework (MAF)**, **LangGraph & LangChain**, and **Foundry Agent Service** across all 5 architectural criteria (cyclic state graphs, checkpointing & HITL, enterprise Azure governance, ecosystem portability, and migration paths), defining the `OpsGridGraphState` additive reducer contract, bounded safety-critic conditional edge (`max_revisions: 2`), `SqliteSaver` + native `interrupt()` / `Command(resume=...)` gate (`LOTO-HV-402`), and 4 Exam AI-500 D2.17 decision rules |
| `src/opsgrid/orchestration/__init__.py` | Package initializer exporting the LangGraph cyclic supervisor builder, state contract, keyless Foundry chat model helper, APIM MCP tool bridge, and verification runner |
| `src/opsgrid/orchestration/langgraph_supervisor.py` | Production 681-line runner built on LangGraph (`StateGraph`, `SqliteSaver`, `interrupt`, `Command`) and LangChain (`AzureChatOpenAI`, `@tool`) implementing keyless Entra ID authentication via `DefaultAzureCredential` + `get_bearer_token_provider`, live APIM AI Gateway MCP telemetry (`get_substation_breaker_state`), `OpsGridGraphState` with `Annotated[..., operator.add]` reducers, a bounded `safety_critic_node` cyclic review loop (`NEEDS_REVISION` -> `APPROVED`), persistent SQLite checkpointing + `Command(resume=...)`, side-by-side Lesson 5.1 MAF benchmarking, and leak-checked JSON audit output |
| `artifacts/langgraph-supervisor-audit.json` | Reference 21-line verification artifact proving all 4 stages live (`27.16s` graph + resume across `2,209` live tokens): `4.18 bar` APIM MCP telemetry (`EAST-04 BRK-E04-12`), `1/2` bounded cyclic revision (`NEEDS_REVISION` without LOTO -> `APPROVED` with `LOTO-HV-402`), `7` additive reducer evidence items and `7` trace entries, `8` pre-resume to `9` total SQLite checkpoints, `DISPATCH_APPROVED (grid-lead-01)` via `Command(resume=...)`, side-by-side comparison against Lesson 5.1 MAF baselines (`8.72s` / `413` tokens Orchestrator-Subagent; `5.90s` / `584` tokens Peer GroupChat), and `0` secret leaks |

---

## Prerequisites

- Python 3.12+ managed with `uv` and the verified LangGraph + LangChain + Azure packages installed:
  - `langgraph==1.2.25`
  - `langgraph-checkpoint==4.3.2`
  - `langgraph-checkpoint-sqlite==3.1.3`
  - `langchain-openai==1.8.7`
  - `langchain-core==1.9.1`
  - `openai==3.63.0`
  - `azure-identity==1.27.1`
  - `pydantic==2.14.4`
  - `pyyaml==6.0.4`
- A Microsoft Foundry project accessible via keyless Microsoft Entra ID (`DefaultAzureCredential` with `Cognitive Services OpenAI User` / `Azure AI User` permissions) hosting `gpt-4.1` (Supervisor + Safety Critic) and `gpt-4.1-mini` (Remediation Worker).
- An Azure API Management AI Gateway endpoint fronting the Meridian OpsGrid MCP breaker telemetry tool (`get_substation_breaker_state`).
- Authenticated Azure CLI session (`az login`).

---

## Step 1 — Verify Your SDK & Runtime Baseline

Confirm your installed packages:

```bash
uv pip list | grep -iE "^(langgraph|langchain|openai|azure-identity|pydantic|pyyaml)"
```

Configure your local `.env` (keep `.env` and `.langgraph-checkpoints/` excluded from Git — never commit API keys or secrets):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
FOUNDRY_FAST_MODEL="gpt-4.1-mini"
APIM_MCP_GATEWAY_URL="https://<your-apim-gateway>.azure-api.net/mcp"
```

Run the quick import probe:

```bash
uv run python -c "from langgraph.graph import StateGraph; from langgraph.checkpoint.sqlite import SqliteSaver; from langgraph.types import Command, interrupt; from langchain_openai import AzureChatOpenAI; print('D2.17 LANGGRAPH RUNTIME READY')"
```

---

## Step 2 — Review the Declarative D2.17 Framework & Cyclic Graph Spec

Open `architecture/langgraph-framework-spec.yaml` before running code to review the four core design decisions:

1. **Multi-Framework Selection Matrix:** Contrasts **Microsoft Agent Framework** (Azure-first Python/.NET successor to AutoGen & Semantic Kernel with native Foundry + OpenTelemetry), **LangGraph & LangChain** (cloud-neutral open-source cyclic `StateGraph` runtime with additive reducers and native `interrupt()`/`Command`), and **Foundry Agent Service** (turnkey managed PaaS with zero self-hosted graph ops).
2. **Additive State Reducers (`OpsGridGraphState`):** Uses `Annotated[list[str], operator.add]` for `evidence_items` and `execution_trace` and `Annotated[int, operator.add]` for `total_tokens` so cyclic passes merge deltas instead of clobbering earlier history.
3. **Bounded Conditional Back-Edge (`max_revisions: 2`):** Routes `safety_critic` back to `remediation_worker` on `NEEDS_REVISION` only while `revision_count <= max_revisions`, preventing infinite cyclic token loops.
4. **Durable SQLite Checkpointing & Native HITL (`SqliteSaver` + `interrupt()` / `Command`):** Persists every node snapshot to SQLite on disk so an operator can inspect halted state (`get_state` / `get_state_history`) and resume cleanly across process lifetimes.

---

## Step 3 — Run the Live 4-Stage Stateful Cyclic LangGraph Suite

Execute the full live suite against keyless Microsoft Foundry, APIM MCP, and SQLite:

```bash
uv run python src/opsgrid/orchestration/langgraph_supervisor.py
```

The runner executes all 4 live proofs (`[1/4]` Cyclic `StateGraph` & additive reducers, `[2/4]` Persistent `SqliteSaver` checkpoints + `interrupt()`/`Command(resume=...)`, `[3/4]` Live LangGraph vs Lesson 5.1 MAF benchmark, and `[4/4]` Leak-free 21-line JSON audit), prints the full verification table, and writes `artifacts/langgraph-supervisor-audit.json`.

---

## Exam AI-500 D2.17 Quick Rules

1. Choose **Microsoft Agent Framework (MAF)** for Azure-native Python and .NET teams migrating from AutoGen or Semantic Kernel that want built-in Foundry and OpenTelemetry integration.
2. Choose **LangGraph** when you need explicit cyclic `StateGraph` control, additive state reducers, and native `interrupt()` / `Command(resume=...)` human approval flows.
3. **Bound every cyclic edge** with an explicit `max_revisions` cap so a stubborn critic can never trigger an infinite token loop.
4. Authenticate LangChain **`AzureChatOpenAI` keyless via `DefaultAzureCredential`** (`get_bearer_token_provider` targeting Cognitive Services) so zero static API keys enter your codebase.
