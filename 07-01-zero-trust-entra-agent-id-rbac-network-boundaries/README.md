# Lesson 7.1 — Zero Trust Multi-Agent Security: Microsoft Entra Agent ID, RBAC, Network Boundaries & Lateral Movement

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 7 · Exam Domain 4:** Secure, Govern, and Deploy Multi-Agent Solutions (**Launches Section 7 & Exam Domain 4 — 20–25% of Exam AI-500**)  
**Exam Objectives Covered:** AI-500T00 Module 10 · Domain 4 (`D4.1` Specify and implement resource access: identity-based access, network boundaries, access control policies, RBAC)

---

## What You Build in This Lesson

This kit contains the complete declarative Module 10 + Objective D4.1 Zero Trust security contract, production Azure Bicep Infrastructure as Code template, Python Entra Agent ID blueprint & lateral-movement containment guard, and single-screen audit report for **Meridian OpsGrid**.

| File | Purpose |
|---|---|
| `architecture/zero-trust-entra-agent-spec.yaml` | Authoritative Module 10 + D4.1 YAML contract defining `meridian-opsgrid-agent-blueprint-v1` (`legacy_shared_sp_forbidden: true`, `human_sponsor_required: true`, `lifecycle_review_days: 90`, banning standing `Owner`/`Contributor`/`User Access Administrator`), 4 dedicated specialist identities (`agent-triage-ro`, `agent-rag-search`, `agent-dispatch-writer`, `agent-audit-observer`), private network boundaries (`public_network_access: Disabled`, `foundry_managed_vnet: AllowOnlyApprovedOutbound`, 3 Private Link DNS zones, `billed_network_deployed: false`), anti-lateral-movement controls (deny-by-default tool ACLs, strict `aud` checks, HMAC-SHA256 signed tenant hops), and 4 Exam AI-500 D4.1 rules. |
| `infra/zero-trust-agent-rbac-network.bicep` | Production Azure Bicep IaC compiling with `0` errors and `0` warnings (`az bicep build`). Declares 3 User-Assigned Managed Identities tagged with agent ID and human sponsor, resource-scoped ARM RBAC (`Cognitive Services OpenAI User` on Foundry, `Search Index Data Reader` on AI Search), Cosmos DB SQL data-plane RBAC (`sqlRoleAssignments` splitting `Data Reader` vs `Data Contributor`), private VNet (`vnet-meridian-agents-ai500` with delegated Container Apps & Private Endpoints subnets), and 3 Private DNS zones + VNet links with `billedNetworkDeployed: false` (`$0` extra idle spend). |
| `src/opsgrid/security/__init__.py` | Package exports for `opsgrid.security.zero_trust_agent_guard`. |
| `src/opsgrid/security/zero_trust_agent_guard.py` | End-to-end 4-step keyless Azure CLI + Microsoft Foundry + Bicep Zero Trust security verification engine (`--check-ready` preflight probe and full live run). Includes regex leak guard, Pydantic schemas, concurrent read-only Azure keyless posture auditor, Entra Agent ID blueprint & RBAC policy gate, HMAC-SHA256 tenant signer/verifier, deterministic 403 lateral-movement containment engine (`enforce_zero_trust_request`), live keyless Microsoft Foundry `gpt-4.1` structured triage call (`ScopedTriageDecision`), live `az bicep build` verifier, and 20-line audit JSON writer. |
| `artifacts/zero-trust-d41-audit.json` | Concise 20-line single-screen audit report recording live proof metrics (`3/3 KEYLESS_ENFORCED`, `4/4 COMPLIANT \| 3/3 violations blocked`, `403 TOOL_ACL_DENIED`, `403 AUDIENCE_MISMATCH`, `403 TENANT_CONTEXT_TAMPERED`, live `gpt-4.1` `313` tokens `SEV-3`, `0` Bicep errors/warnings, `4` live Foundry deployments, `3` Private DNS zones, `0` leaks, `9.45s` elapsed). |

---

## Prerequisites & Keyless Authentication Setup

1. **Python & CLI Dependencies (`uv` recommended):**
   - Python 3.12+
   - Packages: `azure-ai-projects`, `azure-identity`, `openai`, `pydantic`, `pyyaml`
   - Azure CLI (`az`) with Bicep CLI (`az bicep version`)
