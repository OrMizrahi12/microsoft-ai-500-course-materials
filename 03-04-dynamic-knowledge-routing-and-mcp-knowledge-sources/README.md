# Lesson 3.4: Dynamic Multi-Agent Knowledge Integration: Source Routing, Cross-Agent Grounding & MCP Knowledge

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 3 Finale / Domain 2 Part B)  
**Exam Objectives:**
- **AI-500T00 Module 7:** Enterprise Multi-Agent Knowledge Integration
- **D2.7:** Knowledge integration for multi-agent consumption (search, RAG, MCP-available sources, semantic search)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/knowledge-routing-policy.yaml` | Declarative D2.7 multi-source policy defining `knowledge_sources` (Azure AI Search Foundry IQ, Azure Cosmos DB Sharded DiskANN, Streamable HTTP MCP Knowledge Server) with provenance URI grammars, `intent_routing_rules` (`sop_procedure`, `incident_history`, `live_advisory`, `multi_source_escalation`), `acl_role_matrix` (`diagnostics-specialist`, `compliance-auditor`, `readonly-observer`), `cross_agent_grounding_cache` (`(tenant_id, intent_hash)`, `300s` TTL, URI deduplication), and 4 Exam AI-500 D2.7 rules |
| `src/opsgrid/rag/mcp_knowledge_server.py` | Streamable HTTP MCP JSON-RPC 2.0 server (`protocolVersion: "2025-03-26"`, `Mcp-Session-Id`) and stdlib client (`McpKnowledgeServer`, `McpKnowledgeClient`) exposing `initialize`, `tools/list`, and `tools/call` (`get_substation_advisory`, `get_breaker_telemetry`) with native handler-level `tenant_id` and `agent_role` ACL checks (`ACL_DENIED`, `0` leaked records) and `mcp://opsgrid-knowledge/...` provenance URIs |
| `src/opsgrid/rag/knowledge_router.py` | Keyless (`DefaultAzureCredential`) `DynamicKnowledgeRouter` orchestrating Foundry v2 `gpt-4.1-mini` structured intent routing (`responses.parse`, `temperature=0.0`), `text-embedding-3-large` (`1536`-dim) embeddings, Azure AI Search Hybrid + L2 Semantic Reranking with OData tenant filter, Cosmos DB Sharded DiskANN `VectorDistance` scoped to `MultiHash` partition key `[tenant_id, "semantic"]`, live MCP tool calls, cross-agent provenance caching & URI deduplication, and `gpt-4.1` multi-source grounded synthesis |
| `artifacts/knowledge-router-audit.json` | Reference 21-line verification artifact (`17,014 ms` live run, SOP `1/3` `L2=3.594`, Incident `1/3` `cos=0.8442` @ `3.09 RU`, Escalation `3/3` saving `4` unnecessary backend calls, `0` cross-tenant leaks, `2x ACL_DENIED` MCP probes, Compliance Auditor `cache_hit: true` saving `3` duplicate calls, and verifiable `aisearch://`, `cosmos://`, and `mcp://` citations) |

---

## Prerequisites

- An Azure subscription with:
  - Azure AI Search service (`srch-meridian-ai500` or your own service, `basic` SKU, `semanticSearch: free`, `disableLocalAuth: true`) with index `opsgrid-runbooks-iq` and semantic configuration `opsgrid-semantic-cfg` (from Lesson 3.3).
  - Serverless Azure Cosmos DB for NoSQL account (`cosmos-meridian-ai500` or your own account, `disableLocalAuth: true`) with database `opsgrid-memory` and `MultiHash` Sharded DiskANN container `agent-memories-isolated` (from Lesson 3.2).
  - Microsoft Foundry v2 project with `gpt-4.1-mini`, `gpt-4.1`, and `text-embedding-3-large` (`1536`-dim) deployments.
- Azure CLI (`az`) signed in with keyless Entra ID RBAC roles: `Search Index Data Reader`, `Cosmos DB Built-in Data Contributor`, and `Cognitive Services OpenAI User`.
- Python 3.12+ managed with `uv`.

---

## Step 1 — Verify Keyless Knowledge Backends

Confirm that both Azure AI Search and Azure Cosmos DB enforce `disableLocalAuth: true` before connecting agents:

```bash
az search service show \
  -n <your-search-service> \
  -g <your-resource-group> \
  --query "{service:name, sku:sku.name, semantic:semanticSearch, disableLocalAuth:disableLocalAuth}" \
  -o json

az cosmosdb show \
  -n <your-cosmos-account> \
  -g <your-resource-group> \
  --query "{account:name, location:location, disableLocalAuth:disableLocalAuth, state:provisioningState}" \
  -o json
```

---

## Step 2 — Run the Live 3-Source Dynamic Knowledge Router

Configure your local environment variables (for example in a `.env` file excluded from Git):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
AZURE_SEARCH_ENDPOINT="https://<your-search-service>.search.windows.net"
AZURE_SEARCH_INDEX="opsgrid-runbooks-iq"
COSMOS_ENDPOINT="https://<your-cosmos-account>.documents.azure.com:443/"
COSMOS_DATABASE="opsgrid-memory"
COSMOS_ISOLATED_CONTAINER="agent-memories-isolated"
FOUNDRY_ROUTER_MODEL="gpt-4.1-mini"
FOUNDRY_SYNTHESIS_MODEL="gpt-4.1"
FOUNDRY_EMBEDDING_MODEL="text-embedding-3-large"
```

Execute the end-to-end router (it automatically starts the local Streamable HTTP MCP Knowledge Server on `http://127.0.0.1:8765/mcp` and shuts it down cleanly on exit):

```bash
uv run python src/opsgrid/rag/knowledge_router.py
```

The script verifies four end-to-end stages before writing `artifacts/knowledge-router-audit.json`:
1. **Selective Intent Routing (`gpt-4.1-mini`):** Routes single-domain SOP lookups to Azure AI Search (`1/3`) and incident-history queries to Cosmos DB DiskANN (`1/3`), reserving full `3/3` fan-out for multi-source escalations (`4` unnecessary backend calls skipped).
2. **Native Cross-Source Security Trimming & MCP ACL Enforcement:** Confirms `0` cross-tenant leaks across OData filters and Cosmos `MultiHash` partitions, plus fail-closed `ACL_DENIED` (`0` leaked records) for both cross-tenant (`WEST-04`) and restricted-role (`readonly-observer`) MCP tool probes.
3. **Cross-Agent Grounding Cache & Provenance Deduplication:** Keys cached bundles by `(tenant_id, permitted_sources, normalized_intent_hash)` (`300s` TTL) so the downstream `compliance-auditor` hits cache (`0` live backend calls, `3` duplicate calls saved).
4. **Multi-Source Grounded Synthesis (`gpt-4.1`):** Produces an incident brief citing verifiable `aisearch://`, `cosmos://`, and `mcp://` provenance URIs from all three live knowledge backends.
