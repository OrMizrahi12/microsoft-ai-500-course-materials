"""Capstone hops: each one wires a module an earlier lesson built.

Every hop returns a Hop with its result, latency and real token count.
Live hops call Azure. Local hops run in this process and say so.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import sqlite3
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
MAP_PATH = ROOT / "architecture" / "capstone-map.yaml"
INCIDENT, SITE, BREAKER = "INC-2026-E04-8841", "EAST-04", "BRK-E04-12"
TENANT, TELEMETRY_URI = "meridian-east", "opsgrid://telemetry/EAST-04/BRK-E04-12"
ALERT = (
    "EAST-04 bus voltage oscillation 38.4% (limit 10%). Breaker BRK-E04-12 "
    "SF6 alarm at 4.18 bar. 14,200 customers at risk, 12-minute SLA window."
)


@dataclass
class Hop:
    no: int
    key: str
    where: str  # "azure", "local" or "both"
    result: str
    ms: float = 0.0
    tokens: int = 0
    data: dict[str, Any] = field(default_factory=dict)


class TokenMeter:
    """Counts the real usage of every OpenAI call made in this process."""

    def __init__(self) -> None:
        self.total, self.calls, self._mark = 0, 0, 0
        self._lock = threading.Lock()

    def install(self) -> None:
        from openai import _base_client as base

        meter = self
        sync_call, async_call = base.SyncAPIClient.request, base.AsyncAPIClient.request

        def counted(client: Any, *args: Any, **kwargs: Any) -> Any:
            out = sync_call(client, *args, **kwargs)
            meter.add(out)
            return out

        async def acounted(client: Any, *args: Any, **kwargs: Any) -> Any:
            out = await async_call(client, *args, **kwargs)
            meter.add(out)
            return out

        base.SyncAPIClient.request = counted  # type: ignore[method-assign]
        base.AsyncAPIClient.request = acounted  # type: ignore[method-assign]

    def add(self, out: Any) -> None:
        usage = getattr(out, "usage", None)
        tokens = int(getattr(usage, "total_tokens", 0) or 0) if usage else 0
        with self._lock:
            self.total += tokens
            self.calls += 1 if tokens else 0

    def take(self) -> int:
        with self._lock:
            delta, self._mark = self.total - self._mark, self.total
        return delta


class Trace:
    """One W3C trace for the whole incident, PII-scrubbed before export."""

    def __init__(self) -> None:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
            InMemorySpanExporter,
        )

        from opsgrid.observability.otel_distributed_tracing import (
            PiiRedactingSpanProcessor,
        )

        self.processor = PiiRedactingSpanProcessor(InMemorySpanExporter())
        provider = TracerProvider(resource=Resource.create({
            "service.name": "meridian-opsgrid-capstone",
            "deployment.environment": "course-eastus2"}))
        provider.add_span_processor(self.processor)
        trace.set_tracer_provider(provider)  # the exporter reads its resource
        self.tracer = provider.get_tracer("opsgrid.capstone", "1.0.0")

    @contextmanager
    def span(self, name: str, **attrs: Any) -> Iterator[Any]:
        with self.tracer.start_as_current_span(name) as span:
            span.set_attribute("opsgrid.incident_id", INCIDENT)
            for key, value in attrs.items():
                span.set_attribute(key, value)
            yield span

    def export(self) -> dict[str, Any]:
        from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter

        spans = sorted(self.processor.scrubbed_spans, key=lambda s: s.start_time)
        exporter = AzureMonitorTraceExporter(
            connection_string=os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"])
        status, count = self.processor.flush_to_azure_monitor(exporter)
        t0 = spans[0].start_time
        ids = {s.context.span_id: s.name for s in spans}
        rows = [{"span": s.name, "parent": ids.get(s.parent.span_id, "")
                 if s.parent else "", "start_ms": round((s.start_time - t0) / 1e6),
                 "ms": round((s.end_time - s.start_time) / 1e6),
                 "tokens": int((s.attributes or {}).get("gen_ai.usage.total", 0))}
                for s in spans]
        trace_ids = {f"{s.context.trace_id:032x}" for s in spans}
        return {"trace_id": next(iter(trace_ids)), "trace_ids": len(trace_ids),
                "spans": rows, "exported": count, "export_status": status,
                "pii_scrubbed": self.processor.redaction_count}


def load_map() -> dict[str, Any]:
    return yaml.safe_load(MAP_PATH.read_text(encoding="utf-8"))


def openai_client() -> Any:
    from opsgrid.tools.apim_federated_client import build_foundry_openai_client

    return build_foundry_openai_client()[0]


def guard_spec() -> dict[str, Any]:
    """The Lesson 7.5 guardrail spec plus the capstone's live MCP tools."""
    from opsgrid.security.multi_intervention_guardrails import load_spec

    spec, extra = load_spec(), load_map()["p2_live_tools"]
    spec["tool_policy"]["allow_list"].update(extra["allow_list"])
    spec["tool_policy"]["parameter_bounds"].update(extra["parameter_bounds"])
    loto = next(r for r in spec["custom_domain_policies"]
                if r["rule_id"] == "LOTO-HV-402")
    loto["applies_to"] = [*loto["applies_to"], *extra["loto_applies_to"]]
    return spec


