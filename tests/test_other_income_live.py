"""Other income on Schedule 1: one list, whose kind decides the line.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

ITEMS, AMOUNT, KIND = "other-income.items", "other-income.item.amount", "other-income.item.kind"
SCOPE = "w2g-scope.no-sch1-other-income-except-w2g"
LINES = {"canceled-debt": "8c", "alaska-dividend": "8g", "jury-duty": "8h", "prize": "8i", "hobby": "8j", "other": "8z"}
Model = dict[str, Any]


def _model(items: tuple[tuple[str | None, float], ...], answers: dict[str, Any] | None = None, *,
           w2g: float | None = None, losses: float | None = None, itemized: float = 0) -> Model:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, 60000)
    r.member("w2-box2", "w2.box2-withholding", keys, 0)
    for index, (kind, amount) in enumerate(items):
        what = {"income": r.entity(f"income-{index}", "other-income", f"Demo income {index}")}
        r.member(ITEMS, AMOUNT, what, amount)
        if kind:
            r.answer(KIND, kind, what)
    if w2g is not None:
        slip = {"payer": r.entity("casino", "gambling-payer", "Demo casino"),
                "statement": r.entity("w2g", "w2g-statement", "Demo W-2G")}
        r.member("w2g.b1", "w2g.box1-winnings", slip, w2g)
    if losses is not None:
        r.member("gambling.losses", "gambling.loss", {"loss": r.entity("loss", "gambling-loss-entry", "Demo losses")}, losses)
    if itemized:
        what = {"deduction": r.entity("deduction", "itemized-deduction", "Demo gift")}
        r.member("schedule-a.items", "schedule-a.item.amount", what, itemized)
        r.answer("schedule-a.item.kind", "gift-of-money", what)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str) -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return {"value": found.get("value"), "says": [reason["sentence"] for reason in found.get("reasons", ())]}


def _values(model: Model, *lines: str) -> list[Any]:
    return [_line(model, line)["value"] for line in lines]


def _schedule_1(model: Model) -> dict[str, Any]:
    [found] = [a["resolved"] for a in model["attachments"] if a["id"] == P + "rule.attachment.schedule-1"]
    return dict(found)


@pytest.mark.parametrize(("kind", "line"), LINES.items())
def test_the_kind_decides_the_line(kind: str, line: str) -> None:
    model = _model(((kind, 500.4), (kind, 100.3)))
    assert {name: _line(model, f"schedule1.line-{name}")["value"] for name in LINES.values()} \
        == {name: 601 if name == line else 0 for name in LINES.values()}
    assert _values(model, "schedule1.line-9", "schedule1.line-10", "form1040.line-8", "form1040.line-11a") == [601, 601, 601, 60601]
    assert _schedule_1(model)["disposition"] == "published"


def test_line_9_adds_every_line() -> None:
    model = _model(tuple((kind, 10 ** index) for index, kind in enumerate((*LINES, "gambling"))),
                   {"schedule1.taxable-scholarships": 2000000}, w2g=3000000)
    assert _values(model, "schedule1.line-8b", "schedule1.line-9", "form1040.line-8") == [4000000, 6111111, 6111111]


def test_nothing_listed_is_assumed_and_needs_no_schedule() -> None:
    model = _model(())
    assert _values(model, "schedule1.line-9", "form1040.line-8") == [0, 0]
    assert _schedule_1(model)["disposition"] != "published"


def test_the_kind_is_asked() -> None:
    model = _model(((None, 500), ("prize", 100)))
    for line in ("schedule1.line-9", "form1040.line-8"):
        found = _line(model, line)
        assert found["value"] is None and found["says"][0].startswith("What is this income?")
    assert _schedule_1(model)["disposition"] == "blocked"


def test_a_list_not_known_to_be_complete_is_asked_about() -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + ITEMS, "value": "off"}]}}
    for items in ((), (("prize", 100),)):
        found = _line(_model(items, off), "form1040.line-8")
        assert found["value"] is None and found["says"][0].startswith("Have you listed all your other income for 2025")


@pytest.mark.parametrize(("w2g", "listed", "losses", "counted"), [
    (None, 1000, 400, 400), (None, 1000, 5000, 1000), (2000, 1000, 5000, 3000), (2000, 0, 5000, 2000), (None, 0, 5000, 0),
])
def test_gambling_losses_count_up_to_all_winnings(w2g: float | None, listed: float, losses: float, counted: float) -> None:
    model = _model((("gambling", listed),) if listed else (), w2g=w2g, losses=losses, itemized=20000)
    assert _values(model, "schedule1.line-8b", "form1040.line-12e") == [(w2g or 0) + listed, 20000 + counted]


@pytest.mark.parametrize("line", ["schedule1.line-9", "schedule1.line-10", "form1040.line-8"])
def test_the_less_common_lines_still_stop_the_return(line: str) -> None:
    present = _line(_model((("prize", 100),), {SCOPE: "no"}), line)
    assert present["value"] is None and present["says"]
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "gambling-winnings", "value": "off"}]}}
    unanswered = _line(_model((("prize", 100),), off), line)
    assert unanswered["value"] is None and unanswered["says"][0].startswith("Did you have anything for 2025 that goes on")
