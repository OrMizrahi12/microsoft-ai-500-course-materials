# Lesson 5.1: Multi-Agent Orchestration Patterns with Microsoft Agent Framework

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 5 / Domain 2 Part D — Section 5 Opener)  
**Exam Objectives:**
- **AI-500T00 Module 2:** Multi-Agent Orchestration Patterns & Frameworks
- **D2.12:** Multi-agent orchestration patterns (`Sequential`, `Parallel / Concurrent`, `Hub-and-Spoke`, `Orchestrator-Subagent`, `Peer-to-Peer / Group Chat`)
- **D2.17:** Implement multi-agent orchestration frameworks (**Microsoft Agent Framework**)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/orchestration-patterns-spec.yaml` | Declarative 66-line D2.12 and D2.17 specification pinning the GA Microsoft Agent Framework packages (`agent-framework-core 1.26.0`, `agent-framework-orchestrations 1.4.2`, `agent-framework-foundry 1.16.2`), keyless Microsoft Foundry binding (`gpt-4.1-mini` specialists and `gpt-4.1` hub/orchestrator), the Meridian OpsGrid `EAST-04` (`BRK-E04-12`, `4.18 bar` SF6 Stage 1 alarm) scenario, all 5 topology budgets (control flow, determinism, latency profile, token cost, blast radius, checkpointing), and 4 Exam AI-500 D2.12 decision rules |
| `src/opsgrid/orchestration/__init__.py` | Package initializer exporting the five-topology runner and metrics data models |
| `src/opsgrid/orchestration/maf_patterns.py` | Production 857-line Microsoft Agent Framework benchmark suite implementing `TokenAccountingMiddleware(ChatMiddleware)`, `run_sequential_pattern` (`SequentialBuilder`, `output_from="all"`), `run_parallel_pattern` (`ConcurrentBuilder` + deterministic `aggregate_parallel_reports` fan-in), `run_hub_and_spoke_pattern` (`WorkflowBuilder` + `add_multi_selection_edge_group` + `HubRouterExecutor` + `0` spoke-to-spoke edge assertion), `run_orchestrator_subagent_pattern` (`WorkflowBuilder` + `FileCheckpointStorage` with explicit `allowed_checkpoint_types` allow-list + reload verification), `run_peer_group_chat_pattern` (`GroupChatBuilder` + `has_roundtable_consensus` + `max_rounds=4`), and leak-checked audit output |
| `artifacts/orchestration-patterns-audit.json` | Reference 21-line verification artifact proving all 5 topologies live (`31.4s` suite runtime, `2,556` live tokens): Sequential `7.43s | 659 tok`, Parallel `3.07s | 517 tok` (`58.7%` speedup), Hub-and-Spoke `6.27s | 383 tok` (`0` spoke-to-spoke edges, `billing_spoke` pruned), Orchestrator-Subagent `8.72s | 413 tok` (`4` checkpoints saved and reloaded), Peer Group Chat `5.90s | 584 tok` (`3/4` turns, consensus `true`, `0` infinite loops), and `0` secret leaks |

---

## Prerequisites

- Python 3.12+ managed with `uv` and GA Microsoft Agent Framework packages installed:
  - `agent-framework-core==1.26.0`
  - `agent-framework-orchestrations==1.4.2`
  - `agent-framework-foundry==1.16.2`
  - `agent-framework-openai==1.18.2`
- A Microsoft Foundry project accessible via keyless Microsoft Entra ID (`DefaultAzureCredential` with `Cognitive Services OpenAI User` / `Azure AI User` permissions) hosting `gpt-4.1-mini` and `gpt-4.1` deployments.
- Authenticated Azure CLI session (`az login`).

---

## Step 1 — Verify Your Microsoft Agent Framework SDK & Environment

Confirm your installed GA packages and Foundry imports:

```bash
uv pip list | grep -E "^(agent-framework|azure-ai-projects|openai)"
```

Configure your local `.env` (keep `.env` excluded from Git — never commit API keys or secrets):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FAST_MODEL="gpt-4.1-mini"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
```

Run the quick import probe:

```bash
uv run python -c "import os; from dotenv import load_dotenv; load_dotenv(); from agent_framework import WorkflowBuilder, FileCheckpointStorage; from agent_framework.foundry import FoundryChatClient; from agent_framework.orchestrations import SequentialBuilder, ConcurrentBuilder, GroupChatBuilder; print('MAF READY |', os.environ['FOUNDRY_FAST_MODEL'], '|', os.environ['FOUNDRY_FLAGSHIP_MODEL'])"
```

---

## Step 2 — Review the Declarative 5-Topology Spec

Open `architecture/orchestration-patterns-spec.yaml` to review how each Exam AI-500 D2.12 topology maps to its Microsoft Agent Framework primitive:

1. **Sequential (`SequentialBuilder`):** Ordered linear chain (`Telemetry -> Diagnostics -> Compliance`) with high determinism and cumulative wall latency (`sum_of_all_hops`).
2. **Parallel / Concurrent (`ConcurrentBuilder` + deterministic fan-in aggregator):** Simultaneous 3-specialist fan-out with sorted fan-in reducing wall latency to the slowest branch (`max_branch_plus_fanin`).
3. **Hub-and-Spoke (`WorkflowBuilder` + `add_multi_selection_edge_group`):** Central `gpt-4.1` `HubRouterExecutor` routes strictly to relevant spokes, prunes irrelevant spokes (`billing_spoke`), and enforces `0` spoke-to-spoke edges.
4. **Orchestrator-Subagent (`WorkflowBuilder` + `FileCheckpointStorage`):** `IncidentOrchestratorExecutor` decomposes the incident into isolated `root_cause_brief` and `mitigation_brief` payloads for `ScopedSubagentExecutor`s with an explicit `allowed_checkpoint_types` allow-list on durable disk checkpoints.
5. **Peer-to-Peer / Group Chat (`GroupChatBuilder`):** Round-robin 3-peer roundtable guarded by both a semantic termination condition (`CONSENSUS:` prefix) and a hard `max_rounds=4` loop guard.

---

## Step 3 — Run the Live 5-Topology Comparative Benchmark

Execute the full live suite against Microsoft Foundry:

```bash
uv run python src/opsgrid/orchestration/maf_patterns.py
```

The runner executes all 5 topologies live with `TokenAccountingMiddleware`, prints the comparative latency and token table, verifies every graph/checkpoint/loop-guard assertion, and writes the leak-checked `artifacts/orchestration-patterns-audit.json` artifact.

---

## Exam AI-500 D2.12 Quick Rules

1. Pick **Sequential** when step `N` depends on step `N - 1`; pick **Parallel** when independent checks require lowest wall-clock latency.
2. Pick **Hub-and-Spoke** when a central router must select targeted specialists while maintaining strictly `0` spoke-to-spoke coupling.
3. Pick **Orchestrator-Subagent** when complex incidents require isolated scoped subtasks and durable allow-listed checkpoints.
4. Always guard **Peer Group Chat** with both a semantic termination condition and a hard `max_rounds` cap so peer debates never loop indefinitely.
