"""Random synthetic returns, compared line by line with ``tests/independent_return.py``.

Cases picked by hand miss what nobody thought of. To compare more than the usual number, such as after a change
to a rule that many lines read: ``WHOLE_RETURNS=500 python3 -m pytest tests/test_whole_return_live.py``.
``FIRST_RETURN=500 WHOLE_RETURNS=1000`` runs the next 500.
"""

from __future__ import annotations

import os
from random import Random
from typing import Any

import pytest

from tests.independent_return import (
    HEAD, JOINT, SEPARATE, SINGLE, SURVIVOR, Person, medicare_tax, social_security_tax, work_out)
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _covered

pytestmark = pytest.mark.live


def _person(seed: int) -> Person:
    g = Random(seed)
    status = g.choice([SINGLE, SINGLE, SINGLE, JOINT, JOINT, JOINT, SEPARATE, SEPARATE, HEAD, SURVIVOR])
    filers = range(2 if status == JOINT else 1)
    ages = [g.choice([22, 35, 47, 52, 63, 66, 72]) for _ in filers]
    retired = ages[0] >= 62 and status not in (HEAD, SURVIVOR) and g.random() < .8
    pay = ([0, 0, 4000, 9000, 20000] if retired else [90000, 140000, 210000, 330000, 560000] if g.random() < .3
           else [0, 6000, 14000, 18500, 26000, 38000, 52000, 71000])

    def some(chance: float, *amounts: int) -> int:
        return g.choice(amounts) + g.randrange(300) if g.random() < chance else 0
    p = Person(status, ages, [g.choice(pay) + g.randrange(1000) for _ in filers], [g.random() < .08 for _ in filers])
    if not retired:
        count = g.choice([1, 2, 3]) if status in (HEAD, SURVIVOR) else g.choice([0, 0, 1, 2, 3, 4])
        p.children = [g.choice([1, 5, 9, 14, 17, 18]) for _ in range(count)]
    p.interest, p.exempt_interest = some(.4, 200, 1500, 9000, 40000), some(.15, 500, 6000, 90000, 800000)
    p.private_activity = g.choice([0, p.exempt_interest])
    p.dividends = some(.35, 300, 4000, 20000)
    p.qualified = g.choice([0, p.dividends // 2, p.dividends])
    p.reit = g.choice([0, 0, p.dividends - p.qualified])
    p.gain_distributions = some(.15, 400, 6000)
    p.long_gain, p.short_gain = g.choice([0, 0, 0, -9000, -1200, 2500, 30000, 120000]), g.choice([0, 0, 0, -4000, 800, 7000])
    p.long_loss_carried, p.short_loss_carried = some(.12, 1500, 20000), some(.12, 900, 7000)
    p.benefits, p.pension = some(.8 if retired else .05, 12000, 24000, 41000), some(.5 if retired else .03, 6000, 30000)
    p.unemployment, p.educator, p.hsa = some(.12, 3000, 12000), g.choice([0] * 9 + [300]), some(.1, 1500, 4000)
    p.student_loan = some(.15, 600, 3000)
    p.ira = [some(.2, 1000, 5000) if p.wages[filer] > 9000 else 0 for filer in filers]
    p.covered = [g.choice([True, False]) for _ in filers]
    if not any(p.ira):
        p.ira_withdrawal = some(.2, 2500, 18000, 60000)
    if g.random() < .35:
        p.state_tax, p.gifts = some(.9, 3000, 9000, 22000, 45000), some(.6, 500, 6000)
        p.medical, p.mortgage = some(.3, 2000, 15000), some(.6, 7000, 18000)
    if p.wages[0] > 45000:
        p.tips, p.overtime = some(.15, 2000, 9000), some(.2, 1500, 14000)
    p.vehicle_interest = some(.12, 900, 11000)
    if any(age < 13 for age in p.children):
        p.care = some(.5, 1500, 5000, 9000)
    if 24 < ages[0] < 60:
        p.tuition, p.first_four_years = some(.2, 1400, 3100, 8000, 14000), g.choice([True, False])
    p.winnings, p.other_income = some(.1, 800, 9000), some(.1, 300, 5000)
    if p.winnings:
        p.gambling_losses = some(.6, 400, 7000, 12000)
    if p.interest >= 1500:
        p.foreign_tax = some(.3, 0)
    if g.random() < .2:
        kinds = ["insulation", "exterior-door", "window-or-skylight", "central-air-conditioner", "water-heater",
                 "furnace-or-boiler", "energy-audit", "heat-pump-or-biomass"]
        if all(age >= 17 for age in p.children):  # with younger ones the child tax credit shares the tax with solar panels
            kinds.append("solar-panels")
        p.improvements = {kind: g.choice([400, 1700, 9000]) + g.randrange(300) for kind in g.sample(kinds, g.choice([1, 2, 4]))}
    if status == SEPARATE and g.random() < .5:
        p.lived_apart, p.care = True, 0  # such a person can have the care credit, which the app leaves out
    if status == SINGLE and not p.children and ages[0] > 24 and g.random() < .2:
        p.claimed = True
    return p


def _form(r: Return, name: str, **kinds: str) -> dict[str, str]:
    return {key.replace("_", "-"): r.entity(f"{name}-{key}", kind, f"Demo {name} {key}") for key, kind in kinds.items()}


def _statements(r: Return, p: Person) -> None:
    for filer, wages in enumerate(p.wages):
        w2 = _form(r, f"w2-{filer}", employer="employer", w2_slip="w2-slip")
        for family, fact, amount in (
                ("w2", "box1-wages", wages), ("w2-box2", "box2-withholding", wages // 10),
                ("w2-box4", "box4-social-security", social_security_tax(wages)),
                ("w2-box5", "box5-medicare-wages", wages), ("w2-box6", "box6-medicare", medicare_tax(wages))):
            r.member(family, f"w2.{fact}", w2, amount)
        if p.status == JOINT:
            r.answer("w2.is-spouses", "yes" if filer else "no", w2)
    bank = _form(r, "bank", payer="interest-payer", statement="1099int-statement")
    for box, fact, amount in (("b1", "box1-interest", p.interest), ("b8", "box8-tax-exempt-interest", p.exempt_interest),
                              ("b9", "box9-private-activity-bond-interest", p.private_activity),
                              ("b6", "box6-foreign-tax", p.foreign_tax)):
        r.member(f"f1099int.{box}", f"f1099int.{fact}", bank, amount)
    fund = _form(r, "fund", payer="dividend-payer", statement="1099div-statement")
    for box, fact, amount in (("1a", "box1a-ordinary", p.dividends), ("1b", "box1b-qualified", p.qualified),
                              ("2a", "box2a-capital-gain-distribution", p.gain_distributions),
                              ("5", "box5-section-199a-dividends", p.reit)):
        r.member(f"f1099div.{box}", f"f1099div.{fact}", fund, amount)
    if p.long_gain or p.short_gain:
        broker = _form(r, "1099b", broker="f1099b-broker", statement="f1099b-statement")
        for term, gain, long_term in (("lt", p.long_gain, "yes"), ("st", p.short_gain, "no")):
            if gain:
                sale = {**broker, "transaction": r.entity(f"sale-{term}", "f1099b-transaction", f"Demo sale {term}")}
                r.member(f"f1099b.covered-{term}", f"f1099b.covered-{term}-txn", sale,
                         _covered(200000 + gain, 200000, long_term))
        r.answer("f1099b.statement-box4-withholding-reported", "no", {"statement": broker["statement"]})
    if p.winnings:
        r.member("w2g.b1", "w2g.box1-winnings", _form(r, "casino", payer="gambling-payer", statement="w2g-statement"), p.winnings)
    if p.gambling_losses:
        r.member("gambling.losses", "gambling.loss", _form(r, "losses", loss="gambling-loss-entry"), p.gambling_losses)
    if p.benefits:
        r.member("ssa1099.benefits", "ssa1099.box5-net-benefits", _form(r, "ssa", statement="ssa1099-statement"), p.benefits)
    if p.unemployment:
        r.member("f1099g.1", "f1099g.box1-unemployment",
                 _form(r, "state", payer="unemployment-payer", statement="1099g-statement"), p.unemployment)
    if p.student_loan:
        r.member("f1098e.1", "f1098e.box1-student-loan-interest",
                 _form(r, "loan", lender="student-loan-lender", statement="1098e-statement"), p.student_loan)
    if p.ira_withdrawal:
        keys = _form(r, "ira", payer="ira-payer", statement="1099r-statement")
        r.answer("f1099r.distribution-code", "1" if p.ages[0] < 59 else "7", keys)
        r.member("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution", keys, p.ira_withdrawal)
        r.answer("ira.already-taxed-money", "no")
        r.answer("ira.early-withdrawal-exception", "no")
    if p.pension:
        keys = _form(r, "pension", payer="ira-payer", statement="1099r-statement")
        r.answer("f1099r.distribution-code", "7", keys)
        r.answer("f1099r.pension-taxable-amount", p.pension, keys)
        r.member("f1099r.pension", "f1099r.pension-box1", keys, p.pension)


def _answers(r: Return, p: Person) -> None:
    for index, age in enumerate(p.children):
        child = _form(r, f"child-{index}", child="eic-child")
        r.member("eic.child-roster", "eic.child.relationship", child, "yes")
        r.answer("birth-date.child", f"{2025 - age}-06-15", child)
    for filer, who in zip(range(len(p.ages)), ("taxpayer", "spouse")):
        r.answer(f"birth-date.{who}", f"{2025 - p.ages[filer]}-06-15")
        r.answer(f"{who}-blind", p.blind[filer])
        r.answer(f"ira.{who}-contributions", p.ira[filer])
        r.answer(f"ira.{who}-covered-at-work", "yes" if p.covered[filer] else "no")
    for kind, amount in (("state-income-tax", p.state_tax), ("gift-of-money", p.gifts), ("medical", p.medical),
                         ("mortgage-interest-without-form-1098", p.mortgage)):
        if amount:
            item = _form(r, kind, deduction="itemized-deduction")
            r.member("schedule-a.items", "schedule-a.item.amount", item, amount)
            r.answer("schedule-a.item.kind", kind, item)
    if p.other_income:
        prize = _form(r, "prize", income="other-income")
        r.member("other-income.items", "other-income.item.amount", prize, p.other_income)
        r.answer("other-income.item.kind", "prize", prize)
    for kind, cost in p.improvements.items():
        purchase = _form(r, kind, purchase="home-improvement")
        r.member("form5695.purchases", "form5695.item.cost", purchase, cost)
        r.answer("form5695.item.kind", kind, purchase)
        r.answer("form5695.item.meets-standard", "yes", purchase)
    if p.tuition:
        student = _form(r, "college", student="college-student")
        r.member("form8863.student-roster", "form8863.student.tuition", student, p.tuition)
        r.answer("form8863.student.scholarships", 0, student)
        r.answer("form8863.student.in-first-four-years", "yes" if p.first_four_years else "no", student)
    else:
        r.none("form8863.student-roster")
    for fact, amount in (
            ("capital-loss-carryover.short-term-entered", p.short_loss_carried),
            ("capital-loss-carryover.long-term-entered", p.long_loss_carried),
            ("schedule1-adjustments.educator-expenses", p.educator), ("schedule1-adjustments.hsa-deduction", p.hsa),
            ("schedule1a.qualified-tips", p.tips), ("schedule1a.qualified-overtime", p.overtime),
            ("schedule1a.vehicle-loan-interest", p.vehicle_interest), ("form2441.expenses", p.care),
            ("form8880.distributions", 0), ("tax-exempt-interest.bond-premium", 0)):
        r.answer(fact, amount)
    r.answer("form8880.taxpayer-not-student", "yes")
    if p.status == JOINT:
        r.answer("form8880.spouse-not-student", "yes")
    r.answer("scheduleb.foreign-account", "no")
    r.answer("scheduleb.foreign-trust", "no")
    if p.foreign_tax:
        r.answer("direct-ftc.election", "yes")
    if p.claimed:
        r.answer("standard-deduction.can-be-claimed-as-dependent", "yes")
        r.answer("eic.not-claimable-as-dependent", "no")
        r.answer("sli-scope.not-claimed-as-dependent", "no")
    if p.status == SEPARATE:
        for fact in ("income.divided-under-community-property-law", "standard-deduction.spouse-itemizes",
                     "ira.spouse-covered-at-work"):
            r.answer(fact, "no")
        for fact in ("mfs-lived-apart-all-year", "eic.separated-spouse"):
            r.answer(fact, "yes" if p.lived_apart else "no")
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", p.status)


def _compare(person: Person) -> None:
    r = Return()
    _statements(r, person)
    _answers(r, person)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    shown = {section["field"]["id"].removeprefix(P): section["resolved"] for section in saved["model"]["sections"]}
    expected = work_out(person)
    found = {line: shown[line].get("value") for line in expected}
    waiting = {line: shown[line].get("reasons") for line, value in found.items() if value is None}
    assert not waiting, person
    assert {line: (value, expected[line]) for line, value in found.items() if value != expected[line]} == {}, person


@pytest.mark.parametrize("seed", range(int(os.environ.get("FIRST_RETURN", "0")), int(os.environ.get("WHOLE_RETURNS", "30"))))
def test_a_random_return_matches_one_worked_out_separately(seed: int) -> None:
    _compare(_person(seed))


@pytest.mark.parametrize(("status", "wages", "more", "line", "amount"), [
    (SINGLE, 92500, {"student_loan": 1501}, "schedule1.line-21", 750),           # half is lost, and that half is rounded
    (SINGLE, 17880, {"children": [5, 9]}, "form1040.line-27a", 7152),            # the first row with the largest credit
    (JOINT, 68650, {"children": [5, 9, 14]}, "form1040.line-27a", 3),            # the last row with any credit
    (JOINT, 68675, {"children": [5, 9, 14]}, "form1040.line-27a", 0),            # which ends partway through
    (SINGLE, 85000, {"tuition": 3106}, "form1040.line-29", 456),                 # a quarter of $1,106 is rounded first
    (SINGLE, 85029, {"tuition": 1001, "first_four_years": False}, "schedule3.line-3", 99),  # so is 20% of $1,001
    # A percentage of income with exactly 50 cents is rounded before it is subtracted or compared.
    (SINGLE, 60020, {"medical": 24972}, "form1040.line-12e", 20470),
    (SINGLE, 30006, {"gifts": 20000, "medical": 7000}, "form1040.line-12e", 22754),
    (SINGLE, 500005, {"state_tax": 45000, "medical": 45000}, "form1040.line-12e", 47498),
    (SINGLE, 201000, {}, "form1040.line-25c", 9),
    (SEPARATE, 140000, {"exempt_interest": 780350, "private_activity": 780350}, "schedule2.line-2", 234040),
    (SINGLE, 60000, {"exempt_interest": 90000, "private_activity": 90000, "long_gain": 30000}, "schedule2.line-2", None),
])
def test_a_return_at_an_edge(status: str, wages: int, more: dict[str, Any], line: str, amount: int | None) -> None:
    filers = 2 if status == JOINT else 1
    person = Person(status, [40] * filers, [wages, 0][:filers], [False] * filers, ira=[0] * filers,
                    covered=[False] * filers, **more)
    _compare(person)
    found = work_out(person)[line]
    assert found == amount if amount is not None else found > 0
