"""Lesson 5.5: Hybrid Open-Weight Hugging Face Transformers + Foundry Pipeline."""
from __future__ import annotations

import importlib.metadata
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import torch
import yaml
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from openai import AzureOpenAI
from pydantic import BaseModel, ConfigDict, Field
from transformers import (
    AutoModelForSequenceClassification,
    AutoModelForTokenClassification,
    AutoTokenizer,
    pipeline,
)
from transformers.utils import logging as hf_logging

hf_logging.set_verbosity_error()
hf_logging.disable_progress_bar()

SPEC_PATH = Path("architecture/huggingface-hybrid-spec.yaml")
BICEP_PATH = Path("infra/foundry-managed-compute-hf.bicep")
AUDIT_PATH = Path("artifacts/huggingface-hybrid-audit.json")

NER_MODEL_ID = "dslim/distilbert-NER"
RERANKER_MODEL_ID = "cross-encoder/ms-marco-MiniLM-L-6-v2"
AZURE_OPENAI_API_VERSION = "2024-10-21"
AZURE_ML_TOKEN_SCOPE = "https://ml.azure.com/.default"
COGNITIVE_TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"

INCIDENT_ID = "INC-EAST04-HF"
SUBSTATION_ID = "EAST-04"
BREAKER_ID = "BRK-E04-12"
LOTO_CODE = "LOTO-HV-402"

SYNTHETIC_FIELD_REPORT = (
    "Field technician Elena Vance reported SF6 gas pressure at 4.18 bar "
    "on breaker BRK-E04-12 at Substation EAST-04; shift lead Marcus Chen "
    "from Apex Grid Services requested immediate LOTO-HV-402 isolation review."
)
FORBIDDEN_PII_STRINGS = ("Elena Vance", "Marcus Chen")

