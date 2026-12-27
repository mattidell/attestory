"""Social Security tax withheld over the limit (Schedule 3, line 11), from box 4 of each Form W-2.

Synthetic ``demo.*`` returns only. For 2025 one person owes at most $10,918.20, on $176,100 of wages.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

Form = tuple[int, float | None, str | None]  # box 1, box 4, and whether it is the spouse's
ASK4 = "Enter the Social Security tax withheld in box 4"
BOX3 = "Does box 3 of the Forms W-2 of any one person add up to more than $176,100"
WHOSE = ("Is this Form W-2 your spouse's? Answer no for your own. If you aren't filing a joint return, your spouse's forms "
         "don't belong on it: remove this form if it is theirs.")


def _model(*forms: Form, joint: bool = False, status: str = "single", answers: dict[str, Any] | None = None) -> dict[str, Any]:
    r = Return()
    for index, (wages, box4, spouses) in enumerate(forms):
        keys = {"employer": r.entity(f"employer-{index}", "employer", f"Demo employer {index}"),
                "w2-slip": r.entity(f"w2-{index}", "w2-slip", f"Demo W-2 {index}")}
        r.member("w2", "w2.box1-wages", keys, wages)
        r.member("w2-box2", "w2.box2-withholding", keys, wages // 4)
        if box4 is not None:
            r.member("w2-box4", "w2.box4-social-security", keys, box4)
        if spouses is not None:
            r.answer("w2.is-spouses", spouses, keys)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "married_filing_jointly" if joint else status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if joint:
        r.answer("birth-date.spouse", "1985-06-15")
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


def _line(*forms: Form, joint: bool = False, status: str = "single", answers: dict[str, Any] | None = None) -> dict[str, Any]:
    model = _model(*forms, joint=joint, status=status, answers=answers)
    [line] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + "schedule3.line-11"]
    return {"value": line.get("value"), "says": [reason["sentence"] for reason in line.get("reasons", ())]}


@pytest.mark.parametrize(("forms", "asked"), [
    ((), False),
    (((190000, None, None),), False),                          # one employer stops by itself
    (((90000, None, None), (86100, None, None)), False),       # exactly the wages the tax stops at
    (((90000, None, None), (86101, None, None)), True),
])
def test_one_person_is_asked_for_box_4_only_when_too_much_is_possible(forms: tuple[Form, ...], asked: bool) -> None:
    line = _line(*forms)
    if asked:
        assert len(line["says"]) == 1 and line["says"][0].startswith(ASK4)
    else:
        assert line == {"value": 0, "says": []}


@pytest.mark.parametrize(("forms", "credit"), [
    (((100000, 6200, None), (100000, 6200, None)), 1482),      # 12,400 less 10,918.20, rounded once
    (((90000, 5580, None), (86100, 5338.2, None)), 0),         # exactly the limit
    (((200000, 12000, None), (50000, 3100, None)), 3100),      # one employer took too much: only 10,918.20 counts
    (((200000, 12000, None),), 0),
    (((80000, 6200, None), (80000, 6200, None)), 1482),        # box 1 is within the limit and box 4 is not
    (((60000, 3100, None), (60000, 3100, None), (60000, 3100, None), (40000, 2480, None)), 862),
])
def test_the_credit_for_one_person(forms: tuple[Form, ...], credit: int) -> None:
    assert _line(*forms) == {"value": credit, "says": []}


def test_a_couple_with_one_job_each_only_says_whose_is_whose() -> None:
    assert _line((150000, None, None), (150000, None, None), joint=True)["says"] == [WHOSE]
    assert _line((150000, None, "no"), (150000, None, "yes"), joint=True) == {"value": 0, "says": []}


def test_every_form_needs_its_answer() -> None:
    assert _line((150000, None, "no"), (150000, None, None), joint=True)["says"] == [WHOSE]
    assert _line((100000, 6200, None), (100000, 6200, None), joint=True)["says"] == [WHOSE]


def test_each_spouse_has_their_own_limit() -> None:
    forms = ((100000, 6200, "yes"), (100000, 6200, "yes"), (100000, 6200, "no"))
    assert _line(*forms, joint=True) == {"value": 1482, "says": []}
    both = ((100000, 6200, "yes"), (100000, 6200, "yes"), (100000, 6200, "no"), (100000, 6200, "no"))
    assert _line(*both, joint=True) == {"value": 2964, "says": []}


def test_a_couple_is_asked_for_box_4_only_when_one_of_them_could_be_over() -> None:
    jobs = ((100000, None, "yes"), (100000, None, "yes"), (50000, None, "no"))
    line = _line(*jobs, joint=True)
    assert len(line["says"]) == 1 and line["says"][0].startswith(ASK4)
    jobs = ((60000, None, "yes"), (60000, None, "yes"), (100000, None, "no"))
    assert _line(*jobs, joint=True) == {"value": 0, "says": []}


def test_a_couple_within_the_limit_together_is_not_asked_whose_form_it_is() -> None:
    assert _line((30000, 1860, None), (30000, 1860, None), joint=True) == {"value": 0, "says": []}


def test_a_form_without_box_4_waits_when_another_has_it() -> None:
    line = _line((100000, 6200, None), (100000, None, None))
    assert len(line["says"]) == 1 and line["says"][0].startswith(ASK4)


def test_a_separate_return_is_one_person() -> None:
    forms = ((100000, 6200, None), (100000, 6200, None))
    assert _line(*forms, status="married_filing_separately") == {"value": 1482, "says": []}


def test_box_3_within_the_limit_is_an_assumption_only_with_more_than_one_form() -> None:
    def assumed(*forms: Form) -> bool:
        nodes = _model(*forms)["assumptionTree"]["nodes"].values()
        return any(str(n["symbol"]).startswith(P + "w2.box3-within") and n["assumed"] for n in nodes)

    assert not assumed((48000, None, None))
    assert not assumed((44000, None, None), (44050, None, None))  # half the limit
    assert assumed((44000, None, None), (44051, None, None))
    assert not assumed((80000, 4960, None), (80000, 4960, None))


def test_box_3_is_asked_about_when_nothing_is_assumed() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "return-level-lines", "value": "off"}]}}
    jobs = ((80000, None, None), (80000, None, None))
    says = _line(*jobs, answers=off)["says"]
    assert len(says) == 1 and says[0].startswith(BOX3)
    for enough in (((160000, None, None),), ((30000, None, None), (20000, None, None))):
        assert _line(*enough, answers=off) == {"value": 0, "says": []}
    says = _line(*jobs, answers={"w2.box3-within-social-security-limit": "no"})["says"]
    assert says[0].startswith(ASK4)


def test_forms_not_assumed_complete_are_confirmed_first() -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "w2", "value": "off"}]}}
    says = _line((100000, 6200, None), (100000, 6200, None), answers=off)["says"]
    assert len(says) == 1 and says[0].startswith("Have you recorded")


def test_an_answer_about_box_3_comes_before_low_wages() -> None:
    says = _line((30000, None, None), (20000, None, None), answers={"w2.box3-within-social-security-limit": "no"})["says"]
    assert len(says) == 1 and says[0].startswith(ASK4)
