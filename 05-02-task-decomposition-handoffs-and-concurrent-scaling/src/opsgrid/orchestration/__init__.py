"""Meridian OpsGrid multi-agent orchestration patterns on Microsoft Agent Framework."""

from opsgrid.orchestration.adaptive_decomposer import (
    AdaptiveIncidentDecomposer,
    BoundedSubagentSpawner,
    GranularityGuard,
    HandoffEnvelope,
    IdempotentHandoffBroker,
    ScalingTokenMiddleware,
    run_adaptive_decomposition_suite,
)
from opsgrid.orchestration.maf_patterns import (
    TokenAccountingMiddleware,
    TopologyMetrics,
    run_all_five_topologies,
    run_hub_and_spoke_pattern,
    run_orchestrator_subagent_pattern,
    run_parallel_pattern,
    run_peer_group_chat_pattern,
    run_sequential_pattern,
)

__all__ = [
    "AdaptiveIncidentDecomposer",
    "BoundedSubagentSpawner",
    "GranularityGuard",
    "HandoffEnvelope",
    "IdempotentHandoffBroker",
    "ScalingTokenMiddleware",
    "TokenAccountingMiddleware",
    "TopologyMetrics",
    "run_adaptive_decomposition_suite",
    "run_all_five_topologies",
    "run_hub_and_spoke_pattern",
    "run_orchestrator_subagent_pattern",
    "run_parallel_pattern",
    "run_peer_group_chat_pattern",
    "run_sequential_pattern",
]
