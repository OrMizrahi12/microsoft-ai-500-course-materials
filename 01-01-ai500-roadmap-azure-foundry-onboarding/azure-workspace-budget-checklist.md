# Azure Workspace, Budget Guardrail & Microsoft Foundry Setup Checklist

Follow this checklist in the Azure Portal (`https://portal.azure.com`) and Microsoft Foundry (`https://ai.azure.com`) to reproduce the exact clean environment built in Lesson 1.1.

## 1. Create an Isolated Resource Group

- [ ] Open **Resource groups** -> click **+ Create**.
- [ ] **Resource group name:** `rg-meridian-ai500`
- [ ] **Region:** `(US) East US 2` (`eastus2`) — co-locates all four model families, Foundry Agent Service capabilities, and observability telemetry in one region to prevent cross-region latency.
- [ ] Click **Review + create** -> confirm **Validation passed** -> click **Create**.
- [ ] Click **Refresh** and verify `rg-meridian-ai500` appears in `East US 2`.

## 2. Configure the Monthly Cost Management Budget Guardrail

- [ ] Open `rg-meridian-ai500` -> left menu **Cost Management** -> **Budgets** -> click **+ Add**.
- [ ] Verify **Scope** is tightly bound to `rg-meridian-ai500`.
- [ ] **Name:** `meridian-ai500-budget`
- [ ] **Reset period:** `Monthly`
- [ ] **Amount:** `$75` (`$75.00`)
- [ ] Click **Next** to open **Set alerts** and configure three staggered thresholds:
  - [ ] **Actual cost** at `50%` (`$37.50`)
  - [ ] **Actual cost** at `80%` (`$60.00`)
  - [ ] **Forecasted cost** at `100%` (`$75.00`)
- [ ] Enter your alert recipient email address (for example, your team's cloud-ops alert mailbox).
- [ ] Click **Create** and confirm `meridian-ai500-budget` appears live in the Budgets table.

## 3. Provision Microsoft Foundry & Default Project

- [ ] From Azure Portal Home, open **Foundry** -> click **+ Create**.
- [ ] **Resource group:** `rg-meridian-ai500`
- [ ] **Name:** `aif-meridian-ai500`
- [ ] **Region:** `(US) East US 2`
- [ ] **Agent evaluation and tracing (Application Insights):** Keep the auto-prepared new Application Insights instance (`appi-aif-meridian-ai500-...`) so distributed OpenTelemetry tracing is ready out of the box.
- [ ] **Default project name:** `meridian-opsgrid-proj`
- [ ] Inspect the **Identity + authentication** tab to verify System-assigned Managed Identity and Microsoft Entra ID Zero Trust authentication posture.
- [ ] Click **Review + create** -> confirm **Validation passed** -> click **Create**.
- [ ] Wait for **Your deployment is complete** (typically ~1.5 minutes) and open `meridian-opsgrid-proj` in Microsoft Foundry.

## 4. Deploy & Verify All 4 Models (`Global Standard`)

Inside `meridian-opsgrid-proj` -> **Catalog** -> **Models**:

- [ ] Deploy `gpt-4.1` (`Deploy` -> `Default settings`)
- [ ] Deploy `gpt-4.1-mini` (`Deploy` -> `Default settings`)
- [ ] Deploy `gpt-5.4-mini` (`Deploy` -> `Default settings`)
- [ ] Deploy `text-embedding-3-large` (`Deploy` -> `Default settings`)
- [ ] Open **Models** on the left rail and confirm **1–4 of 4** deployments show green **Succeeded** badges.
- [ ] Open `gpt-4.1` -> **Open in playground** and run the Meridian OpsGrid smoke-test prompt from `README.md`.

## 5. Security Note on Microsoft Entra ID Least-Privilege RBAC

If you see an orange notice in the Playground stating that you need the **Foundry User** role to save agents, that is Microsoft Entra ID least-privilege RBAC protecting agent creation by default—you can still run live model inference immediately, and you will configure explicit RBAC role assignments when building production agents.

## 6. Clean Teardown (When You Finish All Labs)

Because every lab resource lives inside one isolated Resource Group, deleting `rg-meridian-ai500` removes the Foundry resource, project, model deployments, Application Insights, Log Analytics workspace, and budget together with zero orphaned cloud spend.
