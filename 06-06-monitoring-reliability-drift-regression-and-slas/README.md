# Lesson 6.6: Monitoring Multi-Agent Reliability, Drift, Quality Regression, Platform Availability & SLAs

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 6 / Exam Domain 3: Evaluate, Optimize, and Monitor Multi-Agent Solutions)  
**Exam Objectives:**
- **AI-500T00 Modules 13 & 14:** Distributed observability and evaluation frameworks with Microsoft Foundry
- **D3.6:** Monitor reliability (agent health, workflow failures, trace correlation, drift detection, quality regression, remediation)
- **D3.7:** Monitor solution and platform availability, performance, reliability, and SLA adherence

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/reliability-sla-drift-spec.yaml` | Declarative 46-line Exam AI-500 D3.6 + D3.7 governance contract pinning keyless Microsoft Foundry (`DefaultAzureCredential`), linked Application Insights KQL sink, `gpt-4.1` online evaluator, D3.7 platform SLAs (`>= 99.9%` availability, `0.1%` error budget, `p95 <= 4.5s`, `p99 <= 8.0s`, `HTTP 429/5xx <= 1.0%`), D3.6 agentic health KPIs (`>= 98.0%` handoffs, `<= 2.0%` tool errors, `<= 1.0%` loop aborts, `100%` W3C `trace_id` correlation), statistical drift and quality regression gates (`PSI >= 0.25`, `Z >= 3.0`, online eval floor `>= 4.0`, drop `>= 0.50`), automated canary rollback actions (`halt_canary_rollout`, `rollback_to_stable_v2`), `billed_alerts_deployed: false`, and 4 Exam AI-500 decision rules |
| `monitoring/kql/opsgrid_sla_and_drift_queries.kql` | Production 3-query KQL monitoring pack for Application Insights: (1) D3.7 platform availability, p50/p95/p99 latency, HTTP 429/5xx rate, and error-budget burn; (2) D3.6 correlated agentic health KPIs (`handoffSuccessPct`, `toolErrorPct`, `loopAbortPct`, `traceCorrPct`); (3) D3.6 rolling time-series anomaly detection via `make-series` and `series_decompose_anomalies` at `Z >= 3.0` |
| `infra/sla-drift-monitor-pack.bicep` | Production Azure Monitor `Microsoft.Insights/scheduledQueryRules@2023-03-15-preview` Bicep template targeting an existing Application Insights resource with 3 alert rules (`ai500-platform-sla-breach`, `ai500-agentic-health-degradation`, `ai500-drift-series-anomaly`), an exported `workbookContract` object, and `billedAlertsDeployed = false` (`$0` idle cost) |
| `src/opsgrid/observability/__init__.py` | Package exports for the Meridian OpsGrid reliability and drift observability module |
| `src/opsgrid/observability/reliability_drift_monitor.py` | Production 4-step D3.6/D3.7 reliability, statistical drift, live `gpt-4.1` online evaluation, and automated canary rollback monitor (`SLAGateEvaluator`, `compute_psi`, `compute_z_score`, `BehavioralDriftDetector`, `query_live_app_insights_rows`, `run_live_online_quality_eval`, `RemediationController`, `verify_bicep_monitor_pack`, `check_runtime_ready`, `run_reliability_drift_suite`) |
| `artifacts/reliability-drift-audit.json` | Single-screen 19-line verification audit confirming `16` live Application Insights KQL rows, `4` live Foundry deployments, Stable v2 `SLA_HEALTHY` (`99.94%` avail, `p95 2.18s`, `99.2%` handoff) vs. Canary v3 `SLA_BREACHED` (`98.40%` avail, `p95 6.82s`, `91.5%` handoff, `4.2%` loop aborts), drift detection (`PSI 0.002 -> 0.453`, `Z 0.44 -> 4.77`), live `gpt-4.1` online eval collapse (`5.00 -> 1.00`, `883in/248out = 1,131` tokens), automatic rollback to `stable-v2 (100%)`, `3` compiled Bicep rules (`0e/0w`), `0` leaks, and `16.47s` runtime |

---

## Prerequisites

- Python 3.12+ managed with `uv`
- Azure CLI (`az login`) with the `application-insights` extension and Bicep CLI (`az bicep version`)
- Access to a **Microsoft Foundry** project (`gpt-4.1` deployment) via keyless Microsoft Entra ID (`DefaultAzureCredential` — zero static API keys) and a linked **Application Insights** resource
- Required Python dependencies (`azure-ai-projects`, `azure-identity`, `openai`, `pydantic`, `pyyaml`):

```bash
uv pip list | grep -E "^(azure-ai-projects|azure-identity|openai|pydantic|PyYAML)"
```

---

## Step 1 — Configure Local `.env` & Verify Keyless Readiness

Keep `.env` in `.gitignore` and configure your Microsoft Foundry project endpoint and deployment name using keyless Entra ID authentication (never commit secrets or API keys):

```bash
AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
```

Run a safe read-only Application Insights KQL row-count query (projecting only table name and row count so raw resource metadata never appears in terminal logs) and run the keyless readiness probe:

```bash
az monitor app-insights query \
  --app <your-app-insights-name> \
  --resource-group <your-resource-group> \
  --analytics-query "dependencies | union requests | summarize total_rows = count()" \
  --query "{table:tables[0].name, total_rows:tables[0].rows[0][0]}" \
  --output table

