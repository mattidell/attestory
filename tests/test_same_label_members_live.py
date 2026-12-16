"""Members with the same recorded label each get their question, told apart by entry order (ADR 0087, 0090).

The same-label-members probe supplies synthetic acts for the current core.
Members share one recorded label ("Demo Sam") by case; each case leaves answers
out of named members' records. Every blocked line that shows a member reason
must show one per missing answer, each labelled with the recorded label. A label
shared within the member's kind carries the member's place in entry order
(``memberOrdinal``); one person's questions sit together. Each live return took several seconds in CI.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from tests import core_v1, evidence_loader
from tests.helpers.current_core_upgrade import finish
from tests.helpers.saved_projection import saved_projection

pytestmark = pytest.mark.live
REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/same-label-members-evidence"


@lru_cache(maxsize=1)
def _probe() -> Any:
    path = EVIDENCE / "probe.py"
    return evidence_loader.load(path, "slm_t1_live_probe")


def _run(case: str) -> dict[str, Any]:
    acts = _probe().build(case, core_v1.CONTENT)
    run_id = "demo.same-label"
    model, _ = saved_projection(finish(acts, note=run_id), run_id, subject_id=_probe().h.ccr.USER)
    assert not model["questionGroups"]
    reasons = {}
    for section in model["sections"]:
        row = section["resolved"]
        if row["disposition"] == "blocked":
            assert not row.get("questionRefs")
            assert row.get("reasons"), section["id"]
            reasons[section["id"]] = [
                (r.get("memberLabel", ""), r.get("memberOrdinal", 0), r["sentence"]) for r in row["reasons"]
            ]
    return reasons


def _expected_labels(case: str) -> tuple[Counter[str], int]:
    """Member labels, one per left-out answer, and how many distinct answers are left out."""
    probe = _probe()
    _, roster, letters, removed = case.split("/")
    children, parents = probe.members(roster)
    label_of = dict(zip([*children, *parents], (probe.LABELS[letter] for letter in letters)))
    parts = [part.split("@") for part in removed.split("+")]
    return Counter(label_of[probe.member_name(where)] for _, where in parts), len({short for short, _ in parts})


def _expected_members(case: str) -> list[tuple[str, int]]:
    """(label, ordinal) for each left-out answer, sorted as the page groups them; 0 is no ordinal."""
    probe = _probe()
    _, roster, letters, removed = case.split("/")
    children, parents = probe.members(roster)
    order = [*children, *parents]
    label_of = dict(zip(order, (probe.LABELS[letter] for letter in letters)))

    def ordinal(member: str) -> int:
        peers = [m for m in order if label_of[m] == label_of[member] and (m in children) == (member in children)]
        return peers.index(member) + 1 if len(peers) > 1 else 0

    members = [probe.member_name(part.split("@")[1]) for part in removed.split("+")]
    return sorted((label_of[m], ordinal(m)) for m in members)


SAME_LABEL = (
    "single/kid2/AA/age@1+age@2",
    "single/kid2/AA/res@1+res@2",
    "single/kid2/AA/age@1+res@2",
    "single/kid2/AA/u17@1+u17@2",
    "single/kid2/AA/dtb-another@1+dtb-another@2",
    "mfj/kid2/AA/age@1+age@2",
    "single/kid2/AA/age@1",
    "single/kid2/AA/age@2",
    "single/kid3/AAA/age@1+age@2+age@3",
    "single/kid3/AAA/age@1+res@3",
    "single/kid3/AAA/age@3",
    "single/kid3/AAB/age@1+age@2+age@3",
    "single/kid3/ABA/age@3",
    "single/odckid2/AA/odc-tin@1+odc-tin@2",
    "single/parent2/AA/rel-tin@p1+rel-tin@p2",
    "single/parent2/AA/rel-tin@p1+rel-citizen@p2",
    "single/parent2/AA/rel-tin@p2",
)
CONTROLS = (
    "single/kid2/AB/age@1+age@2",
    "single/parent2/AB/rel-tin@p1+rel-tin@p2",
)


@pytest.mark.parametrize("case", SAME_LABEL + CONTROLS)
def test_each_member_missing_an_answer_gets_its_own_reason(case: str) -> None:
    run = _run(case)
    labels, distinct = _expected_labels(case)
    lines = {line: [r for r in said if r[0]] for line, said in run.items()}
    lines = {line: said for line, said in lines.items() if said}
    assert lines, "no line shows a member reason"
    for line, said in lines.items():
        assert Counter(label for label, _, _ in said) == labels, (line, said)
        assert len({sentence for _, _, sentence in said}) == distinct, (line, said)
        assert [(label, ordinal) for label, ordinal, _ in said] == _expected_members(case), (line, said)
        # One person's questions sit together: label, then ordinal, then sentence.
        assert said == sorted(said), (line, said)


def test_a_child_and_a_parent_sharing_a_label_keep_their_own_questions() -> None:
    run = _run("single/kidpar/AA/age@1+rel-tin@p1")
    said = {tuple(r) for rows in run.values() for r in rows if r[0]}
    assert {label for label, _, _ in said} == {"Demo Sam"}
    assert len({sentence for _, _, sentence in said}) == 2
    # A child and a parent are different kinds: neither carries an ordinal.
    assert {ordinal for _, ordinal, _ in said} == {0}
