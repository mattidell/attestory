"""What choosing a filing status still asks.

Choosing head of household or qualifying surviving spouse says the person meets its
tests. The page asks about them only when nobody on record could qualify the person, or
an answer says otherwise. Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

HOH, QSS, MFS = "head_of_household", "qualifying_surviving_spouse", "married_filing_separately"
ASKS = {HOH: "You chose head of household.", QSS: "You chose qualifying surviving spouse."}
FACT = {HOH: "hoh.tests-met", QSS: "qss.tests-met"}
DEDUCTION = {HOH: 23625, QSS: 31500, MFS: 15750}
SEPARATED = "eic.separated-spouse"


def _run(
    status: str, answers: dict[str, Any] | None = None, *, child: dict[str, str] | None = None, second: dict[str, str] | None = None,
    relative: bool = False,
    benefits: int = 0, wages: int = 20000,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """The saved lines, and the start of every sentence shown on a blocked one."""
    r = Return()
    _wages(r, wages, 1000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    for name, facts in (("Child", child), ("Second Child", second)):
        if facts is None:
            continue
        keys = {"child": r.entity(name.replace(" ", "-").lower(), "eic-child", f"Demo {name}")}
        r.member("eic.child-roster", "eic.child.relationship", keys, "yes")
        r.answer("birth-date.child", "2015-03-03", keys)
        for fact, value in facts.items():
            r.answer(fact, value, keys)
    if relative:
        keys = {"dependent": r.entity("relative", "odc-dependent", "Demo Parent")}
        r.member("odc.relative-roster", "odc.dependent.other-dependent-box", keys, "yes")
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


@pytest.mark.parametrize("status", [HOH, QSS])
def test_a_listed_child_settles_the_status(status: str) -> None:
    lines, says = _run(status, child={})
    assert says == set()
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[status]
    # The earned income credit's own question about a separated spouse follows too.
    assert lines["form1040.line-27a"]["value"] > 0


def test_a_listed_relative_settles_head_of_household_only() -> None:
    assert _run(HOH, relative=True)[0]["form1040.line-12e"].get("value") == DEDUCTION[HOH]
    lines, says = _run(QSS, relative=True)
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


def test_one_child_at_home_is_enough() -> None:
    lines, says = _run(HOH, child={"ctc.child.lived-with-you": "no"}, second={})
    assert lines["form1040.line-12e"].get("value") == DEDUCTION[HOH] and ASKS[HOH] not in says


@pytest.mark.parametrize("status", [HOH, QSS])
def test_a_no_stops_the_status_and_says_so(status: str) -> None:
    lines, _ = _run(status, {FACT[status]: "no"}, child={})
    asked, told = (reason["sentence"] for reason in lines["form1040.line-12e"]["reasons"])
    assert asked.startswith(ASKS[status]) and told.startswith("You said the")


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


def test_a_spouse_with_no_income_still_adds_their_boxes_on_a_separate_return() -> None:
    answers = {"standard-deduction.spouse-separate-condition": True, "birth-date.spouse": "1950-01-01"}
    assert _run(MFS, answers)[0]["form1040.line-12e"].get("value") == DEDUCTION[MFS] + 1600
