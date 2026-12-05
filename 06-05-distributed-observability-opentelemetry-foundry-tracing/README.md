# Lesson 6.5: Distributed Observability in Microsoft Foundry with OpenTelemetry, Correlation IDs & Alerts

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 6 / Exam Domain 3: Evaluate, Optimize, and Monitor Multi-Agent Solutions)  
**Exam Objectives:**
- **AI-500T00 Module 13:** Distributed observability with OpenTelemetry
- **D3.10:** Implement tracing in Foundry (tokens, prompts, correlation IDs, alerting, execution tracking)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/opentelemetry-tracing-spec.yaml` | Declarative 54-line Exam AI-500 D3.10 distributed observability contract pinning keyless Microsoft Foundry (`DefaultAzureCredential`), linked Application Insights (`AzureMonitorTraceExporter`), all 5 OpenTelemetry GenAI semantic attributes (`gen_ai.system`, `gen_ai.request.model`, `gen_ai.operation.name`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`) with `capture_message_content: scrubbed_only`, 4-hop W3C `traceparent` + `opsgrid.correlation_id` propagation (`Coordinator -> Subagent -> MCP -> A2A`), in-process `PiiRedactingSpanProcessor`, 3 Azure Monitor alert rules (`trace_failure_rate > 5%`, `runaway_tokens > 10000`, `loop_iterations >= 4`), zero-leak audit cap (`<= 22` lines), and 4 Exam AI-500 D3.10 decision rules |
| `infra/otel-alert-rules.bicep` | Production Azure Monitor `Microsoft.Insights/scheduledQueryRules@2023-03-15-preview` Bicep template targeting an existing Application Insights component with 3 KQL queries and 3 alert rules (`ai500-trace-failure-spike`, `ai500-runaway-token-spike`, `ai500-elevated-loop-count`) and `billedAlertsDeployed = false` (`$0` idle cost) |
| `src/opsgrid/observability/__init__.py` | Package exports for the Meridian OpsGrid observability module (`PiiRedactingSpanProcessor`, `TraceMetricsSummary`, `AlertRuleEvaluator`, `check_runtime_ready`, `run_distributed_tracing_suite`) |
| `src/opsgrid/observability/otel_distributed_tracing.py` | Production OpenTelemetry distributed tracing and alerting suite implementing all 4 live D3.10 proof stages: 4-hop W3C `traceparent` + correlation ID waterfall with live keyless `gpt-4.1`, `PiiRedactingSpanProcessor` rebuilding clean `ReadableSpan` clones in `on_end` before export, live `AzureMonitorTraceExporter` flush to Application Insights + `AlertRuleEvaluator` + `az bicep build` validation, and zero-leak 19-line audit emission |
| `artifacts/otel-tracing-audit.json` | Single-screen 19-line verification audit confirming `4/4` unified W3C hops under one `trace_id`, live `gpt-4.1` (`79` input + `44` output = `123` tokens), `5/5` GenAI semantic attributes, `3/3` PII classes scrubbed (`0` leaked), live `AzureMonitorTraceExporter` `SUCCESS` (`4` spans), `0/3` healthy vs. `3/3` runaway alerts, `3` compiled Bicep rules (`0` errors / `0` warnings), `4` live Foundry deployments, `0` leaks, and `9.33s` runtime |

---

## Prerequisites

- Python 3.12+ managed with `uv`
- Azure CLI (`az login`) with Bicep CLI installed (`az bicep version`)
- Access to a **Microsoft Foundry** project (`gpt-4.1` deployment) via keyless Microsoft Entra ID (`DefaultAzureCredential` — zero static API keys) and a linked **Application Insights** component
- Install OpenTelemetry & Azure Monitor packages:

```bash
uv add azure-monitor-opentelemetry
```

Verify installed versions:

```bash
uv pip list | grep -E "^(azure-monitor-opentelemetry|opentelemetry|azure-ai-projects|azure-identity|openai|pydantic)"
```

---

## Step 1 — Configure Local `.env` (Never Commit Secrets)

Keep `.env` in `.gitignore` and configure your Microsoft Foundry project endpoint and Application Insights connection string using placeholders (never commit real connection strings or keys):

