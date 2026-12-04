# Lesson 1.2: Production Multi-Agent SDLC Starter Kit

Reproducible, Zero-Trust starter files for **Meridian OpsGrid AI** covering **Microsoft Exam AI-500 Objective D1.15** (developer tools, CLI, deterministic Python dependency management, VS Code extensions, Dev Containers, and repository AI instructions).

## Included Files

- `pyproject.toml` & `.python-version` — Python 3.12 project definition with pinned Foundry v2, Entra ID, OpenAI, Pydantic v2, and `python-dotenv` dependencies managed via `uv`.
- `.devcontainer/devcontainer.json` — Versioned Dev Container specification (`mcr.microsoft.com/devcontainers/python:3.12-bookworm`) with Azure CLI and `uv` features, pinned VS Code extensions, and `postCreateCommand: "uv sync --frozen"`.
- `.github/copilot-instructions.md` — Repository-level coding guardrails enforcing keyless `DefaultAzureCredential`, `AIProjectClient` v2, `responses.create`, Pydantic v2 validation, and OpenTelemetry observability.
- `AGENTS.md` — Team repository conventions covering `uv` workflow discipline, project layout, and pre-commit verification.
- `.env.example` & `.gitignore` — Non-secret Microsoft Foundry endpoint and model portfolio template, with `.env` and `.env.local` excluded from Git.
- `src/opsgrid/verify_foundry.py` — Live keyless Microsoft Foundry Responses API v2 smoke test validating both `gpt-4.1-mini` and `gpt-4.1` through `DefaultAzureCredential` and Pydantic v2.

## Quick Start

1. Install `uv`, Python `3.12`, and Azure CLI, then authenticate keylessly:
   ```bash
   az config set core.login_experience_v2=off
   az login --output none
   ```
2. Install VS Code extensions from the CLI:
   ```bash
   code --install-extension ms-python.python
   code --install-extension ms-vscode-remote.remote-containers
   code --install-extension ms-windows-ai-studio.windows-ai-studio
   ```
3. Sync dependencies and generate/lock `.venv`:
   ```bash
   uv sync
   ```
4. Copy `.env.example` to `.env`, set `AZURE_AI_PROJECT_ENDPOINT` to your Microsoft Foundry project endpoint, and confirm `.env` stays untracked:
   ```bash
   cp .env.example .env
   git status --short
   ```
5. Ensure your Entra ID principal holds **Foundry User** and **Cognitive Services OpenAI User** RBAC roles on your Microsoft Foundry resource, then run:
   ```bash
   uv run python src/opsgrid/verify_foundry.py
   ```
