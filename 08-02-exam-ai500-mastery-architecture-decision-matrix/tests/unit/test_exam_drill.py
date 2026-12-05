"""Tier 1 unit tests for the Exam AI-500 decision drill: offline, milliseconds."""

from __future__ import annotations

import re

from opsgrid.exam import decision_drill as dd

ANSI = re.compile(r"\033\[[0-9;]*[A-Za-z]")


def visible(lines: list[str]) -> list[str]:
    return [ANSI.sub("", line) for line in lines]


def test_every_scenario_is_complete() -> None:
    qs = dd.load()
    assert 6 <= len(qs) <= 10
    for q in qs:
        assert set(q["options"]) == {"A", "B", "C", "D"}
        assert q["answer"] in q["options"] and len(q["short"]) <= 42
        assert set(q["fails"]) == set(q["options"]) - {q["answer"]}
        assert q["domain"] in dd.DOMAINS and q["signals"]


def test_every_domain_and_style_is_drilled() -> None:
    qs = dd.load()
    assert {q["domain"] for q in qs} == set(dd.DOMAINS)
    assert {q["style"] for q in qs} == {
        "case study", "architecture diagram", "code completion"}


def test_each_scenario_fits_one_terminal_screen() -> None:
    qs = dd.load()
    for q in qs:
        for pick in q["options"]:
            shown = dd.question(q, len(qs), "score 0/0") + dd.verdict(q, pick)
            screen = visible(shown)
            # + the "your answer" line and the "Enter" prompt
            assert len(screen) + 2 <= dd.ROWS, (q["id"], pick, len(screen))
            assert max(map(len, screen)) <= dd.WIDTH, q["id"]


def test_matrix_cites_lessons_for_every_row() -> None:
    secs = dd.sections()
    assert [s["n"] for s in secs] == list(range(1, 10))
    for s in secs:
        assert s["rows"] and all(re.search(r"\(\d\.\d", r) for r in s["rows"])
