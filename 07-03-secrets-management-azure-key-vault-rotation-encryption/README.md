# Lesson 7.3 — Enterprise Secrets & Encryption with Azure Key Vault: Secrets, Certificates, Rotation & RBAC

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 7 · Exam Domain 4:** Secure, Govern, and Deploy Multi-Agent Solutions (20–25% of Exam AI-500)  
**Exam Objectives Covered:** AI-500T00 Module 10 · Domain 4 (`D4.3` Design secrets management and retrieval using Azure Key Vault: secrets, certificates, key rotation, RBAC, encryption)

---

## What You Build in This Lesson

This kit contains the complete declarative Module 10 + Objective D4.3 Azure Key Vault & CMK contract, production Azure Bicep Infrastructure as Code template, Python TTL-cached Key Vault secret/certificate/rotation manager, and single-screen 20-line audit report for **Meridian OpsGrid**.

| File | Purpose |
|---|---|
| `architecture/key-vault-secrets-cmk-spec.yaml` | Authoritative Module 10 + D4.3 YAML contract codifying `vault_posture` (`enable_rbac_authorization: true`, `legacy_access_policies_allowed: false`, `DefaultAzureCredential`), least-privilege RBAC roles (`Key Vault Secrets User`, `Key Vault Certificates User`, `Key Vault Crypto Service Encryption User` key-scoped, `Key Vault Secrets Officer` restricted to rotation pipelines), `secret_caching_and_rotation` (`300s` TTL cache + Event Grid `Microsoft.KeyVault.SecretNewVersionCreated` + `900s` dual-key grace window), `a2a_mtls_certificates` (`RSA-2048`, `12` months, `80%` auto-renew), `customer_managed_keys_cmk` (`90d` rotation across Microsoft Foundry, Cosmos DB, and Azure AI Search with `billed_cmk_deployed: false`), privacy redaction rules, and 4 Exam AI-500 D4.3 decision rules. |
| `infra/key-vault-rbac-cmk.bicep` | Production Azure Bicep IaC compiling with `0` errors and `0` warnings (`az bicep build`, `7` resources). Declares dedicated User-Assigned Managed Identities (`uamiA2a`, `uamiCmk`), `Microsoft.KeyVault/vaults@2023-07-01` (`enableRbacAuthorization: true`, `enableSoftDelete: true`, `softDeleteRetentionInDays: 90`, `enablePurgeProtection: true`, `publicNetworkAccess: 'Disabled'`), vault-scoped RBAC assignments, `Microsoft.KeyVault/vaults/keys@2023-07-01` RSA-2048 CMK (`cmk-meridian-opsgrid-rsa`) with automated `rotationPolicy` (`timeAfterCreate: 'P90D'` `rotate`, `timeBeforeExpiry: 'P30D'` `notify`, `expiryTime: 'P180D'`), key-scoped `Key Vault Crypto Service Encryption User` role, CMK target wiring for Foundry/Cosmos DB/AI Search, and `output billedCmkDeployed bool = deployBilledCmkHsm` (`false` -> `$0` extra spend). |
| `src/opsgrid/security/__init__.py` | Package exports for `opsgrid.security.key_vault_secret_manager`. |
| `src/opsgrid/security/key_vault_secret_manager.py` | End-to-end 4-step keyless Azure Key Vault + Microsoft Foundry + Bicep security verification suite (`--check-ready` preflight probe and full live run). Includes regex + raw-secret leak guard, Pydantic schemas, safe non-GUID Azure CLI RBAC posture check, `TTLSecretCache` with `Microsoft.KeyVault.SecretNewVersionCreated` cache invalidation and `900s` dual-key HMAC-SHA256 grace verification, live keyless `CertificateClient` X.509 metadata retrieval, live zero-downtime `v1 -> v2` secret rotation, live keyless Microsoft Foundry `gpt-4.1` structured compliance audit (`KeyVaultAuditSummary`), live `az bicep build` verification, and 20-line audit JSON writer. |
| `artifacts/key-vault-d43-audit.json` | Concise 20-line single-screen audit report recording live proof metrics (`kv-meridian-ai500`, `vault_rbac_enabled: true`, `vault_soft_delete_enabled: true`, `standard`, `miss=8100.35ms -> hit=0.003ms`, `raw_redacted=true`, live RSA X.509 cert `thumb=d8bf35522fbc` expiring `2027-12-05`, live rotation `7462261f -> db34fe9e`, `EventGrid=Microsoft.KeyVault.SecretNewVersionCreated`, `drops=0`, `gpt-4.1 | 330 tok | COMPLIANT`, `0 errors | 0 warnings | resources=7 | billed_cmk=False`, `4` live Foundry deployments, `0` leaks, `KEY VAULT RBAC AND ROTATION SUITE PASSED`). |

---

## Prerequisites & Keyless Authentication Setup

1. **Python & CLI Dependencies (`uv` recommended):**
   - Python 3.12+
   - Packages: `azure-keyvault-secrets`, `azure-keyvault-certificates`, `azure-ai-projects`, `azure-identity`, `openai`, `pydantic`, `pyyaml`
   - Azure CLI (`az`) with Bicep CLI (`az bicep version`)
