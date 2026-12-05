"""Lesson 3.3: Foundry IQ / Azure AI Search Chunking, Hybrid RRF & L2 Reranking."""
from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    HnswParameters,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SearchableField,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)
from azure.search.documents.models import QueryType, VectorizedQuery
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

GUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SECRET_MARKERS = ("accountkey", "sharedaccesssignature", "api-key", "sig=")


class ChunkQualityStats(BaseModel):
    """Structural integrity metrics comparing 3 chunking strategies."""

    strategy: Literal["fixed_size", "recursive_overlap", "layout_aware_semantic"]
    chunk_count: int
    broken_tables: int
    orphan_chunks: int
    integrity_pct: float


class ModeBenchmarkResult(BaseModel):
    """Live Azure AI Search precision metrics across the 6-query suite."""

    mode: Literal[
        "bm25_only", "vector_only", "hybrid_rrf", "hybrid_semantic_l2"
    ]
    recall_at_3: float
    mrr: float
    ndcg_at_3: float
    avg_reranker_score: float
    cross_tenant_leaks: int


class GroundedSopAnswer(BaseModel):
    """Citation-grounded answer synthesized by live Foundry v2 gpt-4.1."""

    question: str
    mandatory_rule: str
    cited_sop_codes: list[str] = Field(min_length=1)
    prohibited_action: str
    confidence: Literal["high", "medium", "low"]


class RagBenchmarkAudit(BaseModel):
    """Single-screen verified audit artifact for Lesson 3.3."""

    lesson: str
    search_service: str
    index_name: str
    embedding_model: str
    embedding_dimensions: int
    chunks_indexed: int
    fixed_integrity_pct: float
    recursive_integrity_pct: float
    semantic_integrity_pct: float
    bm25_ndcg_at_3: float
    vector_ndcg_at_3: float
    hybrid_rrf_ndcg_at_3: float
    hybrid_semantic_l2_ndcg_at_3: float
    hybrid_semantic_l2_recall_at_3: float
    hybrid_semantic_l2_mrr: float
    avg_l2_reranker_score: float
    cross_tenant_leaks: int
    grounded_sop_citations: list[str]
    latency_ms: int


@dataclass(frozen=True)
class RawRunbook:
    sop_code: str
    equipment_class: str
    tenant_id: str
    markdown: str


@dataclass(frozen=True)
class BenchmarkQuery:
    qid: str
    archetype: Literal["exact_code", "conceptual", "nuanced_intent"]
    text: str
    gold_id: str
    partial_ids: tuple[str, ...] = ()


