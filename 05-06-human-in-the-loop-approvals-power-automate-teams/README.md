# Lesson 5.6: Human-in-the-Loop (HITL) Workflows: Escalation, Overrides & Power Automate / Microsoft Teams Integration

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 5 / Domain 2 Part D)  
**Exam Objectives:**
- **AI-500T00 Module 16:** Human-in-the-loop approval workflows (Power Automate & Microsoft Teams)
- **D2.13:** Human-in-the-loop processes (approval workflows, overrides, edge case handling)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/hitl-approval-policy.yaml` | Declarative 60-line D2.13 policy defining quantitative escalation gates (`risk_score_gte: 0.70`, `confidence_lt: 0.85`, `destructive_hardware_action: true`, read-only auto-proceed `<= 0.30`), 3 operator outcomes (`APPROVE`, `REJECT`, `OVERRIDE_WITH_EDITED_PARAMS` bounded to allowed ties and `[5, 30]` min with `LOTO-HV-402`), fail-closed SLA timeout escalation (`15m` -> `1` escalation to `backup-grid-director` `10m` -> `EXPIRED_FAIL_CLOSED`, `auto_approve_on_timeout: false`), SHA-256 hash-chained audit rules, and 4 Exam AI-500 D2.13 rules |
| `services/mcp_logicapps/hitl_approval_webhook/workflow.json` | Production Stateless Azure Logic Apps Standard HTTP Request-Response workflow validating all 7 required escalation fields and returning a real Microsoft Teams / Power Automate Adaptive Card v1.5 (`TextBlock`, 6-row `FactSet`, editable `Input.Text` `edited_tie_id`, bounded `Input.Number` `edited_outage_min` `[5, 30]`, and 3 `Action.Submit` buttons: Approve, Reject, Override with Edited Params) plus delivery receipt at HTTP `200` over HTTPS |
| `src/opsgrid/orchestration/__init__.py` | Package initializer exporting the checkpointed HITL engine classes and verification suite |
| `src/opsgrid/orchestration/hitl_approval_engine.py` | Production 844-line HITL engine implementing `strip_query_params`, `scan_text_for_leaks`, `save_checked_json`, `ActionProposal`, `OperatorDecision` (`@model_validator` `validate_override_bounds`), `HashChainedFeedbackLedger` (SHA-256 genesis chain + end-to-end verification), `LogicAppsHitlCardClient` (live HTTP `200` Adaptive Card v1.5 dispatch + HTTP `401` unauthenticated rejection probe), keyless Microsoft Foundry `gpt-4.1` `synthesize_approved_dispatch`, idempotent LangGraph `SqliteSaver` `build_hitl_approval_graph` (isolating `dispatch_approval_card_node` before `await_human_decision_node` `interrupt()`), and the 4-stage live suite |
| `artifacts/hitl-approval-audit.json` | Single-screen 21-line verification artifact proving all 4 live stages (`5.42s` suite runtime, `583` live `gpt-4.1` tokens, `HTTP 200` Adaptive Card `v1.5`, `HTTP 401` unauthenticated probe, `AUTO_PROCEEDED` low risk, `3` triggered high-risk gates, `override_bounds_enforced: true`, `TIE-E04-02->TIE-E04-03 \| 15m->10m \| LOTO-HV-402`, `EXECUTION_ABORTED`, `EXPIRED_FAIL_CLOSED via backup-grid-director`, `hash_chain_valid: true` across `3` entries) |
| `artifacts/hitl-feedback-log.jsonl` | Tamper-evident 3-entry SHA-256 hash-chained active-learning and governance audit ledger (`OVERRIDE_WITH_EDITED_PARAMS`, `REJECT`, and `TIMEOUT_EXPIRED`) |

---

## Prerequisites

- Python 3.12+ managed with `uv` and required packages installed:
  - `langgraph==1.2.25`
  - `langgraph-checkpoint-sqlite==3.1.3`
  - `httpx==0.29.0`
  - `openai==3.63.0`
  - `azure-identity==1.27.1`
  - `pydantic==2.14.4`
  - `pyyaml==6.0.4`
  - `python-dotenv`
- Azure CLI (`az login`) with access to:
  - An **Azure Logic Apps Standard** host (HTTPS only) to deploy `hitl_approval_webhook/workflow.json`
  - A **Microsoft Foundry** project accessible via keyless Microsoft Entra ID (`DefaultAzureCredential`) hosting `gpt-4.1`

---

## Step 1 — Deploy the Adaptive Card v1.5 Webhook to Azure Logic Apps Standard

Deploy `services/mcp_logicapps/hitl_approval_webhook/workflow.json` (alongside your existing workflows under `services/mcp_logicapps/`) to your Logic Apps Standard resource using zip deployment:

```bash
az logicapp deployment source config-zip \
  --resource-group "<your-resource-group>" \
  --name "<your-logic-app-name>" \
  --src "<path-to-workflows-zip>"
