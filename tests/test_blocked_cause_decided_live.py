"""Decision 4 through live_coordinate_run and its saved presentation model."""

from functools import cache
import json
from pathlib import Path
from typing import Any

import pytest

from tests import evidence_loader
from tools import recorded_replay as rr

ROOT = Path(__file__).resolve().parents[1]
PRIOR = ROOT / "docs/phases/engine-breadth/milestones/blocked-cause-named-evidence/census.py"
P = "tax.us.2025."
DEPENDENTS = "rule.dependents-worksheet-line-1"
FTC = "rule.schedule3-line1-direct-ftc"
TAXPAYER = ["taxpayer_over_65", "taxpayer_blind"]
TAXPAYER_QUESTIONS = {P + "taxpayer-over-65", P + "taxpayer-blind"}
SPOUSE_QUESTIONS = {P + "spouse-over-65", P + "spouse-blind"}
FTC_ELECTION = P + "direct-ftc.election"
FTC_SCOPE = P + "direct-ftc-scope."


@cache
def _starts() -> dict[tuple[str, str], rr.Acts]:
    census: Any = evidence_loader.load(PRIOR, "bcd_live_census")
    census.CORE_VERSION = "v120"
    personas = census.personas(rr.resolve_core("v120"))
    return {
        (name, mode): census.materialize(personas[name], census.withhold(personas[name], mode))
        for name, mode in (("base", "scope"), ("base", "empty"), ("foreign-tax", "empty"))
    }


@cache
def _saved(version: str, name: str, mode: str) -> dict[str, Any]:
    saved = rr.saved_output(version, _starts()[name, mode], f"demo.bcd.control.{name}.{mode}")
    assert saved["outcome"] == "success"
    return saved


def _missing(saved: dict[str, Any], rule: str) -> list[str]:
    rows = [row for row in saved["report"]["dispositions"] if row["artifact_id"] == P + rule]
    assert len(rows) == 1
    assert rows[0]["disposition"] == "blocked"
    assert rows[0]["code"] == "DEPENDENCY_ABSENT"
    missing: list[str] = rows[0]["missing"]
    return missing


def _questions(saved: dict[str, Any], line: str) -> set[str]:
    model = saved["model"]
    sections = [section for section in model["sections"] if section["field"]["id"] == P + line]
    assert len(sections) == 1
    resolved = sections[0]["resolved"]
    assert resolved["disposition"] == "blocked"
    groups = {group["id"]: group for group in model["questionGroups"]}
    return {
        groups[ref["groupId"]]["answerTarget"]["factTypeId"]
        for ref in resolved.get("questionRefs", [])
        if any(scope["status"] == "unanswered" for scope in ref["scopes"])
    }


def _ftc_causes() -> list[str]:
    rule = json.loads((rr.CONTENT / "rule.schedule3-line1-direct-ftc.v6.json").read_bytes())
    scope = next(
        node for node in rule["when"]["args"][1]["args"]
        if node["op"] == "conditional_dependency_set"
    )
    causes = [member["name"] for member in scope["members"]]
    assert len(causes) == 23 and causes[0] == FTC_ELECTION
    assert all(name.startswith(FTC_SCOPE) for name in causes[1:])
    return causes


def _ftc_questions() -> set[str]:
    # The effective scope symbol routes back to the underlying answer.
    return {name.removesuffix("-effective") for name in _ftc_causes()}


def _check_dependents(version: str, mode: str) -> None:
    base = _saved("v120", "base", mode)
    saved = _saved(version, "base", mode)
    assert _missing(saved, DEPENDENTS) == [*_missing(base, DEPENDENTS), *TAXPAYER]
    assert TAXPAYER_QUESTIONS <= _questions(saved, "form1040.line-12e")


def _check_positive_ftc(version: str) -> None:
    base = _saved("v120", "foreign-tax", "empty")
    saved = _saved(version, "foreign-tax", "empty")
    causes = _ftc_causes()
    assert _missing(saved, FTC) == [*_missing(base, FTC), *causes]
    assert _ftc_questions() <= _questions(saved, "schedule3.line-1")


def test_dependents_row_and_line_12e_ask_both_taxpayer_questions() -> None:
    baseline = _saved("v120", "base", "scope")
    assert not set(TAXPAYER) & set(_missing(baseline, DEPENDENTS))
    assert not TAXPAYER_QUESTIONS & _questions(baseline, "form1040.line-12e")
    _check_dependents("v121", "scope")


def test_positive_box_7_names_the_election_and_scope_in_round_one() -> None:
    baseline = _saved("v120", "foreign-tax", "empty")
    causes = set(_ftc_causes())
    assert not causes & set(_missing(baseline, FTC))
    assert not _ftc_questions() & _questions(baseline, "schedule3.line-1")
    _check_positive_ftc("v121")


def test_only_positive_box_7_opens_the_election_and_scope_questions() -> None:
    _check_positive_ftc("v121")
    without_box7 = _saved("v121", "base", "empty")
    assert _missing(without_box7, FTC) == _missing(_saved("v120", "base", "empty"), FTC)
    assert not _ftc_questions() & _questions(without_box7, "schedule3.line-1")


def test_empty_dependents_start_asks_taxpayer_questions_without_spouse_questions() -> None:
    _check_dependents("v121", "empty")
    assert not SPOUSE_QUESTIONS & _questions(_saved("v121", "base", "empty"), "form1040.line-12e")


@pytest.mark.parametrize("control", [
    test_dependents_row_and_line_12e_ask_both_taxpayer_questions,
    test_positive_box_7_names_the_election_and_scope_in_round_one,
    test_only_positive_box_7_opens_the_election_and_scope_questions,
    test_empty_dependents_start_asks_taxpayer_questions_without_spouse_questions,
])
def test_live_controls_fail_with_v120_in_place_of_v121(control: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    save = _saved

    def on_base(version: str, name: str, mode: str) -> dict[str, Any]:
        return save("v120", name, mode)

    monkeypatch.setitem(globals(), "_saved", on_base)
    with pytest.raises(AssertionError, match=r"(?s)assert .*== "):
        control()
