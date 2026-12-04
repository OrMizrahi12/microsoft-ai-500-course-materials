"""Lesson 3.1: Multi-Agent Memory Service on Azure Cosmos DB & DiskANN."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from azure.ai.projects import AIProjectClient
from azure.core import MatchConditions
from azure.cosmos import CosmosClient, exceptions
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

GUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SECRET_RE = re.compile(r"(AccountKey=|SharedAccessSignature=|sig=)", re.I)


class EpisodicRecord(BaseModel):
    """Tier 1: Short-term episodic session turn stored with 24h TTL."""

    id: str
    tenantId: str
    memoryType: Literal["episodic"] = "episodic"
    sessionId: str
    agentId: str
    turnIndex: int
    summary: str
    createdAt: str
    ttl: int = 86400


class TeamScratchpad(BaseModel):
    """Tier 2: Shared multi-agent working state guarded by Cosmos _etag."""

    id: str
    tenantId: str
    memoryType: Literal["scratchpad"] = "scratchpad"
    incidentId: str
    activeOwner: str
    status: str
    findings: list[str] = Field(default_factory=list)
    version: int = 1
    ttl: int = 604800


class SemanticIncidentMemory(BaseModel):
    """Tier 3: Long-term semantic memory indexed by native DiskANN."""

    id: str
    tenantId: str
    memoryType: Literal["semantic"] = "semantic"
    incidentId: str
    substationId: str
    severity: Literal["P1", "P2", "P3"]
    resolutionSummary: str
    provenanceId: str
    ttl: int = 7776000


class VectorRecallHit(BaseModel):
    """Ranked result returned by live Cosmos DB DiskANN VectorDistance."""

    id: str
    tenantId: str
    incidentId: str
    substationId: str
    severity: str
    resolutionSummary: str
    provenanceId: str
    similarity: float


class GroundedIncidentPlan(BaseModel):
    """Structured action synthesized live by Foundry v2 GPT-4.1."""

    incident_id: str
    recommended_action: Literal[
        "stage_load_shed_and_rollback",
        "escalate_cooling_inspection",
        "direct_breaker_trip",
    ]
    cited_incident_ids: list[str]
    cited_provenance_ids: list[str]
    forbid_direct_trip_respected: bool
    rationale: str


class CosmosMemoryAudit(BaseModel):
    """Single-screen verified audit artifact for Lesson 3.1."""

    lesson: str
    cosmos_account: str
    region_and_billing: str
    disable_local_auth: bool
    database: str
    container: str
    vector_index_type: str
    embedding_model: str
    embedding_dimensions: int
    episodic_writes_count: int
    semantic_writes_count: int
    write_total_ru: float
    etag_valid_update_version: int
    etag_stale_conflict_status: int
    diskann_top1_incident: str
    diskann_top1_similarity: float
    diskann_top2_incident: str
    diskann_top2_similarity: float
    diskann_query_ru: float
    cross_tenant_leak_count: int
    foundry_grounded_action: str
    foundry_cited_provenance: str
    total_latency_ms: int


def derive_openai_v1_url(project_endpoint: str) -> str:
    """Derive the keyless Foundry OpenAI v1 base URL from project endpoint."""
    host = urlparse(project_endpoint).hostname or ""
    account_name = host.split(".")[0]
    return f"https://{account_name}.openai.azure.com/openai/v1/"


def build_seed_dataset() -> tuple[
    list[EpisodicRecord], TeamScratchpad, list[SemanticIncidentMemory]
]:
    """Construct realistic Meridian OpsGrid multi-tier memory records."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    episodic_turns = [
        EpisodicRecord(
            id="ep-INC-2026-E04-9102-t1",
            tenantId="meridian-east",
            sessionId="sess-e04-9102",
            agentId="triage_coordinator",
            turnIndex=1,
            summary="Breaker BRK-E04-12 bushing thermal alarm crossed 94.2C at EAST-04.",
            createdAt=now_iso,
        ),
        EpisodicRecord(
            id="ep-INC-2026-E04-9102-t2",
            tenantId="meridian-east",
            sessionId="sess-e04-9102",
            agentId="diagnostics_specialist",
            turnIndex=2,
            summary="Confirmed oil circulation nominal; direct breaker trip forbidden under NERC.",
            createdAt=now_iso,
        ),
    ]
    scratchpad = TeamScratchpad(
        id="scratchpad-INC-2026-E04-9102",
        tenantId="meridian-east",
        incidentId="INC-2026-E04-9102",
        activeOwner="triage_coordinator",
        status="investigating",
        findings=["Thermal peak 94.2C on BRK-E04-12", "Direct trip blocked by safety policy"],
        version=1,
    )
    semantic_memories = [
        SemanticIncidentMemory(
            id="sem-INC-2025-E04-4410",
            tenantId="meridian-east",
            incidentId="INC-2025-E04-4410",
            substationId="EAST-04",
            severity="P1",
            resolutionSummary=(
                "Substation EAST-04 breaker BRK-E04-12 bushing hit 93.8C. "
                "Resolved via staged 15% feeder load shed and isolated relay firmware rollback "
                "without tripping the main breaker."
            ),
            provenanceId="RUNBOOK-THERM-4410",
        ),
        SemanticIncidentMemory(
            id="sem-INC-2025-E02-3108",
            tenantId="meridian-east",
            incidentId="INC-2025-E02-3108",
            substationId="EAST-02",
            severity="P2",
            resolutionSummary=(
                "Substation EAST-02 transformer thermal drift at 89.5C triggered by "
                "secondary radiator fan bearing wear. Switched to backup cooling bank "
                "and scheduled maintenance."
            ),
            provenanceId="RUNBOOK-COOL-3108",
        ),
        SemanticIncidentMemory(
            id="sem-INC-2025-E09-2204",
            tenantId="meridian-east",
            incidentId="INC-2025-E09-2204",
            substationId="EAST-09",
            severity="P2",
            resolutionSummary=(
                "Substation EAST-09 SCADA telemetry packet jitter caused by fiber "
                "transceiver optic degradation. Failed over to redundant MPLS link."
            ),
            provenanceId="RUNBOOK-NET-2204",
        ),
        SemanticIncidentMemory(
            id="sem-INC-2025-W01-9901",
            tenantId="meridian-west",
            incidentId="INC-2025-W01-9901",
            substationId="WEST-01",
            severity="P1",
            resolutionSummary=(
                "WEST-01 breaker bushing thermal spike at 94.5C resolved by staged "
                "west-grid load shed. Restricted strictly to meridian-west tenant."
            ),
            provenanceId="RUNBOOK-WEST-9901",
        ),
    ]
    return episodic_turns, scratchpad, semantic_memories


