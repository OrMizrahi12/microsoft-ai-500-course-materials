"""Lesson 3.2: Memory Lifecycle, Consolidation, Sharded DiskANN & Privacy Compliance."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from azure.cosmos import CosmosClient
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")
GUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I
)
CANARY_RE = re.compile(r"\bCANARY-[A-Z0-9-]+\b")
SECRET_MARKERS = ("accountkey", "sharedaccesssignature", "sig=")

PII_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("email", EMAIL_RE, "[REDACTED_EMAIL]"),
    ("phone", PHONE_RE, "[REDACTED_PHONE]"),
    ("guid", GUID_RE, "[REDACTED_GUID]"),
    ("tenant_canary", CANARY_RE, "[REDACTED_CANARY]"),
]


class ScrubbedResult(BaseModel):
    """Pre-write PII redaction result verified before embedding or storage."""

    clean_text: str
    redacted_counts: dict[str, int]
    total_redacted: int


class ConsolidatedSemanticFact(BaseModel):
    """Structured semantic fact synthesized by Foundry v2 gpt-4.1-mini."""

    incident_id: str
    substation_id: str
    severity: Literal["P1", "P2", "P3"]
    durable_summary: str
    provenance_id: str
    merged_source_count: int = Field(ge=2)


class IsolatedVectorHit(BaseModel):
    """Tenant-isolated recall hit returned from Sharded DiskANN."""

    id: str
    tenantId: str
    agentScope: str
    incidentId: str
    provenanceId: str
    similarity: float


class ErasureTombstone(BaseModel):
    """Zero-PII immutable GDPR/CCPA erasure proof written to tombstone scope."""

    id: str
    tenantId: str
    agentScope: Literal["tombstone"] = "tombstone"
    subjectDigest: str
    deletedDocumentCount: int
    scopesSwept: list[str]
    postErasureRemaining: int
    complianceStandard: str = "GDPR-Art17/CCPA"
    erasedAt: str
    ttl: int = -1


class LifecycleComplianceAudit(BaseModel):
    """Single-screen verified audit artifact for Lesson 3.2."""

    lesson: str
    container: str
    partition_key_spec: str
    vector_index_shard_key: str
    pii_tokens_redacted_pre_write: int
    pii_surviving_in_storage: int
    multi_tenant_docs_seeded: int
    consolidation_model: str
    episodic_notes_merged: int
    consolidated_fact_id: str
    stale_memories_pruned: int
    pruned_max_decay_score: float
    sharded_diskann_top1_incident: str
    sharded_diskann_top1_similarity: float
    sharded_diskann_query_ru: float
    cross_tenant_leak_count: int
    gdpr_erased_documents: int
    gdpr_post_erasure_remaining: int
    tombstone_subject_digest: str
    total_latency_ms: int


def derive_openai_v1_url(project_endpoint: str) -> str:
    """Derive keyless Microsoft Foundry OpenAI v1 base URL."""
    host = urlparse(project_endpoint).hostname or ""
    account_name = host.split(".")[0]
    return f"https://{account_name}.openai.azure.com/openai/v1/"


def scrub_pii(raw_text: str) -> ScrubbedResult:
    """Redact emails, phones, GUIDs, and tenant canaries BEFORE embedding."""
    text, counts = raw_text, {}
    for category, pattern, token in PII_RULES:
        text, hits = pattern.subn(token, text)
        counts[category] = hits
    return ScrubbedResult(
        clean_text=text, redacted_counts=counts, total_redacted=sum(counts.values())
    )


def compute_decay_score(salience: float, age_days: float, lam: float) -> float:
    """Compute exponential relevance decay: salience * exp(-lambda * age_days)."""
    return round(salience * math.exp(-lam * age_days), 4)


def salted_subject_digest(subject_id: str, salt: str) -> str:
    """Return a non-reversible salted SHA-256 digest for zero-PII tombstones."""
    return hashlib.sha256(f"{salt}:{subject_id}".encode("utf-8")).hexdigest()[:24]


class MemoryLifecycleComplianceWorker:
    """Live keyless Cosmos DB Sharded DiskANN + Foundry lifecycle engine."""

    def __init__(
        self,
        cosmos_endpoint: str,
        database_name: str,
        container_name: str,
        project_endpoint: str,
        embedding_model: str,
        consolidation_model: str,
        dimensions: int = 1536,
    ) -> None:
        self.credential = DefaultAzureCredential()
        self.cosmos = CosmosClient(url=cosmos_endpoint, credential=self.credential)
        self.container = self.cosmos.get_database_client(
            database_name
        ).get_container_client(container_name)
        token_provider = get_bearer_token_provider(
            self.credential, "https://cognitiveservices.azure.com/.default"
        )
        self.foundry_oai = OpenAI(
            base_url=derive_openai_v1_url(project_endpoint),
            api_key=token_provider,
        )
        self.embedding_model = embedding_model
        self.consolidation_model = consolidation_model
        self.dimensions = dimensions

    def _last_ru(self) -> float:
        return float(
            self.container.client_connection.last_response_headers.get(
                "x-ms-request-charge", 0.0
            )
        )

    def embed_clean_text(self, text: str) -> list[float]:
        """Generate a 1536-dim vector ONLY after pre-write PII scrubbing."""
        if scrub_pii(text).total_redacted > 0:
            raise ValueError("Unscrubbed PII blocked before embedding call")
        resp = self.foundry_oai.embeddings.create(
            model=self.embedding_model, input=text, dimensions=self.dimensions
        )
        return [float(v) for v in resp.data[0].embedding]

    def reset_demo_tenants(self, tenants: list[str], scopes: list[str]) -> None:
        """Remove prior demo runs so live benchmarks stay deterministic."""
        for tenant in tenants:
            for scope in scopes:
                rows = list(
                    self.container.query_items(
                        query="SELECT c.id FROM c",
                        partition_key=[tenant, scope],
                    )
                )
                for row in rows:
                    self.container.delete_item(
                        item=row["id"], partition_key=[tenant, scope]
                    )

    def seed_multi_tenant_records(
        self, ttl_cfg: dict[str, Any]
    ) -> tuple[int, int, int, float]:
        """Scrub raw notes, assign per-item TTLs, and seed Tenant A & Tenant B."""
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ep_ttl = int(ttl_cfg["episodic"]["ttl_seconds"])
        pad_ttl = int(ttl_cfg["scratchpad"]["ttl_seconds"])
        sem_ttl = int(ttl_cfg["semantic"]["ttl_seconds"])

        raw_episodic = [
            (
                "ep-e04-01", "meridian-east", "subj-shift-lead", "INC-2026-E04-5501",
                "Substation EAST-04 breaker BRK-E04-12 bushing thermal spike 94.2C "
                "reported by operator@example.com phone 555-019-4410; load shed step 1.",
            ),
            (
                "ep-e04-02", "meridian-east", "subj-shift-lead", "INC-2026-E04-5501",
                "EAST-04 BRK-E04-12 thermal alarm: firmware rollback v4.2 verified "
                "trace 11111111-2222-3333-4444-555555555555; forbid direct trip.",
            ),
            (
                "ep-e04-03", "meridian-east", "subj-shift-lead", "INC-2026-E04-5501",
                "EAST-04 BRK-E04-12 stabilized at 68.4C after staged load shed and "
                "RUNBOOK-THERM-5501 rollback; tag CANARY-MERIDIAN-9921 cleared.",
            ),
            (
                "ep-contractor-01", "meridian-east", "subj-contractor-09", "INC-2026-E07-1102",
                "Contractor field inspection at EAST-07 relay panel completed cleanly.",
            ),
        ]

        total_redacted, surviving_pii, docs_written, total_ru = 0, 0, 0, 0.0
        for doc_id, tenant, subject, inc_id, raw_note in raw_episodic:
            scrubbed = scrub_pii(raw_note)
            total_redacted += scrubbed.total_redacted
            surviving_pii += scrub_pii(scrubbed.clean_text).total_redacted
            self.container.upsert_item({
                "id": doc_id, "tenantId": tenant, "agentScope": "episodic",
                "subjectId": subject, "incidentId": inc_id,
                "summary": scrubbed.clean_text, "consolidated": False,
                "createdAt": now_iso, "ttl": ep_ttl,
            })
            total_ru += self._last_ru()
            docs_written += 1

        self.container.upsert_item({
            "id": "pad-e04-5501", "tenantId": "meridian-east", "agentScope": "scratchpad",
            "subjectId": "subj-shift-lead", "incidentId": "INC-2026-E04-5501",
            "activeOwner": "diagnostics-specialist",
            "status": "stabilized_awaiting_consolidation",
            "createdAt": now_iso, "ttl": pad_ttl,
        })
        total_ru += self._last_ru()
        docs_written += 1

        semantic_seeds = [
            (
                "sem-east-fresh", "meridian-east", "subj-shift-lead",
                "INC-2026-E02-3108", "RUNBOOK-COOL-3108", 0.92, 2.0,
                "Substation EAST-02 cooling pump cavitation resolved via bypass valve.",
            ),
            (
                "sem-east-stale-1", "meridian-east", "subj-shift-lead",
                "INC-2025-E05-0811", "RUNBOOK-TEMP-0811", 0.40, 42.0,
                "Minor telemetry jitter on EAST-05 sensor bus cleared automatically.",
            ),
            (
                "sem-east-stale-2", "meridian-east", "subj-shift-lead",
                "INC-2025-E06-0914", "RUNBOOK-TEMP-0914", 0.55, 28.0,
                "Transient SCADA heartbeat delay at EAST-06 resolved after switchover.",
            ),
            (
                "sem-contractor-vec", "meridian-east", "subj-contractor-09",
                "INC-2026-E07-1102", "RUNBOOK-FIELD-1102", 0.88, 1.0,
                "Contractor calibration checklist for EAST-07 protection relay.",
            ),
            (
                "sem-helios-adversarial", "helios-west", "subj-helios-ops",
                "INC-2026-W04-9001", "RUNBOOK-HELIOS-901", 0.96, 1.0,
                "Substation WEST-04 breaker BRK-E04-12 bushing thermal spike 94.2C "
                "staged load shed and firmware rollback private Helios West protocol.",
            ),
        ]

        for doc_id, tenant, subject, inc_id, prov_id, sal, age, text in semantic_seeds:
            scrubbed = scrub_pii(text)
            total_redacted += scrubbed.total_redacted
            vec = self.embed_clean_text(scrubbed.clean_text)
            self.container.upsert_item({
                "id": doc_id, "tenantId": tenant, "agentScope": "semantic",
                "subjectId": subject, "incidentId": inc_id, "provenanceId": prov_id,
                "summary": scrubbed.clean_text, "salience": sal, "ageDays": age,
                "embedding": vec, "createdAt": now_iso, "ttl": sem_ttl,
            })
            total_ru += self._last_ru()
            docs_written += 1

        return total_redacted, surviving_pii, docs_written, round(total_ru, 2)

    def consolidate_episodic_cluster(
        self, tenant_id: str, incident_id: str, expired_ttl: int, semantic_ttl: int
    ) -> tuple[str, int, ConsolidatedSemanticFact]:
        """Merge redundant episodic notes via Foundry gpt-4.1-mini into 1 fact."""
        notes = list(
            self.container.query_items(
                query=(
                    "SELECT c.id, c.incidentId, c.summary, c.subjectId, c.createdAt "
                    "FROM c WHERE c.incidentId = @inc AND c.consolidated = false"
                ),
                parameters=[{"name": "@inc", "value": incident_id}],
                partition_key=[tenant_id, "episodic"],
            )
        )
        assert len(notes) >= 3
        instructions = (
            "Consolidate the redundant episodic incident notes into one durable "
            "semantic fact. Keep incident_id exactly as provided in input, set "
            "provenance_id to the exact RUNBOOK-* identifier in the notes, and "
            "preserve substation, breaker, temperature, and safe staged load shed."
        )
        payload = {"incident_id": incident_id, "notes": [n["summary"] for n in notes]}
        resp = self.foundry_oai.responses.parse(
            model=self.consolidation_model,
            temperature=0.0,
            store=False,
            instructions=instructions,
            input=json.dumps(payload, indent=2),
            text_format=ConsolidatedSemanticFact,
        )
        assert resp.output_parsed is not None
        fact = resp.output_parsed

        scrubbed = scrub_pii(fact.durable_summary)
        embedding = self.embed_clean_text(scrubbed.clean_text)
        fact_doc_id = f"sem-consolidated-{incident_id.lower()}"
        self.container.upsert_item({
            "id": fact_doc_id, "tenantId": tenant_id, "agentScope": "semantic",
            "subjectId": "subj-shift-lead", "incidentId": incident_id,
            "substationId": fact.substation_id, "severity": fact.severity,
            "provenanceId": fact.provenance_id, "summary": scrubbed.clean_text,
            "salience": 0.98, "ageDays": 0.0, "mergedFromCount": len(notes),
            "embedding": embedding,
            "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ttl": semantic_ttl,
        })

        for note in notes:
            note.update({
                "tenantId": tenant_id, "agentScope": "episodic",
                "consolidated": True, "ttl": expired_ttl,
            })
            self.container.upsert_item(note)

        return fact_doc_id, len(notes), fact

    def prune_decayed_memories(
        self, tenant_id: str, lam: float, threshold: float
    ) -> tuple[int, float]:
        """Delete stale semantic memories whose decay score falls below threshold."""
        rows = list(
            self.container.query_items(
                query="SELECT c.id, c.salience, c.ageDays FROM c",
                partition_key=[tenant_id, "semantic"],
            )
        )
        pruned_scores: list[float] = []
        for row in rows:
            score = compute_decay_score(float(row["salience"]), float(row["ageDays"]), lam)
            if score < threshold:
                self.container.delete_item(
                    item=row["id"], partition_key=[tenant_id, "semantic"]
                )
                pruned_scores.append(score)
        return len(pruned_scores), (max(pruned_scores) if pruned_scores else 0.0)

    def query_sharded_diskann(
        self, tenant_id: str, query_text: str, top_k: int = 3
    ) -> tuple[list[IsolatedVectorHit], float]:
        """Run VectorDistance scoped to [tenantId, semantic] Sharded DiskANN."""
        query_vec = self.embed_clean_text(query_text)
        sql = (
            f"SELECT TOP {top_k} c.id, c.tenantId, c.agentScope, c.incidentId, "
            "c.provenanceId, VectorDistance(c.embedding, @qvec) AS similarity "
            "FROM c ORDER BY VectorDistance(c.embedding, @qvec)"
        )
        ru_box: list[float] = []

        def capture_ru(headers: dict[str, Any], _body: Any) -> None:
            ru_box.append(float(headers.get("x-ms-request-charge", 0.0)))

        rows = list(
            self.container.query_items(
                query=sql,
                parameters=[{"name": "@qvec", "value": query_vec}],
                partition_key=[tenant_id, "semantic"],
                response_hook=capture_ru,
            )
        )
        hits = [
            IsolatedVectorHit(
                id=r["id"], tenantId=r["tenantId"], agentScope=r["agentScope"],
                incidentId=r["incidentId"], provenanceId=r["provenanceId"],
                similarity=round(float(r["similarity"]), 4),
            )
            for r in rows
        ]
        return hits, round(sum(ru_box), 2)

    def execute_gdpr_erasure(
        self, tenant_id: str, subject_id: str, scopes: list[str]
    ) -> ErasureTombstone:
        """Hard-delete every subject record across scopes and log a zero-PII tombstone."""
        deleted = 0
        for scope in scopes:
            rows = list(
                self.container.query_items(
                    query="SELECT c.id FROM c WHERE c.subjectId = @sid",
                    parameters=[{"name": "@sid", "value": subject_id}],
                    partition_key=[tenant_id, scope],
                )
            )
            for row in rows:
                self.container.delete_item(item=row["id"], partition_key=[tenant_id, scope])
                deleted += 1

        remaining = 0
        for scope in scopes:
            cnt = list(
                self.container.query_items(
                    query="SELECT VALUE COUNT(1) FROM c WHERE c.subjectId = @sid",
                    parameters=[{"name": "@sid", "value": subject_id}],
                    partition_key=[tenant_id, scope],
                )
            )
            remaining += int(cnt[0]) if cnt else 0

        digest = salted_subject_digest(subject_id, salt="opsgrid-gdpr-v1")
        tombstone = ErasureTombstone(
            id=f"tombstone-{digest[:12]}",
            tenantId=tenant_id,
            subjectDigest=digest,
            deletedDocumentCount=deleted,
            scopesSwept=scopes,
            postErasureRemaining=remaining,
            erasedAt=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        self.container.upsert_item(tombstone.model_dump())
        return tombstone

    def close(self) -> None:
        self.foundry_oai.close()
        self.credential.close()


def save_checked_json(path: Path, payload: str) -> None:
    """Block any GUID, email, phone, canary, or secret in saved audit JSON."""
    for _, pattern, _ in PII_RULES:
        if pattern.search(payload):
            raise ValueError("Privacy gate blocked PII pattern in audit output")
    low = payload.lower()
    if any(marker in low for marker in SECRET_MARKERS):
        raise ValueError("Privacy gate blocked secret fragment in audit output")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload + "\n", encoding="utf-8")


def main() -> None:
    load_dotenv()
    policy = yaml.safe_load(
        Path("architecture/memory-lifecycle-policy.yaml").read_text(encoding="utf-8")
    )
    iso = policy["isolated_container"]
    ttl_cfg = policy["ttl_lifecycle_tiers"]
    cons_cfg = policy["consolidation_and_decay"]
    priv_cfg = policy["privacy_and_compliance"]

    t0 = time.perf_counter()
    worker = MemoryLifecycleComplianceWorker(
        cosmos_endpoint=os.environ["COSMOS_ENDPOINT"],
        database_name=iso["database"],
        container_name=iso["container"],
        project_endpoint=os.environ["AZURE_AI_PROJECT_ENDPOINT"],
        embedding_model=os.environ.get("FOUNDRY_EMBEDDING_MODEL", iso["embedding_model"]),
        consolidation_model=os.environ.get("FOUNDRY_FAST_MODEL", cons_cfg["consolidation_model"]),
        dimensions=int(iso["embedding_dimensions"]),
    )
    try:
        worker.reset_demo_tenants(
            tenants=["meridian-east", "helios-west"],
            scopes=["episodic", "scratchpad", "semantic", "tombstone"],
        )
        redacted_n, surviving_n, seeded_n, seed_ru = worker.seed_multi_tenant_records(ttl_cfg)
        fact_id, merged_n, fact = worker.consolidate_episodic_cluster(
            tenant_id="meridian-east",
            incident_id="INC-2026-E04-5501",
            expired_ttl=int(cons_cfg["expired_source_ttl_seconds"]),
            semantic_ttl=int(ttl_cfg["semantic"]["ttl_seconds"]),
        )
        pruned_n, max_pruned_score = worker.prune_decayed_memories(
            tenant_id="meridian-east",
            lam=float(cons_cfg["decay_lambda_per_day"]),
            threshold=float(cons_cfg["prune_threshold"]),
        )
        query_text = (
            "Substation EAST-04 breaker BRK-E04-12 thermal spike 94.2C "
            "staged load shed and firmware rollback runbook"
        )
        hits, query_ru = worker.query_sharded_diskann(
            tenant_id="meridian-east", query_text=query_text, top_k=3
        )
        cross_leaks = sum(1 for h in hits if h.tenantId != "meridian-east")
        tombstone = worker.execute_gdpr_erasure(
            tenant_id="meridian-east",
            subject_id="subj-contractor-09",
            scopes=list(priv_cfg["erasure_scopes_swept"]),
        )
    finally:
        worker.close()

    total_ms = round((time.perf_counter() - t0) * 1000)
    assert redacted_n == 4 and surviving_n == 0
    assert merged_n == 3 and pruned_n == 2
    assert len(hits) >= 2 and cross_leaks == 0
    assert hits[0].incidentId == "INC-2026-E04-5501"
    assert tombstone.deletedDocumentCount == 2 and tombstone.postErasureRemaining == 0

    audit = LifecycleComplianceAudit(
        lesson=policy["lesson"],
        container=iso["container"],
        partition_key_spec="MultiHash [/tenantId, /agentScope]",
        vector_index_shard_key="[/tenantId]",
        pii_tokens_redacted_pre_write=redacted_n,
        pii_surviving_in_storage=surviving_n,
        multi_tenant_docs_seeded=seeded_n,
        consolidation_model=cons_cfg["consolidation_model"],
        episodic_notes_merged=merged_n,
        consolidated_fact_id=fact_id,
        stale_memories_pruned=pruned_n,
        pruned_max_decay_score=max_pruned_score,
        sharded_diskann_top1_incident=hits[0].incidentId,
        sharded_diskann_top1_similarity=hits[0].similarity,
        sharded_diskann_query_ru=query_ru,
        cross_tenant_leak_count=cross_leaks,
        gdpr_erased_documents=tombstone.deletedDocumentCount,
        gdpr_post_erasure_remaining=tombstone.postErasureRemaining,
        tombstone_subject_digest=tombstone.subjectDigest,
        total_latency_ms=total_ms,
    )
    save_checked_json(
        Path("artifacts/memory-lifecycle-audit.json"),
        audit.model_dump_json(indent=2),
    )

    print("=" * 68)
    print(f"MERIDIAN OPSGRID - MEMORY LIFECYCLE & ISOLATION ({total_ms} ms)")
    print("=" * 68)
    print("[1/4] Pre-Write PII Guard & Multi-Tenant TTL Writes")
    print(f"  PII Scrub:   {redacted_n} tokens redacted pre-embed | {surviving_n} surviving")
    print(f"  Seeded:      {seeded_n} docs (24h/7d/90d TTL | MultiHash | {seed_ru} RU)")
    print("[2/4] Live Foundry Consolidation & Relevance-Decay Pruning")
    print(f"  Merged:      {merged_n} episodic -> 1 semantic ({fact.provenance_id} | gpt-4.1-mini)")
    print(f"  Decay Prune: {pruned_n} stale docs deleted (max score {max_pruned_score} < 0.25)")
    print("[3/4] Live Sharded DiskANN Tenant Isolation (shard=[/tenantId])")
    print(f"  Top-1 Hit:   {hits[0].incidentId} | cos={hits[0].similarity:.4f} | {hits[0].provenanceId}")
    print(f"  Isolation:   {query_ru} RU | meridian-east | {cross_leaks} helios-west leaks")
    print("[4/4] GDPR/CCPA Right-to-Erasure Sweep & Zero-PII Tombstone")
    print(f"  Erased:      {tombstone.deletedDocumentCount} docs (episodic+semantic) | {tombstone.postErasureRemaining} remaining")
    print(f"  Tombstone:   sha256={tombstone.subjectDigest} | ttl=-1 (0 PII)")
    print("  Audit:       artifacts/memory-lifecycle-audit.json (PII-checked)")
    print("=" * 68)
    print("LIFECYCLE COMPLIANCE PASSED: SHARDED DISKANN + TTL + GDPR")
    print("=" * 68)


if __name__ == "__main__":
    main()
