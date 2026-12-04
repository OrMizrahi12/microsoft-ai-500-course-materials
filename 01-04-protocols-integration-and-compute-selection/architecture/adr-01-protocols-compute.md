# ADR-01: Communication Protocols, Integration Routing & Compute

- **Project:** Meridian OpsGrid AI (East US 2)
- **Status:** Accepted
- **Exam AI-500 Coverage:** D1.5 (Protocols), D1.9 (Integration), D1.12 (Compute)

## 1. Communication Protocols (D1.5)

Every hop selects a protocol by trust boundary, statefulness, and latency:

- **Responses API (`/openai/v1/responses`):** Stateful client-to-agent and
  Foundry Agent Service v2 runtime loop (structured JSON, conversations).
- **Model Context Protocol (MCP - Streamable HTTP):** Standardized
  agent-to-tool and agent-to-knowledge transport (`tools/list`, `tools/call`,
  resources, prompts) decoupled from backend tool code.
- **Agent2Agent (A2A):** Cross-boundary agent discovery via
  `/.well-known/agent.json` Agent Cards and async task delegation across
  organization or partner vendor trust boundaries.
- **Azure Service Bus (Queues + DLQ):** Decoupled durable async messaging
  with dead-letter queues and KEDA scale triggers for long-running workflows.

## 2. Integration Routing Plane (D1.9)

| Hop | Integration Component | Key Control |
|---|---|---|
| Agent -> Tool | APIM AI Gateway (Federated MCP) | Tool allow/deny-lists, OAuth/MI offload, rate limits |
| Agent -> Knowledge | Dynamic Knowledge Router | Foundry IQ + Cosmos DB + MCP knowledge with ACL trim |
| Agent -> Partner | A2A Federation + Entra Boundary | Agent Card discovery, zero internal MCP exposure |
| Agent -> Async Job | Service Bus Queue + KEDA | Durable retries, DLQ isolation, zero HTTP timeouts |

## 3. Azure Compute Selection Matrix (D1.12)

| Workload Profile | Chosen Compute | Why It Wins |
|---|---|---|
| Standard stateful agents (`triage`, `diagnostics`) | **Foundry Hosted Agents** | Managed agent runtime, lowest ops overhead |
| Coordinator & A2A gateway microservices | **Azure Container Apps (ACA)** | Scale-to-zero (`minReplicas: 0`), KEDA, Canary/Blue-Green |
| Bursty internal MCP tool servers | **Azure Functions (Flex Consumption)** | Serverless MCP triggers, pay-per-use, rapid scale |
| Custom GPU / strict CNI & service mesh | **Azure Kubernetes Service (AKS)** | Full cluster/GPU control; reserved for specialized ops |

## 4. Consequences & Guardrails

1. Zero static API keys: every compute host uses System-Assigned Managed
   Identity or Microsoft Entra Agent ID.
2. Internal services default to private ingress and TLS 1.2+ only.
3. Prefer Foundry Hosted, ACA, or Functions before taking on AKS cluster ops.
