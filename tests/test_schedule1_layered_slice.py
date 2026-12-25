"""Schedule 1 Parts I and II scope answers on layered rules, both runners."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.kernel.facts import fact_id_for
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, run_slice, slice_from_validation

CONTENT = Path(__file__).resolve().parents[1] / "packages/content/tax/2025"
P = "tax.us.2025."
POSTURE = P + "posture.ordinary-defaults"
ON = {"default": "on", "overrides": []}
OFF = {"default": "off", "overrides": []}
LINE3 = P + "schedule1-part1-scope.no-sch1-line3-business"
LINE3_EFF = LINE3 + "-effective"
LINE3_RULE = P + "rule.schedule1-part1-scope.no-sch1-line3-business-effective"
LINE11 = P + "schedule1-adjustments-scope.no-line11-educator"
LINE11_EFF = LINE11 + "-effective"
LINE15 = P + "schedule1-adjustments-scope.no-line15-deductible-se"
LINE15_EFF = LINE15 + "-effective"
LINE15_RULE = P + "rule.schedule1-adjustments-scope.no-line15-deductible-se-effective"
LINE24Z = P + "schedule1-adjustments-scope.no-line24z-writein"
LINE24Z_EFF = LINE24Z + "-effective"
LINE24Z_RULE = P + "rule.schedule1-adjustments-scope.no-line24z-writein-effective"
LINE25 = P + "schedule1-adjustments-scope.no-line25-other-adjustments"
PART1_EFFECTIVE = (
    P + "schedule1-part1-scope.no-sch1-line2a-alimony-effective",
    P + "schedule1-part1-scope.no-sch1-line3-business-effective",
    P + "schedule1-part1-scope.no-sch1-line4-other-gains-effective",
    P + "schedule1-part1-scope.no-sch1-line5-rental-effective",
    P + "schedule1-part1-scope.no-sch1-line6-farm-effective",
    P + "schedule1-part1-scope.no-unemployment-repayment-effective",
    P + "schedule1-part1-scope.no-f1099g-other-payment-classes-effective",
)
# Schedule 1 line 1 reads these; line 10 and the attachment read its amount.
REFUND_EFFECTIVE = (
    P + "schedule1-part1-scope.no-sch1-line1-taxable-refunds-effective",
    P + "schedule1-part1-scope.no-f1099g-box2-state-refund-effective",
)
ADJUST_EFFECTIVE = (
    P + "schedule1-adjustments-scope.no-line11-educator-effective",
    P + "schedule1-adjustments-scope.no-line12-business-expenses-effective",
    P + "schedule1-adjustments-scope.no-line13-hsa-effective",
    P + "schedule1-adjustments-scope.no-line14-moving-effective",
    P + "schedule1-adjustments-scope.no-line15-deductible-se-effective",
    P + "schedule1-adjustments-scope.no-line16-se-retirement-effective",
    P + "schedule1-adjustments-scope.no-line17-se-health-effective",
    P + "schedule1-adjustments-scope.no-line18-penalty-effective",
    P + "schedule1-adjustments-scope.no-line19-alimony-paid-effective",
    P + "schedule1-adjustments-scope.no-line20-ira-deduction-effective",
    P + "schedule1-adjustments-scope.no-line23-archer-msa-effective",
    P + "schedule1-adjustments-scope.no-line25-other-adjustments-effective",
)
SCH2 = P + "schedule2-partii-scope.no-line21-additional-taxes"
SCH2_PROOF = SCH2 + "-current-yes"
LINE10 = P + "rule.schedule1-line10"
LINE26 = P + "rule.schedule1-line26"


def _corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        if path.name.startswith("package.") or path.name.startswith("published-packages"):
            continue
        body = json.loads(path.read_text("utf-8"))
        if isinstance(body, dict) and "id" in body and "version" in body:
            corpus[(body["id"], body["version"])] = body
    return corpus


@cache
def _slice() -> RuleSlice:
    package = json.loads(core_v1.PACKAGE.read_text("utf-8"))
    validation = validate_package(package, _corpus(), DerivationSchemas())
    keep_ids = {
        LINE3_RULE, LINE15_RULE,
        P + "rule.schedule1-adjustments-scope.no-line11-educator-effective",
        P + "rule.schedule1-adjustments-scope.no-line24z-writein-effective",
        P + "rule.schedule2-partii-scope.no-line21-additional-taxes-current-yes",
        LINE10, LINE26,
    }
    return slice_from_validation(
        package, validation,
        keep=lambda member: member.get("id") in keep_ids or str(member.get("id", "")).endswith(
            (".vocabulary", "workspace-posture.vocabulary", "parameter.posture-on")
        ) or member.get("schema") in {"bundle.v1", "parameter-declaration.v1", "fact-type.v1"},
    )


def _act(index: int, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "act.v1", "kind": kind, "actor": "demo.user.filer-1",
        "act_id": f"demo.sch1.act.{index}", "at": "2026-01-01T00:00:00Z",
        "committed_against": index, "payload": payload,
    }


def _answer(name: str, value: Any) -> dict[str, Any]:
    return {"finding": {
        "schema": "finding.v1", "id": f"demo.sch1.answer.{name}",
        "fact_id": fact_id_for(name, (("tax-year", "2025"),)),
        "basis": "attested", "evidence_ids": [], "value": value,
    }}


def _run(answers: dict[str, Any]) -> Any:
    slice_ = _slice()
    bundles = [m for m in slice_.members if m.get("schema") == "bundle.v1"]
    acts = [_act(i, "bundle-adoption", {"bundle": bundle}) for i, bundle in enumerate(bundles)]
    for name, value in answers.items():
        acts.append(_act(len(acts), "assertion", _answer(name, value)))
    return run_slice(slice_, tuple(acts), "demo.run.sch1")


def _finding(result: Any, symbol: str) -> dict[str, Any] | None:
    for pub in result.forward.publications:
        if pub.finding.get("symbol") == symbol:
            found: dict[str, Any] = pub.finding
            return found
    return None


def _block(result: Any, rule_id: str) -> dict[str, Any] | None:
    for row in result.forward.blocked:
        if row.get("artifact_id") == rule_id:
            found: dict[str, Any] = row
            return found
    return None


def test_posture_on_assumes_unanswered_scope() -> None:
    result = _run({POSTURE: ON})
    finding = _finding(result, LINE3_EFF)
    assert finding is not None
    assert finding["value"] == "yes"
    assert finding["resolution"]["level"] == "standing_default"
    assert finding["resolution"]["posture"]["scope"] == "schedule1"


def test_posture_off_asks() -> None:
    result = _run({POSTURE: OFF})
    blocked = _block(result, LINE3_RULE)
    assert blocked is not None
    assert blocked["code"] == "DEPENDENCY_ABSENT"
    assert LINE3 in blocked["missing"]


def test_topic_override_off_asks() -> None:
    result = _run({POSTURE: {"default": "on", "overrides": [{"scope": "schedule1", "value": "off"}]}})
    blocked = _block(result, LINE3_RULE)
    assert blocked is not None
    assert blocked["code"] == "DEPENDENCY_ABSENT"


def test_shortcut_yes_and_no() -> None:
    yes = _finding(_run({POSTURE: ON, LINE3: "yes"}), LINE3_EFF)
    no = _finding(_run({POSTURE: ON, LINE3: "no"}), LINE3_EFF)
    assert yes is not None and yes["value"] == "yes" and yes["resolution"]["level"] == "shortcut"
    assert no is not None and no["value"] == "no" and no["resolution"]["level"] == "shortcut"


def test_line15_proof_qualifies_without_asking() -> None:
    result = _run({POSTURE: OFF, SCH2: "yes"})
    finding = _finding(result, LINE15_EFF)
    assert finding is not None
    assert finding["value"] == "yes"
    assert finding["resolution"]["level"] == "granular"


def test_line15_shortcut_against_proof_conflicts() -> None:
    result = _run({POSTURE: OFF, LINE15: "no", SCH2: "yes"})
    blocked = _block(result, LINE15_RULE)
    assert blocked is not None
    assert blocked["code"] == "LAYER_CONFLICT"


def test_line24z_follows_line25_yes() -> None:
    result = _run({POSTURE: OFF, LINE25: "yes"})
    finding = _finding(result, LINE24Z_EFF)
    assert finding is not None
    assert finding["value"] == "yes"


def test_line24z_shortcut_against_line25_proof_conflicts() -> None:
    result = _run({POSTURE: OFF, LINE24Z: "no", LINE25: "yes"})
    blocked = _block(result, LINE24Z_RULE)
    assert blocked is not None
    assert blocked["code"] == "LAYER_CONFLICT"


def test_zero_proof_does_not_block_the_standing_default() -> None:
    result = _run({POSTURE: ON, SCH2: "no"})
    finding = _finding(result, LINE15_EFF)
    assert finding is not None
    assert finding["value"] == "yes"
    # A zero proof is explicit evidence that does not prove, so the standing
    # default still supplies the node and the level is granular.
    assert finding["resolution"]["level"] == "granular"


def _requires(rule: dict[str, Any]) -> set[str]:
    names = set(rule.get("requires") or [])
    for path in (rule.get("selection") or {}).get("paths") or []:
        names.update(path.get("requires") or [])
    return names


def test_readers_require_every_effective_symbol() -> None:
    line10 = json.loads((CONTENT / "rule.schedule1-line10.v3.json").read_text())
    line26 = json.loads((CONTENT / "rule.schedule1-line26.v2.json").read_text())
    attachment = json.loads((CONTENT / "rule.attachment.schedule-1.v6.json").read_text())
    sli = json.loads((CONTENT / "rule.sli-worksheet.v7.json").read_text())
    ssbw = json.loads((CONTENT / "rule.ss-benefits-worksheet.v5.json").read_text())
    line1 = json.loads((CONTENT / "rule.schedule1-line1.v1.json").read_text())
    assert all(name in json.dumps(line1["value"]) for name in REFUND_EFFECTIVE)
    assert {line1["publishes"], *PART1_EFFECTIVE} <= _requires(line10)
    assert set(ADJUST_EFFECTIVE) <= set(line26["requires"])
    assert {answer["symbol"] for answer in attachment["completeness"]["required_answers"]} >= set(PART1_EFFECTIVE)
    assert set(ADJUST_EFFECTIVE) <= _requires(sli)
    ssbw_names = {member["name"] for arg in ssbw["when"]["args"] if arg.get("op") == "conditional_dependency_set" for member in arg["members"]}
    assert set(ADJUST_EFFECTIVE) | {LINE24Z_EFF} <= ssbw_names
    raw = {name[: -len("-effective")] for name in (*REFUND_EFFECTIVE, *PART1_EFFECTIVE, *ADJUST_EFFECTIVE, LINE24Z_EFF)}
    for reader in (line1, line10, line26, sli, ssbw):
        assert raw.isdisjoint(_requires(reader) | set(reader.get("requires") or []))
