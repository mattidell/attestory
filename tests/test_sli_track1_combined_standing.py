"""Cover-detail outcomes and neighboring return lines on the worksheet slice."""
from __future__ import annotations

import unittest
from typing import Any, Callable

import pytest

from packages.derivation.runner import RunResult
from tests import core_v1
from tests.helpers.rule_slice import pin_ids, subject_publications
from tests.helpers.sli_recording import USER, Return
from tests.helpers.sli_standing_cases import (
    SPECS, STANDARD, Spec, _birch_old, _correct_enrollment, _k1, _link_complete,
    add_cedar_member, adopt_v42,
)
from tests.helpers.sli_worksheet import (
    COMBINED_STANDING as COMBINED, MARKER_REFUSAL, STANDING, Outcome, marker_fact_id, published,
    run_worksheet, statement_reason,
)

# Compatibility imports for the remaining student-loan fixtures.
__all__ = [
    "SPECS", "STANDARD", "_birch_old", "_correct_enrollment", "_k1", "_link_complete",
    "adopt_v42", "add_cedar_member",
]

V40_REGISTRY = core_v1.REGISTRY
OLDER = "tax.us.2025.sli.older-answer"
LINE26 = "tax.us.2025.schedule1.line26-total-adjustments"
LINE1 = "tax.us.2025.sli-worksheet.line1-total-interest-paid-subtotal"
LINE10_FIELD = "tax.us.2025.form1040.line-10"
LINE1A_FIELD = "tax.us.2025.form1040.line-1a"
SUM_LOAN_NO = "tax.us.2025.sli.sum.inclusion-loan-cost-no"
FLAG_LOAN_NO = "tax.us.2025.sli.flag.inclusion-loan-cost-no"
COUNT_DENIED = "tax.us.2025.sli.count.statement-inclusion-denied"


def _section(model: dict[str, Any], field_id: str) -> dict[str, Any]:
    [section] = [row for row in model["sections"] if row["field"]["id"] == field_id]
    resolved: dict[str, Any] = section["resolved"]
    return resolved


def _number(value: Any) -> int | float:
    number = float(value)
    if number.is_integer():
        return int(number)
    return number


def _sole(result: RunResult, symbol: str) -> int | float:
    found = []
    for pub in result.publications:
        name = str(pub.finding["symbol"]).split("|", 1)[0]
        if name == symbol:
            found.append(pub.finding["value"])
    if len(found) != 1:
        raise AssertionError(f"{symbol} published {len(found)} times")
    return _number(found[0])


def _absent(result: RunResult, symbol: str) -> bool:
    return all(str(pub.finding["symbol"]).split("|", 1)[0] != symbol for pub in result.publications)


def _by_subject(result: RunResult, symbol: str) -> dict[str, Any]:
    prefix = symbol + "|"
    rows: dict[str, Any] = {}
    for pub in result.publications:
        name = str(pub.finding["symbol"])
        if name.startswith(prefix):
            rows[name[len(prefix):]] = pub.finding["value"]
    return rows


def _classes(result: RunResult, symbol: str, statements: dict[str, str]) -> dict[str, str | None]:
    values = published(result, symbol)
    return {label: values.get(fact_id) for label, fact_id in statements.items()}


def _missing_id(ws: Return, kind: str | None) -> str | None:
    if kind == "cedar-box1":
        return ws.statement["cedar"]
    if kind == "cedar-marker-autumn":
        return marker_fact_id(ws, "cedar", "autumn")
    if kind == "birch-marker-spring":
        return marker_fact_id(ws, "birch", "spring")
    return None


