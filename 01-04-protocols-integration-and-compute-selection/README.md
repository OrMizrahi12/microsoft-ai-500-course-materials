# Lesson 1.4 — Communication Protocols, Integration Routing & Azure Compute Architecture

Hands-on deliverables for **Microsoft Exam AI-500** objectives **D1.5** (Communication Protocols), **D1.9** (Integration Routing Components), and **D1.12** (Azure Compute Selection), built on the **Meridian OpsGrid AI** reference project.

## Files Included

| File | Purpose |
|---|---|
| `architecture/adr-01-protocols-compute.md` | Accepted Architecture Decision Record mapping communication hops (`Responses API`, `MCP Streamable HTTP`, `A2A`, `Azure Service Bus + DLQ`), Integration Routing Plane (`APIM AI Gateway`, `Dynamic Knowledge Router`, `A2A Federation + Entra Boundary`, `Service Bus + KEDA`), and Azure Compute Selection Matrix (`Foundry Hosted Agents`, `Azure Container Apps`, `Azure Functions Flex Consumption`, `AKS`). |
| `infra/compute-baseline.bicep` | Zero-warning Azure Bicep compute baseline defining Log Analytics, ACA Managed Environment, a scale-to-zero multi-revision ACA Coordinator (`minReplicas: 0..10`), a keyless TLS 1.2 Storage Account (`allowSharedKeyAccess: false`), a Linux Flex Consumption plan (`FC1`), and a keyless Python 3.12 MCP Function host. |
| `infra/summarize_whatif.py` | Privacy-safe CI/CD formatter for `az deployment group what-if --output json` that strips subscription GUIDs from resource IDs and outputs a concise validation table. |
| `src/opsgrid/select_architecture.py` | Keyless Microsoft Foundry v2 (`DefaultAzureCredential` + `AIProjectClient` + `responses.parse`) architecture selector that evaluates four enterprise workload profiles against Pydantic `Literal` constraints and verifies deterministic Exam AI-500 invariants. |

## Prerequisites

- Completed Lesson 1.3 workspace (`architecture/agent-contracts.yaml` and `src/opsgrid/validate_contracts.py`)
- Azure CLI with Bicep CLI installed (`az bicep version`) and signed in (`az login`)
- Python 3.12+ with `uv` (`azure-ai-projects`, `azure-identity`, `pydantic`, `python-dotenv`, `pyyaml`)
- `.env` configured with `AZURE_AI_PROJECT_ENDPOINT` and `FOUNDRY_FLAGSHIP_MODEL=gpt-4.1`

## Quick Run

1. Compile the Bicep compute baseline:
   ```bash
   az bicep build --file infra/compute-baseline.bicep
   ```

2. Validate against your Azure resource group without deploying live resources or printing subscription GUIDs:
   ```bash
   az deployment group what-if \
     --resource-group rg-meridian-ai500 \
     --template-file infra/compute-baseline.bicep \
     --output json \
     | uv run python infra/summarize_whatif.py
   ```

3. Run the keyless Microsoft Foundry v2 protocol, routing, and compute selector:
   ```bash
   uv run python src/opsgrid/select_architecture.py
   ```

## Key Terms

- **Model Context Protocol (MCP):** Streamable HTTP standard for agent-to-tool and agent-to-knowledge calls (`tools/list`, `tools/call`, resources, prompts).
- **Agent2Agent (A2A):** Cross-boundary agent discovery via `/.well-known/agent.json` Agent Cards and asynchronous task delegation.
- **APIM AI Gateway:** Azure API Management configured as a federated MCP control plane for OAuth/Managed Identity offloading, tool allow/deny-lists, and rate limits.
- **Azure Container Apps (ACA):** Serverless container host offering scale-to-zero (`minReplicas: 0`), KEDA event triggers, VNet isolation, and multi-revision Canary rollouts.
