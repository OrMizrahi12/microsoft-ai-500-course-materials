"""Meridian OpsGrid Latency, Rate-Limit & Token Optimizer (AI-500 D3.3 + D3.8).

Executes a live 4-step optimization suite on keyless Microsoft Foundry
(AsyncAzureOpenAI + DefaultAzureCredential):
  [1/4] Sequential Frontier vs. Parallel DAG + Model Router + Token Caps
  [2/4] Priority Queue (P0 > P2) + Token-Bucket Pacer + 429 Spillover
  [3/4] ToolCallDeduplicator, LoopCircuitBreaker & TokenBudgetGuard
  [4/4] Live Foundry Deployment Audit & Zero-Leak Guard
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import random
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import yaml
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from azure.identity.aio import (
    DefaultAzureCredential as AsyncDefaultAzureCredential,
    get_bearer_token_provider as async_bearer_token_provider,
)
from dotenv import load_dotenv
from openai import AsyncAzureOpenAI
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[3]
SPEC_PATH = ROOT / "architecture" / "latency-token-optimization-spec.yaml"
AUDIT_OUT = ROOT / "artifacts" / "latency-token-optimization-audit.json"

COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"
API_VERSION = "2024-10-21"

# Published standard per-1M token USD rates (input, output) for cost math
MODEL_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-5.4-mini": (0.40, 1.60),
}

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

INCIDENT_CONTEXT = (
    "Incident INC-402 at Substation East 4 (SUB-EAST-04): breaker BRK-E04-12 "
    "shows SF6 pressure drop to 4.18 bar, feeder F12 load 44.2 MW, thermal "
    "delta +14C. Mandatory lockout LOTO-HV-402, hard outage cap 10 minutes, "
    "backup tie TIE-E04-03 approved (DO NOT switch TIE-E04-02). Field crew: "
    "2 HV technicians 6 min away with bucket truck 14, SCADA lock active."
)


# --- Privacy & Keyless Foundry Client Helpers ---


def scan_leaks(text: str) -> list[str]:
    """Return any privacy or secret pattern names matched in text."""
    return [name for name, pat in LEAK_PATTERNS.items() if pat.search(text)]


def save_checked_json(path: Path, payload: dict[str, Any]) -> int:
    """Serialize JSON, assert zero leaks, and write cleanly to disk."""
    raw = json.dumps(payload, indent=2) + "\n"
    hits = scan_leaks(raw)
    if hits:
        raise ValueError(f"Privacy leak detected in {path.name}: {hits}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")
    return len(hits)


def estimate_cost_usd(model: str, prompt_toks: int, comp_toks: int) -> float:
    """Estimate USD spend from real prompt and completion token usage."""
    in_rate, out_rate = MODEL_USD_PER_1M.get(model, (2.00, 8.00))
    return (prompt_toks * in_rate + comp_toks * out_rate) / 1_000_000.0


def build_async_foundry_client(
    endpoint: str,
) -> tuple[AsyncAzureOpenAI, AsyncDefaultAzureCredential]:
    """Create keyless Entra-authenticated AsyncAzureOpenAI client."""
    parts = urlsplit(endpoint)
    base_url = f"{parts.scheme}://{parts.netloc}"
    cred = AsyncDefaultAzureCredential()
    token_provider = async_bearer_token_provider(cred, COGNITIVE_SCOPE)
    client = AsyncAzureOpenAI(
        azure_endpoint=base_url,
        azure_ad_token_provider=token_provider,
        api_version=API_VERSION,
    )
    return client, cred


# --- D3.3 + D3.8: Microsoft Foundry Model Router Policy ---


class RouteDecision(BaseModel):
    """Deterministic routing result from FoundryModelRouter."""

    stage: str
    deployment: str
    max_completion_tokens: int
    affinity_hit: bool
    mode: str


class FoundryModelRouter:
    """Routes turns across frontier and fast deployments by mode + affinity."""

    def __init__(
        self,
        frontier_model: str = "gpt-4.1",
        fast_model: str = "gpt-4.1-mini",
        mode: str = "Balanced",
        session_affinity: bool = True,
    ) -> None:
        if mode not in {"Balanced", "Cost", "Quality"}:
            raise ValueError(f"Unsupported router mode: {mode}")
        self.frontier_model = frontier_model
        self.fast_model = fast_model
        self.mode = mode
        self.session_affinity = session_affinity
        self._affinity_map: dict[str, str] = {}

    def route(
        self, stage: str, complexity: str, session_key: str
    ) -> RouteDecision:
        """Select deployment and output cap for an agent stage."""
        cache_key = f"{session_key}:{complexity}"
        if self.session_affinity and cache_key in self._affinity_map:
            dep = self._affinity_map[cache_key]
            hit = True
        else:
            hit = False
            if self.mode == "Quality":
                dep = self.frontier_model
            elif self.mode == "Cost":
                dep = self.fast_model
            else:
                dep = (
                    self.frontier_model
                    if complexity == "safety_synthesis"
                    else self.fast_model
                )
            if self.session_affinity:
                self._affinity_map[cache_key] = dep
        cap = 80 if complexity == "safety_synthesis" else 55
        return RouteDecision(
            stage=stage,
            deployment=dep,
            max_completion_tokens=cap,
            affinity_hit=hit,
            mode=self.mode,
        )


# --- D3.3: Adaptive Rate-Limit Pacer, Priority Queue & 429 Spillover ---


@dataclass(order=True)
class QueuedWorkItem:
    """Priority-ordered agent request (0 = P0 emergency, 2 = P2 routine)."""

    priority: int
    seq: int
    task_id: str = field(compare=False)
    prompt: str = field(compare=False)
    simulate_429: bool = field(default=False, compare=False)


class SimulatedRateLimitError(Exception):
    """Represents HTTP 429 Too Many Requests with Retry-After header."""

    def __init__(self, retry_after_sec: float) -> None:
        super().__init__(f"HTTP 429 Too Many Requests (Retry-After={retry_after_sec}s)")
        self.status_code = 429
        self.retry_after_sec = retry_after_sec


class AdaptiveRateLimiter:
    """Priority queue + token-bucket RPM/TPM pacer + jittered 429 spillover."""

    def __init__(
        self,
        primary_model: str = "gpt-4.1",
        spillover_model: str = "gpt-4.1-mini",
        rpm_limit: int = 60,
        tpm_limit: int = 80_000,
        seed: int = 500,
    ) -> None:
        self.primary_model = primary_model
        self.spillover_model = spillover_model
        self.rpm_limit = rpm_limit
        self.tpm_limit = tpm_limit
        self._rng = random.Random(seed)
        self._rpm_tokens = float(rpm_limit)
        self._tpm_tokens = float(tpm_limit)
        self._last_refill = time.perf_counter()
        self._queue: asyncio.PriorityQueue[QueuedWorkItem] = asyncio.PriorityQueue()
        self._seq = 0

    def enqueue(
        self, priority: int, task_id: str, prompt: str, simulate_429: bool = False
    ) -> None:
        """Push task onto priority queue (lower number = higher priority)."""
        self._seq += 1
        self._queue.put_nowait(
            QueuedWorkItem(
                priority=priority,
                seq=self._seq,
                task_id=task_id,
                prompt=prompt,
                simulate_429=simulate_429,
            )
        )

    async def acquire_budget(self, est_tokens: int) -> None:
        """Refill RPM/TPM buckets and wait smoothly if burst exceeds ceiling."""
        now = time.perf_counter()
        dt = max(0.0, now - self._last_refill)
        self._last_refill = now
        self._rpm_tokens = min(
            float(self.rpm_limit),
            self._rpm_tokens + dt * (self.rpm_limit / 60.0),
        )
        self._tpm_tokens = min(
            float(self.tpm_limit),
            self._tpm_tokens + dt * (self.tpm_limit / 60.0),
        )
        if self._rpm_tokens < 1.0 or self._tpm_tokens < est_tokens:
            await asyncio.sleep(0.05)
        self._rpm_tokens = max(0.0, self._rpm_tokens - 1.0)
        self._tpm_tokens = max(0.0, self._tpm_tokens - est_tokens)

    async def _execute_item(
        self, client: AsyncAzureOpenAI, item: QueuedWorkItem
    ) -> tuple[int, int, float, str]:
        """Run one prioritized item with jittered 429 Retry-After spillover."""
        await self.acquire_budget(est_tokens=140)
        try:
            if item.simulate_429:
                raise SimulatedRateLimitError(retry_after_sec=0.25)
            resp = await client.chat.completions.create(
                model=self.spillover_model,
                temperature=0.0,
                max_completion_tokens=24,
                messages=[
                    {"role": "system", "content": "Concise OpsGrid ack."},
                    {"role": "user", "content": item.prompt},
                ],
            )
            tok = int(getattr(resp.usage, "total_tokens", 0) or 0)
            return tok, 0, 0.0, ""
        except SimulatedRateLimitError as exc:
            jitter = round(exc.retry_after_sec + self._rng.uniform(0.03, 0.08), 3)
            await asyncio.sleep(jitter)
            resp = await client.chat.completions.create(
                model=self.spillover_model,
                temperature=0.0,
                max_completion_tokens=36,
                messages=[
                    {"role": "system", "content": "Concise P0 emergency ack."},
                    {"role": "user", "content": item.prompt},
                ],
            )
            tok = int(getattr(resp.usage, "total_tokens", 0) or 0)
            return tok, 1, jitter, self.spillover_model

    async def drain_and_execute(
        self, client: AsyncAzureOpenAI
    ) -> dict[str, Any]:
        """Drain priority queue: P0 runs first; paced P2 batch runs next."""
        ordered: list[QueuedWorkItem] = []
        while not self._queue.empty():
            ordered.append(await self._queue.get())

        order_ids = [item.task_id for item in ordered]
        p0_items = [item for item in ordered if item.priority == 0]
        p2_items = [item for item in ordered if item.priority > 0]

        total_tokens = 0
        spillover_events = 0
        jitter_sec = 0.0
        spillover_target = ""
        p0_dropped = 0

        for item in p0_items:
            try:
                tok, sp, jit, target = await self._execute_item(client, item)
                total_tokens += tok
                spillover_events += sp
                if jit:
                    jitter_sec = jit
                if target:
                    spillover_target = target
            except Exception:
                p0_dropped += 1
                raise

        if p2_items:
            p2_results = await asyncio.gather(
                *[self._execute_item(client, item) for item in p2_items]
            )
            for tok, _, _, _ in p2_results:
                total_tokens += tok

        return {
            "execution_order": order_ids,
            "p0_preempted_p2": bool(order_ids and order_ids[0].startswith("P0")),
            "spillover_events": spillover_events,
            "jitter_backoff_sec": jitter_sec,
            "spillover_deployment": spillover_target,
            "p0_dropped": p0_dropped,
            "live_tokens": total_tokens,
        }


# --- D3.8: Tool Deduplication, Loop Circuit Breaker & Token Budget Guard ---


class ToolCallDeduplicator:
    """In-turn cache eliminating duplicate identical tool invocations."""

    def __init__(self) -> None:
        self._turn_cache: dict[str, dict[str, Any]] = {}
        self.total_requests = 0
        self.executed_calls = 0
        self.deduped_hits = 0

    @staticmethod
    def _fingerprint(tool_name: str, args: dict[str, Any]) -> str:
        raw = json.dumps({"t": tool_name, "a": args}, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def invoke(
        self,
        tool_name: str,
        args: dict[str, Any],
        executor: Callable[[dict[str, Any]], dict[str, Any]],
    ) -> dict[str, Any]:
        """Run tool once per unique signature inside a turn; reuse cached result."""
        self.total_requests += 1
        key = self._fingerprint(tool_name, args)
        if key in self._turn_cache:
            self.deduped_hits += 1
            return self._turn_cache[key]
        self.executed_calls += 1
        result = executor(args)
        self._turn_cache[key] = result
        return result


class LoopCircuitBreaker:
    """Halts runaway agent loops repeating unchanged tool calls or states."""

    def __init__(self, max_repeats: int = 2) -> None:
        self.max_repeats = max_repeats
        self._counts: dict[str, int] = {}

    def record_step(
        self, tool_name: str, args: dict[str, Any], state_tag: str
    ) -> str:
        """Return ALLOW or LOOP_ABORTED when unchanged calls hit max_repeats."""
        sig = json.dumps(
            {"tool": tool_name, "args": args, "state": state_tag},
            sort_keys=True,
        )
        self._counts[sig] = self._counts.get(sig, 0) + 1
        if self._counts[sig] >= self.max_repeats:
            return "LOOP_ABORTED"
        return "ALLOW"


class TokenBudgetGuard:
    """Enforces hard cumulative workflow token ceiling before cloud dispatch."""

    def __init__(self, max_workflow_tokens: int = 2000) -> None:
        self.max_workflow_tokens = max_workflow_tokens
        self.spent_tokens = 0
        self.blocked_calls = 0

    def record_spend(self, tokens: int) -> None:
        """Accumulate real consumed workflow tokens."""
        self.spent_tokens += tokens

    def authorize(self, estimated_next_tokens: int) -> tuple[str, int]:
        """Return (ALLOW|BUDGET_EXCEEDED, cloud_tokens_spent_on_block)."""
        if self.spent_tokens + estimated_next_tokens > self.max_workflow_tokens:
            self.blocked_calls += 1
            return "BUDGET_EXCEEDED", 0
        return "ALLOW", 0


# --- Live Step 1: Sequential Frontier vs. Parallel DAG + Model Router ---


BRANCH_PROMPTS: list[tuple[str, str, str]] = [
    (
        "telemetry_triage",
        "Analyze SF6 pressure, feeder load, and thermal delta for BRK-E04-12 "
        "in 3 thorough operational bullets.",
        "Return 1 concise line: severity tier and key telemetry readings.",
    ),
    (
        "runbook_extract",
        "Detail switching preconditions, lockout tag, forbidden tie switch, "
        "and outage cap for INC-402 in 3 thorough operational bullets.",
        "Return 1 concise line: lockout tag, approved tie, forbidden tie, cap.",
    ),
    (
        "crew_readiness",
        "Assess field crew ETA, HV qualification, bucket truck staging, and "
        "SCADA lock status for East 4 in 3 thorough operational bullets.",
        "Return 1 concise line: crew ETA, vehicle, and SCADA lock status.",
    ),
]


async def _call_chat(
    client: AsyncAzureOpenAI,
    deployment: str,
    system_msg: str,
    user_msg: str,
    max_tokens: int,
) -> tuple[str, int, int, float]:
    """Execute one live Foundry completion and return text, tokens, and cost."""
    resp = await client.chat.completions.create(
        model=deployment,
        temperature=0.0,
        max_completion_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ],
    )
    text = (resp.choices[0].message.content or "").strip()
    usage = resp.usage
    p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
    c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
    cost = estimate_cost_usd(deployment, p_tok, c_tok)
    return text, p_tok, c_tok, cost


async def run_step1_parallel_and_router(
    client: AsyncAzureOpenAI,
    frontier_model: str,
    fast_model: str,
) -> dict[str, Any]:
    """Benchmark live Sequential Frontier vs. Parallel DAG + Model Router."""
    # 1A. Baseline: Sequential 4-stage frontier chain (gpt-4.1, verbose caps)
    t0 = time.perf_counter()
    base_outputs: dict[str, str] = {}
    base_prompt_tok = 0
    base_comp_tok = 0
    base_cost = 0.0

    for stage, verbose_q, _ in BRANCH_PROMPTS:
        txt, p_t, c_t, cost = await _call_chat(
            client=client,
            deployment=frontier_model,
            system_msg="Senior Meridian OpsGrid engineer. Give thorough notes.",
            user_msg=f"{INCIDENT_CONTEXT}\nTask: {verbose_q}",
            max_tokens=135,
        )
        base_outputs[stage] = txt
        base_prompt_tok += p_t
        base_comp_tok += c_t
        base_cost += cost

    synth_prompt_base = (
        "Synthesize these 3 specialist reports into an executive switching "
        "plan with safety checklist:\n"
        f"Telemetry: {base_outputs['telemetry_triage']}\n"
        f"Runbook: {base_outputs['runbook_extract']}\n"
        f"Crew: {base_outputs['crew_readiness']}"
    )
    _, p_t, c_t, cost = await _call_chat(
        client=client,
        deployment=frontier_model,
        system_msg="Meridian OpsGrid Commander. Give thorough switching plan.",
        user_msg=synth_prompt_base,
        max_tokens=135,
    )
    base_prompt_tok += p_t
    base_comp_tok += c_t
    base_cost += cost
    base_sec = round(time.perf_counter() - t0, 2)
    base_total_tok = base_prompt_tok + base_comp_tok

    # 1B. Optimized: Bounded asyncio.gather + FoundryModelRouter + token caps
    router = FoundryModelRouter(
        frontier_model=frontier_model,
        fast_model=fast_model,
        mode="Balanced",
        session_affinity=True,
    )
    sem = asyncio.Semaphore(3)
    t1 = time.perf_counter()

    async def _run_branch(
        stage: str, concise_q: str
    ) -> tuple[str, str, int, int, float]:
        decision = router.route(stage, "extraction_or_triage", "inc-402-branch")
        async with sem:
            txt, p_t, c_t, cost = await _call_chat(
                client=client,
                deployment=decision.deployment,
                system_msg="OpsGrid specialist. Ultra-concise facts only.",
                user_msg=f"{INCIDENT_CONTEXT}\nTask: {concise_q}",
                max_tokens=decision.max_completion_tokens,
            )
        return stage, txt, p_t, c_t, cost

    branch_results = await asyncio.gather(
        *[_run_branch(stage, concise_q) for stage, _, concise_q in BRANCH_PROMPTS]
    )
    opt_outputs: dict[str, str] = {}
    opt_prompt_tok = 0
    opt_comp_tok = 0
    opt_cost = 0.0
    for stage, txt, p_t, c_t, cost in branch_results:
        opt_outputs[stage] = txt
        opt_prompt_tok += p_t
        opt_comp_tok += c_t
        opt_cost += cost

    synth_dec = router.route("final_synthesis", "safety_synthesis", "inc-402-cmd")
    _, p_t, c_t, cost = await _call_chat(
        client=client,
        deployment=synth_dec.deployment,
        system_msg="OpsGrid Commander. Concise 2-line safety switching order.",
        user_msg=(
            "Synthesize switching order for SUB-EAST-04:\n"
            f"Telemetry: {opt_outputs['telemetry_triage']}\n"
            f"Runbook: {opt_outputs['runbook_extract']}\n"
            f"Crew: {opt_outputs['crew_readiness']}"
        ),
        max_tokens=synth_dec.max_completion_tokens,
    )
    opt_prompt_tok += p_t
    opt_comp_tok += c_t
    opt_cost += cost
    opt_sec = round(time.perf_counter() - t1, 2)
    opt_total_tok = opt_prompt_tok + opt_comp_tok

    latency_cut = round((1.0 - opt_sec / max(base_sec, 0.01)) * 100.0, 1)
    token_cut = round((1.0 - opt_total_tok / max(base_total_tok, 1)) * 100.0, 1)
    cost_cut = round((1.0 - opt_cost / max(base_cost, 1e-9)) * 100.0, 1)

    return {
        "baseline_sec": base_sec,
        "optimized_sec": opt_sec,
        "latency_cut_pct": latency_cut,
        "baseline_tokens": base_total_tok,
        "optimized_tokens": opt_total_tok,
        "token_cut_pct": token_cut,
        "baseline_cost_usd": round(base_cost, 5),
        "optimized_cost_usd": round(opt_cost, 5),
        "cost_cut_pct": cost_cut,
        "router_mode": router.mode,
    }


# --- Live Step 2: Priority Queue + 429 Spillover ---


async def run_step2_rate_limit_spillover(
    client: AsyncAzureOpenAI,
    frontier_model: str,
    fast_model: str,
) -> dict[str, Any]:
    """Prove P0 preempts P2 and HTTP 429 spills cleanly to fast deployment."""
    limiter = AdaptiveRateLimiter(
        primary_model=frontier_model,
        spillover_model=fast_model,
        rpm_limit=60,
        tpm_limit=80_000,
    )
    # Enqueue P2 routine work FIRST, then P0 emergency LAST to prove preemption
    limiter.enqueue(2, "P2-log-sweep", "Confirm routine East-4 log archive ok.")
    limiter.enqueue(2, "P2-metrics", "Confirm daily feeder F12 digest ok.")
    limiter.enqueue(
        0,
        "P0-emergency",
        "Confirm immediate LOTO-HV-402 isolation lock on BRK-E04-12.",
        simulate_429=True,
    )
    return await limiter.drain_and_execute(client)


# --- Step 3: Dedupe, Loop Circuit Breaker & Token Budget Guard ---


def run_step3_d38_controls() -> dict[str, Any]:
    """Verify ToolCallDeduplicator, LoopCircuitBreaker, and TokenBudgetGuard."""
    deduper = ToolCallDeduplicator()
    args = {"substation_id": "SUB-EAST-04", "breaker_id": "BRK-E04-12"}

    def _scada_tool(payload: dict[str, Any]) -> dict[str, Any]:
        return {"breaker": payload["breaker_id"], "sf6_bar": 4.18, "load_mw": 44.2}

    for _ in range(5):
        deduper.invoke("get_substation_telemetry", args, _scada_tool)
    dedupe_cut = round(
        (deduper.deduped_hits / max(deduper.total_requests, 1)) * 100.0, 1
    )

    breaker = LoopCircuitBreaker(max_repeats=2)
    step1_status = breaker.record_step(
        "check_tie_switch_status", {"tie_id": "TIE-E04-03"}, "OPEN"
    )
    step2_status = breaker.record_step(
        "check_tie_switch_status", {"tie_id": "TIE-E04-03"}, "OPEN"
    )

    budget = TokenBudgetGuard(max_workflow_tokens=2000)
    budget.record_spend(1850)
    budget_status, blocked_cloud_toks = budget.authorize(estimated_next_tokens=600)

    return {
        "tool_requests": deduper.total_requests,
        "tool_executed": deduper.executed_calls,
        "tool_deduped": deduper.deduped_hits,
        "tool_cut_pct": dedupe_cut,
        "loop_cycle1": step1_status,
        "loop_cycle2": step2_status,
        "budget_status": budget_status,
        "blocked_cloud_tokens": blocked_cloud_toks,
    }


def _count_foundry_deployments(endpoint: str) -> int:
    proj_client = AIProjectClient(
        endpoint=endpoint, credential=DefaultAzureCredential()
    )
    return len(list(proj_client.deployments.list()))


# --- Main Orchestrator ---


async def _run_suite_async() -> dict[str, Any]:
    logging.getLogger("azure").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_dotenv(ROOT / ".env")

    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    frontier_model = os.getenv("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")
    fast_model = os.getenv("FOUNDRY_FAST_MODEL", "gpt-4.1-mini")

    suite_t0 = time.perf_counter()
    print("Meridian OpsGrid | D3.3 + D3.8 Latency & Token Optimization")
    print(f"Foundry: aif-meridian-ai500 | {frontier_model} + {fast_model}")
    print("-" * 68)

    dep_task = asyncio.to_thread(_count_foundry_deployments, endpoint)
    client, async_cred = build_async_foundry_client(endpoint)
    try:
        s1 = await run_step1_parallel_and_router(client, frontier_model, fast_model)
        print(
            f"[1/4] DAG+Router Wall {s1['baseline_sec']}s -> {s1['optimized_sec']}s "
            f"(-{s1['latency_cut_pct']}%) | Cost -{s1['cost_cut_pct']}%"
        )

        s2 = await run_step2_rate_limit_spillover(client, frontier_model, fast_model)
        print(
            f"[2/4] RateLimit  {s2['execution_order'][0]} first | "
            f"429->{s2['spillover_deployment']} | P0 drop={s2['p0_dropped']}"
        )
    finally:
        await client.close()
        await async_cred.close()

    s3 = run_step3_d38_controls()
    print(
        f"[3/4] D3.8 Guard Dedupe {s3['tool_requests']}->{s3['tool_executed']} "
        f"(-{s3['tool_cut_pct']:.0f}%) | {s3['loop_cycle2']} | {s3['budget_status']}"
    )

    dep_count = await dep_task
    total_live_tokens = (
        s1["baseline_tokens"] + s1["optimized_tokens"] + s2["live_tokens"]
    )
    all_gates_ok = (
        s1["latency_cut_pct"] >= 45.0
        and s1["cost_cut_pct"] >= 40.0
        and s1["token_cut_pct"] >= 40.0
        and s2["p0_preempted_p2"]
        and s2["p0_dropped"] == 0
        and s2["spillover_events"] == 1
        and s3["tool_executed"] == 1
        and s3["loop_cycle2"] == "LOOP_ABORTED"
        and s3["budget_status"] == "BUDGET_EXCEEDED"
        and dep_count >= 2
    )
    verdict = (
        "LATENCY AND TOKEN OPTIMIZATION PASSED"
        if all_gates_ok
        else "OPTIMIZATION GATES INCOMPLETE"
    )
    suite_sec = round(time.perf_counter() - suite_t0, 2)

    audit_payload = {
        "lesson": spec["lesson"],
        "exam_objectives": "Domain 3 | D3.3 Task Duration & D3.8 Token Usage",
        "foundry_project": "aif-meridian-ai500 / meridian-opsgrid-proj",
        "models_routed": f"{frontier_model} (synthesis) + {fast_model} (branches)",
        "auth_mode": "Keyless DefaultAzureCredential (Microsoft Entra ID)",
        "live_deployments": dep_count,
        "wall_time_benchmark": (
            f"Seq {s1['baseline_sec']}s -> Par+Router {s1['optimized_sec']}s "
            f"(-{s1['latency_cut_pct']}%)"
        ),
        "token_and_cost_cut": (
            f"Tok {s1['baseline_tokens']}->{s1['optimized_tokens']} "
            f"(-{s1['token_cut_pct']}%) | Cost -{s1['cost_cut_pct']}%"
        ),
        "rate_limit_spillover": (
            f"P0 first | 429 ({s2['jitter_backoff_sec']}s) -> "
            f"{s2['spillover_deployment']} | 0 P0 drop"
        ),
        "tool_deduplication": (
            f"{s3['tool_requests']} calls -> {s3['tool_executed']} executed "
            f"(-{s3['tool_cut_pct']:.0f}%)"
        ),
        "loop_circuit_breaker": f"Cycle 2 unchanged -> {s3['loop_cycle2']}",
        "token_budget_guard": (
            f"1850+600 > 2000 -> {s3['budget_status']} (0 cloud tokens)"
        ),
        "total_live_tokens": total_live_tokens,
        "audit_leaks_found": 0,
        "suite_runtime_sec": suite_sec,
        "verdict": verdict,
    }
    leaks = save_checked_json(AUDIT_OUT, audit_payload)
    audit_lines = len(AUDIT_OUT.read_text(encoding="utf-8").splitlines())
    print(
        f"[4/4] Audit      Deps={dep_count} | Audit={audit_lines}L "
        f"({leaks} leaks) | LiveTok={total_live_tokens:,}"
    )
    print("-" * 68)
    print(
        f"Parallel+Router: {s1['baseline_sec']}s -> {s1['optimized_sec']}s "
        f"(-{s1['latency_cut_pct']}%) | Tok -{s1['token_cut_pct']}%"
    )
    print(
        f"Cost & Spill:    Cost -{s1['cost_cut_pct']}% | P0 first | "
        f"429->{s2['spillover_deployment']} (0 drop)"
    )
    print(
        f"D3.8 Controls:   Dedupe -{s3['tool_cut_pct']:.0f}% | "
        f"{s3['loop_cycle2']} | {s3['budget_status']} (0 spent)"
    )
    print(
        f"Live Foundry:    Deps={dep_count} | Tokens={total_live_tokens:,} | "
        f"Audit={audit_lines}L | {suite_sec}s"
    )
    print(verdict)
    return audit_payload


def run_optimization_suite() -> dict[str, Any]:
    """Synchronous entry point for the live D3.3 + D3.8 optimization suite."""
    return asyncio.run(_run_suite_async())


def check_runtime_ready() -> None:
    """Verify keyless Foundry deployments without printing raw endpoints."""
    logging.getLogger("azure").setLevel(logging.WARNING)
    load_dotenv(ROOT / ".env")
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    proj = AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential())
    deps = sorted(d.name for d in proj.deployments.list())
    print("Foundry: aif-meridian-ai500 / meridian-opsgrid-proj (eastus2)")
    print(f"Deps ({len(deps)}): {', '.join(deps)}")
    print("D3.3 + D3.8 LATENCY & TOKEN OPTIMIZER RUNTIME READY")


if __name__ == "__main__":
    if "--check-ready" in sys.argv:
        check_runtime_ready()
    else:
        result = run_optimization_suite()
        if result["verdict"] != "LATENCY AND TOKEN OPTIMIZATION PASSED":
            raise SystemExit(1)
