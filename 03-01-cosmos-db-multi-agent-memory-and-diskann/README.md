# Lesson 3.1: Multi-Agent Memory Architectures with Azure Cosmos DB & Native DiskANN Vector Search

**Course:** Microsoft Exam AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 3, Lesson 3.1)  
**Exam Objectives Covered:**
- **AI-500T00 Module 8** — Multi-agent memory persistence and retrieval
- **D2.5** — Single-agent and multi-agent memory strategies (storage, session management)
- **D1.7 & D1.11** — Multi-tier state persistence (episodic session turns, shared team scratchpad, long-term semantic memory)

## What You Build in This Lesson

This kit contains the complete keyless Serverless Azure Cosmos DB + Native DiskANN + Microsoft Foundry v2 multi-agent memory implementation for **Meridian OpsGrid**:

| File | Purpose |
|---|---|
| `architecture/cosmos-memory-schema.yaml` | Production three-tier persistence contract (`episodic` 24h TTL, `scratchpad` 7d TTL + `_etag`, `semantic` 90d TTL + DiskANN) and Custom Cosmos DB vs. Microsoft Foundry Managed Memory decision matrix |
| `infra/cosmos-memory.bicep` | Repeatable Bicep IaC provisioning Serverless Cosmos DB with `EnableNoSQLVectorSearch`, `disableLocalAuth: true`, `opsgrid-memory` database, `agent-memories` container, and DiskANN policy |
| `infra/cosmos-vector-policy.json` | Container vector embedding policy (`/embedding`, `float32`, `1536` dimensions, `cosine`) |
| `infra/cosmos-indexing-policy.json` | Container indexing policy keeping consistent scalar indexing while excluding `/\"_etag\"/?` and `/embedding/*` from range indexing and declaring the `diskANN` vector index |
| `src/opsgrid/memory/__init__.py` | Package marker for `opsgrid.memory` |
| `src/opsgrid/memory/cosmos_memory_service.py` | End-to-end keyless Python service using `DefaultAzureCredential`, `CosmosClient`, `AIProjectClient`, `text-embedding-3-large` (`1536`-dim), `_etag` `MatchConditions.IfNotModified` concurrency proof (`HTTP 412`), hybrid SQL + `VectorDistance` recall with `response_hook` RU tracking, and grounded Foundry v2 `gpt-4.1` `responses.parse` synthesis |
| `artifacts/cosmos-memory-audit.json` | Verified 25-line single-screen execution audit (`16,074 ms`, `284.5` write RU, `HTTP 412` stale conflict, `0.8709` top-1 cosine at `3.41 RU`, `0` cross-tenant leaks) |

## Prerequisites

1. **Azure CLI** signed in via Entra ID (`az login`).
2. **Azure Cosmos DB for NoSQL** account provisioned with:
   - `EnableServerless` and `EnableNoSQLVectorSearch` capabilities
   - `disableLocalAuth: true` (keyless RBAC only)
   - `Cosmos DB Built-in Data Contributor` role assigned to your Entra ID principal
   - Database `opsgrid-memory` and container `agent-memories` partitioned on `/tenantId` with `defaultTtl: -1`, `vectorEmbeddingPolicy`, and `diskANN` `vectorIndexes`
3. **Microsoft Foundry v2** project with deployments for `text-embedding-3-large` and `gpt-4.1` (accessible via `DefaultAzureCredential`).
4. **Python 3.12+** with `uv` and dependencies installed (`uv add azure-cosmos azure-identity azure-ai-projects openai pydantic pyyaml python-dotenv`).

## Quick Verification Commands

### 1. Inspect Your Live Serverless Account & DiskANN Container

```bash
az cosmosdb show \
  -n <your-cosmos-account> \
  -g <your-resource-group> \
  --query "{name:name, location:location, endpoint:documentEndpoint, disableLocalAuth:disableLocalAuth, capabilities:capabilities[].name, state:provisioningState}" \
  -o json

az cosmosdb sql container show \
  -a <your-cosmos-account> \
  -g <your-resource-group> \
  -d opsgrid-memory \
  -n agent-memories \
  --query "{container:name, partitionKey:resource.partitionKey.paths[0], defaultTtl:resource.defaultTtl, embedding:resource.vectorEmbeddingPolicy.vectorEmbeddings[0], vectorIndex:resource.indexingPolicy.vectorIndexes[0]}" \
  -o json
```

### 2. Deploy via Bicep (Optional Repeatable IaC)

```bash
az bicep build --file infra/cosmos-memory.bicep

az deployment group create \
  --resource-group <your-resource-group> \
  --template-file infra/cosmos-memory.bicep \
  --parameters accountName=<your-cosmos-account> principalObjectId=<your-entra-object-id>
```

### 3. Configure `.env` (Keep Out of Git)

```bash
COSMOS_ENDPOINT=https://<your-cosmos-account>.documents.azure.com:443/
COSMOS_DATABASE=opsgrid-memory
COSMOS_CONTAINER=agent-memories
AZURE_AI_PROJECT_ENDPOINT=https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>
FOUNDRY_EMBEDDING_MODEL=text-embedding-3-large
FOUNDRY_FLAGSHIP_MODEL=gpt-4.1
```

### 4. Run the Keyless Multi-Tier Memory & DiskANN Pipeline

```bash
uv run python src/opsgrid/memory/cosmos_memory_service.py
```

Expected verification checkpoints:
- **Tier 1–3 Keyless Writes:** 2 episodic turns (24h TTL), 1 scratchpad (7d TTL), and 4 `1536`-dim embedded semantic memories (`3` in `meridian-east`, `1` cross-tenant isolation control in `meridian-west`).
- **Optimistic Concurrency (`_etag`):** Valid Coordinator handoff with `MatchConditions.IfNotModified` advances `version 1 -> 2`; simulated stale parallel writer reusing `etag_v1` is rejected with `HTTP 412`.
- **Hybrid SQL + Native DiskANN `VectorDistance`:** Single-partition query on `meridian-east` returns `INC-2025-E04-4410` (`RUNBOOK-THERM-4410`) at single-digit RU cost with `0` cross-tenant leaks.
- **Grounded Synthesis:** Foundry v2 `gpt-4.1` (`responses.parse`, `temperature=0.0`, `store=False`) produces `stage_load_shed_and_rollback` with `forbid_direct_trip=True` and writes `artifacts/cosmos-memory-audit.json`.

## Key Exam AI-500 Takeaways

- **Custom Azure Cosmos DB + DiskANN** wins when you need hybrid SQL metadata filters with vector recall, shared scratchpads guarded by `_etag` optimistic concurrency, hierarchical partition keys, or strict per-tier TTL and compliance erasure.
- **Microsoft Foundry Managed Memory** fits rapid single-app delivery requiring turnkey per-user preference and session recall with zero schema or index management.
- **Exclude `/embedding/*` from standard range indexing** whenever DiskANN indexes `/embedding`, keeping write RUs and index storage lean without sacrificing vector recall.