2. **Keyless Microsoft Entra ID Authentication (Zero Static API Keys):**
   - Sign in with Azure CLI (`az login`) using an identity granted read access to your course resource group (`rg-meridian-ai500`) and **Cognitive Services OpenAI User** / **Azure AI User** on your Microsoft Foundry project (`aif-meridian-ai500` / `meridian-opsgrid-proj`).
   - Export your Microsoft Foundry project endpoint and Azure OpenAI endpoint in your local `.env` (never commit `.env` or static keys):
     ```bash
     export AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
     export AZURE_OPENAI_ENDPOINT="https://<your-foundry-account>.openai.azure.com/"
     ```

---

## Running the Live Zero Trust Security Suite

1. **Preflight Readiness Check (Spec + 4 Identities + Keyless Foundry `gpt-4.1`):**
   ```bash
   uv run python src/opsgrid/security/zero_trust_agent_guard.py --check-ready
   ```
2. **Compile Bicep IaC & Execute the Full 4-Step Live Proof:**
   ```bash
   az bicep build -f infra/zero-trust-agent-rbac-network.bicep --outfile /tmp/zt.json && uv run python src/opsgrid/security/zero_trust_agent_guard.py
   ```

Expected 4-step proof stages:
- **`[1/4]` Live Azure Keyless Posture Audit:** Concurrent read-only `az` CLI checks projecting only resource names and keyless booleans (`0` GUIDs exposed) verifying `cosmos-meridian-ai500` (`disableLocalAuth=true`), `srch-meridian-ai500` (`disableLocalAuth=true`), and `stmeridianmcpai500` (`allowSharedKeyAccess=false`) -> **`3/3 KEYLESS_ENFORCED`**.
- **`[2/4]` Entra Agent ID Blueprint & Least-Privilege RBAC Gate:** Approves all 4 dedicated sponsored Meridian OpsGrid identities (`4/4 COMPLIANT`) while rejecting 3 anti-patterns (`legacy-shared-sp`, missing human sponsor, standing `Contributor` role -> **`3/3 BLUEPRINT_VIOLATION blocked`**).
- **`[3/4]` Anti-Lateral-Movement Pivot Attacks + Live Foundry `gpt-4.1` Call:** Simulates a compromised `agent-triage-ro` attempting tool escalation (`403 TOOL_ACL_DENIED`), Cosmos-to-Foundry token replay (`403 AUDIENCE_MISMATCH`), and forged cross-tenant handoff (`403 TENANT_CONTEXT_TAMPERED`) -> **`3/3 BLOCKED`**, while a legitimate scoped triage call succeeds live on keyless Microsoft Foundry `gpt-4.1` (`ScopedTriageDecision`, `SEV-3`).
- **`[4/4]` Bicep IaC Build + Foundry Deployments + Leak Audit:** Compiles `infra/zero-trust-agent-rbac-network.bicep` live (`0` errors, `0` warnings, `billed_network_deployed=false`), counts active Foundry deployments via `AIProjectClient`, verifies `0` privacy/secret leaks, writes the 20-line `artifacts/zero-trust-d41-audit.json`, and prints **`ZERO TRUST AGENT SECURITY SUITE PASSED`**.

---

## Exam AI-500 (Module 10 · Objective D4.1) Key Takeaways

1. **Dedicated Entra Agent ID Per Specialist:** Assign one Entra Agent ID / User-Assigned Managed Identity with a named human sponsor and lifecycle review cadence to each specialist agent; never share one service principal across a multi-agent fleet.
2. **Resource-Scoped Least-Privilege RBAC:** Bind narrow built-in data-plane roles (`Cognitive Services OpenAI User`, `Search Index Data Reader`, Cosmos SQL `Data Reader` vs `Data Contributor`) to exact Azure resources and block standing `Owner`, `Contributor`, and `User Access Administrator` assignments.
3. **Keyless Access & Private Network Boundaries:** Enforce `disableLocalAuth: true` on Cosmos DB and AI Search and `allowSharedKeyAccess: false` on Storage behind managed VNets, Private Endpoints, and Private Link DNS zones (`privatelink.cognitiveservices.azure.com`, `privatelink.documents.azure.com`, `privatelink.search.windows.net`).
4. **Deterministic Runtime Containment Against Lateral Movement:** Enforce deny-by-default tool allow lists, strict per-resource token `aud` validation, and constant-time HMAC-SHA256 signed tenant context verification in application code before any tool or model call executes—never rely on system prompts alone.
