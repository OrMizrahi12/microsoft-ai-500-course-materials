# Lesson 5.7: Composable Agent Middleware (Logging, Auth, Exceptions) & Multi-Level Caching

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 5 / Exam Domain 2)  
**Exam Objectives:**
- **AI-500T00 Module 15:** Performance & cost optimization
- **D2.19:** Implement reusable middleware (logging, authorization, exception handling)
- **D2.14:** Design and implement a multi-level caching strategy (prompt caching, semantic caching, exact response/tool caching, tenant isolation, invalidation)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/middleware-caching-spec.yaml` | Declarative 56-line contract fixing runtime bindings (`agent-framework-core==1.26.0`, keyless Foundry `gpt-4.1`, `text-embedding-3-large` 3,072 dims, APIM `BasicV2`, Managed Redis IaC), outer-to-inner middleware onion order (`CorrelationLoggingMiddleware` -> `TenantRbacAuthMiddleware` -> `NormalizedExceptionMiddleware` -> `MultiLevelCacheMiddleware`), the 3-layer caching matrix, and 4 Exam AI-500 D2.19 + D2.14 rules |
| `infra/apim-semantic-cache-policy.xml` | Production 53-line Azure API Management AI Gateway policy extracting `X-Tenant-Id`, `X-Agent-Role`, and `X-Policy-Ver`, blocking missing tenant headers with HTTP `403`, configuring `<azure-openai-semantic-cache-lookup score-threshold="0.05" embeddings-backend-auth="system-assigned">` (APIM's score is a distance: lower is stricter; the in-code cache below uses cosine similarity ≥ 0.92, where higher is stricter)`` with 3 `<vary-by>` partition headers, storing responses for `300` seconds, and returning normalized HTTP `503` `<on-error>` JSON |
| `infra/managed-redis-semantic-cache.bicep` | Production 61-line Bicep IaC provisioning `Microsoft.Cache/redisEnterprise@2025-04-01` (`Balanced_B0`, TLS 1.2, high availability), `EnterpriseCluster` + `NoEviction`, `accessKeysAuthentication: 'Disabled'`, `RediSearch` vector module, and keyless Entra ID `accessPolicyAssignments` for APIM (validated via `az bicep build` with `0` errors / `0` warnings; `billed_redis_deployed: false`) |
| `src/opsgrid/orchestration/__init__.py` | Package initializer exporting the composable middleware classes, caching engine, and verification suite |
| `src/opsgrid/orchestration/middleware_caching_pipeline.py` | Production 940-line suite implementing `scan_text_for_leaks`, `save_checked_json`, `RequestIdentity`, `NormalizedErrorEnvelope`, `CorrelationLoggingMiddleware` (`AgentMiddleware`), `TenantRbacAuthMiddleware` (`MiddlewareTermination`), `NormalizedExceptionMiddleware`, `ExactToolCacheMiddleware` (`FunctionMiddleware` with `MUTATING_TOOLS` write bypass and `v1 -> v2` version invalidation), `TenantSemanticCache` (`text-embedding-3-large` 3,072 dims, `0.92` cosine threshold, tenant/role/version partition key), `run_prompt_prefix_cache_benchmark` (`gpt-4.1` cold/warm/anti-pattern), and the live 4-stage proof runner |
| `artifacts/middleware-caching-audit.json` | Single-screen 21-line verification artifact proving all 4 live stages (`14.57s` suite runtime, `0` tokens on auth denial, normalized `DOWNSTREAM_TIMEOUT` with `0` traces, `417` live agent tokens, `gpt-4.1` cold `0/1891` `2.86s` -> warm `1664/1891` `88.0%` `1.0s` / anti-pattern `0`, East semantic HIT `cos=0.9625` `0.17ms` / West isolated MISS, exact tool `READ HIT (0.05ms) \| WRITE BYPASS (2/2) \| v1->v2`, Bicep `0 err/0 warn`, `billed_redis_deployed: false`, `0` leaks) |

---

## Prerequisites

- Python 3.12+ managed with `uv` and required packages installed:
  - `agent-framework-core==1.26.0`
  - `agent-framework-foundry==1.16.2`
  - `openai==3.63.0`
  - `azure-identity==1.27.1`
  - `pydantic==2.14.4`
  - `pyyaml==6.0.4`
  - `python-dotenv`
- Azure CLI (`az login`) with Bicep CLI installed (`az bicep version`) and access to:
  - A **Microsoft Foundry** project accessible via keyless Microsoft Entra ID (`DefaultAzureCredential`) hosting `gpt-4.1` and `text-embedding-3-large`
  - An **Azure API Management** (`BasicV2` or higher) AI Gateway instance (optional for local verification; required for gateway policy deployment)

---

## Step 1 — Configure Local `.env` (Keyless Entra ID — Never Commit Secrets)

Configure your gitignored `.env` locally (replace placeholders with your own values; zero static API keys are needed):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_OPENAI_ENDPOINT="https://<your-foundry-account>.openai.azure.com/"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
FOUNDRY_EMBEDDING_MODEL="text-embedding-3-large"
```