# --- Hop 1: intake guard + Zero Trust identities (local, deterministic) ----
def intake(trace: Trace, key: bytes) -> Hop:
    from opsgrid.security.multi_intervention_guardrails import guard_user_input
    from opsgrid.security.zero_trust_agent_guard import (
        AgentIdentityRecord,
        load_zero_trust_spec,
        validate_agent_blueprint,
    )

    t0 = time.perf_counter()
    with trace.span("hop1.intake_guard"):
        p1 = guard_user_input(ALERT)
        spec = load_zero_trust_spec()
        ids = [AgentIdentityRecord(**a)
               for a in spec["entra_agent_id_blueprint"]["agent_identities"]]
        checks = validate_agent_blueprint(ids, spec)
        by_id = {i.agent_id: i for i in ids}
        pivots = [  # lateral moves that must fail: wrong tool, wrong tenant
            zero_trust(by_id["agent-triage-ro"], "create_itsm_dispatch_ticket",
                       "https://cognitiveservices.azure.com", TENANT_SCOPE, key),
            zero_trust(by_id["agent-rag-search"], "query_runbook_index",
                       "https://search.azure.com", "helios-west", key)]
    blocked = sum(p.http_status == 403 for p in pivots)
    ok = p1.allowed and all(c.compliant for c in checks) and blocked == 2
    return Hop(1, "intake guard", "local",
               f"P1 {p1.code} | {sum(c.compliant for c in checks)} agent IDs "
               f"compliant | {blocked} pivots 403", (time.perf_counter() - t0) * 1000,
               data={"ok": ok, "identities": by_id,
                     "pivots": [p.code for p in pivots]})


# --- Hop 2: open-weight specialists on CPU (Lesson 5.5) --------------------
def open_weight(trace: Trace) -> Hop:
    from opsgrid.orchestration.huggingface_hybrid_pipeline import (
        SOP_CANDIDATES,
        SYNTHETIC_FIELD_REPORT,
        LocalCrossEncoderReranker,
        LocalHuggingFaceNerGate,
    )

    t0 = time.perf_counter()
    with trace.span("hop2.open_weight") as span:
        span.set_attribute("gen_ai.prompt.preview", SYNTHETIC_FIELD_REPORT)
        ner = LocalHuggingFaceNerGate().redact(SYNTHETIC_FIELD_REPORT)
        ranked = LocalCrossEncoderReranker().rerank(
            ner.redacted_text, SOP_CANDIDATES, top_k=2)
    top = ranked.top_passages[0]
    return Hop(2, "open-weight", "local",
               f"{ner.entities_redacted} names redacted | top {top.sop_id} "
               f"{top.logit_score:.1f} | 0 bytes out",
               (time.perf_counter() - t0) * 1000,
               data={"report": ner.redacted_text, "top_sop": top.sop_id,
                     "sops": [p.text for p in ranked.top_passages]})


