# AGENTS.md - Meridian OpsGrid AI Repository Rules

## Developer Workflow
- Manage Python dependencies exclusively with uv (uv add, uv sync --frozen, uv run).
- Never edit uv.lock manually or install packages into system Python.

## Project Layout
- src/opsgrid/ - Production multi-agent modules, clients, and tool executors.
- .devcontainer/ - Reproducible team container spec synced via uv sync --frozen.
- .github/copilot-instructions.md - Enterprise AI coding standards for IDE assistants.

## Verification Before Commit
- Run uv run python src/opsgrid/verify_foundry.py to confirm live keyless Foundry inference.
- Confirm git status excludes .env and local credential caches before committing.
