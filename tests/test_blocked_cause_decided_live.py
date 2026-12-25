"""A blocked line on core v1 names the causes it can already know.

The synthetic demo.* base return leaves the taxpayer's age and blindness
unanswered. The dependents worksheet asks both, and a single return does not
ask the spouse questions. A positive Form 1099-DIV box 7 names the direct
foreign-tax election and its scope questions in that same run. A return with
no positive box 7 does not.

``tools.recorded_replay.saved_output`` loads the sale audit harness, whose
bundle files are gone, so these runs call ``live_coordinate_run`` on the
acts ``_finish`` already adopted onto v1.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.test_form_1099_withholding import _assert, _close, _head, _introduce, _transition
from tests.test_refund_or_amount_owed_track1 import USER, _finish
from tools.reference_outputs import RUN_SCOPE

pytestmark = pytest.mark.live

P = "tax.us.2025."
DEPENDENTS = "rule.dependents-worksheet-line-1"
FTC = "rule.schedule3-line1-direct-ftc"
TAXPAYER = ["tax.us.2025.taxpayer-over-65-effective", "taxpayer_blind"]
TAXPAYER_FACTS = (P + "taxpayer-over-65", P + "taxpayer-blind")
# The age box is asked as a date of birth.
TAXPAYER_QUESTIONS = {P + "birth-date.taxpayer", P + "taxpayer-blind"}
SPOUSE_QUESTIONS = {P + "birth-date.spouse", P + "spouse-blind"}
FTC_PREFIX = P + "direct-ftc"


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
        kept.append(copy_act(act))
    return kept


def copy_act(act: dict[str, Any]) -> dict[str, Any]:
    copied: dict[str, Any] = json.loads(json.dumps(act))
    return copied


def _coordinate(name: str, acts: list[dict[str, Any]], withhold: tuple[str, ...]) -> dict[str, Any]:
    finished = _finish(acts, note="demo.bcd.control." + name, withhold=withhold)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=core_v1.ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope=dict(RUN_SCOPE),
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id="demo.bcd.control." + name,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.presentation_path is not None and outcome.output_path is not None
        return {
            "model": json.loads(outcome.presentation_path.read_text(encoding="utf-8")),
            "report": json.loads(outcome.output_path.read_text(encoding="utf-8")),
        }


@cache
def _base_saved() -> dict[str, Any]:
    """Age and blindness left out. Every other base answer stays."""
    acts = _drop(base_return(), set(TAXPAYER_FACTS))
    return _coordinate("base", acts, TAXPAYER_FACTS)


@cache
def _without_box7_saved() -> dict[str, Any]:
    """No positive box 7, with age/blindness and FTC election/scopes left out."""
    base = base_return()
    ftc = {fact for fact in _fact_types(base) if fact.startswith(FTC_PREFIX)}
    acts = _drop(base, set(TAXPAYER_FACTS) | ftc)
    return _coordinate("without-box7", acts, (*TAXPAYER_FACTS, FTC_PREFIX))


@cache
def _foreign_saved() -> dict[str, Any]:
    """Box 7 of 40 on a closed family, with the election and scopes left out."""
    acts = _drop(base_return(), {P + "f1099div.7.source-closure"})
    payer, statement = "demo.bcd.div7.payer", "demo.bcd.div7.statement"
    _introduce(acts, payer, "tax.us.dividend-payer")
    _introduce(acts, statement, "tax.us.1099div-statement")
    keys = (("payer", payer), ("statement", statement))
    _assert(acts, "demo.bcd.div7.country", P + "f1099div.box8-country-companion", keys, "FR")
    _assert(acts, "demo.bcd.div7.ordinary", P + "f1099div.box1a-ordinary", keys, 100.0)
    head = _head(acts, P + "f1099div.7")
    successor = _transition(
        acts, (P + "f1099div.7", "v1"), head, "demo.bcd.div7.h1",
        "demo.bcd.div7.member", P + "f1099div.box7-foreign-tax-paid", keys, 40.0,
    )
    _close(acts, P + "f1099div.7.source-closure", successor, "demo.bcd.div7.closure")
    # The base already answered these. Drop them after the recording above
    # (that recording does not touch them) and keep the completion from
    # putting the base answers back.
    recorded = _drop(acts, {fact for fact in _fact_types(acts) if fact.startswith(FTC_PREFIX)})
    return _coordinate("foreign-tax", recorded, (FTC_PREFIX,))


def _fact_types(acts: list[dict[str, Any]]) -> set[str]:
    found: set[str] = set()
    for act in acts:
        payload = act.get("payload") or {}
        candidates = [payload.get("finding")]
        member = payload.get("member")
        if isinstance(member, dict):
            candidates.append(member.get("finding"))
        for finding in candidates:
            if isinstance(finding, dict) and isinstance(finding.get("fact_id"), str):
                found.add(finding["fact_id"].split("|", 1)[0])
    return found


def _missing(saved: dict[str, Any], rule: str) -> list[str]:
    rows = [row for row in saved["report"]["dispositions"] if row["artifact_id"] == P + rule]
    assert len(rows) == 1
    assert rows[0]["disposition"] == "blocked"
    missing: list[str] = rows[0]["missing"]
    return missing


def _questions(saved: dict[str, Any], line: str) -> set[str]:
    sections = [section for section in saved["model"]["sections"] if section["field"]["id"] == P + line]
    assert len(sections) == 1, line
    resolved = sections[0]["resolved"]
    assert resolved["disposition"] == "blocked"
    groups = {group["id"]: group for group in saved["model"]["questionGroups"]}
    return {
        groups[ref["groupId"]]["answerTarget"]["factTypeId"]
        for ref in resolved.get("questionRefs", [])
        if any(scope["status"] == "unanswered" for scope in ref["scopes"])
    }


def _ftc_causes() -> list[str]:
    rule = core_v1.load_content("rule.schedule3-line1-direct-ftc.v6.json")
    scope = next(
        node for node in rule["when"]["args"][1]["args"]
        if node["op"] == "conditional_dependency_set"
    )
    causes = [member["name"] for member in scope["members"]]
    assert len(causes) == 23 and causes[0] == P + "direct-ftc.election-resolved"
    assert all(name.startswith(P + "direct-ftc-scope.") for name in causes[1:])
    return causes


def _ftc_questions() -> set[str]:
    # Each layered symbol routes back to the underlying answer.
    return {name.removesuffix("-resolved") for name in _ftc_causes()}


def test_dependents_row_and_line_12e_ask_both_taxpayer_questions() -> None:
    saved = _base_saved()
    assert set(TAXPAYER) <= set(_missing(saved, DEPENDENTS))
    assert TAXPAYER_QUESTIONS <= _questions(saved, "form1040.line-12e")


def test_positive_box_7_names_the_election_and_scope_in_round_one() -> None:
    saved = _foreign_saved()
    causes = _ftc_causes()
    assert set(causes) <= set(_missing(saved, FTC))
    assert _ftc_questions() <= _questions(saved, "schedule3.line-1")


def test_only_positive_box_7_opens_the_election_and_scope_questions() -> None:
    without_box7 = _without_box7_saved()
    assert not set(_ftc_causes()) & set(_missing(without_box7, FTC))
    assert not _ftc_questions() & _questions(without_box7, "schedule3.line-1")


def test_empty_dependents_start_asks_taxpayer_questions_without_spouse_questions() -> None:
    saved = _base_saved()
    assert set(TAXPAYER) <= set(_missing(saved, DEPENDENTS))
    assert TAXPAYER_QUESTIONS <= _questions(saved, "form1040.line-12e")
    assert not SPOUSE_QUESTIONS & _questions(saved, "form1040.line-12e")