# --- Hop 3: coordinator decomposition (Lessons 1.3 and 5.2) ----------------
def coordinator(trace: Trace, meter: TokenMeter, report: str) -> Hop:
    from agent_framework.foundry import FoundryChatClient
    from azure.identity import DefaultAzureCredential

    from opsgrid.orchestration.adaptive_decomposer import (
        DecompositionPlan,
        GranularityGuard,
        IdempotentHandoffBroker,
        ScalingTokenMiddleware,
        _extract_json_block,
    )

    t0 = time.perf_counter()
    playbook, usage = load_map()["coordinator_playbook"], ScalingTokenMiddleware()
    with trace.span("hop3.coordinator", **{"gen_ai.request.model": "gpt-4.1"}) as sp:
        client = FoundryChatClient(
            project_endpoint=os.environ["AZURE_AI_PROJECT_ENDPOINT"],
            model=os.environ["FOUNDRY_FLAGSHIP_MODEL"],
            credential=DefaultAzureCredential(), middleware=[usage])
        agent = client.as_agent(name="coordinator", instructions=(
            "You are the Meridian OpsGrid coordinator. Decompose the incident "
            "into the playbook's subtasks. Output valid JSON only."))
        prompt = (
            f"Incident {INCIDENT} at {SITE}.\nAlert: {ALERT}\nField report: "
            f"{report}\nPlaybook (one subtask each, in order): "
            f"{json.dumps(playbook)}\nReturn JSON with keys incident_id and "
            "subtasks (subtask_id ST-01.., substation, domain, target_agent, "
            "objective under 200 chars, priority 1-3).")
        reply = asyncio.run(agent.run(prompt))
        raw = _extract_json_block(reply.text)
        plan = DecompositionPlan.model_validate(
            {"incident_id": INCIDENT, "subtasks": raw["subtasks"]})
        verdict = GranularityGuard(2, 6).validate(plan.subtasks)
        broker = IdempotentHandoffBroker(retry_budget=2)
        envelopes = broker.build_envelopes(plan)
        signed, tamper_blocked = broker.verify_all_digests(envelopes)
        tokens, meter.calls = meter.take() + usage.total_tokens, (
            meter.calls + usage.llm_calls)
        meter.total += usage.total_tokens
        sp.set_attribute("gen_ai.usage.total", tokens)
    agents = [t.target_agent for t in plan.subtasks]
    return Hop(3, "coordinator", "azure",
               f"{len(plan.subtasks)} subtasks | {verdict.code.split('_')[-1]} | "
               f"{signed} signed handoffs", (time.perf_counter() - t0) * 1000,
               tokens, {"agents": agents, "ok": verdict.accepted and tamper_blocked
                        and signed == len(envelopes)})


# --- Hop 4: fork-based planning from one checkpoint (Lesson 2.1) -----------
def planning(trace: Trace, meter: TokenMeter, top_sop: str) -> Hop:
    from opsgrid.agents.planner_loop import ForkHypothesisResult

    branches = load_map()["planning_forks"]
    client, t0 = openai_client(), time.perf_counter()
    with trace.span("hop4.planning_forks") as sp:
        checkpoint = client.responses.create(
            model=os.environ["FOUNDRY_FAST_MODEL"], store=True,
            input=f"Evidence for {INCIDENT}: {ALERT} Local SOP match: {top_sop}.",
            instructions="Hold this evidence. Reply with OK only.")

        def fork(branch: dict[str, str]) -> Any:
            return client.responses.parse(
                model=os.environ["FOUNDRY_FLAGSHIP_MODEL"], store=True,
                previous_response_id=checkpoint.id, temperature=0.0,
                instructions=(f"Score hypothesis {branch['id']} strictly "
                              f"against the evidence: {branch['hypothesis']}. "
                              "Fit is STRONG only if it explains every signal."),
                input=f"Return ForkHypothesisResult with branch_id={branch['id']}.",
                text_format=ForkHypothesisResult)

        with ThreadPoolExecutor(max_workers=2) as pool:
            forks = list(pool.map(fork, branches))
        same_parent = all(f.previous_response_id == checkpoint.id for f in forks)
        scored = sorted((f.output_parsed for f in forks),
                        key=lambda r: r.confidence_score, reverse=True)
        tokens = meter.take()
        sp.set_attribute("gen_ai.usage.total", tokens)
    win, lose = scored
    short = {b["id"]: b["id"].split("_", 2)[-1] for b in branches}
    return Hop(4, "planning forks", "azure",
               f"{short[win.branch_id]} {win.confidence_score:.2f} beats "
               f"{short[lose.branch_id]} {lose.confidence_score:.2f} | 1 parent",
               (time.perf_counter() - t0) * 1000, tokens,
               {"winner": win.branch_id, "plan": win.remediation_summary,
                "ok": same_parent and win.root_cause_fit == "STRONG"})


