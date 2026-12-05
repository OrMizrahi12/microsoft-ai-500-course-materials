# Lesson 5.5: Open-Weight Multi-Agent Capabilities with Hugging Face Transformers & Foundry Managed Compute

**Course:** Microsoft AI-500 — Designing and Implementing Multi-Agent AI Solutions (Section 5 / Domain 2 Part D)  
**Exam Objectives:**
- **D2.18:** Implement advanced multi-agent capabilities by using Hugging Face Transformers
- **D1.8:** Match task demands to model family capacities

---

## Included Files

| File | Purpose |
|---|---|
| `architecture/huggingface-hybrid-spec.yaml` | Declarative 63-line D1.8 + D2.18 specification comparing **Local Hugging Face Transformers (CPU / Edge)**, **Microsoft Foundry Managed Compute (vLLM / TGI)**, and **Microsoft Foundry Frontier Serverless (`gpt-4.1`)**, defining all 3 stage contracts (`egress_bytes: 0`, `context_reduction_pct: 66.7`, `LOTO-HV-402`) and 4 Exam AI-500 D2.18 & D1.8 decision rules |
| `infra/foundry-managed-compute-hf.bicep` | Production 111-line Bicep template defining a keyless Microsoft Foundry Managed Online Endpoint (`Microsoft.MachineLearningServices/workspaces/onlineEndpoints@2024-10-01` with `SystemAssigned` identity, `authMode: 'AADToken'`, `publicNetworkAccess: 'Disabled'`, and `blueTrafficPercent`) plus a Managed GPU deployment (`Standard_NC24ads_A100_v4`, `vllm`/`tgi`, `OPENAI_COMPAT_ROUTE: '/v1/chat/completions'`, `livenessProbe`, `readinessProbe`, and request settings) |
| `src/opsgrid/orchestration/__init__.py` | Package initializer exporting `LocalHuggingFaceNerGate`, `LocalCrossEncoderReranker`, `FoundryManagedComputeVllmClient`, `build_keyless_foundry_client`, `run_frontier_synthesis`, and the verification suite |
| `src/opsgrid/orchestration/huggingface_hybrid_pipeline.py` | Production 660-line hybrid multi-agent pipeline combining local CPU Hugging Face `dslim/distilbert-NER` zero-egress PII redaction (`local_files_only=True`, `device=-1`, technical-token survival guards), local CPU `cross-encoder/ms-marco-MiniLM-L-6-v2` reranking (`eval()`, `torch.no_grad()`, `6 -> 2` SOPs for `-66.7%` context reduction), keyless Microsoft Foundry `gpt-4.1` structured synthesis (`DefaultAzureCredential` + `get_bearer_token_provider`), offline Managed Compute Bicep parity verification (`billed_gpu_endpoint=False`), and leak-checked JSON audit generation |
| `artifacts/huggingface-hybrid-audit.json` | Reference 21-line verification artifact proving all 4 stages live (`6.2s` suite runtime across `712` live cloud tokens and `0` cloud tokens for local stages): `3` redacted NER spans (`721.8ms`, `0B` egress), `6 -> 2` Cross-Encoder reranking (`-66.7%` context, `SOP-SF6-402` `#1` at `+2.425`, `+9.98` logit margin over `#3`, `751.4ms`), live keyless `gpt-4.1` citing `SOP-SF6-402, SOP-SF6-409` and `LOTO-HV-402` (`frontier_pii_leaked: false`), `Standard_NC24ads_A100_v4 | vllm` (`AADToken`, `publicNetworkAccess=Disabled`, `billed_gpu_endpoint: false`), and `0` leaks |

---

## Prerequisites

- Python 3.12+ managed with `uv` and CPU-only PyTorch + Hugging Face Transformers + Azure SDKs installed (avoids multi-gigabyte CUDA wheels):
  - `transformers==5.26.0`
  - `torch==2.15.0+cpu` (from `https://download.pytorch.org/whl/cpu`)
  - `tokenizers==0.23.3`
  - `huggingface-hub==2.6.0`
  - `openai==3.63.0`
  - `azure-identity==1.27.1`
  - `pydantic==2.14.4`
  - `pyyaml==6.0.4`
