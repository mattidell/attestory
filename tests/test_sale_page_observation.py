"""Current-core model checks for the old ten-case sale page observation.

The noncovered sales matrix already covers the covered sale and its correction.
Here we check the extra details from the capture, including attachment totals,
the absence of an answer versus a stale answer and the two Schedule A boundaries.
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from tests.helpers import current_core_returns as ccr
from tests.helpers.saved_projection import saved_projection
from tests.test_noncovered_sales_v79 import QUESTION, _finish_sale, world as world

# These cases need the saved coordinator report and attachments together.
pytestmark = pytest.mark.live
CLOSURE = ccr.P + "f1099b.noncovered-sold.source-closure"
SCHEDULE_A = ccr.P + "rule.attachment.schedule-a"


def _saved(acts: list[dict[str, Any]], case: str) -> tuple[dict[str, Any], dict[str, Any]]:
    run_id = "demo.sale." + case
    withhold = (ccr.NO_OTHER_LINE16,) if case.startswith("itemized") else (CLOSURE,)
    finished = _finish_sale(acts, run_id, withhold=withhold)
    if case.startswith("itemized"):
        declared = {
            f["fact_id"].split("|")[0] for act in finished
            if (f := act["payload"].get("finding")) and f["value"] == "yes"
        }
        assert {ccr.P + "schedule-a-boundary.no-" + name + "-declared" for name in (
            "medical", "salt", "other-interest", "investment-interest", "charitable",
            "casualty-theft", "gambling-other",
        )} <= declared
        assert {ccr.P + "qbi.no-qbi-deduction-declared", ccr.P + "schedule1a.no-additional-deductions-declared"} <= declared
        assert (ccr.NO_OTHER_LINE16 in declared) == (case == "itemized-complete")
    return saved_projection(finished, run_id, subject_id=ccr.USER)


@pytest.mark.parametrize("case,amounts", [("lt_gain", (6000, 2000, 0)), ("wash", (4000, 7000, 1000))])
def test_box_e_column_subtotals(world: SimpleNamespace, case: str, amounts: tuple[int, ...]) -> None:
    model, _ = _saved(world.cases[case], case)
    group, = (g for g in model["citationGroups"] if g["id"] == ccr.P + "rule.attachment.f8949")
    parts = [p for p in group["parts"] if p["heading"].startswith("Part II box E column")]
    for column, amount in zip("deg", amounts, strict=True):
        part, = (p for p in parts if f"({column})" in p["heading"])
        assert part["tieOutText"] == f"Reported subtotal: {amount}"
    row, = (row for part in parts for row in part.get("saleRows", []))
    assert tuple(Decimal(row["column" + letter] or 0) for letter in "DEG") == amounts


@pytest.mark.parametrize("case", ["one_wage", "wage_unclosed", "late_member_unclosed"])
def test_noncovered_answer_targets(world: SimpleNamespace, case: str) -> None:
    acts = world.cases[case]
    model, _ = _saved(acts, case)
    line, = (s["resolved"] for s in model["sections"] if s["field"]["id"] == ccr.P + "schedule-d.line-9")
    if case == "one_wage":
        assert [f["value"] for a in acts if (f := a["payload"].get("finding"))
                and f["fact_id"].startswith(CLOSURE + "|")] == ["no"]
        assert (line["disposition"], line["value"]) == ("closure_backed_zero", 0)
        assert not line.get("questionRefs")
    else:
        assert line["disposition"] == "blocked"
        group, = model["questionGroups"]
        assert group["answerTarget"]["factTypeId"] == CLOSURE
        assert group["question"] == QUESTION
        assert [ref["groupId"] for ref in line["questionRefs"]] == [group["id"]]


@pytest.mark.parametrize("case,interest,deduction,status", [
    ("one_mortgage", 4000, 15750, "guard_inapplicable"),
    ("itemized-missing", 20000, 20000, "blocked"),
    ("itemized-complete", 20000, 20000, "published"),
])
def test_schedule_a_boundary_on_the_saved_return(
    world: SimpleNamespace, case: str, interest: int, deduction: int, status: str,
) -> None:
    if case == "one_mortgage":
        acts = world.cases[case]
    else:
        acts = ccr.add_mortgage_itemizer(ccr.base_return(), float(interest))
        if case == "itemized-complete":
            acts = ccr.declare_no_other_line16(acts)
    model, report = _saved(acts, case)
    findings = model["mortgageBorrowingExplanation"]["line8aFindings"]
    assert [f["value"] for f in findings if f["symbol"] == ccr.P + "schedule-a.line8a"] == [interest]
    line, = (s["resolved"] for s in model["sections"] if s["id"] == "line-12e")
    assert line["value"] == deduction
    attachment, = (a for a in model["attachments"] if a["id"] == SCHEDULE_A)
    assert attachment["resolved"]["disposition"] == status
    if case.startswith("itemized"):
        row, = (r for r in report["dispositions"] if r["artifact_id"] == SCHEDULE_A)
        assert row["disposition"] == status
        if status == "blocked":
            assert row["code"] == "DEPENDENCY_ABSENT"
            assert row["missing"] == [ccr.NO_OTHER_LINE16]
        else:
            assert not row.get("missing")
