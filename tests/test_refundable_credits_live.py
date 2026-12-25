"""Refundable credits and other payments, from the amount entered to the refund.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

COLLEGE = "payments.american-opportunity-credit"
EDUCATION = "schedule3.credit-education"
MARKETPLACE = "schedule3.premium-tax-credit"
EXTENSION = "schedule3.paid-with-extension"
SOCIAL_SECURITY = "schedule3.excess-social-security-tax"
OTHER = "lines29-31-scope.no-other-refundable-credits"
ASKS_ESTIMATED = "Enter the estimated tax payments you made for 2025"


def _run(jobs: tuple[int, ...], answers: dict[str, Any], *, withheld: float = 0.3) -> dict[str, Any]:
    r = Return()
    for index, wages in enumerate(jobs):
        keys = {"employer": r.entity(f"employer-{index}", "employer", f"Demo employer {index}"),
                "w2-slip": r.entity(f"w2-{index}", "w2-slip", f"Demo W-2 {index}")}
        r.member("w2", "w2.box1-wages", keys, wages)
        r.member("w2-box2", "w2.box2-withholding", keys, int(wages * withheld))
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}


def _says(resolved: dict[str, Any]) -> list[str]:
    return [reason["sentence"] for reason in resolved.get("reasons", ())]


def test_none_is_assumed() -> None:
    lines = _run((48000,), {})
    assert [lines[line]["value"] for line in ("form1040.line-29", "schedule3.line-15", "form1040.line-32")] == [0, 0, 0]


def test_each_amount_reaches_the_refund() -> None:
    before = _run((48000,), {})
    after = _run((48000,), {COLLEGE: 1000, MARKETPLACE: 300, EXTENSION: 200, SOCIAL_SECURITY: 50, EDUCATION: 0})
    assert after["form1040.line-29"]["value"] == 1000
    assert [after[f"schedule3.line-{line}"]["value"] for line in ("9", "10", "11", "15")] == [300, 200, 50, 550]
    assert after["form1040.line-32"]["value"] == 1550
    assert after["form1040.line-34"]["value"] - before["form1040.line-34"]["value"] == 1550


@pytest.mark.parametrize(("jobs", "asked"), [
    ((90000, 86100), False),    # together exactly the wages Social Security tax stops at
    ((90000, 86101), True),
    ((190000,), False),         # one employer stops withholding by itself
])
def test_excess_social_security_tax_is_asked_about_only_when_possible(jobs: tuple[int, ...], asked: bool) -> None:
    line = _run(jobs, {})["schedule3.line-11"]
    if asked:
        assert _says(line)[0].startswith("How much Social Security or tier 1 railroad retirement tax over $10,918.20")
        assert _run(jobs, {SOCIAL_SECURITY: 62})["schedule3.line-11"]["value"] == 62
    else:
        assert line["value"] == 0


def test_paying_with_an_extension_still_asks_about_estimated_payments() -> None:
    """It is paid after the year ends, so it doesn't show that enough was paid during it."""
    lines = _run((48000,), {EXTENSION: 3635}, withheld=0)
    assert _says(lines["form1040.line-26"])[0].startswith(ASKS_ESTIMATED)
    lines = _run((48000,), {EXTENSION: 3635, "payments.estimated-and-prior-year-applied": 0}, withheld=0)
    assert lines["form1040.line-37"]["value"] == 0
    assert _says(lines["form1040.line-38"])[0].startswith("Did you pay less on time for 2025")


def test_the_refundable_college_credit_asks_for_its_other_part() -> None:
    line = _run((48000,), {COLLEGE: 1000})["schedule3.line-3"]
    assert _says(line)[0].startswith("What do lines 9 and 18 of Form 8863 add up to?")
    assert _run((48000,), {COLLEGE: 1000, EDUCATION: 1500})["schedule3.line-3"]["value"] == 1500
    assert _run((48000,), {EDUCATION: 1500})["form1040.line-29"]["value"] == 0


def test_with_assumptions_off_one_job_is_not_asked_about_excess_tax() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "return-level-lines", "value": "off"}]}}
    assert _run((48000,), off)["schedule3.line-11"]["value"] == 0
    assert _says(_run((48000, 20000), off)["schedule3.line-11"])[0].startswith("How much Social Security")


def test_another_refundable_credit_stops_the_total_and_says_why() -> None:
    lines = _run((48000,), {MARKETPLACE: 1000, OTHER: "no"})
    assert lines["schedule3.line-9"]["value"] == 1000
    says = _says(lines["form1040.line-32"])
    assert says[0].startswith("Do you claim the refundable adoption credit")
    assert "doesn't work those out" in says[1]