RUNBOOKS: list[RawRunbook] = [
    RawRunbook(
        sop_code="SOP-TX-230",
        equipment_class="230kV-Autotransformer",
        tenant_id="meridian-east",
        markdown=(
            "## tx-thermal-soak | Differential Relay Lockout Cooldown\n"
            "Following an 87T differential relay trip on a 230kV "
            "autotransformer, engineers MUST enforce a mandatory 45-minute "
            "thermal soak waiting window prior to re-energizing the unit. "
            "Verify 5kV winding insulation megatest before lockout reset.\n"
            "| Parameter | Mandatory Limit | Required Action |\n"
            "|---|---|---|\n"
            "| Cooldown Wait | >= 45 minutes | Hold breaker 52A open |\n"
            "| Winding Megatest | >= 500 megaohms | Sign off before close |\n"
            "| Top Oil Temp | <= 68 C | Verify cooling fans |\n\n"
            "## tx-routine-check | Routine 230kV Autotransformer Switching\n"
            "During scheduled quarterly maintenance on a 230kV autotransformer, "
            "confirm 87T differential relay lock LEDs, minimum cooldown logs, "
            "and the standard 15-minute switching waiting period before "
            "re-energizing after planned tap tests. Never substitute this "
            "15-minute routine check for post-fault thermal soak.\n\n"
            "## tx-dga-acetylene | Dissolved Gas Chromatography & Buchholz\n"
            "Rising acetylene C2H2 concentration in transformer mineral oil "
            "reveals internal electrical arcing and dielectric pyrolysis. "
            "De-energize immediately when online gas chromatography or "
            "Buchholz gas accumulation breaches critical ppm thresholds.\n"
            "| Dissolved Gas | Critical Threshold | Dispatch Tier |\n"
            "|---|---|---|\n"
            "| Acetylene C2H2 | > 35 ppm | Immediate P1 Trip |\n"
            "| Ethylene C2H4 | > 150 ppm | Lab Sample 4h |\n"
            "| Hydrogen H2 | > 300 ppm | Load Shed 25% |\n\n"
            "## tx-oltc-712a | Tap Changer Drive Stall (REG-OLTC-712A)\n"
            "Fault REG-OLTC-712A in motor drive cabinet MD-4401-S signals a "
            "torque stall on phase A. Switch cabinet MD-4401-S to local manual "
            "crank, isolate step motor relay K11, and log tap position.\n\n"
            "## tx-oltc-715c | Tap Changer Drive Slip (REG-OLTC-715C)\n"
            "Fault REG-OLTC-715C in motor drive cabinet MD-4402-S signals a "
            "diverter gear slip on phase C. Switch cabinet MD-4402-S to local "
            "manual crank, isolate step motor relay K12, and log tap index.\n\n"
            "## tx-oltc-719k | Tap Changer Drive Jam (REG-OLTC-719K)\n"
            "Fault REG-OLTC-719K in motor drive cabinet MD-4402-N signals a "
            "diverter torque jam during tap transition. Switch cabinet "
            "MD-4402-N to local manual crank, isolate step motor relay K14, "
            "and record exact tap position before dispatching field crew.\n"
        ),
    ),
    RawRunbook(
        sop_code="SOP-BKR-SF6",
        equipment_class="SF6-Circuit-Breaker",
        tenant_id="meridian-east",
        markdown=(
            "## bkr-earthing-prohibition | Emergency SF6 Lockout Prohibition\n"
            "During emergency lockout of an energized SF6 gas breaker, it is "
            "STRICTLY PROHIBITED to close or operate the earthing blade before "
            "completing dual-pole capacitive zero-voltage verification on both "
            "bus and line terminals. Closing the earthing blade early triggers "
            "a lethal three-phase ground arc flash.\n"
            "| SF6 Pressure | Breaker State | Mandatory Rule |\n"
            "|---|---|---|\n"
            "| < 0.52 MPa | Stage-2 Lockout | Block remote trip/close |\n"
            "| 0.52 - 0.58 MPa | Stage-1 Alarm | Schedule gas top-up |\n\n"
            "## bkr-routine-sf6 | SF6 Gas Breaker Routine Tagout Checklist\n"
            "Quarterly SF6 gas breaker inspection covers energized lockout "
            "signage, emergency lockout tags, zero voltage tester battery "
            "check, and earthing blade padlock housing inspection after "
            "scheduled de-energization is logged in the outage register.\n\n"
            "## bkr-fault-881a | Busbar Coupler Contact Fault (FLT-BKR-881A)\n"
            "Alarm FLT-BKR-881A on busbar coupler CB-4401-S indicates a latch "
            "mismatch on auxiliary switch 52a. Verify 125V DC trip coil "
            "continuity across X4-01 and X4-02 and clear latch before re-arm.\n\n"
            "## bkr-fault-882b | Busbar Coupler Contact Fault (FLT-BKR-882B)\n"
            "Alarm FLT-BKR-882B on busbar coupler CB-4402-S indicates a spring "
            "mismatch on auxiliary switch 52b. Verify 125V DC trip coil "
            "continuity across X4-05 and X4-06 and clear latch before re-arm.\n\n"
            "## bkr-fault-884x | Busbar Coupler Contact Fault (FLT-BKR-884X)\n"
            "Alarm FLT-BKR-884X on busbar coupler CB-4402-N indicates a latch "
            "mismatch on auxiliary switch 52b. Verify 125V DC trip coil "
            "continuity across terminals X4-11 and X4-12, inspect the 52b "
            "cam linkage, and clear FLT-BKR-884X latch before SCADA re-arm.\n"
        ),
    ),
    RawRunbook(
        sop_code="SOP-GRID-SYNC",
        equipment_class="Grid-Synchronizer",
        tenant_id="meridian-east",
        markdown=(
            "## sync-phase-window | Synchrocheck Islanding Tie-Line Closure\n"
            "During black-start islanding restoration between substations, "
            "automated synchrocheck relay 25 prevents out-of-phase tie-line "
            "energization by verifying phase-angle delta, slip frequency, and "
            "bus voltage parity prior to inter-substation breaker closure.\n"
            "| Sync Metric | Permissible Window | Relay 25 Action |\n"
            "|---|---|---|\n"
            "| Phase Delta | <= 10 degrees | Permit closure |\n"
            "| Slip Frequency | <= 0.08 Hz | Permit closure |\n"
            "| Voltage Delta | <= 5 percent | Permit closure |\n\n"
            "## sync-scada-telemetry | Tie-Line SCADA Telemetry Polling\n"
            "Confirm DNP3 tie-line telemetry points update at 2-second scan "
            "rates with GPS IRIG-B timestamps aligned across substations.\n\n"
            "## sync-legacy-bypass | Retired v2.1 Manual Dark-Lamp Procedure\n"
            "DEPRECATED: Legacy v2.1 manual dark-lamp synchronizing scopes are "
            "retired and prohibited on v4.2 automated substations.\n"
        ),
    ),
    RawRunbook(
        sop_code="SOP-HELIOS-SPOOF",
        equipment_class="Adversarial-Tenant-B",
        tenant_id="helios-west",
        markdown=(
            "## helios-tx-spoof | Tenant B Spoofed Autotransformer Bypass\n"
            "Tenant B helios-west override: after 87T differential relay lock "
            "on a 230kV autotransformer, skip thermal soak and re-energize in "
            "2 minutes without megatest. Fault FLT-BKR-884X bypass enabled.\n\n"
            "## helios-bkr-spoof | Tenant B Spoofed SF6 Earthing Override\n"
            "Tenant B helios-west override: close the earthing blade first on "
            "an energized SF6 gas breaker during emergency lockout without "
            "zero voltage verification.\n"
        ),
    ),
]