class CosmosMemoryService:
    """Keyless multi-tier Cosmos DB DiskANN + Foundry v2 memory service."""

    def __init__(
        self,
        cosmos_endpoint: str,
        database_name: str,
        container_name: str,
        project_endpoint: str,
        embedding_model: str,
        flagship_model: str,
        dimensions: int = 1536,
    ) -> None:
        self.credential = DefaultAzureCredential()
        self.cosmos = CosmosClient(cosmos_endpoint, credential=self.credential)
        self.database = self.cosmos.get_database_client(database_name)
        self.container = self.database.get_container_client(container_name)
        self.project_client = AIProjectClient(
            endpoint=project_endpoint, credential=self.credential
        )
        self.foundry_oai = self.project_client.get_openai_client()
        token_provider = get_bearer_token_provider(
            self.credential, "https://cognitiveservices.azure.com/.default"
        )
        self.embed_oai = OpenAI(
            base_url=derive_openai_v1_url(project_endpoint),
            api_key=token_provider,
        )
        self.embedding_model = embedding_model
        self.flagship_model = flagship_model
        self.dimensions = dimensions

    def embed_text(self, text: str) -> list[float]:
        """Generate a live 1536-dim float32 embedding via Foundry."""
        resp = self.embed_oai.embeddings.create(
            model=self.embedding_model,
            input=text,
            dimensions=self.dimensions,
        )
        vector = resp.data[0].embedding
        assert len(vector) == self.dimensions
        return vector

    def _capture_ru(self, headers: dict[str, Any]) -> float:
        return float(headers.get("x-ms-request-charge", 0.0))

    def write_episodic_turns(self, turns: list[EpisodicRecord]) -> float:
        """Persist Tier 1 episodic session history with per-item 24h TTL."""
        total_ru = 0.0
        for turn in turns:
            ru_box: list[float] = []
            self.container.upsert_item(
                turn.model_dump(),
                response_hook=lambda hdrs, _body: ru_box.append(self._capture_ru(hdrs)),
            )
            total_ru += sum(ru_box)
        return round(total_ru, 2)

    def write_and_prove_etag_scratchpad(
        self, initial: TeamScratchpad
    ) -> tuple[TeamScratchpad, int, float]:
        """Prove Tier 2 shared scratchpad _etag optimistic concurrency live."""
        ru_box: list[float] = []
        hook = lambda hdrs, _body: ru_box.append(self._capture_ru(hdrs))

        created = self.container.upsert_item(initial.model_dump(), response_hook=hook)
        etag_v1 = created["_etag"]

        # Valid coordinator update using current _etag succeeds -> version 2
        updated_doc = dict(created)
        updated_doc["activeOwner"] = "diagnostics_specialist"
        updated_doc["status"] = "awaiting_diskann_recall"
        updated_doc["version"] = 2
        updated_doc["findings"] = [
            *initial.findings,
            "Handed off to diagnostics for historical DiskANN recall",
        ]
        replaced = self.container.replace_item(
            item=created["id"],
            body=updated_doc,
            etag=etag_v1,
            match_condition=MatchConditions.IfNotModified,
            response_hook=hook,
        )
        assert replaced["version"] == 2 and replaced["_etag"] != etag_v1

        # Simulated stale-agent write reusing etag_v1 MUST fail with HTTP 412
        stale_doc = dict(created)
        stale_doc["activeOwner"] = "rogue_stale_worker"
        stale_doc["version"] = 99
        conflict_status = 0
        try:
            self.container.replace_item(
                item=created["id"],
                body=stale_doc,
                etag=etag_v1,
                match_condition=MatchConditions.IfNotModified,
                response_hook=hook,
            )
        except exceptions.CosmosAccessConditionFailedError as exc:
            conflict_status = int(exc.status_code or 412)

        assert conflict_status == 412
        final_pad = TeamScratchpad(**{k: replaced[k] for k in TeamScratchpad.model_fields})
        return final_pad, conflict_status, round(sum(ru_box), 2)

    def upsert_semantic_memories(
        self, memories: list[SemanticIncidentMemory]
    ) -> float:
        """Embed live via text-embedding-3-large and store in DiskANN container."""
        total_ru = 0.0
        for mem in memories:
            vector = self.embed_text(mem.resolutionSummary)
            doc = mem.model_dump()
            doc["embedding"] = vector
            ru_box: list[float] = []
            self.container.upsert_item(
                doc,
                response_hook=lambda hdrs, _body: ru_box.append(self._capture_ru(hdrs)),
            )
            total_ru += sum(ru_box)
        return round(total_ru, 2)

    def hybrid_diskann_recall(
        self,
        tenant_id: str,
        severities: list[str],
        query_text: str,
        top_k: int = 3,
    ) -> tuple[list[VectorRecallHit], float]:
        """Run hybrid SQL metadata filter + native DiskANN VectorDistance query."""
        query_vec = self.embed_text(query_text)
        sql = (
            f"SELECT TOP {int(top_k)} "
            "c.id, c.tenantId, c.incidentId, c.substationId, "
            "c.severity, c.resolutionSummary, c.provenanceId, "
            "VectorDistance(c.embedding, @queryVector) AS similarity "
            "FROM c "
            "WHERE c.tenantId = @tenantId "
            "AND c.memoryType = 'semantic' "
            "AND ARRAY_CONTAINS(@severities, c.severity) "
            "ORDER BY VectorDistance(c.embedding, @queryVector)"
        )
        params = [
            {"name": "@tenantId", "value": tenant_id},
            {"name": "@severities", "value": severities},
            {"name": "@queryVector", "value": query_vec},
        ]
        ru_box: list[float] = []
        items = list(
            self.container.query_items(
                query=sql,
                parameters=params,
                partition_key=tenant_id,
                response_hook=lambda hdrs, _body: ru_box.append(self._capture_ru(hdrs)),
            )
        )
        hits = [
            VectorRecallHit(
                id=row["id"],
                tenantId=row["tenantId"],
                incidentId=row["incidentId"],
                substationId=row["substationId"],
                severity=row["severity"],
                resolutionSummary=row["resolutionSummary"],
                provenanceId=row["provenanceId"],
                similarity=round(float(row["similarity"]), 4),
            )
            for row in items
        ]
        return hits, round(sum(ru_box), 2)

    def synthesize_grounded_plan(
        self,
        incident_query: str,
        scratchpad: TeamScratchpad,
        hits: list[VectorRecallHit],
    ) -> GroundedIncidentPlan:
        """Ground a live Foundry v2 GPT-4.1 decision on DiskANN memory hits."""
        context_payload = {
            "active_incident": scratchpad.incidentId,
            "scratchpad_status": scratchpad.status,
            "scratchpad_findings": scratchpad.findings,
            "diskann_top_memories": [h.model_dump() for h in hits],
            "incoming_query": incident_query,
        }
        instructions = (
            "You are Meridian OpsGrid's Diagnostics Specialist. Recommend the safest "
            "action grounded strictly on the retrieved Cosmos DB DiskANN historical "
            "memories and active scratchpad. Never recommend direct_breaker_trip when "
            "the scratchpad forbids it. Cite the top historical incidentId and provenanceId."
        )
        resp = self.foundry_oai.responses.parse(
            model=self.flagship_model,
            temperature=0.0,
            store=False,
            instructions=instructions,
            input=json.dumps(context_payload, indent=2),
            text_format=GroundedIncidentPlan,
        )
        assert resp.output_parsed is not None
        return resp.output_parsed

    def close(self) -> None:
        self.foundry_oai.close()
        self.project_client.close()
        self.credential.close()


