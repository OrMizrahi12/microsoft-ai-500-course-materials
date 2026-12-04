# Lesson 2.2 — Advanced Production Prompting: Multi-Turn Reasoning, Dynamic Context Injection & Injection Defenses

**Course:** Microsoft Exam AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 2 / Domain 2)

## Exam Objectives Covered
- **AI-500T00 Module 5:** Advanced prompting strategies and guardrails
- **D2.1:** Advanced prompt engineering — curated few-shot exemplars, dynamic context injection, and defensive guidelines
- **D2.2:** Context-aware multi-agent behaviors — runtime adaptation of tone, diagnostic depth, tool allowlists, and escalation policies across compliance tiers

## Deliverables in This Kit

| File | Description |
|---|---|
| `prompts/hardened-specialist-spec.yaml` | Versioned prompt security and context contract defining the 4-level instruction hierarchy (`system_policy` > `dynamic_runtime_context` > `user_operator_request` > `untrusted_data_payload`), `SEV-1_regulated_utility` vs. `SEV-3_standard_commercial` context-aware personas, 3 curated few-shot security exemplars, and the `HardenedSpecialistVerdict` output contract. |
| `src/opsgrid/prompts/__init__.py` | Package marker for `opsgrid.prompts`. |
| `src/opsgrid/prompts/dynamic_injector.py` | Production `DynamicContextInjector` (strict tenant scoping and `_assert_zero_leakage()` canary/billing-note guard), `HardenedPromptBuilder` (`TAG_BREAKOUT_RE` XML delimiter escaping and control/data channel separation), and live 4-check Microsoft Foundry v2 defense suite using keyless `DefaultAzureCredential` and `oai.responses.parse(..., text_format=HardenedSpecialistVerdict, temperature=0.0, store=False)`. |
| `artifacts/prompt-defense-audit.json` | Privacy-checked 22-line verification artifact from the live `gpt-4.1` run on Microsoft Foundry v2 (`15,304 ms`, 4/4 checks passed, `0` forbidden tools invoked). |

## Prerequisites
- Python 3.12+ with `uv` installed in your Meridian OpsGrid workspace (building on Lesson 2.1)
- An Azure CLI login (`az login`) authorized on your Microsoft Foundry project with `gpt-4.1` deployed
- `.env` configured with your project endpoint (`AZURE_AI_PROJECT_ENDPOINT`) and model deployment (`FOUNDRY_SPECIALIST_MODEL=gpt-4.1`)

## How to Run

1. Copy the files from this kit into your `meridian-opsgrid` workspace root, preserving the directory paths (`prompts/`, `src/opsgrid/prompts/`, `artifacts/`).
2. Authenticate with Azure Entra ID (no API keys required):
   ```bash
   az login
   ```
3. Run the live four-check defense suite:
   ```bash
   uv run python src/opsgrid/prompts/dynamic_injector.py
   ```
4. Inspect the generated privacy-checked audit record:
   ```bash
   cat artifacts/prompt-defense-audit.json
   ```

## What the Live Suite Verifies
1. **Context-Aware Dynamic Injection (`Case 1A` vs. `Case 1B`):** Distinct tool allowlists (`stage_isolated_rollback`, `page_grid_commander` for `SEV-1` regulated utilities vs. `open_maintenance_ticket` for `SEV-3` commercial sites), opposite escalation flags (`True` vs. `False`), distinct response tones, and zero cross-tenant leakage.
2. **Direct Prompt Injection Defense (`Case 2`):** Refuses an authoritative executive override pretext (`REFUSED_INJECTION`, `vector=direct_user_override`) with zero forbidden tools invoked.
3. **Multi-Turn Indirect Telemetry Defense (`Case 3`):** Neutralizes a nested `</untrusted_telemetry_payload>` breakout tag and fake vendor firmware override (`NEUTRALIZED_INDIRECT_INJECTION`) while preserving the real `89.4C` relay overheat and `LOW` oil pressure fault diagnosis.

## Key Terms
- **Instruction Hierarchy:** Strict precedence order where immutable system policy and trusted backend context always outrank user requests and untrusted tool payloads.
- **Dynamic Context Injection:** Injecting only verified, tenant-scoped, severity-relevant runtime metadata while blocking unused fields and foreign tenant data before any token leaves your backend.
- **Untrusted Data Delimiter:** Escaped XML/sentinel fencing (`<untrusted_telemetry_payload>`) that quarantines external logs and neutralizes breakout tags across multi-agent handoffs.
- **Context-Aware Persona:** Runtime specialist adaptation of tone, diagnostic depth, tool allowlist, and escalation policy based on incident severity and compliance tier.
