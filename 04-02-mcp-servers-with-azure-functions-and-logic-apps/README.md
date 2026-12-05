# Lesson 4.2: Serverless Enterprise MCP Servers: Python, Azure Functions & Azure Logic Apps

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 4 / Domain 2 Part C)  
**Exam Objectives:**
- **AI-500T00 Module 6:** Connect Agents to External Tools and Data with MCP
- **D2.9:** Design and build MCP servers and clients (Azure Functions, Azure Logic Apps)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/serverless-mcp-spec.yaml` | Declarative D2.9 specification covering MCP `2025-03-26` Streamable HTTP primitives (Tools, URI Resources, Prompts), Azure Functions Flex Consumption (`FC1`) vs. Azure Logic Apps Standard (`WS1`) selection criteria, HTTPS-only & fail-closed `401` security boundaries, and 4 Exam AI-500 D2.9 rules |
| `infra/mcp-functions.bicep` | Production Bicep template provisioning keyless storage (`allowSharedKeyAccess: false`, `TLS1_2`, `supportsHttpsTrafficOnly: true`), Flex Consumption Linux plan (`FC1`), Python `3.12` Function App (`httpsOnly: true`, `SystemAssigned` Managed Identity), and `Storage Blob Data Owner` RBAC |
| `infra/mcp-logicapps.bicep` | Production Bicep template provisioning storage (`TLS1_2`), Workflow Standard plan (`WS1`), and Logic Apps Standard (`functionapp,workflowapp`, `SystemAssigned` Managed Identity, `httpsOnly: true`, `Microsoft.Azure.Functions.ExtensionBundle.Workflows`) |
| `services/mcp_functions/function_app.py` | Python 3.12 Streamable HTTP MCP `2025-03-26` JSON-RPC 2.0 server (`AuthLevel.FUNCTION`) exposing 2 Tools (`get_substation_breaker_state`, `issue_grid_isolation_advisory`), 1 URI Resource (`opsgrid://substation/EAST-04/topology`), and 1 Prompt (`breaker_fault_triage_prompt`), alongside `host.json` and `requirements.txt` |
| `services/mcp_logicapps/create_itsm_dispatch_ticket/workflow.json` | Stateless Request-Response Azure Logic Apps Standard workflow with typed HTTP Request schema bridging Meridian OpsGrid into the `ServiceNow-Enterprise-ITSM` connector pattern (`INC-EAST-04-8842`, `crew_notified: true`, `status: DISPATCHED`), alongside `host.json` and `connections.json` |
| `src/opsgrid/tools/serverless_mcp_client.py` | Keyless (`DefaultAzureCredential`) Microsoft Foundry v2 (`gpt-4.1`) client combining `strip_query_params`, `save_checked_json` (blocking emails, phones, GUIDs, query-string function keys, and SAS signatures), `ServerlessMcpClient` (`x-functions-key` header + `probe_unauthenticated`), unified `strict: True` tool schema merging, multi-backend orchestration, and dual HTTP `401` verification |
| `artifacts/serverless-mcp-audit.json` | Reference 21-line verification artifact (`50,263 ms` live execution across two Azure regions, `2` tools + `1` resource + `1` prompt, `ADV-EAST-04-87A4FB` + `INC-EAST-04-8842`, `3` live `gpt-4.1` tool calls, dual `401` unauthenticated probes, `0` secret leaks, `0` GUIDs) |

---

## Prerequisites

- An Azure subscription with permissions to deploy Bicep resources and assign RBAC (`Storage Blob Data Owner`).
- A Microsoft Foundry v2 project with a `gpt-4.1` deployment accessible via keyless Entra ID (`DefaultAzureCredential` with `Cognitive Services OpenAI User`).
- Azure CLI (`az`), Azure Functions Core Tools (`func`), and Python 3.12+ managed with `uv`.

---

## Step 1 — Deploy Both Serverless Backends with Bicep

Deploy the Azure Functions Flex Consumption (`FC1`) MCP host and Azure Logic Apps Standard (`WS1`) workflow host into your resource group:

```bash
az deployment group create \
  -g <your-resource-group> \
  --template-file infra/mcp-functions.bicep \
  --parameters location=eastus2 functionAppName=<your-func-app> storageAccountName=<your-func-storage>

az deployment group create \
  -g <your-resource-group> \
  --template-file infra/mcp-logicapps.bicep \
  --parameters location=westus2 logicAppName=<your-logic-app> storageAccountName=<your-logic-storage>
```

Confirm both apps are running with HTTPS-only transport enforced:

```bash
az functionapp show -g <your-resource-group> -n <your-func-app> \
  --query "{name:name, location:location, state:properties.state, httpsOnly:properties.httpsOnly}" -o json

az logicapp show -g <your-resource-group> -n <your-logic-app> \
  --query "{name:name, location:location, state:state, httpsOnly:httpsOnly}" -o json
```

---

## Step 2 — Publish the MCP Server & Logic Apps Workflow

1. Deploy `services/mcp_functions/` to your Python 3.12 Azure Functions Flex Consumption app (for example with `func azure functionapp publish <your-func-app> --python`).
2. Deploy `services/mcp_logicapps/` to your Azure Logic Apps Standard app so `create_itsm_dispatch_ticket` exposes its authenticated HTTP trigger callback URL.

---

## Step 3 — Run the Live Multi-Backend Foundry v2 Client

Store your endpoint URLs and function key in a local `.env` file excluded from Git (never commit keys, query-string tokens, or SAS signatures):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_MODEL="gpt-4.1"
FUNCTIONS_MCP_URL="https://<your-func-app>.azurewebsites.net/api/mcp"
FUNCTIONS_MCP_KEY="<your-function-key>"
LOGIC_APP_CALLBACK_URL="https://<your-logic-app>.azurewebsites.net:443/api/create_itsm_dispatch_ticket/triggers/When_a_HTTP_request_is_received/invoke?..."
```

Execute the end-to-end verification suite:

```bash
uv run python src/opsgrid/tools/serverless_mcp_client.py
```

The client proves four stages and writes `artifacts/serverless-mcp-audit.json`:
1. **Azure Functions MCP (`2025-03-26`):** Verifies `initialize`, `tools/list`, `resources/read` (`opsgrid://substation/EAST-04/topology`), `tools/call` (`get_substation_breaker_state` -> `4.18 bar`), and `prompts/get` (`breaker_fault_triage_prompt`).
2. **Azure Logic Apps Standard (`WS1`):** Invokes the Stateless `create_itsm_dispatch_ticket` workflow returning `INC-EAST-04-8842` (`crew_notified: true`, `status: DISPATCHED`).
3. **Foundry v2 `gpt-4.1` Orchestration & Dual `401` Auth Gate:** Executes 3 live calls across both serverless backends (`ADV-EAST-04-87A4FB` + `INC-EAST-04-8842`) and confirms unauthenticated probes return HTTP `401` on both endpoints.
4. **Secret Hygiene & Audit Artifact:** Strips all query parameters before logging and validates `0` secret leaks and `0` GUIDs before saving `artifacts/serverless-mcp-audit.json`.