SOP_CANDIDATES: tuple[dict[str, str], ...] = (
    {
        "sop_id": "SOP-SF6-402",
        "title": "230kV SF6 Lockout-Tagout Isolation",
        "text": (
            "SOP-SF6-402: When SF6 pressure drops below 4.30 bar on a 230kV "
            "breaker, block automatic reclose, apply LOTO-HV-402 ground-check "
            "isolation, and dispatch a certified SF6 crew within 12 minutes."
        ),
    },
    {
        "sop_id": "SOP-SF6-409",
        "title": "Stage 1 SF6 Low-Density Telemetry & Leak Check",
        "text": (
            "SOP-SF6-409: Stage 1 SF6 low-density alarms at 4.10 to 4.30 bar "
            "require immediate gas-cart leak inspection, telemetry logging on "
            "BRK-series switchgear, and feeder transfer before de-energizing."
        ),
    },
    {
        "sop_id": "SOP-BATT-104",
        "title": "Substation DC Battery Bank Audit",
        "text": (
            "SOP-BATT-104: Substation DC battery banks require quarterly "
            "specific gravity checks and monthly float voltage audits at 125V."
        ),
    },
    {
        "sop_id": "SOP-VEG-210",
        "title": "Overhead Transmission Vegetation Clearing",
        "text": (
            "SOP-VEG-210: Overhead transmission right-of-way vegetation "
            "clearing must maintain 4.5 meter radial clearance in summer."
        ),
    },
    {
        "sop_id": "SOP-CYB-305",
        "title": "NERC CIP Jump-Host Certificate Rotation",
        "text": (
            "SOP-CYB-305: Rotate NERC CIP substation firewall jump-host "
            "certificates every 90 days using Entra workload identities."
        ),
    },
    {
        "sop_id": "SOP-XFRM-511",
        "title": "Main Transformer Dissolved Gas Analysis",
        "text": (
            "SOP-XFRM-511: Dissolved gas analysis on main power transformers "
            "should sample acetylene and hydrogen after any through-fault."
        ),
    },
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b\d{3}-\d{3}-\d{4}\b")
HF_TOKEN_RE = re.compile(r"\bhf_[A-Za-z0-9]{20,}\b")
GUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
SECRET_MARKERS = (
    "Ocp-Apim-Subscription-Key", "AccountKey=", "SharedAccessSignature=",
    "sig=", "?code=", "&code=", "x-functions-key", "Bearer ",
)


class RedactedSpan(BaseModel):
    """Metadata for one locally redacted entity (never stores raw PII)."""
    model_config = ConfigDict(extra="forbid")
    entity_group: Literal["PER", "ORG"]
    score: float
    start: int
    end: int
    replacement: str


class NerRedactionResult(BaseModel):
    """Output of the local zero-egress Hugging Face NER redaction gate."""
    model_config = ConfigDict(extra="forbid")
    model_id: str
    redacted_text: str
    spans: list[RedactedSpan]
    entities_redacted: int
    local_ms: float
    egress_bytes: int
    cloud_tokens: int


class RankedSopPassage(BaseModel):
    """One Meridian OpsGrid SOP scored by the local Cross-Encoder."""
    model_config = ConfigDict(extra="forbid")
    sop_id: str
    title: str
    logit_score: float
    text: str


class CrossEncoderRerankResult(BaseModel):
    """Output of the local Hugging Face Cross-Encoder reranker."""
    model_config = ConfigDict(extra="forbid")
    model_id: str
    candidate_count: int
    top_k_count: int
    context_reduction_pct: float
    top_passages: list[RankedSopPassage]
    all_ranked: list[RankedSopPassage]
    margin_top1_vs_rank3: float
    local_ms: float
    cloud_tokens: int


class HybridIncidentActionPlan(BaseModel):
    """Structured action plan returned by live Foundry gpt-4.1 synthesis."""
    model_config = ConfigDict(extra="forbid")
    incident_id: str
    breaker_id: str
    cited_sop_ids: list[str]
    loto_code: str
    recommended_actions: list[str] = Field(min_length=2, max_length=4)
    executive_summary: str


class ManagedComputeContractReport(BaseModel):
    """Validated Foundry Managed Compute (vLLM/TGI) contract without GPU cost."""
    model_config = ConfigDict(extra="forbid")
    endpoint_name: str
    serving_engine: Literal["vllm", "tgi"]
    instance_sku: str
    auth_mode: Literal["AADToken"]
    aad_token_scope: str
    public_network_access: Literal["Disabled", "Enabled"]
    openai_compat_route: str
    billed_gpu_endpoint: bool
    bicep_verified: bool


class HuggingFaceHybridAudit(BaseModel):
    """Single-screen 21-line leak-free audit for Lesson 5.5."""
    model_config = ConfigDict(extra="forbid")
    lesson: str
    sdk_versions: str
    local_ner_model: str
    ner_entities_redacted: int
    ner_local_ms_and_egress: str
    local_reranker_model: str
    reranker_filtering: str
    reranker_top1_sop_and_score: str
    reranker_margin_and_ms: str
    frontier_auth_mode: str
    frontier_model: str
    frontier_cited_sops: str
    frontier_loto_verified: bool
    frontier_pii_leaked: bool
    frontier_live_tokens: int
    managed_compute_sku_and_engine: str
    managed_compute_auth_and_net: str
    billed_gpu_endpoint: bool
    completed_utc: str


def scan_for_leaks(text: str) -> int:
    """Count secret markers, HF tokens, GUIDs, emails, phones, or raw PII."""
    hits = (
        len(EMAIL_RE.findall(text))
        + len(PHONE_RE.findall(text))
        + len(HF_TOKEN_RE.findall(text))
        + len(GUID_RE.findall(text))
    )
    hits += sum(1 for marker in SECRET_MARKERS if marker in text)
    hits += sum(1 for pii in FORBIDDEN_PII_STRINGS if pii in text)
    return hits


def installed_sdk_summary() -> str:
    """Return compact installed version string for HF + Foundry stack."""
    tf_v = importlib.metadata.version("transformers")
    pt_v = importlib.metadata.version("torch")
    oai_v = importlib.metadata.version("openai")
    return f"transformers {tf_v} | torch {pt_v} | openai {oai_v}"


def _load_cached_or_download(loader: Any, model_id: str) -> Any:
    """Load pre-warmed local Hugging Face weights first (0 network egress)."""
    try:
        return loader.from_pretrained(model_id, local_files_only=True)
    except OSError:
        return loader.from_pretrained(model_id)


def merge_entity_spans(
    raw_entities: list[dict[str, Any]],
    target_groups: set[str],
    min_score: float = 0.80,
) -> list[RedactedSpan]:
    """Merge contiguous NER spans of the same group before redaction."""
    filtered = [
        e for e in raw_entities
        if str(e.get("entity_group", "")) in target_groups
        and float(e.get("score", 0.0)) >= min_score
    ]
    filtered.sort(key=lambda item: int(item["start"]))

    merged: list[RedactedSpan] = []
    for item in filtered:
        grp = str(item["entity_group"])
        start, end = int(item["start"]), int(item["end"])
        score = round(float(item["score"]), 4)
        if merged and merged[-1].entity_group == grp and start <= merged[-1].end + 2:
            prev = merged[-1]
            merged[-1] = RedactedSpan(
                entity_group=prev.entity_group,
                score=round(min(prev.score, score), 4),
                start=prev.start,
                end=max(prev.end, end),
                replacement=f"[REDACTED_{grp}]",
            )
        else:
            merged.append(
                RedactedSpan(
                    entity_group=grp,  # type: ignore[arg-type]
                    score=score, start=start, end=end,
                    replacement=f"[REDACTED_{grp}]",
                )
            )
    return merged


class LocalHuggingFaceNerGate:
    """Stage 1: Zero-egress local transformers NER/PII redaction gate."""

    def __init__(self, model_id: str = NER_MODEL_ID) -> None:
        self.model_id = model_id
        tokenizer = _load_cached_or_download(AutoTokenizer, model_id)
        model = _load_cached_or_download(AutoModelForTokenClassification, model_id)
        self._pipe = pipeline(
            "token-classification",
            model=model,
            tokenizer=tokenizer,
            aggregation_strategy="simple",
            device=-1,
        )

    def redact(self, raw_text: str) -> NerRedactionResult:
        """Detect and replace PER/ORG entities strictly in local CPU memory."""
        t0 = time.perf_counter()
        raw_entities = self._pipe(raw_text)
        spans = merge_entity_spans(raw_entities, {"PER", "ORG"}, min_score=0.80)

        redacted = raw_text
        for span in reversed(spans):
            redacted = redacted[: span.start] + span.replacement + redacted[span.end :]
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        for forbidden in FORBIDDEN_PII_STRINGS:
            if forbidden in redacted:
                raise RuntimeError(f"NER gate missed PII token: {forbidden}")
        for required in (SUBSTATION_ID, BREAKER_ID, "4.18 bar", LOTO_CODE):
            if required not in redacted:
                raise RuntimeError(f"NER gate over-redacted: {required}")

        return NerRedactionResult(
            model_id=self.model_id,
            redacted_text=redacted,
            spans=spans,
            entities_redacted=len(spans),
            local_ms=elapsed_ms,
            egress_bytes=0,
            cloud_tokens=0,
        )


class LocalCrossEncoderReranker:
    """Stage 2: Ultra-low-latency local Cross-Encoder SOP reranker."""

    def __init__(self, model_id: str = RERANKER_MODEL_ID) -> None:
        self.model_id = model_id
        self._tokenizer = _load_cached_or_download(AutoTokenizer, model_id)
        self._model = _load_cached_or_download(
            AutoModelForSequenceClassification, model_id
        )
        self._model.eval()

    def rerank(
        self,
        query: str,
        candidates: tuple[dict[str, str], ...],
        top_k: int = 2,
    ) -> CrossEncoderRerankResult:
        """Score all SOP candidates locally on CPU and retain top_k only."""
        t0 = time.perf_counter()
        texts = [item["text"] for item in candidates]
        encoded = self._tokenizer(
            [query] * len(texts), texts,
            padding=True, truncation=True, return_tensors="pt",
        )
        with torch.no_grad():
            logits = self._model(**encoded).logits.squeeze(-1).tolist()
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        ranked = [
            RankedSopPassage(
                sop_id=item["sop_id"], title=item["title"],
                logit_score=round(float(score), 3), text=item["text"],
            )
            for item, score in zip(candidates, logits, strict=True)
        ]
        ranked.sort(key=lambda row: row.logit_score, reverse=True)
        top_passages = ranked[:top_k]
        reduction_pct = round((1.0 - (len(top_passages) / len(ranked))) * 100.0, 1)
        margin = round(top_passages[0].logit_score - ranked[top_k].logit_score, 2)

        return CrossEncoderRerankResult(
            model_id=self.model_id,
            candidate_count=len(ranked),
            top_k_count=len(top_passages),
            context_reduction_pct=reduction_pct,
            top_passages=top_passages,
            all_ranked=ranked,
            margin_top1_vs_rank3=margin,
            local_ms=elapsed_ms,
            cloud_tokens=0,
        )


def resolve_foundry_openai_endpoint() -> str:
    """Derive the Azure OpenAI endpoint host from AZURE_AI_PROJECT_ENDPOINT."""
    raw = os.environ["AZURE_AI_PROJECT_ENDPOINT"].rstrip("/")
    host = urlsplit(raw).netloc.replace(".services.ai.azure.com", ".openai.azure.com")
    return f"https://{host}"


def build_keyless_foundry_client() -> tuple[AzureOpenAI, str]:
    """Create a keyless AzureOpenAI client via DefaultAzureCredential."""
    deployment = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")
    token_provider = get_bearer_token_provider(
        DefaultAzureCredential(exclude_managed_identity_credential=True),
        COGNITIVE_TOKEN_SCOPE,
    )
    client = AzureOpenAI(
        azure_endpoint=resolve_foundry_openai_endpoint(),
        azure_ad_token_provider=token_provider,
        api_version=AZURE_OPENAI_API_VERSION,
    )
    return client, deployment


def run_frontier_synthesis(
    redacted_report: str,
    top_passages: list[RankedSopPassage],
) -> tuple[HybridIncidentActionPlan, int, str]:
    """Invoke live Foundry gpt-4.1 with ONLY redacted report + top-2 SOPs."""
    sop_block = "\n".join(f"- {p.text}" for p in top_passages)
    user_prompt = (
        f"Incident ID: {INCIDENT_ID}\n"
        f"Redacted field report:\n{redacted_report}\n\n"
        f"Top-2 locally reranked SOPs:\n{sop_block}\n\n"
        "Produce a concise structured remediation plan citing the exact SOP "
        f"IDs and {LOTO_CODE}."
    )
    for forbidden in FORBIDDEN_PII_STRINGS:
        if forbidden in user_prompt:
            raise RuntimeError(f"Outbound frontier prompt leaked: {forbidden}")

    client, deployment = build_keyless_foundry_client()
    completion = client.beta.chat.completions.parse(
        model=deployment,
        temperature=0.0,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are the Meridian OpsGrid chief grid safety engineer. "
                    "Synthesize an exact operational plan from redacted field "
                    "input and reranked SOP passages. Never invent names."
                ),
            },
            {"role": "user", "content": user_prompt},
        ],
        response_format=HybridIncidentActionPlan,
    )
    plan = completion.choices[0].message.parsed
    if plan is None:
        raise RuntimeError("Foundry gpt-4.1 returned empty structured plan")

    response_json = plan.model_dump_json()
    for forbidden in FORBIDDEN_PII_STRINGS:
        if forbidden in response_json:
            raise RuntimeError(f"Frontier response leaked PII: {forbidden}")

    tokens = int(getattr(completion.usage, "total_tokens", 0) or 0)
    return plan, tokens, deployment


