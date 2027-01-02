"""Home improvement credit (Form 5695, Part II): what each purchase comes to, within the limits.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

F = "form5695."
COST, KIND, STANDARD, HOME, NEW = (
    F + "item." + name for name in ("cost", "kind", "meets-standard", "in-your-home", "for-a-new-home"))
PURCHASES = F + "purchases"
INSULATION, DOOR, WINDOW, AIR, WATER, FURNACE, PANEL, AUDIT, PUMP = (
    "insulation", "exterior-door", "window-or-skylight", "central-air-conditioner", "water-heater", "furnace-or-boiler",
    "electrical-panel-or-wiring", "energy-audit", "heat-pump-or-biomass")
Model = dict[str, Any]
Item = tuple[str | None, float, dict[str, str]]  # what it was, what it cost, and any other answer about it


def _item(kind: str | None, cost: float, standard: str | None = "yes", **answers: str) -> Item:
    more = {F + "item." + name.replace("_", "-"): value for name, value in answers.items()}
    return kind, cost, more | ({STANDARD: standard} if standard else {})


def _model(wages: int, items: tuple[Item, ...], answers: dict[str, Any] | None = None) -> Model:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, wages)
    r.member("w2-box2", "w2.box2-withholding", keys, 0)
    for index, (kind, cost, more) in enumerate(items):
        what = {"purchase": r.entity(f"purchase-{index}", "home-improvement", f"Demo purchase {index}")}
        r.member(PURCHASES, COST, what, cost)
        for fact, value in (({KIND: kind} if kind else {}) | more).items():
            r.answer(fact, value, what)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str = "schedule3.line-5b") -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return {"value": found.get("value"), "reasons": found.get("reasons", [])}


def _credit(*items: Item, wages: int = 90000) -> Any:
    return _line(_model(wages, items))["value"]


def _assumed(model: Model) -> set[str]:
    return {item["source"].removeprefix(P).partition("|")[0] for node in model["assumptionTree"]["nodes"].values()
            for item in node["assumed"] if F + "item." in item["source"]}


@pytest.mark.parametrize(("kind", "cost", "credit"), [
    (INSULATION, 1000, 300), (INSULATION, 5000, 1200),
    (DOOR, 500, 150), (DOOR, 2000, 250),
    (WINDOW, 1000, 300), (WINDOW, 3000, 600),
    (AIR, 9000, 600), (WATER, 9000, 600), (FURNACE, 9000, 600),
    (AUDIT, 300, 90), (AUDIT, 900, 150),
    (PUMP, 4000, 1200), (PUMP, 12000, 2000),
])
def test_each_kind_has_its_own_limit(kind: str, cost: int, credit: int) -> None:
    assert _credit(_item(kind, cost)) == credit


@pytest.mark.parametrize(("costs", "credit"), [
    ((2000, 600), 430), ((2000, 2000), 500), ((2000, 2000, 2000), 500), ((400, 400, 400), 360),
])
def test_doors_share_a_limit(costs: tuple[int, ...], credit: int) -> None:
    assert _credit(*(_item(DOOR, cost) for cost in costs)) == credit


def test_everything_but_heat_pumps_shares_a_limit() -> None:
    assert _credit(_item(WINDOW, 3000), _item(AIR, 9000), _item(DOOR, 2000)) == 1200
    assert _credit(_item(WINDOW, 3000), _item(AIR, 9000), _item(DOOR, 2000), _item(PUMP, 12000)) == 3200
    assert _credit(_item(WINDOW, 1000), _item(WINDOW, 500)) == 450


def test_electrical_work_counts_only_with_something_it_runs() -> None:
    assert _credit(_item(PANEL, 1000)) == 0
    assert _credit(_item(PANEL, 1000), _item(INSULATION, 1000)) == 300
    assert _credit(_item(PANEL, 1000), _item(PUMP, 1000)) == 600
    assert _credit(_item(PANEL, 1000), _item(PUMP, 1000, "no")) == 0


@pytest.mark.parametrize("fails", [
    _item(WINDOW, 1000, "no"), _item(WINDOW, 1000, in_your_home="no"), _item(WINDOW, 1000, for_a_new_home="yes"),
])
def test_an_improvement_that_fails_a_test_counts_for_nothing(fails: Item) -> None:
    assert _credit(fails) == 0
    assert _credit(fails, _item(WINDOW, 500)) == 150


def test_it_stops_at_the_tax_left() -> None:
    model = _model(20000, (_item(PUMP, 12000),))
    assert 0 < _line(model)["value"] < 2000
    assert _line(model, "form1040.line-24")["value"] == 0


def test_with_no_tax_left_nothing_is_asked_or_assumed() -> None:
    model = _model(10000, (_item(None, 5000, None),))
    assert _line(model)["value"] == 0
    assert _assumed(model) == set()


def test_what_is_asked_and_assumed_about_a_purchase() -> None:
    assert _assumed(_model(90000, (_item(WINDOW, 1000),))) == {HOME, NEW}
    asks = [(r["memberLabel"], r["sentence"].partition("?")[0]) for r in _line(_model(
        90000, (_item(WINDOW, 1000), _item(None, 1000), _item(DOOR, 1000, None))))["reasons"]]
    assert sorted(asks) == [
        ("Demo purchase 1", "What was this improvement"),
        ("Demo purchase 2", "Was this new when you got it, up to the 2025 energy standard for its kind, and does it have the "
                            "product ID number (QMID) Form 5695 asks for"),
    ]
    assert _credit(_item(None, 0, None)) == 0


@pytest.mark.parametrize("items", [(), (_item(WINDOW, 1000),)])
def test_a_list_not_known_to_be_complete_is_asked_about(items: tuple[Item, ...]) -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + PURCHASES, "value": "off"}]}}
    [reason] = _line(_model(90000, items, off))["reasons"]
    assert reason["sentence"].startswith("Have you listed everything put in any home you lived in")
    assert _line(_model(10000, items, off))["value"] == 0


def test_each_line_of_the_form_is_rounded() -> None:
    # Lines 18b and 20d: $300.60 each.
    assert _credit(_item("insulation", 1002), _item("window-or-skylight", 1002)) == 602