def _check(case: unittest.TestCase, spec: Spec, ws: Return, outcome: Outcome) -> None:
    line21 = outcome.line21
    case.assertEqual(line21["disposition"], spec.disposition, outcome.worksheet_row())
    if spec.value is not None:
        case.assertEqual(line21["value"], spec.value)
    if spec.code is not None:
        case.assertEqual(line21["activeCodes"], [spec.code])
        case.assertEqual(outcome.worksheet_row()["code"], spec.code)
    missing_id = _missing_id(ws, spec.missing)
    if missing_id is not None:
        case.assertEqual(outcome.worksheet_row()["missing"], [missing_id])
    case.assertEqual(_classes(outcome.forward, COMBINED, ws.statement), spec.combined)
    if spec.older is not None:
        case.assertEqual(_classes(outcome.forward, OLDER, ws.statement), spec.older)
    if spec.disposition == "blocked" and spec.code == "DEPENDENCY_INVALID":
        reason_targets = {reason["factId"] for reason in line21.get("reasons", [])}
        for statement, expected in spec.combined.items():
            if expected not in (None, "none"):
                case.assertIn(ws.statement[statement], reason_targets)
        case.assertTrue(reason_targets)
    if spec.neighbors:
        _check_neighbors(case, outcome, wages=spec.wages, line21_value=spec.value, line1=spec.line1)


def _check_neighbors(
    case: unittest.TestCase,
    outcome: Outcome,
    *,
    wages: float,
    line21_value: int | None,
    line1: int | None,
) -> None:
    wages_line = _section(outcome.model, LINE1A_FIELD)
    case.assertEqual(wages_line["disposition"], "published_value")
    case.assertEqual(wages_line["value"], wages)
    line10 = _section(outcome.model, LINE10_FIELD)
    if line21_value is None:
        case.assertTrue(_absent(outcome.forward, LINE26))
        case.assertEqual(line10["disposition"], "blocked")
        case.assertIn("DEPENDENCY_ABSENT", line10["activeCodes"])
    elif line21_value == 0:
        case.assertEqual(_sole(outcome.forward, LINE26), 0)
        case.assertEqual(line10["disposition"], "computed_zero")
        case.assertEqual(line10["value"], 0)
    else:
        case.assertEqual(_sole(outcome.forward, LINE26), line21_value)
        case.assertEqual(line10["disposition"], "published_value")
        case.assertEqual(line10["value"], line21_value)
    if line1 is not None:
        case.assertEqual(_sole(outcome.forward, LINE1), line1)


def _check_locality(case: unittest.TestCase, name: str, ws: Return, outcome: Outcome) -> None:
    """An inclusion-subject read stays on the form that inclusion belongs to."""
    sums = _by_subject(outcome.forward, SUM_LOAN_NO)
    flags = _by_subject(outcome.forward, FLAG_LOAN_NO)
    denied = _by_subject(outcome.forward, COUNT_DENIED)

    def number_at(rows: dict[str, Any], fact_id: str) -> int | float:
        return _number(rows[fact_id])

    if name == "two-form":
        cedar_inclusion = ws.inclusion_fact_id("autumn", "cedar")
        birch_inclusion = ws.inclusion_fact_id("spring", "birch")
        case.assertEqual(number_at(sums, ws.statement["cedar"]), 1)
        case.assertEqual(number_at(sums, ws.statement["birch"]), 0)
        case.assertEqual(number_at(flags, cedar_inclusion), 1)
        case.assertEqual(number_at(flags, birch_inclusion), 0)
        case.assertEqual(set(flags), {cedar_inclusion, birch_inclusion})
    if name == "denied-loan-no":
        denied_pair = ws.inclusion_fact_id("autumn", "cedar")
        case.assertEqual(number_at(denied, ws.statement["cedar"]), 1)
        case.assertEqual(number_at(denied, ws.statement["birch"]), 0)
        case.assertEqual(number_at(sums, ws.statement["cedar"]), 0)
        case.assertEqual(number_at(sums, ws.statement["birch"]), 0)
        flagged = flags.get(denied_pair)
        case.assertFalse(flagged is not None and _number(flagged) == 1)
    if name == "shared-borrowing":
        cedar_inclusion = ws.inclusion_fact_id("autumn", "cedar")
        birch_inclusion = ws.inclusion_fact_id("autumn", "birch")
        case.assertEqual(number_at(sums, ws.statement["cedar"]), 1)
        case.assertEqual(number_at(sums, ws.statement["birch"]), 1)
        case.assertEqual(number_at(flags, cedar_inclusion), 1)
        case.assertEqual(number_at(flags, birch_inclusion), 1)
        case.assertEqual(set(flags), {cedar_inclusion, birch_inclusion})


