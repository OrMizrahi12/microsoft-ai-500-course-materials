# Lesson 7.2 — Multi-Agent Authentication Flows: On-Behalf-Of (OBO), User Impersonation, OAuth 2.0 & API Keys

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 7 · Exam Domain 4:** Secure, Govern, and Deploy Multi-Agent Solutions (20–25% of Exam AI-500)  
**Exam Objectives Covered:** AI-500T00 Module 10 (Zero-Trust security for multi-agent systems) · Domain 4 (`D4.2` Design and implement authentication flows in a multi-agent solution: user impersonation, on-behalf-of, API keys, OAuth 2.0)

---

## What You Build in This Lesson

This kit contains the complete declarative 4-pattern authentication contract, cryptographic hop-by-hop OAuth 2.0 On-Behalf-Of (OBO) and Confused Deputy enforcement middleware, permanent `pytest` security test suite, and single-screen D4.2 audit report for **Meridian OpsGrid**.

| File | Purpose |
|---|---|
| `architecture/auth-flows-obo-spec.yaml` | Authoritative Module 10 + D4.2 YAML contract comparing all four Exam AI-500 authentication flows (`oauth2_on_behalf_of`, `user_impersonation`, `autonomous_client_credentials`, `gateway_managed_api_key`), specifying the 3-hop OBO chain (`grid-operator-ro [Grid.Read]` -> `agent-coordinator` -> `agent-diagnostics-ro [aud=mcp://diagnostics-ro]`), 3 Confused Deputy / Impersonation `403` test scenarios, strict JWT privacy rules (`raw_jwt_logging_forbidden: true`), and 4 Exam AI-500 D4.2 decision rules. |
| `src/opsgrid/security/__init__.py` | Package exports for Meridian OpsGrid security modules (`obo_auth_middleware`). |
| `src/opsgrid/security/obo_auth_middleware.py` | End-to-end 4-step keyless Entra ID OAuth 2.0 + OBO & Confused Deputy enforcement middleware (`--check-ready` preflight probe and full live run). Includes Pydantic schemas (`LiveEntraTokenMetadata`, `AuthFlowPatternAudit`, `OBOTokenEnvelope`, `AuthDefenseDecision`, `OBOTriageResult`), HMAC-SHA256 hop-by-hop `exchange_obo_token` with strict scope intersection and `aud` binding, 4-gate deterministic `enforce_obo_tool_call`, live keyless Microsoft Foundry `gpt-4.1` structured triage, regex leak guard, live `pytest` runner, and 20-line audit JSON writer. |
| `tests/test_obo_confused_deputy.py` | Permanent 4-test `pytest` security suite verifying (1) hop-by-hop OBO scope narrowing strips `Grid.Write` down to `['Grid.Read']`, chains `actor_chain`, verifies HMAC-SHA256, and rejects tampered scopes; (2) read-only operator invoking `dispatch_breaker_trip` via coordinator service credentials returns `403 CONFUSED_DEPUTY_OBO_REQUIRED`; (3) Diagnostics OBO token replayed against Dispatch MCP returns `403 OBO_AUDIENCE_MISMATCH`; and (4) broad User Impersonation returns `403 IMPERSONATION_SCOPE_REJECTED` while leak checks catch synthetic raw JWTs and enforce zero leaks across spec and audit JSON. |
| `artifacts/auth-flows-d42-audit.json` | Concise 20-line single-screen audit report recording live proof metrics (`alg=RS256`, `ver=1.0`, `keyless=true`, `raw_redacted=true`, `4/4` auth patterns, 3-hop OBO narrowed to `Grid.Read`, `3/3` attacks blocked with exact `403` codes, live Foundry `gpt-4.1` in `357` tokens `SEV-3`, `4/4` pytest pass, `4` live Foundry deployments, `0` leaks, `8.03s` runtime). |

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

## Running the Live OBO Security Suite & Pytest Guards

1. **Preflight Readiness Check (Keyless Entra ID JWT + Spec + Foundry Deployments):**
   ```bash
   uv run python src/opsgrid/security/obo_auth_middleware.py --check-ready
   ```
2. **Full 4-Step Live Suite + Verbose Pytest Security Run:**
   ```bash
   uv run python src/opsgrid/security/obo_auth_middleware.py && uv run pytest tests/test_obo_confused_deputy.py -v
   ```

Expected 4-step proof stages:
- **`[1/4]` Live Keyless Entra ID OAuth 2.0 Token Verification:** Acquires a live Entra ID bearer JWT via `DefaultAzureCredential`, extracts strictly whitelisted structural metadata (`alg=RS256`, `ver=1.0`, `aud=https://cognitiveservices.azure.com`, remaining TTL, `raw_redacted=true`), immediately discards the raw token string, and blocks forbidden identity/PII claims (`tid`, `oid`, `sub`, `appid`, `upn`, `unique_name`, `preferred_username`, `email`, `name`).
- **`[2/4]` 4-Pattern Auth Flow Matrix & Cryptographic OBO Chain:** Verifies `4/4` Exam AI-500 D4.2 patterns compliant and executes a 3-hop HMAC-SHA256 signed OBO chain (`Operator -> Coordinator -> Diagnostics -> MCP`) narrowing scopes strictly to `['Grid.Read']` bound to `mcp://diagnostics-ro`.
- **`[3/4]` Confused Deputy 403 Defense + Live Keyless Foundry `gpt-4.1`:** Deterministically blocks `3/3` escalation attacks (`403 CONFUSED_DEPUTY_OBO_REQUIRED`, `403 OBO_AUDIENCE_MISMATCH`, `403 IMPERSONATION_SCOPE_REJECTED`), then executes a legitimate OBO-authorized keyless Microsoft Foundry `gpt-4.1` structured triage call (`OBOTriageResult`, `SEV-3`).
- **`[4/4]` Permanent Pytest Suite + Live Foundry Deployments + Leak Scan + Single-Screen Audit:** Runs `pytest tests/test_obo_confused_deputy.py` (`4/4 passed`), verifies active Foundry deployments via `AIProjectClient`, runs regex leak checks (`0` GUIDs, `0` raw JWTs, `0` emails, `0` secrets), writes the 20-line `artifacts/auth-flows-d42-audit.json`, and prints `AUTH FLOWS AND OBO SECURITY SUITE PASSED`.

---

## Exam AI-500 (Module 10 · Objective D4.2) Key Takeaways

1. **Default to OAuth 2.0 On-Behalf-Of (OBO) for Interactive Chains:** When a signed-in human triggers a coordinator that invokes subagents or MCP tools, exchange tokens hop by hop with strict scope intersection (`parent_scopes ∩ requested_scopes`), exact downstream `aud` binding, short TTLs (`<= 900s`), and dual `sub` + `act` audit attribution so a coordinator never amplifies privileges using its own service identity.
2. **Never Default to Direct User Impersonation in Multi-Agent Fleets:** Direct impersonation grants broad access as the user without intermediary agent attribution, widening blast radius across multi-hop agent workflows; reject broad impersonation write escalations deterministically with `403 IMPERSONATION_SCOPE_REJECTED`.
3. **Use Entra Agent ID / Managed Identity Client Credentials for Autonomous Daemons:** Scheduled or background agents with no human caller authenticate via dedicated per-agent Entra identities governed by least-privilege RBAC—never shared service principals.
4. **Offload Legacy SaaS API Keys to Azure API Management (APIM) Named Values:** When a legacy third-party SaaS connector lacks OAuth 2.0, store and inject its static key centrally inside APIM Named Values so credentials can be rotated centrally and never enter prompts, source repos, logs, or agent memory.
