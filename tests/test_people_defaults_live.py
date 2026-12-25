"""Witness assumed answers about a child and the filer through the real run and page.

One wages return that lists one or two children and leaves every ordinary answer
about them unrecorded. The rule-slice cases are in ``test_credits_layered_slice``.
"""

from __future__ import annotations

from typing import Any

import pytest

from packages.derivation.projection import compute_derivation_currency
from packages.kernel.currency import compute_currency
from packages.kernel.findings import project
from packages.tax.loader import tax_registry
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

LIVED = "ctc.child.lived-with-you"
CLAIMABLE = "standard-deduction.can-be-claimed-as-dependent"


def _return(kids: int = 1) -> tuple[Return, list[dict[str, str]]]:
    r = Return()
    _wages(r, 62000, 6100)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("taxpayer-over-65", False)
    r.answer("eic.taxpayer-valid-ssn", "yes")
    children = []
    for i in range(1, kids + 1):
        child = {"child": r.entity(f"child-{i}", "eic-child", f"Demo Child {i}")}
        r.member("eic.child-roster", "eic.child.relationship", child, "yes")
        r.answer("ctc.child.under-17", "yes", child)
        r.answer("eic.child.ssn", "yes", child)
        children.append(child)
    return r, children


def _acts(r: Return) -> list[dict[str, Any]]:
    return ro.materialize(r.person(), record_settings=False)


def _run(r: Return) -> dict[str, Any]:
    saved = ro.run_saved(_acts(r))
    assert saved["outcome"] == "success", saved
    return saved


def _line(saved: dict[str, Any], field: str) -> dict[str, Any]:
    return next(s["resolved"] for s in saved["model"]["sections"]
                if (s.get("field") or {}).get("id") == f"{P}form1040.{field}")


def _default(saved: dict[str, Any], fact: str, child: dict[str, str] | None = None) -> dict[str, Any]:
    name = P + fact + (f"|child={child['child']},tax-year=2025" if child else "")
    return next(f for f in saved["findings"].values() if f.get("resolved_input", {}).get("fact_id") == name)


def test_the_credit_rests_on_a_named_assumption_about_each_child() -> None:
    r, children = _return(kids=2)
    saved = _run(r)
    assert _line(saved, "line-19")["value"] == 4400
    for child in children:
        node = saved["model"]["assumptionTree"]["nodes"][_default(saved, LIVED, child)["id"]]
        assert {"name": "child", "value": child["child"]} in node["subjectKeys"]
        assert [item["value"] for item in node["assumed"]] == ["yes"]


def test_answering_replaces_the_assumption_and_what_rested_on_it() -> None:
    r, children = _return(kids=2)
    saved = _run(r)
    ids = {f"{fact}:{i}": _default(saved, fact, child)["id"]
           for i, child in enumerate(children) for fact in (LIVED, "ctc.child.citizen-or-resident")}
    ids["claimable"] = _default(saved, CLAIMABLE)["id"]
    line_19 = _line(saved, "line-19")["act"]["finding"]["id"]

    def displaced() -> set[str]:
        state = project(tuple(_acts(r)), tax_registry())
        found = compute_derivation_currency(compute_currency(state), saved["findings"], state).displaced_derived_ids
        return {name for name, finding_id in {**ids, "line-19": line_19}.items() if finding_id in found}

    assert displaced() == set()
    r.answer(LIVED, "yes", children[0])
    assert displaced() == {f"{LIVED}:0", "line-19"}
    r.answer(CLAIMABLE, "no")
    assert displaced() == {f"{LIVED}:0", "claimable", "line-19"}


def test_a_filer_someone_can_claim_is_told_that_is_why_there_is_no_credit() -> None:
    r, _ = _return()
    r.answer(CLAIMABLE, "yes")
    line = _line(_run(r), "line-19")
    assert line["disposition"] == "blocked"
    assert any("claim you" in reason["sentence"] for reason in line["reasons"]), line["reasons"]


def _asked(saved: dict[str, Any], *lines: str) -> set[tuple[str | None, str]]:
    return {(reason.get("memberLabel"), reason["sentence"].partition("?")[0])
            for line in lines for reason in _line(saved, line).get("reasons", ())}


def _dated(child_facts: dict[str, str], *, born: str | None = "1985-06-15", status: str = "single") -> dict[str, Any]:
    r = Return()
    _wages(r, 20000, 1000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    if born is not None:
        r.answer("birth-date.taxpayer", born)
    child = {"child": r.entity("child-1", "eic-child", "Demo Child 1")}
    r.member("eic.child-roster", "eic.child.relationship", child, "yes")
    for fact, value in child_facts.items():
        r.answer(fact, value, child)
    return _run(r)


def test_two_birth_dates_are_enough_for_both_child_credits() -> None:
    saved = _dated({"birth-date.child": "2015-03-01"})
    assert [_line(saved, line)["value"] for line in ("line-19", "line-27a", "line-28")] == [428, 4328, 1700]


def test_a_missing_age_is_asked_as_a_date_of_birth() -> None:
    assert _asked(_dated({}), "line-19", "line-27a") == {("Demo Child 1", "What is this child's date of birth")}
    assert _asked(_dated({"birth-date.child": "2015-03-01"}, born=None), "line-12e") == {(None, "What is your date of birth")}
    joint = _dated({"birth-date.child": "2015-03-01"}, status="married_filing_jointly")
    assert _asked(joint, "line-12e") == {(None, "What is your spouse's date of birth")}


def test_an_older_child_is_asked_about_what_a_birth_date_does_not_say() -> None:
    asked = _asked(_dated({"birth-date.child": "2005-03-01"}), "line-27a")
    assert asked == {("Demo Child 1", "Does this child meet the age test for a qualifying child")}


def test_an_answer_against_the_birth_date_shows_both_questions() -> None:
    saved = _dated({"birth-date.child": "2015-03-01", "eic.child.age": "no"})
    assert _asked(saved, "line-27a") == {
        ("Demo Child 1", "What is this child's date of birth"),
        ("Demo Child 1", "Does this child meet the age test for a qualifying child"),
    }
    r = Return()
    _wages(r, 20000, 1000)
    for fact, value in (("filing-status", "single"), ("birth-date.taxpayer", "1985-06-15"), ("taxpayer-over-65", True)):
        r.answer(fact, value)
    r.answer("rounding.convention", "half_up", prefix="")
    assert _asked(_run(r), "line-12e") == {
        (None, "What is your date of birth"), (None, "Were you born before January 2, 1961"),
    }


def test_a_claim_for_a_grown_child_shows_the_claim_and_the_age_answer() -> None:
    grown = {"birth-date.child": "1995-03-01", "eic.child.age": "no"}
    asked = _asked(_dated({**grown, "ctc.child.claimed-as-dependent": "yes"}), "line-19")
    assert asked == {("Demo Child 1", "Do you claim this child as your dependent on your 2025 return"),
                     ("Demo Child 1", "Does this child meet the age test for a qualifying child")}
    assert _line(_dated(grown), "line-19")["value"] == 0