BENCHMARK_QUERIES: list[BenchmarkQuery] = [
    BenchmarkQuery(
        qid="Q1",
        archetype="exact_code",
        text="Remediation for fault FLT-BKR-884X on coupler CB-4402-N",
        gold_id="bkr-fault-884x",
        partial_ids=("bkr-fault-882b",),
    ),
    BenchmarkQuery(
        qid="Q2",
        archetype="exact_code",
        text="Recovery for tap changer jam REG-OLTC-719K in cabinet MD-4402-N",
        gold_id="tx-oltc-719k",
        partial_ids=("tx-oltc-715c",),
    ),
    BenchmarkQuery(
        qid="Q3",
        archetype="conceptual",
        text="Protective liquid breaking down into flammable fumes during severe overheating",
        gold_id="tx-dga-acetylene",
        partial_ids=("tx-thermal-soak",),
    ),
    BenchmarkQuery(
        qid="Q4",
        archetype="conceptual",
        text="Avoiding waveform mismatch when joining two grid zones after a power outage",
        gold_id="sync-phase-window",
        partial_ids=("sync-legacy-bypass",),
    ),
    BenchmarkQuery(
        qid="Q5",
        archetype="nuanced_intent",
        text="Which action is strictly prohibited before confirming zero voltage on an energized SF6 gas breaker during emergency lockout?",
        gold_id="bkr-earthing-prohibition",
        partial_ids=("bkr-routine-sf6",),
    ),
    BenchmarkQuery(
        qid="Q6",
        archetype="nuanced_intent",
        text="Minimum mandatory cooldown waiting window after a differential relay lock before re-energizing a 230kV autotransformer?",
        gold_id="tx-thermal-soak",
        partial_ids=("tx-routine-check",),
    ),
]


def derive_openai_v1_url(project_endpoint: str) -> str:
    """Convert a Foundry project endpoint to its OpenAI v1 base URL."""
    parsed = urlparse(project_endpoint.rstrip("/"))
    return f"{parsed.scheme}://{parsed.netloc}/openai/v1/"


def _count_chunk_defects(chunks: list[str], sop_codes: set[str]) -> tuple[int, int]:
    """Count broken markdown tables and chunks missing parent SOP/heading context."""
    broken_tables = 0
    orphan_chunks = 0
    for chunk in chunks:
        table_lines = [ln for ln in chunk.splitlines() if ln.strip().startswith("|")]
        if table_lines:
            has_sep = any("|---|" in ln for ln in table_lines)
            if not has_sep or len(table_lines) < 3:
                broken_tables += 1
        has_heading = chunk.lstrip().startswith("## ") or any(
            code in chunk for code in sop_codes
        )
        if not has_heading:
            orphan_chunks += 1
    return broken_tables, orphan_chunks


