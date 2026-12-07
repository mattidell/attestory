"""Track 8: the explanation walker over the Form 1098-E / SLI pin chain on core v1.

Runs a below-floor Form 1098-E return (single, wages $50,000, Form 1098-E
box 1 = $3,000, full eligibility) through ``live_coordinate_run`` on core v1,
then walks ``tax.us.2025.income.agi`` with ``packages.derivation.explanation``
to prove the explanation recurses through Schedule 1 line 26, the SLI
worksheet's line 21, the capped line-1 interest subtotal, and the MAGI
phaseout parameters.
"""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from typing import Any

import pytest

from packages.derivation.explanation import explain_legacy as explain, index_derived, render_text
from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.test_form_1099_withholding import _assert, _close, _head, _introduce, _transition
from tests.test_refund_or_amount_owed_track1 import USER, _finish
from tools.reference_outputs import RUN_SCOPE

pytestmark = pytest.mark.live

P = "tax.us.2025."
FAMILY = P + "f1098e.1"
BOX1 = P + "f1098e.box1-student-loan-interest"
BOX2 = P + "f1098e.box2-checked-authority"
CLOSURE = FAMILY + ".source-closure"
TARGET_SYMBOL = P + "income.agi"
WITNESS_TAILS = (
    "no-related-person-interest",
    "no-qualified-employer-plan-interest",
    "no-non-qualified-loan-component",
    "no-employer-educational-assistance-interest",
    "no-qtp-earnings-used",
)


def _drop(acts: list[dict[str, Any]], types: set[str]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for act in acts:
        payload = act.get("payload") or {}
        candidates = [payload.get("finding")]
        member = payload.get("member")
        if isinstance(member, dict):
            candidates.append(member.get("finding"))
        if any(isinstance(f, dict) and str(f.get("fact_id", "")).split("|", 1)[0] in types for f in candidates):
            continue
        kept.append(act)
    return kept


def _below_floor_acts() -> list[dict[str, Any]]:
    acts = _drop(base_return(), {CLOSURE})
    lender, stmt = "demo.f1098e.t8.lender.bf", "demo.f1098e.t8.stmt.bf"
    _introduce(acts, lender, "tax.us.student-loan-lender")
    _introduce(acts, stmt, "tax.us.1098e-statement")
    keys = (("lender", lender), ("statement", stmt))
    _assert(acts, "demo.f1098e.t8.box2.bf", BOX2, keys, False)
    head = _head(acts, FAMILY)
    successor = _transition(
        acts, (FAMILY, "v1"), head, "demo.f1098e.t8.h1",
        "demo.f1098e.t8.box1.bf", BOX1, keys, 3000,
    )
    _close(acts, CLOSURE, successor, "demo.f1098e.t8.closure")
    for tail in WITNESS_TAILS:
        _assert(acts, f"demo.f1098e.t8.{tail}", P + "f1098e." + tail, keys, "yes")
    return _finish(acts, note="demo.f1098e.t8.explain.below-floor")


class ExplanationChainOnV1(unittest.TestCase):
    def test_report_recurses_through_the_route_own_pin_chain(self) -> None:
        acts = _below_floor_acts()
        with TemporaryDirectory() as raw:
            outcome = live_coordinate_run(
                WorkspaceCapability(Path(raw) / "L"),
                repo_root=core_v1.ROOT,
                authoritative_acts=acts,
                workspace_revision=len(acts),
                run_scope=dict(RUN_SCOPE),
                scope_user=USER,
                request={"schema": "run-request.v1"},
                run_id="demo.f1098e.t8.explain.below-floor",
                governance_pins=[],
                surface=core_v1.SURFACE,
                output_name="explain.json",
            )
            self.assertIsNone(outcome.refusal, outcome.refusal)
            assert outcome.publications is not None
            derived = index_derived([pub.finding for pub in outcome.publications])
            target = next(f for f in derived.values() if f["symbol"] == TARGET_SYMBOL)
            node = explain(target["id"], role="output", derived=derived)
            out = render_text(node, indent=1)

        # AGI itself, produced by the line-11 rule.
        self.assertIn("tax.us.2025.income.agi = 47500  <- tax.us.2025.rule.form1040-line11", out)
        # Recurses through Schedule 1 line 26 (total adjustments) ...
        self.assertIn(
            "tax.us.2025.schedule1.line26-total-adjustments = 2500  <- tax.us.2025.rule.schedule1-line26",
            out,
        )
        # ... into the SLI worksheet's own published Schedule 1 line 21 ...
        self.assertIn(
            "tax.us.2025.schedule1.line21-sli-deduction = 2500  <- tax.us.2025.rule.sli-worksheet",
            out,
        )
        # ... down to the worksheet's own capped line-1 interest subtotal and
        # its MAGI phaseout parameters, not stopping short at an intermediate
        # node.
        self.assertIn(
            "tax.us.2025.sli-worksheet.line1-total-interest-paid-subtotal = 3000"
            "  <- tax.us.2025.rule.sli-worksheet-line1-subtotal",
            out,
        )
        self.assertIn("[parameter] tax.us.2025.parameter.sli-magi-threshold", out)
        self.assertIn("[parameter] tax.us.2025.parameter.sli-magi-phase-range", out)
        self.assertIn("[parameter] tax.us.2025.parameter.sli-interest-cap", out)


if __name__ == "__main__":
    unittest.main()