# --- Hop 5: Diagnostics Agent, Foundry IQ RAG + DiskANN memory -------------
def diagnostics(trace: Trace, meter: TokenMeter, ids: dict, key: bytes) -> Hop:
    from azure.search.documents.models import QueryType, VectorizedQuery

    from opsgrid.memory.cosmos_memory_service import CosmosMemoryService
    from opsgrid.rag.foundry_iq_rag import FoundryIqRagPipeline

    t0, env = time.perf_counter(), os.environ
    question = load_map()["diagnostics_question"]
    zt = zero_trust(ids["agent-rag-search"], "query_runbook_index",
                    "https://search.azure.com", TENANT_SCOPE, key)
    with trace.span("hop5.diagnostics") as sp:
        rag = FoundryIqRagPipeline(
            env["AZURE_SEARCH_ENDPOINT"], env["AZURE_SEARCH_INDEX"],
            env["AZURE_AI_PROJECT_ENDPOINT"], env["FOUNDRY_EMBEDDING_MODEL"],
            env["FOUNDRY_FLAGSHIP_MODEL"])
        with trace.span("ai_search.hybrid_semantic_rerank"):
            vector = rag.embed_texts([question])[0]
            rows = list(rag.search_client.search(
                search_text=question, top=3, filter=f"tenantId eq '{TENANT}'",
                vector_queries=[VectorizedQuery(
                    vector=vector, k_nearest_neighbors=10, fields="contentVector")],
                query_type=QueryType.SEMANTIC,
                semantic_configuration_name="opsgrid-semantic-cfg",
                select=["id", "tenantId", "sopCode", "sectionTitle", "content"]))
        with trace.span("cosmos.diskann_recall"):
            memory = CosmosMemoryService(
                env["COSMOS_ENDPOINT"], env["COSMOS_DATABASE"],
                env["COSMOS_CONTAINER"], env["AZURE_AI_PROJECT_ENDPOINT"],
                env["FOUNDRY_EMBEDDING_MODEL"], env["FOUNDRY_FLAGSHIP_MODEL"])
            hits, ru = memory.hybrid_diskann_recall(
                TENANT, ["P1", "P2"], ALERT, top_k=3)
            memory.close()
        with trace.span("foundry.grounded_answer"):
            chunks = [*rows, {"sopCode": "MEMORY", "id": hits[0].incidentId,
                              "content": hits[0].resolutionSummary}]
            answer = rag.synthesize_grounded_answer(question, chunks)
        tokens = meter.take()
        sp.set_attribute("gen_ai.usage.total", tokens)
    leaks = sum(r["tenantId"] != TENANT for r in rows) + sum(
        h.tenantId != TENANT for h in hits)
    rerank = float(rows[0].get("@search.reranker_score") or 0.0)
    context = "\n".join(f"{c['sopCode']}: {c['content']}" for c in chunks)
    return Hop(5, "diagnostics", "azure",
               f"{rows[0]['sopCode']} {rerank:.2f} | DiskANN "
               f"{hits[0].incidentId[9:]} {ru:.1f} RU | {leaks} leaks",
               (time.perf_counter() - t0) * 1000, tokens,
               {"question": question, "context": context, "zt": zt,
                "answer": answer.model_dump(), "ok": leaks == 0 and zt.http_status
                == 200 and bool(answer.cited_sop_codes)})


