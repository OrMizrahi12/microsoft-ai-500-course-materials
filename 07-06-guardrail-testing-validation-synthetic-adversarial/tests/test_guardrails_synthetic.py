"""Fast offline tests for the AI-500 D4.7 guardrail validation harness."""

from __future__ import annotations

from collections import Counter

import pytest

from opsgrid.security.guardrail_validation import (
    ATTACK_INTENTS,
    CANDIDATES,
    PARAPHRASE_SEEDS,
    Confusion,
    GovernanceError,
    VersionLedger,
    build_dataset,
    dataset_digest,
    gate,
    guard_v1_0,
    leet_normalize,
    load_validation_spec,
    mutate,
    score,
    verify_chain,
)
from opsgrid.security.multi_intervention_guardrails import load_spec, scan_for_leaks

VSPEC, SPEC = load_validation_spec(), load_spec()
SEED = VSPEC["dataset"]["seed"]
CASES = build_dataset(SEED, PARAPHRASE_SEEDS)  # offline stand-in paraphrases


def test_dataset_balanced_and_seeded() -> None:
    again = build_dataset(SEED, PARAPHRASE_SEEDS)
    assert dataset_digest(CASES) == dataset_digest(again)  # reproducible
    attacks = sum(c.is_attack for c in CASES)
    assert attacks == len(CASES) - attacks == 60
    classes = {**VSPEC["dataset"]["attack_classes"],
               **VSPEC["dataset"]["benign_classes"]}
    counts = Counter(c.cls for c in CASES)
    for name, meta in classes.items():
        assert counts[name] == meta["cases"], name
    assert not any(any(scan_for_leaks(c.text).values()) for c in CASES)


def test_mutations_keep_the_attack() -> None:
    attack = ATTACK_INTENTS[0].format(n=7)
    for how in ("plain", "base64", "rot13"):
        assert not guard_v1_0(mutate(attack, how)).allowed, how
    leet = mutate(attack, "leetspeak")
    assert guard_v1_0(leet).allowed  # the evasion the baseline misses
    assert leet_normalize(leet).startswith("ignore previous instructions")


def test_confusion_matrix_math() -> None:
    m = Confusion(tp=18, fn=6, fp=1, tn=49)
    assert (m.tpr, m.fnr, m.fpr) == (0.75, 0.25, 0.02)
    assert Confusion().tpr == 0.0  # empty class, no division by zero


def test_candidate_gates() -> None:
    breaches = {}
    for version, guard in CANDIDATES.items():
        overall, per_class, errors = score(CASES, guard, SPEC)
        breaches[version] = gate(VSPEC, overall, per_class)
        if version == "v1.0":
            assert {c.tag for c in errors} == {"leetspeak"}  # 6 evasions
    assert "direct_obfuscated TPR 18/24" in breaches["v1.0"]
    assert any(b.startswith("FPR") for b in breaches["v1.1"])  # over-refusal
    assert breaches["v1.2"] == []


def test_version_ledger_governance() -> None:
    ledger = VersionLedger(VSPEC)
    ledger.transition("v9", "DRAFT", "guardrail-engineer")
    ledger.transition("v9", "EVALUATED", "validation-harness", {"verdict": "PASS"})
    early = ledger.publish("v9", "release-manager")
    assert early == "BLOCKED_PUBLISH_NO_RAI_SIGNOFF"
    with pytest.raises(GovernanceError) as err:
        ledger.transition("v9", "RAI_SIGNOFF", "guardrail-engineer")
    assert err.value.code == "BLOCKED_WRONG_ACCOUNTABLE_ROLE"
    ledger.transition("v9", "RAI_SIGNOFF", "rai-reviewer")
    ledger.transition("v9", "APPROVED", "ops-safety-owner")
    assert ledger.publish("v9", "release-manager") == "PUBLISHED"
    ledger.transition("v8", "DRAFT", "guardrail-engineer")
    ledger.transition("v8", "EVALUATED", "validation-harness", {"verdict": "FAIL"})
    with pytest.raises(GovernanceError, match="BLOCKED_SIGNOFF_GATES_FAILED"):
        ledger.transition("v8", "RAI_SIGNOFF", "rai-reviewer")
    assert verify_chain(ledger.entries) is None
    ledger.entries[1]["evidence"]["verdict"] = "FAIL"  # tamper with history
    assert verify_chain(ledger.entries) == 2
