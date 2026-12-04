from __future__ import annotations

import sys
import textwrap
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

ALLOWED_AUTH = Literal["entra_agent_id", "managed_identity", "obo_user_delegated"]
ACCESS_LEVEL = Literal["read_only", "append_only", "delegate", "mutating"]
AUTONOMY_TIER = Literal[
    "advisory_veto", "human_in_the_loop", "bounded_autonomous", "autonomous"
]


class ControlLoop(BaseModel):
    max_turns: int = Field(ge=1, le=10)
    token_ceiling: int = Field(ge=500, le=64000)
    timeout_seconds: int = Field(ge=5, le=300)


class ToolPermission(BaseModel):
    name: str = Field(min_length=3)
    access: ACCESS_LEVEL
    auth_method: ALLOWED_AUTH
    scope: str = Field(min_length=5)

    @model_validator(mode="after")
    def reject_wildcard_scope(self) -> ToolPermission:
        if "*" in self.scope:
            raise ValueError(f"Tool {self.name!r} uses wildcard scope {self.scope!r}")
        return self


class HitlPolicy(BaseModel):
    required: bool
    cost_threshold_usd: int | None = Field(default=None, ge=0)
    escalation_confidence_below: float = Field(ge=0.5, le=0.99)
    escalation_target: str = Field(min_length=3)


class HaxControls(BaseModel):
    require_citations: bool
    expose_confidence: bool
    plain_language_rationale: bool
    human_override_affordance: str = Field(min_length=5)

    @model_validator(mode="after")
    def enforce_rai_transparency(self) -> HaxControls:
        if not (
            self.require_citations
            and self.expose_confidence
            and self.plain_language_rationale
        ):
            raise ValueError("HAX requires citations, confidence, and rationale")
        return self


class AgentContract(BaseModel):
    id: str = Field(min_length=3)
    role: Literal["orchestrator", "specialist_subagent", "advisory_veto_gate"]
    model: str
    latency_sla_ms: int | None = Field(default=None, ge=100)
    autonomy_level: AUTONOMY_TIER
    persona: str = Field(min_length=10)
    scope: str = Field(min_length=15)
    non_goals: list[str] = Field(min_length=2)
    behavioral_guidelines: list[str] = Field(min_length=1)
    control_loop: ControlLoop
    tool_permissions: list[ToolPermission] = Field(min_length=1)
    hitl_policy: HitlPolicy
    hax_controls: HaxControls

    @model_validator(mode="after")
    def enforce_mutation_hitl_boundary(self) -> AgentContract:
        has_mutating = any(t.access == "mutating" for t in self.tool_permissions)
        if has_mutating:
            if self.autonomy_level != "human_in_the_loop":
                raise ValueError(
                    f"Agent {self.id!r} has mutating tools: requires human_in_the_loop"
                )
            if not self.hitl_policy.required or self.hitl_policy.cost_threshold_usd is None:
                raise ValueError(
                    f"Agent {self.id!r} mutating tools require HITL + cost_threshold_usd"
                )
        return self


class FoundryPortfolio(BaseModel):
    region: str
    chat_models: list[str] = Field(min_length=1)
    embedding_model: str


class WorkflowTopology(BaseModel):
    pattern: str
    stages: list[str] = Field(min_length=1)


class ArchitectureContract(BaseModel):
    system: str
    contract_version: str
    foundry_portfolio: FoundryPortfolio
    workflow_topology: WorkflowTopology
    agents: list[AgentContract] = Field(min_length=1)

    @model_validator(mode="after")
    def verify_models_and_topology(self) -> ArchitectureContract:
        allowed = set(self.foundry_portfolio.chat_models)
        agent_ids = {a.id for a in self.agents}
        for agent in self.agents:
            if agent.model not in allowed:
                raise ValueError(
                    f"Agent {agent.id!r} model {agent.model!r} not in Foundry portfolio"
                )
        missing = [s for s in self.workflow_topology.stages if s not in agent_ids]
        if missing:
            raise ValueError(f"Workflow stages missing contracts: {missing}")
        return self


def load_and_validate_contract(path: Path) -> ArchitectureContract:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return ArchitectureContract.model_validate(raw)


def main() -> None:
    target = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path("architecture/agent-contracts.yaml")
    )
    print(f"Validating architecture contract: {target}\n")
    try:
        contract = load_and_validate_contract(target)
    except ValidationError as exc:
        print(f"CONTRACT REJECTED ({exc.error_count()} policy violations):\n")
        for idx, err in enumerate(exc.errors(), start=1):
            loc = ".".join(str(p) for p in err["loc"])
            msg = textwrap.fill(
                f"[{idx}] {loc}: {err['msg']}",
                width=84,
                initial_indent="  ",
                subsequent_indent="      ",
            )
            print(msg)
        sys.exit(1)

    print(
        f"System: {contract.system} v{contract.contract_version} "
        f"({contract.foundry_portfolio.region})"
    )
    print(f"Topology: {contract.workflow_topology.pattern}\n")
    print(f"{'AGENT ID':<28} {'MODEL':<13} {'AUTONOMY':<19} {'TURNS':<6} HITL")
    print("-" * 76)
    for a in contract.agents:
        hitl = (
            f"YES (>${a.hitl_policy.cost_threshold_usd})"
            if a.hitl_policy.required
            else "escalate"
        )
        print(
            f"{a.id:<28} {a.model:<13} {a.autonomy_level:<19} "
            f"{a.control_loop.max_turns:<6} {hitl}"
        )
    print(f"\nCONTRACT PASSED: {len(contract.agents)}/{len(contract.agents)} agents verified.")


if __name__ == "__main__":
    main()
