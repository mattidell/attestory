"""What choosing a filing status still asks.

Choosing head of household or qualifying surviving spouse says the person meets its
tests. The page asks about them only when nobody on record could qualify the person, or
an answer says otherwise. Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

HOH, QSS, MFS = "head_of_household", "qualifying_surviving_spouse", "married_filing_separately"
ASKS = {HOH: "You chose head of household.", QSS: "You chose qualifying surviving spouse."}
FACT = {HOH: "hoh.tests-met", QSS: "qss.tests-met"}
DEDUCTION = {HOH: 23625, QSS: 31500, MFS: 15750}
SEPARATED, MARRIED = "eic.separated-spouse", "eic.married-taxpayer"
DEPENDENT = {"over-half-support": "yes", "gross-income-under-limit": "yes"}


def _run(
    status: str, answers: dict[str, Any] | None = None, *, child: dict[str, str] | None = None, second: dict[str, str] | None = None,
    relative: dict[str, str] | None = None, other: dict[str, str] | None = None, listed: str = "yes",
    benefits: int = 0, wages: int = 20000,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """The saved lines, and the start of every sentence shown on a blocked one."""
    r = Return()
    _wages(r, wages, 1000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    for name, facts in (("Child", child), ("Second Child", second)):
        if facts is None:
            continue
        keys = {"child": r.entity(name.replace(" ", "-").lower(), "eic-child", f"Demo {name}")}
        r.member("eic.child-roster", "eic.child.relationship", keys, listed)
        r.answer("birth-date.child", "2015-03-03", keys)
        for fact, value in facts.items():
            r.answer(fact, value, keys)
    for name, facts in (("Parent", relative), ("Cousin", other)):
        if facts is None:
            continue
        keys = {"dependent": r.entity(name.lower(), "odc-dependent", f"Demo {name}")}
        r.member("odc.relative-roster", "odc.dependent.other-dependent-box", keys, listed)
        for fact, value in facts.items():
            r.answer(f"odc.dependent.{fact}", value, keys)
    if benefits:
        keys = {"statement": r.entity("ssa", "ssa1099-statement", "Demo SSA-1099")}
        boxes = {"box3-benefits-paid": benefits, "box4-repayment": 0, "box6-withholding": 0,
                 "recipient": "taxpayer", "statement-kind": "ssa-1099", "lump-sum-election": False}
        for box, amount in boxes.items():
            r.answer(f"ssa1099.{box}", amount, keys)
        r.member("ssa1099.benefits", "ssa1099.box5-net-benefits", keys, benefits)
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    lines = {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}
    return lines, {reason["sentence"].partition(".")[0] + "." for resolved in lines.values()
                   for reason in resolved.get("reasons", ())}


def _sentences(lines: dict[str, dict[str, Any]]) -> set[str]:
    return {reason["sentence"] for resolved in lines.values() for reason in resolved.get("reasons", ())}


@pytest.mark.parametrize("status", [HOH, QSS])
def test_a_listed_child_settles_the_status(status: str) -> None:
    lines, says = _run(status, child={})
    assert says == set()
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[status]
    # The earned income credit doesn't ask whether they are married; it is assumed they aren't.
    assert lines["form1040.line-27a"]["value"] > 0


def test_a_dependent_relative_settles_head_of_household_only() -> None:
    lines, says = _run(HOH, relative=DEPENDENT)
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[HOH] and says == set()
    lines, says = _run(QSS, relative=DEPENDENT)
    assert "value" not in lines["form1040.line-12e"] and ASKS[QSS] in says


@pytest.mark.parametrize("status", [HOH, QSS])
def test_with_nobody_listed_the_tests_are_asked(status: str) -> None:
    lines, says = _run(status)
    assert "value" not in lines["form1040.line-12e"] and says == {ASKS[status]}
    lines, says = _run(status, {FACT[status]: "yes"})
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[status] and says == set()


@pytest.mark.parametrize("away", ["eic.child.residency", "ctc.child.lived-with-you"])
@pytest.mark.parametrize("status", [HOH, QSS])
def test_a_child_who_lived_somewhere_else_brings_the_question_back(status: str, away: str) -> None:
    lines, says = _run(status, child={away: "no"})
    assert "value" not in lines["form1040.line-12e"] and ASKS[status] in says


@pytest.mark.parametrize("someone", [{"child": {}}, {"relative": DEPENDENT}], ids=["child", "relative"])
def test_someone_listed_but_not_counted_settles_nothing(someone: dict[str, Any]) -> None:
    lines, says = _run(HOH, listed="no", **someone)
    assert "value" not in lines["form1040.line-12e"] and ASKS[HOH] in says


@pytest.mark.parametrize("test", sorted(DEPENDENT))
def test_a_relative_who_fails_a_test_is_named_by_that_test(test: str) -> None:
    lines, _ = _run(HOH, relative={**DEPENDENT, test: "no"})
    (named,) = (reason for reason in lines["form1040.line-24"]["reasons"] if "memberLabel" in reason)
    assert named["memberLabel"] == "Demo Parent"
    assert ("over half" in named["sentence"]) == (test == "over-half-support")
    (asked,) = lines["form1040.line-12e"]["reasons"]
    assert asked["sentence"].startswith(ASKS[HOH])


@pytest.mark.parametrize("other", [{**DEPENDENT, "over-half-support": "no"}, {}, {"over-half-support": "yes"}],
                         ids=["fails", "unanswered", "half-answered"])
@pytest.mark.parametrize("first", [True, False])
def test_one_dependent_relative_is_enough_beside_one_who_is_not(other: dict[str, str], first: bool) -> None:
    pair = {"relative": DEPENDENT, "other": other} if first else {"relative": other, "other": DEPENDENT}
    lines = _run(HOH, **pair)[0]  # type: ignore[arg-type]
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[HOH]


def test_without_assumptions_one_dependent_relative_is_still_enough() -> None:
    """A test that waits for an answer about one relative says nothing about another."""
    r = Return()
    r.answer("filing-status", HOH)
    ordinary = {test: "yes" for test in ("relationship", "not-qualifying-child", "tin", "citizen-or-resident", "not-joint-return")}
    for name, facts in (("Parent", {**ordinary, **DEPENDENT}), ("Cousin", DEPENDENT)):
        keys = {"dependent": r.entity(name.lower(), "odc-dependent", f"Demo {name}")}
        r.member("odc.relative-roster", "odc.dependent.other-dependent-box", keys, "yes")
        for fact, value in facts.items():
            r.answer(f"odc.dependent.{fact}", value, keys)
    saved = ro.run_saved(ro.materialize(r.person()))  # the reference settings assume little
    assert saved["outcome"] == "success", saved
    results = {finding["symbol"].removeprefix(P): finding["value"] for finding in saved["findings"].values() if "symbol" in finding}
    assert int(results["filing-status.someone-qualifies-head-of-household"]) == 1


@pytest.mark.parametrize("result", ["tests-a-met", "tests-b-met"])
def test_a_worked_out_result_about_a_relative_cannot_be_recorded(result: str) -> None:
    r = Return()
    keys = {"dependent": r.entity("parent", "odc-dependent", "Demo Parent")}
    r.member("odc.relative-roster", "odc.dependent.other-dependent-box", keys, "yes")
    r.answer(f"odc.dependent.{result}", 1, keys)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "error" and result in saved["message"]


def test_an_unanswered_relative_is_asked_about_first() -> None:
    """The status waits for the relative, not for the person, unless they have already answered."""
    lines, says = _run(HOH, relative={})
    assert "value" not in lines["form1040.line-12e"] and ASKS[HOH] not in says
    assert {reason["memberLabel"] for reason in lines["form1040.line-12e"]["reasons"]} == {"Demo Parent"}
    assert _run(HOH, {FACT[HOH]: "yes"}, relative={})[0]["form1040.line-12e"].get("value") == DEDUCTION[HOH]


def test_a_dependent_relative_is_enough_beside_a_child_who_lived_elsewhere() -> None:
    lines, says = _run(HOH, child={"ctc.child.lived-with-you": "no"}, relative=DEPENDENT)
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[HOH] and ASKS[HOH] not in says


def test_a_married_head_of_household_still_answers_the_credits_own_question() -> None:
    """Head of household can treat a married person as unmarried; the earned income credit doesn't."""
    lines, says = _run(HOH, {MARRIED: "yes"}, child={})
    assert "value" not in lines["form1040.line-27a"] and any("Did you live apart from your spouse" in s for s in _sentences(lines))
    assert _run(HOH, {MARRIED: "yes", SEPARATED: "yes"}, child={})[0]["form1040.line-27a"]["value"] > 0


