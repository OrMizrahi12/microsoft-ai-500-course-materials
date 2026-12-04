# Lesson 1.5 — Multi-Tier State Persistence, Tenant Isolation & Zero Trust Multi-Agent Architecture

This kit contains the architecture decision record, machine-readable threat model, and automated Pydantic v2 + Microsoft Foundry v2 auditor built in Lesson 1.5 for **Microsoft Exam AI-500: Designing and Implementing Multi-Agent AI Solutions**.

## Exam Objectives Covered
- **D1.7** Design short-term and long-term memory architectures, including context sharing
- **D1.10** Specify components for Zero Trust multi-agent solutions, including per-agent identity scoping, lateral movement prevention, and compliance control mapping for regulated deployments
- **D1.11** Specify multi-tier state persistence components that address session state, shared team state, and long-term semantic memory with lifecycle and tenant-isolation policies

## Included Files
- `architecture/adr-02-memory-zerotrust.md` — Accepted Architecture Decision Record defining the three-tier memory model (Session State, Shared Team State, Long-Term Semantic Memory), the Microsoft Entra Agent ID Zero Trust security plane, and the regulated compliance mapping table (`SOC 2`, `HIPAA`, `GDPR`, `EU AI Act`).
- `architecture/threat-model-matrix.yaml` — Versioned policy matrix encoding all 3 memory tiers (`24h`, `168h`, `2160h` TTLs, hierarchical partition keys, `_etag` optimistic concurrency, Sharded DiskANN `vector_index_shard_key: ["/tenantId"]`, CMK encryption, `disable_local_auth: true`, `24h` GDPR erasure SLA), 5 unique per-agent Entra Agent IDs with scoped `api://` token audiences and tool ACLs, 4 regulated compliance controls, and 3 executable lateral-movement attack scenarios (`ATK-01`, `ATK-02`, `ATK-03`).
- `src/opsgrid/audit_zerotrust_memory.py` — Automated Pydantic v2 policy engine, deterministic lateral-movement probe runner, and keyless Microsoft Foundry v2 (`DefaultAzureCredential` + `AIProjectClient` + `responses.parse`) compliance verifier.

## Prerequisites
1. Complete Lessons 1.3 and 1.4 in your `meridian-opsgrid` workspace (`architecture/agent-contracts.yaml` and `src/opsgrid/validate_contracts.py` must be present).
2. Sign in with Azure CLI (`az login`) using an identity with access to your Microsoft Foundry project.
3. Configure `.env` in your workspace root with:
   ```dotenv
   AZURE_AI_PROJECT_ENDPOINT=https://<your-foundry-resource>.services.ai.azure.com/api/projects/<your-project>
   FOUNDRY_FLAGSHIP_MODEL=gpt-4.1
   ```

## Running the Auditor
Copy the kit files into your `meridian-opsgrid` workspace (preserving the `architecture/` and `src/opsgrid/` paths) and run:

```bash
uv run python src/opsgrid/audit_zerotrust_memory.py
```

The script validates all three memory tiers and five unique Entra Agent IDs deterministically, executes all three lateral-movement probes (`ATK-01`, `ATK-02`, `ATK-03`), and invokes `gpt-4.1` on Microsoft Foundry v2 via keyless Entra ID authentication to verify all four regulated compliance mappings (`SOC 2`, `HIPAA`, `GDPR`, `EU AI Act`).
