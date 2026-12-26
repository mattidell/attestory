"""Rule-slice regressions for Form 1040 line 2b overage and equality.

Each case runs the current core on both runners. The v8 line-2b rule owns
the overage guard; the rounded line fails closed when that total is absent.
"""

from __future__ import annotations

import unittest
from decimal import Decimal
from functools import cache
from typing import Any

from packages.derivation.authorization_closure import rule_scoped_closure
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, run_slice, slice_from_validation
from tests.test_nominee_consequences_live import (
    PAYER,
    RECIPIENT,
    STMT,
    _alloc,
    _c1_workspace,
    _report,
    _workspace_acts,
)
from tests.test_nominee_interest_return_integration_track1 import _current_acts
from tests.test_schedule_b_interest_adjustments import _adjustment_acts
from tools.package_successor import load_corpus

LINE2B = "tax.us.2025.rule.form1040-line2b"
ROUNDED = "tax.us.2025.rule.form1040-line2b-rounded"
TAXABLE = "tax.us.2025.interest.taxable-total"
LINE = "tax.us.2025.interest.line-2b"
ABP_FAMILY = "tax.us.2025.scheduleb.adjustment.abp-adjustment"
ABP_AMOUNT = "tax.us.2025.scheduleb.adjustment.abp-adjustment.amount"
ABP_CLOSURE = "tax.us.2025.scheduleb.adjustment.abp-adjustment.source-closure"
SCOPE_KEY = {"tax-year": "2025", "subject": "demo.primary"}


@cache
def _slice() -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    members = {(m["id"], m["version"]): m for m in validation.resolved_members}
    pins = rule_scoped_closure({LINE2B, ROUNDED}, members, package=package)
    return slice_from_validation(package, validation, keep=lambda member: (
        (member["id"], member["version"]) in pins
        or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"}
    ))


def _row(result: Any, rule_id: str) -> dict[str, Any]:
    return next(row for row in result.dispositions if row["artifact_id"] == rule_id)


def _published(result: Any, symbol: str) -> str | None:
    for publication in result.publications:
        if publication.finding.get("symbol") == symbol:
            return str(publication.finding["value"])
    return None


def _derived_acts(*, interest: float, allocation: float, abp: float | None = None) -> list[dict[str, object]]:
    acts = _workspace_acts(
        reports=[_report(payer=PAYER, stmt=STMT, finding="demo.f.box1.slice", value=interest)],
        allocations=[
            _alloc(
                payer=PAYER,
                stmt=STMT,
                recipient=RECIPIENT,
                finding="demo.f.alloc.slice",
                value=allocation,
                evidence="demo.evidence.alloc.slice",
            )
        ],
        close_box1=True,
        finalize=False,
    )
    if abp is not None:
        acts.append({
            "schema": "act.v1",
            "act_id": "demo.line2b.slice.abp.entity",
            "kind": "entity-introduced",
            "actor": "demo.user.filer-1",
            "at": "2026-01-01T00:00:00Z",
            "committed_against": len(acts),
            "payload": {
                "entity": {
                    "schema": "entity.v1",
                    "id": "demo.line2b.slice.abp.instance",
                    "kind": "tax.us.scheduleb-adjustment-instance",
                    "label": "Synthetic ABP adjustment instance",
                }
            },
        })
        acts.append({
            "schema": "act.v1",
            "act_id": "demo.line2b.slice.abp.member",
            "kind": "member-transition",
            "actor": "demo.user.filer-1",
            "at": "2026-01-01T00:00:01Z",
            "committed_against": len(acts),
            "payload": {
                "family": {"id": ABP_FAMILY, "version": "v1"},
                "scope": SCOPE_KEY,
                "member": {
                    "action": "assert",
                    "finding": {
                        "schema": "finding.v1",
                        "id": "demo.line2b.slice.abp.finding",
                        "fact_id": f"{ABP_AMOUNT}|tax-year=2025,adjustment-instance=demo.line2b.slice.abp.instance",
                        "value": abp,
                        "basis": "attested",
                        "evidence_ids": [],
                    },
                },
                "successor": {"id": "demo.line2b.slice.abp.h1", "predecessor": "demo.ug.sb-abp.h0"},
            },
        })
        acts.append({
            "schema": "act.v1",
            "act_id": "demo.line2b.slice.abp.closure",
            "kind": "assertion",
            "actor": "demo.user.filer-1",
            "at": "2026-01-01T00:00:02Z",
            "committed_against": len(acts),
            "payload": {
                "finding": {
                    "schema": "finding.v1",
                    "id": "demo.line2b.slice.abp.closure",
                    "fact_id": f"{ABP_CLOSURE}|family-horizon=demo.line2b.slice.abp.h1,tax-year=2025",
                    "value": True,
                    "basis": "attested",
                    "evidence_ids": [],
                }
            },
        })
    return _current_acts(acts, prefix="demo.line2b.slice")


