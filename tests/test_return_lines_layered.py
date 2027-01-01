"""Line 2a, gambling, additional-deduction and return-level answers on both runners."""

from functools import cache
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.tax.answer_supersession import Answer, record_answers_durably
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS
from tests import core_v1
from tests.helpers.rule_slice import RuleSlice, run_slice, slice_from_validation
from tests.test_form1099int_box8_line2a import (
    USER, _attested, _act, _b8_acts, _finding_fact_id, _renumber, _run as _live_run,
)

P = "tax.us.2025."
NODES = {
    "gambling-winnings": ["w2g-scope.no-sch1-other-income-except-w2g"],
    "return-level-lines": [
        "schedule2-partii-scope.no-line21-additional-taxes",
        "lines29-31-scope.no-other-refundable-credits",
        "form8814.no-child-income-on-this-return", "line16-scope.no-added-tax",
        "form6251.no-other-adjustments",
    ],
}
ALL = [suffix for group in NODES.values() for suffix in group]


@cache
def _slice() -> RuleSlice:
    package = core_v1.package()
    validation = core_v1.validation()
    keep = {P + "rule." + suffix + "-resolved" for suffix in ALL}
    return slice_from_validation(
        package, validation,
        keep=lambda member: member["id"] in keep
        or member["schema"] not in {"form-field.v1", "rule-artifact.v1", "attachment-rule.v1"},
    )


def _acts(
    *, default: str = "on", overrides: dict[str, str] | None = None,
    answers: dict[str, str] | None = None, box8: list[float] | None = None, complete: bool = True,
) -> list[dict[str, Any]]:
    answered = {P + suffix for suffix in ALL}
    acts: list[dict[str, Any]] = []
    for act in _b8_acts(box8_values=box8 or [], box12_values=[]):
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
    published, blocked = _resolve(_acts())
    assert not blocked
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


@pytest.mark.parametrize("default", ["off", "on"])
def test_a_shortcut_answer_wins_over_the_default(default: str) -> None:
    published, _ = _resolve(_acts(default=default, answers={suffix: "no" for suffix in ALL}))
    assert {published[s]["value"] for s in ALL} == {"no"}
    assert {published[s]["resolution"]["level"] for s in ALL} == {"shortcut"}


@pytest.mark.live
def test_the_coordinator_saves_line_2a_computed_on_assumptions() -> None:
    """Coordinator witness: recorded box 8 reaches line 2a with nothing else said about it."""
    _, presentation = _live_run(_acts(box8=[80.0]), "demo.run.line2a.live")
    [line] = [s["resolved"] for s in presentation["sections"] if s["field"]["id"] == P + "form1040.line-2a"]
    assert line["value"] == 80


@pytest.mark.live
def test_a_recorded_answer_replaces_the_default(tmp_path: Path) -> None:
    """Recorder witness: a plain answer saved through the common recorder."""
    log = ActLog(tmp_path / "workspace", tax_registry())
    fields = _slice()
    fact = P + "lines29-31-scope.no-other-refundable-credits"
    record_answers_durably(
        log, AdoptedPackage(fields.package, fields.members, fields.schemas),
        answers=[Answer(fact, {"tax-year": "2025"}, "no")], submission_id="demo.save.credits",
        actor=USER, at="2026-10-03T11:00:00Z", expected_revision=0,
    )
    assert log.read().acts[-1]["payload"]["finding"]["value"] == "no"