def test_without_a_child_a_married_head_of_household_gets_no_credit() -> None:
    credit = {answer: _run(HOH, {FACT[HOH]: "yes", MARRIED: answer}, wages=7000)[0]["form1040.line-27a"]["value"] for answer in ("yes", "no")}
    assert credit == {"yes": 0, "no": 537}
    assert _run(HOH, {FACT[HOH]: "yes"}, wages=7000)[0]["form1040.line-27a"]["value"] == 537


def test_without_a_child_an_answer_about_sharing_a_home_asks_whether_they_are_married() -> None:
    lines, says = _run(HOH, {FACT[HOH]: "yes", SEPARATED: "no"}, wages=7000)
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[HOH] and "value" not in lines["form1040.line-27a"]
    assert any("Were you still married at the end of 2025?" in s for s in _sentences(lines))


def test_a_surviving_spouse_is_not_asked_because_of_the_credits_question() -> None:
    lines, says = _run(QSS, {SEPARATED: "no"}, child={})
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[QSS] and says == set()


def test_one_child_at_home_is_enough() -> None:
    lines, says = _run(HOH, child={"ctc.child.lived-with-you": "no"}, second={})
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[HOH] and ASKS[HOH] not in says


@pytest.mark.parametrize("status", [HOH, QSS])
def test_a_no_stops_the_status_and_says_so(status: str) -> None:
    lines, _ = _run(status, {FACT[status]: "no"}, child={})
    asked, told = (reason["sentence"] for reason in lines["form1040.line-12e"]["reasons"])
    assert asked.startswith(ASKS[status]) and told.startswith("You said the")


