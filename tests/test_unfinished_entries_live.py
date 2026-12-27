"""An entry that was started and not finished is asked about, on every list of entries.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from packages.derivation.authorization_closure import rule_scoped_closure
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.source_authority import unfinished_entries
from packages.kernel.findings import FindingState
from tests import core_v1
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, SCOPE, Return
from tools.package_successor import load_corpus

pytestmark = pytest.mark.live

Model = dict[str, Any]
# The list, its member fact, one fact that describes an entry, the entity, and the line that reads the list.
LISTS = {
    "other-income": ("other-income.items", "other-income.item.amount", ("other-income.item.kind", "prize"),
                     ("income", "other-income"), "form1040.line-8", "How much of this income is taxable"),
    "deduction": ("schedule-a.items", "schedule-a.item.amount", ("schedule-a.item.kind", "gift-of-money"),
                  ("deduction", "itemized-deduction"), "form1040.line-12e", "How much was this deduction in 2025"),
    "student": ("form8863.student-roster", "form8863.student.tuition", ("form8863.student.scholarships", 1000),
                ("student", "college-student"), "form1040.line-29", "How much was paid in 2025 for this student's college tuition"),
    "purchase": ("form5695.purchases", "form5695.item.cost", ("form5695.item.kind", "insulation"),
                 ("purchase", "home-improvement"), "schedule3.line-5b", "How much did this energy saving improvement cost"),
    "child": ("eic.child-roster", "eic.child.relationship", ("birth-date.child", "2015-06-15"),
              ("child", "eic-child"), "form1040.line-19", "Is this child your son, daughter"),
    "relative": ("odc.relative-roster", "odc.dependent.other-dependent-box", ("odc.dependent.over-half-support", "yes"),
                 ("dependent", "odc-dependent"), "form1040.line-19", "Do you claim this person as a dependent"),
}


def _start(name: str) -> tuple[Return, dict[str, str]]:
    """A return with wages and one entry of the list that has a description and nothing else."""
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, 60000)
    r.member("w2-box2", "w2.box2-withholding", keys, 0)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    _, _, (fact, value), (key, kind), _, _ = LISTS[name]
    entry = {key: r.entity("entry", kind, "Demo entry")}
    r.answer(fact, value, entry)
    return r, entry


def _run(r: Return) -> Model:
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str) -> tuple[Any, list[tuple[str | None, str]]]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return found.get("value"), [(reason.get("memberLabel"), reason["sentence"]) for reason in found.get("reasons", ())]


@pytest.mark.parametrize("confirmed", [False, True])
@pytest.mark.parametrize("name", LISTS)
def test_an_entry_with_no_member_fact_is_asked_about(name: str, confirmed: bool) -> None:
    """Whether the list is assumed complete or the person said so."""
    r, _ = _start(name)
    family, _, _, _, line, question = LISTS[name]
    if confirmed:
        r.none(family)
    value, says = _line(_run(r), line)
    assert value is None
    [(label, sentence)] = says
    assert label == "Demo entry" and sentence.startswith(question)


def _asks(r: Return, line: str, question: str) -> None:
    value, says = _line(_run(r), line)
    assert value is None
    assert any(label == "Demo entry" and sentence.startswith(question) for label, sentence in says), says


@pytest.mark.parametrize("confirmed", [False, True])
def test_a_rule_that_only_asks_whether_the_list_is_empty_waits_too(confirmed: bool) -> None:
    """An unfinished student may have a taxable scholarship; an unfinished child may qualify for care costs."""
    student, entry = _start("student")
    student.answer("form8863.student.scholarships-for-other-costs", 1000, entry)
    child, _ = _start("child")
    child.answer("form2441.expenses", 3000)
    child.answer("form2441.others-unable-to-care", 0)
    if confirmed:
        student.none("form8863.student-roster")
        child.none("eic.child-roster")
    _asks(student, "form1040.line-8", LISTS["student"][5])
    _asks(child, "schedule3.line-2", LISTS["child"][5])


def test_an_unfinished_entry_does_not_hold_up_what_is_already_settled() -> None:
    student, _ = _start("student")
    student.answer("schedule1.taxable-scholarships", 500)
    assert _line(_run(student), "form1040.line-8") == (500, [])
    child, _ = _start("child")
    child.none("form8863.student-roster")
    assert _line(_run(child), "form1040.line-29") == (0, [])
    for name in ("student", "child"):
        rich, _ = _start(name)
        rich.answer("schedule1.taxable-scholarships", 90000)
        assert _line(_run(rich), "form1040.line-29") == (0, [])


@pytest.mark.parametrize("fact", ["odc.child.tin", "dtb.child.another-could-claim", "eic.child.another-may-claim"])
def test_any_answer_about_a_child_starts_the_entry(fact: str) -> None:
    r, entry = _start("child")
    r.acts.pop()
    r.answer(fact, "yes", entry)
    _asks(r, "form1040.line-19", LISTS["child"][5])


def test_nothing_more_is_asked_about_a_relative_the_person_does_not_claim() -> None:
    r, entry = _start("relative")
    r.member("odc.relative-roster", "odc.dependent.other-dependent-box", entry, "no")
    assert _line(_run(r), "form1040.line-19") == (0, [])


def test_finishing_the_entry_settles_it() -> None:
    r, entry = _start("other-income")
    r.member("other-income.items", "other-income.item.amount", entry, 500)
    assert _line(_run(r), "form1040.line-8") == (500, [])


def test_a_removed_entry_is_not_asked_about() -> None:
    r, entry = _start("other-income")
    family = "other-income.items"
    r.member(family, "other-income.item.amount", entry, 500)
    fact_id = r.acts[-1]["payload"]["member"]["finding"]["fact_id"]
    r.acts.append({"act_id": "demo.stage3.removed", "kind": "member-transition", "payload": {
        "family": {"id": P + family}, "scope": SCOPE, "member": {"action": "remove", "fact_id": fact_id},
        "successor": {"id": f"demo.stage3.{family}.h2", "predecessor": f"demo.stage3.{family}.h1"}}})
    assert _line(_run(r), "form1040.line-8") == (0, [])


def test_the_facts_that_start_an_entry_must_describe_it() -> None:
    corpus, _ = load_corpus(core_v1.CONTENT)
    family = P + "other-income.items"
    for wrong in (P + "schedule-a.item.kind", P + "other-income.item.amount", "demo.unknown"):
        changed = {**corpus, (family, "v1"): {**corpus[(family, "v1")], "entry_started_by": [wrong]}}
        issues = validate_package(core_v1.package(), changed, DerivationSchemas()).issues
        assert [(issue.member_id, issue.code) for issue in issues if issue.code == "ENTRY_FACT_INVALID"] \
            == [(family, "ENTRY_FACT_INVALID")]


def test_a_rule_that_chooses_by_a_list_depends_on_what_starts_its_entries() -> None:
    corpus, _ = load_corpus(core_v1.CONTENT)
    closure = rule_scoped_closure({P + "rule.form8863.child-listed"}, corpus, package=core_v1.package())
    assert (P + "eic.child-roster", "v1") in closure


def test_only_a_started_entry_counts() -> None:
    state = cast(FindingState, SimpleNamespace(withdrawn_fact_ids=frozenset({"demo.amount|item=c"})))
    family = {"id": "demo.list", "member_predicate": {"fact_type": "demo.amount"}, "entry_started_by": ["demo.kind"]}
    current = {"demo.kind|item=a", "demo.kind|item=b", "demo.kind|item=c", "demo.amount|item=b", "demo.other|item=d"}
    assert unfinished_entries([family], current, state) == {"demo.list": ("demo.amount|item=a",)}
    assert unfinished_entries([{**family, "entry_started_by": []}], current, state) == {}
