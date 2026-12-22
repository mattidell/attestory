"""Live witness: a W-2-only return with postures on reaches line 37 unasked."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.kernel.facts import fact_id_for
from tests import core_v1
from tests.helpers import current_core_returns as ccr
from tests.helpers.current_core_upgrade import finish
from tools.reference_outputs import RUN_SCOPE, SCOPE_USER

pytestmark = pytest.mark.live

P = "tax.us.2025."
LINE37 = P + "payments.line37-amount-owed"
POSTURE = P + "posture.ordinary-defaults"
SOURCE = P + "posture.source-completeness"
SCOPE_FACTS = (
    P + "schedule1-part1-scope.no-sch1-line1-taxable-refunds",
    P + "schedule1-part1-scope.no-sch1-line2a-alimony",
    P + "schedule1-part1-scope.no-sch1-line3-business",
    P + "schedule1-part1-scope.no-sch1-line4-other-gains",
    P + "schedule1-part1-scope.no-sch1-line5-rental",
    P + "schedule1-part1-scope.no-sch1-line6-farm",
    P + "schedule1-part1-scope.no-unemployment-repayment",
    P + "schedule1-part1-scope.no-f1099g-box2-state-refund",
    P + "schedule1-part1-scope.no-f1099g-other-payment-classes",
    P + "schedule1-adjustments-scope.no-line11-educator",
    P + "schedule1-adjustments-scope.no-line12-business-expenses",
    P + "schedule1-adjustments-scope.no-line13-hsa",
    P + "schedule1-adjustments-scope.no-line14-moving",
    P + "schedule1-adjustments-scope.no-line15-deductible-se",
    P + "schedule1-adjustments-scope.no-line16-se-retirement",
    P + "schedule1-adjustments-scope.no-line17-se-health",
    P + "schedule1-adjustments-scope.no-line18-penalty",
    P + "schedule1-adjustments-scope.no-line19-alimony-paid",
    P + "schedule1-adjustments-scope.no-line20-ira-deduction",
    P + "schedule1-adjustments-scope.no-line23-archer-msa",
    P + "schedule1-adjustments-scope.no-line24z-writein",
    P + "schedule1-adjustments-scope.no-line25-other-adjustments",
)


def _fact(act: dict[str, Any]) -> str:
    finding = (act.get("payload") or {}).get("finding") or {}
    return str(finding.get("fact_id", "")).split("|", 1)[0]


def _drop(acts: list[dict[str, Any]], facts: set[str]) -> list[dict[str, Any]]:
    return [copy.deepcopy(act) for act in acts if _fact(act) not in facts]


def _set_posture(acts: list[dict[str, Any]], fact: str, value: dict[str, Any]) -> list[dict[str, Any]]:
    out = _drop(acts, {fact})
    out.append({
        "schema": "act.v1", "act_id": f"demo.sch1.posture.{fact.rsplit('.', 1)[-1]}",
        "kind": "assertion", "actor": SCOPE_USER, "at": "2026-01-01T00:00:00Z",
        "committed_against": len(out),
        "payload": {"finding": {
            "schema": "finding.v1", "id": f"demo.sch1.posture.{fact.rsplit('.', 1)[-1]}.finding",
            "fact_id": fact_id_for(fact, (("tax-year", "2025"),)),
            "value": value, "basis": "attested", "evidence_ids": [],
        }},
    })
    return out


def _run(acts: list[dict[str, Any]], run_id: str) -> dict[str, Any]:
    finished = finish(acts, note=run_id, withhold=SCOPE_FACTS)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=core_v1.ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope=dict(RUN_SCOPE),
            scope_user=SCOPE_USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        assert outcome.refusal is None, outcome.refusal
        assert outcome.presentation_path is not None
        model = json.loads(outcome.presentation_path.read_text("utf-8"))
        pubs = {pub.finding["symbol"]: pub.finding for pub in outcome.publications or []}
    return {"model": model, "publications": pubs}


def test_w2_only_postures_on_reaches_line37_with_assumptions_shown() -> None:
    acts = _drop(ccr.base_return(), set(SCOPE_FACTS) | {POSTURE, SOURCE})
    acts = _set_posture(acts, POSTURE, {"default": "on", "overrides": []})
    acts = _set_posture(acts, SOURCE, {"default": "on", "overrides": []})
    result = _run(acts, "demo.run.sch1.w2")
    line37 = result["publications"].get(LINE37)
    assert line37 is not None
    asked = {
        group["answerTarget"]["factTypeId"]
        for group in result["model"].get("questionGroups") or []
        if group.get("answerTarget")
    }
    assert asked.isdisjoint(SCOPE_FACTS)
    tree = {
        str(node.get("symbol", "")).split("|", 1)[0]: node
        for node in result["model"]["assumptionTree"]["nodes"].values()
    }
    line15 = P + "schedule1-adjustments-scope.no-line15-deductible-se"
    for fact in SCOPE_FACTS:
        node = tree[fact + "-effective"]
        if fact == line15:
            assert node["level"] == "granular"
            assert [item["source"] for item in node["derived"]] == [
                P + "schedule2-partii-scope.no-line21-additional-taxes-current-yes"
            ]
            assert node["assumed"] == []
        else:
            assert node["level"] == "standing_default"
            assert [item["source"] for item in node["assumed"]] == [fact]
            assert node["assumed"][0]["value"] == "yes"


def test_recording_a_scope_answer_goes_through_supersession() -> None:
    from packages.derivation.loader import DerivationSchemas
    from packages.derivation.package_validation import validate_package
    from packages.derivation.supersession import AdoptedPackage
    from packages.kernel.act_log import ActLog
    from packages.tax.answer_supersession import Answer, record_answers_durably
    from packages.tax.loader import tax_registry
    from packages.tax.posture_recording import ORDINARY_DEFAULTS, set_posture

    package = json.loads(core_v1.PACKAGE.read_text("utf-8"))
    corpus = {}
    content = Path(__file__).resolve().parents[1] / "packages/content/tax/2025"
    for path in content.glob("*.json"):
        if path.name.startswith("package.") or path.name.startswith("published-packages"):
            continue
        body = json.loads(path.read_text("utf-8"))
        if isinstance(body, dict) and "id" in body and "version" in body:
            corpus[(body["id"], body["version"])] = body
    validation = validate_package(package, corpus, DerivationSchemas())
    adopted = AdoptedPackage(package, validation.resolved_members, DerivationSchemas())
    with TemporaryDirectory() as tmp:
        log = ActLog(Path(tmp) / "ws", tax_registry())
        set_posture(log, posture=ORDINARY_DEFAULTS, default="on", overrides={},
                    submission_id="demo.sch1.on", actor=SCOPE_USER, at="2026-01-01T00:00:00Z",
                    expected_revision=0)
        record_answers_durably(
            log, adopted,
            answers=[Answer(P + "schedule1-part1-scope.no-sch1-line3-business", {"tax-year": "2025"}, "yes")],
            submission_id="demo.sch1.save", actor=SCOPE_USER, at="2026-01-01T00:00:00Z",
            expected_revision=log.read().revision,
        )
        facts = [
            str(act["payload"]["finding"]["fact_id"]).split("|", 1)[0]
            for act in log.read().acts if act["kind"] == "assertion"
        ]
        assert P + "schedule1-part1-scope.no-sch1-line3-business" in facts