Verify your live Azure API Management gateway (selecting only non-secret fields) and Python runtime:

```bash
az apim show \
  -n "<your-apim-name>" \
  -g "<your-resource-group>" \
  --query "{name:name, location:location, sku:sku.name, state:provisioningState}" \
  -o table

uv run python -c "import agent_framework, openai, pydantic, yaml; print('agent-framework:', agent_framework.__version__, '| openai:', openai.__version__, '| pydantic:', pydantic.__version__); print('D2.19 + D2.14 MIDDLEWARE & CACHING RUNTIME READY')"
```

---

## Step 2 — Validate Managed Redis Bicep IaC (Zero Idle Cost)

Compile the Azure Managed Redis (`RediSearch`) Bicep template offline without provisioning billed resources:

```bash
az bicep build --file infra/managed-redis-semantic-cache.bicep --stdout > /dev/null
```

Expected result: exit code `0`, `0` errors, `0` warnings.

---

## Step 3 — Run the Live 4-Stage Middleware & Multi-Level Caching Suite

```bash
az bicep build --file infra/managed-redis-semantic-cache.bicep --stdout > /dev/null && \
  uv run python src/opsgrid/orchestration/middleware_caching_pipeline.py
```

The runner executes all 4 live checks end to end and writes `artifacts/middleware-caching-audit.json`:
1. **`[1/4]` Middleware:** Blocks unauthorized `unprivileged-viewer` via `MiddlewareTermination("AUTH_DENIED")` with `0` tokens spent while logging `correlation_id` in `CorrelationLoggingMiddleware`'s `finally` block; runs authorized `grid-operator` against live Foundry `gpt-4.1` + `get_substation_telemetry`; catches an injected `TimeoutError`, strips internal paths/stack traces, and returns a retryable `NormalizedErrorEnvelope` (`DOWNSTREAM_TIMEOUT`, `retry_after_sec=5`).
2. **`[2/4]` Prompt Cache:** Sends a `>= 1,024`-token static SOP prefix (`1,891` prompt tokens) with a deterministic `prompt_cache_key` to live Foundry `gpt-4.1`, proving Cold (`0` cached) -> Warm (`1,664 / 1,891`, `88.0%`, latency `2.86s -> 1.0s`) -> Anti-pattern (prepending a dynamic UTC timestamp at line 1 drops cached tokens back to `0`).
3. **`[3/4]` Sem + Exact:** Embeds live queries with `text-embedding-3-large` (`3,072` dims), proving East paraphrased query HIT (`cosine >= 0.92`, `0` chat tokens) and West identical query strict tenant MISS (`grid-ops-west|grid-operator|v1`); proves exact tool caching accelerates read-only `get_substation_telemetry`, bypasses mutating `create_itsm_dispatch_ticket`, and evicts cleanly on `policy_version` bump `v1 -> v2`.
4. **`[4/4]` Bicep+Audit:** Confirms APIM XML (`3` `<vary-by>` partition headers), `az bicep build` (`0` errors / `0` warnings, `billed_redis_deployed: false`), and writes leak-checked 21-line `artifacts/middleware-caching-audit.json` (`0` leaks).

---

## Exam AI-500 D2.19 & D2.14 Quick Rules

1. **Middleware Onion Order (Outside -> In):** Compose `CorrelationLoggingMiddleware` -> `TenantRbacAuthMiddleware` -> `NormalizedExceptionMiddleware` -> `MultiLevelCacheMiddleware` so denied requests still emit correlation audit logs in `finally` while spending `0` LLM tokens, and raw stack traces never escape to callers.
2. **Prompt Prefix KV Cache Discipline:** Pin at least `1,024` static system/SOP tokens at the top with a deterministic `prompt_cache_key` and move dynamic variables to the user turn; a single changing timestamp at line 1 invalidates the entire prefix cache.
3. **Tenant-Partitioned Semantic Caching:** Partition embedding lookup (both in Python and in APIM `<azure-openai-semantic-cache-lookup>` `<vary-by>` elements) by `tenant_id`, `agent_role`, and `policy_version` so cross-tenant data leakage stays impossible.
4. **Versioned Exact Tool Caching & Write Bypass:** Cache only idempotent read tools with deterministic SHA-256 keys, bounded TTL, and `policy_version` invalidation (`v1 -> v2`); mutating write tools (`create_itsm_dispatch_ticket`) must always bypass caching.
