"""Line 2a, gambling, additional-deduction and return-level answers on both runners."""

import copy
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.kernel.findings import FindingModelError
from packages.tax.answer_supersession import Answer, record_answers_durably
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS
from tests import core_v1
from tests.helpers.field_slice import field_model
from tests.helpers.rule_slice import RuleSlice, run_slice, slice_from_validation
from tests.test_form1099int_box8_line2a import (
    USER, _attested, _act, _b8_acts, _finding_fact_id, _renumber, _run as _live_run,
)
from tools.package_successor import load_corpus

P = "tax.us.2025."
NODES = {
    "tax-exempt-interest": [
        "line2a-scope.no-f1099oid-tax-exempt",
        "line2a-scope.no-unreported-tax-exempt", "line2a-scope.no-premium-adjustment",
        "line2a-scope.no-child-income-election", "line2a-scope.no-amt-form-6251",
        "line2a-scope.no-credit-using-tax-exempt", "line2a-scope.no-deduction-using-tax-exempt",
    ],
    "gambling-winnings": ["w2g-scope.no-sch1-other-income-except-w2g"],
    "additional-deductions": [
        "schedule1a.no-parts-ii-iv-deductions-declared", "qbi.no-qbi-deduction-declared",
    ],
    "return-level-lines": [
        "schedule2-partii-scope.no-line21-additional-taxes",
        "lines29-31-scope.no-other-refundable-credits", "line38-scope.no-estimated-tax-penalty",
    ],
}
BOX8 = "line2a-scope.no-f1099int-tax-exempt"
BOX8_FAMILY = P + "f1099int.b8"
ALL = [BOX8, *(suffix for group in NODES.values() for suffix in group)]
INT = P + BOX8
LINE_2A = P + "form1040.line-2a"


@cache
def _slice() -> RuleSlice:
    package = core_v1.package()
    corpus, _ = load_corpus(core_v1.CONTENT)
    validation = validate_package(package, corpus, DerivationSchemas())
    keep = {P + "rule." + suffix + "-resolved" for suffix in ALL} | {
        P + "rule.line2a-scope.f1099int-box8-proof", P + "rule.f1099int.b8-recorded-amount",
    }
    return slice_from_validation(
        package, validation,
        keep=lambda member: member["id"] in keep
        or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"},
    )


def _acts(
    *, default: str = "on", overrides: dict[str, str] | None = None,
    answers: dict[str, str] | None = None, box8: list[float] | None = None,
    close_box8: bool = True, complete: bool = True,
) -> list[dict[str, Any]]:
    answered = {P + suffix for suffix in ALL}
    acts: list[dict[str, Any]] = []
    for act in _b8_acts(box8_values=box8 or [], close_box8=close_box8, box12_values=[]):
        fact = _finding_fact_id(act).partition("|")[0]
        if fact in answered:
            continue
        if fact == ORDINARY_DEFAULTS:
            payload: Any = act["payload"]
            value = payload["finding"]["value"]
            value["default"] = default
            merged = {row["scope"]: row["value"] for row in value["overrides"]}
            merged.update(overrides or {})
            value["overrides"] = [{"scope": k, "value": merged[k]} for k in sorted(merged)]
        acts.append(act)
    for suffix, answer in (answers or {}).items():
        acts.insert(-1, _act(len(acts), "assertion", {"finding": _attested(
            f"demo.lines.{suffix}", f"{P}{suffix}|tax-year=2025", answer)}))
    acts.insert(-1, _act(len(acts), "assertion", {"finding": _attested(
        "demo.lines.source-completeness", f"{P}posture.source-completeness|tax-year=2025",
        {"default": "on" if complete else "off", "overrides": []})}))
    return _renumber(acts)


def _imported() -> RuleSlice:
    """A record that reached the run without the admission interlock."""
    registry = copy.copy(_slice().registry)
    registry.declaration_signal_contradictions = []
    return replace(_slice(), registry=registry)