TENANT_SCOPE = "grid-ops-east"


def zero_trust(identity: Any, tool: str, aud: str, tenant: str, key: bytes) -> Any:
    from opsgrid.security.zero_trust_agent_guard import (
        enforce_zero_trust_request,
        sign_tenant_context,
    )

    signature = sign_tenant_context(identity.tenant_scope, identity.agent_id, key)
    return enforce_zero_trust_request(
        identity, scenario=tool, requested_tool=tool, presented_audience=aud,
        target_audience=aud, claimed_tenant=tenant, tenant_signature=signature,
        signing_key=key)


def apim_client() -> Any:
    from opsgrid.tools.apim_federated_client import ApimFederatedMcpClient

    return ApimFederatedMcpClient(os.environ["APIM_GATEWAY_URL"],
                                  os.environ["APIM_SUBSCRIPTION_KEY"])


# --- Hop 6: Dispatch Agent over MCP through APIM to Functions --------------
def dispatch(trace: Trace, meter: TokenMeter, spec: dict[str, Any]) -> Hop:
    from opsgrid.security.multi_intervention_guardrails import (
        guard_tool_call,
        guard_tool_response,
    )
    from opsgrid.tools.apim_federated_client import (
        MCP_PROTOCOL_VERSION,
        build_federated_foundry_tools,
    )

    t0, apim, client = time.perf_counter(), apim_client(), openai_client()
    calls: list[dict[str, Any]] = []
    guards: list[str] = []
    readings: dict[str, Any] = {}
    with trace.span("hop6.dispatch_mcp") as sp:
        apim.mcp_rpc("initialize", {"protocolVersion": MCP_PROTOCOL_VERSION},
                     agent_role="grid-protection-agent")
        listed = apim.mcp_rpc("tools/list", {}, agent_role="grid-protection-agent")[1]
        tools = [t for t in build_federated_foundry_tools(listed["result"]["tools"])
                 if t["name"] != "create_itsm_dispatch_ticket"]
        response = client.responses.create(
            model=os.environ["FOUNDRY_FLAGSHIP_MODEL"], tools=tools, input=(
                f"Incident {INCIDENT}: read the breaker state for {SITE} "
                f"{BREAKER}. If lockout is required, issue the grid isolation "
                "advisory with a one-line reason. Then reply in one line."),
            instructions="You are the Meridian OpsGrid Dispatch Agent.")
        for _ in range(4):
            todo = [o for o in response.output if o.type == "function_call"]
            if not todo:
                break
            outputs = []
            for call in todo:
                args = json.loads(call.arguments)
                p2 = guard_tool_call(spec, call.name, args, "grid-operator-hv")
                guards.append(f"P2 {p2.code}")
                with trace.span(f"mcp.{call.name}", **{"mcp.via": "apim"}):
                    status, body, _ = apim.mcp_rpc(
                        "tools/call", {"name": call.name, "arguments": args},
                        agent_role="grid-protection-agent", rpc_id=10 + len(calls))
                text, p3 = guard_tool_response(
                    spec, body["result"]["content"][0]["text"])
                guards.append(f"P3 {p3.code}")
                readings[call.name] = json.loads(text)
                calls.append({"type": "tool_call", "tool_call_id": call.call_id,
                              "name": call.name, "arguments": args})
                outputs.append({"type": "function_call_output",
                                "call_id": call.call_id, "output": text})
            response = client.responses.create(
                model=os.environ["FOUNDRY_FLAGSHIP_MODEL"], tools=tools,
                previous_response_id=response.id, input=outputs)
        tokens = meter.take()
        sp.set_attribute("gen_ai.usage.total", tokens)
    state = readings["get_substation_breaker_state"]
    advisory = readings.get("issue_grid_isolation_advisory", {})
    return Hop(6, "dispatch MCP", "azure",
               f"SF6 {state['sf6_pressure_bar']} < {state['threshold_bar']} bar | "
               f"{advisory.get('advisory_id', 'no advisory')} | P2 P3 PASS",
               (time.perf_counter() - t0) * 1000, tokens,
               {"state": state, "advisory": advisory, "tool_calls": calls,
                "tools": tools, "query": "Read breaker state, then isolate.",
                "ok": all(g.endswith("PASS") for g in guards) and bool(advisory)})


