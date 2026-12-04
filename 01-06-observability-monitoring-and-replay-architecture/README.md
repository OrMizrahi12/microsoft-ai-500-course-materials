# Lesson 1.6 — Cross-Service Observability, Replay Capture, Drift Detection & Automated Remediation

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Domain 1 Objectives Covered (Closes Domain 1 — 15/15):**
- **D1.13:** Specify observability components, including cross-service trace correlation, structured logging of agent reasoning paths, and agent replay capture for reproducible debugging.
- **D1.14:** Specify monitoring components, including cross-agent coordination tracking, behavioral drift and quality regression detection, and automated remediation for agent failure patterns.

## Included Files

- [`architecture/telemetry-contract.json`](architecture/telemetry-contract.json) — Machine-readable observability, replay capture, and monitoring contract targeting Application Insights, Log Analytics, and Microsoft Foundry Tracing via `azure-monitor-opentelemetry` with keyless `DefaultAzureCredential` (Microsoft Entra ID RBAC):
  - **Cross-service trace correlation (`D1.13`):** W3C Trace Context (`traceparent`, `tracestate`, `opsgrid.correlation_id`) propagated across all Meridian OpsGrid services (`coordinator_agent`, `triage_classifier`, `diagnostics_agent`, `apim_mcp_gateway`, `a2a_vendor_partner`, `cosmos_db_foundry_iq`, `compliance_auditor_agent`) and all six OpenTelemetry GenAI semantic conventions (`gen_ai.system`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.agent.name`, `gen_ai.tool.name`).
  - **Structured reasoning-path logs & offline replay capture (`D1.13`):** PII-redacted JSON logging (`decision_rationale`, `prompt_version_sha`, `tool_args_hash`, `memory_snapshot_digest`, `confidence_score`) paired with a 90-day immutable Azure Blob WORM replay bundle contract (`deterministic_offline_replay: true`, `allow_live_side_effects_during_replay: false`).
  - **Coordination SLIs, drift thresholds & automated remediation (`D1.14`):** Handoff p95 latency, loop-abort rate, tool failure rate, max orchestration hops, drift thresholds, and four cooldown-guarded remediation playbooks (`ROLLBACK_PROMPT_VERSION`, `TRIP_CIRCUIT_BREAKER`, `SHIFT_TRAFFIC_FALLBACK_MODEL`, `ESCALATE_HITL_ONLY`).
- [`src/opsgrid/verify_observability_contract.py`](src/opsgrid/verify_observability_contract.py) — Pydantic v2 contract validator (verifying parity with Lesson 1.3 `architecture/agent-contracts.yaml`), 5-hop correlated W3C trace and offline replay bundle generator (with regex privacy guard), post-rollout drift evaluator, and live keyless Microsoft Foundry v2 (`AIProjectClient` + `DefaultAzureCredential` + `responses.parse`) remediation planner check.
- [`artifacts/sample-replay-bundle.json`](artifacts/sample-replay-bundle.json) — Deterministic, PII-redacted 5-hop W3C Agent Replay Bundle (`allow_live_side_effects: false`, `pii_redacted: true`) with parent-linked spans and recorded deterministic tool stubs (`read_telemetry_snapshot`, `mcp_fetch_breaker_state`).

## How to Run Locally

1. Place these files inside your `meridian-opsgrid` workspace (building on Lessons 1.3–1.5, including `architecture/agent-contracts.yaml` and `src/opsgrid/validate_contracts.py`).
2. Ensure you are authenticated to Azure via Microsoft Entra ID (`az login`) with your Microsoft Foundry project endpoint configured in `.env` (`AZURE_AI_PROJECT_ENDPOINT` and `FOUNDRY_MODEL_DEPLOYMENT`, e.g., `gpt-4.1`). No API keys are stored on disk.
3. Run the verifier:

```bash
uv run python src/opsgrid/verify_observability_contract.py
```

### Expected Result
- **`[1/3] Observability & Replay Bundle (D1.13)`:** Validates the telemetry contract, confirms Application Insights Entra ID OTel sink and 5-hop W3C trace correlation, and writes `artifacts/sample-replay-bundle.json` (PII-redacted, offline).
- **`[2/3] Drift & Regression -> Automated Remediation (D1.14)`:** Flags three simulated post-rollout breaches (`groundedness_regression`, `coordination_loop_storm`, `token_cost_runaway`) and maps them to `ROLLBACK_PROMPT_VERSION`, `TRIP_CIRCUIT_BREAKER`, and `SHIFT_TRAFFIC_FALLBACK_MODEL` while keeping `ESCALATE_HITL_ONLY` on standby.
- **`[3/3] Live Foundry v2 Remediation Plan`:** Authenticates keylessly via `DefaultAzureCredential`, validates the structured `FoundryRemediationPlan` response, and prints `OBSERVABILITY & REMEDIATION CONTRACT PASSED`.
