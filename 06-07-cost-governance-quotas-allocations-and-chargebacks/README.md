# Lesson 6.7 — Enterprise AI Cost Governance: Usage Quotas, Cost Allocations, Chargebacks & Agent Lifecycle

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 6 · Exam Domain 3:** Evaluate, Optimize, and Monitor Multi-Agent Solutions  
**Exam Objectives Covered:** AI-500T00 Modules 12 & 15 · Domain 3 (`D3.9` Monitor and manage cost — usage, quotas, allocations, chargebacks) + Regulated Agent Lifecycle & Retirement

---

## What You Build in This Lesson

This kit contains the complete declarative FinOps contract, Azure API Management (APIM) AI Gateway policy XML, KQL chargeback/lifecycle query pack, Python cost governance & lifecycle suite, and verified JSON audit reports for **Meridian OpsGrid**.

| File | Purpose |
|---|---|
| `architecture/cost-governance-lifecycle-spec.yaml` | Authoritative FinOps & lifecycle YAML contract pinning keyless Microsoft Foundry, APIM AI Gateway (`BasicV2`), 5 mandatory D3.9 cost-allocation dimensions, per-model USD rates (`gpt-4.1` and `gpt-4.1-mini`), per-tenant quotas (`12,000 TPM`, `30 RPM`, `$2.50/day`, `80%` soft warn, `100% -> HTTP 429`), regulated 4-stage retirement states, and Exam D3.9 decision rules. |
| `infra/apim-token-quota-chargeback-policy.xml` | Production APIM AI Gateway policy enforcing `HTTP 403` rejection on missing `X-Tenant-Id` / `X-Department` headers, `rate-limit-by-key` (`30 RPM`), `<azure-openai-token-limit>` (`12,000 TPM` + remaining-token headers), `<azure-openai-emit-token-metric namespace="opsgrid-finops">` across 4 chargeback dimensions (`TenantId`, `Department`, `Workflow`, `AgentRole`), outbound RFC `Deprecation`, `Sunset`, and `Link` (`rel="successor-version"`) headers for legacy `v1` calls, and `HTTP 429 QUOTA_EXCEEDED` error envelopes. |
| `monitoring/kql/opsgrid_chargeback_queries.kql` | Three production Application Insights / Log Analytics KQL queries: (1) 24-hour USD chargeback by `Department`, `TenantId`, `Workflow`, `AgentRole`, and `Model`; (2) per-tenant `HTTP 429` throttle & spend-ceiling alerts; (3) legacy `v1` traffic share draining to `0.0%` (`readyForRetirement`) prior to retirement. |
| `src/opsgrid/governance/__init__.py` | Package exports for `ChargebackMeter`, `TenantQuotaEnforcer`, `AgentLifecycleManager`, XML/KQL validators, and `run_cost_governance_suite`. |
| `src/opsgrid/governance/cost_chargeback_and_lifecycle.py` | End-to-end 4-step keyless Microsoft Foundry + APIM FinOps & agent retirement suite (`--check-ready` preflight probe and full live run). |
| `artifacts/opsgrid-chargeback-report.json` | Verified live chargeback breakdown across `GridOperations`, `ReliabilityEng`, and `SafetyCompliance` (`194` live tokens, `$0.000576 USD`, `100.00%` reconciled, `0` unallocated tokens). |
| `artifacts/cost-governance-audit.json` | Concise 20-line single-screen audit report locking every live proof metric and `0` leaks. |

---

## Prerequisites & Keyless Authentication Setup

1. **Python & Dependencies (`uv` recommended):**
   - Python 3.12+
   - Packages: `azure-ai-projects`, `azure-identity`, `openai`, `pydantic`, `pyyaml`