```

Verify that your Logic Apps host is `Running` with `httpsOnly: true` (selecting only non-secret fields):

```bash
az logicapp show \
  -n "<your-logic-app-name>" \
  -g "<your-resource-group>" \
  --query "{name:name, location:location, state:state, defaultHostName:defaultHostName, httpsOnly:httpsOnly}" \
  -o json
```

Retrieve the workflow's signed HTTP trigger callback URL from Azure Portal (Workflows -> `hitl_approval_webhook` -> Overview -> Workflow URL) or Azure REST `listCallbackUrl`, and store it strictly in your gitignored `.env` file.

---

## Step 2 — Configure Local `.env` (Never Commit Secrets or Signed URLs)

Add `.hitl-checkpoints/` and `.env` to `.gitignore`, then configure `.env` locally (replace placeholders with your own values; never log or commit raw signed webhook URLs or query-string tokens):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
LOGIC_APPS_HITL_WEBHOOK_URL="https://<your-logic-app-name>.azurewebsites.net/api/hitl_approval_webhook/triggers/When_a_HTTP_request_is_received/invoke?api-version=2022-05-01&sp=<permissions>&sv=1.0&<signed-token-from-portal>"
```

Verify your runtime packages and sanitized webhook path (strip query parameters before printing):

```bash
uv run python -c "import os, importlib.metadata as m; from dotenv import load_dotenv; from urllib.parse import urlsplit; load_dotenv(); p = urlsplit(os.environ['LOGIC_APPS_HITL_WEBHOOK_URL']); print('langgraph:', m.version('langgraph'), '| sqlite:', m.version('langgraph-checkpoint-sqlite'), '| httpx:', m.version('httpx')); print('webhook:', p.netloc, '|', p.path.split('/triggers/')[0]); print('D2.13 HITL RUNTIME & LOGIC APPS READY')"
```

---

## Step 3 — Run the Live 4-Stage HITL Approval, Override & Fail-Closed Suite

```bash
uv run python src/opsgrid/orchestration/hitl_approval_engine.py
```

The runner executes all 4 live checks end to end and writes `artifacts/hitl-feedback-log.jsonl` and `artifacts/hitl-approval-audit.json`:
1. **`[1/4]` Gate + Card:** Low-risk telemetry (`risk=0.15`, `conf=0.96`, `destructive=False`) auto-proceeds (`AUTO_PROCEEDED`); high-risk breaker isolation (`risk=0.92`, `conf=0.78`, `destructive=True`) triggers all `3` gates, dispatches Adaptive Card v1.5 via live Logic Apps (`HTTP 200`), proves unsigned calls fail with `HTTP 401`, and halts at a durable LangGraph SQLite checkpoint.
2. **`[2/4]` Override + LLM:** Pydantic rejects out-of-bounds edits (`TIE-INVALID-99`, `45m`) before resume; `grid-lead-01` resumes via `Command(resume=...)` with `OVERRIDE_WITH_EDITED_PARAMS` (`TIE-E04-02 -> TIE-E04-03`, `15m -> 10m`); keyless Foundry `gpt-4.1` synthesizes `HitlDispatchOrder` enforcing `TIE-E04-03`, `10m`, and `LOTO-HV-402`.
3. **`[3/4]` Reject + SLA:** `safety-lead-02` aborts cleanly (`EXECUTION_ABORTED`, `hardware_mutated=False`); SLA timeout escalates once to `backup-grid-director` and expires **`EXPIRED_FAIL_CLOSED`** (`hardware_mutated=False`, zero unsafe auto-approvals); verifies the 3-entry SHA-256 hash chain on disk.
4. **`[4/4]` Audit + Leaks:** Saves leak-checked 21-line `artifacts/hitl-approval-audit.json` (`0` leaks, `0` identifiers, `0` signed query tokens).

---

## Exam AI-500 D2.13 Quick Rules

1. **Threshold-Gated Durable Checkpoints:** Halt actions with `risk >= 0.70`, `confidence < 0.85`, or hardware-mutating side effects at a durable checkpoint (`SqliteSaver` + `interrupt()`) before side effects run; isolate outbound notification nodes before `interrupt()` so resuming never sends duplicate approval cards.
2. **Adaptive Card v1.5 Webhook Contract:** Deliver Approve, Reject, and Override with Edited Params through Adaptive Cards v1.5 over Azure Logic Apps Standard or Power Automate into Microsoft Teams behind HTTPS and signed callback enforcement (`HTTP 401` on unsigned probes), stripping query strings before logging.
3. **Bounded Override Validation Before Resume:** Enforce strict Pydantic `@model_validator` bounds on human-edited parameters before calling `Command(resume=...)` so mistyped overrides fail fast before mutating state.
4. **Fail-Closed SLA Timeout & Immutable Audit:** Escalate primary SLA timeouts once to a backup approver, expire **`EXPIRED_FAIL_CLOSED`** (`auto_approve_on_timeout: false`), and SHA-256 hash-chain every operator decision for regulated audits and active-learning feedback loops.
