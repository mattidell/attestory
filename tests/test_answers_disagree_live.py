"""Answers that can't all be right: caught when one is recorded, and named on the lines they stop.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from functools import cache
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.presentation.questions.closure_walk import ANSWERS_DISAGREE_SENTENCE
from packages.derivation.supersession import AdoptedPackage, preview_supersession
from tests import core_v1
from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return
from tools.package_successor import load_corpus

pytestmark = pytest.mark.live

Answers = tuple[tuple[str, Any], ...]
NO_NUMBER, FOR_WORK, FOR_EIC = "odc.taxpayer-tin", "senior-deduction.taxpayer-valid-ssn", "eic.taxpayer-valid-ssn"
SPOUSE_NONE, SPOUSE_EIC = "odc.spouse-tin", "eic.spouse-valid-ssn"


def _return(answers: Answers, status: str = "single", *, wages: int = 90000, child_listed: bool = True,
            born: str = "1985-06-15") -> Return:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, wages)
    r.member("w2-box2", "w2.box2-withholding", keys, 0)
    if child_listed:
        child = {"child": r.entity("child", "eic-child", "Demo child")}
        r.member("eic.child-roster", "eic.child.relationship", child, "yes")
        r.answer("birth-date.child", "2015-06-15", child)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    r.answer("birth-date.taxpayer", born)
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", born)
    for fact, value in answers:
        r.answer(fact, value)
    return r


@cache
def _core() -> AdoptedPackage:
    schemas, package = DerivationSchemas(), core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    return AdoptedPackage(package, validate_package(package, corpus, schemas).resolved_members, schemas)


def _preview(recorded: Answers, submitted: Answers, status: str = "single", **more: Any) -> dict[str, Any]:
    acts = [dict(act) for act in ro.materialize(_return(recorded + submitted, status, **more).person(), record_settings=False)]
    first = P + submitted[0][0] + "|"
    [cut] = [i for i, act in enumerate(acts) if str((act["payload"].get("finding") or {}).get("fact_id")).startswith(first)]
    return preview_supersession(acts[:cut], _core(), acts[cut:])


@pytest.mark.parametrize(("recorded", "submitted", "replaced"), [
    (((FOR_EIC, "yes"), (FOR_WORK, "yes")), ((NO_NUMBER, "no"),), {FOR_EIC, FOR_WORK}),
    (((NO_NUMBER, "no"),), ((FOR_WORK, "yes"),), {NO_NUMBER}),
])
def test_an_answer_that_contradicts_the_record_replaces_it_once_confirmed(
    recorded: Answers, submitted: Answers, replaced: set[str],
) -> None:
    preview = _preview(recorded, submitted)
    assert {row["fact_type"]["id"].removeprefix(P) for row in preview["supersede"]} == replaced
    assert preview["not_retractable"] == []


def test_answers_that_contradict_each_other_are_not_recorded_together() -> None:
    preview = _preview((), ((NO_NUMBER, "no"), (FOR_WORK, "yes")))
    assert preview["supersede"] == [] and preview["not_retractable"]


ALL_YEAR, SEPARATED, AGE = "mfs-lived-apart-all-year", "eic.separated-spouse", "eic.age-25-under-65"


@pytest.mark.parametrize(("status", "recorded", "submitted", "replaced"), [
    ("married_filing_separately", ((ALL_YEAR, "yes"),), ((SEPARATED, "no"),), {ALL_YEAR}),
    ("married_filing_separately", ((SEPARATED, "no"),), ((ALL_YEAR, "yes"),), {SEPARATED}),
    ("head_of_household", ((ALL_YEAR, "yes"),), ((SEPARATED, "no"),), set()),
    ("single", (), ((AGE, "yes"),), {"birth-date.taxpayer"}),
    ("married_filing_jointly", (), ((AGE, "yes"),), {"birth-date.taxpayer", "birth-date.spouse"}),
])
def test_the_filing_status_is_not_replaced_when_it_only_says_which_question_applies(
    status: str, recorded: Answers, submitted: Answers, replaced: set[str],
) -> None:
    # Only someone with no child is asked their age for the credit, and these two are too old for it.
    more = {"wages": 7000, "child_listed": False, "born": "1950-06-15"} if submitted[0][0] == AGE else {"wages": 20000}
    preview = _preview(recorded, submitted, status, **more)
    assert {row["fact_type"]["id"].removeprefix(P) for row in preview["supersede"]} == replaced
    assert preview["not_retractable"] == []


def test_answers_about_living_apart_are_not_compared_when_the_credit_can_not_apply() -> None:
    preview = _preview(((ALL_YEAR, "yes"),), ((SEPARATED, "no"),), "married_filing_separately", wages=90000)
    assert preview["supersede"] == [] and preview["not_retractable"] == []


TERRITORY = "ctc.no-puerto-rico-or-4563-exclusion"


@pytest.mark.parametrize("answers", [
    ((SPOUSE_NONE, "no"), (SPOUSE_EIC, "yes")),
    # Any two of these agree.
    ((TERRITORY, "no"), ("income-exclusions.no-excluded-puerto-rico-income", "yes"), ("income-exclusions.no-form-4563", "yes")),
])
def test_a_line_that_disagreeing_answers_stop_says_so(answers: Answers) -> None:
    saved = ro.run_saved(ro.materialize(_return(answers, "married_filing_jointly").person(), record_settings=False))
    lines = {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}
    for line in ("form1040.line-19", "form.sch8812.line-14", "form1040.line-24"):
        assert lines[line].get("value") is None
        assert [reason["sentence"] for reason in lines[line]["reasons"]] == [ANSWERS_DISAGREE_SENTENCE]
    assert any("conflict" in node for node in saved["model"]["assumptionTree"]["nodes"].values())
