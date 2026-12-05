"""Tier 2 integration tests: live contracts against what OpsGrid really runs.

Discover the resource group first. A contract whose resource is not deployed
is skipped with its reason printed, never counted as a pass.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from urllib.request import urlopen

import pytest
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
RG = "rg-meridian-ai500"


@pytest.fixture(scope="module")
def deployed() -> set[str]:
    cmd = ["az", "resource", "list", "-g", RG, "--query", "[].type", "-o", "tsv"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True,
                         timeout=90)
    return set(out.stdout.split())


@pytest.fixture(scope="module")
def cred() -> DefaultAzureCredential:
    load_dotenv(ROOT / ".env")
    return DefaultAzureCredential(exclude_managed_identity_credential=True)


def require(deployed: set[str], contract: str, rtype: str) -> None:
    if rtype not in deployed:
        pytest.skip(f"{contract}: not deployed in {RG}")


def test_foundry_deployments(deployed: set[str], cred) -> None:
    from azure.ai.projects import AIProjectClient

    require(deployed, "foundry", "Microsoft.CognitiveServices/accounts")
    project = AIProjectClient(os.environ["AZURE_AI_PROJECT_ENDPOINT"], cred)
    names = {d.name for d in project.deployments.list()}
    assert {"gpt-4.1", "gpt-4.1-mini"} <= names


def test_cosmos_memory_container(deployed: set[str], cred) -> None:
    from azure.cosmos import CosmosClient

    require(deployed, "cosmos", "Microsoft.DocumentDB/databaseAccounts")
    db = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=cred)
    props = (db.get_database_client(os.environ["COSMOS_DATABASE"])
             .get_container_client(os.environ["COSMOS_CONTAINER"]).read())
    assert props["partitionKey"]["paths"] == ["/tenantId"]
    vectors = props["indexingPolicy"]["vectorIndexes"]
    assert {(v["path"], v["type"]) for v in vectors} == {("/embedding", "diskANN")}


def test_ai_search_runbook_index(deployed: set[str], cred) -> None:
    from azure.search.documents.indexes import SearchIndexClient

    require(deployed, "ai_search", "Microsoft.Search/searchServices")
    client = SearchIndexClient(os.environ["AZURE_SEARCH_ENDPOINT"], cred)
    index = client.get_index(os.environ["AZURE_SEARCH_INDEX"])
    fields = {f.name for f in index.fields}
    assert {"tenantId", "sopCode", "content", "contentVector"} <= fields
    assert index.semantic_search is not None and index.vector_search is not None


def test_functions_mcp_tools(deployed: set[str], cred) -> None:
    from opsgrid.tools.serverless_mcp_client import (
        MCP_PROTOCOL_VERSION,
        ServerlessMcpClient,
    )

    require(deployed, "functions_mcp", "Microsoft.Web/sites")
    client = ServerlessMcpClient(os.environ["MCP_FUNCTIONS_URL"],
                                 os.environ["MCP_FUNCTIONS_KEY"],
                                 os.environ["MCP_LOGICAPP_DISPATCH_URL"])
    init = client.mcp_rpc("initialize", {"protocolVersion": MCP_PROTOCOL_VERSION,
                                         "clientInfo": {"name": "pyramid",
                                                        "version": "1.0"}})
    assert init["protocolVersion"] == MCP_PROTOCOL_VERSION
    tools = {t["name"]: t["inputSchema"] for t in client.mcp_rpc("tools/list")["tools"]}
    state = tools["get_substation_breaker_state"]
    assert sorted(state["required"]) == ["breaker_id", "substation_id"]


def test_a2a_partner_agent_card() -> None:
    from opsgrid.orchestration.a2a_partner_server import HeliosA2AServerContext

    load_dotenv(ROOT / ".env")
    with HeliosA2AServerContext(port=18707) as server:
        url = server.base_url + "/.well-known/agent.json"
        card = json.loads(urlopen(url, timeout=10).read())
    assert card["authentication"]["schemes"] == ["Bearer"]
    assert card["capabilities"]["streaming"] is True
    assert [s["id"] for s in card["skills"]] == ["sf6_valve_warranty_diagnostics"]


def test_container_apps_canary(deployed: set[str]) -> None:
    """Lesson 7.8 release contract: prod runs multiple revisions with labels."""
    require(deployed, "container_apps_canary", "Microsoft.App/containerApps")
    cmd = ["az", "containerapp", "show", "-n", "opsgrid-prod", "-g", RG, "-o", "json"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if out.returncode:
        pytest.skip(f"container_apps_canary: opsgrid-prod not deployed in {RG}")
    props = json.loads(out.stdout)["properties"]
    config, container = props["configuration"], props["template"]["containers"][0]
    assert config["activeRevisionsMode"] == "Multiple"
    traffic = config["ingress"]["traffic"]
    assert sum(t["weight"] for t in traffic) == 100
    assert "stable" in {t.get("label") for t in traffic}
    assert {p["type"] for p in container["probes"]} == {"Liveness", "Readiness"}


@pytest.mark.parametrize("contract, rtype", [
    ("managed_redis_semantic_cache", "Microsoft.Cache/redisEnterprise"),
])
def test_planned_contracts(deployed: set[str], contract: str, rtype: str) -> None:
    """Planned but not deployed: skip with the reason, never a pass."""
    require(deployed, contract, rtype)
    pytest.fail(f"{contract} is deployed now: write its live contract test")