class Line2bOverageSlice(unittest.TestCase):
    def _run(self, acts: list[dict[str, object]], run_id: str) -> Any:
        result = run_slice(_slice(), tuple(acts), run_id)
        self.assertEqual(result.forward.stop_reason, "saturated")
        return result.forward

    def test_unclosed_legacy_nominee_still_publishes_rounded_line(self) -> None:
        result = self._run(
            _adjustment_acts(values={}, close={"abp-adjustment"}, box1_interest=1000),
            "demo.line2b.slice.unclosed-legacy",
        )
        self.assertEqual(Decimal(_published(result, TAXABLE) or "missing"), Decimal("1000"))
        self.assertEqual(Decimal(_published(result, LINE) or "missing"), Decimal("1000"))
        self.assertEqual(_row(result, ROUNDED)["disposition"], "published")

    def test_derived_nominee_and_abp_overage_blocks_rounded_line(self) -> None:
        result = self._run(
            _derived_acts(interest=1200, allocation=450, abp=800),
            "demo.line2b.slice.derived-overage",
        )
        taxable = _row(result, LINE2B)
        self.assertEqual(taxable["disposition"], "inapplicable")
        self.assertIs(taxable["guard_result"], False)
        self.assertIsNone(_published(result, TAXABLE))
        rounded = _row(result, ROUNDED)
        self.assertEqual(rounded["disposition"], "blocked")
        self.assertEqual(rounded["code"], "DEPENDENCY_ABSENT")
        self.assertEqual(rounded["missing"], [TAXABLE])
        self.assertIsNone(_published(result, LINE))

    def test_legacy_nominee_equality_publishes_zero(self) -> None:
        result = self._run(
            _adjustment_acts(values={"nominee": [1000]}, box1_interest=1000),
            "demo.line2b.slice.legacy-equality",
        )
        self.assertEqual(Decimal(_published(result, TAXABLE) or "missing"), Decimal("0"))
        self.assertEqual(Decimal(_published(result, LINE) or "missing"), Decimal("0"))

    def test_derived_nominee_equality_publishes_zero(self) -> None:
        result = self._run(
            _derived_acts(interest=1200, allocation=1200),
            "demo.line2b.slice.derived-equality",
        )
        self.assertEqual(Decimal(_published(result, TAXABLE) or "missing"), Decimal("0"))
        self.assertEqual(Decimal(_published(result, LINE) or "missing"), Decimal("0"))

    def test_done_overage_blocks_rounded_line_without_a_value(self) -> None:
        result = self._run(
            _adjustment_acts(values={"nominee": [1200]}, box1_interest=1000),
            "demo.line2b.slice.done-overage",
        )
        taxable = _row(result, LINE2B)
        self.assertEqual(taxable["disposition"], "inapplicable")
        self.assertIs(taxable["guard_result"], False)
        rounded = _row(result, ROUNDED)
        self.assertEqual(rounded["disposition"], "blocked")
        self.assertEqual(rounded["missing"], [TAXABLE])
        self.assertIsNone(_published(result, LINE))


if __name__ == "__main__":
    unittest.main()