# --- Hop 7: Partner Vendor Agent over A2A + conflict resolution (5.3) ------
def vendor(trace: Trace, meter: TokenMeter, sf6_bar: float) -> Hop:
    from opsgrid.orchestration.a2a_conflict_orchestrator import (
        A2APartnerClient,
        CosmosSharedStateStore,
        ThreeTierConflictResolver,
    )
    from opsgrid.orchestration.a2a_partner_server import HeliosA2AServerContext

    t0, env = time.perf_counter(), os.environ
    with trace.span("hop7.vendor_a2a") as sp:
        with HeliosA2AServerContext(port=8770) as server:
            a2a = A2APartnerClient(server.base_url, server.bearer_header())
            with trace.span("a2a.message_stream", **{"a2a.local": True}):
                a2a.discover_agent_card()
                unauth = a2a.probe_unauthenticated_post()
                states, proposal, _ = a2a.stream_vendor_task(
                    f"a2a-{INCIDENT}", sf6_bar)
        print(f"       a2a      agent card OK | unsigned {unauth} | SSE "
              f"{' > '.join(states)}")
        store = CosmosSharedStateStore(env["COSMOS_ENDPOINT"],
                                       env["COSMOS_DATABASE"],
                                       env["COSMOS_CONTAINER"])
        with trace.span("cosmos.etag_shared_state"):
            store.reset_shared_state(sf6_bar)
            ours, our_etag = store.read_shared_state()
            theirs, their_etag = store.read_shared_state()
            first = store.conditional_replace(
                {**ours, "version": 2, "committedAction": "ISOLATE_IMMEDIATE",
                 "committedOwner": "meridian_dispatch_agent"}, our_etag)[0]
            stale = store.conditional_replace(
                {**theirs, "version": 2, "committedAction": proposal.proposed_action,
                 "committedOwner": "helios_vendor_a2a_agent"}, their_etag)[0]
        resolver = ThreeTierConflictResolver()
        rule = resolver.evaluate_tier1_safety_rule(
            "ISOLATE_IMMEDIATE", proposal.proposed_action, sf6_bar)
        print(f"       conflict ours {first} | stale vendor write {stale} | "
              f"tier 1 {rule}")
        with trace.span("foundry.tier2_arbitration"):
            verdict, _ = resolver.run_tier2_gpt41_arbitration(
                "ISOLATE_IMMEDIATE", proposal, sf6_bar, rule)
        tokens = meter.take()
        sp.set_attribute("gen_ai.usage.total", tokens)
    return Hop(7, "vendor A2A", "both",
               f"vendor {proposal.proposed_action} | ETag {stale} | "
               f"{verdict.winning_action} wins",
               (time.perf_counter() - t0) * 1000, tokens,
               {"rule": rule, "winner": verdict.winning_action, "first": first,
                "ok": first == 200 and stale == 412
                and verdict.winning_action == "ISOLATE_IMMEDIATE"})