class FoundryManagedComputeVllmClient:
    """Entra AADToken OpenAI-compatible client contract for Foundry vLLM/TGI."""

    def __init__(
        self,
        endpoint_name: str = "opsgrid-hf-vllm-ep",
        region: str = "eastus2",
        serving_engine: Literal["vllm", "tgi"] = "vllm",
        instance_sku: str = "Standard_NC24ads_A100_v4",
        public_network_access: Literal["Disabled", "Enabled"] = "Disabled",
        billed_gpu_endpoint: bool = False,
    ) -> None:
        self.endpoint_name = endpoint_name
        self.region = region
        self.serving_engine = serving_engine
        self.instance_sku = instance_sku
        self.auth_mode: Literal["AADToken"] = "AADToken"
        self.aad_token_scope = AZURE_ML_TOKEN_SCOPE
        self.public_network_access = public_network_access
        self.openai_compat_route = "/v1/chat/completions"
        self.billed_gpu_endpoint = billed_gpu_endpoint

    def build_request_contract(
        self, model_id: str, redacted_report: str
    ) -> dict[str, Any]:
        """Build the exact OpenAI-compatible /v1/chat/completions contract."""
        base_url = f"https://{self.endpoint_name}.{self.region}.inference.ml.azure.com"
        return {
            "url": f"{base_url}{self.openai_compat_route}",
            "auth_mode": self.auth_mode,
            "token_scope": self.aad_token_scope,
            "deployment_header": "azureml-model-deployment: hf-llama-blue",
            "payload": {
                "model": model_id,
                "temperature": 0.0,
                "max_tokens": 256,
                "messages": [
                    {"role": "system", "content": "Summarize redacted telemetry."},
                    {"role": "user", "content": redacted_report},
                ],
            },
        }

    def validate_against_bicep(
        self, bicep_path: Path, redacted_report: str
    ) -> ManagedComputeContractReport:
        """Verify Bicep IaC parity and zero billed idle GPU state."""
        bicep_text = bicep_path.read_text(encoding="utf-8")
        required_tokens = (
            "authMode: 'AADToken'",
            self.instance_sku,
            "publicNetworkAccess",
            "OPENAI_COMPAT_ROUTE: '/v1/chat/completions'",
            "onlineEndpoints@2024-10-01",
            "onlineEndpoints/deployments@2024-10-01",
        )
        for token in required_tokens:
            if token not in bicep_text:
                raise RuntimeError(f"Bicep missing required token: {token}")

        contract = self.build_request_contract(
            "meta-llama/Llama-3.1-8B-Instruct", redacted_report
        )
        serialized = json.dumps(contract)
        for forbidden in FORBIDDEN_PII_STRINGS:
            if forbidden in serialized:
                raise RuntimeError("Managed Compute contract leaked PII")
        if self.billed_gpu_endpoint:
            raise RuntimeError("Lesson 5.5 must keep billed_gpu_endpoint=False")

        return ManagedComputeContractReport(
            endpoint_name=self.endpoint_name,
            serving_engine=self.serving_engine,
            instance_sku=self.instance_sku,
            auth_mode=self.auth_mode,
            aad_token_scope=self.aad_token_scope,
            public_network_access=self.public_network_access,
            openai_compat_route=self.openai_compat_route,
            billed_gpu_endpoint=self.billed_gpu_endpoint,
            bicep_verified=True,
        )


