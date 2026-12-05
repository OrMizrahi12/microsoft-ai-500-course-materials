"""Lesson 3.4: Dynamic Multi-Agent Knowledge Router, ACL Trimming & MCP Grounding."""
from __future__ import annotations

import hashlib
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from azure.cosmos import CosmosClient
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from azure.search.documents import SearchClient
from azure.search.documents.models import QueryType, VectorizedQuery
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp_knowledge_server import McpKnowledgeClient, McpKnowledgeServer

SourceName = Literal[
    "foundry_iq_search", "cosmos_sharded_diskann", "mcp_knowledge_server"
]
IntentName = Literal[
    "sop_procedure", "incident_history", "live_advisory", "multi_source_escalation"
]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")
GUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I
)
SECRET_MARKERS = ("accountkey", "sharedaccesssignature", "sig=")


class RouteDecision(BaseModel):
    """Structured Foundry v2 gpt-4.1-mini routing decision for a specialist query."""

    intent: IntentName
    selected_sources: list[SourceName] = Field(min_length=1)
    substation_id: str = "EAST-04"
    breaker_id: str = "BRK-E04-12"
    rationale: str


class EvidenceItem(BaseModel):
    """Single provenance-tagged evidence record returned from any backend."""

    source: SourceName
    provenance_uri: str
    tenant_id: str
    title: str
    score: float
    snippet: str


class ProvenanceEvidenceBundle(BaseModel):
    """Deduplicated multi-source evidence bundle shared across specialist agents."""

    cache_key: str
    tenant_id: str
    intent: IntentName
    selected_sources: list[SourceName]
    items: list[EvidenceItem]
    cache_hit: bool
    backend_calls_executed: int
    backend_calls_saved: int
    cross_tenant_leaks: int


class MultiSourceGroundedBrief(BaseModel):
    """Structured GPT-4.1 synthesis grounded with exact cross-source provenance URIs."""

    executive_summary: str
    prohibited_action: str
    recommended_action: str
    cited_uris: list[str] = Field(min_length=3)
    sources_represented: list[str] = Field(min_length=3)


class KnowledgeRouterAudit(BaseModel):
    """Single-screen 22-line verified audit artifact for Lesson 3.4."""

    lesson: str
    models: str
    mcp_protocol_and_tools: str
    sop_route_and_uri: str
    sop_l2_reranker_score: float
    incident_route_and_uri: str
    incident_diskann_score_ru: str
    escalation_sources_count: int
    selective_calls_skipped: int
    mcp_cross_tenant_probe: str
    mcp_restricted_role_probe: str
    total_cross_tenant_leaks: int
    diagnostics_cache_hit: bool
    auditor_cache_hit: bool
    auditor_duplicate_calls_saved: int
    grounded_uri_aisearch: str
    grounded_uri_cosmos: str
    grounded_uri_mcp: str
    total_latency_ms: int


def derive_openai_v1_url(project_endpoint: str) -> str:
    """Derive keyless Microsoft Foundry OpenAI v1 base URL."""
    host = urlparse(project_endpoint).hostname or ""
    account_name = host.split(".")[0]
    return f"https://{account_name}.openai.azure.com/openai/v1/"


def save_checked_json(path: Path, payload: str) -> None:
    """Block any GUID, email, phone, or secret fragment in saved audit output."""
    for pattern in (EMAIL_RE, PHONE_RE, GUID_RE):
        if pattern.search(payload):
            raise ValueError("Privacy gate blocked PII or GUID in audit output")
    low = payload.lower()
    if any(marker in low for marker in SECRET_MARKERS):
        raise ValueError("Privacy gate blocked secret fragment in audit output")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload + "\n", encoding="utf-8")


