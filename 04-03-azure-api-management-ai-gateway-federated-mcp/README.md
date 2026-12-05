# Lesson 4.3: Enterprise MCP Federation & Governance with Azure API Management (AI Gateway)

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 4 / Domain 2 Part C)  
**Exam Objectives:**
- **AI-500T00 Module 6:** Connect Agents to External Tools and Data with MCP
- **D2.9:** Design and build MCP servers and clients (Azure API Management AI Gateway, tool dependency & semantic version governance)

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/apim-gateway-policy.yaml` | Declarative D2.9 governance specification covering the `BasicV2` AI Gateway architecture, federated Azure Functions MCP + Logic Apps ITSM backends, `v1` -> `v2` deprecation headers, `diagnostics-specialist` vs. `grid-protection-agent` policy matrix, `rate-limit-by-key` throttling, and 4 Exam AI-500 D2.9 gateway rules |
| `infra/apim-ai-gateway.bicep` | Production Bicep template deploying Azure API Management (`BasicV2`, `SystemAssigned` Managed Identity), secret Named Values for backend credential offloading, `federated-mcp` and `itsm-dispatch` APIs + operations, `loadTextContent` XML policies, and a dedicated agent subscription |
| `infra/apim-policies/mcp-federated-policy.xml` | Inbound JSON-RPC `method` and `params.name` inspection (`preserveContent: true`), fail-closed HTTP `403` destructive-tool deny-list for `diagnostics-specialist`, upstream gateway-key stripping, Function key Named Value injection, and outbound mediation headers |
| `infra/apim-policies/itsm-v2-policy.xml` | Route-level `grid-protection-agent` HTTP `403` role gate, `rate-limit-by-key` (`3` calls / `60s` -> HTTP `429` + `Retry-After`), Logic Apps SAS Named Value offloading, and `X-Tool-Version: v2` |
| `infra/apim-policies/itsm-v1-deprecated-policy.xml` | Deprecated `v1` ITSM route enforcing the same role and rate-limit controls while emitting `X-Tool-Version: v1`, `Deprecation: true`, `Sunset`, and `X-Successor-Version: /itsm/v2/dispatch` |
| `src/opsgrid/tools/apim_federated_client.py` | Gateway-only federated MCP client combining `assert_gateway_only_url` (blocking direct `azurewebsites.net` hosts and query strings), `save_checked_json` (blocking emails, phone numbers, GUIDs, secret markers, and live keys), keyless `DefaultAzureCredential` Microsoft Foundry v2 (`gpt-4.1`) orchestration, and 4-stage live verification |
| `artifacts/apim-gateway-audit.json` | Reference 21-line verification artifact (`BasicV2`, `apim-named-value` offload, `0` backend keys in client, `2` MCP tools, `4.18 bar`, `v1` deprecation + `/itsm/v2/dispatch` successor, dual `403` denials, `200` `INC-EAST-04-8842`, `429` burst with `Retry-After=1s`, `3` live `gpt-4.1` calls, `0` secret leaks, `0` GUIDs) |

---

## Prerequisites

- Both serverless backends from Lesson 4.2 deployed (Azure Functions MCP server and Azure Logic Apps Standard `create_itsm_dispatch_ticket` workflow).
- An Azure subscription with permissions to deploy Azure API Management (`BasicV2`).
- A Microsoft Foundry v2 project with a `gpt-4.1` deployment accessible via keyless Entra ID (`DefaultAzureCredential` with `Cognitive Services OpenAI User`).
- Azure CLI (`az`) and Python 3.12+ managed with `uv`.

---

## Step 1 — Deploy Azure API Management (BasicV2) & Policies with Bicep

Deploy `infra/apim-ai-gateway.bicep` (which compiles all three XML policies via `loadTextContent`) into your resource group, supplying the publisher email and backend secrets at deploy time as secure parameters:

```bash
az deployment group create \
  -g <your-resource-group> \
  --template-file infra/apim-ai-gateway.bicep \
  --parameters \
    location=eastus2 \
    apimName=<your-apim-name> \
    skuName=BasicV2 \
    publisherEmail=<your-ops-email> \
    funcMcpBackendKey=<your-function-key> \
    logicItsmSasSig=<your-logic-app-sas-signature>
```

Verify the live gateway, federated APIs, and secret Named Values without echoing sensitive identifiers:

```bash
az apim show -g <your-resource-group> -n <your-apim-name> \
  --query "{name:name, location:location, sku:sku.name, gatewayUrl:gatewayUrl, provisioningState:provisioningState}" -o json

az apim api list -g <your-resource-group> -n <your-apim-name> \
  --query "[].{name:name, path:path, subRequired:subscriptionRequired}" -o table

az apim nv list -g <your-resource-group> -n <your-apim-name> \
  --query "[].{name:name, secret:secret}" -o table
```

---

## Step 2 — Configure Gateway-Only Environment Variables

Store only your Foundry project endpoint and APIM gateway details in a local gitignored `.env` file (agents hold zero backend keys):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_MODEL="gpt-4.1"
APIM_GATEWAY_URL="https://<your-apim-name>.azure-api.net"
APIM_SUBSCRIPTION_KEY="<your-apim-subscription-key>"
```

---

## Step 3 — Run the Live Federated MCP & Governance Proof

Execute the end-to-end verification client:

```bash
uv run python src/opsgrid/tools/apim_federated_client.py
```

The client proves four stages strictly through the single APIM AI Gateway host and writes `artifacts/apim-gateway-audit.json`:
1. **Federated Discovery, Credential Offload & `v1 -> v2` Governance:** Discovers `2` MCP tools and reads `4.18 bar` over `POST /mcp` (`offload=apim-named-value`, `0` backend keys in client), and verifies `POST /itsm/v1/dispatch` returns `Deprecation: true` and `X-Successor-Version: /itsm/v2/dispatch`.
2. **Per-Agent Allow-List & Destructive-Tool Deny-List:** Verifies `diagnostics-specialist` receives APIM HTTP `403 Forbidden` on both `issue_grid_isolation_advisory` and `POST /itsm/v2/dispatch`, while `grid-protection-agent` succeeds with HTTP `200` (`INC-EAST-04-8842`).
3. **Edge Rate Limiting (`429`) & Live Foundry v2 `gpt-4.1` Federation:** Triggers real APIM HTTP `429 Too Many Requests` with `Retry-After` under the `3/60s` burst quota, then executes `3` live federated `gpt-4.1` calls (`2 /mcp + 1 /itsm/v2`) producing `ADV-EAST-04-3CF9B7` and `INC-EAST-04-8842` with zero direct backend hosts.
4. **Audit Artifact & Zero-Secret Hygiene:** Verifies `0` secret leaks and `0` GUIDs before saving `artifacts/apim-gateway-audit.json`.