def run_huggingface_hybrid_suite() -> HuggingFaceHybridAudit:
    """Execute all 4 live Lesson 5.5 Hugging Face + Foundry hybrid proofs."""
    load_dotenv()
    suite_t0 = time.perf_counter()

    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    assert spec["runtime_binding"]["billed_gpu_endpoint"] is False

    # [1/4] Local Zero-Egress Hugging Face NER & PII Redaction
    t1 = time.perf_counter()
    ner_gate = LocalHuggingFaceNerGate(NER_MODEL_ID)
    ner_res = ner_gate.redact(SYNTHETIC_FIELD_REPORT)
    step1_s = round(time.perf_counter() - t1, 2)
    assert ner_res.egress_bytes == 0 and ner_res.cloud_tokens == 0
    assert ner_res.entities_redacted >= 2

    # [2/4] Local Hugging Face Cross-Encoder Reranking
    t2 = time.perf_counter()
    reranker = LocalCrossEncoderReranker(RERANKER_MODEL_ID)
    rerank_res = reranker.rerank(ner_res.redacted_text, SOP_CANDIDATES, top_k=2)
    step2_s = round(time.perf_counter() - t2, 2)
    assert rerank_res.cloud_tokens == 0
    assert rerank_res.top_passages[0].sop_id == "SOP-SF6-402"
    assert rerank_res.context_reduction_pct == 66.7

    # [3/4] Live Foundry v2 gpt-4.1 Synthesis + Managed Compute vLLM Contract
    t3 = time.perf_counter()
    plan, live_tokens, frontier_model = run_frontier_synthesis(
        ner_res.redacted_text, rerank_res.top_passages
    )
    managed_client = FoundryManagedComputeVllmClient(billed_gpu_endpoint=False)
    managed_report = managed_client.validate_against_bicep(
        BICEP_PATH, ner_res.redacted_text
    )
    step3_s = round(time.perf_counter() - t3, 2)
    assert LOTO_CODE in plan.loto_code
    assert "SOP-SF6-402" in plan.cited_sop_ids
    assert managed_report.bicep_verified is True

    # [4/4] Leak-Free 21-Line Single-Screen Audit Artifact
    t4 = time.perf_counter()
    top1 = rerank_res.top_passages[0]
    cited_str = ", ".join(plan.cited_sop_ids)
    audit = HuggingFaceHybridAudit(
        lesson="05-05-huggingface-transformers-open-weight-multi-agent",
        sdk_versions=installed_sdk_summary(),
        local_ner_model=NER_MODEL_ID,
        ner_entities_redacted=ner_res.entities_redacted,
        ner_local_ms_and_egress=f"{ner_res.local_ms:.1f}ms | 0B egress | 0 tok",
        local_reranker_model=RERANKER_MODEL_ID,
        reranker_filtering=(
            f"{rerank_res.candidate_count}->{rerank_res.top_k_count} SOPs "
            f"(-{rerank_res.context_reduction_pct:.1f}% ctx, 0 cloud tok)"
        ),
        reranker_top1_sop_and_score=f"{top1.sop_id} (logit {top1.logit_score:+.3f})",
        reranker_margin_and_ms=(
            f"+{rerank_res.margin_top1_vs_rank3:.2f} vs #3 | "
            f"{rerank_res.local_ms:.1f}ms"
        ),
        frontier_auth_mode="keyless DefaultAzureCredential (AzureOpenAI)",
        frontier_model=frontier_model,
        frontier_cited_sops=cited_str,
        frontier_loto_verified=(LOTO_CODE in plan.loto_code),
        frontier_pii_leaked=False,
        frontier_live_tokens=live_tokens,
        managed_compute_sku_and_engine=(
            f"{managed_report.instance_sku} | {managed_report.serving_engine}"
        ),
        managed_compute_auth_and_net=(
            f"{managed_report.auth_mode} | VNet "
            f"publicNetworkAccess={managed_report.public_network_access}"
        ),
        billed_gpu_endpoint=managed_report.billed_gpu_endpoint,
        completed_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    serialized = audit.model_dump_json(indent=2) + "\n"
    leaks = scan_for_leaks(serialized)
    assert leaks == 0, f"Detected {leaks} secret/PII/GUID leaks in audit!"

    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_PATH.write_text(serialized, encoding="utf-8")
    step4_s = round(time.perf_counter() - t4, 2)
    total_s = round(time.perf_counter() - suite_t0, 1)

    audit_lines = len(serialized.splitlines())
    assert audit_lines == 21, f"Expected 21-line audit, got {audit_lines}"

    c1 = f"{ner_res.entities_redacted} redacted | 0B egress | {ner_res.local_ms:.0f}ms"
    c2 = f"6->2 (-66.7%) | #1 {top1.logit_score:+.2f} | {rerank_res.local_ms:.0f}ms"
    c3 = f"{frontier_model} {live_tokens} tok | vLLM AADToken"
    c4 = f"{audit_lines}-line JSON | {leaks} leaks, 0 GUIDs"
    print(f"MERIDIAN OPSGRID - HUGGING FACE HYBRID PIPELINE PROOF ({total_s:.1f}s)")
    print("Backends: Local HF Transformers (CPU) | Foundry Keyless | vLLM IaC")
    print("-" * 74)
    print(f"[1/4] Local HF NER   | {c1:<32} | {step1_s:5.2f}s | PASS")
    print(f"[2/4] Cross-Encoder  | {c2:<32} | {step2_s:5.2f}s | PASS")
    print(f"[3/4] Foundry + vLLM | {c3:<32} | {step3_s:5.2f}s | PASS")
    print(f"[4/4] Audit & Leaks  | {c4:<32} | {step4_s:5.2f}s | PASS")
    print("-" * 74)
    print(
        f"NER PII Gate:  dslim/distilbert-NER | {ner_res.entities_redacted} "
        "spans -> [REDACTED] | 0B egress"
    )
    print(
        "Cross-Encoder: ms-marco-MiniLM-L-6-v2 | 6->2 (-66.7%) | "
        f"margin +{rerank_res.margin_top1_vs_rank3:.2f}"
    )
    print(
        f"Top-2 SOPs:    #1 {rerank_res.top_passages[0].sop_id} "
        f"({rerank_res.top_passages[0].logit_score:+.2f}) | "
        f"#2 {rerank_res.top_passages[1].sop_id} "
        f"({rerank_res.top_passages[1].logit_score:+.2f})"
    )
    print(
        f"Foundry Live:  {frontier_model} ({live_tokens} tok) | "
        f"{cited_str} | {plan.loto_code}"
    )
    print("PII Boundary:  0 raw names sent to cloud | 0 names in response")
    print(
        f"Managed GPU:   {managed_report.instance_sku} | AADToken | "
        "billed_gpu=False"
    )
    print(f"Audit File:    {AUDIT_PATH} ({leaks} leaks, 0 GUIDs)")
    print("HUGGING FACE HYBRID PIPELINE PASSED")
    return audit


if __name__ == "__main__":
    run_huggingface_hybrid_suite()