def _run(case: unittest.TestCase, name: str) -> None:
    spec = SPECS[name]
    with (ws := Return(wages=spec.wages, amounts=spec.amounts, neighbors=spec.neighbors)).raw:
        if name == "K12":
            ws.plain()
            ws.plain("spring", "spring", "birch")
            before = run_worksheet(ws.acts(), "demo.run.track1.K12-before", subject_id=USER)
            case.assertEqual(before.line21["disposition"], "published_value")
            case.assertEqual(before.value(), 2300)
            before_standing = published(before.forward, STANDING)
            case.assertEqual(before_standing, {statement: "none" for statement in ws.statement.values()})
            ws.retract_source(ws.statement["cedar"])
        else:
            spec.populate(ws)
        outcome = run_worksheet(ws.acts(), f"demo.run.track1.{name}", subject_id=USER, neighbors=spec.neighbors)
        _check(case, spec, ws, outcome)
        _check_locality(case, name, ws, outcome)
        if name == "K1":
            case.assertEqual(outcome.model["line21Explanation"]["working"]["totalIncome"], spec.wages)
            cedar = ws.statement["cedar"]
            combined = subject_publications(outcome.forward, COMBINED)[cedar]
            older = subject_publications(outcome.forward, OLDER)[cedar]
            standing = subject_publications(outcome.forward, STANDING)[cedar]
            case.assertEqual((older["value"], standing["value"]), ("yes", "none"))
            case.assertIn(older["id"], pin_ids(combined))
            support = subject_publications(outcome.forward, "tax.us.2025.sli.statement-loan-support")[cedar]
            case.assertIn(support["id"], pin_ids(standing))
            case.assertIn(ws.claims[("statement-inclusion", "autumn", "cedar")], pin_ids(support))
        if name == "K12":
            case.assertNotIn("value", outcome.line21)
            case.assertEqual(published(outcome.forward, STANDING),
                             {ws.statement["birch"]: before_standing[ws.statement["birch"]]})
            inclusion = ws.inclusion_fact_id("autumn", "cedar")
            rule = core_v1.load_content(MARKER_REFUSAL)
            case.assertEqual(outcome.line21["reasons"], [
                statement_reason(ws, "cedar", rule["wording"], fact_id=inclusion),
            ])
            [marker] = [row for row in outcome.forward.dispositions if row["artifact_id"] == rule["id"]]
            case.assertEqual(marker["symbol"], f"{rule['publishes']}|{marker_fact_id(ws, 'cedar', 'autumn')}")
            case.assertIn(ws.claims[("statement-inclusion", "autumn", "cedar")], pin_ids(marker))


class CoverDetail(unittest.TestCase):
    """One method per charter case, so a single case can be run on its own."""


# Rule-slice cases that take 1.6-4.0 s per call on CI runners; they run in verify.
# The second row took 1.0-2.1 s on a verify shard and up to 3x that in quick.
LIVE_CASES = frozenset({
    "K0a", "K0b", "K1", "K2", "K7-phaseout", "K13", "L7", "M1", "empty", "late-unclosed",
    "K12", "K7-below", "L8b", "M3", "M5", "U8a", "both-contrary", "mfs", "shared-borrowing", "two-form",
})


def _attach(owner: type[unittest.TestCase], prefix: str, names: tuple[str, ...] | dict[str, Spec],
            runner: Callable[[unittest.TestCase, str], None]) -> None:
    for name in names:
        def test(self: unittest.TestCase, name: str = name) -> None:
            runner(self, name)
        test.__name__ = prefix + name.replace("-", "_")
        if name in LIVE_CASES:
            test = pytest.mark.live(test)
        setattr(owner, test.__name__, test)


_attach(CoverDetail, "test_case_", SPECS, _run)
