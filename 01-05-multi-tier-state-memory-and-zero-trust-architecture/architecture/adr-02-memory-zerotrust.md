# ADR-02: Multi-Tier State Persistence, Tenant Isolation & Zero Trust

- **Status:** Accepted
- **System:** Meridian OpsGrid AI (`rg-meridian-ai500`, `eastus2`)
- **Exam Objectives:** `D1.7`, `D1.10`, `D1.11`

---

## 1. Three-Tier State & Memory Architecture (D1.7, D1.11)

| Tier | Azure Service | TTL | Isolation & Concurrency |
|---|---|---|---|
| **Tier 1: Session State** | Foundry Conversations / Azure Managed Redis | `24h` | `/tenantId/sessionId` key isolation; zero cross-session bleed |
| **Tier 2: Shared Team State** | Azure Cosmos DB for NoSQL | `7d` | Hierarchical `["/tenantId", "/incidentId"]` + `_etag` optimistic concurrency |
| **Tier 3: Long-Term Semantic** | Cosmos DB DiskANN + Foundry Managed Memory | `90d` | Sharded DiskANN `vectorIndexShardKey: ["/tenantId"]` + consolidation pruning |

### Lifecycle & Governance Policies
- **Short-Term Session (Tier 1):** Stores active turn history and working
  scratch context. Auto-expires at `24h` so stale context never leaks.
- **Shared Team Scratchpad (Tier 2):** Enables safe cross-agent context
  sharing across Coordinator, Diagnostics, Compliance, and Dispatch.
  Writes require Cosmos DB `_etag` (`If-Match`) to block race overwrites.
- **Long-Term Semantic Memory (Tier 3):** Uses native **DiskANN** with
  **Sharded DiskANN (`["/tenantId"]`)** so tenant A vector recall never
  scans tenant B embeddings. Background consolidation prunes duplicates
  and honors **GDPR right-to-erasure tombstone sweeps within 24h**.
- **Encryption & Keyless Access:** Customer-Managed Keys (CMK) in Azure
  Key Vault and `disableLocalAuth: true` across every persistence tier.

---

## 2. Zero Trust Multi-Agent Security Plane (D1.10)

Meridian OpsGrid eliminates shared god-mode service principals across
agents. Every specialist receives a least-privilege security perimeter:

1. **Microsoft Entra Agent ID:** Each agent is provisioned from an
   **Agent Identity Blueprint** with a unique per-agent service principal
   and a mandatory **human sponsor** accountable for lifecycle and audit.
2. **Scoped OAuth Token Audiences (`aud`):** Tokens minted for telemetry
   (`api://opsgrid-telemetry`) are rejected by failover endpoints
   (`api://opsgrid-failover-mcp`), blocking cross-agent token replay.
3. **Per-Agent Tool ACLs (APIM AI Gateway):** Read-only agents such as
   `triage_classifier` cannot invoke mutating MCP remediation tools.
4. **Network Segmentation & Private Endpoints:** All data planes run on
   Private Endpoints inside segmented VNets (`disableLocalAuth: true`).
5. **Tenant-Context Verification per Hop:** Every handoff validates
   `tenant_id` against partition keys and `vectorIndexShardKey`.

---

## 3. Regulated Compliance Control Mapping (D1.10)

| Framework | Control Focus | Azure Service & Enforcement |
|---|---|---|
| **SOC 2** | Access & auditability (`CC6.1`, `CC7.2`) | Microsoft Entra Agent ID RBAC, Entra audit logs, APIM & Monitor telemetry |
| **HIPAA** | Encryption & network isolation (`164.312`) | Azure Key Vault CMK, Private Endpoints, `disableLocalAuth: true`, PHI scrubbing |
| **GDPR** | Isolation, retention & erasure (`Art. 17/25`) | Cosmos DB `/tenantId` Sharded DiskANN, 24h/7d/90d TTL, 24h tombstone sweeps |
| **EU AI Act** | Risk, logging & oversight (`Art. 9/12/14`) | Azure AI Content Safety guardrails, immutable decision logs, HITL approval gates |
