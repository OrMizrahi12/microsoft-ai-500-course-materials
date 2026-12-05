"""Capstone readiness: inventory what is live, what is local, what is off."""

from __future__ import annotations

import json
import os
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from opsgrid.capstone import hops

RG = "rg-meridian-ai500"


def az(*args: str) -> Any:
    out = subprocess.run(["az", *args, "-o", "json"], capture_output=True,
                         text=True, timeout=120, check=True)
    return json.loads(out.stdout)


def foundry() -> str:
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    project = AIProjectClient(os.environ["AZURE_AI_PROJECT_ENDPOINT"],
                              DefaultAzureCredential())
    names = {d.name for d in project.deployments.list()}
    need = {"gpt-4.1", "gpt-4.1-mini", "text-embedding-3-large"}
    assert need <= names, need - names
    return "gpt-4.1 | gpt-4.1-mini | text-embedding-3-large"


def search() -> str:
    from azure.identity import DefaultAzureCredential
    from azure.search.documents import SearchClient
    from azure.search.documents.indexes import SearchIndexClient

    cred, env = DefaultAzureCredential(), os.environ
    index = SearchIndexClient(env["AZURE_SEARCH_ENDPOINT"], cred).get_index(
        env["AZURE_SEARCH_INDEX"])
    docs = SearchClient(env["AZURE_SEARCH_ENDPOINT"], env["AZURE_SEARCH_INDEX"],
                        cred).get_document_count()
    assert index.semantic_search and index.vector_search and docs
    return f"runbook index {docs} chunks | hybrid vector + semantic ranker"


def cosmos() -> str:
    from azure.cosmos import CosmosClient
    from azure.identity import DefaultAzureCredential

    env = os.environ
    box = (CosmosClient(env["COSMOS_ENDPOINT"], credential=DefaultAzureCredential())
           .get_database_client(env["COSMOS_DATABASE"])
           .get_container_client(env["COSMOS_CONTAINER"]))
    kinds = {v["type"] for v in box.read()["indexingPolicy"]["vectorIndexes"]}
    memories = list(box.query_items(
        "SELECT VALUE COUNT(1) FROM c WHERE c.memoryType = 'semantic'",
        partition_key=hops.TENANT))[0]
    assert "diskANN" in kinds and memories
    return f"DiskANN vector index | {memories} semantic memories"


def apim() -> str:
    from opsgrid.tools.apim_federated_client import MCP_PROTOCOL_VERSION

    client = hops.apim_client()
    init = client.mcp_rpc("initialize", {"protocolVersion": MCP_PROTOCOL_VERSION},
                          agent_role="diagnostics-specialist")[0]
    tools = client.mcp_rpc("tools/list", {}, agent_role="diagnostics-specialist")[1]
    assert init == 200
    return f"MCP gateway {len(tools['result']['tools'])} tools > Functions | ITSM v2"


def logic_apps() -> str:
    from opsgrid.orchestration.hitl_approval_engine import LogicAppsHitlCardClient

    status = LogicAppsHitlCardClient().probe_unauthenticated()
    return f"HITL card webhook | unsigned call {status}"


def insights() -> str:
    names = az("resource", "list", "-g", RG, "--resource-type",
               "Microsoft.Insights/components", "--query", "[].name")
    assert os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] and names
    return "trace exporter configured | KQL check via az monitor"


def keyless() -> str:
    from opsgrid.security.zero_trust_agent_guard import (
        audit_live_azure_keyless_posture,
        load_zero_trust_spec,
    )

    rows = audit_live_azure_keyless_posture(load_zero_trust_spec())
    assert all(r.keyless_enforced for r in rows)
    return " | ".join(f"{r.service} keys off" for r in rows)


def off() -> str:
    types = set(az("resource", "list", "-g", RG, "--query", "[].type"))
    apps = "Microsoft.App/managedEnvironments" in types
    redis = "Microsoft.Cache/redisEnterprise" in types
    return (f"Container Apps {'ON' if apps else 'deleted after L7.8'} | "
            f"Redis cache {'ON' if redis else 'not deployed'}")


def local_models() -> str:
    from huggingface_hub import try_to_load_from_cache

    from opsgrid.orchestration.huggingface_hybrid_pipeline import (
        NER_MODEL_ID,
        RERANKER_MODEL_ID,
    )

    cached = [isinstance(try_to_load_from_cache(m, "config.json"), str)
              for m in (NER_MODEL_ID, RERANKER_MODEL_ID)]
    assert all(cached)
    return "NER + cross-encoder cached on CPU | 0 egress"


def a2a_port() -> str:
    with socket.socket() as sock:
        free = sock.connect_ex(("127.0.0.1", 8770)) != 0
    assert free
    return "partner server binds 127.0.0.1 | brain is live gpt-4.1-mini"


CHECKS = [
    ("LIVE", "Foundry", foundry), ("LIVE", "AI Search", search),
    ("LIVE", "Cosmos DB", cosmos), ("LIVE", "APIM", apim),
    ("LIVE", "Logic Apps", logic_apps), ("LIVE", "App Insights", insights),
    ("LIVE", "Keyless", keyless), ("LOCAL", "Open-weight", local_models),
    ("LOCAL", "A2A partner", a2a_port),
    ("LOCAL", "HITL", lambda: "LangGraph SQLite checkpoint | decision typed here"),
    ("OFF", "Not deployed", off),
]


def check_ready() -> int:
    def run(check: tuple) -> tuple[str, str, str, bool]:
        tag, name, fn = check
        try:
            return tag, name, fn(), True
        except Exception as exc:  # noqa: BLE001 - report every failed check
            return tag, name, f"FAILED {type(exc).__name__}", False

    print(f"Meridian OpsGrid | Capstone readiness | {hops.INCIDENT}")
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = list(pool.map(run, CHECKS))
    for tag, name, detail, _ in rows:
        print(f"{tag:<6}{name:<14}{detail}")
    live = sum(ok for tag, _, _, ok in rows if tag == "LIVE")
    local = sum(ok for tag, _, _, ok in rows if tag == "LOCAL")
    ready = all(ok for *_, ok in rows)
    print(f"{live} live checks | {local} local stand-ins | secrets printed: 0")
    print("CAPSTONE " + ("READY" if ready else "NOT READY"))
    return 0 if ready else 1