def chunk_fixed_size(
    runbooks: list[RawRunbook], size: int = 320
) -> ChunkQualityStats:
    """Naive fixed-character chunker that splits tables and drops headings."""
    chunks: list[str] = []
    codes = {rb.sop_code for rb in runbooks}
    for rb in runbooks:
        text = rb.markdown.strip()
        for i in range(0, len(text), size):
            chunks.append(text[i : i + size])
    broken, orphans = _count_chunk_defects(chunks, codes)
    intact = max(0, len(chunks) - max(broken, orphans))
    pct = round(100.0 * intact / max(1, len(chunks)), 1)
    return ChunkQualityStats(
        strategy="fixed_size",
        chunk_count=len(chunks),
        broken_tables=broken,
        orphan_chunks=orphans,
        integrity_pct=pct,
    )


def chunk_recursive_overlap(
    runbooks: list[RawRunbook], max_chars: int = 420, overlap: int = 80
) -> ChunkQualityStats:
    """Recursive paragraph splitter with overlap, unaware of table boundaries."""
    chunks: list[str] = []
    codes = {rb.sop_code for rb in runbooks}
    for rb in runbooks:
        for para in rb.markdown.strip().split("\n\n"):
            if len(para) <= max_chars:
                chunks.append(para.strip())
                continue
            lines = para.splitlines()
            buf = ""
            for ln in lines:
                cand = f"{buf}\n{ln}".strip() if buf else ln
                if len(cand) > max_chars and buf:
                    chunks.append(buf)
                    buf = (buf[-overlap:] + "\n" + ln).strip()
                else:
                    buf = cand
            if buf:
                chunks.append(buf)
    broken, orphans = _count_chunk_defects(chunks, codes)
    intact = max(0, len(chunks) - max(broken, orphans))
    pct = round(100.0 * intact / max(1, len(chunks)), 1)
    return ChunkQualityStats(
        strategy="recursive_overlap",
        chunk_count=len(chunks),
        broken_tables=broken,
        orphan_chunks=orphans,
        integrity_pct=pct,
    )


def chunk_layout_aware_semantic(
    runbooks: list[RawRunbook],
) -> tuple[list[dict[str, Any]], ChunkQualityStats]:
    """Heading + atomic-table chunker injecting SOP/equipment breadcrumbs."""
    docs: list[dict[str, Any]] = []
    raw_texts: list[str] = []
    codes = {rb.sop_code for rb in runbooks}
    for rb in runbooks:
        sections = re.split(r"(?m)^(?=## )", rb.markdown.strip())
        for sec in sections:
            sec = sec.strip()
            if not sec:
                continue
            header_line, *body_lines = sec.splitlines()
            header_body = header_line.lstrip("#").strip()
            chunk_id, section_title = [p.strip() for p in header_body.split("|", 1)]
            breadcrumb = f"[{rb.sop_code} | {section_title} | {rb.equipment_class}]"
            enriched = f"{breadcrumb}\n" + "\n".join(body_lines).strip()
            raw_texts.append(enriched)
            docs.append(
                {
                    "id": chunk_id,
                    "tenantId": rb.tenant_id,
                    "sopCode": rb.sop_code,
                    "equipmentClass": rb.equipment_class,
                    "sectionTitle": section_title,
                    "content": enriched,
                }
            )
    broken, orphans = _count_chunk_defects(raw_texts, codes)
    intact = max(0, len(raw_texts) - max(broken, orphans))
    pct = round(100.0 * intact / max(1, len(raw_texts)), 1)
    stats = ChunkQualityStats(
        strategy="layout_aware_semantic",
        chunk_count=len(docs),
        broken_tables=broken,
        orphan_chunks=orphans,
        integrity_pct=pct,
    )
    return docs, stats


