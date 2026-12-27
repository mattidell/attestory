"""A Form W-2 recorded as the spouse's belongs only on a joint return.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

WHOSE = "Is this Form W-2 your spouse's? Answer no for your own."


def _line(status: str | None, *spouses: str | None, line: str = "form1040.line-1a") -> tuple[Any, list[tuple[Any, str]]]:
    """A line's value and reasons on a return with one Form W-2 of $40,000 for each answer to whose it is."""
    r = Return()
    for index, answer in enumerate(spouses):
        keys = {"employer": r.entity(f"employer-{index}", "employer", f"Demo employer {index}"),
                "w2-slip": r.entity(f"w2-{index}", "w2-slip", f"Demo W-2 {index}")}
        r.member("w2", "w2.box1-wages", keys, 40000)
        r.member("w2-box2", "w2.box2-withholding", keys, 0)
        if answer:
            r.answer("w2.is-spouses", answer, keys)
    if status:
        r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    r.answer("birth-date.spouse", "1985-06-15")
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    [found] = [s["resolved"] for s in saved["model"]["sections"] if s["field"]["id"] == P + line]
    return found.get("value"), [(reason.get("memberLabel"), reason["sentence"]) for reason in found.get("reasons", [])]


def test_a_joint_return_takes_both_spouses_forms() -> None:
    assert _line("married_filing_jointly", "no", "yes") == (80000, [])


@pytest.mark.parametrize("line", ["form1040.line-1a", "form1040.line-24", "form1040.line-25a"])
@pytest.mark.parametrize("status", ["single", "married_filing_separately", "head_of_household"])
def test_any_other_return_says_which_form_is_the_spouses(status: str, line: str) -> None:
    value, reasons = _line(status, "no", "yes", None, line=line)
    [(form, sentence)] = [reason for reason in reasons if reason[0]]
    assert (value, form) == (None, "Demo W-2 1")
    assert sentence.startswith(WHOSE)
    assert "remove this form if it is theirs" in sentence


def test_a_form_nobody_said_is_the_spouses_is_not_asked_about() -> None:
    assert _line("married_filing_separately", None, "no") == (80000, [])


def test_filing_status_is_asked_first() -> None:
    assert _line(None, None) == (40000, [])
    value, [(form, sentence)] = _line(None, "yes")
    assert (value, form) == (None, None)
    assert sentence.startswith("What is your filing status")


def test_each_form_that_is_the_spouses_is_named() -> None:
    _, reasons = _line("married_filing_separately", "yes", "no", "yes")
    assert [form for form, _ in reasons] == ["Demo W-2 0", "Demo W-2 2"]


@pytest.mark.parametrize("fix", ["answer", "status"])
def test_correcting_either_answer_settles_it(fix: str) -> None:
    r = Return()
    forms = []
    for index, answer in enumerate(("no", "yes")):
        keys = {"employer": r.entity(f"employer-{index}", "employer", f"Demo employer {index}"),
                "w2-slip": r.entity(f"w2-{index}", "w2-slip", f"Demo W-2 {index}")}
        r.member("w2", "w2.box1-wages", keys, 40000)
        r.member("w2-box2", "w2.box2-withholding", keys, 3000)
        r.answer("w2.is-spouses", answer, keys)
        forms.append(keys)
    r.answer("filing-status", "married_filing_separately")
    r.answer("birth-date.taxpayer", "1985-06-15")
    r.answer("birth-date.spouse", "1985-06-15")
    if fix == "answer":
        r.answer("w2.is-spouses", "no", forms[1])
    else:
        r.answer("filing-status", "married_filing_jointly")
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    lines = {s["field"]["id"].removeprefix(P): s["resolved"].get("value") for s in saved["model"]["sections"]}
    assert (lines["form1040.line-1a"], lines["form1040.line-25a"]) == (80000, 6000)