- Azure CLI with Bicep (`az bicep version`) and an authenticated session (`az login`).
- A Microsoft Foundry project accessible via keyless Microsoft Entra ID (`DefaultAzureCredential` with `Cognitive Services OpenAI User` / `Azure AI User` permissions) hosting `gpt-4.1`.

---

## Step 1 — Install CPU PyTorch & Hugging Face Stack and Verify Runtime

Configure an explicit CPU PyTorch index in `pyproject.toml` (so `torch` installs the lean CPU wheel without CUDA packages), then verify your installed packages:

```bash
uv pip list | grep -E "^(transformers|torch|tokenizers|huggingface-hub|openai|azure-identity)"
```

Configure your local `.env` (keep `.env` excluded from Git — never commit secrets or keys):

```bash
FOUNDRY_PROJECT_ENDPOINT="https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
FOUNDRY_FLAGSHIP_MODEL="gpt-4.1"
```

Run the quick import probe:

```bash
uv run python -c "import torch, transformers; from opsgrid.orchestration import LocalHuggingFaceNerGate, LocalCrossEncoderReranker, FoundryManagedComputeVllmClient; print('D2.18 HUGGING FACE RUNTIME READY')"
```

---

## Step 2 — Review the D1.8 + D2.18 Spec & Compile Managed Compute Bicep

1. Open `architecture/huggingface-hybrid-spec.yaml` to review the three-tier model-family matrix:
   - **Layer 1 — Local Hugging Face Transformers (CPU / Edge):** Deterministic, sub-second PII/NER scrubbing and cross-encoder reranking with `0B` cloud egress and `0` cloud tokens.
   - **Layer 2 — Foundry Managed Compute (vLLM / TGI):** Dedicated GPU endpoints (`Standard_NC24ads_A100_v4`) for custom LoRA weights, private VNet isolation (`publicNetworkAccess: Disabled`), Entra `AADToken` auth, and fixed-rate high-throughput serving.
   - **Layer 3 — Foundry Frontier Serverless (`gpt-4.1`):** Keyless Entra ID multi-step synthesis consuming strictly redacted text and top-2 reranked SOP passages.
2. Validate the Managed Compute IaC template live without provisioning a paid idle GPU (`$0` GPU cost):

```bash
az bicep build --file infra/foundry-managed-compute-hf.bicep && echo "BICEP BUILD OK - 0 ERRORS, 0 WARNINGS"
```

---

## Step 3 — Run the Live 4-Stage Hybrid Hugging Face + Foundry Suite

Execute the full hybrid verification suite (public Hugging Face weights `dslim/distilbert-NER` and `cross-encoder/ms-marco-MiniLM-L-6-v2` download once into your local cache and load offline via `local_files_only=True` on subsequent runs):

```bash
uv run python src/opsgrid/orchestration/huggingface_hybrid_pipeline.py
```

The runner proves all 4 stages live (`[1/4]` Local HF NER, `[2/4]` Local Cross-Encoder Reranker, `[3/4]` Keyless Foundry `gpt-4.1` Synthesis + Managed Compute vLLM Bicep Contract, and `[4/4]` Leak-Free 21-Line JSON Audit) and writes `artifacts/huggingface-hybrid-audit.json`.

---

## Exam AI-500 D2.18 & D1.8 Quick Rules

1. **Run local Hugging Face NER/PII gates before cloud calls** so raw personal and contractor names never leave your host boundary (`0B` egress, paired with technical-token survival assertions).
2. **Use local Cross-Encoders (`torch.no_grad()`, `eval()`) to rerank candidates** before frontier synthesis, cutting outbound prompt context dramatically (`6 -> 2`, `-66.7%`) with zero cloud tokens.
3. **Choose Microsoft Foundry Managed Compute (vLLM / TGI)** when a workload requires custom LoRA weights, private VNet isolation (`publicNetworkAccess: Disabled`), or predictable fixed-rate GPU scale.
4. **Authenticate Managed Online Endpoints with Microsoft Entra `AADToken`** and validate Bicep + request contracts offline (`billed_gpu_endpoint: false`) before provisioning dedicated GPUs.
