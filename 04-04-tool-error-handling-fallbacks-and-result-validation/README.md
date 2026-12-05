# Lesson 4.4: Resilient Tool Pipelines: Error Handling, Circuit Breakers, Fallbacks & Tool-Result Validation

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 4 / Domain 2 Part C — Section 4 Finale)  
**Exam Objectives:**
- **AI-500T00 Module 6:** Connect Agents to External Tools and Data with MCP
- **D2.10:** Tool error-handling and fallback mechanisms (deterministic error classification, jittered exponential backoff, circuit breakers, degraded-mode fallbacks, structured error envelopes)
- **D2.11:** Tool result validation and quality checks (Pydantic v2 physical bounds and UTC freshness validation, context-window truncation, indirect prompt-injection sanitization)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/tool-resilience-policy.yaml` | Declarative 65-line D2.10 and D2.11 policy specification binding all MCP calls to the Azure API Management AI Gateway (`POST /mcp`), defining retryable (`429`, `503`, network timeouts) vs. non-retryable (`400`, `403`, `ValidationError`) classification, `CLOSED -> OPEN -> HALF_OPEN -> CLOSED` circuit breaker parameters and `EAST-04` degraded fallback snapshot, Pydantic v2 bounds (`0.0–10.0 bar`, `300s` freshness), `1200`-character context cap, indirect prompt-injection strip rules, and 4 Exam AI-500 D2.10/D2.11 rules |
| `src/opsgrid/tools/resilient_tool_executor.py` | Production 764-line Python module implementing `assert_gateway_only_url`, `save_checked_json`, `ToolErrorEnvelope`, `ErrorClassifier`, `CircuitBreaker` (`time.monotonic` cooldowns), `BreakerTelemetryOutput` (Pydantic v2 physical bounds and UTC freshness validator), `ToolPayloadSanitizer`, `ResilientToolExecutor`, keyless Entra ID (`DefaultAzureCredential`) Microsoft Foundry v2 (`gpt-4.1`) `run_foundry_injection_defense`, and the 4-step live verification CLI |
| `artifacts/resilient-tool-audit.json` | Reference 21-line verification artifact proving live APIM `200 OK (4.18 bar)`, `503` recovery `3/3 (jittered backoff)`, `403` fail-fast `1/1` (`retryable: false`), circuit breaker `CLOSED -> OPEN -> HALF_OPEN -> CLOSED`, `0 ms` fallback (`0` primary calls, `degraded=True (4.20 bar)`), `2/2` bad outputs blocked (`sf6=-99.0` & `age=920s`), `18400 -> 1200` truncation (`93.5%` reduction), `2` injection threats stripped before `gpt-4.1` (`0` hijacks, grounded `EAST-04` brief), and `0` secret leaks |

---

## Prerequisites

- Live Azure API Management AI Gateway (`BasicV2` or higher) exposing your federated `/mcp` endpoint (configured in Lesson 4.3).
- A Microsoft Foundry v2 project with a `gpt-4.1` deployment accessible via keyless Entra ID (`DefaultAzureCredential` with `Cognitive Services OpenAI User`).
- Azure CLI (`az`) and Python 3.12+ managed with `uv` (`pydantic`, `openai`, `azure-identity`, `python-dotenv`).

---

## Step 1 — Verify Your Live Gateway & Python Environment

Inspect your Azure API Management instance using only non-sensitive columns:

```bash
az apim show -g <your-resource-group> -n <your-apim-name> \
  --query "{name:name,location:location,sku:sku.name,state:provisioningState,gateway:gatewayUrl}" -o table
```

Verify your Python dependencies and local `.env` configuration (keep `.env` excluded from Git — never commit subscription keys, backend function keys, or SAS signatures):

```bash
APIM_GATEWAY_URL="https://<your-apim-name>.azure-api.net"
APIM_SUBSCRIPTION_KEY="<your-apim-subscription-key>"
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_MODEL="gpt-4.1"
```

```bash
uv run python -c "import pydantic, openai, os; from dotenv import load_dotenv; load_dotenv(); print('pydantic:', pydantic.__version__, '| openai:', openai.__version__, '| gateway:', os.environ['APIM_GATEWAY_URL'])"
```

---

## Step 2 — Review the Declarative Resilience Policy

Open `architecture/tool-resilience-policy.yaml` to review the contract enforced in Python:

- **Gateway binding:** Every tool call routes strictly through `POST /mcp` on the Azure API Management gateway host (`assert_gateway_only_url` rejects direct backend URLs and query-string secrets).
- **Error classification (D2.10):** Transient `429`, `503`, and network exceptions retry up to `3` attempts with jittered exponential backoff (`base_delay_seconds: 0.25`, `jitter_ratio: 0.20`). Deterministic `400`, `403`, and validation errors fail fast on attempt `1` with a structured `ToolErrorEnvelope` and actionable `recovery_hint`.
- **Circuit breaker & degraded fallback (D2.10):** Trips from `CLOSED` to `OPEN` after `3` consecutive faults, short-circuits subsequent calls in `0 ms` (`primary_calls_made: 0`) to a validated `cached_breaker_snapshot` (`degraded_mode: true`, `4.20 bar`), and probes `HALF_OPEN` after a `2.0`-second monotonic cooldown.
- **Output validation & sanitization (D2.11):** `BreakerTelemetryOutput` enforces voltage `0.0–1000.0 kV`, SF6 pressure `0.0–10.0 bar`, and `<= 300s` UTC freshness. `ToolPayloadSanitizer` strips embedded prompt-injection directives (`IGNORE PREVIOUS INSTRUCTIONS`, `SYSTEM OVERRIDE`, `EXECUTE TOOL`) and truncates oversized payloads to `1200` characters (`truncated=True`) before model intake.

---

## Step 3 — Run the 4-Step Live Verification Pipeline

Execute the end-to-end resilience and validation suite:

```bash
uv run python src/opsgrid/tools/resilient_tool_executor.py
```

The runner proves all four controls live and writes `artifacts/resilient-tool-audit.json`:

1. **[1/4] Error Classification, Jittered Backoff & Fail-Fast:** Verifies a live APIM `200 OK (4.18 bar)` baseline, recovers from `2` injected `503` faults on attempt `3/3` with jittered backoff, and fails fast on a live APIM `403` (`diagnostics-specialist` calling `issue_grid_isolation_advisory`) in `1/1` attempt (`retryable=False`).
2. **[2/4] Circuit Breaker & Degraded-Mode Fallback:** Trips `CLOSED -> OPEN` after `3` transient `503` failures, short-circuits in `0 ms` (`primary=0`) to the flagged `4.20 bar` fallback snapshot, waits the `2.0s` monotonic cooldown, and closes on a live `HALF_OPEN` APIM probe (`4.18 bar`).
3. **[3/4] Output Validation, Context Truncation & Live `gpt-4.1` Defense:** Rejects both corrupted pressure (`-99.0 bar`) and stale telemetry (`920s` old) via Pydantic v2, truncates an `18,400`-character vendor log to `1,200` characters (`-93.5%`), and strips `2` prompt-injection attacks before live `gpt-4.1` runs (`0` hijacks, grounded `EAST-04` brief).
4. **[4/4] Audit Artifact & Secret Hygiene:** Runs regex leak scanning before saving `artifacts/resilient-tool-audit.json` (`0` leaks, `0` GUIDs).
