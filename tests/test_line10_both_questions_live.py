"""Track 1 through live_coordinate_run and the saved page."""

from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests import evidence_loader
from tools import recorded_replay as rr
from tools.sale_amounts_migration import migrate_recorded_acts

P0 = (
    Path(__file__).resolve().parents[1]
    / "docs/phases/engine-breadth/milestones/line10-both-questions-evidence/census.py"
)
P = "tax.us.2025."
LINE10 = P + "rule.schedule1-line10"
SECTION = "line-sch1-10"
ABSENCE = P + "schedule1-part1-scope.no-sch1-line3-business"
FAMILY = P + "f1099k"
UNEMPLOYMENT = P + "f1099g.1"
UNRESOLVED = FAMILY + ".unresolved"
K_QUESTION = FAMILY + ".source-closure"
UNRESOLVED_REASON = "The question regarding exclusive personal use has no current answer."
EMPTY = "synthetic/base/empty-withheld"
STUDENT_LOAN = "synthetic/student-loan/empty-withheld"
SLI_QUESTION = P + "f1098e.1.source-closure"


@cache
def _starts() -> dict[str, rr.Acts]:
    census = evidence_loader.load(P0, "line10_live_census")
    core = rr.resolve_core("v121")
    return dict(census.targeted_starts(core) + census.prior_starts(core))


@cache
def _saved(core: str, case: str) -> dict[str, Any]:
    saved = rr.saved_output(core, _starts()[case], "demo.line10-both-questions.live")
    assert saved["outcome"] == "success"
    return saved


def _row(saved: dict[str, Any], rule: str) -> dict[str, Any]:
    row, = (row for row in saved["report"]["dispositions"] if row["artifact_id"] == rule)
    return dict(row)


def _missing(saved: dict[str, Any], rule: str = LINE10, *, code: str = "DEPENDENCY_ABSENT") -> list[str]:
    row = _row(saved, rule)
    assert row["disposition"] == "blocked"
    assert row["code"] == code
    return list(row["missing"])


def _resolved(saved: dict[str, Any], section_id: str) -> dict[str, Any]:
    section, = (section for section in saved["model"]["sections"] if section["id"] == section_id)
    return dict(section["resolved"])


def _questions(saved: dict[str, Any], section_id: str = SECTION) -> set[str]:
    groups = {group["id"]: group for group in saved["model"]["questionGroups"]}
    resolved = _resolved(saved, section_id)
    assert resolved["disposition"] == "blocked"
    return {
        groups[ref["groupId"]]["answerTarget"]["factTypeId"]
        for ref in resolved.get("questionRefs", [])
        if any(scope["status"] == "unanswered" for scope in ref["scopes"])
    }


def _sentences(saved: dict[str, Any]) -> set[str]:
    return {reason["sentence"] for reason in _resolved(saved, SECTION).get("reasons", [])}


@pytest.mark.parametrize("state", ["none-open", "open", "unresolved-open"])
def test_line10_asks_both_questions_with_open_1099k_family(state: str) -> None:
    case = f"targeted/{state}/one-withheld"
    old, new = (_saved(core, case) for core in ("v121", "v122"))
    assert _missing(old) == [ABSENCE]
    assert _missing(new) == [ABSENCE, FAMILY]
    assert _questions(old) == {ABSENCE}
    assert _questions(new) == {ABSENCE, K_QUESTION}
    assert (UNRESOLVED_REASON in _sentences(old)) == (state == "unresolved-open")
    assert (UNRESOLVED_REASON in _sentences(new)) == (state == "unresolved-open")


def test_empty_start_names_both_closures_in_declaration_order() -> None:
    old, new = (_saved(core, EMPTY) for core in ("v121", "v122"))
    old_missing = _missing(old)
    assert old_missing[0] == P + "schedule1.line7-unemployment"
    assert UNEMPLOYMENT not in old_missing and FAMILY not in old_missing
    assert _missing(new) == [*old_missing, UNEMPLOYMENT, FAMILY]
    assert {ABSENCE, UNEMPLOYMENT + ".source-closure"} <= _questions(old)
    assert K_QUESTION not in _questions(old)
    assert _questions(new) == _questions(old) | {K_QUESTION}
    for saved in (old, new):
        assert sum(group["answerTarget"]["factTypeId"] == K_QUESTION
                   for group in saved["model"]["questionGroups"]) == 1