2. **Keyless Microsoft Entra ID Authentication (Zero Static API Keys):**
   - Sign in with Azure CLI (`az login`) using a principal granted **Azure AI User** / **Cognitive Services OpenAI User** on your Microsoft Foundry project (`aif-meridian-ai500 / meridian-opsgrid-proj`).
   - Export your Foundry project endpoint and Azure OpenAI endpoint in your local `.env` (never commit `.env` or static keys):
     ```bash
     export AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
     export AZURE_OPENAI_ENDPOINT="https://<your-foundry-account>.openai.azure.com/"
     ```
3. **Read-Only APIM AI Gateway Verification (Safe Projection):**
   ```bash
   az apim show -g <your-resource-group> -n <your-apim-name> \
     --query "{name:name,location:location,sku:sku.name,provisioningState:provisioningState}" \
     -o table
   ```

---

## Running the Live Cost Governance & Agent Lifecycle Suite

1. **Preflight Readiness Check (Keyless Foundry + APIM XML + KQL + Spec):**
   ```bash
   uv run python src/opsgrid/governance/cost_chargeback_and_lifecycle.py --check-ready
   ```
2. **Full 4-Step Live Proof:**
   ```bash
   uv run python src/opsgrid/governance/cost_chargeback_and_lifecycle.py
   ```

Expected 4-step proof stages:
- **`[1/4]` Live Tagged Metering & Chargebacks:** Runs 3 keyless completions across `GridOperations` (`gpt-4.1`), `ReliabilityEng` (`gpt-4.1-mini`), and `SafetyCompliance` (`gpt-4.1`), attaching all 5 cost-allocation headers and reconciling `100.00%` of metered USD spend with `0` unallocated tokens.
- **`[2/4]` Per-Tenant Token Quota & Daily Spend Ceiling:** Rejects missing headers with `HTTP 403 MISSING_COST_HEADERS`, emits `HTTP 200 SOFT_WARN_80PCT` at `84.0%` utilization, and hard-blocks at `106.0%` with `HTTP 429 QUOTA_EXCEEDED` and `0` extra cloud tokens spent.
- **`[3/4]` Regulated Agent Retirement Lifecycle:** Transitions `opsgrid-triage-v1` -> `opsgrid-triage-v2` across `ACTIVE` -> `DEPRECATED` (`Deprecation: true`, `Sunset`, `Link`) -> `DRAINING` (`100/0 -> 20/80 -> 0/100`, `0` in-flight sessions) -> `RETIRED` (`HTTP 410 GONE`, `rbac_revoked=true`, `archive_retained=true`).
- **`[4/4]` APIM XML, KQL, Deployments & Leak Audit:** Validates `infra/apim-token-quota-chargeback-policy.xml`, `monitoring/kql/opsgrid_chargeback_queries.kql`, live Foundry deployments via `AIProjectClient`, runs strict regex leak checks, and writes `artifacts/cost-governance-audit.json`.

---

## Exam AI-500 (Objective D3.9) Key Takeaways

1. **Mandatory Cost-Allocation Tagging:** Propagate `tenant_id`, `department`, `workflow`, `agent_role`, and `agent_version` through APIM AI Gateway headers (`X-Tenant-Id`, `X-Department`, `X-Workflow`, `X-Agent-Role`, `X-Agent-Version`) and block untagged calls at the gateway with `HTTP 403` so zero token spend goes unallocated.
2. **Gateway Token Limits & Custom Metrics:** Combine `<azure-openai-token-limit>` (per-tenant TPM) and `<azure-openai-emit-token-metric>` (4 FinOps dimensions) with KQL aggregation over `customMetrics` for `100%` reconcilable internal USD chargebacks.
3. **Two-Tier Spend Protection:** Separate an `80%` soft warning alert from a `100%` hard cutoff (`HTTP 429 QUOTA_EXCEEDED`) enforced *before* any model call fires so overrun traffic spends `0` extra cloud tokens.
4. **Regulated Agent Retirement Order:** Always announce deprecation (`Deprecation`, `Sunset`, and `Link` headers), shift traffic `100/0 -> 20/80 -> 0/100`, verify `0` in-flight sessions, then return `HTTP 410 Gone`, revoke Entra ID RBAC, and retain audit archives.