def _resolve(
    acts: list[dict[str, Any]], slice_: RuleSlice | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    result = run_slice(slice_ or _slice(), tuple(acts), "demo.run.lines", subject_id=USER)
    published = {
        p.finding["symbol"].removeprefix(P).removesuffix("-resolved"): p.finding
        for p in result.forward.publications if p.finding["symbol"].endswith("-resolved")
    }
    blocked = {
        d["artifact_id"].removeprefix(P + "rule.").removesuffix("-resolved"): d
        for d in result.forward.dispositions
        if d["disposition"] == "blocked" and d["artifact_id"].endswith("-resolved")
    }
    return published, blocked


def test_posture_on_assumes_every_unanswered_condition() -> None:
    published, blocked = _resolve(_acts(close_box8=False))
    assert not blocked
    assert published[BOX8]["resolution"]["posture"]["scope"] == BOX8_FAMILY
    for scope, suffixes in NODES.items():
        for suffix in suffixes:
            assert published[suffix]["value"] == "yes"
            assert published[suffix]["resolution"]["posture"]["scope"] == scope


def test_posture_off_asks_for_every_condition() -> None:
    published, blocked = _resolve(_acts(default="off", complete=False))
    assert not published
    assert sorted(blocked) == sorted(ALL)
    assert {d["code"] for d in blocked.values()} == {"DEPENDENCY_ABSENT"}


@pytest.mark.parametrize("scope", sorted(NODES))
def test_a_topic_override_reaches_only_its_own_conditions(scope: str) -> None:
    published, blocked = _resolve(_acts(overrides={scope: "off"}))
    assert sorted(blocked) == sorted(NODES[scope])
    published, blocked = _resolve(_acts(default="off", complete=False, overrides={scope: "on"}))
    assert sorted(published) == sorted(NODES[scope])


def test_ordinary_defaults_alone_do_not_close_the_box8_answer() -> None:
    published, blocked = _resolve(_acts(complete=False, close_box8=False))
    assert BOX8 not in published
    assert blocked[BOX8]["code"] == "DEPENDENCY_ABSENT"


@pytest.mark.parametrize("default", ["off", "on"])
def test_a_shortcut_answer_wins_over_the_default(default: str) -> None:
    published, _ = _resolve(_acts(default=default, answers={suffix: "no" for suffix in ALL}))
    assert {published[s]["value"] for s in ALL} == {"no"}
    assert {published[s]["resolution"]["level"] for s in ALL} == {"shortcut"}


@pytest.mark.parametrize("default", ["off", "on"])
def test_recorded_box8_interest_decides_the_form_1099int_answer(default: str) -> None:
    published, _ = _resolve(_acts(default=default, box8=[80.0]))
    node = published["line2a-scope.no-f1099int-tax-exempt"]
    assert node["value"] == "no"
    assert node["resolution"]["level"] == "granular"
    assert "posture" not in node["resolution"]


def test_zero_box8_interest_proves_nothing() -> None:
    published, _ = _resolve(_acts(box8=[0.0]))
    assert published[BOX8]["resolution"]["level"] == "standing_default"
    _, blocked = _resolve(_acts(box8=[0.0], complete=False))
    assert blocked[BOX8]["code"] == "DEPENDENCY_ABSENT"


def test_a_yes_answer_against_recorded_box8_interest() -> None:
    acts = _acts(box8=[80.0], answers={"line2a-scope.no-f1099int-tax-exempt": "yes"})
    with pytest.raises(FindingModelError, match="declaration/signal contradiction"):
        _resolve(acts)
    _, blocked = _resolve(acts, _imported())
    assert blocked["line2a-scope.no-f1099int-tax-exempt"]["code"] == "LAYER_CONFLICT"


def test_box8_interest_reaches_line_2a_on_assumptions() -> None:
    acts = _acts(box8=[80.0])
    model = field_model(acts, "demo.run.line2a", LINE_2A, subject_id=USER)
    [line] = [r["resolved"] for r in model["sections"] if r["field"]["id"] == LINE_2A]
    assert line["value"] == 80
    nodes = {n["node"]: n for n in model["assumptionTree"]["nodes"].values() if "node" in n}
    assert not nodes[INT]["assumed"] and nodes[INT]["value"] == "no"
    for suffix in NODES["tax-exempt-interest"]:
        assert nodes[P + suffix]["assumed"]


@pytest.mark.live
def test_the_coordinator_saves_line_2a_computed_on_assumptions() -> None:
    """Coordinator witness: recorded box 8 reaches line 2a with no line 2a answer."""
    _, presentation = _live_run(_acts(box8=[80.0]), "demo.run.line2a.live")
    [line] = [s["resolved"] for s in presentation["sections"] if s["field"]["id"] == LINE_2A]
    assert line["value"] == 80


@pytest.mark.live
def test_a_recorded_answer_replaces_the_default(tmp_path: Path) -> None:
    """Recorder witness: a plain answer saved through the common recorder."""
    log = ActLog(tmp_path / "workspace", tax_registry())
    fields = _slice()
    fact = P + "qbi.no-qbi-deduction-declared"
    record_answers_durably(
        log, AdoptedPackage(fields.package, fields.members, fields.schemas),
        answers=[Answer(fact, {"tax-year": "2025"}, "no")], submission_id="demo.save.qbi",
        actor=USER, at="2026-10-03T11:00:00Z", expected_revision=0,
    )
    assert log.read().acts[-1]["payload"]["finding"]["value"] == "no"
