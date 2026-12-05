# Lesson 6.8 — Debugging Production Multi-Agent Incidents: Agent Replay, Root-Cause Analysis & Postmortems

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 6 · Exam Domain 3:** Evaluate, Optimize, and Monitor Multi-Agent Solutions (**Closes Section 6 & Exam Domain 3**)  
**Exam Objectives Covered:** AI-500T00 Module 17 · Domain 3 (`D3.6` Trace correlation, workflow failures & remediation; Production incident response)

---

## What You Build in This Lesson

This kit contains the complete declarative incident replay runbook contract, signed zero-side-effect replay bundle, production Python replay debugger and live Microsoft Foundry `gpt-4.1` structured RCA engine, permanent `pytest` regression suite, blameless postmortem, and single-screen audit report for **Meridian OpsGrid**.

| File | Purpose |
|---|---|
| `architecture/incident-replay-runbook-spec.yaml` | Authoritative Module 17 + D3.6 YAML contract defining the 8-field deterministic replay bundle schema (`allow_live_side_effects: false`), Incident `INC-OPS-2026-0608` dual root causes (`STALE_MEMORY_LOOP` + `SILENT_TOOL_SCHEMA_DRIFT`), runtime kill-switch flags (`enforce_memory_ttl`, `strict_tool_schema_adapter`, `fallback_route: safe_hitl_escalation`), `4` permanent pytest tests, blameless postmortem standards, leak guard (`<= 22` lines), and 4 Exam AI-500 decision rules. |
| `artifacts/inc-0608-replay-bundle.json` | Canonical SHA-256 signed replay bundle (`bundle_sha256=8baf610bcd54...`) freezing expired Cosmos DB episodic memory (`4.18 bar`, `TTL 3600s`, post-repair ticket `CHG-88412-CLOSED`), 3 recorded `mcp_fetch_breaker_telemetry` `v2.1` responses (`asset_state: "NOMINAL_CLOSED"`, `6.45 bar`), and 3 correlated decision hops with `allow_live_side_effects: false`. |
| `ops/__init__.py` | Package marker for `ops.replay_debugger`. |
| `ops/replay_debugger.py` | End-to-end 4-step keyless Microsoft Foundry + local deterministic incident replay & remediation engine (`--check-ready` preflight probe and full live run). Includes Pydantic models (`RemediationFlags`, `ReplayStepResult`, `ReplayRunResult`, `IncidentRcaReport`), canonical SHA-256 verification, memory TTL freshness checks, strict schema adapter, pre-call regex leak guard, live keyless `gpt-4.1` structured RCA, live `pytest` execution, and 20-line audit JSON writer. |
| `tests/test_inc_0608_replay_regression.py` | Permanent 4-test `pytest` regression suite verifying (1) bundle SHA-256 integrity, zero side effects, and tamper rejection; (2) deterministic reproduction of both root causes across 3 baseline loops; (3) kill-switch loop elimination (`loop_count == 0`, `SAFE_HITL_ESCALATION`); and (4) zero privacy/secret leaks across all spec, bundle, postmortem, and audit files. |
| `docs/postmortems/INC-OPS-2026-0608-postmortem.md` | Complete blameless engineering postmortem linking correlation/trace identifiers, UTC incident timeline, both systemic root causes, containment actions, permanent CI preventative controls, and blameless review principles. |
| `artifacts/incident-replay-audit.json` | Concise 20-line single-screen audit report recording live proof metrics (`4` Foundry deployments, `0` offline side effects, `3` baseline loops -> `0` remediated loops, `599` live `gpt-4.1` tokens, `4/4` pytest pass, `0` leaks, `9.21s` runtime). |

---

## Prerequisites & Keyless Authentication Setup

1. **Python & Dependencies (`uv` recommended):**
   - Python 3.12+
   - Packages: `azure-ai-projects`, `azure-identity`, `openai`, `pydantic`, `pyyaml`, and dev dependency `pytest` (`uv add --dev pytest`).