2. **Azure Key Vault RBAC Setup (Zero Legacy Access Policies):**
   - Provision a Standard-tier Azure Key Vault with `--enable-rbac-authorization true` and soft-delete enabled.
   - Assign **Key Vault Secrets Officer** (for rotation lab) and **Key Vault Certificates Officer** scoped strictly to the vault resource (in production runtime, assign **Key Vault Secrets User** and **Key Vault Certificates User** to agent managed identities and keep **Key Vault Secrets Officer** restricted to rotation pipelines).
   - Seed an HMAC signing secret (`opsgrid-a2a-hmac-key`) and an X.509 mTLS certificate (`opsgrid-a2a-mtls-cert`).
3. **Keyless Microsoft Entra ID Authentication (Zero Static API Keys):**
   - Sign in with Azure CLI (`az login`) using an identity granted vault RBAC roles and **Cognitive Services OpenAI User** / **Azure AI User** on your Microsoft Foundry project (`aif-meridian-ai500` / `meridian-opsgrid-proj`).
   - Export your endpoints in your local gitignored `.env` (never commit `.env` or raw secrets):
     ```bash
     export AZURE_KEY_VAULT_URI="https://<your-key-vault>.vault.azure.net"
     export AZURE_AI_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
     export AZURE_OPENAI_ENDPOINT="https://<your-foundry-account>.openai.azure.com/"
     ```

---

## Running the Live Key Vault RBAC, Rotation & CMK Suite

1. **Preflight Readiness Check (RBAC Posture + Secret Redaction + X.509 Cert + Keyless Foundry `gpt-4.1`):**
   ```bash
   uv run python src/opsgrid/security/key_vault_secret_manager.py --check-ready
   ```
2. **Compile CMK Bicep IaC & Execute the Full 4-Step Live Proof:**
   ```bash
   az bicep build -f infra/key-vault-rbac-cmk.bicep --outfile /tmp/kv-cmk.json && uv run python src/opsgrid/security/key_vault_secret_manager.py
   ```

Expected 4-step proof stages:
- **`[1/4]` Live Azure Key Vault RBAC Posture Check:** Runs a safe projected `az keyvault show` query (`0` GUIDs exposed) verifying `rbac=True`, `softDel=True`, `standard`, and initializes keyless `DefaultAzureCredential` SDK clients.
- **`[2/4]` Live Secret + A2A/mTLS Certificate Retrieval & TTL Cache Proof:** Proves cold lookup (`~8100ms`) vs in-memory `TTLSecretCache` hit (`0.003ms`, `raw_secret_redacted=True`) and retrieves live X.509 mTLS certificate metadata keyless via `CertificateClient`.
- **`[3/4]` Live Zero-Downtime Secret Rotation (`v1 -> v2`) + Event Grid + Foundry `gpt-4.1`:** Signs an in-flight A2A payload with `v1`, writes a new live `v2` version via `set_secret`, dispatches `Microsoft.KeyVault.SecretNewVersionCreated` to evict active cache while keeping `v1` valid in the `900s` dual-key grace window (`0` dropped calls), and runs a keyless Microsoft Foundry `gpt-4.1` structured compliance audit (`KeyVaultAuditSummary`, `COMPLIANT`).
- **`[4/4]` CMK Bicep Compile + Foundry Deployments + Leak Audit:** Compiles `infra/key-vault-rbac-cmk.bicep` (`0` errors, `0` warnings, `7` resources, `billed_cmk=False`), verifies active Foundry deployments via `AIProjectClient`, scans YAML, Bicep, Python, and audit JSON for leaks and raw secret values (`0` leaks), writes the exact 20-line `artifacts/key-vault-d43-audit.json`, and prints **`KEY VAULT RBAC AND ROTATION SUITE PASSED`**.

---

## Exam AI-500 (Module 10 · Objective D4.3) Key Takeaways

1. **Always Enable Azure RBAC Mode on Key Vault:** Avoid legacy Vault Access Policies; Azure RBAC enables fine-grained per-secret and per-key least-privilege assignments (`Key Vault Secrets User`, `Key Vault Certificates User`, `Key Vault Crypto Service Encryption User`) while keeping `Key Vault Secrets Officer` restricted to rotation automation.
2. **Pair In-Memory TTL Caching with Event Grid Invalidation:** Serving secrets from an in-memory TTL cache eliminates per-request Key Vault round trips (dropping latency to microseconds), while subscribing to `Microsoft.KeyVault.SecretNewVersionCreated` prevents stale-cache blind spots on rotation.
3. **Enforce Dual-Key Grace Windows for Zero-Downtime Rotation:** Shift the outgoing `v1` signing key into a bounded grace dictionary while activating `v2` and verifying HMAC signatures with constant-time comparison so zero in-flight A2A calls fail during cutover.
4. **Codify Soft-Delete, Purge Protection & 90-Day CMK Rotation in Bicep:** Azure requires both soft-delete and purge protection on a Key Vault before wiring Customer-Managed Keys (CMK) to Microsoft Foundry, Cosmos DB, and Azure AI Search; pair them with automated `P90D` rotate and `P30D` notify `rotationPolicy` rules.