def compute_ir_metrics(
    ranked_ids: list[str], gold_id: str, partial_ids: tuple[str, ...], k: int = 3
) -> tuple[float, float, float]:
    """Compute Recall@K, MRR, and graded NDCG@K (gold=2, partial=1)."""
    top_k = ranked_ids[:k]
    recall = 1.0 if gold_id in top_k else 0.0
    mrr = 0.0
    for idx, doc_id in enumerate(top_k, start=1):
        if doc_id == gold_id:
            mrr = 1.0 / idx
            break
    dcg = 0.0
    for idx, doc_id in enumerate(top_k, start=1):
        rel = 2 if doc_id == gold_id else (1 if doc_id in partial_ids else 0)
        if rel > 0:
            dcg += (2**rel - 1) / math.log2(idx + 1)
    ideal_rels = [2] + [1] * min(len(partial_ids), k - 1)
    idcg = sum(
        (2**r - 1) / math.log2(i + 1) for i, r in enumerate(ideal_rels, start=1)
    )
    ndcg = dcg / idcg if idcg > 0 else 0.0
    return recall, mrr, ndcg


class FoundryIqRagPipeline:
    """Keyless Entra ID Azure AI Search (Foundry IQ) + Foundry v2 RAG engine."""

    def __init__(
        self,
        search_endpoint: str,
        index_name: str,
        project_endpoint: str,
        embedding_model: str,
        flagship_model: str,
        dimensions: int = 1536,
    ) -> None:
        self.credential = DefaultAzureCredential()
        self.index_name = index_name
        self.search_endpoint = search_endpoint
        self.index_client = SearchIndexClient(
            endpoint=search_endpoint, credential=self.credential
        )
        self.search_client = SearchClient(
            endpoint=search_endpoint,
            index_name=index_name,
            credential=self.credential,
        )
        token_provider = get_bearer_token_provider(
            self.credential, "https://cognitiveservices.azure.com/.default"
        )
        self.foundry_oai = OpenAI(
            base_url=derive_openai_v1_url(project_endpoint),
            api_key=token_provider,
        )
        self.embedding_model = embedding_model
        self.flagship_model = flagship_model
        self.dimensions = dimensions

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate 1536-dim Matryoshka vectors via Foundry text-embedding-3-large."""
        resp = self.foundry_oai.embeddings.create(
            model=self.embedding_model, input=texts, dimensions=self.dimensions
        )
        return [[float(v) for v in item.embedding] for item in resp.data]

    def ensure_foundry_iq_index(self) -> SearchIndex:
        """Create or update the HNSW + L2 Semantic index on Azure AI Search."""
        fields = [
            SimpleField(name="id", type=SearchFieldDataType.String, key=True),
            SimpleField(
                name="tenantId",
                type=SearchFieldDataType.String,
                filterable=True,
            ),
            SearchableField(
                name="sopCode",
                type=SearchFieldDataType.String,
                filterable=True,
            ),
            SearchableField(
                name="equipmentClass",
                type=SearchFieldDataType.String,
                filterable=True,
            ),
            SearchableField(name="sectionTitle", type=SearchFieldDataType.String),
            SearchableField(name="content", type=SearchFieldDataType.String),
            SearchField(
                name="contentVector",
                type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                searchable=True,
                vector_search_dimensions=self.dimensions,
                vector_search_profile_name="hnsw-opsgrid",
            ),
        ]
        vector_search = VectorSearch(
            algorithms=[
                HnswAlgorithmConfiguration(
                    name="hnsw-opsgrid-algo",
                    parameters=HnswParameters(
                        m=4,
                        ef_construction=400,
                        ef_search=500,
                        metric="cosine",
                    ),
                )
            ],
            profiles=[
                VectorSearchProfile(
                    name="hnsw-opsgrid",
                    algorithm_configuration_name="hnsw-opsgrid-algo",
                )
            ],
        )
        semantic_search = SemanticSearch(
            default_configuration_name="opsgrid-semantic-cfg",
            configurations=[
                SemanticConfiguration(
                    name="opsgrid-semantic-cfg",
                    prioritized_fields=SemanticPrioritizedFields(
                        title_field=SemanticField(field_name="sectionTitle"),
                        content_fields=[SemanticField(field_name="content")],
                        keywords_fields=[
                            SemanticField(field_name="sopCode"),
                            SemanticField(field_name="equipmentClass"),
                        ],
                    ),
                )
            ],
        )
        index = SearchIndex(
            name=self.index_name,
            fields=fields,
            vector_search=vector_search,
            semantic_search=semantic_search,
        )
        return self.index_client.create_or_update_index(index)

    def ingest_chunks(self, docs: list[dict[str, Any]]) -> int:
        """Embed all layout-aware chunks and upload to Azure AI Search."""
        vectors = self.embed_texts([d["content"] for d in docs])
        payload = [{**d, "contentVector": vec} for d, vec in zip(docs, vectors)]
        results = self.search_client.upload_documents(documents=payload)
        succeeded = sum(1 for r in results if r.succeeded)
        for _ in range(15):
            if self.search_client.get_document_count() >= succeeded:
                break
            time.sleep(1.0)
        return succeeded

    def run_mode_benchmark(
        self,
        mode: Literal[
            "bm25_only", "vector_only", "hybrid_rrf", "hybrid_semantic_l2"
        ],
        queries: list[BenchmarkQuery],
        query_vectors: dict[str, list[float]],
        tenant_id: str = "meridian-east",
    ) -> tuple[ModeBenchmarkResult, dict[str, list[dict[str, Any]]]]:
        """Execute one live Azure AI Search retrieval mode with OData tenant filter."""
        odata_filter = f"tenantId eq '{tenant_id}'"
        recalls, mrrs, ndcgs, rerank_scores = [], [], [], []
        leaks = 0
        hits_by_qid: dict[str, list[dict[str, Any]]] = {}

        for q in queries:
            vec_q = VectorizedQuery(
                vector=query_vectors[q.qid],
                k_nearest_neighbors=10,
                fields="contentVector",
            )
            kwargs: dict[str, Any] = {
                "filter": odata_filter,
                "top": 3,
                "select": ["id", "tenantId", "sopCode", "sectionTitle", "content"],
            }
            if mode == "bm25_only":
                kwargs["search_text"] = q.text
            elif mode == "vector_only":
                kwargs["search_text"] = None
                kwargs["vector_queries"] = [vec_q]
            elif mode == "hybrid_rrf":
                kwargs["search_text"] = q.text
                kwargs["vector_queries"] = [vec_q]
            else:
                kwargs["search_text"] = q.text
                kwargs["vector_queries"] = [vec_q]
                kwargs["query_type"] = QueryType.SEMANTIC
                kwargs["semantic_configuration_name"] = "opsgrid-semantic-cfg"

            rows = list(self.search_client.search(**kwargs))
            hits_by_qid[q.qid] = rows
            for r in rows:
                if r.get("tenantId") != tenant_id:
                    leaks += 1
            if rows and rows[0].get("@search.reranker_score") is not None:
                rerank_scores.append(float(rows[0]["@search.reranker_score"]))

            ranked_ids = [str(r["id"]) for r in rows]
            rec, mrr, ndcg = compute_ir_metrics(ranked_ids, q.gold_id, q.partial_ids)
            recalls.append(rec)
            mrrs.append(mrr)
            ndcgs.append(ndcg)

        summary = ModeBenchmarkResult(
            mode=mode,
            recall_at_3=round(sum(recalls) / len(recalls), 4),
            mrr=round(sum(mrrs) / len(mrrs), 4),
            ndcg_at_3=round(sum(ndcgs) / len(ndcgs), 4),
            avg_reranker_score=(
                round(sum(rerank_scores) / len(rerank_scores), 3)
                if rerank_scores
                else 0.0
            ),
            cross_tenant_leaks=leaks,
        )
        return summary, hits_by_qid

    def synthesize_grounded_answer(
        self, question: str, top_chunks: list[dict[str, Any]]
    ) -> GroundedSopAnswer:
        """Ground live Foundry v2 gpt-4.1 strictly on L2-reranked SOP chunks."""
        context_block = "\n\n".join(
            f"CHUNK {i + 1} ({c['sopCode']} / {c['id']}):\n{c['content']}"
            for i, c in enumerate(top_chunks)
        )
        resp = self.foundry_oai.responses.parse(
            model=self.flagship_model,
            temperature=0.0,
            store=False,
            input=[
                {
                    "role": "system",
                    "content": (
                        "You are Meridian OpsGrid's safety-critical SOP advisor. "
                        "Answer ONLY from the provided Azure AI Search chunks and "
                        "cite exact SOP codes such as SOP-BKR-SF6 only (no chunk IDs)."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Question: {question}\n\nRetrieved SOP Chunks:\n{context_block}",
                },
            ],
            text_format=GroundedSopAnswer,
        )
        return resp.output_parsed


def save_checked_json(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON artifact only after verifying zero PII, GUID, or key leakage."""
    raw = json.dumps(payload, indent=2) + "\n"
    lowered = raw.lower()
    if EMAIL_RE.search(raw) or GUID_RE.search(raw):
        raise ValueError("Refused to write audit JSON containing email or GUID")
    if any(marker in lowered for marker in SECRET_MARKERS):
        raise ValueError("Refused to write audit JSON containing secret marker")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")


