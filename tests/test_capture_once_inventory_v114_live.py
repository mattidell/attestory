"""Statement box 4 and the residual no-sale box 4 stay separate on core v1.

A statement amount does not answer whether the residual bucket has withholding.
When both amounts are recorded, each contributes once (200 + 125 = 325, the
same total the v125 reference behaviour records). The residual total cannot
stand in for a required statement amount on a statement that has a sale.

The box 4 evidence probe imports the sale audit harness, whose bundle files
are gone. These returns are recorded on the current base and run through
``live_coordinate_run`` after ``_finish``.
"""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.test_form_1099_withholding import SCOPE_KEY, _add, _assert, _close, _head, _introduce, _transition
from tests.test_refund_or_amount_owed_track1 import USER, _finish
from tools.reference_outputs import RUN_SCOPE

pytestmark = pytest.mark.live

P = "tax.us.2025."
PRESENT = P + "f1099b.no-sale-box4-present"
AMOUNT = P + "f1099b.no-sale-box4-withholding"
STATEMENT = P + "f1099b.statement-box4-withholding"
FAMILY = P + "f1099b.b4"
SALE_FAMILY = P + "f1099b.covered-st"
SALE_CLOSURE = SALE_FAMILY + ".source-closure"
ONLY_BOX2A = P + "exception1.only-box2a-capital-gains"
FLAGS = (
    "box_1f_market_discount", "ordinary_indicated", "qof_indicated",
    "taxpayer_side_adjustment", "collectibles_or_special_rate",
)


def _drop(acts: list[dict[str, Any]], types: set[str]) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for act in acts:
        payload = act.get("payload") or {}
        candidates = [payload.get("finding")]
        member = payload.get("member")
        if isinstance(member, dict):
            candidates.append(member.get("finding"))
        if any(isinstance(finding, dict) and str(finding.get("fact_id", "")).split("|", 1)[0] in types for finding in candidates):
            continue
        kept.append(json.loads(json.dumps(act)))
    return kept


def _statement_amount(acts: list[dict[str, Any]], amount: float) -> None:
    _introduce(acts, "demo.capture.b4.statement", "tax.us.f1099b-statement")
    head = "demo.capture.b4.h0"
    _add(acts, "horizon-genesis", {
        "family": {"id": FAMILY, "version": "v1"},
        "scope": dict(SCOPE_KEY),
        "horizon_id": head,
    })
    _transition(
        acts, (FAMILY, "v1"), head, "demo.capture.b4.h1",
        "demo.capture.b4.member", STATEMENT, (("statement", "demo.capture.b4.statement"),), amount,
    )


def _covered_sale(acts: list[dict[str, Any]]) -> None:
    _introduce(acts, "demo.capture.sale.broker", "tax.us.f1099b-broker")
    _introduce(acts, "demo.capture.sale.statement", "tax.us.f1099b-statement")
    _introduce(acts, "demo.capture.sale.transaction", "tax.us.f1099b-transaction")
    keys = (
        ("broker", "demo.capture.sale.broker"),
        ("statement", "demo.capture.sale.statement"),
        ("transaction", "demo.capture.sale.transaction"),
    )
    value = {
        "proceeds": 5000.0, "basis": 4000.0, "covered_security": "yes",
        "basis_reported_to_irs": "yes", "long_term": "no",
        "box_1g_wash_sale_adjustment": "no", **{flag: "no" for flag in FLAGS},
    }
    head = _head(acts, SALE_FAMILY)
    successor = _transition(
        acts, (SALE_FAMILY, "v1"), head, "demo.capture.sale.h1",
        "demo.capture.sale.member", P + "f1099b.covered-st-txn", keys, value,
    )
    _close(acts, SALE_CLOSURE, successor, "demo.capture.sale.closure")


def _line(name: str, acts: list[dict[str, Any]], withhold: tuple[str, ...]) -> dict[str, Any]:
    finished = _finish(acts, note="demo.capture-once." + name, withhold=withhold)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=core_v1.ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope=dict(RUN_SCOPE),
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id="demo.capture-once." + name,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.presentation_path is not None
        model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
    resolved, = (section["resolved"] for section in model["sections"] if section["id"] == "line-25b")
    return dict(resolved)


def test_statement_box4_and_residual_box4_stay_separate() -> None:
    presence_question = core_v1.load_content("input-question.f1099b-no-sale-box4-present.v1.json")["question"]
    statement_question = core_v1.load_content("input-question.f1099b-box4.v2.json")["question"]

    # A statement amount does not answer whether the residual bucket has withholding.
    statement_only = _drop(base_return(), {PRESENT, AMOUNT})
    _statement_amount(statement_only, 200.0)
    after = _line("statement-only", statement_only, (PRESENT, AMOUNT))
    assert after["disposition"] == "blocked"
    assert any(reason["sentence"] == presence_question for reason in after["reasons"])

    # When both amounts are present, each contributes once.
    both = _drop(base_return(), {PRESENT, AMOUNT})
    _statement_amount(both, 200.0)
    _assert(both, "demo.capture.present", PRESENT, (), "yes")
    _assert(both, "demo.capture.amount", AMOUNT, (), 125.0)
    after = _line("statement-and-residual", both, ())
    assert (after["disposition"], after["value"]) == ("published_value", 325)

    # The residual total cannot stand in for a required statement amount.
    # A covered sale with no box 4 answer asks for that statement amount
    # even though the residual bucket is already 125.
    missing_amount = _drop(base_return(), {PRESENT, AMOUNT, SALE_CLOSURE, ONLY_BOX2A})
    _assert(missing_amount, "demo.capture.only2a", ONLY_BOX2A, (), "no")
    _covered_sale(missing_amount)
    _assert(missing_amount, "demo.capture.sale.present", PRESENT, (), "yes")
    _assert(missing_amount, "demo.capture.sale.amount", AMOUNT, (), 125.0)
    after = _line("residual-without-statement-amount", missing_amount, ())
    assert after["disposition"] == "blocked"
    assert any(reason["sentence"] == statement_question for reason in after["reasons"])
