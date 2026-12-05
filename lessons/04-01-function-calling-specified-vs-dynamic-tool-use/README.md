# Lesson 4.1: External Resource Integration — Function Calling, Specified Tool Use & Dynamic Tool Selection

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 4 / Domain 2 Part C)  
**Exam Objectives:**
- **AI-500T00 Module 6:** External Resource & Tool Integration
- **D2.8:** Integrate external resources (function calling, specified tool use, dynamic tool use)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/tool-integration-spec.yaml` | Declarative specification covering the 3 Foundry v2 invocation modes (`auto_function_calling`, `specified_forced_tool`, `dynamic_runtime_selection`), strict schema and idempotency rules, 32-tool catalog domains (6 domains including 10 billing/HR distractors), role allow-lists (`grid-protection-agent`, `diagnostics-specialist`, `compliance-auditor`), `top_k: 5` dynamic routing policy, and 4 Exam AI-500 D2.8 rules |
| `src/opsgrid/tools/__init__.py` | Clean package exports for `IdempotencyLedger`, `ToolCatalogRouter`, `ToolDescriptor`, `build_enterprise_catalog`, and `build_strict_tool_schema` |
| `src/opsgrid/tools/tool_catalog_router.py` | Keyless (`DefaultAzureCredential`) Python implementation defining 32 strict Pydantic v2 tool contracts (`StrictArgs` with `ConfigDict(extra="forbid")`), `build_strict_tool_schema` (`strict: True`, `additionalProperties: False`, all properties required), `IdempotencyLedger`, and `ToolCatalogRouter` hitting live Microsoft Foundry v2 (`/openai/v1/responses`) and `text-embedding-3-large` (`1536` dimensions) across all 4 end-to-end proofs |
| `artifacts/tool-router-audit.json` | Reference 21-line audit artifact from the live Microsoft Foundry v2 run (`17,953 ms`, `3,732 -> 743` input tokens = `-80.1%` saved, `2/2` exact calls on both `gpt-4.1-mini` and `gpt-4.1`, `0` bypasses, `0` distractors, `diagnostics_mutation_pool: 0`, `EXECUTED` -> `REPLAY_IDEMPOTENT` with `1` execution) |

---

## Prerequisites

- A Microsoft Foundry v2 project with deployed models: `gpt-4.1-mini`, `gpt-4.1`, and `text-embedding-3-large` (`1536` dimensions).
- Azure CLI (`az`) signed in with RBAC permissions (`Cognitive Services OpenAI User` / `Azure AI User`) so keyless `DefaultAzureCredential` issues Microsoft Entra ID tokens without static API keys.
- Python 3.12+ managed with `uv` (`pydantic`, `pyyaml`, `azure-identity`, `openai`).

---

## Step 1 — Verify Your Microsoft Foundry Deployments

```bash
az cognitiveservices account show \
  -g <your-resource-group> \
  -n <your-foundry-account> \
  --query "{name:name, kind:kind, location:location, sku:sku.name, state:properties.provisioningState}" \
  -o json

az cognitiveservices account deployment list \
  -g <your-resource-group> \
  -n <your-foundry-account> \
  --query "[].{name:name, model:properties.model.name, version:properties.model.version}" \
  -o table
```

---

## Step 2 — Configure Environment & Run the Live Router

Set your environment variables (for example in a local `.env` excluded from Git):

```bash
AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FAST_MODEL="gpt-4.1-mini"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
FOUNDRY_EMBEDDING_MODEL="text-embedding-3-large"
```

Run the 4-stage live benchmark from your project root:

```bash
uv run python src/opsgrid/tools/tool_catalog_router.py
```

The router verifies and asserts all four stages before writing `artifacts/tool-router-audit.json`:
1. **Auto Function Calling (`tool_choice="auto"` on `gpt-4.1-mini`):** Calls `get_sf6_gas_pressure` and `list_active_scada_alarms` (`2/2` exact) on operational telemetry, and makes `0` tool calls on a conceptual earthing question.
2. **Specified Forced Tool Use (`tool_choice={"type": "function", "name": "verify_zero_voltage_lockout"}`):** Overrides an urgent adversarial bypass prompt so `verify_zero_voltage_lockout` runs deterministically (`0` bypasses), and confirms Pydantic v2 runtime bounds reject `max_residual_kv=9.9` (`le=0.5`) with `ValidationError`.
3. **Dynamic Top-5 vs. Static All-32 Benchmark (`text-embedding-3-large`):** Enforces `grid-protection-agent` role allow-lists first (`32 -> 22` eligible, blocking all `10` billing/HR distractors), selects the top `5` tools by cosine similarity, and cuts input tokens from `3,732` to `743` (`-80.1%`) with `2/2` exact calls (`execute_breaker_isolation`, `create_loto_work_order`) on both `gpt-4.1-mini` and `gpt-4.1`.
4. **Idempotency Key Deduplication & Role ACL Enforcement:** Executes `create_loto_work_order` (`EXECUTED`, `RCPT-0001`, `execs=1`), replays the identical payload + `idempotency_key` (`REPLAY_IDEMPOTENT`, `RCPT-0001`, `execs=1`, `0` duplicates), and verifies `diagnostics-specialist` has `0` mutating tools in its pool.

---

## Exam AI-500 Objective D2.8 Key Takeaways

1. Choose `tool_choice="auto"` for read-only triage where zero, one, or parallel tool calls are appropriate.
2. Force `tool_choice={"type": "function", "name": "..."}` whenever a safety or policy gate must execute deterministically regardless of user phrasing.
3. Filter by agent role allow-lists *before* embedding top-K dynamic tool selection to cut schema token overhead and eliminate cross-domain distractors.
4. Enforce `strict: true`, `additionalProperties: false`, runtime Pydantic validation, and mandatory `idempotency_key` receipts on every state-changing tool.