class DynamicKnowledgeRouter:
    """Routes specialist queries across AI Search, Cosmos DiskANN, and MCP."""

    def __init__(
        self,
        policy: dict[str, Any],
        project_endpoint: str,
        search_endpoint: str,
        search_index: str,
        cosmos_endpoint: str,
        cosmos_db: str,
        cosmos_container: str,
        mcp_url: str,
        router_model: str,
        synthesis_model: str,
        embedding_model: str,
    ) -> None:
        self.policy = policy
        self.router_model = router_model
        self.synthesis_model = synthesis_model
        self.embedding_model = embedding_model
        self.credential = DefaultAzureCredential()
        token_provider = get_bearer_token_provider(
            self.credential, "https://cognitiveservices.azure.com/.default"
        )
        self.foundry_oai = OpenAI(
            base_url=derive_openai_v1_url(project_endpoint),
            api_key=token_provider,
        )
        self.search_client = SearchClient(
            endpoint=search_endpoint,
            index_name=search_index,
            credential=self.credential,
        )
        self.cosmos_client = CosmosClient(cosmos_endpoint, credential=self.credential)
        self.cosmos_container = (
            self.cosmos_client.get_database_client(cosmos_db).get_container_client(
                cosmos_container
            )
        )
        self.mcp_client = McpKnowledgeClient(mcp_url)
        self.cache_ttl_s = int(policy["cross_agent_grounding_cache"]["ttl_seconds"])
        self._grounding_cache: dict[str, tuple[float, ProvenanceEvidenceBundle]] = {}
        self.last_cosmos_ru: float = 0.0

    def embed_query(self, text: str) -> list[float]:
        resp = self.foundry_oai.embeddings.create(
            model=self.embedding_model, input=text, dimensions=1536
        )
        return list(resp.data[0].embedding)

    def classify_and_route(self, query: str) -> RouteDecision:
        """Classify specialist intent via live Foundry v2 gpt-4.1-mini."""
        rules_text = yaml.safe_dump(self.policy["intent_routing_rules"], sort_keys=False)
        resp = self.foundry_oai.responses.parse(
            model=self.router_model,
            temperature=0.0,
            store=False,
            input=[
                {
                    "role": "system",
                    "content": (
                        "You are the Meridian OpsGrid Dynamic Knowledge Router. "
                        "Select ONLY the minimum sources required by policy:\n"
                        f"{rules_text}\n"
                        "- SOP/runbook rules -> sop_procedure -> [foundry_iq_search]\n"
                        "- Historical incident memory -> incident_history -> [cosmos_sharded_diskann]\n"
                        "- Live advisory or telemetry only -> live_advisory -> [mcp_knowledge_server]\n"
                        "- Full escalation asking for SOP + prior incident + live telemetry -> "
                        "multi_source_escalation -> all 3 sources."
                    ),
                },
                {"role": "user", "content": query},
            ],
            text_format=RouteDecision,
        )
        decision = resp.output_parsed
        assert decision is not None
        return decision

    def query_foundry_iq_search(
        self, tenant_id: str, query: str, top_k: int = 2
    ) -> tuple[list[EvidenceItem], int]:
        """Source 1: Live Azure AI Search Hybrid + L2 Semantic Rerank with OData trim."""
        vec = self.embed_query(query)
        rows = list(
            self.search_client.search(
                search_text=query,
                vector_queries=[
                    VectorizedQuery(
                        vector=vec, k_nearest_neighbors=8, fields="contentVector"
                    )
                ],
                filter=f"tenantId eq '{tenant_id}'",
                query_type=QueryType.SEMANTIC,
                semantic_configuration_name="opsgrid-semantic-cfg",
                top=top_k,
                select=["id", "tenantId", "sopCode", "sectionTitle", "content"],
            )
        )
        items: list[EvidenceItem] = []
        leaks = 0
        for row in rows:
            row_tenant = str(row.get("tenantId", ""))
            if row_tenant != tenant_id:
                leaks += 1
                continue
            score = round(float(row.get("@search.reranker_score") or 0.0), 3)
            items.append(
                EvidenceItem(
                    source="foundry_iq_search",
                    provenance_uri=f"aisearch://opsgrid-runbooks-iq/{row['id']}",
                    tenant_id=row_tenant,
                    title=f"{row['sopCode']} - {row['sectionTitle']}",
                    score=score,
                    snippet=str(row["content"])[:260],
                )
            )
        return items, leaks

    def query_cosmos_diskann(
        self, tenant_id: str, query: str, top_k: int = 2
    ) -> tuple[list[EvidenceItem], int]:
        """Source 2: Live Cosmos DB Sharded DiskANN scoped by MultiHash partition key."""
        vec = self.embed_query(query)
        sql = (
            "SELECT TOP @k c.id, c.tenantId, c.incidentId, c.provenanceId, c.summary, "
            "VectorDistance(c.embedding, @q) AS similarity "
            "FROM c WHERE IS_DEFINED(c.embedding) "
            "ORDER BY VectorDistance(c.embedding, @q)"
        )
        rows = list(
            self.cosmos_container.query_items(
                query=sql,
                parameters=[
                    {"name": "@k", "value": top_k},
                    {"name": "@q", "value": vec},
                ],
                partition_key=[tenant_id, "semantic"],
            )
        )
        hdrs = self.cosmos_container.client_connection.last_response_headers or {}
        self.last_cosmos_ru = round(float(hdrs.get("x-ms-request-charge", 0.0)), 2)

        items: list[EvidenceItem] = []
        leaks = 0
        for row in rows:
            row_tenant = str(row.get("tenantId", ""))
            if row_tenant != tenant_id:
                leaks += 1
                continue
            items.append(
                EvidenceItem(
                    source="cosmos_sharded_diskann",
                    provenance_uri=f"cosmos://agent-memories-isolated/{row['id']}",
                    tenant_id=row_tenant,
                    title=f"{row.get('incidentId')} ({row.get('provenanceId')})",
                    score=round(float(row.get("similarity", 0.0)), 4),
                    snippet=str(row.get("summary", ""))[:260],
                )
            )
        return items, leaks

    def query_mcp_knowledge(
        self,
        tenant_id: str,
        agent_role: str,
        substation_id: str,
        breaker_id: str,
    ) -> tuple[list[EvidenceItem], int]:
        """Source 3: Live MCP JSON-RPC 2.0 Streamable HTTP server with ACL check."""
        items: list[EvidenceItem] = []
        leaks = 0
        calls = [
            (
                "get_substation_advisory",
                {
                    "tenant_id": tenant_id,
                    "agent_role": agent_role,
                    "substation_id": substation_id,
                },
            ),
            (
                "get_breaker_telemetry",
                {
                    "tenant_id": tenant_id,
                    "agent_role": agent_role,
                    "breaker_id": breaker_id,
                },
            ),
        ]
        for tool_name, arguments in calls:
            is_err, body = self.mcp_client.call_tool(tool_name, arguments)
            if is_err:
                continue
            if body.get("tenant_id") != tenant_id:
                leaks += 1
                continue
            items.append(
                EvidenceItem(
                    source="mcp_knowledge_server",
                    provenance_uri=str(body["provenance_uri"]),
                    tenant_id=str(body["tenant_id"]),
                    title=str(body.get("title") or f"Live Telemetry {breaker_id}"),
                    score=1.0,
                    snippet=str(body["summary"])[:260],
                )
            )
        return items, leaks

    def _make_cache_key(
        self, tenant_id: str, query: str, sources: list[SourceName]
    ) -> str:
        norm = f"{tenant_id}|{'|'.join(sorted(sources))}|{query.strip().lower()}"
        digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]
        return f"{tenant_id}:{digest}"

    def retrieve_grounded_bundle(
        self,
        tenant_id: str,
        agent_role: str,
        query: str,
        decision: RouteDecision,
    ) -> ProvenanceEvidenceBundle:
        """Execute routed retrieval once, deduplicate URIs, and serve cache hits."""
        allowed = set(
            self.policy["acl_role_matrix"].get(agent_role, {}).get("allowed_sources", [])
        )
        permitted_sources = [s for s in decision.selected_sources if s in allowed]
        cache_key = self._make_cache_key(tenant_id, query, permitted_sources)

        now = time.monotonic()
        cached = self._grounding_cache.get(cache_key)
        if cached is not None and (now - cached[0]) < self.cache_ttl_s:
            prior = cached[1]
            return prior.model_copy(
                update={
                    "cache_hit": True,
                    "backend_calls_executed": 0,
                    "backend_calls_saved": len(permitted_sources),
                }
            )

        raw_items: list[EvidenceItem] = []
        total_leaks = 0
        calls_executed = 0

        for src in permitted_sources:
            calls_executed += 1
            if src == "foundry_iq_search":
                found, leaks = self.query_foundry_iq_search(tenant_id, query, top_k=2)
            elif src == "cosmos_sharded_diskann":
                found, leaks = self.query_cosmos_diskann(tenant_id, query, top_k=2)
            else:
                found, leaks = self.query_mcp_knowledge(
                    tenant_id, agent_role, decision.substation_id, decision.breaker_id
                )
            raw_items.extend(found)
            total_leaks += leaks

        deduped: list[EvidenceItem] = []
        seen_uris: set[str] = set()
        for item in raw_items:
            if item.provenance_uri not in seen_uris:
                seen_uris.add(item.provenance_uri)
                deduped.append(item)

        bundle = ProvenanceEvidenceBundle(
            cache_key=cache_key,
            tenant_id=tenant_id,
            intent=decision.intent,
            selected_sources=permitted_sources,
            items=deduped,
            cache_hit=False,
            backend_calls_executed=calls_executed,
            backend_calls_saved=0,
            cross_tenant_leaks=total_leaks,
        )
        self._grounding_cache[cache_key] = (now, bundle)
        return bundle

    def synthesize_multi_source_brief(
        self, query: str, bundle: ProvenanceEvidenceBundle
    ) -> MultiSourceGroundedBrief:
        """Ground live Foundry v2 gpt-4.1 on all 3 sources with exact provenance URIs."""
        evidence_lines = "\n\n".join(
            f"[{it.source}] URI={it.provenance_uri}\n"
            f"Title: {it.title}\nEvidence: {it.snippet}"
            for it in bundle.items
        )
        resp = self.foundry_oai.responses.parse(
            model=self.synthesis_model,
            temperature=0.0,
            store=False,
            input=[
                {
                    "role": "system",
                    "content": (
                        "You are Meridian OpsGrid's Compliance Auditor synthesizing an "
                        "incident response brief. Use ONLY the provided evidence items. "
                        "In cited_uris, include at least one exact provenance URI from "
                        "EVERY source present: aisearch://..., cosmos://..., and mcp://.... "
                        "In sources_represented, list the source names cited."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Escalation Question: {query}\n\nVerified Bundle:\n{evidence_lines}",
                },
            ],
            text_format=MultiSourceGroundedBrief,
        )
        brief = resp.output_parsed
        assert brief is not None
        return brief

    def close(self) -> None:
        self.foundry_oai.close()
        self.search_client.close()
        self.credential.close()


def main() -> None:
    load_dotenv()
    policy = yaml.safe_load(
        Path("architecture/knowledge-routing-policy.yaml").read_text(encoding="utf-8")
    )
    t0 = time.perf_counter()

    with McpKnowledgeServer(host="127.0.0.1", port=8765) as mcp_server:
        router = DynamicKnowledgeRouter(
            policy=policy,
            project_endpoint=os.environ["AZURE_AI_PROJECT_ENDPOINT"],
            search_endpoint=os.environ["AZURE_SEARCH_ENDPOINT"],
            search_index=os.environ.get("AZURE_SEARCH_INDEX", "opsgrid-runbooks-iq"),
            cosmos_endpoint=os.environ["COSMOS_ENDPOINT"],
            cosmos_db=os.environ.get("COSMOS_DATABASE", "opsgrid-memory"),
            cosmos_container="agent-memories-isolated",
            mcp_url=mcp_server.url,
            router_model=os.environ.get("FOUNDRY_FAST_MODEL", "gpt-4.1-mini"),
            synthesis_model=os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1"),
            embedding_model=os.environ.get(
                "FOUNDRY_EMBEDDING_MODEL", "text-embedding-3-large"
            ),
        )
        try:
            init_info = router.mcp_client.initialize()
            mcp_tools = [t["name"] for t in router.mcp_client.list_tools()]

            q_sop = (
                "What is the emergency SF6 lockout earthing blade prohibition "
                "in SOP-BKR-SF6?"
            )
            d_sop = router.classify_and_route(q_sop)
            b_sop = router.retrieve_grounded_bundle(
                "meridian-east", "diagnostics-specialist", q_sop, d_sop
            )

            q_inc = (
                "What prior incident happened on EAST-04 breaker BRK-E04-12 with "
                "bushing thermal spike 94.2C and firmware rollback?"
            )
            d_inc = router.classify_and_route(q_inc)
            b_inc = router.retrieve_grounded_bundle(
                "meridian-east", "diagnostics-specialist", q_inc, d_inc
            )
            cosmos_ru = router.last_cosmos_ru

            q_esc = (
                "P1 escalation on EAST-04 breaker BRK-E04-12: combine SOP-BKR-SF6 "
                "earthing lockout prohibitions, prior 94.2C thermal incident history, "
                "and live EAST-04 substation advisory plus BRK-E04-12 breaker telemetry."
            )
            d_esc = router.classify_and_route(q_esc)
            b_diag = router.retrieve_grounded_bundle(
                "meridian-east", "diagnostics-specialist", q_esc, d_esc
            )

            err_xt, res_xt = router.mcp_client.call_tool(
                "get_substation_advisory",
                {
                    "tenant_id": "meridian-east",
                    "agent_role": "diagnostics-specialist",
                    "substation_id": "WEST-04",
                },
            )
            err_role, res_role = router.mcp_client.call_tool(
                "get_breaker_telemetry",
                {
                    "tenant_id": "meridian-east",
                    "agent_role": "readonly-observer",
                    "breaker_id": "BRK-E04-12",
                },
            )

            b_auditor = router.retrieve_grounded_bundle(
                "meridian-east", "compliance-auditor", q_esc, d_esc
            )
            brief = router.synthesize_multi_source_brief(q_esc, b_auditor)
        finally:
            router.close()

    total_ms = round((time.perf_counter() - t0) * 1000)
    total_leaks = (
        b_sop.cross_tenant_leaks
        + b_inc.cross_tenant_leaks
        + b_diag.cross_tenant_leaks
        + int(res_xt.get("leaked_records", 0))
        + int(res_role.get("leaked_records", 0))
    )
    skipped_calls = (3 - len(b_sop.selected_sources)) + (3 - len(b_inc.selected_sources))
    uri_ai = next(u for u in brief.cited_uris if u.startswith("aisearch://"))
    uri_co = next(u for u in brief.cited_uris if u.startswith("cosmos://"))
    uri_mc = next(u for u in brief.cited_uris if u.startswith("mcp://"))

    assert d_sop.selected_sources == ["foundry_iq_search"]
    assert d_inc.selected_sources == ["cosmos_sharded_diskann"]
    assert set(d_esc.selected_sources) == {
        "foundry_iq_search",
        "cosmos_sharded_diskann",
        "mcp_knowledge_server",
    }
    assert err_xt and res_xt["code"] == "ACL_DENIED"
    assert err_role and res_role["code"] == "ACL_DENIED"
    assert total_leaks == 0
    assert b_auditor.cache_hit and b_auditor.backend_calls_executed == 0
    assert b_auditor.backend_calls_saved == 3

    audit = KnowledgeRouterAudit(
        lesson="03-04-dynamic-knowledge-routing-and-mcp-knowledge-sources",
        models=f"{router.router_model} (router) + {router.synthesis_model} (synthesis)",
        mcp_protocol_and_tools=f"{init_info['protocolVersion']} | {', '.join(mcp_tools)}",
        sop_route_and_uri=f"1/3 foundry_iq_search -> {b_sop.items[0].provenance_uri}",
        sop_l2_reranker_score=b_sop.items[0].score,
        incident_route_and_uri=f"1/3 cosmos_sharded_diskann -> {b_inc.items[0].provenance_uri}",
        incident_diskann_score_ru=f"cos={b_inc.items[0].score} ({cosmos_ru} RU)",
        escalation_sources_count=len(b_diag.selected_sources),
        selective_calls_skipped=skipped_calls,
        mcp_cross_tenant_probe=f"{res_xt['code']} (WEST-04, 0 leaked)",
        mcp_restricted_role_probe=f"{res_role['code']} (readonly-observer, 0 leaked)",
        total_cross_tenant_leaks=total_leaks,
        diagnostics_cache_hit=b_diag.cache_hit,
        auditor_cache_hit=b_auditor.cache_hit,
        auditor_duplicate_calls_saved=b_auditor.backend_calls_saved,
        grounded_uri_aisearch=uri_ai,
        grounded_uri_cosmos=uri_co,
        grounded_uri_mcp=uri_mc,
        total_latency_ms=total_ms,
    )
    audit_path = Path("artifacts/knowledge-router-audit.json")
    save_checked_json(audit_path, audit.model_dump_json(indent=2))

    print(f"MERIDIAN OPSGRID - DYNAMIC KNOWLEDGE ROUTER ({total_ms} ms)")
    print("[1/4] Selective Routing via Foundry v2 gpt-4.1-mini (3 Query Types)")
    print(f"  SOP (1/3):   foundry_iq_search | L2={b_sop.items[0].score} | bkr-earthing-prohibition")
    print(f"  Hist (1/3):  cosmos_sharded_diskann | cos={b_inc.items[0].score} | {cosmos_ru} RU")
    print(f"  Esc (3/3):   AI Search + Cosmos DiskANN + MCP | {skipped_calls} calls skipped")
    print("[2/4] Cross-Source Tenant & Role ACL Security Trimming")
    print(f"  OData + MultiHash: {total_leaks} helios-west leaks | MCP: {init_info['protocolVersion']}")
    print(f"  MCP Cross-Tenant (WEST-04): {res_xt['code']} | Readonly Role: {res_role['code']}")
    print("[3/4] Cross-Agent Grounding Cache & Provenance Deduplication")
    print(
        f"  Diagnostics: cache_hit={b_diag.cache_hit} | calls={b_diag.backend_calls_executed} | "
        f"uris={len(b_diag.items)} | key={b_diag.cache_key}"
    )
    print(
        f"  Auditor:     cache_hit={b_auditor.cache_hit}  | calls={b_auditor.backend_calls_executed} | "
        f"saved={b_auditor.backend_calls_saved} duplicate calls"
    )
    print("[4/4] Live Foundry v2 gpt-4.1 Multi-Source Grounded Citations")
    print(f"  URI 1: {uri_ai}")
    print(f"  URI 2: {uri_co}")
    print(f"  URI 3: {uri_mc}")
    print(f"  Audit: {audit_path} (0 leaks, MCP server stopped)")
    print("DYNAMIC KNOWLEDGE ROUTER PASSED: 3 LIVE SOURCES + ACL + CACHE")


if __name__ == "__main__":
    main()
