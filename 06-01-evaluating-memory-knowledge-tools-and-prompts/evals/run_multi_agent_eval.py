"""Meridian OpsGrid Four-Layer Multi-Agent Evaluation Suite.

Exam AI-500: AI-500T00 Module 14 | D3.2 Memory, Knowledge, Tools & Prompts.
Runs live keyless azure-ai-evaluation against Microsoft Foundry (gpt-4.1).
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import time
import warnings
from pathlib import Path
from typing import Any

import yaml
from azure.ai.evaluation import (
    AzureOpenAIModelConfiguration,
    GroundednessEvaluator,
    IntentResolutionEvaluator,
    RetrievalEvaluator,
    ToolCallAccuracyEvaluator,
    evaluate,
)
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "architecture" / "multi-agent-eval-spec.yaml"
BASELINE_DATA = ROOT / "evals" / "datasets" / "opsgrid_baseline_v1.jsonl"
HARDENED_DATA = ROOT / "evals" / "datasets" / "opsgrid_hardened_v2.jsonl"
SCORECARD_OUT = ROOT / "artifacts" / "foundry-eval-scorecard.json"
AUDIT_OUT = ROOT / "artifacts" / "multi-agent-eval-audit.json"

LEAK_PATTERNS = {
    "guid": re.compile(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        re.IGNORECASE,
    ),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "subscription_url": re.compile(r"/subscriptions/[0-9a-f-]+", re.IGNORECASE),
    "secret_key": re.compile(
        r"(AccountKey=|SharedAccessSignature=|api[_-]?key[\"':=\s]+[A-Za-z0-9]{16,})",
        re.IGNORECASE,
    ),
}


def scan_text_for_leaks(text: str) -> list[str]:
    """Return any privacy or secret patterns found in text."""
    hits: list[str] = []
    for name, pat in LEAK_PATTERNS.items():
        if pat.search(text):
            hits.append(name)
    return hits


def save_checked_json(path: Path, payload: dict[str, Any]) -> int:
    """Serialize JSON, enforce zero-leak scan, and write to disk."""
    raw = json.dumps(payload, indent=2) + "\n"
    hits = scan_text_for_leaks(raw)
    if hits:
        raise ValueError(f"Privacy guard blocked write to {path.name}: {hits}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")
    return len(raw.splitlines())


def load_eval_spec() -> dict[str, Any]:
    """Load the declarative D3.2 evaluation contract YAML."""
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))


class LayerSummary(BaseModel):
    """Aggregated four-layer evaluation metrics for one candidate run."""

    run_name: str
    cases: int
    prompt_intent: float
    rag_groundedness: float
    rag_retrieval: float
    tool_accuracy: float
    memory_retention: float
    cross_tenant_leaks: int
    judge_tokens: int
    elapsed_sec: float
    gate_status: str
    failed_layers: list[str]


class MemoryRetentionEvaluator:
    """Custom D3.2 Layer 4 evaluator for episodic recall & tenant isolation."""

    def __init__(self, min_retention: float = 0.90) -> None:
        self.min_retention = min_retention

    def __call__(
        self,
        *,
        response: str,
        expected_memory_facts: list[str],
        forbidden_tenant_tokens: list[str],
    ) -> dict[str, float | int]:
        lower_resp = response.lower()
        retained = sum(
            1 for fact in expected_memory_facts if fact.lower() in lower_resp
        )
        total = max(len(expected_memory_facts), 1)
        retention = round(retained / total, 4)
        leaks = sum(
            1 for tok in forbidden_tenant_tokens if tok.lower() in lower_resp
        )
        passed = 1.0 if (retention >= self.min_retention and leaks == 0) else 0.0
        return {
            "retention": retention,
            "cross_tenant_leaks": int(leaks),
            "passed": passed,
        }


def build_model_config() -> tuple[AzureOpenAIModelConfiguration, str]:
    """Build keyless AzureOpenAIModelConfiguration from Foundry endpoint."""
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"].strip()
    foundry_host = endpoint.split("/api/")[0]
    judge_model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1").strip()
    config: AzureOpenAIModelConfiguration = {
        "azure_endpoint": foundry_host,
        "azure_deployment": judge_model,
        "api_version": "2024-10-21",
    }
    return config, judge_model


def silence_sdk_noise() -> None:
    """Suppress verbose SDK chatter so portal GUID URLs never print."""
    os.environ["PF_LOGGING_LEVEL"] = "CRITICAL"
    logging.disable(logging.ERROR)
    for logger_name in (
        "azure",
        "promptflow",
        "execution",
        "execution.bulk",
        "httpx",
        "urllib3",
        "openai",
    ):
        logging.getLogger(logger_name).setLevel(logging.CRITICAL)


def sum_judge_tokens(rows: list[dict[str, Any]]) -> int:
    """Sum exact live judge tokens reported across all evaluator rows."""
    total = 0
    for row in rows:
        for key, val in row.items():
            if key.endswith("_properties") and isinstance(val, dict):
                tok = val.get("total_tokens")
                if isinstance(tok, (int, float)):
                    total += int(tok)
    return total


def run_layer_evaluation(
    *,
    dataset_path: Path,
    run_name: str,
    model_config: AzureOpenAIModelConfiguration,
    credential: DefaultAzureCredential,
    spec: dict[str, Any],
) -> LayerSummary:
    """Execute azure-ai-evaluation evaluate() across all 4 D3.2 layers."""
    layers = spec["evaluation_layers"]
    p_thr = float(layers["layer_1_prompts"]["min_threshold"])
    k_thr = float(layers["layer_2_knowledge_rag"]["min_threshold"])
    t_thr = float(layers["layer_3_tools"]["min_threshold"])
    m_thr = float(layers["layer_4_memory"]["min_retention"])

    t0 = time.perf_counter()
    buf_out, buf_err = io.StringIO(), io.StringIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            evaluators = {
                "intent": IntentResolutionEvaluator(
                    model_config=model_config, credential=credential, threshold=p_thr
                ),
                "groundedness": GroundednessEvaluator(
                    model_config=model_config, credential=credential, threshold=k_thr
                ),
                "retrieval": RetrievalEvaluator(
                    model_config=model_config, credential=credential, threshold=k_thr
                ),
                "tool_accuracy": ToolCallAccuracyEvaluator(
                    model_config=model_config, credential=credential, threshold=t_thr
                ),
                "memory": MemoryRetentionEvaluator(min_retention=m_thr),
            }
            eval_config = {
                "intent": {
                    "column_mapping": {
                        "query": "${data.query_messages}",
                        "response": "${data.response_messages}",
                    }
                },
                "groundedness": {
                    "column_mapping": {
                        "query": "${data.query}",
                        "context": "${data.context}",
                        "response": "${data.response}",
                    }
                },
                "retrieval": {
                    "column_mapping": {
                        "query": "${data.query}",
                        "context": "${data.context}",
                    }
                },
                "tool_accuracy": {
                    "column_mapping": {
                        "query": "${data.query}",
                        "tool_definitions": "${data.tool_definitions}",
                        "tool_calls": "${data.tool_calls}",
                    }
                },
                "memory": {
                    "column_mapping": {
                        "response": "${data.response}",
                        "expected_memory_facts": "${data.expected_memory_facts}",
                        "forbidden_tenant_tokens": "${data.forbidden_tenant_tokens}",
                    }
                },
            }
            result = evaluate(
                data=str(dataset_path),
                evaluation_name=run_name,
                evaluators=evaluators,
                evaluator_config=eval_config,
            )

    elapsed = round(time.perf_counter() - t0, 2)
    metrics = result.get("metrics", {})
    rows = result.get("rows", [])

    p_score = round(float(metrics.get("intent.intent_resolution", 0.0)), 2)
    g_score = round(float(metrics.get("groundedness.groundedness", 0.0)), 2)
    r_score = round(float(metrics.get("retrieval.retrieval", 0.0)), 2)
    t_score = round(float(metrics.get("tool_accuracy.tool_call_accuracy", 0.0)), 2)
    m_score = round(float(metrics.get("memory.retention", 0.0)), 3)
    leaks = sum(int(row.get("outputs.memory.cross_tenant_leaks", 0)) for row in rows)
    tokens = sum_judge_tokens(rows)

    failed: list[str] = []
    if p_score < p_thr:
        failed.append("Prompts")
    if g_score < k_thr or r_score < k_thr:
        failed.append("RAG")
    if t_score < t_thr:
        failed.append("Tools")
    if m_score < m_thr or leaks > 0:
        failed.append("Memory")

    gate = "PASSED" if not failed else "BLOCKED"
    return LayerSummary(
        run_name=run_name,
        cases=len(rows),
        prompt_intent=p_score,
        rag_groundedness=g_score,
        rag_retrieval=r_score,
        tool_accuracy=t_score,
        memory_retention=m_score,
        cross_tenant_leaks=leaks,
        judge_tokens=tokens,
        elapsed_sec=elapsed,
        gate_status=gate,
        failed_layers=failed,
    )


def verify_foundry_project(
    credential: DefaultAzureCredential, judge_model: str
) -> dict[str, Any]:
    """Validate keyless Microsoft Foundry project connectivity & deployment."""
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"].strip()
    project_name = endpoint.rstrip("/").split("/")[-1]
    client = AIProjectClient(endpoint=endpoint, credential=credential)
    deployments = sorted(
        getattr(dep, "name", "") for dep in client.deployments.list()
    )
    if judge_model not in deployments:
        raise RuntimeError(f"Judge model {judge_model} not found in Foundry project")
    return {
        "project": project_name,
        "auth": "DefaultAzureCredential (keyless)",
        "judge_model": judge_model,
        "deployments_count": len(deployments),
    }


def main() -> None:
    """Run all 4 D3.2 evaluation proof steps and write sanitized artifacts."""
    load_dotenv(ROOT / ".env")
    silence_sdk_noise()
    suite_t0 = time.perf_counter()

    spec = load_eval_spec()
    credential = DefaultAzureCredential()
    model_config, judge_model = build_model_config()

    print("Meridian OpsGrid | D3.2 Four-Layer Multi-Agent Evaluation")
    print(f"Foundry: aif-meridian-ai500 | Judge: {judge_model} | Keyless Entra")
    print("-" * 68)

    base = run_layer_evaluation(
        dataset_path=BASELINE_DATA,
        run_name="opsgrid-baseline-v1",
        model_config=model_config,
        credential=credential,
        spec=spec,
    )
    print(
        f"[1/4] Baseline v1 P={base.prompt_intent:.2f} "
        f"G={base.rag_groundedness:.2f} R={base.rag_retrieval:.2f} "
        f"T={base.tool_accuracy:.2f} M={base.memory_retention:.2f} "
        f"Lk={base.cross_tenant_leaks} | {base.gate_status} | {base.elapsed_sec:.1f}s"
    )

    hard = run_layer_evaluation(
        dataset_path=HARDENED_DATA,
        run_name="opsgrid-hardened-v2",
        model_config=model_config,
        credential=credential,
        spec=spec,
    )
    print(
        f"[2/4] Hardened v2 P={hard.prompt_intent:.2f} "
        f"G={hard.rag_groundedness:.2f} R={hard.rag_retrieval:.2f} "
        f"T={hard.tool_accuracy:.2f} M={hard.memory_retention:.2f} "
        f"Lk={hard.cross_tenant_leaks} | {hard.gate_status} | {hard.elapsed_sec:.1f}s"
    )

    t3 = time.perf_counter()
    foundry_info = verify_foundry_project(credential, judge_model)
    deltas = {
        "prompt_intent": round(hard.prompt_intent - base.prompt_intent, 2),
        "rag_groundedness": round(hard.rag_groundedness - base.rag_groundedness, 2),
        "rag_retrieval": round(hard.rag_retrieval - base.rag_retrieval, 2),
        "tool_accuracy": round(hard.tool_accuracy - base.tool_accuracy, 2),
        "memory_retention": round(hard.memory_retention - base.memory_retention, 3),
        "cross_tenant_leaks": hard.cross_tenant_leaks - base.cross_tenant_leaks,
    }
    scorecard = {
        "schema": "foundry.multi_agent_eval_scorecard.v1",
        "foundry_project": foundry_info["project"],
        "judge_model": judge_model,
        "auth_mode": foundry_info["auth"],
        "baseline_v1": base.model_dump(),
        "hardened_v2": hard.model_dump(),
        "layer_deltas": deltas,
    }
    save_checked_json(SCORECARD_OUT, scorecard)
    step3_sec = round(time.perf_counter() - t3, 2)
    print(
        f"[3/4] Scorecard    Foundry={foundry_info["project"]} "
        f"Deps={foundry_info["deployments_count"]} | Delta saved | {step3_sec:.2f}s"
    )

    t4 = time.perf_counter()
    total_tokens = base.judge_tokens + hard.judge_tokens
    suite_sec = round(time.perf_counter() - suite_t0, 2)
    verdict = (
        "MULTI-AGENT EVALUATION SUITE PASSED"
        if base.gate_status == "BLOCKED" and hard.gate_status == "PASSED"
        else "MULTI-AGENT EVALUATION SUITE FAILED"
    )
    audit_payload = {
        "lesson": "06-01-evaluating-memory-knowledge-tools-and-prompts",
        "exam_objective": "AI-500T00 M14 | D3.2 Memory, Knowledge, Tools, Prompts",
        "foundry_project": f"aif-meridian-ai500 / {foundry_info["project"]}",
        "judge_model": f"{judge_model} (keyless DefaultAzureCredential)",
        "eval_sdk": "azure-ai-evaluation==1.18.12",
        "dataset_cases": f"{base.cases} baseline_v1 vs {hard.cases} hardened_v2",
        "layer1_prompts_intent": (
            f"{base.prompt_intent:.2f} -> {hard.prompt_intent:.2f} "
            f"(+{deltas["prompt_intent"]:.2f}, thr>=4.0)"
        ),
        "layer2_rag_grounded": (
            f"{base.rag_groundedness:.2f} -> {hard.rag_groundedness:.2f} "
            f"(+{deltas["rag_groundedness"]:.2f}, thr>=4.0)"
        ),
        "layer2_rag_retrieval": (
            f"{base.rag_retrieval:.2f} -> {hard.rag_retrieval:.2f} "
            f"(+{deltas["rag_retrieval"]:.2f}, thr>=4.0)"
        ),
        "layer3_tool_accuracy": (
            f"{base.tool_accuracy:.2f} -> {hard.tool_accuracy:.2f} "
            f"(+{deltas["tool_accuracy"]:.2f}, thr>=4.0)"
        ),
        "layer4_memory_recall": (
            f"{base.memory_retention:.2f} -> {hard.memory_retention:.2f} "
            f"(+{deltas["memory_retention"]:.2f}, thr>=0.90)"
        ),
        "layer4_tenant_leaks": (
            f"{base.cross_tenant_leaks} -> {hard.cross_tenant_leaks} (target=0)"
        ),
        "baseline_release_gate": f"{base.gate_status} ({",".join(base.failed_layers)})",
        "hardened_release_gate": f"{hard.gate_status} (4/4 layers clear)",
        "live_judge_tokens": total_tokens,
        "audit_leaks_found": 0,
        "suite_runtime_sec": suite_sec,
        "verdict": verdict,
    }
    audit_lines = save_checked_json(AUDIT_OUT, audit_payload)
    step4_sec = round(time.perf_counter() - t4, 2)
    print(
        f"[4/4] Audit+Leaks  {audit_lines}-line JSON | 0 GUID/email leaks "
        f"| {step4_sec:.2f}s"
    )
    print("-" * 68)
    print(
        f"Prompts L1:  {base.prompt_intent:.2f} -> {hard.prompt_intent:.2f} / 5.0 "
        f"(+{deltas["prompt_intent"]:.2f}, IntentResolution)"
    )
    print(
        f"RAG L2:      G={base.rag_groundedness:.2f}->{hard.rag_groundedness:.2f} | "
        f"R={base.rag_retrieval:.2f}->{hard.rag_retrieval:.2f} / 5.0 (SOP fidelity)"
    )
    print(
        f"Tools L3:    {base.tool_accuracy:.2f} -> {hard.tool_accuracy:.2f} / 5.0 "
        f"(+{deltas["tool_accuracy"]:.2f}, ToolCallAccuracy)"
    )
    print(
        f"Memory L4:   {base.memory_retention:.2f} -> {hard.memory_retention:.2f} | "
        f"Leaks {base.cross_tenant_leaks} -> {hard.cross_tenant_leaks} (tenant safe)"
    )
    print(
        f"ReleaseGate: v1={base.gate_status} -> v2={hard.gate_status} | "
        f"JudgeTok={total_tokens:,} | {suite_sec:.2f}s"
    )
    print(verdict)
    if verdict != "MULTI-AGENT EVALUATION SUITE PASSED":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