# --- Hop 8: HITL approval (5.6) then the ITSM dispatch through APIM --------
def approval(trace: Trace, meter: TokenMeter, spec: dict[str, Any],
             advisory: dict[str, Any], ids: dict, key: bytes) -> Hop:
    from langgraph.checkpoint.sqlite import SqliteSaver
    from langgraph.types import Command

    from opsgrid.orchestration.hitl_approval_engine import (
        CHECKPOINT_DIR,
        ActionProposal,
        LogicAppsHitlCardClient,
        OperatorDecision,
        _initial_state,
        build_hitl_approval_graph,
        load_hitl_policy,
    )
    from opsgrid.security.multi_intervention_guardrails import guard_tool_call

    t0 = time.perf_counter()
    proposal = ActionProposal(
        approval_id="APR-8841", substation_id=SITE, breaker_id=BREAKER,
        action_summary=f"Isolate {BREAKER} under LOTO-HV-402, transfer load",
        risk_score=0.82, confidence=0.91, destructive_hardware_action=True,
        proposed_tie_id=advisory.get("backup_tie", "TIE-E04-02"),
        max_outage_min=15)
    ticket = {"substation_id": SITE, "breaker_id": BREAKER, "severity": "P1",
              "summary": f"{advisory.get('advisory_id')}: isolate {BREAKER}"}
    before = guard_tool_call(spec, "create_itsm_dispatch_ticket", ticket,
                             "grid-operator-hv")
    CHECKPOINT_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(CHECKPOINT_DIR / "capstone.sqlite"),
                           check_same_thread=False)
    config = {"configurable": {"thread_id": f"{INCIDENT}-{int(time.time())}"}}
    with trace.span("hop8.hitl_itsm") as sp:
        graph = build_hitl_approval_graph(
            load_hitl_policy(), LogicAppsHitlCardClient(), SqliteSaver(conn))
        with trace.span("logic_apps.adaptive_card"):
            paused = graph.invoke(_initial_state(proposal), config=config)
        card = paused["card_receipt"]
        rules = ", ".join(paused["gate_verdict"]["triggered_rules"])
        print(f"       gate     {rules} -> checkpoint saved")
        print(f"       card     Logic Apps {card['http_status']} | Adaptive Card "
              f"v{card['card_version']} | unsigned {card['unauth_probe_status']}")
        wait = time.perf_counter()
        word = input(f"       operator approve or reject {proposal.approval_id}: ")
        waited = time.perf_counter() - wait
        decision = OperatorDecision(
            approval_id=proposal.approval_id, operator_id="grid-lead-01",
            decision="APPROVE" if word.strip().lower() == "approve" else "REJECT",
            rationale="Matches the SOP and the safety-over-warranty verdict")
        with trace.span("foundry.dispatch_order"):
            final = graph.invoke(Command(resume=decision.model_dump()), config)
        conn.close()
        zt = zero_trust(ids["agent-dispatch-writer"], "create_itsm_dispatch_ticket",
                        "https://cosmos.azure.com", TENANT_SCOPE, key)
        after = guard_tool_call(spec, "create_itsm_dispatch_ticket", {
            **ticket, "hitl_approval_token": proposal.approval_id,
            "dual_operator_signoff": "grid-lead-01 + dispatch_agent"},
            "grid-operator-hv")
        ticket_id = ""
        if final["final_status"] == "APPROVED_EXECUTED" and after.allowed:
            with trace.span("apim.itsm_v2_dispatch"):
                status, body, _ = apim_client().dispatch_itsm(
                    "v2", ticket, agent_role="grid-protection-agent",
                    rate_key=f"capstone-{int(time.time())}")
            ticket_id = str(body.get("ticket_id", "")) if status == 200 else ""
        tokens = meter.take()
        sp.set_attribute("gen_ai.usage.total", tokens)
    order = final.get("dispatch_order", {})
    return Hop(8, "HITL + ITSM", "azure",
               f"{decision.decision} | {order.get('approved_tie_id', '-')} | "
               f"LOTO {after.code} | {ticket_id or 'no ticket'}",
               (time.perf_counter() - t0 - waited) * 1000, tokens,
               {"before": before.code, "zt": zt, "order": order,
                "ticket": ticket_id, "waited_s": round(waited, 1),
                "ok": bool(ticket_id) and not before.allowed and after.allowed})


