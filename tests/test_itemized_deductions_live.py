"""Itemized deductions (Schedule A): what each kind comes to within its limits, and when it is read at all.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _mortgage

pytestmark = pytest.mark.live

ITEMS, AMOUNT, KIND = "schedule-a.items", "schedule-a.item.amount", "schedule-a.item.kind"
MEDICAL, STATE, REAL_ESTATE, CAR = "medical", "state-income-tax", "real-estate-tax", "personal-property-tax"
SALES, WITHHELD = "sales-tax", "w2.box17-state-and-local-tax"
SPOUSE = "standard-deduction.spouse-itemizes"
GIFT, PROPERTY, CARRIED = "gift-of-money", "gift-of-property", "gift-carried-over"
Model = dict[str, Any]
Item = tuple[str | None, float]  # what it was, and how much


def _model(wages: int | None, items: tuple[Item, ...], answers: dict[str, Any] | None = None, status: str = "single",
           withheld: float | None = None, second: int | None = None) -> Model:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    if wages is not None:
        r.member("w2", "w2.box1-wages", keys, wages)
        r.member("w2-box2", "w2.box2-withholding", keys, 0)
    if withheld is not None:
        r.member("w2-box17", WITHHELD, keys, withheld)
    if second is not None:
        other = {"employer": r.entity("employer-2", "employer", "Demo employer 2"), "w2-slip": r.entity("w2-2", "w2-slip", "Demo W-2 2")}
        r.member("w2", "w2.box1-wages", other, second)
    for index, (kind, amount) in enumerate(items):
        what = {"deduction": r.entity(f"deduction-{index}", "itemized-deduction", f"Demo deduction {index}")}
        r.member(ITEMS, AMOUNT, what, amount)
        if kind:
            r.answer(KIND, kind, what)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status.startswith("married"):
        r.answer("birth-date.spouse", "1985-06-15")
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str = "form1040.line-12e") -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return {"value": found.get("value"), "reasons": found.get("reasons", [])}


def _assumed(model: Model) -> set[str]:
    return {item["source"].removeprefix(P).partition("|")[0] for node in model["assumptionTree"]["nodes"].values()
            for item in node["assumed"]}


def _deduction(*items: Item, wages: int = 100000, status: str = "single") -> Any:
    return _line(_model(wages, items, status=status))["value"]


def test_kinds_without_a_limit_are_added_up() -> None:
    assert _deduction(("other-tax", 1000), ("mortgage-interest-without-form-1098", 9000), ("points", 2000),
                      ("investment-interest", 3000), ("casualty-or-theft-loss", 4000), ("other", 5000)) == 24000


def test_the_standard_deduction_is_used_when_it_is_larger() -> None:
    assert _deduction((GIFT, 15750)) == 15750
    assert _deduction((GIFT, 15751)) == 15751
    # The listed amounts exceed it before the limits, and not after them.
    assert _deduction((MEDICAL, 20000)) == 15750


def test_medical_costs_count_above_a_share_of_income() -> None:
    assert _deduction((MEDICAL, 10000), (MEDICAL, 15000), (GIFT, 1000)) == 18500


@pytest.mark.parametrize(("wages", "status", "taxes", "counted"), [
    (100000, "single", 30000, 30000), (100000, "single", 45000, 40000), (500000, "single", 45000, 40000),
    (550000, "single", 45000, 25000), (550000, "single", 20000, 20000), (700000, "single", 45000, 10000),
    (100000, "married_filing_separately", 45000, 20000), (270000, "married_filing_separately", 45000, 17000),
    (400000, "married_filing_separately", 45000, 5000),
])
def test_state_and_local_taxes_share_a_limit(wages: int, status: str, taxes: int, counted: int) -> None:
    items = ((STATE, taxes - 5000), (REAL_ESTATE, 4000), (CAR, 1000), ("other", 20000))
    assert _deduction(*items, wages=wages, status=status) == counted + 20000


def test_state_tax_on_a_form_w2_counts_without_being_listed() -> None:
    assert _line(_model(100000, ((REAL_ESTATE, 10000),), withheld=8000.4))["value"] == 18000
    assert _line(_model(100000, ((REAL_ESTATE, 10000), (STATE, 2000)), withheld=8000))["value"] == 20000
    assert _line(_model(100000, (), withheld=16000))["value"] == 16000
    assert _line(_model(100000, (("other", 5000),), withheld=45000))["value"] == 45000
    assert _line(_model(100000, (), withheld=5000))["value"] == 15750


@pytest.mark.parametrize(("sales", "counted"), [(3000, 8000), (9000, 9000)])
def test_income_tax_or_sales_tax_counts_and_not_both(sales: int, counted: int) -> None:
    model = _model(100000, ((SALES, sales), (STATE, 1000), ("other", 20000)), withheld=7000)
    assert _line(model)["value"] == counted + 20000


@pytest.mark.parametrize(("wages", "items", "assumed"), [
    (78750, (), False), (79000, (), True), (60000, ((GIFT, 3750),), False), (60000, ((GIFT, 4000),), True),
])
def test_a_blank_box_17_is_assumed_only_when_it_could_matter(wages: int, items: tuple[Item, ...], assumed: bool) -> None:
    assert (WITHHELD in _assumed(_model(wages, items))) is assumed


def test_a_small_amount_on_one_form_does_not_make_a_blank_on_another_matter() -> None:
    assert WITHHELD not in _assumed(_model(30000, (), withheld=5, second=20000))
    assert WITHHELD in _assumed(_model(60000, (), withheld=5, second=20000))


@pytest.mark.parametrize(("wages", "asked"), [(None, False), (50000, True)])
def test_whether_box_17_is_complete_is_asked_only_with_a_form_w2(wages: int | None, asked: bool) -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "w2-box17", "value": "off"}]}}
    assert bool(_line(_model(wages, (), off))["reasons"]) is asked


def test_gifts_stop_at_a_share_of_income() -> None:
    assert _deduction((GIFT, 30000), (PROPERTY, 20000), (CARRIED, 5000)) == 55000
    assert _deduction((GIFT, 60000), (PROPERTY, 20000), (CARRIED, 5000)) == 60000


def test_income_below_zero_adds_nothing_to_medical_costs() -> None:
    model = _model(0, ((MEDICAL, 20000), (GIFT, 5000)), {"schedule1-adjustments.educator-expenses": 300})
    assert _line(model)["value"] == 20000


def test_a_spouse_who_itemizes_takes_away_the_standard_deduction() -> None:
    items, status, yes = ((REAL_ESTATE, 9000),), "married_filing_separately", {SPOUSE: "yes"}
    assumed = _model(100000, items, status=status)
    assert _line(assumed)["value"] == 15750
    assert SPOUSE in _assumed(assumed)
    assert _line(_model(100000, items, yes, status))["value"] == 9000
    assert _line(_model(100000, (), yes, status))["value"] == 0
    # A spouse who isn't filing a return can't itemize on one.
    assert SPOUSE not in _assumed(_model(100000, items, {"standard-deduction.spouse-separate-condition": True}, status))
    # It says nothing about any other return.
    assert SPOUSE not in _assumed(_model(100000, items))


def test_whether_a_spouse_itemizes_is_asked_once_they_are_known_to_file() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "about-you", "value": "off"}]}}
    condition, question = "standard-deduction.spouse-separate-condition", "Does your spouse itemize deductions"
    for known, asked in (({}, False), ({condition: True}, False), ({condition: False}, True), ({condition: False, SPOUSE: "no"}, False)):
        reasons = _line(_model(100000, (), off | known, "married_filing_separately"))["reasons"]
        assert any(r["sentence"].startswith(question) for r in reasons) is asked, known


def test_schedule_a_lists_the_amounts_before_any_limit() -> None:
    model = _model(100000, ((REAL_ESTATE, 45000), (GIFT, 1000)))
    [schedule] = [a for a in model["citationGroups"] if a["id"] == P + "rule.attachment.schedule-a"]
    [part] = schedule["parts"]
    assert part["heading"].startswith("Everything else listed, before any limit")
    assert part["tieOutText"] == "Reported subtotal: 46000"
    assert _line(model)["value"] == 41000


def _parts(model: Model) -> dict[str, str]:
    return {part["heading"].partition(",")[0]: part["tieOutText"] for a in model["citationGroups"]
            if a["id"] == P + "rule.attachment.schedule-a" for part in a["parts"]}


def test_schedule_a_shows_tax_on_a_form_w2_only_when_it_is_used() -> None:
    withheld, listed = "State and local income tax on Forms W-2", "Everything else listed"
    model = _model(100000, (("other", 20000),), withheld=8000)
    assert _parts(model) == {withheld: "Reported subtotal: 8000", listed: "Reported subtotal: 20000"}
    model = _model(100000, (("other", 20000), (SALES, 9000)), withheld=8000)
    assert _parts(model) == {listed: "Reported subtotal: 29000"}
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "w2-box17", "value": "off"}]}}
    assert _parts(_model(None, ((REAL_ESTATE, 20000),), off)) == {listed: "Reported subtotal: 20000"}


@pytest.mark.parametrize(("counts", "says"), [
    (21400, "Reported subtotal: 21400"),
    (18000, "Recorded: 21400. Limited to interest that counts of 18000. On this line: 18000. Not counted: 3400."),
])
def test_schedule_a_comes_with_mortgage_interest_that_only_partly_counts(counts: int, says: str) -> None:
    r = Return()
    statement, _ = _mortgage(r)
    r.answer("f1098.interest-that-qualifies", counts, statement)
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    model = ro.run_saved(ro.materialize(r.person(), record_settings=False))["model"]
    assert _line(model)["value"] == counts
    assert _parts(model) == {"Line 8a: home mortgage interest reported on Form 1098": says}


def test_schedule_a_adds_up_two_statements_that_partly_count() -> None:
    r = Return()
    for index, (interest, counts) in enumerate(((21400.6, 18000.25), (3599.7, 1000.4))):
        statement = {"payer": r.entity(f"lender-{index}", "mortgage-lender", f"Demo lender {index}"),
                     "statement": r.entity(f"1098-{index}", "1098-statement", f"Demo 1098 {index}")}
        r.member("f1098", "f1098.box1-mortgage-interest", statement, interest)
        r.answer("f1098.interest-that-qualifies", counts, statement)
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    model = ro.run_saved(ro.materialize(r.person(), record_settings=False))["model"]
    assert _line(model)["value"] == 19001
    assert list(_parts(model).values()) == [
        "Recorded: 25000.3. Limited to interest that counts of 19000.65. On this line: 19000.65. Not counted: 5999.65."]


def test_the_total_is_rounded_once() -> None:
    assert _deduction((GIFT, 16000.3), ("other", 1000.3)) == 17001


def test_a_kind_is_asked_for_only_when_it_could_matter() -> None:
    assert _deduction((None, 15750)) == 15750
    [reason] = _line(_model(100000, ((None, 8000), (GIFT, 9000))))["reasons"]
    assert (reason["memberLabel"], reason["sentence"].partition("?")[0]) == ("Demo deduction 0", "What is this deduction")


@pytest.mark.parametrize("items", [(), ((GIFT, 20000),)])
def test_a_list_not_known_to_be_complete_is_asked_about(items: tuple[Item, ...]) -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + ITEMS, "value": "off"}]}}
    [reason] = _line(_model(100000, items, off))["reasons"]
    assert reason["sentence"].startswith("Have you listed everything you could itemize for 2025")


def test_nothing_listed_rests_on_one_assumption() -> None:
    model = _model(100000, ())
    assert _line(model)["value"] == 15750
    assert {closed["family"].removeprefix(P) for node in model["assumptionTree"]["nodes"].values()
            for closed in node.get("postureClosedFamilies", []) if "schedule-a" in closed["family"]} == {ITEMS}
