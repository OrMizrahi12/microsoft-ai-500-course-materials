# Meridian OpsGrid AI - Copilot Coding Guardrails

## Authentication and Secrets (Zero Trust)
- Always use keyless DefaultAzureCredential from azure.identity.
- Never hardcode API keys, subscription IDs, tenant IDs, or secrets.
- Load non-secret endpoints and model names from .env via python-dotenv.

## Microsoft Foundry and Multi-Agent Architecture
- Use AIProjectClient (azure-ai-projects v2) and get_openai_client() with responses.create.
- Match task demands to model tiers: gpt-4.1-mini for fast triage, gpt-4.1 for orchestration, gpt-5.4-mini for reasoning.
- Validate tool inputs and structured agent outputs with strict Pydantic v2 models.

## Observability and Reliability
- Propagate W3C trace context (traceparent) and emit OpenTelemetry spans per agent and tool call.
- Enforce bounded retry loops, explicit token budgets, and deterministic exit conditions.