uv run python src/opsgrid/observability/reliability_drift_monitor.py --check-ready
```

---

## Step 2 — Validate Bicep Monitor Pack & Run the Live 4-Step Proof

Compile the Azure Monitor scheduled query alert rules and Workbook contract template cleanly with zero errors and zero warnings:

```bash
az bicep build --file infra/sla-drift-monitor-pack.bicep --stdout > /dev/null
```

Run the 4-step live reliability, drift, quality regression, and automated rollback monitor:

```bash
uv run python src/opsgrid/observability/reliability_drift_monitor.py
```

The monitor executes all 4 stages end to end and writes `artifacts/reliability-drift-audit.json`:

1. **`[1/4]` Platform SLA & Agentic Health (D3.7 + D3.6):** Executes the read-only Application Insights KQL query (`LIVE_KQL_OK`) and evaluates both Stable v2 and Canary v3 windows through `SLAGateEvaluator` against availability (`>= 99.9%`), `0.1%` error-budget burn, p95/p99 latency (`<= 4.5s` / `<= 8.0s`), HTTP `429/5xx` (`<= 1.0%`), handoff success (`>= 98.0%`), tool errors (`<= 2.0%`), loop aborts (`<= 1.0%`), and `100%` W3C `trace_id` correlation.
2. **`[2/4]` Statistical Behavioral Drift (D3.6):** Computes tool-routing Population Stability Index (`compute_psi`) and latency/token Z-scores (`compute_z_score`) via `BehavioralDriftDetector`, separating normal variance (`PSI = 0.002, Z = 0.44`) from canary routing and latency drift (`PSI = 0.453, Z = 4.77`).
3. **`[3/4]` Live Foundry Online Evaluation & Auto-Remediation (`gpt-4.1`):** Grades sampled Meridian OpsGrid outputs using structured Pydantic parsing on keyless `gpt-4.1`, catches the canary quality collapse (`5.00 -> 1.00`, `-4.00` drop crossing the `>= 0.50` regression gate), and automatically triggers `RemediationController` (`halt_canary_rollout` + `rollback_to_stable_v2` -> `ROLLED_BACK_TO_STABLE`).
4. **`[4/4]` IaC Validation, Deployment Check & Zero-Leak Audit:** Validates `az bicep build` (`3` alert rules + Workbook contract, `0` errors / `0` warnings), verifies live Foundry deployments via `AIProjectClient`, runs the leak guard (`0` leaks), and writes the single-screen 19-line `artifacts/reliability-drift-audit.json` (`RELIABILITY, DRIFT AND SLA MONITOR PASSED`).

---

## Exam AI-500 D3.6 & D3.7 Key Takeaways

1. **Monitor Platform SLAs Beside Agentic Health KPIs:** Track `99.9%` availability, error-budget burn, p95/p99 latency, and HTTP `429/5xx` throttling (D3.7) right next to multi-agent handoff success, tool errors, and loop aborts (D3.6) because high HTTP uptime alone hides silent multi-agent failures.
2. **Correlate Every Agentic Metric with W3C `trace_id`:** Enforce `100%` trace correlation across `dependencies` and `requests` in Application Insights KQL so degraded canary releases isolate cleanly without manual log stitching.
3. **Catch Silent Drift Before Outages Hit:** Pair tool-routing Population Stability Index (`PSI >= 0.25`) with latency/token Z-scores (`Z >= 3.0`) and KQL `make-series` + `series_decompose_anomalies` because prompt regressions can shift tool routing even when average latency looks flat.
4. **Wire Live Online Evaluations Into Automated Canary Rollback:** Run scheduled online LLM-as-a-judge quality checks floored at `4.0 / 5.0` and trigger automatic rollback (`halt_canary_rollout` + `rollback_to_stable_v2`) on drops of `0.50` or more so silent quality regressions never become prolonged incidents.
