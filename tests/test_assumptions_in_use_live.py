"""An assumption left off the list changes nothing on the return when it is reversed.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

import json
from functools import cache
from typing import Any

import pytest

from tests import core_v1
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

# Reversing one of these changes the return through a listed assumption about the same thing.
SAID_BY = {
    # Nothing was sold, and there was no other capital gain or loss.
    **dict.fromkeys((
        "exception1.no-capital-losses", "exception1.no-qof-deferral", "exception1.no-boxes-2b-2c-2d",
        "f1099b.noncovered-sold.source-closure", "f1099b.code-b-sold.source-closure", "f8949.no1099b-sold.source-closure",
        "schedule-d-boundary.no-form8949-sources", "schedule-d-boundary.no-lines-18-19-sources",
        "schedule-d-boundary.no-other-schedule-d-sources",
        "schedule-d-boundary.noncovered-in-class", "schedule-d-boundary.form8949-in-class",
        "schedule-d-boundary.form8949-code-b-in-class",
    ), "exception1.only-box2a-capital-gains"),
    # Income left out on Form 2555 goes on Schedule 1, line 8d.
    **dict.fromkeys(("income-exclusions.no-form-2555", "ctc.sch8812.no-form-2555-line45-or-line50-amount"),
                    "w2g-scope.no-sch1-other-income-except-w2g"),
    **dict.fromkeys(("income-exclusions.no-form-4563", "income-exclusions.no-excluded-puerto-rico-income"),
                    "ctc.no-puerto-rico-or-4563-exclusion"),
    "eic.not-claimable-as-dependent": "standard-deduction.can-be-claimed-as-dependent",
    "sli-scope.not-claimed-as-dependent": "standard-deduction.can-be-claimed-as-dependent",
    # Someone who was a student is asked whether the list of students is complete.
    "form8880.taxpayer-not-student": "form8863.student-roster",
}


def _run(r: Return | None = None, **answers: Any) -> tuple[dict[str, tuple[Any, Any]], set[str]]:
    r = r or Return()
    _wages(r, 48000, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model = saved["model"]
    lines = {s["field"]["id"]: (s["resolved"]["disposition"], s["resolved"].get("value")) for s in model["sections"]}
    nodes = model["assumptionTree"]["nodes"].values()
    assumed = {name.removeprefix(P) for node in nodes if node["assumed"]
               for name in (node["node"], *(item["source"] for item in node["assumed"]))}
    # A list taken to be complete is an assumption too.
    assumed |= {closed["family"].removeprefix(P) for node in nodes for closed in node.get("postureClosedFamilies", ())}
    return lines, assumed


@cache
def _plain() -> tuple[dict[str, tuple[Any, Any]], set[str]]:
    return _run()


def _pin(fact_type: dict[str, str]) -> tuple[str, str]:
    return fact_type["id"], fact_type["version"]


def _reversals() -> dict[str, Any]:
    """Every answer about the whole return that can be assumed, with an opposite one."""
    bodies = [json.loads(path.read_text()) for path in core_v1.CONTENT.glob("*.json")]
    # Some fact types have an earlier version still in the tree, so each is read by its exact version.
    declared = {(fact["id"], fact["version"]): fact for body in bodies for fact in body.get("fact_types", ())}
    parameters = {body["id"]: body["values"] for body in bodies if body.get("schema") == "parameter-declaration.v1"}
    assumed = {
        _pin(layered["node"]["fact_type"]): layered["standing_default"]["value"]
        for body in bodies if "standing_default" in (layered := body.get("layered", {}))
    } | {
        _pin(binding["fact_type"]): parameters[declared[_pin(binding["fact_type"])]["optional_default"]["parameter"]["id"]]
        for binding in core_v1.package()["input_bindings"]
        if binding["mode"] == "optional_default" and binding.get("posture_scope")
    }
    found: dict[str, Any] = {}
    for fact, value in assumed.items():
        if fact not in declared or [key["name"] for key in declared[fact]["identity_keys"]] != ["tax-year"]:
            continue
        schema = declared[fact]["value_schema"]
        if value in ("yes", "no"):
            found[fact[0].removeprefix(P)] = "no" if value == "yes" else "yes"
        elif schema.get("type") in ("number", "boolean"):
            found[fact[0].removeprefix(P)] = 500 if schema["type"] == "number" else not json.loads(str(value).lower())
    return found


@pytest.mark.parametrize("fact", sorted(_reversals()))
def test_an_unlisted_assumption_changes_nothing(fact: str) -> None:
    lines, assumed = _plain()
    if fact in assumed:
        pytest.skip("listed")
    if fact in SAID_BY:
        assert SAID_BY[fact] in assumed
    else:
        assert _run(**{fact: _reversals()[fact]})[0] == lines


def _interest(*withheld: int | None) -> Return:
    r = Return()
    for index, box4 in enumerate(withheld):
        keys = {"payer": r.entity(f"bank-{index}", "interest-payer", f"Demo bank {index}"),
                "statement": r.entity(f"1099-{index}", "1099int-statement", f"Demo 1099-INT {index}")}
        r.member("f1099int.b1", "f1099int.box1-interest", keys, 340)
        if box4 is not None:
            r.member("f1099int.b4", "f1099int.box4-withholding", keys, box4)
    return r


@pytest.mark.parametrize(("withheld", "listed"), [((None,), True), ((12, None), True), ((12, 7), False)])
def test_a_blank_box_is_listed_beside_a_filled_one(withheld: tuple[int | None, ...], listed: bool) -> None:
    lines, assumed = _run(_interest(*withheld))
    assert lines[P + "form1040.line-25b"][1] == sum(box4 or 0 for box4 in withheld)
    assert ("f1099int.box4-withholding" in assumed) is listed
