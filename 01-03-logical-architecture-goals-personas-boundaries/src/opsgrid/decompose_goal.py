from __future__ import annotations

import os
import sys
import textwrap
import time
from pathlib import Path
from typing import Literal

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from validate_contracts import ArchitectureContract, load_and_validate_contract


class PlannedStep(BaseModel):
    step_number: int = Field(ge=1, le=6)
    phase: Literal[
        "triage", "diagnostics", "compliance_veto", "hitl_gate", "remediation"
    ]
    assigned_agent: str
    model: str
    max_turns: int = Field(ge=1, le=10)
    tool_names: list[str] = Field(min_length=1)
    requires_hitl: bool
    hax_requirement: str
    objective: str


class ExecutionPlan(BaseModel):
    scenario_id: str
    why_multi_agent: str
    steps: list[PlannedStep] = Field(min_length=4, max_length=5)


def verify_plan_against_contracts(
    plan: ExecutionPlan, contract: ArchitectureContract
) -> list[str]:
    by_id = {a.id: a for a in contract.agents}
    violations: list[str] = []
    seen_hitl = False
    for step in plan.steps:
        agent = by_id.get(step.assigned_agent)
        if agent is None:
            violations.append(f"Step {step.step_number}: unknown {step.assigned_agent}")
            continue
        if step.model != agent.model:
            violations.append(
                f"Step {step.step_number}: model {step.model} != {agent.model}"
            )
        if step.max_turns > agent.control_loop.max_turns:
            violations.append(
                f"Step {step.step_number}: max_turns {step.max_turns} exceeds limit"
            )
        allowed_tools = {t.name: t for t in agent.tool_permissions}
        for tool_name in step.tool_names:
            tool = allowed_tools.get(tool_name)
            if tool is None:
                violations.append(
                    f"Step {step.step_number}: unauthorized tool {tool_name}"
                )
            elif tool.access == "mutating" and not (step.requires_hitl or seen_hitl):
                violations.append(
                    f"Step {step.step_number}: mutating {tool_name} lacks HITL gate"
                )
        if step.requires_hitl or step.phase == "hitl_gate":
            seen_hitl = True
    return violations


def main() -> None:
    load_dotenv()
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    planner_model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")

    contract_path = Path("architecture/agent-contracts.yaml")
    scenario_path = Path("architecture/incident-scenario.yaml")

    contract = load_and_validate_contract(contract_path)
    scenario_text = scenario_path.read_text(encoding="utf-8")
    contract_text = contract_path.read_text(encoding="utf-8")

    print("Meridian OpsGrid AI :: Keyless Goal Decomposition Dry-Run")
    print(f"Planner: {planner_model} | Contracts Validated: {len(contract.agents)} agents\n")

    instructions = (
        "You are Meridian OpsGrid coordinator_agent. Decompose the outage into 4 "
        "ordered workflow steps (triage, diagnostics, compliance_veto, hitl_gate) "
        "using ONLY agent IDs, models, max_turns, and exact tool_names from the "
        "contract YAML. Set requires_hitl=true on dispatch_remediation_agent. "
        "Keep why_multi_agent under 18 words, describe hax_requirement in 4-6 "
        "plain English words (e.g. 'citations, confidence score, override control'), "
        "and keep each objective under 12 words."
    )
    prompt = f"SCENARIO:\n{scenario_text}\n\nCONTRACTS:\n{contract_text}"

    t0 = time.perf_counter()
    with (
        DefaultAzureCredential() as credential,
        AIProjectClient(endpoint=endpoint, credential=credential) as project_client,
        project_client.get_openai_client() as openai_client,
    ):
        response = openai_client.responses.parse(
            model=planner_model,
            instructions=instructions,
            input=prompt,
            text_format=ExecutionPlan,
        )
    latency_ms = round((time.perf_counter() - t0) * 1000)
    plan: ExecutionPlan = response.output_parsed

    print(f"Scenario: {plan.scenario_id} (Foundry v2 structured plan in {latency_ms} ms)")
    why_lines = textwrap.fill(plan.why_multi_agent, width=72, subsequent_indent=" " * 17)
    print(f"Why Multi-Agent: {why_lines}\n")
    for s in plan.steps:
        gate = "HITL REQUIRED (>$500)" if s.requires_hitl else "bounded/autonomous"
        tools = ", ".join(s.tool_names)
        print(f"  {s.step_number}. [{s.phase.upper()}] {s.assigned_agent} ({s.model}, <= {s.max_turns} turns)")
        print(f"     Tools: {tools} | Gate: {gate}")
        print(f"     HAX:   {s.hax_requirement} | Goal: {s.objective}")

    violations = verify_plan_against_contracts(plan, contract)
    if violations:
        print("\nPOLICY CROSS-CHECK FAILED:")
        for v in violations:
            print(f"  - {v}")
        sys.exit(1)

    print("\nPOLICY CROSS-CHECK PASSED: 0 unauthorized tools, HITL enforced before mutation.")


if __name__ == "__main__":
    main()
