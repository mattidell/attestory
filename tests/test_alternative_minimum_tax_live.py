"""The alternative minimum tax on Form 6251 for 2025, and Form 1040, lines 17 and 18.

Expected amounts are worked by hand from the form. Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

OTHER, PAID_BACK = "form6251.no-other-adjustments", "direct-ftc-scope.no-line17-schedule2-additional"
JOINT, SEPARATE = "married_filing_jointly", "married_filing_separately"
LINES = {"amt": "schedule2.line-2", "16": "form1040.line-16", "17": "form1040.line-17", "18": "form1040.line-18",
         "19": "form1040.line-19", "24": "form1040.line-24", "FTC": "schedule3.line-1"}


def _run(wages: int, taxes: int = 0, answers: dict[str, Any] | None = None, *, status: str = "single", estate_tax: int = 0,
         qualified: int = 0, ordinary: int = 0, gains: int = 0, foreign: int = 0, child: bool = False, elect: bool = True,
         other_income: tuple[str, int] | None = None,
         bonds: tuple[int | None, int | None, int, int | None] | None = None) -> dict[str, dict[str, Any]]:
    """``taxes`` is Schedule A, line 6, which has no limit."""
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    for family, fact, value in (("w2", "box1-wages", wages), ("w2-box2", "box2-withholding", 0),
                                ("w2-box5", "box5-medicare-wages", 0), ("w2-box6", "box6-medicare", 0)):
        r.member(family, f"w2.{fact}", keys, value)
    for kind, amount in (("other-tax", taxes), ("real-estate-tax", estate_tax)):
        if amount:
            what = {"deduction": r.entity(kind, "itemized-deduction", f"Demo {kind}")}
            r.member("schedule-a.items", "schedule-a.item.amount", what, amount)
            r.answer("schedule-a.item.kind", kind, what)
    if foreign and elect:
        r.answer("direct-ftc.election", (answers or {}).get("direct-ftc.election", "yes"))
    if bonds:  # boxes 8 and 9 of a Form 1099-INT, and boxes 12 and 13 of a Form 1099-DIV
        bank = {"payer": r.entity("bank", "interest-payer", "Demo bank"),
                "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}
        bond_fund = {"payer": r.entity("bond-fund", "dividend-payer", "Demo bond fund"),
                     "statement": r.entity("1099div-2", "1099div-statement", "Demo 1099-DIV 2")}
        for family, fact, form, shown in (
            ("f1099int.b8", "f1099int.box8-tax-exempt-interest", bank, bonds[0]),
            ("f1099int.b9", "f1099int.box9-private-activity-bond-interest", bank, bonds[1]),
            ("f1099div.12", "f1099div.box12-exempt-interest-dividends", bond_fund, bonds[2]),
            ("f1099div.13", "f1099div.box13-private-activity-bond-interest", bond_fund, bonds[3]),
        ):
            if shown is not None:
                r.member(family, fact, form, shown)
    if other_income:
        item = {"income": r.entity("income", "other-income", "Demo other income")}
        r.member("other-income.items", "other-income.item.amount", item, other_income[1])
        r.answer("other-income.item.kind", other_income[0], item)
    if qualified or ordinary or gains or foreign:
        fund = {"payer": r.entity("fund", "dividend-payer", "Demo fund"),
                "statement": r.entity("1099div", "1099div-statement", "Demo 1099-DIV")}
        r.member("f1099div.1a", "f1099div.box1a-ordinary", fund, qualified + ordinary)
        r.member("f1099div.1b", "f1099div.box1b-qualified", fund, qualified)
        r.member("f1099div.2a", "f1099div.box2a-capital-gain-distribution", fund, gains)
        if foreign:
            r.answer("f1099div.box8-country-companion", "FR", fund)
            r.member("f1099div.7", "f1099div.box7-foreign-tax-paid", fund, foreign)
    if child:
        who = {"child": r.entity("child", "eic-child", "Demo Child")}
        r.member("eic.child-roster", "eic.child.relationship", who, "yes")
        r.answer("birth-date.child", "2015-03-03", who)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == JOINT:
        r.answer("birth-date.spouse", "1985-06-15")
    if status == SEPARATE:
        r.answer("standard-deduction.spouse-itemizes", "no")
    r.answer("form8960.deductions", 0)
    for fact, answer in (answers or {}).items():
        if fact != "direct-ftc.election":
            r.answer(fact, answer)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    lines = {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}
    return {name: lines[line] for name, line in LINES.items()}


def test_ordinary_income_owes_none_and_asks_nothing() -> None:
    lines = _run(60000)
    assert (lines["amt"]["value"], lines["17"]["value"]) == (0, 0)
    assert lines["18"]["value"] == lines["16"]["value"] > 0


def test_large_state_and_other_taxes_are_added_back() -> None:
    # Regular: 300,000 - 100,000 = 200,000, tax 41,063. Form 6251: 300,000 - 88,100 = 211,900 at 26% = 55,094.
    lines = _run(300000, 60000, estate_tax=40000)
    assert [lines[n]["value"] for n in ("16", "amt", "17", "18")] == [41063, 14031, 14031, 55094]


def test_a_taxable_state_refund_comes_off() -> None:
    # 1,000 of refund is taxed at 32% by the regular tax and not at all by this one.
    before, after = _run(300000, 60000, estate_tax=40000), _run(300000, 60000, {"state-refund.taxable-amount": 1000}, estate_tax=40000)
    assert after["16"]["value"] - before["16"]["value"] == 320
    assert before["amt"]["value"] - after["amt"]["value"] == 320


def test_gains_keep_their_lower_rates() -> None:
    # Regular: ordinary 100,000 - 15,750 = 84,250. Form 6251: 100,000 + 300,000 - 88,100 = 311,900, of which 11,900 is
    # ordinary: 3,094. Gains: 0% on none, 15% on 300,000 = 45,000. Together 48,094, less than the regular tax.
    assert _run(100000, qualified=300000)["amt"]["value"] == 0
    # With 100,000 of other taxes: regular ordinary income is $0, so 48,350 of gains is taxed at 0% on both.
    # Regular: 300,000 - 48,350 = 251,650 at 15% = 37,748 (rounded). Form 6251: 3,094 + 37,747.50 = 40,842 (rounded).
    lines = _run(100000, 100000, qualified=300000)
    assert [lines[n]["value"] for n in ("16", "amt")] == [37748, 3094]


@pytest.mark.parametrize(("status", "wages", "taxes", "tax"), [
    # 700,000 is 73,650 over the limit: the exemption falls by 18,413 to 69,687. 630,313 at 28% less 4,782 = 171,706.
    ("single", 700000, 200000, 171706),
    # The exemption is not reduced: 700,000 - 137,000 = 563,000 at 28% less 4,782 = 152,858.
    (JOINT, 700000, 200000, 152858),
    # 920,350 becomes 925,350, with no exemption: at 28% less 2,391 = 256,707.
    (SEPARATE, 920350, 200000, 256707),
])
def test_the_exemption_falls_with_income(status: str, wages: int, taxes: int, tax: int) -> None:
    lines = _run(wages, taxes, status=status)
    assert lines["amt"]["value"] == max(tax - lines["16"]["value"], 0) > 0
    assert lines["18"]["value"] == tax


def test_the_foreign_tax_credit_does_not_change_it() -> None:
    without, with_ = (_run(300000, 100000, qualified=5000, foreign=tax) for tax in (0, 250))
    assert with_["FTC"]["value"] == 250
    assert with_["amt"]["value"] == without["amt"]["value"] > 0


def test_the_child_tax_credit_can_be_used_against_it() -> None:
    lines = _run(100000, 100000, status="single", child=True, answers={OTHER: "yes"})
    # Regular tax is $0. 100,000 - 88,100 = 11,900 at 26% = 3,094, and the credit takes off 2,200.
    assert [lines[n]["value"] for n in ("16", "17", "19", "24")] == [0, 3094, 2200, 894]


@pytest.mark.parametrize(("answer", "waits", "stays", "told"), [
    (OTHER, ("amt", "17", "18", "24"), ("16",), "You said something else counts differently for the alternative minimum tax."),
    (PAID_BACK, ("17", "18", "24"), ("16", "amt"), "You said you have an amount on lines 1a to 1y of Schedule 2."),
])
def test_what_is_not_worked_out_waits_and_says_why(answer: str, waits: tuple[str, ...], stays: tuple[str, ...], told: str) -> None:
    lines = _run(60000, answers={answer: "no"})
    assert all(lines[n]["disposition"] == "blocked" and told in str(lines[n]) for n in waits)
    assert all("value" in lines[n] for n in stays)


def test_it_waits_for_what_could_change_it_only_when_there_is_tax() -> None:
    line = _run(300000, 100000, {PAID_BACK: "no"})["amt"]
    assert line["disposition"] == "blocked" and "You said you have an amount on lines 1a to 1y of Schedule 2." in str(line)


@pytest.mark.parametrize(("wages", "taxes"), [
    (295000, 95000),  # tax is due before the credit
    (295000, 56100),  # line 7 is 55,094 and regular tax 55,111: the credit on line 10 could make some due
    (95000, 100000),  # regular tax is $0, so Schedule 3 takes no credit, and one could count here
])
def test_it_waits_for_a_foreign_tax_credit_that_needs_form_1116(wages: int, taxes: int) -> None:
    line = _run(wages, taxes, ordinary=5000, foreign=450)["amt"]
    assert line["disposition"] == "blocked" and "Form 1116" in str(line)
    declined = _run(wages, taxes, {"direct-ftc.election": "no"}, ordinary=5000, foreign=450)
    # The tax is deducted on line 6 with the others.
    assert declined["amt"]["value"] == _run(wages, taxes + 450, ordinary=5000)["amt"]["value"]


def test_a_foreign_tax_credit_that_could_not_matter_is_not_waited_for() -> None:
    assert _run(60000, ordinary=5000, foreign=450)["amt"]["value"] == 0


@pytest.mark.parametrize(("wages", "taxes", "foreign"), [
    (145000, 150000, 300),  # regular tax is $0
    (295000, 55000, 250),   # regular tax is 369 above line 7, and the other foreign tax is unknown
    (295000, 95000, 100),
])
def test_foreign_tax_that_no_form_shows_is_waited_for(wages: int, taxes: int, foreign: int) -> None:
    elsewhere = {"foreign-tax.none-besides-forms": "no"}
    line = _run(wages, taxes, elsewhere, ordinary=5000, foreign=foreign)["amt"]
    assert line["disposition"] == "blocked" and "Did you pay income tax to another country" in str(line)
    assert "Answer no to go without the credit." in str(line)
    assert "value" in _run(wages, taxes, {**elsewhere, "direct-ftc.election": "no"}, ordinary=5000, foreign=foreign)["amt"]


def test_foreign_income_with_no_foreign_tax_on_record_changes_nothing() -> None:
    assert _run(110000, answers={"direct-ftc-scope.all-foreign-income-on-1099div": "no"})["24"]["value"] > 0


@pytest.mark.parametrize("topic", ["income-exclusions", "direct-ftc"])
@pytest.mark.parametrize(("wages", "taxes"), [(295000, 95000), (145000, 150000), (295000, 0)])
def test_going_without_the_credit_settles_it_with_nothing_assumed(topic: str, wages: int, taxes: int) -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": topic, "value": "off"}]},
           PAID_BACK: "yes", "direct-ftc.election": "no"}
    if taxes:  # A refund matters to the deduction.
        off["direct-ftc-scope.no-refund-rebate-subsidy"] = "yes"
    line = _run(wages, taxes, off, ordinary=5000, foreign=250)["amt"]
    assert line["value"] == _run(wages, taxes + 250 if taxes else 0, ordinary=5000)["amt"]["value"]


@pytest.mark.parametrize(("taxes", "due"), [(56100, 0), (95000, None)])
def test_a_small_foreign_tax_credit_does_not_have_to_be_decided(taxes: int, due: int | None) -> None:
    open_, none = (_run(295000, taxes, ordinary=5000, foreign=tax, elect=False)["amt"] for tax in (250, 0))
    assert open_["value"] == none["value"] and (due is None or none["value"] == due)


def test_a_refund_of_property_tax_comes_off_like_a_state_refund() -> None:
    # 1,000 of other income is taxed at 32% by the regular tax. As a refund it is not taxed by this one at all.
    before = _run(300000, 60000, estate_tax=40000)
    for kind, change in (("tax-refund", -320), ("other", 260 - 320)):
        after = _run(300000, 60000, estate_tax=40000, other_income=(kind, 1000))
        assert after["16"]["value"] - before["16"]["value"] == 320
        assert after["amt"]["value"] - before["amt"]["value"] == change, kind


def test_private_activity_bond_interest_counts_and_the_rest_of_tax_exempt_interest_does_not() -> None:
    plain = _run(300000, 100000)
    blank = _run(300000, 100000, bonds=(9000, None, 6000, None))
    filled = _run(300000, 100000, bonds=(9000, 4000, 6000, 1000))
    assert blank["amt"]["value"] == plain["amt"]["value"]
    assert filled["amt"]["value"] - plain["amt"]["value"] == 1300  # 26% of 5,000
    assert filled["16"]["value"] == plain["16"]["value"]


@pytest.mark.parametrize("bonds", [(9000, 9001, 6000, None), (9000, None, 6000, 6001)])
def test_the_part_cannot_be_more_than_the_tax_exempt_interest_beside_it(bonds: tuple[int, int | None, int, int | None]) -> None:
    line = _run(300000, 100000, bonds=bonds)["amt"]
    assert line["disposition"] == "blocked"
    assert ("in box 9 of each Form 1099-INT" if bonds[1] else "in box 13 of each Form 1099-DIV") in str(line)


def test_an_amount_with_no_tax_exempt_interest_beside_it_waits_and_zero_does_not() -> None:
    line = _run(300000, 100000, bonds=(None, 5, 0, None))["amt"]
    assert line["disposition"] == "blocked" and "box 9 of each Form 1099-INT" in str(line)
    denied = {"line2a-scope.no-f1099int-tax-exempt": "yes"}
    line = _run(300000, 100000, denied, bonds=(None, 5, 0, None))["amt"]
    assert line["disposition"] == "blocked" and "box 9 of each Form 1099-INT" in str(line)


def test_saying_there_is_no_tax_exempt_interest_answers_box_9() -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "f1099int.b9", "value": "off"}]}}
    assert _run(300000, 100000, off, bonds=(9000, None, 0, None))["amt"]["disposition"] == "blocked"
    assert "value" in _run(300000, 100000, {**off, "line2a-scope.no-f1099int-tax-exempt": "yes"})["amt"]


def test_premium_on_these_bonds_comes_off() -> None:
    premium, share = "tax-exempt-interest.bond-premium", "form6251.premium-on-private-activity-bonds"
    plain = _run(300000, 100000)["amt"]["value"]
    line = _run(300000, 100000, {premium: 5000}, bonds=(9000, 9000, 0, None))["amt"]
    assert line["disposition"] == "blocked" and "belongs to private activity bonds" in str(line)
    for part, counted in ((5000, 4000), (0, 9000), (2000, 7000)):
        line = _run(300000, 100000, {premium: 5000, share: part}, bonds=(9000, 9000, 0, None))["amt"]
        assert line["value"] - plain == counted * 26 // 100, part
    assert _run(300000, 100000, {premium: 5000}, bonds=(9000, None, 0, None))["amt"]["value"] == plain
    assert _run(300000, 100000, {premium: 5000, share: 5001}, bonds=(9000, 9000, 0, None))["amt"]["disposition"] == "blocked"


def test_premium_does_not_come_off_what_a_fund_reports() -> None:
    premium, share = "tax-exempt-interest.bond-premium", "form6251.premium-on-private-activity-bonds"
    plain = _run(300000, 100000)["amt"]["value"]
    assert _run(300000, 100000, {premium: 50}, bonds=(1000, 0, 300, 100))["amt"]["value"] - plain == 26
    both = _run(300000, 100000, {premium: 700, share: 600}, bonds=(1000, 600, 300, 100))["amt"]
    assert both["value"] - plain == 26
    over = _run(300000, 100000, {premium: 700, share: 601}, bonds=(1000, 600, 300, 100))["amt"]
    assert over["disposition"] == "blocked"


def test_premium_above_the_interest_is_corrected_before_it_is_divided_up() -> None:
    line = _run(300000, 100000, {"tax-exempt-interest.bond-premium": 9001}, bonds=(9000, 9000, 0, None))["amt"]
    [reason] = line["reasons"]
    assert line["disposition"] == "blocked" and reason["sentence"].startswith("How much premium comes off your tax-exempt interest")


def test_a_blank_box_is_asked_about_when_it_may_not_be_assumed() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "tax-exempt-interest", "value": "off"}]},
           "tax-exempt-interest.other-amount": 0, "tax-exempt-interest.bond-premium": 0}
    line = _run(300000, 100000, off, bonds=(9000, None, 6000, 0))["amt"]
    assert line["disposition"] == "blocked" and "box 9 of each Form 1099-INT" in str(line)
    assert "value" in _run(300000, 100000, off, bonds=(9000, 0, 6000, 0))["amt"]


def test_the_form_that_is_missing_the_box_is_named() -> None:
    r = Return()
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("posture.ordinary-defaults",
             {"default": "on", "overrides": [{"scope": "tax-exempt-interest", "value": "off"}]})
    for form, kind, whole, part in (("f1099int", "interest", ("b8", "box8-tax-exempt-interest"), ("b9", "box9-private-activity-bond-interest")),
                                    ("f1099div", "dividend", ("12", "box12-exempt-interest-dividends"), ("13", "box13-private-activity-bond-interest"))):
        for name in ("Full", "Missing"):
            keys = {"payer": r.entity(f"{form}-{name}-payer".lower(), f"{kind}-payer", f"Demo {name} {form} payer"),
                    "statement": r.entity(f"{form}-{name}".lower(), f"{form[1:]}-statement", f"Demo {name} {form}")}
            r.member(f"{form}.{whole[0]}", f"{form}.{whole[1]}", keys, 900)
            if name == "Full":
                r.member(f"{form}.{part[0]}", f"{form}.{part[1]}", keys, 0)
    model = ro.run_saved(ro.materialize(r.person(), record_settings=False))["model"]
    [line] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + LINES["amt"]]
    named = str([reason["statementLabel"] for reason in line["reasons"] if "statementLabel" in reason])
    assert "Demo Missing f1099int" in named and "Demo Missing f1099div" in named and "Full" not in named