```bash
AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
APPLICATIONINSIGHTS_CONNECTION_STRING="InstrumentationKey=<your-key>;IngestionEndpoint=https://<your-region>.in.applicationinsights.azure.com/;LiveEndpoint=https://<your-region>.livediagnostics.monitor.azure.com/"
```

Run the read-only Application Insights status check (projecting only safe metadata so no secret is printed) and the keyless readiness probe:

```bash
az monitor app-insights component show \
  --app <your-app-insights-name> \
  --resource-group <your-resource-group> \
  --query '{name:name,location:location,provisioningState:provisioningState}' \
  --output table

uv run python src/opsgrid/observability/otel_distributed_tracing.py --check-ready
```

---

## Step 2 — Validate Bicep Alert Rules & Run the Live Distributed Tracing Suite

Compile the Azure Monitor scheduled query alert rules template cleanly with zero errors and zero warnings:

```bash
az bicep build --file infra/otel-alert-rules.bicep --stdout > /dev/null
```

Run the 4-step live OpenTelemetry distributed tracing and alerting proof:

```bash
uv run python src/opsgrid/observability/otel_distributed_tracing.py
```

The suite executes all 4 stages end to end and writes `artifacts/otel-tracing-audit.json`:

1. **`[1/4]` W3C Trace:** Initializes a real `TracerProvider` with `PiiRedactingSpanProcessor`, propagates W3C `traceparent` (`TraceContextTextMapPropagator`) and `opsgrid.correlation_id` across 4 hops (`coordinator.dispatch_incident -> subagent.sf6_diagnostics [live gpt-4.1] -> mcp.get_substation_telemetry -> a2a.vendor_partner_verify`), and asserts `4/4` unified hops under one 32-hex `trace_id` with an intact parent-child `span_id` chain.
2. **`[2/4]` GenAI+PII:** Attaches synthetic operator PII (name, synthetic email, phone) pre-export to the subagent span attribute and event, verifies `PiiRedactingSpanProcessor` clones a clean `ReadableSpan` in `on_end` replacing `3/3` PII classes with `[REDACTED_NAME]`, `[REDACTED_EMAIL]`, and `[REDACTED_PHONE]` (`0` leaked), and confirms all `5/5` required `gen_ai.*` attributes remain intact.
3. **`[3/4]` Export+IaC:** Flushes all `4` scrubbed spans to live Application Insights via `AzureMonitorTraceExporter` (`SUCCESS`), verifies `AlertRuleEvaluator` returns `0/3` fired on the healthy live trace vs. `3/3` fired on a synthetic runaway trace (`14,200` tokens, `5` loops, `12.5%` failure rate), and runs `az bicep build` (`0` errors, `0` warnings, `3` alert rules).
4. **`[4/4]` Audit:** Verifies live keyless `AIProjectClient` deployments, runs the regex leak guard (`0` leaks), and writes the single-screen 19-line `artifacts/otel-tracing-audit.json` (`OPENTELEMETRY DISTRIBUTED TRACING PASSED`).

---

## Exam AI-500 D3.10 Key Takeaways

1. **Propagate W3C `traceparent` & Correlation IDs Across Every Hop:** Inject and extract `TraceContextTextMapPropagator` headers plus a business correlation ID across Coordinator, Subagent, MCP, and A2A boundaries so distributed execution traces never break into isolated logs.
2. **Emit OpenTelemetry GenAI Semantic Attributes:** Record `gen_ai.system`, `gen_ai.request.model`, `gen_ai.operation.name`, `gen_ai.usage.input_tokens`, and `gen_ai.usage.output_tokens` so Microsoft Foundry and Application Insights can aggregate latency, reliability, and token spend by workflow and model.
3. **Scrub PII In-Process Before Export:** Implement a custom `SpanProcessor` that clones scrubbed `ReadableSpan` records inside `on_end` before spans leave the Python runtime; filtering downstream in Log Analytics already leaks sensitive prompt content onto the wire.
4. **Codify Azure Monitor KQL Alerts in Bicep:** Tie `Microsoft.Insights/scheduledQueryRules` KQL queries directly to OpenTelemetry custom dimensions (`trace_failure_rate > 5%`, `runaway_tokens > 10000`, `loop_iterations >= 4`) in version-controlled Bicep so monitoring promotes consistently across environments.
