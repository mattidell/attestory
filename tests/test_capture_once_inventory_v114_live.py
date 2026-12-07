"""Residual and statement Form 1099-B box 4 provenance, lifecycle, and separation on core v1.

A positive residual box 4 total alone answers presence and publishes line 25b
(pinning the proof, effective presence, and current amount); zero or missing
keeps asking; an explicit "no" wins over a positive amount; a correction to
zero stops the proof; retracting the amount within one history displaces the
proof, effective presence, and line 25b and returns to asking.

Statement box 4 and the residual no-sale box 4 stay separate: a statement
amount does not answer residual presence, both amounts contribute once
(200 + 125 = 325), and a residual total cannot stand in for a required
statement amount on a statement that has a sale.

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
from packages.derivation.loader import DerivationSchemas
from packages.derivation.projection import workspace_currency
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.test_form_1099_withholding import SCOPE_KEY, _add, _assert, _close, _head, _introduce, _transition
from tests.test_refund_or_amount_owed_track1 import USER, _finish
from tools.reference_outputs import RUN_SCOPE

pytestmark = pytest.mark.live

P = "tax.us.2025."
PRESENT = P + "f1099b.no-sale-box4-present"
AMOUNT = P + "f1099b.no-sale-box4-withholding"
PROOF = P + "f1099b.no-sale-box4-positive-total"
EFFECTIVE = P + "f1099b.no-sale-box4-effective-presence"
LINE = P + "payments.line25b"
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


def _run_line(
    name: str, acts: list[dict[str, Any]], withhold: tuple[str, ...],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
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
        findings = {
            str(pub.finding["symbol"]): pub.finding
            for pub in (outcome.publications or ())
            if pub.finding.get("symbol") in {PROOF, EFFECTIVE, LINE}
        }
    resolved, = (section["resolved"] for section in model["sections"] if section["id"] == "line-25b")
    return dict(resolved), findings


def _line(name: str, acts: list[dict[str, Any]], withhold: tuple[str, ...]) -> dict[str, Any]:
    resolved, _ = _run_line(name, acts, withhold)
    return resolved


def _input_pins(finding: dict[str, Any], ids: set[str] | None = None) -> list[tuple[str, str]]:
    return sorted(
        (str(pin["id"]), str(pin["version"]))
        for pin in finding["pins"]
        if pin["role"] == "input" and (ids is None or pin["id"] in ids)
    )


def _history_act(history: list[dict[str, Any]], kind: str, payload: dict[str, Any], tag: str) -> None:
    history.append({
        "schema": "act.v1",
        "act_id": f"demo.capture-once.{tag}.{len(history):03d}",
        "kind": kind,
        "actor": USER,
        "at": "2026-08-08T12:01:00Z",
        "committed_against": len(history),
        "payload": payload,
    })


def test_residual_box4_amount_only_inference_precedence_and_correction() -> None:
    presence_question = core_v1.load_content("input-question.f1099b-no-sale-box4-present.v1.json")["question"]

    # Silent: neither presence nor amount recorded -> blocked, asking presence.
    silent = _drop(base_return(), {PRESENT, AMOUNT})
    line, found = _run_line("silent", silent, (PRESENT, AMOUNT))
    assert line["disposition"] == "blocked"
    assert any(reason["sentence"] == presence_question for reason in line["reasons"])
    assert EFFECTIVE not in found and LINE not in found
    assert found[PROOF]["value"] == "0"
    assert _input_pins(found[PROOF]) == []

    # Amount-only: positive residual amount infers presence and publishes line 25b,
    # pinning the amount on the proof, the proof on effective presence, and both
    # effective presence and the amount on line 25b.
    amount_id = "demo.capture.amount-only.amount"
    amount_only = _drop(base_return(), {PRESENT, AMOUNT})
    _assert(amount_only, amount_id, AMOUNT, (), 125.0)
    line, found = _run_line("amount-only", amount_only, (PRESENT,))
    assert (line["disposition"], line["value"]) == ("published_value", 125)
    assert found[PROOF]["value"] == "1"
    assert _input_pins(found[PROOF]) == [(amount_id, "v1")]
    assert found[EFFECTIVE]["value"] == "yes"
    assert _input_pins(found[EFFECTIVE]) == [(str(found[PROOF]["id"]), str(found[PROOF]["version"]))]
    assert _input_pins(
        found[LINE],
        {str(found[EFFECTIVE]["id"]), str(found[PROOF]["id"]), amount_id},
    ) == sorted([(str(found[EFFECTIVE]["id"]), str(found[EFFECTIVE]["version"])), (amount_id, "v1")])

    # Zero-only: a zero residual amount does not infer presence.
    zero_only = _drop(base_return(), {PRESENT, AMOUNT})
    _assert(zero_only, "demo.capture.zero-only.amount", AMOUNT, (), 0.0)
    line, found = _run_line("zero-only", zero_only, (PRESENT,))
    assert line["disposition"] == "blocked"
    assert found[PROOF]["value"] == "0"
    assert EFFECTIVE not in found and LINE not in found

    # Explicit "no" with a positive amount: explicit answer wins and line 25b
    # pins only effective presence (not the amount or proof).
    no_id = "demo.capture.explicit-no.presence"
    no_amount_id = "demo.capture.explicit-no.amount"
    explicit_no = _drop(base_return(), {PRESENT, AMOUNT})
    _assert(explicit_no, no_id, PRESENT, (), "no")
    _assert(explicit_no, no_amount_id, AMOUNT, (), 125.0)
    line, found = _run_line("explicit-no-with-amount", explicit_no, ())
    assert (line["disposition"], line["value"]) == ("computed_zero", 0)
    assert _input_pins(found[PROOF]) == [(no_amount_id, "v1")]
    assert found[EFFECTIVE]["value"] == "no"
    assert _input_pins(found[EFFECTIVE]) == [(no_id, "v1")]
    assert _input_pins(
        found[LINE],
        {str(found[EFFECTIVE]["id"]), str(found[PROOF]["id"]), no_id, no_amount_id},
    ) == [(str(found[EFFECTIVE]["id"]), str(found[EFFECTIVE]["version"]))]

    # Correction to zero: superseding the positive amount stops the proof and
    # returns to asking.
    corrected_id = "demo.capture.corrected-to-zero.amount"
    corrected = _drop(base_return(), {PRESENT, AMOUNT})
    _assert(corrected, amount_id, AMOUNT, (), 125.0)
    _assert(corrected, corrected_id, AMOUNT, (), 0.0)
    line, found = _run_line("corrected-to-zero", corrected, (PRESENT,))
    assert line["disposition"] == "blocked"
    assert found[PROOF]["value"] == "0"
    assert _input_pins(found[PROOF]) == [(corrected_id, "v1")]
    assert EFFECTIVE not in found and LINE not in found


def test_residual_box4_retraction_displaces_derived_findings_within_one_history() -> None:
    presence_question = core_v1.load_content("input-question.f1099b-no-sale-box4-present.v1.json")["question"]
    amount_id = "demo.capture.retract.amount"
    positive = _drop(base_return(), {PRESENT, AMOUNT})
    _assert(positive, amount_id, AMOUNT, (), 125.0)
    history = _finish(positive, note="demo.capture-once.retraction", withhold=(PRESENT,))
    schemas = DerivationSchemas()

    with TemporaryDirectory() as tmp:
        capability = WorkspaceCapability(Path(tmp) / "L")

        def run_step(suffix: str) -> Any:
            outcome = live_coordinate_run(
                capability,
                repo_root=core_v1.ROOT,
                authoritative_acts=history,
                workspace_revision=len(history),
                run_scope=dict(RUN_SCOPE),
                scope_user=USER,
                request={"schema": "run-request.v1"},
                run_id="demo.capture-once.retraction" + suffix,
                governance_pins=[],
                surface=core_v1.SURFACE,
                output_name=f"out{suffix}.json",
                schemas=schemas,
            )
            assert outcome.refusal is None, (suffix, outcome.refusal)
            assert outcome.presentation_path is not None
            return outcome

        initial = run_step(".before")
        publications = list(initial.publications or ())
        prior = {
            str(pub.finding["symbol"]): str(pub.finding["id"])
            for pub in publications
            if pub.finding.get("symbol") in {PROOF, EFFECTIVE, LINE}
        }
        assert set(prior) == {PROOF, EFFECTIVE, LINE}
        for pub in publications:
            _history_act(history, "derived-publication", pub.act, "pub")
        _, before_currency = workspace_currency(tuple(history), schemas.registry)
        assert set(prior.values()) <= before_currency.current_derived_ids

        _history_act(history, "finding-retracted", {"finding_id": amount_id}, "retract")
        _, after_currency = workspace_currency(tuple(history), schemas.registry)
        assert set(prior.values()) <= after_currency.displaced_derived_ids

        rerun = run_step(".after")
        rerun_found = {
            str(pub.finding["symbol"]): pub.finding
            for pub in (rerun.publications or ())
            if pub.finding.get("symbol") in {PROOF, EFFECTIVE, LINE}
        }
        assert EFFECTIVE not in rerun_found and LINE not in rerun_found
        assert rerun_found[PROOF]["value"] == "0"
        assert _input_pins(rerun_found[PROOF], {amount_id}) == []
        model = json.loads(rerun.presentation_path.read_text(encoding="utf-8"))
        resolved, = (section["resolved"] for section in model["sections"] if section["id"] == "line-25b")
        assert resolved["disposition"] == "blocked"
        assert any(reason["sentence"] == presence_question for reason in resolved["reasons"])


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
