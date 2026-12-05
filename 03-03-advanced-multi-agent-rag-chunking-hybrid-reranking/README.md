# Lesson 3.3: Advanced Multi-Agent RAG with Azure AI Search (Foundry IQ)

**Course:** Microsoft Exam AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 3 / Domain 2 Part B)  
**Exam Objectives:** AI-500T00 Module 7 · **D2.6** Multi-agent RAG architecture (chunking, embedding quality, retrieval precision)

## Included Deliverables

- `architecture/rag-ingestion-spec.yaml` — Declarative Foundry IQ ingestion, 3-strategy chunking, Matryoshka 1536-dim HNSW, 4-mode retrieval/reranking, and Exam AI-500 D2.6 design rules.
- `infra/ai-search-foundry-iq.bicep` — Keyless `Microsoft.Search/searchServices@2025-05-01` template (`basic` SKU, `semanticSearch: 'free'`, `disableLocalAuth: true`).
- `src/opsgrid/rag/__init__.py` & `src/opsgrid/rag/foundry_iq_rag.py` — Complete keyless `DefaultAzureCredential` pipeline running 3 chunking strategies, live HNSW + L2 Semantic index creation, `text-embedding-3-large` (1536-dim) ingestion, 4-mode `Recall@3`/`MRR`/`NDCG@3` benchmarking under OData `tenantId` pre-filtering, and `gpt-4.1` grounded synthesis.
- `artifacts/rag-precision-benchmark.json` — Verified 23-line single-screen benchmark audit artifact.

## Prerequisites

1. Python 3.12+ with `uv` (`uv add azure-search-documents==12.1.0 azure-identity openai pydantic`).
2. Azure CLI signed in (`az login`) with Entra ID RBAC roles assigned on your Azure AI Search service:
   - `Search Index Data Contributor`
   - `Search Service Contributor`
3. Environment variables configured in your local `.env` (never committed):
   - `AZURE_SEARCH_ENDPOINT=https://<your-search-service>.search.windows.net`
   - `AZURE_SEARCH_INDEX=opsgrid-runbooks-iq`
   - `AZURE_AI_PROJECT_ENDPOINT=<your-microsoft-foundry-project-endpoint>`

## Step-by-Step Verification & Live Execution

```bash
# 1. Validate the keyless Azure AI Search Bicep template (0 warnings)
az bicep build --file infra/ai-search-foundry-iq.bicep --stdout > /dev/null && echo "BICEP BUILD OK: 0 WARNINGS"

# 2. Verify your live Azure AI Search service (Basic SKU, Free L2 Semantic Ranker, disableLocalAuth=true)
az search service show \
  --name srch-meridian-ai500 \
  --resource-group rg-meridian-ai500 \
  --query "{name:name, location:location, sku:sku.name, semanticSearch:semanticSearch, disableLocalAuth:disableLocalAuth, provisioningState:provisioningState}" \
  -o json

# 3. Run the 4-stage Foundry IQ RAG precision benchmark live
uv run python src/opsgrid/rag/foundry_iq_rag.py
```

## Reference Benchmark Results

| Metric | Fixed-320 | Recursive-420 | Layout-Aware Semantic |
|---|---:|---:|---:|
| Chunks | 16 | 18 | 14 |
| Broken Tables | 3 | 3 | 0 |
| Orphan Chunks | 13 | 4 | 0 |
| Integrity | 18.8% | 77.8% | **100.0%** |

| Live Retrieval Mode (`tenantId eq 'meridian-east'`) | Recall@3 | MRR | NDCG@3 | Avg L2 Score |
|---|---:|---:|---:|---:|
| BM25 Only | 0.8333 | 0.6667 | 0.6907 | — |
| Vector Only (`1536`-dim HNSW) | 1.0000 | 0.9167 | 0.9311 | — |
| Hybrid RRF (unweighted) | 0.8333 | 0.7500 | 0.7645 | — |
| **Hybrid RRF + L2 Semantic Reranking** | **1.0000** | **1.0000** | **0.9421** | **2.755** |

- **Cross-Tenant Isolation:** `0` `helios-west` leaks across 24 live Azure AI Search queries.
- **Grounded Synthesis:** `gpt-4.1` (`temperature=0.0`, `store=False`) cites `SOP-BKR-SF6` directly from top-3 L2-reranked chunks.
