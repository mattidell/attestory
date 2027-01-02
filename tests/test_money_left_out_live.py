"""Money taken out of an IRA or a plan at work that isn't taxed: rolled over, or sent straight to a charity.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

LEFT_OUT, OTHER = "ira.withdrawal-not-all-taxed", "retirement.left-out-for-another-reason"
YES = {LEFT_OUT: "yes", OTHER: "no"}
ALL_TAXED = {"ira.already-taxed-money": "no", "ira.early-withdrawal-exception": "no"}
OLD = "1950-06-15"
Lines = dict[str, tuple[Any, list[str]]]


def _form(box1: int, code: str = "7", *, rolled: float | None = None, charity: float | None = None,
          taxable: int | None = None) -> dict[str, Any]:
    """One Form 1099-R; for a pension when ``taxable`` is given, and otherwise for an IRA."""
    return {"box1": box1, "code": code, "rolled": rolled, "charity": charity, "taxable": taxable}


def _lines(*forms: dict[str, Any], answers: dict[str, Any] | None = None, status: str = "single", wages: int = 50000,
           born: str | None = OLD, spouse_born: str | None = "1985-06-15") -> Lines:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, wages)
    r.member("w2-box2", "w2.box2-withholding", keys, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    if status:
        r.answer("filing-status", status)
    if born:
        r.answer("birth-date.taxpayer", born)
    if status == "married_filing_jointly" and spouse_born:
        r.answer("birth-date.spouse", spouse_born)
    for index, form in enumerate(forms):
        keys = {"payer": r.entity(f"payer-{index}", "ira-payer", f"Demo payer {index}"),
                "statement": r.entity(f"1099r-{index}", "1099r-statement", f"Demo 1099-R {index}")}
        r.answer("f1099r.distribution-code", form["code"], keys)
        if form["taxable"] is None:
            r.member("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution", keys, form["box1"])
        else:
            r.member("f1099r.pension", "f1099r.pension-box1", keys, form["box1"])
            r.answer("f1099r.pension-taxable-amount", form["taxable"], keys)
        for fact, value in (("rolled-over", form["rolled"]), ("given-to-charity", form["charity"])):
            if value is not None:
                r.answer("f1099r." + fact, value, keys)
    for fact, value in {**ALL_TAXED, **(answers or {})}.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): (s["resolved"].get("value"), [x["sentence"] for x in s["resolved"].get("reasons", ())])
            for s in saved["model"]["sections"]}


def _iras(lines: Lines) -> tuple[Any, Any]:
    return lines["form1040.line-4a"][0], lines["form1040.line-4b"][0]


@pytest.mark.parametrize(("forms", "expected"), [
    ((_form(5000, rolled=5000, charity=0),), (5000, 0)),
    ((_form(5000, rolled=2000, charity=0),), (5000, 3000)),
    ((_form(5000, rolled=0, charity=1500),), (5000, 3500)),
    ((_form(5000, rolled=1000, charity=1500),), (5000, 2500)),
    ((_form(5000, rolled=5000, charity=0), _form(3000, rolled=0, charity=0)), (8000, 3000)),
    ((_form(5000, rolled=5000),), (5000, 0)),                       # all of it moved, so nothing was given
    ((_form(5000, charity=5000),), (5000, 0)),                      # and the other way round
    ((_form(5000, "2", rolled=2000),), (5000, 3000)),               # code 2 is for someone under 59 1/2
    ((_form(5000, "Y7", rolled=0, charity=5000),), (5000, 0)),
    ((_form(5000, "Y4", rolled=0, charity=4000),), (5000, 1000)),
    ((_form(5000.4, rolled=2000.2, charity=0),), (5000, 3000)),  # type: ignore[arg-type]
])
def test_what_was_rolled_over_or_given_comes_off_line_4b(forms: tuple[dict[str, Any], ...], expected: tuple[int, int]) -> None:
    lines = _lines(*forms, answers=YES)
    assert _iras(lines) == expected
    assert lines["form1040.line-9"][0] == 50000 + expected[1]


def test_with_nothing_left_out_line_4a_is_blank_and_nothing_more_is_asked() -> None:
    assert _iras(_lines(_form(5000))) == (None, 5000)
    assert _iras(_lines(_form(5000), answers={LEFT_OUT: "no"})) == (None, 5000)


def test_an_amount_on_a_form_says_that_something_is_left_out() -> None:
    lines = _lines(_form(5000, rolled=2000, charity=0), answers={OTHER: "no"})
    assert _iras(lines) == (5000, 3000)
    asked = _lines(_form(5000, rolled=2000, charity=0), answers={OTHER: "no", LEFT_OUT: "no"})["form1040.line-4b"]
    assert asked[0] is None and asked[1][0].startswith("Is any of the money taken out")


def test_each_form_is_asked_about_both_amounts_and_any_other_reason() -> None:
    says = _lines(_form(5000), answers={LEFT_OUT: "yes"})["form1040.line-4b"][1]
    assert any(s.startswith("How much of box 1 of this Form 1099-R was rolled over") for s in says)
    assert any(s.startswith("How much of box 1 of this Form 1099-R did the IRA send") for s in says)
    says = _lines(_form(5000, rolled=5000, charity=0), answers={LEFT_OUT: "yes"})["form1040.line-4b"][1]
    assert len(says) == 1 and says[0].startswith("Apart from rollovers and gifts")
    says = _lines(_form(5000, rolled=5000, charity=0), answers={LEFT_OUT: "yes", OTHER: "yes"})["form1040.line-4b"][1]
    assert len(says) == 2 and "for a reason other than a rollover" in says[1]
    # Another reason stops the line whatever the amounts are, so they aren't asked for.
    assert _lines(_form(5000), answers={LEFT_OUT: "yes", OTHER: "yes"})["form1040.line-4b"][1] == says
    says = _lines(_form(5000, "Y7"))["form1040.line-4b"][1]
    assert any("send straight to a charity" in s for s in says)


@pytest.mark.parametrize(("form", "answers", "born"), [
    (_form(5000, rolled=4000, charity=2000), YES, OLD),         # more than box 1
    (_form(5000, rolled=0, charity=0), YES, OLD),               # something is left out, and nothing is
    (_form(5000, "Y7", rolled=0, charity=0), YES, OLD),         # a gift with no amount
    (_form(5000, rolled=0, charity=1000), YES, "1955-07-01"),   # 70 1/2 on January 1, 2026
    (_form(5000, "1", rolled=0, charity=1000), YES, OLD),       # a code for someone under 59 1/2
    (_form(0, rolled=0, charity=1000), YES, OLD),
    (_form(200000, rolled=0, charity=108001), YES, OLD),
    (_form(5000, rolled=0, charity=1000), YES, None),           # age not known
])
def test_amounts_that_cannot_be_right_ask_again(form: dict[str, Any], answers: dict[str, str], born: str | None) -> None:
    value, says = _lines(form, answers=answers, born=born)["form1040.line-4b"]
    assert value is None and says


def test_a_gift_counts_from_the_day_someone_is_70_and_a_half() -> None:
    gift = _form(200000, rolled=0, charity=108000)
    assert _iras(_lines(gift, answers=YES, born="1955-06-30")) == (200000, 92000)
    joint = {"status": "married_filing_jointly", "born": "1985-06-15"}
    assert _iras(_lines(gift, answers=YES, spouse_born=OLD, **joint)) == (200000, 92000)  # type: ignore[arg-type]
    assert _iras(_lines(gift, answers=YES, **joint))[1] is None  # type: ignore[arg-type]


@pytest.mark.parametrize(("rolled", "expected"), [(10000, (10000, 0)), (4000, (10000, 4000)), (9000, (10000, 0)), (0, None)])
def test_a_plan_at_work_rolls_over_its_taxable_part_first(rolled: int, expected: tuple[int, int] | None) -> None:
    """26 USC 402(c)(2)."""
    lines = _lines(_form(10000, rolled=rolled, taxable=8000), answers=YES)
    found = lines["form1040.line-5a"][0], lines["form1040.line-5b"][0]
    assert found == (expected or (None, None))


def test_a_direct_rollover_from_a_plan_needs_no_amount() -> None:
    lines = _lines(_form(10000, "G", taxable=0), _form(5000, rolled=5000), answers=YES)
    assert (lines["form1040.line-5a"][0], lines["form1040.line-5b"][0]) == (10000, 0) and _iras(lines) == (5000, 0)


def test_a_rollover_code_g_shows_is_not_money_left_out_besides_it() -> None:
    lines = _lines(_form(5000, "G", rolled=5000, taxable=0), answers={LEFT_OUT: "no"})
    assert (lines["form1040.line-5a"][0], lines["form1040.line-5b"][0]) == (5000, 0)
    assert _lines(_form(5000, "G", rolled=6000, taxable=0), answers={LEFT_OUT: "no"})["form1040.line-5b"][0] is None
    assert _lines(_form(5000, "G", rolled=5000, taxable=5000), answers={LEFT_OUT: "no"})["form1040.line-5b"][0] is None


def test_a_plan_payment_with_nothing_taxed_can_be_rolled_over() -> None:
    lines = _lines(_form(5000, rolled=5000, taxable=0), answers=YES)
    assert (lines["form1040.line-5a"][0], lines["form1040.line-5b"][0]) == (5000, 0)


def test_the_extra_tax_is_on_the_taxed_part() -> None:
    assert _lines(_form(5000, "1", rolled=3000, charity=0), answers=YES, born="1985-06-15")["schedule2.line-8"][0] == 200
    assert _lines(_form(5000, "1", rolled=5000, charity=0), answers=YES, born="1985-06-15")["schedule2.line-8"][0] == 0
    assert _lines(_form(5000, "1", rolled=3000, taxable=5000), answers=YES, born="1985-06-15")["schedule2.line-8"][0] == 200


def test_the_savers_credit_asks_about_money_taken_out_and_not_rolled_over() -> None:
    saver = {**YES, "form8880.taxpayer-contributions": 1000}
    kept: dict[str, Any] = {"wages": 30000, "born": OLD}
    assert _lines(_form(5000, rolled=5000, charity=0), answers=saver, **kept)["schedule3.line-4"][0] == 100
    asked = _lines(_form(5000, rolled=0, charity=5000), answers=saver, **kept)["schedule3.line-4"]
    assert asked[0] is None and asked[1][0].startswith("How much did you take out of retirement plans")


def test_money_already_taxed_is_not_asked_about_when_all_of_it_was_rolled_over() -> None:
    basis = {**YES, "ira.already-taxed-money": "yes"}
    assert _iras(_lines(_form(5000, rolled=5000, charity=0), answers=basis)) == (5000, 0)
    assert _iras(_lines(_form(5000, rolled=4000, charity=0), answers=basis))[1] is None


def test_two_taxed_withdrawals_show_their_total_on_line_4a() -> None:
    assert _iras(_lines(_form(5000), _form(3000))) == (8000, 8000)


@pytest.mark.parametrize("general", [{}, {LEFT_OUT: "no"}, {LEFT_OUT: "yes"}])
def test_another_reason_holds_the_line_whatever_was_said_first(general: dict[str, str]) -> None:
    lines = _lines(_form(5000, "1"), answers={**general, OTHER: "yes"}, born="1985-06-15")
    for line in ("form1040.line-4b", "form1040.line-9", "schedule2.line-8"):
        assert lines[line][0] is None and lines[line][1], line


@pytest.mark.parametrize("plan", [_form(10000, "G", rolled=14000, taxable=0), _form(10000, rolled=0, charity=2000, taxable=10000)])
def test_an_amount_that_does_not_fit_the_form_is_asked_about_even_when_it_is_not_needed(plan: dict[str, Any]) -> None:
    value, says = _lines(plan, _form(1000, rolled=1000), answers=YES)["form1040.line-5b"]
    assert value is None and says


DEDUCTED = "ira.deducted-since-seventy-and-a-half"


@pytest.mark.parametrize(("deducted", "taxed"), [(0, 0), (1000, 1000), (5000, 5000), (9000, 5000)])
def test_ira_deductions_since_70_and_a_half_keep_that_much_of_a_gift_taxed(deducted: int, taxed: int) -> None:
    """26 USC 408(d)(8)(A)."""
    assert _iras(_lines(_form(5000, "Y7", rolled=0, charity=5000), answers={OTHER: "no", DEDUCTED: deducted})) == (5000, taxed)


def test_money_put_into_an_ira_asks_whether_it_makes_a_gift_taxable() -> None:
    said = {OTHER: "no", "ira.taxpayer-contributions": 1000, "ira.taxpayer-covered-at-work": "no"}
    value, says = _lines(_form(5000, "Y7", rolled=0, charity=5000), answers=said)["form1040.line-4b"]
    assert value is None and len(says) == 1 and says[0].startswith("An IRA sent a gift")
    gift = _form(5000, "Y7", rolled=0, charity=5000)
    # Earlier years are asked for, and this year comes from the record, so a later change can't leave it behind.
    for earlier, taxed in ((0, 1000), (2000, 3000), (9000, 5000)):
        lines = _lines(gift, answers={**said, DEDUCTED: earlier})
        assert _iras(lines) == (5000, taxed) and lines["schedule1.line-20"][0] == 1000
    assert _iras(_lines(gift, answers={**said, DEDUCTED: 1000, "ira.taxpayer-contributions": 0})) == (5000, 1000)


def test_a_deduction_that_depends_on_income_stops_beside_a_gift() -> None:
    """The deduction depends on income, and income on how much of the gift is taxed."""
    said = {OTHER: "no", "ira.taxpayer-contributions": 1000, DEDUCTED: 0}
    gift = _form(5000, "Y7", rolled=0, charity=5000)
    value, says = _lines(gift, answers=said)["form1040.line-4b"]
    assert value is None and len(says) == 1 and says[0].startswith("Did a retirement plan at a job cover you")
    value, says = _lines(gift, answers={**said, "ira.taxpayer-covered-at-work": "yes"})["form1040.line-4b"]
    assert value is None and "doesn't work the two out together yet" in says[1]
    assert _iras(_lines(gift, answers={OTHER: "no", "ira.taxpayer-covered-at-work": "yes"})) == (5000, 0)


def test_only_what_can_be_deducted_makes_a_gift_taxable() -> None:
    gift = _form(9000, "Y7", rolled=0, charity=9000)
    said = {OTHER: "no", DEDUCTED: 0, "ira.taxpayer-covered-at-work": "no"}
    value, says = _lines(gift, answers={**said, "ira.taxpayer-contributions": 8000}, wages=500)["form1040.line-4b"]
    assert value is None and says                                # more than the pay on the return
    value, says = _lines(gift, answers={**said, "ira.taxpayer-contributions": 9000})["form1040.line-4b"]
    assert value is None and len(says) == 1 and says[0].startswith("How much did you put")  # more than the most for the year
    paid = {**said, "ira.taxpayer-contributions": 8000, "ira.other-pay": 7500}
    assert _iras(_lines(gift, answers=paid, wages=500)) == (9000, 8000)
    # Earlier years alone can settle it, whatever this year's deduction is.
    covered = {**said, DEDUCTED: 9000, "ira.taxpayer-covered-at-work": "yes", "ira.taxpayer-contributions": 1000}
    assert _iras(_lines(gift, answers=covered)) == (9000, 9000)


def test_on_a_joint_return_only_the_older_spouses_excess_holds_the_gift() -> None:
    none = {OTHER: "no", DEDUCTED: 0, "ira.taxpayer-covered-at-work": "no", "ira.spouse-covered-at-work": "no"}
    gift = _form(9000, "Y7", rolled=0, charity=9000)
    lines = _lines(gift, answers={**none, "ira.taxpayer-contributions": 1000, "ira.spouse-contributions": 9000},
                   status="married_filing_jointly")
    assert _iras(lines) == (9000, 1000) and lines["schedule1.line-20"][0] is None
    value, says = _lines(gift, answers={**none, "ira.taxpayer-contributions": 1000, "ira.spouse-contributions": 9000},
                         status="married_filing_jointly", born="1985-06-15", spouse_born=OLD)["form1040.line-4b"]
    assert value is None and len(says) == 1 and says[0].startswith("How much did your spouse put")


def test_a_separate_return_asks_whether_a_plan_covers_the_spouse() -> None:
    said = {OTHER: "no", DEDUCTED: 0, "ira.taxpayer-contributions": 1000, "ira.taxpayer-covered-at-work": "no",
            "mfs-lived-apart-all-year": "no", "income.divided-under-community-property-law": "no",
            "standard-deduction.spouse-itemizes": "no"}
    gift = _form(5000, "Y7", rolled=0, charity=5000)
    value, says = _lines(gift, answers=said, status="married_filing_separately")["form1040.line-4b"]
    assert value is None and len(says) == 1 and "cover your spouse" in says[0]
    assert _iras(_lines(gift, answers={**said, "ira.spouse-covered-at-work": "no"}, status="married_filing_separately")) == (5000, 1000)
    apart = {**said, "mfs-lived-apart-all-year": "yes"}
    assert _iras(_lines(gift, answers=apart, status="married_filing_separately")) == (5000, 1000)


def test_a_younger_spouse_who_puts_money_in_does_not_make_the_gift_taxable() -> None:
    said = {OTHER: "no", "ira.spouse-contributions": 1000, "ira.spouse-covered-at-work": "no"}
    gift = _form(5000, "Y7", rolled=0, charity=5000)
    assert _iras(_lines(gift, answers=said, status="married_filing_jointly")) == (5000, 0)
    # Two people who are old enough: whose gift and whose deduction it is isn't known.
    assert _iras(_lines(gift, answers={**said, DEDUCTED: 1000}, status="married_filing_jointly", spouse_born=OLD))[1] is None
    both = {OTHER: "no", DEDUCTED: 2000}
    assert _iras(_lines(gift, answers=both, status="married_filing_jointly", spouse_born=OLD))[1] is None
    assert _iras(_lines(gift, answers={OTHER: "no"}, status="married_filing_jointly", spouse_born=OLD)) == (5000, 0)
    # A date of birth that could make them two is asked for.
    for more in (said, both):
        value, says = _lines(gift, answers=more, status="married_filing_jointly", spouse_born=None)["form1040.line-4b"]
        assert value is None and any("date of birth" in s or "born" in s for s in says), says

@pytest.mark.parametrize(("born", "spouse_born", "asked"), [
    ("1985-06-15", None, "your spouse"), (None, "1985-06-15", "you"), (None, OLD, ""), (OLD, None, "")])
def test_a_gift_asks_for_the_date_of_birth_that_is_missing(born: str | None, spouse_born: str | None, asked: str) -> None:
    value, says = _lines(_form(5000, rolled=0, charity=1000), answers=YES, status="married_filing_jointly", born=born,
                         spouse_born=spouse_born)["form1040.line-4b"]
    if not asked:
        assert value == 4000
    else:
        assert value is None and len(says) == 1 and ("spouse" in says[0]) is (asked == "your spouse"), says


def test_all_of_a_partly_taxed_plan_rolled_over_is_not_money_taken_out() -> None:
    saver = {**YES, "form8880.taxpayer-contributions": 1000}
    assert _lines(_form(10000, rolled=10000, taxable=8000), answers=saver, wages=30000)["schedule3.line-4"][0] == 100


def test_the_filing_status_is_asked_only_when_a_gift_depends_on_it() -> None:
    def line(form: dict[str, Any], answers: dict[str, str]) -> Any:
        return _lines(form, answers=answers, status="")["form1040.line-4b"][0]

    assert line(_form(5000), {LEFT_OUT: "no"}) == 5000
    assert line(_form(5000, rolled=5000), YES) == 0
