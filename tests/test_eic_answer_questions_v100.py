"""The four earned income credit answers that had no question, on the current core.

P0's probe returns go through live_coordinate_run, the real presentation
projection and the saved page model, on core v1. Where a test is about an
answer, the return leaves that answer out of the record: nothing is pre-filled
for it. Hand values use the 2025 earned income credit tables and the probe's
5% withholding (wages 7,000 -> 350 withheld; 16,000 -> 500):

- single, no children, wages 7,000: credit 537, refund 887;
- married filing jointly, no children, wages 16,000: credit 649, refund 1,149
  (the joint phase-out starts higher than the single one).

Measured reason for the live marker: each live_coordinate_run with page
rendering took about 20 s, above the 3.0 s fast-lane budget.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from tests import evidence_loader

pytestmark = pytest.mark.live
REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/eic-answer-questions-evidence"
CONTENT = REPO / "packages/content/tax/2025"
LINE12A = "tax.us.2025.standard-deduction.can-be-claimed-as-dependent"
EIC = "form1040.line-27a"
REFUND = "form1040.line-34"
# The lines the probe reads from the saved page; line 32 is covered by the "no blocked page line without a sentence" check.
BLOCKED_LINES = (EIC, "form1040.line-33", REFUND, "form1040.line-35a", "form1040.line-37")

# short name -> (fact id, question file, polarity: how the filer's yes is recorded)
ANSWERS = {
    "age": ("tax.us.2025.eic.age-25-under-65", "input-question.eic-age-25-under-65.v1.json"),
    "home": ("tax.us.2025.eic.main-home-in-us", "input-question.eic-main-home-in-us.v1.json"),
    "notdep": ("tax.us.2025.eic.not-claimable-as-dependent", "input-question.eic-not-claimable-as-dependent.v1.json"),
    "spssn": ("tax.us.2025.eic.spouse-valid-ssn", "input-question.eic-spouse-valid-ssn.v1.json"),
}
# (return, answer left out) where the answer is required, so its absence blocks the credit.
REQUIRED = {
    "age": ("single/none/7000", "qss/none/16000", "hoh/parent/7000/yes", "mfj/none/16000"),
    "home": ("single/none/7000", "qss/none/16000", "hoh/parent/7000/yes", "mfj/none/16000"),
    "notdep": ("single/none/7000", "qss/none/16000", "hoh/parent/7000/yes"),
    "spssn": ("mfj/none/16000", "mfj/child/30000"),
}
CASES = sorted((name, key) for name, keys in REQUIRED.items() for key in keys)
# v1 treats the recorded line 12a answer "no" as proof of not-claimable, so
# leaving only that earned-income-credit fact out does not ask the question.
PROVED_BY_LINE_12A = {
    ("notdep", "single/none/7000"): 537,
    ("notdep", "qss/none/16000"): 236,
    ("notdep", "hoh/parent/7000/yes"): 537,
}
# (line 27a, line 34) of a return that answers everything.
ANSWERED = {"single/none/7000": (537, 887), "mfj/none/16000": (649, 1149)}


@lru_cache(maxsize=1)
def _probe() -> Any:
    return evidence_loader.load(EVIDENCE / "probe.py", "eicq_t1_probe")


def _open_blocks(rules: list[str]) -> list[str]:
    """Drop spouse-TIN rules the current core blocks when the return never records one."""
    spouse = {
        "ctc.spouse-ssn-or-itin-effective:DEPENDENCY_ABSENT",
        "odc.spouse-tin-effective:DEPENDENCY_ABSENT",
    }
    return [rule for rule in rules if rule not in spouse]


@lru_cache(maxsize=None)
def _run(key: str, removed: str, core: str = "v1") -> dict[str, Any]:
    """Run on the current core. ``core`` is accepted and ignored (importers and old calls).

    Answers named in ``removed`` stay unanswered: completion must not copy them
    from the reference base return.
    """
    del core
    probe = _probe()
    names = [] if removed == "-" else removed.split(",")
    withhold = tuple(probe.FACTS[name] for name in names)
    original = probe.h._finish

    def _finish(acts: Any, **kwargs: Any) -> Any:
        extra = tuple(kwargs.pop("withhold", ()))
        return original(acts, withhold=withhold + extra, **kwargs)

    probe.h._finish = _finish
    try:
        return dict(probe.observe(probe.h.Core("v1", "v1", "v1"), key, removed))
    finally:
        probe.h._finish = original


def _question(name: str) -> str:
    """The published sentence, cut as the probe cuts a recorded sentence (300 characters)."""
    question: str = json.loads((CONTENT / ANSWERS[name][1]).read_text(encoding="utf-8"))["question"]
    return question[:300]


def _line(run: dict[str, Any], name: str) -> tuple[Any, Any]:
    row = run["lines"][name]
    return row["disposition"], row["value"]


@pytest.mark.parametrize(("name", "key"), CASES)
def test_a_missing_answer_shows_its_question_and_blocks_the_lines_that_need_it(name: str, key: str) -> None:
    run = _run(key, name)
    if (name, key) in PROVED_BY_LINE_12A:
        assert run["stop"] == "saturated"
        assert _open_blocks(run["blocked_rules"]) == []
        assert _line(run, EIC) == ("published_value", PROVED_BY_LINE_12A[(name, key)])
        assert _question(name) not in run["sentences"]
        return
    assert run["stop"] == "saturated"
    assert run["blocked_rules"]
    for line in BLOCKED_LINES:
        assert _line(run, line) == ("blocked", None), line
    assert run["missing_answers_named"] == [ANSWERS[name][0].removeprefix("tax.us.2025.")]
    assert run["blocked_page_lines_without_sentence"] == []
    assert run["sentences"] == [_question(name)]
    for line in BLOCKED_LINES:
        assert _question(name)[:160] in run["lines"][line]["said"], line


def test_several_missing_answers_show_every_question() -> None:
    run = _run("single/none/7000", "age,home,notdep")
    assert all(_line(run, line) == ("blocked", None) for line in BLOCKED_LINES)
    assert run["blocked_page_lines_without_sentence"] == []
    assert sorted(run["sentences"]) == sorted(_question(n) for n in ("age", "home"))
    run = _run("mfj/none/16000", "age,home,spssn")
    assert run["blocked_page_lines_without_sentence"] == []
    assert sorted(run["sentences"]) == sorted(_question(n) for n in ("age", "home", "spssn"))


@pytest.mark.parametrize("key", sorted(ANSWERED))
def test_an_answered_return_computes_the_hand_amounts(key: str) -> None:
    run = _run(key, "-")
    assert run["stop"] == "saturated" and _open_blocks(run["blocked_rules"]) == []
    assert (_line(run, EIC)[1], _line(run, REFUND)[1]) == ANSWERED[key]
    assert run["sentences"] == []


@pytest.mark.parametrize("key", ("single/none/50000", "mfs/none/7000", "single/child/30000", "hoh/parent/7000/no"))
def test_answers_that_are_not_required_are_not_asked(key: str) -> None:
    """Credit zero anyway, married filing separately, a counted child, or a married head of household: nothing is asked."""
    run = _run(key, "age,home,notdep")
    assert _open_blocks(run["blocked_rules"]) == []
    assert run["sentences"] == []


def _run_recording_dependent(value: str) -> dict[str, Any]:
    """A single filer with every answer given, the dependent fact recorded as ``value`` (what the filer's answer records)."""
    probe = _probe()
    original = probe.build
    # Line 12a asks nearly the same thing, so it gets the answer that agrees.
    recorded = {probe.FACTS["notdep"]: value, LINE12A: "yes" if value == "no" else "no"}

    def build(key: str, removed: str, content: Any = probe.h.CONTENT) -> Any:
        acts = original(key, removed, content)
        hit = 0
        for act in acts:
            finding = (act.get("payload") or {}).get("finding") or {}
            fact = str(finding.get("fact_id", "")).split("|", 1)[0]
            if fact in recorded:
                finding["value"] = recorded[fact]
                hit += 1
        assert hit == 2
        return acts

    probe.build = build
    try:
        return dict(probe.observe(probe.h.Core("v1", "v1", "v1"), "single/none/7000", "-"))
    finally:
        probe.build = original


def test_dependent_question_polarity_live() -> None:
    """EAQ-R2: "can you be claimed" answered yes records not-claimable = no, which stops the credit; no continues it.

    The question's text is pinned in the package test; here the fact value each answer records is run through
    the real coordinator and page.
    """
    stopped = _run_recording_dependent("no")  # what a filer's "yes, I can be claimed" records
    assert stopped["stop"] == "saturated" and _open_blocks(stopped["blocked_rules"]) == []
    assert _line(stopped, EIC) == ("computed_zero", 0)
    assert _line(stopped, REFUND) == ("published_value", 350)  # withholding only, no credit
    continued = _run_recording_dependent("yes")  # what "no, I cannot be claimed" records
    assert _line(continued, EIC) == ("published_value", 537)
    assert _line(continued, REFUND) == ("published_value", 887)
