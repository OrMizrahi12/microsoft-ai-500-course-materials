# Lesson 1.3 — Multi-Agent Logical Architecture: Goal Decomposition, Control Loops, Personas, Autonomy & HAX

This folder contains the complete architecture contracts, negative test fixture, automated Pydantic v2 validator, and keyless Microsoft Foundry v2 goal decomposition planner built in Lesson 1.3 of **Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions**.

## Exam AI-500 Objectives Covered
- **D1.1** Decompose goals and objectives into workflows, agents, and tools
- **D1.2** Design workflows, including agents, subagents, control loops, and human-in-the-loop
- **D1.3** Specify agent personas, scopes, boundaries, autonomy levels, and behavioral guidelines
- **D1.4** Specify tool scopes, permission boundaries, and authentication methods
- **D1.6** Design controls and functionality to support human-AI experience (HAX) and adhere to responsible AI principles
- **D1.8** Match task demands to model family capacities

## Files Included
- `architecture/incident-scenario.yaml` — Enterprise outage scenario `INC-2026-E04-8841` (Substation East-04 voltage oscillation, 14,200 customers, 12-minute SLA, $2,400 emergency dispatch cost).
- `architecture/agent-contracts.yaml` — Complete machine-readable specification pinning the 4 East US 2 Foundry models (`gpt-4.1`, `gpt-4.1-mini`, `gpt-5.4-mini`, `text-embedding-3-large`), 4-stage `coordinator_with_bounded_specialists` workflow topology, and all 5 Meridian OpsGrid AI agent contracts (`coordinator_agent`, `triage_classifier`, `diagnostics_agent`, `dispatch_remediation_agent`, `compliance_auditor_agent`) with bounded control loops, least-privilege keyless auth (`entra_agent_id`, `managed_identity`, `obo_user_delegated`), a mandatory $500 HITL approval gate, and HAX controls.
- `architecture/unsafe-test-contract.yaml` — Deliberately broken negative test contract with 6 architectural violations (`non_goals: []`, `max_turns: 0`, runaway `token_ceiling`, static `api_key` with wildcard scope, disabled HAX controls, and an autonomous agent holding a mutating failover tool without HITL).
- `src/opsgrid/validate_contracts.py` — Automated Pydantic v2 validator enforcing all contract invariants, mutation HITL boundaries, and Foundry portfolio model alignment.
- `src/opsgrid/decompose_goal.py` — Live keyless Microsoft Foundry v2 dry-run planner (`DefaultAzureCredential` + `AIProjectClient` + `responses.parse(..., text_format=ExecutionPlan)`) with a deterministic `verify_plan_against_contracts()` policy cross-check.

## Prerequisites
- Python 3.12+ and `uv`
- Dependencies installed in your project workspace:
  ```bash
  uv add pyyaml azure-ai-projects azure-identity openai pydantic python-dotenv
  ```
- Authenticated Azure CLI session (`az login`) with access to your Microsoft Foundry project and `AZURE_AI_PROJECT_ENDPOINT` set in `.env` (never commit `.env` or static secrets).

## How to Run
1. Copy the `architecture/` and `src/opsgrid/` files into your `meridian-opsgrid` project directory.
2. Verify that the validator rejects the deliberately broken contract (6 policy violations):
   ```bash
   uv run python src/opsgrid/validate_contracts.py architecture/unsafe-test-contract.yaml
   ```
3. Verify the production Meridian OpsGrid AI contract (5/5 agents verified):
   ```bash
   uv run python src/opsgrid/validate_contracts.py
   ```
4. Run the live keyless goal decomposition dry-run against Microsoft Foundry v2:
   ```bash
   uv run python src/opsgrid/decompose_goal.py
   ```

## Key Terms
- **Goal Decomposition:** Splitting an enterprise objective into deterministic workflows, specialist agents, bounded loops, and narrowly scoped tools.
- **Bounded Control Loop:** Explicit turn, token, and timeout ceilings (`max_turns`, `token_ceiling`, `timeout_seconds`) guaranteeing deterministic termination.
- **Human-in-the-Loop (HITL) Gate:** Mandatory operator approval checkpoint before high-cost or mutating actions execute.
- **Human-AI Experience (HAX):** Responsible AI controls providing citations, confidence scores, plain-language rationales, and concrete human override affordances.
