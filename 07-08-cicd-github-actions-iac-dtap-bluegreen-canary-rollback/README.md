# Lesson 7.8 — Production CI/CD & Release Engineering: GitHub Actions, Bicep IaC, DTAP, Blue/Green, Canary & Rollback

**Course:** Microsoft AI-500: Designing and Implementing Multi-Agent AI Solutions  
**Section 7 · Exam Domain 4:** Secure, Govern, and Deploy Multi-Agent Solutions (20–25% of Exam AI-500) — this lesson closes the domain  
**Exam Objectives Covered:** AI-500T00 Module 9 · `D4.8` choose a release methodology (DTAP, blue/green, canary) · `D4.9` design and implement multi-environment release strategies (rollback, release management, rollout) · `D4.11` specify CI/CD requirements for integration and release (infrastructure-as-code deployments and testing)

---

## What You Build in This Lesson

A keyless release pipeline for **Meridian OpsGrid**: one image is built once, promoted unchanged through dev, test and acceptance, waits at an approval gate, and then reaches prod as a canary that walks 5 → 25 → 100 percent of live traffic. Every step is gated on the candidate's own error rate and 95th percentile latency (plus the Lesson 7.7 evaluation gate), and any breach sends every request back to the stable revision automatically.

| File | Purpose |
|---|---|
| `architecture/release-strategy-spec.yaml` | The release strategy: DTAP, blue/green and canary compared by `what`, `fits`, `rollback`, `blast_radius` and `cost`; the `chosen` path (DTAP for every change, canary in prod, blue/green fallback, one artifact, prod approval); the CI gates (the Lesson 7.7 test pyramid order, Bicep build + what-if + deploy, OIDC); the canary steps (5/25/100 with bake seconds), `min_samples` and metric gates; the rollback triggers, action, safety net and 30-second target; the audit limits; four exam rules. |
| `.github/workflows/deploy-opsgrid.yml` | The pipeline. Runs on every push to `main` and by hand with a `chaos` input (`none` or `errors`) that injects a fault into the prod canary only. `id-token: write` for OIDC, a concurrency group so two releases never overlap. Jobs: Tier 1 unit → Tier 2 integration → Tier 3 regression → Tier 4 eval + red-team gate; IaC foundation (bicep build, what-if, deploy) in parallel after unit; build the image once with `az acr build` (tag `<sha7>-r<run>`); dev → test → acceptance; prod approval gate; prod. |
| `.github/workflows/opsgrid-stage.yml` | The reusable stage job every environment runs, with `environment: <stage>` so each stage logs in through its own federated credential: stable-revision lookup, Bicep parameters (revision suffix from run number and attempt), what-if, deploy, a smoke test (dev/test/acceptance) or the canary rollout (prod), a safety net that re-asserts stable at 100% on failure, and the canary report upload. |
| `infra/opsgrid-runtime/foundation.bicep` + `modules/registry.bicep` + `modules/container-env.bicep` | The shared foundation: Azure Container Registry (Basic, admin user disabled), a user-assigned identity with `AcrPull`, and a consumption-only Container Apps environment. |
| `infra/opsgrid-runtime/main.bicep` + `modules/container-app.bicep` | One template for all four stages. Prod runs in `Multiple` revision mode; when a stable revision exists, the new revision starts at 0% with the `canary` label while `stable` keeps 100%. The app pulls with its managed identity, has liveness and readiness probes on `/healthz`, and scales to zero. |
| `runtime/app.py` + its build file | A small front door for the agent runtime (`/healthz`, `/api/triage`) that names its revision in the `x-opsgrid-revision` header. Its `errors` fault mode (chaos drill only) adds 700 ms and fails 3 of 10 triage calls while health stays green. The build file is the image recipe `az acr build` uses. |
| `src/opsgrid/release/canary.py` | The canary controller: `bake` (20 requests per second through the split), `measure` (only the samples the candidate answered), `gate` (one readable reason per breach, including too few samples), `eval_gate`, `warm`, `rollback` (shift to 0, deactivate, verify on stable), `rollout`, `ensure-stable`, `smoke`, and the step summary and report. |
| `src/opsgrid/release/approval_gate.py` | The prod approval gate job: opens an approval issue for the run and waits until the repository owner comments `/approve` (or `/reject`), with a 60-minute timeout. |
| `src/opsgrid/release/release_probe.py` | The operator CLI: `--check-ready`, `drill` (dispatch the chaos run and follow it), `approve`, `watch` (live traffic split and canary steps), and a final verify that writes the single-screen audit with a leak scan. |
| `tests/integration/test_live_contracts.py` | The Lesson 7.7 live contracts plus the new `container_apps_canary` contract (prod in `Multiple` mode, traffic weights summing to 100, a `stable` label, liveness and readiness probes). It skips with its reason when prod is not deployed. |
| `artifacts/release-pipeline-d48-d49-d411-audit.json` | The 18-line audit from the recorded run (`RELEASE PIPELINE VERIFIED`). |

---

## Prerequisites

1. **Azure CLI** (with the Bicep CLI: `az bicep install`), the **GitHub CLI** (`gh auth login`), **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/).
2. **The Meridian OpsGrid repository from earlier lessons**, including the Lesson 7.7 test pyramid (`tests/`, `src/opsgrid/testing/`, `architecture/test-pyramid-strategy-spec.yaml`), pushed to a GitHub repository you own. Copy this kit's folders into the repository root so `.github/`, `architecture/`, `infra/`, `runtime/`, `src/opsgrid/release/`, `tests/` and `artifacts/` line up.
3. **Your resource group and resource names.** The workflows and `release_probe.py` use `rg-meridian-ai500`, and the integration job reads the MCP function key from `func-meridian-mcp-ai500`. Replace them with your own names.
4. **Resource providers** registered once on your subscription:
   ```bash
   az provider register -n Microsoft.App
   az provider register -n Microsoft.ContainerRegistry
   ```

