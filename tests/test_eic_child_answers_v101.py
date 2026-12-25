"""A counted member's missing answer is asked, named by that member, on the current core (ADR 0087).

The roster cases check every blocked section and the complete set of
blocked rules, so they use the whole return's saved projection.
The returns are the P0 returns: one or two children on the earned income,
child tax credit and tie-breaker rosters (and one child whose other parent
could also claim it, so every tie-breaker answer is read), one or two
17-year-olds on the other-dependent child roster, one or two dependent parents
on the relative roster. Each member's entity carries its own recorded label. Where a test is
about an answer, the return leaves that answer out of one member's record:
nothing is pre-filled for it.

The CI cases take several seconds each on the coordinator.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from tests import core_v1, evidence_loader
from tests.helpers.current_core_upgrade import finish
from tests.helpers.saved_projection import saved_projection

pytestmark = pytest.mark.live
REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/eic-child-answers-evidence"
CONTENT = REPO / "packages/content/tax/2025"
P = "tax.us.2025."


@lru_cache(maxsize=1)
def _probe() -> Any:
    return evidence_loader.load(EVIDENCE / "track1_probe.py", "eicc_t1_live_probe")


def _run(case: str) -> dict[str, Any]:
    probe = _probe()
    name = case.replace("/", ".").replace("@", "-at-").replace("+", "-and-")
    run_id = "demo.eicc.t1." + name
    acts = finish(probe.build(case, core_v1.CONTENT), note=run_id)
    model, report = saved_projection(acts, run_id, subject_id=probe.h.ccr.USER)
    lines = {section["field"]["id"].removeprefix(P): section["resolved"] for section in model["sections"]}
    return {"lines": lines, "blocked_rules": {
        row["artifact_id"].removeprefix(P + "rule.") + ":" + row["code"]
        for row in report["dispositions"] if row["disposition"] == "blocked"
    }}


@lru_cache(maxsize=None)
def _question(fact: str) -> str:
    name = "input-question." + fact.removeprefix(P).replace(".", "-") + ".v1.json"
    body = json.loads((CONTENT / name).read_text(encoding="utf-8"))
    assert body["fact_type"]["id"] == fact
    return str(body["question"])


# An age test with no answer is asked as the child's date of birth, which settles it.
ASKED_AS = {P + "eic.child.age": P + "birth-date.child", P + "ctc.child.under-17": P + "birth-date.child"}


def _expected(case: str) -> list[list[str]]:
    """[member label, question] for each answer the case leaves out, independent of order."""
    probe = _probe()
    out = []
    for part in case.rsplit("/", 1)[1].split("+"):
        short, where = part.split("@")
        out.append([probe.label(probe.member_name(where)), _question(ASKED_AS.get(probe.ANSWERS[short][0], probe.ANSWERS[short][0]))])
    return sorted(out)


MISSING = tuple(c for c in (
    *(f"single/kid1/30000/{a}@1" for a in ("age", "res", "joint", "ssn", "dtb-another", "dtb-filer-parent",
                                           "u17", "lived", "support", "citizen")),
    *(f"single/kid2/30000/{a}@2" for a in ("age", "res", "joint", "ssn", "dtb-another", "dtb-filer-parent",
                                           "u17", "lived", "support", "citizen")),
    "single/kid2/30000/age@1",
    # The other eight tie-breaker answers, each read on the path the earlier answers open.
    "single/kid1/30000/dtb-multiple@1", "single/kid1/30000/dtb-other-parent@1",
    *(f"single/kid1pp/30000/{a}@1" for a in ("dtb-8332", "dtb-nights", "dtb-same-nights", "dtb-agi",
                                              "dtb-will-claim", "dtb-same-agi")),
    "single/odckid/30000/ssn@1",
    "single/odckid2/30000/lived@2",
    *(f"single/parent/30000/{a}@p1" for a in ("rel-relationship", "rel-notqc", "rel-gross", "rel-support",
                                              "rel-tin", "rel-citizen", "rel-notjoint")),
    *(f"single/parent2/30000/{a}@p2" for a in ("rel-relationship", "rel-tin", "rel-notjoint")),
    "mfj/kid1/30000/age@1",
))
TWO_MISSING = ("single/kid2/30000/age@1+age@2", "single/kid2/30000/age@1+res@2",
               "single/parent2/30000/rel-tin@p1+rel-citizen@p2")
ANSWERED = ("single/kid1/30000/-", "single/kid2/30000/-", "single/kid1pp/30000/-", "single/odckid/30000/-",
            "single/odckid2/30000/-",
            # A valid Social Security number settles the taxpayer number, so nothing is asked.
            "single/odckid/30000/odc-tin@1", "single/odckid2/30000/odc-tin@2",
            "single/parent/30000/-", "single/parent2/30000/-")


def _asks_on_every_blocked_line(run: dict[str, Any], case: str) -> set[str]:
    blocked = {key for key, row in run["lines"].items() if row["disposition"] == "blocked"}
    assert blocked
    want = _expected(case)
    for line in blocked:
        resolved = run["lines"][line]
        assert resolved.get("value") is None, line
        assert sorted([r["memberLabel"], r["sentence"]] for r in resolved["reasons"]) == want, line
    return blocked


@pytest.mark.parametrize("case", MISSING)
def test_a_members_missing_answer_is_asked_with_that_members_label(case: str) -> None:
    blocked = _asks_on_every_blocked_line(_run(case), case)
    roster = case.split("/")[1]
    assert "form1040.line-34" in blocked and "form1040.line-35a" in blocked and "form1040.line-37" in blocked
    if roster.startswith("kid") and case.split("/")[3].split("@")[0] in ("age", "res", "joint", "ssn") \
            or case.split("/")[3].startswith("dtb-"):
        assert "form1040.line-27a" in blocked
    if roster.startswith(("odckid", "parent")):
        assert "form1040.line-19" in blocked


@pytest.mark.parametrize("case", TWO_MISSING)
def test_two_members_each_missing_an_answer_are_both_asked_by_name(case: str) -> None:
    blocked = _asks_on_every_blocked_line(_run(case), case)
    assert len({label for label, _ in _expected(case)}) == 2
    if case == "single/kid2/30000/age@1+res@2":
        assert len(blocked) == 9


@pytest.mark.parametrize("case", ANSWERED)
def test_a_return_with_every_answer_given_computes_with_no_question_and_no_block(case: str) -> None:
    run = _run(case)
    assert [rule for rule in run["blocked_rules"] if rule not in {
        "ctc.spouse-ssn-or-itin-effective:DEPENDENCY_ABSENT",
        "odc.spouse-tin-effective:DEPENDENCY_ABSENT",
    }] == []
    assert all(row["disposition"] != "blocked" for row in run["lines"].values())