def test_an_unmarried_persons_answer_about_living_apart_does_not_matter() -> None:
    lines, says = _run(HOH, {MARRIED: "no", SEPARATED: "no"}, child={})
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[HOH] and says == set()
    assert lines["form1040.line-27a"]["value"] == _run(HOH, child={})[0]["form1040.line-27a"]["value"] > 0


def test_sharing_a_home_with_a_spouse_brings_the_head_of_household_question_back() -> None:
    lines, says = _run(HOH, {SEPARATED: "no"}, child={})
    assert "value" not in lines["form1040.line-12e"] and ASKS[HOH] in says
    # Saying both leaves the earned income credit open rather than choosing between them.
    lines, _ = _run(HOH, {SEPARATED: "no", FACT[HOH]: "yes"}, child={})
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[HOH] and "value" not in lines["form1040.line-27a"]


def test_a_separate_return_is_asked_about_the_spouse_only_when_it_matters() -> None:
    lines, says = _run(MFS)
    assert says == set() and lines["form1040.line-12e"].get("value") == DEDUCTION[MFS]
    assert lines["form1040.line-6d"]["disposition"] == "guard_inapplicable"
    lines, says = _run(MFS, benefits=20000)
    assert says == {"If you are married filing separately, did you live apart from your spouse for all of 2025?."}
    lines, _ = _run(MFS, {"mfs-lived-apart-all-year": "yes"}, benefits=20000)
    assert lines["form1040.line-6d"]["disposition"].startswith("published")


def test_a_separate_return_counts_the_spouses_boxes_only_when_the_person_says_so() -> None:
    born: dict[str, Any] = {"birth-date.spouse": "1950-01-01"}
    assert _run(MFS, born)[0]["form1040.line-12e"].get("value") == DEDUCTION[MFS]
    said = {**born, "standard-deduction.spouse-separate-condition": True}
    assert _run(MFS, said)[0]["form1040.line-12e"].get("value") == DEDUCTION[MFS] + 1600


APART_ALL_YEAR = "mfs-lived-apart-all-year"


def test_living_apart_all_year_answers_the_credits_question_too() -> None:
    line = _run(MFS, {APART_ALL_YEAR: "yes"}, child={})[0]["form1040.line-27a"]
    assert line["value"] == _run(MFS, {SEPARATED: "yes"}, child={})[0]["form1040.line-27a"]["value"] > 0


def test_a_no_to_living_apart_all_year_still_asks_about_the_last_six_months() -> None:
    line = _run(MFS, {APART_ALL_YEAR: "no"}, child={})[0]["form1040.line-27a"]
    assert line["disposition"] == "blocked" and "Did you live apart from your spouse in one of these two ways?" in str(line)
    assert _run(MFS, {APART_ALL_YEAR: "no", SEPARATED: "yes"}, child={})[0]["form1040.line-27a"]["value"] > 0


def test_living_apart_all_year_and_not_the_last_six_months_disagree() -> None:
    line = _run(MFS, {APART_ALL_YEAR: "yes", SEPARATED: "no"}, child={})[0]["form1040.line-27a"]
    assert line["disposition"] == "blocked" and "can't all be right" in str(line)


def test_an_all_year_answer_left_from_a_separate_return_does_not_count_for_another_status() -> None:
    said = {MARRIED: "yes", FACT[HOH]: "yes"}
    before = _run(HOH, said, child={})[0]["form1040.line-27a"]
    assert before["disposition"] == "blocked"
    assert _run(HOH, {**said, APART_ALL_YEAR: "yes"}, child={})[0]["form1040.line-27a"] == before
