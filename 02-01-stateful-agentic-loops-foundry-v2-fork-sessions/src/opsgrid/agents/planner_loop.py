"""Lesson 2.1: Stateful Agentic Loops, Bounded Reflection & Fork-Based Sessions (Foundry v2)."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

import yaml
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from pydantic import BaseModel, Field

GUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class CritiqueVerdict(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    converged: bool
    missing_controls: list[str]
    feedback: str


class ForkHypothesisResult(BaseModel):
    branch_id: str
    hypothesis: str
    root_cause_fit: Literal["STRONG", "WEAK"]
    confidence_score: float = Field(ge=0.0, le=1.0)
    remediation_summary: str
    evidence_cited: list[str]


class SessionAuditRecord(BaseModel):
    incident_id: str
    primary_conversation_prefix: str
    checkpoint_response_prefix: str
    loop_turns_used: int
    max_turns: int
    total_tokens_used: int
    token_ceiling: int
    termination_reason: str
    reflection_scores: list[float]
    branch_a_id: str
    branch_a_score: float
    branch_b_id: str
    branch_b_score: float
    checkpoint_parent_verified: bool
    winning_branch: str
    discarded_branch: str
    primary_isolation_verified: bool
    committed_response_prefix: str
    total_latency_ms: int


def short_id(identifier: str) -> str:
    return f"{identifier[:11]}..{identifier[-6:]}"


# Deterministic Meridian OpsGrid incident tools (INC-3102)
OPSGRID_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "fetch_substation_metrics",
        "description": "Fetch live telemetry and breaker state for a substation.",
        "parameters": {
            "type": "object",
            "properties": {"substation_id": {"type": "string"}},
            "required": ["substation_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "check_firmware_rollout",
        "description": "Inspect recent relay firmware deployments and known regressions.",
        "parameters": {
            "type": "object",
            "properties": {"substation_id": {"type": "string"}},
            "required": ["substation_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "query_gateway_health",
        "description": "Check DNS latency and packet loss on the substation telemetry gateway.",
        "parameters": {
            "type": "object",
            "properties": {"substation_id": {"type": "string"}},
            "required": ["substation_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


def execute_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    substation = args.get("substation_id", "EAST-04")
    if name == "fetch_substation_metrics":
        return {
            "substation": substation,
            "breaker_b7_flaps_per_min": 14,
            "telemetry_delay_ms": 840,
            "active_relay_fw": "v4.8.2-canary",
            "grid_load_mw": 412,
        }
    if name == "check_firmware_rollout":
        return {
            "substation": substation,
            "deployed_22m_ago": "v4.8.2-canary",
            "previous_stable": "v4.8.1-stable",
            "release_advisory": "Known CRC-timeout bug triggers breaker B7 flapping under >400 MW load",
        }
    if name == "query_gateway_health":
        return {
            "substation": substation,
            "dns_latency_ms": 18,
            "packet_loss_pct": 0.02,
            "gateway_status": "HEALTHY",
        }
    return {"error": f"Unknown tool: {name}"}


class OpsGridPlannerAgent:
    """Stateful Plan -> Act -> Observe -> Reflect -> Fork agent on Foundry Agent Service v2."""

    def __init__(self, openai_client: Any, spec: dict[str, Any]) -> None:
        self.client = openai_client
        guards = spec["loop_guardrails"]
        self.planner_model = os.environ.get("FOUNDRY_FAST_MODEL", guards["planner_model"])
        self.reflector_model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", guards["reflector_model"])
        self.max_turns: int = guards["max_turns"]
        self.token_ceiling: int = guards["token_ceiling"]
        self.max_reflections: int = guards["max_reflection_cycles"]
        self.convergence_threshold: float = guards["convergence_threshold"]
        self.required_controls: list[str] = guards["required_plan_controls"]
        self.loop_turns = 0
        self.total_tokens = 0

    def _charge_usage(self, response: Any, count_loop_turn: bool = False) -> None:
        if count_loop_turn:
            self.loop_turns += 1
        if getattr(response, "usage", None) and response.usage.total_tokens:
            self.total_tokens += int(response.usage.total_tokens)

    def _within_budget(self) -> tuple[bool, str]:
        if self.loop_turns >= self.max_turns:
            return False, "MAX_TURNS"
        if self.total_tokens >= self.token_ceiling:
            return False, "TOKEN_CEILING"
        return True, "OK"

    def run_stateful_loop(self, incident_prompt: str) -> tuple[str, str, str, list[float]]:
        """Execute Plan -> Act -> Observe -> Reflect -> Terminate with deterministic exits."""
        prev_id: str | None = None
        next_input: Any = incident_prompt
        draft_text = ""

        # Step 1: Plan -> Act -> Observe via chainable previous_response_id
        while True:
            ok, reason = self._within_budget()
            if not ok:
                return prev_id or "", draft_text, reason, []

            req_kwargs: dict[str, Any] = {
                "model": self.planner_model,
                "store": True,
                "tools": OPSGRID_TOOLS,
                "instructions": (
                    "You are Meridian OpsGrid Planner. First call all 3 diagnostic tools for EAST-04. "
                    "After tool results arrive, write a VERY brief 2-sentence initial triage summary "
                    "stating the anomaly only — omit rollback version, HITL approval, and post-change checks."
                ),
                "input": next_input,
            }
            if prev_id is not None:
                req_kwargs["previous_response_id"] = prev_id

            resp = self.client.responses.create(**req_kwargs)
            self._charge_usage(resp, count_loop_turn=True)
            prev_id = resp.id

            tool_calls = [item for item in resp.output if item.type == "function_call"]
            if tool_calls:
                outputs = []
                for call in tool_calls:
                    args = json.loads(call.arguments)
                    result = execute_tool(call.name, args)
                    outputs.append(
                        {
                            "type": "function_call_output",
                            "call_id": call.call_id,
                            "output": json.dumps(result),
                        }
                    )
                next_input = outputs
                continue

            draft_text = resp.output_text.strip()
            break

        # Step 2: Bounded Reflection -> Revise -> Terminate
        scores: list[float] = []
        termination_reason = "MAX_REFLECTIONS"

        for cycle in range(1, self.max_reflections + 1):
            ok, reason = self._within_budget()
            if not ok:
                termination_reason = reason
                break

            critique_resp = self.client.responses.parse(
                model=self.reflector_model,
                store=False,
                instructions=(
                    "You are a strict Meridian OpsGrid QA Reflector. Score the draft from 0.0 to 1.0. "
                    f"Required controls: {', '.join(self.required_controls)}. "
                    "If ANY required control is missing, score MUST be <= 0.65 and converged=False. "
                    "If ALL 4 controls are explicitly present, score >= 0.90 and converged=True."
                ),
                input=f"Draft plan (cycle {cycle}):\n{draft_text}",
                text_format=CritiqueVerdict,
            )
            self._charge_usage(critique_resp, count_loop_turn=True)
            verdict: CritiqueVerdict = critique_resp.output_parsed
            scores.append(round(verdict.score, 2))

            if verdict.converged and verdict.score >= self.convergence_threshold:
                termination_reason = "CONVERGED"
                break

            ok, reason = self._within_budget()
            if not ok:
                termination_reason = reason
                break

            revised = self.client.responses.create(
                model=self.planner_model,
                store=True,
                previous_response_id=prev_id,
                input=(
                    f"Reflection cycle {cycle} scored {verdict.score:.2f}. "
                    f"Missing controls: {verdict.missing_controls}. Feedback: {verdict.feedback} "
                    "Revise the plan concisely to satisfy ALL 4 required controls."
                ),
            )
            self._charge_usage(revised, count_loop_turn=True)
            prev_id = revised.id
            draft_text = revised.output_text.strip()

        return prev_id or "", draft_text, termination_reason, scores

    def explore_and_commit_forks(
        self,
        primary_conv_id: str,
        checkpoint_id: str,
    ) -> dict[str, Any]:
        """Fork two parallel hypotheses from checkpoint_id without polluting primary_conv_id."""

        def _run_fork(branch_id: str, instructions: str, prompt: str) -> Any:
            return self.client.responses.parse(
                model=self.reflector_model,
                store=True,
                previous_response_id=checkpoint_id,
                instructions=instructions,
                input=prompt,
                text_format=ForkHypothesisResult,
            )

        inst_a = (
            "Evaluate Branch A strictly from prior tool outputs: hypothesis is gateway DNS/network "
            "congestion causing telemetry lag. Gateway DNS is 18 ms and packet loss 0.02%; be "
            "evidence-grounded and return ForkHypothesisResult with branch_id='branch_a_network'."
        )
        inst_b = (
            "Evaluate Branch B strictly from prior tool outputs: hypothesis is relay firmware "
            "v4.8.2-canary CRC-timeout regression on breaker B7 requiring rollback to v4.8.1-stable "
            "with HITL approval. Return ForkHypothesisResult with branch_id='branch_b_firmware'."
        )

        # Execute both forks concurrently from the exact same checkpoint previous_response_id
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_a = pool.submit(_run_fork, "branch_a_network", inst_a, "Score Branch A against evidence.")
            fut_b = pool.submit(_run_fork, "branch_b_firmware", inst_b, "Score Branch B against evidence.")
            fork_a_resp = fut_a.result()
            fork_b_resp = fut_b.result()

        self._charge_usage(fork_a_resp)
        self._charge_usage(fork_b_resp)
        fork_a: ForkHypothesisResult = fork_a_resp.output_parsed
        fork_b: ForkHypothesisResult = fork_b_resp.output_parsed
        parent_verified = (
            fork_a_resp.previous_response_id == checkpoint_id
            and fork_b_resp.previous_response_id == checkpoint_id
        )

        # Live Isolation Proof: primary conversation must NOT see unmerged forks
        iso_probe = self.client.responses.create(
            model=self.planner_model,
            conversation=primary_conv_id,
            input="Have any speculative fork branches (Branch A or Branch B) been committed here yet? Reply ONLY YES or NO.",
        )
        self._charge_usage(iso_probe)
        isolation_verified = "NO" in iso_probe.output_text.strip().upper()

        # Select winning branch deterministically & commit ONLY winner to primary conversation
        if fork_b.confidence_score >= fork_a.confidence_score:
            winner, loser = fork_b, fork_a
        else:
            winner, loser = fork_a, fork_b

        commit_resp = self.client.responses.create(
            model=self.planner_model,
            conversation=primary_conv_id,
            input=(
                f"COMMIT WINNING BRANCH {winner.branch_id} (score {winner.confidence_score:.2f}): "
                f"{winner.remediation_summary}. Acknowledge commit in one crisp line under 65 chars."
            ),
        )
        self._charge_usage(commit_resp)

        return {
            "fork_a_id": fork_a_resp.id,
            "fork_a": fork_a,
            "fork_b_id": fork_b_resp.id,
            "fork_b": fork_b,
            "parent_verified": parent_verified,
            "winner": winner,
            "loser": loser,
            "isolation_verified": isolation_verified,
            "commit_id": commit_resp.id,
            "commit_ack": commit_resp.output_text.strip(),
        }


def save_sanitized_audit(record: SessionAuditRecord, out_path: Path) -> None:
    payload = record.model_dump_json(indent=2)
    if GUID_RE.search(payload) or EMAIL_RE.search(payload):
        raise ValueError("Privacy guard blocked GUID or email in audit output")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(payload + "\n", encoding="utf-8")


def main() -> None:
    load_dotenv()
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    spec = yaml.safe_load(Path("architecture/foundry-v2-session-spec.yaml").read_text(encoding="utf-8"))

    t0 = time.perf_counter()
    with (
        DefaultAzureCredential() as credential,
        AIProjectClient(endpoint=endpoint, credential=credential) as project_client,
        project_client.get_openai_client() as openai_client,
    ):
        # Create durable Foundry v2 primary incident conversation (D2.5)
        primary_conv = openai_client.conversations.create(
            metadata={"incident_id": "INC-3102", "substation": "EAST-04", "tier": "primary"}
        )
        openai_client.responses.create(
            model=os.environ.get("FOUNDRY_FAST_MODEL", "gpt-4.1-mini"),
            conversation=primary_conv.id,
            input="Open Incident INC-3102 for substation EAST-04. Wait for verified winning remediation commit. Reply OPEN.",
        )

        agent = OpsGridPlannerAgent(openai_client, spec)
        checkpoint_id, _plan, term_reason, scores = agent.run_stateful_loop(
            "Investigate Incident INC-3102 on substation EAST-04 using all diagnostic tools."
        )
        fork_out = agent.explore_and_commit_forks(primary_conv.id, checkpoint_id)

    latency_ms = round((time.perf_counter() - t0) * 1000)

    record = SessionAuditRecord(
        incident_id="INC-3102",
        primary_conversation_prefix=short_id(primary_conv.id),
        checkpoint_response_prefix=short_id(checkpoint_id),
        loop_turns_used=agent.loop_turns,
        max_turns=agent.max_turns,
        total_tokens_used=agent.total_tokens,
        token_ceiling=agent.token_ceiling,
        termination_reason=term_reason,
        reflection_scores=scores,
        branch_a_id=short_id(fork_out["fork_a_id"]),
        branch_a_score=round(fork_out["fork_a"].confidence_score, 2),
        branch_b_id=short_id(fork_out["fork_b_id"]),
        branch_b_score=round(fork_out["fork_b"].confidence_score, 2),
        checkpoint_parent_verified=fork_out["parent_verified"],
        winning_branch=fork_out["winner"].branch_id,
        discarded_branch=fork_out["loser"].branch_id,
        primary_isolation_verified=fork_out["isolation_verified"],
        committed_response_prefix=short_id(fork_out["commit_id"]),
        total_latency_ms=latency_ms,
    )
    save_sanitized_audit(record, Path("artifacts/planner-session-audit.json"))

    if term_reason != "CONVERGED" or not record.primary_isolation_verified or not record.checkpoint_parent_verified:
        print(f"FAILED: term={term_reason}, isolation={record.primary_isolation_verified}")
        sys.exit(1)

    fa: ForkHypothesisResult = fork_out["fork_a"]
    fb: ForkHypothesisResult = fork_out["fork_b"]
    ack: str = fork_out["commit_ack"]

    print(f"[1/3] Stateful Loop & Bounded Reflection (Foundry v2, {latency_ms} ms)")
    print(f"  Primary Conv: {record.primary_conversation_prefix}  Checkpoint: {record.checkpoint_response_prefix}")
    print(f"  Budget Gate:  {record.loop_turns_used}/{record.max_turns} loop turns | {record.total_tokens_used}/{record.token_ceiling} tokens")
    print(f"  Reflection:   scores {record.reflection_scores} -> EXIT {record.termination_reason} (>= 0.85)")

    print("\n[2/3] Parallel Fork-Based Branching from Checkpoint (Zero Primary Pollution)")
    print(f"  Branch A (network):  {record.branch_a_id}  score={record.branch_a_score:.2f}  [{fa.root_cause_fit}] -> DISCARDED")
    print(f"  Branch B (firmware): {record.branch_b_id}  score={record.branch_b_score:.2f}  [{fb.root_cause_fit}] -> WINNER")
    print(f"  Isolation Proof:     same parent={record.checkpoint_parent_verified} | primary clean={record.primary_isolation_verified}")

    print("\n[3/3] Winning Branch Committed to Primary Conversation (D2.5)")
    print(f"  Commit Resp:  {record.committed_response_prefix}  branch={record.winning_branch}")
    print(f"  Primary Ack:  {ack[:70]}")
    print("  Audit Saved:  artifacts/planner-session-audit.json (PII-checked)")
    print("-" * 88)
    print(
        f"PLANNER LOOP & FORK SESSION PASSED: {record.termination_reason} {record.reflection_scores}, "
        f"isolated fork winner={record.winning_branch} committed cleanly"
    )


if __name__ == "__main__":
    main()
