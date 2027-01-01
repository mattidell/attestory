"""A Form SSA-1099 that is the spouse's, or whose boxes don't agree. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

JOINT, SEPARATE = "married_filing_jointly", "married_filing_separately"
WHOSE, BOX_5 = "Whose is this Form SSA-1099", "Enter the net benefits in box 5 of this Form SSA-1099"
BENEFITS, WITHHELD, WAGES = "form1040.line-6a", "form1040.line-25b", "form1040.line-1a"


Form = tuple[str | None, int | None, int | None, int]


def _model(status: str, *forms: Form, answers: dict[str, Any] | None = None,
           withheld: tuple[int | None, ...] = (100, 100), box_5: bool = True) -> dict[str, Any]:
    """Each form is whose it is and boxes 3, 4 and 5; ``None`` is not recorded. ``withheld`` is box 6 of each; ``box_5`` leaves out the last box 5."""
    r = Return()
    _wages(r, 60000, 0)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1955-06-15")
    if status == JOINT:
        r.answer("birth-date.spouse", "1955-06-15")
    for index, (whose, paid, repaid, net) in enumerate(forms):
        keys = {"statement": r.entity(f"ssa-{index}", "ssa1099-statement", f"Demo SSA-1099 {index}")}
        for fact, value in (("box3-benefits-paid", paid), ("box4-repayment", repaid), ("recipient", whose)):
            if value is not None:
                r.answer(f"ssa1099.{fact}", value, keys)
        if box_5 or index < len(forms) - 1:
            r.member("ssa1099.benefits", "ssa1099.box5-net-benefits", keys, net)
        if withheld[index] is not None:
            r.member("ssa1099.b6", "ssa1099.box6-voluntary-withholding", keys, withheld[index])
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


def _line(model: dict[str, Any], line: str) -> tuple[Any, list[tuple[Any, str]]]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return found.get("value"), [(reason.get("memberLabel"), reason["sentence"]) for reason in found.get("reasons", ())]


MINE, THEIRS = ("taxpayer", 10000, 0, 10000), ("spouse", 8000, 500, 7500)


def test_both_spouses_forms_count_on_a_joint_return() -> None:
    model = _model(JOINT, MINE, THEIRS)
    assert (_line(model, BENEFITS), _line(model, WITHHELD)) == ((17500, []), (200, []))


@pytest.mark.parametrize("status", [SEPARATE, "single"])
def test_a_spouses_form_waits_on_any_other_return_and_is_named(status: str) -> None:
    model = _model(status, MINE, THEIRS)
    for line in (BENEFITS, WITHHELD):
        value, [(form, sentence)] = _line(model, line)
        assert value is None and form == "Demo SSA-1099 1" and sentence.startswith(WHOSE), line
        assert "remove this form if it is theirs" in sentence
    # The rest of the return is still worked out.
    assert _line(model, WAGES) == (60000, [])


@pytest.mark.parametrize("boxes", [(10000, 500, 10000), (10000, 0, 1000), (500, 800, 0), (500, None, 9000)])
def test_boxes_that_do_not_agree_wait_and_name_the_form(boxes: tuple[int, int | None, int]) -> None:
    model = _model("single", MINE, ("taxpayer", *boxes))
    value, [(form, sentence)] = _line(model, BENEFITS)
    assert value is None and form == "Demo SSA-1099 1" and sentence.startswith(BOX_5)
    # Those boxes don't change the tax withheld.
    assert _line(model, WAGES) == (60000, []) and _line(model, WITHHELD) == (200, [])


@pytest.mark.parametrize("nothing", [0, None])
def test_a_wrong_form_that_withheld_nothing_leaves_the_withholding_alone(nothing: int | None) -> None:
    model = _model(SEPARATE, MINE, THEIRS, withheld=(100, nothing))
    assert _line(model, BENEFITS)[0] is None and _line(model, WITHHELD) == (100, [])


def test_tax_withheld_on_a_spouses_form_waits_without_its_box_5_too() -> None:
    value, [(form, sentence)] = _line(_model("single", MINE, THEIRS, box_5=False), WITHHELD)
    assert value is None and form == "Demo SSA-1099 1" and sentence.startswith(WHOSE)
    # As for any other form, line 6a asks for the box that is missing, and the tax withheld counts.
    model = _model("single", MINE, MINE, box_5=False)
    assert _line(model, WITHHELD) == (200, []) and _line(model, BENEFITS)[1][0][1].startswith(BOX_5)


def test_a_list_not_known_to_be_complete_is_what_is_asked_about() -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "ssa1099.benefits", "value": "off"}]}}
    _, [(_, sentence)] = _line(_model("single", MINE, answers=off), BENEFITS)
    assert not sentence.startswith((WHOSE, BOX_5))


@pytest.mark.parametrize("form", [(None, None, None, 9000), ("taxpayer", 9500, None, 9000), (None, None, 500, 9000)],
                         ids=["box-5-alone", "no-box-4", "no-box-3"])
def test_box_5_is_enough(form: Form) -> None:
    for status in ("single", SEPARATE, JOINT):
        model = _model(status, form)
        assert (_line(model, BENEFITS), _line(model, WITHHELD)) == ((9000, []), (100, []))


def test_railroad_benefits_are_recorded_not_ruled_out() -> None:
    """Box 5 of Form RRB-1099 goes on line 6a like box 5 of Form SSA-1099."""
    model = _model("single", MINE)
    statements = str(model["assumptionTree"])
    assert "no Form SSA-1042S and no foreign social security statement" in statements and "You received no Form RRB-1099" not in statements
    [field] = [s["field"] for s in model["sections"] if s["field"]["id"] == P + BENEFITS]
    assert "RRB-1099" in field["dispositions"]["published_value"]["explain"]


def test_a_form_known_only_by_whose_it_is_asks_for_box_5() -> None:
    model = _model("single", MINE, ("taxpayer", None, None, 0), withheld=(100, None), box_5=False)
    assert _line(model, BENEFITS)[1][0][1].startswith(BOX_5)