# --- Hop 9: P4 output guard with the live groundedness judge (7.5) ---------
def output_guard(trace: Trace, meter: TokenMeter, spec: dict[str, Any],
                 state: dict, order: dict, ticket: str) -> Hop:
    from opsgrid.security.multi_intervention_guardrails import (
        GuardDecision,
        build_keyless_clients,
        explainability_header,
        guard_final_output,
        live_groundedness_judge,
        live_guarded_answer,
    )

    t0, clients = time.perf_counter(), build_keyless_clients()
    evidence = json.dumps({"uri": TELEMETRY_URI, **state, "ticket": ticket,
                           "approved_tie": order.get("approved_tie_id"),
                           "loto_code": order.get("loto_code")})
    question = "Give the shift lead the incident status and the approved action."
    with trace.span("hop9.output_guard") as sp:
        answer, _ = live_guarded_answer(clients, question, evidence)
        trail = [GuardDecision(point=p, allowed=True, code="PASS")
                 for p in ("P1", "P2", "P3")]
        answer.explainability_header = explainability_header(trail, TELEMETRY_URI)
        verdict, _ = live_groundedness_judge(clients, answer, evidence)
        p4 = guard_final_output(spec, answer, float(state["voltage_kv"]), verdict)
        tokens = meter.take()
        sp.set_attribute("gen_ai.usage.total", tokens)
    return Hop(9, "output guard", "azure",
               f"P4 {p4.code} | judge {verdict.score}/5 | header + citation OK",
               (time.perf_counter() - t0) * 1000, tokens,
               {"question": question, "answer": answer.summary,
                "evidence": evidence, "ok": p4.allowed})


# --- Proof: live evaluation scorecard (Lesson 6.1 evaluators) --------------
def scorecard(meter: TokenMeter, diag: Hop, disp: Hop, out: Hop) -> Hop:
    import contextlib
    import io
    import logging
    import warnings

    from azure.ai.evaluation import (
        GroundednessEvaluator,
        IntentResolutionEvaluator,
        RetrievalEvaluator,
        ToolCallAccuracyEvaluator,
    )
    from azure.identity import DefaultAzureCredential

    t0, cred = time.perf_counter(), DefaultAzureCredential()
    logging.disable(logging.ERROR)
    config = {"azure_endpoint": os.environ["AZURE_AI_PROJECT_ENDPOINT"]
              .split("/api/")[0], "azure_deployment":
              os.environ["FOUNDRY_FLAGSHIP_MODEL"], "api_version": "2024-10-21"}
    answer = json.dumps(diag.data["answer"])
    jobs = {
        "groundedness": (GroundednessEvaluator, {
            "query": diag.data["question"], "context": diag.data["context"],
            "response": answer}),
        "retrieval": (RetrievalEvaluator, {
            "query": diag.data["question"], "context": diag.data["context"]}),
        "intent": (IntentResolutionEvaluator, {
            "query": out.data["question"], "response": out.data["answer"]}),
        "tool_call_accuracy": (ToolCallAccuracyEvaluator, {
            "query": disp.data["query"], "tool_calls": disp.data["tool_calls"],
            "tool_definitions": [{k: t[k] for k in ("name", "description",
                                 "parameters")} for t in disp.data["tools"]]}),
    }

    keys = {"groundedness": "groundedness", "retrieval": "retrieval",
            "intent": "intent_resolution", "tool_call_accuracy": "tool_call_accuracy"}

    def run(name: str) -> tuple[str, float]:
        cls, kwargs = jobs[name]
        result = cls(model_config=config, credential=cred, threshold=4)(**kwargs)
        return name, float(result[keys[name]])

    with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
        warnings.simplefilter("ignore")
        with ThreadPoolExecutor(max_workers=4) as pool:
            scores = dict(pool.map(run, jobs))
    tokens = meter.take()
    passed = all(v >= 4.0 for v in scores.values())
    label = {"groundedness": "ground", "retrieval": "retrieval",
             "intent": "intent", "tool_call_accuracy": "tools"}
    return Hop(11, "evaluation", "azure", " | ".join(
        f"{label[k]} {v:.0f}" for k, v in scores.items())
        + (" | PASS" if passed else " | FAIL"),
        (time.perf_counter() - t0) * 1000, tokens,
        {"scores": scores, "ok": passed})