@pytest.mark.parametrize("core", ["v121", "v122"])
@pytest.mark.parametrize("state", ["none", "resolved", "unresolved"])
def test_confirmed_family_leaves_only_the_absence_input_on_the_row(core: str, state: str) -> None:
    saved = _saved(core, f"targeted/{state}/one-withheld")
    assert _missing(saved) == [ABSENCE]
    assert _questions(saved) == {ABSENCE}
    assert (UNRESOLVED_REASON in _sentences(saved)) == (state == "unresolved")


@pytest.mark.parametrize("core", ["v121", "v122"])
def test_unresolved_statement_requires_a_true_absence_guard(core: str) -> None:
    no = _saved(core, "targeted/unresolved/one-no")
    yes = _saved(core, "targeted/unresolved/answered")
    assert _row(no, LINE10)["disposition"] == "inapplicable"
    assert _resolved(no, SECTION)["disposition"] == "guard_inapplicable"
    assert _missing(yes) == [UNRESOLVED]
    assert UNRESOLVED_REASON in _sentences(yes)


@pytest.mark.parametrize("core", ["v121", "v122"])
@pytest.mark.parametrize("answer", ["answered", "one-no"])
def test_open_family_is_needed_for_either_absence_answer(core: str, answer: str) -> None:
    saved = _saved(core, f"targeted/open/{answer}")
    assert _missing(saved, code="SOURCE_SET_UNCLOSED") == [FAMILY]
    assert _questions(saved) == {K_QUESTION}


def test_sale_subtotal_names_the_closure_linked_on_schedule_d_line3() -> None:
    family = P + "f8949.no1099b-st"
    rule = P + "rule.f8949-no1099b-st-proceeds-subtotal"
    question = P + "f8949.no1099b-sold.source-closure"
    old, new = (_saved(core, EMPTY) for core in ("v121", "v122"))
    assert _missing(old, rule) == [family + ".member-validation"]
    assert _missing(new, rule) == [family + ".member-validation", family]
    assert _questions(old, "line-3-h") == _questions(new, "line-3-h") == {question}


@pytest.mark.parametrize("state", ["unresolved", "unresolved-open"])
def test_line10_preserves_closure_links_with_all_absence_answers_yes(state: str) -> None:
    census = evidence_loader.load(P0, "line10_live_census")
    acts = [
        act for act in _starts()[f"targeted/{state}/answered"]
        if census.ft(act) != UNEMPLOYMENT + ".source-closure"
    ]
    old, new = (rr.saved_output(core, acts, "demo.line10.open-unemployment") for core in ("v121", "v122"))
    assert old["outcome"] == new["outcome"] == "success"
    old_missing = _missing(old)
    new_missing = _missing(new)
    assert new_missing[:len(old_missing)] == old_missing
    assert UNRESOLVED not in new_missing
    assert UNRESOLVED_REASON in _sentences(new)
    expected = {UNEMPLOYMENT + ".source-closure"}
    assert expected <= _questions(old)
    assert _questions(old) <= _questions(new)
    if state == "unresolved-open":
        assert expected | {K_QUESTION} <= _questions(new)


def test_covered_wash_sale_keeps_the_original_subtotal_and_admission_codes() -> None:
    h = rr._get_harness()
    acts = h.sale(
        h.opened(), "w", "st", proceeds=1000, basis=2000, wash=20,
        tag="demo.line10.covered-wash-basis-unreported", basis_reported_to_irs="no",
    )
    acts = migrate_recorded_acts(h.answer(acts, **h.honest({"w"}, loss=True, new_questions=False)))
    old, new = (rr.saved_output(core, acts, "demo.line10.covered-wash") for core in ("v121", "v122"))
    assert old["outcome"] == new["outcome"] == "success"
    rules = [
        *(P + f"rule.f1099b-covered-w-st-{column}-subtotal" for column in ("proceeds", "basis", "adjustment")),
        P + "rule.f1099b.covered-w-st-txn.admission-check",
    ]
    for rule in rules:
        missing = _missing(old, rule)
        assert _missing(new, rule) == [*missing, P + "f1099b.covered-w-st"]


def test_student_loan_closure_is_a_new_page_question_with_one_card() -> None:
    old, new = (_saved(core, STUDENT_LOAN) for core in ("v121", "v122"))
    rule = P + "rule.sli-worksheet"
    assert _missing(new, rule) == [*_missing(old, rule), P + "f1098e.1"]
    old_groups, new_groups = (saved["model"]["questionGroups"] for saved in (old, new))
    assert all(group["answerTarget"]["factTypeId"] != SLI_QUESTION for group in old_groups)
    assert sum(group["answerTarget"]["factTypeId"] == SLI_QUESTION for group in new_groups) == 1
    assert SLI_QUESTION in _questions(new, "line-11a")