## Keyless Identity: an Entra App with Federated Credentials (OIDC)

No client secret is created or stored. GitHub issues a short-lived OIDC token per job, and Entra ID trusts it through federated credentials.

1. Create the app registration and its service principal:
   ```bash
   az ad app create --display-name gh-<your-repo>-deploy
   APP_ID=$(az ad app list --display-name gh-<your-repo>-deploy --query "[0].appId" -o tsv)
   az ad sp create --id "$APP_ID"
   ```
2. Add one federated credential per GitHub environment, plus one for the `main` branch. Read the exact `subject` format GitHub uses for your repository first: newer repositories may issue subjects that carry immutable owner and repository IDs, and a mismatch fails `azure/login` with `AADSTS700213`.
   ```bash
   gh api repos/<your-owner>/<your-repo>/actions/oidc/customization/sub
   for env in dev test acceptance prod; do
     az ad app federated-credential create --id "$APP_ID" --parameters "{
       \"name\": \"gh-$env\",
       \"issuer\": \"https://token.actions.githubusercontent.com\",
       \"subject\": \"repo:<your-owner>/<your-repo>:environment:$env\",
       \"audiences\": [\"api://AzureADTokenExchange\"]}"
   done
   az ad app federated-credential create --id "$APP_ID" --parameters "{
     \"name\": \"gh-main\",
     \"issuer\": \"https://token.actions.githubusercontent.com\",
     \"subject\": \"repo:<your-owner>/<your-repo>:ref:refs/heads/main\",
     \"audiences\": [\"api://AzureADTokenExchange\"]}"
   ```
3. Give the service principal only the roles the pipeline needs, scoped as tightly as possible: `Contributor` on your resource group; `Role Based Access Control Administrator` on the resource group with a condition that only allows assigning `AcrPull`; `Foundry User` and `Cognitive Services OpenAI User` on your Foundry resource; `Search Service Contributor` on your AI Search service; and the Cosmos DB `Built-in Data Reader` data-plane role on your Cosmos DB account.
   ```bash
   az role assignment create --assignee "$APP_ID" --role Contributor \
     --scope /subscriptions/<your-subscription-id>/resourceGroups/<your-resource-group>
   ```

## GitHub Environments, Secrets and Variables

1. **Environments:** create `dev`, `test`, `acceptance` and `prod`, and restrict `test`, `acceptance` and `prod` to the `main` branch:
   ```bash
   for env in dev test acceptance prod; do
     gh api -X PUT repos/<your-owner>/<your-repo>/environments/$env
   done
   ```
2. **Secrets** (identifiers only, never a client secret):
   ```bash
   gh secret set AZURE_CLIENT_ID --body "<your-app-client-id>"
   gh secret set AZURE_TENANT_ID --body "<your-tenant-id>"
   gh secret set AZURE_SUBSCRIPTION_ID --body "<your-subscription-id>"
   ```
3. **Variables** (non-secret endpoints used by the test tiers): `AZURE_AI_PROJECT_ENDPOINT`, `FOUNDRY_FLAGSHIP_MODEL`, `FOUNDRY_FAST_MODEL`, `COSMOS_ENDPOINT`, `COSMOS_DATABASE`, `COSMOS_CONTAINER`, `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_INDEX`, `MCP_FUNCTIONS_URL`, `MCP_LOGICAPP_DISPATCH_URL` (without its query string or signature):
   ```bash
   gh variable set AZURE_AI_PROJECT_ENDPOINT --body "https://<your-foundry-account>.services.ai.azure.com/api/projects/<your-project>"
   ```
   The MCP function key is never stored: the integration job reads it at run time with `az functionapp keys list` and masks it.
4. **Prod approval.** GitHub's native *required reviewers* and *wait timer* protection rules are not available for private repositories on some GitHub plans. That is why this pipeline enforces the prod approval with a real gate job (`approval_gate.py`) that prod depends on. If your plan supports required reviewers, you can add them to the `prod` environment as well.

## Run It

1. **Readiness probe** (tools, Bicep build, a live foundation what-if, OIDC subjects, environments, secret names, the prod traffic split and the last run):
   ```bash
   uv run python src/opsgrid/release/release_probe.py --check-ready
   ```
2. **A normal release:** push to `main`. The first run bootstraps prod; later runs go through the canary.
3. **The chaos drill** (fault in the prod canary only), then approve and watch prod:
   ```bash
   uv run python src/opsgrid/release/release_probe.py drill
   uv run python src/opsgrid/release/release_probe.py approve
   uv run python src/opsgrid/release/release_probe.py watch
   ```
4. **Verify and write the audit** (`artifacts/release-pipeline-d48-d49-d411-audit.json`):
   ```bash
   uv run python src/opsgrid/release/release_probe.py
   ```

## Cost and Cleanup

The Container Apps scale to zero and the environment is consumption-only, so an idle stage costs nothing; the registry (Basic) bills while it exists, and each pipeline run spends a few thousand evaluation tokens in the test tiers. When you are done, delete the four Container Apps, the registry and the pull identity, then the Container Apps environment. Re-running the workflow rebuilds everything from Bicep.

## Exam AI-500 Takeaways (D4.8 · D4.9 · D4.11)

- **D4.8:** use DTAP for every change, a canary for live agent risk, and blue/green when everything must switch at once.
- **D4.9:** rollback is automatic, metric-triggered and faster than the rollout; start every new agent release at a small slice (5%).
- **D4.11:** CI runs a Bicep what-if plus the unit, integration, regression and evaluation gates before anything deploys.
- **D4.11:** deploy keyless with OIDC federation, build one artifact once, and gate prod on an approval.