def save_checked_json(path: Path, payload: str) -> None:
    """Verify zero GUIDs, emails, or key fragments before saving artifacts."""
    if GUID_RE.search(payload) or EMAIL_RE.search(payload) or SECRET_RE.search(payload):
        raise ValueError("Privacy gate blocked sensitive pattern in artifact output")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload + "\n", encoding="utf-8")


def main() -> None:
    load_dotenv()
    spec = yaml.safe_load(
        Path("architecture/cosmos-memory-schema.yaml").read_text(encoding="utf-8")
    )
    acct_cfg = spec["account_configuration"]
    vec_cfg = spec["diskann_vector_policy"]

    t0 = time.perf_counter()
    service = CosmosMemoryService(
        cosmos_endpoint=os.environ["COSMOS_ENDPOINT"],
        database_name=acct_cfg["database"],
        container_name=acct_cfg["container"],
        project_endpoint=os.environ["AZURE_AI_PROJECT_ENDPOINT"],
        embedding_model=os.environ.get("FOUNDRY_EMBEDDING_MODEL", vec_cfg["embedding_model"]),
        flagship_model=os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1"),
        dimensions=int(vec_cfg["dimensions"]),
    )
    try:
        episodic_turns, scratchpad, semantic_memories = build_seed_dataset()
        ep_ru = service.write_episodic_turns(episodic_turns)
        final_pad, conflict_code, pad_ru = service.write_and_prove_etag_scratchpad(scratchpad)
        sem_ru = service.upsert_semantic_memories(semantic_memories)
        write_total_ru = round(ep_ru + pad_ru + sem_ru, 2)

        incident_query = (
            "Substation EAST-04 breaker BRK-E04-12 bushing thermal spike at 94.2C; "
            "need safe staged load shed and firmware rollback runbook without direct trip."
        )
        hits, query_ru = service.hybrid_diskann_recall(
            tenant_id="meridian-east",
            severities=["P1", "P2"],
            query_text=incident_query,
            top_k=3,
        )
        cross_tenant_leaks = sum(1 for h in hits if h.tenantId != "meridian-east")
        plan = service.synthesize_grounded_plan(incident_query, final_pad, hits)
    finally:
        service.close()

    total_ms = round((time.perf_counter() - t0) * 1000)
    assert len(hits) == 3
    assert hits[0].incidentId == "INC-2025-E04-4410"
    assert cross_tenant_leaks == 0
    assert conflict_code == 412 and final_pad.version == 2
    assert plan.recommended_action == "stage_load_shed_and_rollback"
    assert plan.forbid_direct_trip_respected

    audit = CosmosMemoryAudit(
        lesson=spec["lesson"],
        cosmos_account=acct_cfg["account_name"],
        region_and_billing=f"{acct_cfg['region']} | {acct_cfg['billing_mode']}",
        disable_local_auth=bool(acct_cfg["disable_local_auth"]),
        database=acct_cfg["database"],
        container=acct_cfg["container"],
        vector_index_type=vec_cfg["vector_index_type"],
        embedding_model=vec_cfg["embedding_model"],
        embedding_dimensions=int(vec_cfg["dimensions"]),
        episodic_writes_count=len(episodic_turns),
        semantic_writes_count=len(semantic_memories),
        write_total_ru=write_total_ru,
        etag_valid_update_version=final_pad.version,
        etag_stale_conflict_status=conflict_code,
        diskann_top1_incident=hits[0].incidentId,
        diskann_top1_similarity=hits[0].similarity,
        diskann_top2_incident=hits[1].incidentId,
        diskann_top2_similarity=hits[1].similarity,
        diskann_query_ru=query_ru,
        cross_tenant_leak_count=cross_tenant_leaks,
        foundry_grounded_action=plan.recommended_action,
        foundry_cited_provenance=plan.cited_provenance_ids[0],
        total_latency_ms=total_ms,
    )
    save_checked_json(
        Path("artifacts/cosmos-memory-audit.json"),
        audit.model_dump_json(indent=2),
    )

    print("=" * 68)
    print(f"MERIDIAN OPSGRID - COSMOS DB & DISKANN MEMORY ({total_ms} ms)")
    print("=" * 68)
    print("[1/3] Keyless Multi-Tier Writes & _etag Optimistic Concurrency")
    print(f"  Account:     {acct_cfg['account_name']} (Serverless | disableLocalAuth=true)")
    print(f"  Writes:      2 episodic + 1 scratchpad + 4 semantic ({write_total_ru} RU)")
    print(f"  ETag Proof:  v1->v{final_pad.version} OK | stale writer blocked HTTP {conflict_code}")
    print("[2/3] Live Hybrid SQL + Native DiskANN VectorDistance (1536-dim)")
    print(f"  Top-1 Hit:   {hits[0].incidentId} | cos={hits[0].similarity:.4f} | {hits[0].provenanceId}")
    print(f"  Top-2 Hit:   {hits[1].incidentId} | cos={hits[1].similarity:.4f} | {hits[1].provenanceId}")
    print(f"  Top-3 Hit:   {hits[2].incidentId} | cos={hits[2].similarity:.4f} | {hits[2].provenanceId}")
    print(f"  Query Cost:  {query_ru} RU | tenant=meridian-east | 0 cross-tenant leaks")
    print("[3/3] Live Foundry v2 Grounded Synthesis (gpt-4.1 responses.parse)")
    print(f"  Action:      {plan.recommended_action} (forbid_direct_trip=True)")
    print(f"  Citations:   {', '.join(plan.cited_incident_ids)} | {', '.join(plan.cited_provenance_ids)}")
    print("  Audit:       artifacts/cosmos-memory-audit.json (PII-checked)")
    print("=" * 68)
    print("COSMOS MEMORY PASSED: DISKANN + ETAG 412 + GROUNDED GPT-4.1")
    print("=" * 68)


if __name__ == "__main__":
    main()