2. **Keyless Microsoft Entra ID Authentication (Zero Static API Keys):**
   - Sign in with Azure CLI (`az login`) using an identity granted **Azure AI User** / **Cognitive Services OpenAI User** on your Microsoft Foundry project (`aif-meridian-ai500 / meridian-opsgrid-proj`).
   - Export your Microsoft Foundry project endpoint and Azure OpenAI endpoint in your local `.env` (never commit `.env` or static keys):
     ```bash
     export AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
     export AZURE_OPENAI_ENDPOINT="https://<your-foundry-account>.openai.azure.com/"
     ```

---

## Running the Live Incident Replay, Remediation & Pytest Suite

1. **Preflight Readiness Check (Keyless Foundry + Signed Bundle + Spec + Pytest):**
   ```bash
   uv run python ops/replay_debugger.py --check-ready
   ```
2. **Full 4-Step Live Suite + Verbose Pytest Regression Run:**
   ```bash
   uv run python ops/replay_debugger.py && uv run pytest tests/test_inc_0608_replay_regression.py -v
   ```

Expected 4-step proof stages:
- **`[1/4]` Deterministic Offline Replay (`0` Live Side Effects):** Validates canonical bundle SHA-256 (`8baf610bcd54`) and `allow_live_side_effects=false`, replays all 3 decision hops locally using frozen memory and tool stubs (`live_side_effects=0`), and reproduces `3` consecutive loops caused by `STALE_MEMORY_LOOP` + `SILENT_TOOL_SCHEMA_DRIFT` (`INCIDENT_REPRODUCED`).
- **`[2/4]` Structured Root-Cause Analysis (Live Foundry `gpt-4.1`):** Leak-scans the compact trace diff before any cloud call, then runs `beta.chat.completions.parse` at `temperature=0.0` into Pydantic `IncidentRcaReport` (`SEV-2`, both root causes, blast radius, kill-switch action, permanent fix).
- **`[3/4]` Automated Remediation (Kill-Switch + Schema Adapter + Safe HITL):** Enables `enforce_memory_ttl=True`, `strict_tool_schema_adapter=True`, and `fallback_route="safe_hitl_escalation"`, re-runs the exact bundle offline -> rejects stale `4.18 bar` memory, adapts `asset_state` -> `breaker_status="NOMINAL_CLOSED"` (`6.45 bar`), and drops retries to `0` loops (`REMEDIATION_VERIFIED (SAFE_HITL_ESCALATION)`).
- **`[4/4]` Permanent Pytest Suite + Postmortem + Audit JSON:** Writes `docs/postmortems/INC-OPS-2026-0608-postmortem.md`, executes `pytest` (`4/4` passed), verifies active Foundry deployments via `AIProjectClient`, runs regex leak checks (`0` leaks), writes the 20-line `artifacts/incident-replay-audit.json`, and prints `INCIDENT REPLAY AND REMEDIATION PASSED`.

---

## Exam AI-500 (Module 17 · Objective D3.6) Key Takeaways

1. **Signed Zero-Side-Effect Replay Bundles:** Capture W3C `trace_id`, `correlation_id`, `model_version`, `prompt_sha256`, `memory_snapshot`, `tool_schema_version`, `recorded_tool_responses`, and `decision_steps` with `allow_live_side_effects: false` so engineers reproduce nondeterministic failures locally without mutating live systems or overwriting evidence.
2. **End-to-End Trace Correlation:** Propagate W3C trace and correlation identifiers across every agent hop so cascading multi-agent retry loops caused by stale episodic memory or silent tool schema drift stand out immediately.
3. **Runtime Kill-Switches & Strict Schema Adapters:** Gate memory TTL freshness checks, backward-compatible tool schema adapters (`asset_state -> breaker_status`), and safe human-in-the-loop fallback routes behind runtime flags so runaway loops halt cleanly without a full redeploy.
4. **Permanent Regression Tests & Blameless Postmortems:** Never close a high-severity multi-agent incident with prose alone—lock the signed replay bundle into permanent `pytest` CI regressions and record a blameless timeline focused on missing system guardrails.
