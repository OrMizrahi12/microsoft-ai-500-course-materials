from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Literal

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from validate_contracts import load_and_validate_contract

ProtocolChoice = Literal[
    "Responses API",
    "MCP (Streamable HTTP)",
    "A2A (Agent2Agent)",
    "Azure Service Bus",
]
IntegrationChoice = Literal[
    "APIM AI Gateway (Federated MCP)",
    "A2A Federation + Entra Boundary",
    "Event-Driven Queue + KEDA Trigger",
    "Private VNet + Internal Mesh",
]
ComputeChoice = Literal[
    "Foundry Hosted Agents",
    "Azure Container Apps",
    "Azure Functions (Flex Consumption)",
    "Azure Kubernetes Service (AKS)",
]


class WorkloadDecision(BaseModel):
    workload_id: str
    protocol: ProtocolChoice
    integration: IntegrationChoice
    compute: ComputeChoice
    rationale: str = Field(max_length=72)


class ArchitectureMatrix(BaseModel):
    decisions: list[WorkloadDecision] = Field(min_length=4, max_length=4)


WORKLOAD_PROFILES = [
    {
        "workload_id": "W1_INTERNAL_MCP_TOOL",
        "owner_agents": "triage_classifier, dispatch_remediation_agent",
        "pattern": "Internal high-throughput telemetry & failover tool catalog",
        "constraints": "Bursty calls, APIM auth/rate-limit, serverless pay-per-use",
    },
    {
        "workload_id": "W2_PARTNER_VENDOR_AGENT",
        "owner_agents": "coordinator_agent -> external field-crew vendor",
        "pattern": "Cross-org agent discovery (.well-known/agent.json) & tasks",
        "constraints": "Zero shared internal tools, scale-to-zero canary host",
    },
    {
        "workload_id": "W3_ASYNC_COMPLIANCE_AUDIT",
        "owner_agents": "compliance_auditor_agent",
        "pattern": "Long-running 15-min regulatory audit with DLQ retry",
        "constraints": "Decoupled durable messaging, KEDA scale-to-zero workers",
    },
    {
        "workload_id": "W4_CUSTOM_GPU_INFERENCE_MESH",
        "owner_agents": "open-weight specialist classifier",
        "pattern": "Custom GPU node pools, strict private CNI & service mesh",
        "constraints": "Full Kubernetes control plane; stateful client runtime",
    },
]


def verify_architecture_matrix(matrix: ArchitectureMatrix) -> list[str]:
    by_id = {d.workload_id: d for d in matrix.decisions}
    errors: list[str] = []

    w1 = by_id.get("W1_INTERNAL_MCP_TOOL")
    if (
        not w1
        or w1.protocol != "MCP (Streamable HTTP)"
        or w1.integration != "APIM AI Gateway (Federated MCP)"
        or w1.compute != "Azure Functions (Flex Consumption)"
    ):
        errors.append("W1 must pair MCP + APIM AI Gateway + Functions Flex.")

    w2 = by_id.get("W2_PARTNER_VENDOR_AGENT")
    if not w2 or w2.protocol != "A2A (Agent2Agent)" or w2.compute != "Azure Container Apps":
        errors.append("W2 cross-org partner must pair A2A + Container Apps.")

    w3 = by_id.get("W3_ASYNC_COMPLIANCE_AUDIT")
    if not w3 or w3.protocol != "Azure Service Bus" or w3.compute != "Azure Container Apps":
        errors.append("W3 async audit must pair Service Bus + Container Apps.")

    w4 = by_id.get("W4_CUSTOM_GPU_INFERENCE_MESH")
    if not w4 or w4.compute != "Azure Kubernetes Service (AKS)":
        errors.append("W4 custom GPU + service mesh must select AKS.")

    return errors


def main() -> None:
    load_dotenv()
    endpoint = os.environ["AZURE_AI_PROJECT_ENDPOINT"]
    model = os.environ.get("FOUNDRY_FLAGSHIP_MODEL", "gpt-4.1")

    contract = load_and_validate_contract(Path("architecture/agent-contracts.yaml"))
    print("Meridian OpsGrid AI :: Protocol, Integration & Compute Selector")
    print(f"Evaluator: {model} | Contracts Loaded: {len(contract.agents)} agents\n")

    instructions = (
        "You are an Exam AI-500 principal architect for Meridian OpsGrid AI. "
        "Evaluate the 4 workload profiles using the exact enum values for "
        "protocol, integration, and compute. Keep each rationale crisp and "
        "under 9 words so the matrix prints cleanly on one screen."
    )
    prompt = f"WORKLOADS:\n{WORKLOAD_PROFILES}"

    t0 = time.perf_counter()
    with (
        DefaultAzureCredential() as credential,
        AIProjectClient(endpoint=endpoint, credential=credential) as project_client,
        project_client.get_openai_client() as openai_client,
    ):
        response = openai_client.responses.parse(
            model=model,
            instructions=instructions,
            input=prompt,
            text_format=ArchitectureMatrix,
        )
    latency_ms = round((time.perf_counter() - t0) * 1000)
    matrix: ArchitectureMatrix = response.output_parsed

    print(f"Foundry v2 Architecture Matrix ({latency_ms} ms, keyless Entra ID)")
    print("-" * 74)
    for d in matrix.decisions:
        print(f"[{d.workload_id}] {d.protocol} -> {d.compute}")
        print(f"  Route: {d.integration}")
        print(f"  Why:   {d.rationale}")
    print("-" * 74)

    errors = verify_architecture_matrix(matrix)
    if errors:
        print("ARCHITECTURE CHECK FAILED:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)

    print("ARCHITECTURE MATRIX VERIFIED: 4/4 workloads match D1.5, D1.9 & D1.12.")


if __name__ == "__main__":
    main()
