# Lesson 3.2: Memory Lifecycle, Consolidation, Sharded DiskANN Tenant Isolation & Privacy Compliance

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 3 / Domain 2 Part B)  
**Exam Objectives:**
- **AI-500T00 Module 8:** Memory Management & Multi-Agent State Governance
- **D2.5:** Implement memory strategies (security, compliance, lifecycle)
- **D1.11:** Design and enforce tenant-isolation policies

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/memory-lifecycle-policy.yaml` | Declarative multi-tenant isolation, TTL lifecycle tiers (`24h` episodic, `7d` scratchpad, `90d` semantic, `-1` immutable tombstone), `gpt-4.1-mini` consolidation, exponential relevance decay (`salience * exp(-0.08 * age_days)`, prune `< 0.25`), pre-write PII scrubbing, and GDPR 24h erasure SLA |
| `infra/cosmos-isolated-container.bicep` | Azure Bicep template provisioning `agent-memories-isolated` (`Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2025-10-15`) with `MultiHash` Hierarchical Partition Keys (`["/tenantId", "/agentScope"]`), `defaultTtl: -1`, `1536`-dim `float32` `cosine` vector policy, `/embedding/*` range-index exclusion, and Sharded DiskANN (`vectorIndexShardKey: ["/tenantId"]`) |
| `src/opsgrid/memory/lifecycle_compliance.py` | Keyless (`DefaultAzureCredential`) Python worker implementing pre-embed PII scrubbing (`email`, `phone`, `guid`, `tenant_canary`), multi-tenant TTL seeding, live Microsoft Foundry v2 `gpt-4.1-mini` episodic-to-semantic consolidation, relevance-decay pruning, Sharded DiskANN tenant-isolated `VectorDistance` recall, and cross-partition GDPR right-to-erasure sweeps with zero-PII salted SHA-256 tombstones |
| `artifacts/memory-lifecycle-audit.json` | Reference 22-line compliance audit artifact (`17,372 ms` live run, `4` PII tokens redacted with `0` surviving, `3 -> 1` consolidation, `2` stale docs pruned, `0.894` cosine @ `3.17 RU`, `0` cross-tenant leaks, `2` GDPR docs erased with `0` remaining) |

---

## Prerequisites

- An Azure subscription with a Serverless Azure Cosmos DB for NoSQL account (`EnableNoSQLVectorSearch` capability enabled, `disableLocalAuth: true`) and SQL database `opsgrid-memory` (from Lesson 3.1).
- A Microsoft Foundry v2 project with `text-embedding-3-large` (`1536` dimensions) and `gpt-4.1-mini` deployments.
- Azure CLI (`az`) signed in with `Cosmos DB Built-in Data Contributor` and `Cognitive Services OpenAI User` RBAC roles (keyless `DefaultAzureCredential` — no static API keys).
- Python 3.12+ managed with `uv`.

---

## Step 1 — Validate and Deploy the Isolated Container (Bicep)

Because partition keys (`MultiHash`) and `vectorIndexShardKey` are immutable after container creation, deploy `agent-memories-isolated` declaratively with Bicep:

```bash
# Validate template with zero warnings
az bicep build --file infra/cosmos-isolated-container.bicep

# Deploy into your resource group
az deployment group create \
  --resource-group <your-resource-group> \
  --template-file infra/cosmos-isolated-container.bicep \
  --parameters \
    accountName=<your-cosmos-account> \
    databaseName=opsgrid-memory \
    containerName=agent-memories-isolated

# Verify MultiHash partition keys, defaultTtl, and Sharded DiskANN shard key
az cosmosdb sql container show \
  --resource-group <your-resource-group> \
  --account-name <your-cosmos-account> \
  --database-name opsgrid-memory \
  --name agent-memories-isolated \
  --query "{name:name, defaultTtl:resource.defaultTtl, pkKind:resource.partitionKey.kind, pkPaths:resource.partitionKey.paths, dims:resource.vectorEmbeddingPolicy.vectorEmbeddings[0].dimensions, metric:resource.vectorEmbeddingPolicy.vectorEmbeddings[0].distanceFunction, vectorIndex:resource.indexingPolicy.vectorIndexes[0]}" \
  -o json
```

---

## Step 2 — Run the Live Lifecycle & Compliance Pipeline

Configure your environment variables (for example in a local `.env` excluded from Git):

```bash
COSMOS_ENDPOINT="https://<your-cosmos-account>.documents.azure.com:443/"
COSMOS_DATABASE="opsgrid-memory"
COSMOS_ISOLATED_CONTAINER="agent-memories-isolated"
FOUNDRY_OPENAI_ENDPOINT="https://<your-foundry-resource>.openai.azure.com/openai/v1/"
FOUNDRY_EMBEDDING_MODEL="text-embedding-3-large"
FOUNDRY_CONSOLIDATION_MODEL="gpt-4.1-mini"
```

Run the 4-stage pipeline live:

```bash
uv run python src/opsgrid/memory/lifecycle_compliance.py
```

The worker executes and asserts all four gates before writing `artifacts/memory-lifecycle-audit.json`:
1. **Pre-Write PII Guard & Multi-Tenant TTL Writes:** Scrubs synthetic email, phone, GUID, and tenant canary tokens *before* calling `text-embedding-3-large` and seeds multi-tenant records with 24h / 7d / 90d TTLs.
2. **Live Foundry Consolidation & Relevance-Decay Pruning:** Merges 3 redundant episodic notes via `gpt-4.1-mini` (`responses.parse`, `temperature=0.0`, `store=False`) into 1 semantic fact (`90d` TTL), sets source notes to `60s` TTL, and deletes stale semantic items scoring below `0.25`.
3. **Live Sharded DiskANN Tenant Isolation:** Queries `VectorDistance` scoped to `partition_key=["meridian-east", "semantic"]`, verifying `0` cross-tenant leaks from `helios-west`.
4. **GDPR/CCPA Right-to-Erasure Sweep & Zero-PII Tombstone:** Hard-deletes every record for `subj-contractor-09` across `episodic`, `scratchpad`, and `semantic`, verifies `COUNT(1) == 0`, and writes a zero-PII salted SHA-256 `ErasureTombstone` with `ttl=-1`.
