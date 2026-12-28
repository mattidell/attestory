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
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return
from tools.package_successor import load_corpus

pytestmark = pytest.mark.live

Answers = tuple[tuple[str, Any], ...]
NO_NUMBER, FOR_WORK, FOR_EIC = "odc.taxpayer-tin", "senior-deduction.taxpayer-valid-ssn", "eic.taxpayer-valid-ssn"
SPOUSE_NONE, SPOUSE_EIC = "odc.spouse-tin", "eic.spouse-valid-ssn"


def _return(answers: Answers, status: str = "single") -> Return:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, 90000)
    r.member("w2-box2", "w2.box2-withholding", keys, 0)
    child = {"child": r.entity("child", "eic-child", "Demo child")}
    r.member("eic.child-roster", "eic.child.relationship", child, "yes")
    r.answer("birth-date.child", "2015-06-15", child)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", "1985-06-15")
    for fact, value in answers:
        r.answer(fact, value)
    return r


@cache
def _core() -> AdoptedPackage:
    schemas, package = DerivationSchemas(), core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    return AdoptedPackage(package, validate_package(package, corpus, schemas).resolved_members, schemas)


def _preview(recorded: Answers, submitted: Answers) -> dict[str, Any]:
    acts = [dict(act) for act in ro.materialize(_return(recorded + submitted).person(), record_settings=False)]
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