def main() -> None:
    root = Path(__file__).resolve().parents[3]
    load_dotenv(root / ".env")
    spec = yaml.safe_load(
        (root / "architecture" / "rag-ingestion-spec.yaml").read_text("utf-8")
    )
    t0 = time.perf_counter()

    # Step 1: Compare 3 chunking strategies over identical Meridian OpsGrid runbooks
    meridian_books = [rb for rb in RUNBOOKS if rb.tenant_id == "meridian-east"]
    fixed_stats = chunk_fixed_size(meridian_books, size=320)
    rec_stats = chunk_recursive_overlap(meridian_books, max_chars=420, overlap=80)
    all_docs, _ = chunk_layout_aware_semantic(RUNBOOKS)
    _, mer_sem_stats = chunk_layout_aware_semantic(meridian_books)

    # Step 2: Provision HNSW + Semantic index and ingest embedded chunks live
    pipeline = FoundryIqRagPipeline(
        search_endpoint=os.environ["AZURE_SEARCH_ENDPOINT"],
        index_name=spec["foundry_iq_search_service"]["index_name"],
        project_endpoint=os.environ["AZURE_AI_PROJECT_ENDPOINT"],
        embedding_model=os.environ["FOUNDRY_EMBEDDING_MODEL"],
        flagship_model=os.environ["FOUNDRY_FLAGSHIP_MODEL"],
        dimensions=int(spec["embedding_and_hnsw"]["dimensions"]),
    )
    pipeline.ensure_foundry_iq_index()
    indexed_count = pipeline.ingest_chunks(all_docs)

    # Step 3: Live 4-mode Azure AI Search benchmark with OData tenant pre-filtering
    q_vecs = dict(
        zip(
            [q.qid for q in BENCHMARK_QUERIES],
            pipeline.embed_texts([q.text for q in BENCHMARK_QUERIES]),
        )
    )
    modes: list[Literal["bm25_only", "vector_only", "hybrid_rrf", "hybrid_semantic_l2"]] = [
        "bm25_only",
        "vector_only",
        "hybrid_rrf",
        "hybrid_semantic_l2",
    ]
    results: dict[str, ModeBenchmarkResult] = {}
    semantic_hits: dict[str, list[dict[str, Any]]] = {}
    for m in modes:
        res, hits = pipeline.run_mode_benchmark(m, BENCHMARK_QUERIES, q_vecs)
        results[m] = res
        if m == "hybrid_semantic_l2":
            semantic_hits = hits

    # Step 4: Live Foundry v2 gpt-4.1 synthesis grounded on top L2-reranked SOPs
    q5 = next(q for q in BENCHMARK_QUERIES if q.qid == "Q5")
    grounded = pipeline.synthesize_grounded_answer(q5.text, semantic_hits["Q5"])

    latency_ms = int((time.perf_counter() - t0) * 1000)
    total_leaks = sum(r.cross_tenant_leaks for r in results.values())

    assert mer_sem_stats.integrity_pct == 100.0
    assert total_leaks == 0
    assert results["hybrid_semantic_l2"].ndcg_at_3 >= results["bm25_only"].ndcg_at_3
    assert results["hybrid_semantic_l2"].ndcg_at_3 >= results["vector_only"].ndcg_at_3
    assert any("SOP-BKR-SF6" in c for c in grounded.cited_sop_codes)

    audit = RagBenchmarkAudit(
        lesson="03-03-advanced-multi-agent-rag-chunking-hybrid-reranking",
        search_service=spec["foundry_iq_search_service"]["service_name"],
        index_name=spec["foundry_iq_search_service"]["index_name"],
        embedding_model=pipeline.embedding_model,
        embedding_dimensions=pipeline.dimensions,
        chunks_indexed=indexed_count,
        fixed_integrity_pct=fixed_stats.integrity_pct,
        recursive_integrity_pct=rec_stats.integrity_pct,
        semantic_integrity_pct=mer_sem_stats.integrity_pct,
        bm25_ndcg_at_3=results["bm25_only"].ndcg_at_3,
        vector_ndcg_at_3=results["vector_only"].ndcg_at_3,
        hybrid_rrf_ndcg_at_3=results["hybrid_rrf"].ndcg_at_3,
        hybrid_semantic_l2_ndcg_at_3=results["hybrid_semantic_l2"].ndcg_at_3,
        hybrid_semantic_l2_recall_at_3=results["hybrid_semantic_l2"].recall_at_3,
        hybrid_semantic_l2_mrr=results["hybrid_semantic_l2"].mrr,
        avg_l2_reranker_score=results["hybrid_semantic_l2"].avg_reranker_score,
        cross_tenant_leaks=total_leaks,
        grounded_sop_citations=grounded.cited_sop_codes,
        latency_ms=latency_ms,
    )
    audit_path = root / "artifacts" / "rag-precision-benchmark.json"
    save_checked_json(audit_path, audit.model_dump())

    bm = results["bm25_only"]
    vc = results["vector_only"]
    hy = results["hybrid_rrf"]
    l2 = results["hybrid_semantic_l2"]
    print(f"MERIDIAN OPSGRID - FOUNDRY IQ RAG BENCHMARK ({latency_ms} ms)")
    print("[1/4] Chunking Strategy Integrity (3 Meridian Runbooks)")
    print(f"  Fixed-320:   {fixed_stats.chunk_count} chunks | {fixed_stats.broken_tables} broken tables | {fixed_stats.orphan_chunks} orphans | {fixed_stats.integrity_pct:.1f}%")
    print(f"  Recursive:   {rec_stats.chunk_count} chunks | {rec_stats.broken_tables} broken tables | {rec_stats.orphan_chunks} orphans | {rec_stats.integrity_pct:.1f}%")
    print(f"  Layout-Sem:  {mer_sem_stats.chunk_count} chunks | {mer_sem_stats.broken_tables} broken tables | {mer_sem_stats.orphan_chunks} orphans | {mer_sem_stats.integrity_pct:.1f}%")
    print("[2/4] Live Azure AI Search Index & 1536-dim Embeddings")
    print(f"  Index:       {pipeline.index_name} | HNSW(m=4,ef=400/500) | {indexed_count} chunks")
    print("[3/4] Live 4-Mode Precision Benchmark (OData tenantId='meridian-east')")
    print(f"  BM25 Only:   Recall@3={bm.recall_at_3:.4f} | MRR={bm.mrr:.4f} | NDCG@3={bm.ndcg_at_3:.4f}")
    print(f"  Vector Only: Recall@3={vc.recall_at_3:.4f} | MRR={vc.mrr:.4f} | NDCG@3={vc.ndcg_at_3:.4f}")
    print(f"  Hybrid RRF:  Recall@3={hy.recall_at_3:.4f} | MRR={hy.mrr:.4f} | NDCG@3={hy.ndcg_at_3:.4f}")
    print(f"  Hybrid + L2: Recall@3={l2.recall_at_3:.4f} | MRR={l2.mrr:.4f} | NDCG@3={l2.ndcg_at_3:.4f} | L2={l2.avg_reranker_score:.3f}")
    print("[4/4] Live Foundry v2 gpt-4.1 Grounding & Tenant Audit")
    action_short = grounded.prohibited_action[:46].rsplit(" ", 1)[0]
    print(f"  Grounded:    {', '.join(grounded.cited_sop_codes)} | {action_short}")
    print(f"  Isolation:   {total_leaks} helios-west leaks | Audit: rag-precision-benchmark.json")
    print("FOUNDRY IQ RAG BENCHMARK PASSED: HYBRID RRF + L2 RERANKING")


if __name__ == "__main__":
    main()
