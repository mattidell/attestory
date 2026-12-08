"""Track 1: each credit line explains itself (runs go through ``live_coordinate_run``).

On core v63 seven form fields carried Form 1040 line 27a's disposition texts, so a saved
return told the reader that the child tax credit (line 19) is "the earned income credit".
Core v64 gave each of the seven its own line's texts; later cores reworded them (core v117
wrote plain sentences). Every case reads or runs the current core (v1). Synthetic ``demo.*``
data only.
"""

from __future__ import annotations

import copy
import functools
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1, evidence_loader
from tests.test_form_1099_k_income import _handover
from tests.test_form_1099_withholding import _social_security_withholding, _unemployment_withholding
from tests.test_other_dependents_credit_track1 import _complete, build, ctc_child
from tests.test_refund_or_amount_owed_track1 import ROOT, USER, _act, _attested, _finish, _load

SURVEY = ROOT / "docs/phases/engine-breadth/milestones/credit-line-explanations-evidence/survey.py"
P = "tax.us.2025."
OD = "tax.us.2025.ctc.no-other-dependent"
DTB_PREFIX = "tax.us.2025.dtb.child."

# form-field id -> (own line its published text names, filename stem)
FIELDS: dict[str, tuple[str, str]] = {
    P + "form1040.line-19": ("Form 1040 line 19", "form1040.line-19"),
    P + "form1040.line-28": ("Form 1040 line 28", "form1040.line-28"),
    P + "form.sch8812.line-4": ("Schedule 8812 line 4", "form.sch8812.line-4"),
    P + "form.sch8812.line-14": ("Schedule 8812 line 14", "form.sch8812.line-14"),
    P + "form.sch8812.line-17": ("Schedule 8812 line 17", "form.sch8812.line-17"),
    P + "form.sch8812.line-20": ("Schedule 8812 line 20", "form.sch8812.line-20"),
    P + "form.sch8812.worksheet-a.line-5": ("Credit Limit Worksheet A line 5", "form.sch8812.worksheet-a.line-5"),
}
LINE27A_TEXTS = core_v1.load_content("form1040.line-27a.form-field.json")["dispositions"]
SYMBOL_19 = P + "ctc.form1040-line19"
SYMBOL_28 = P + "ctc.form1040-line28"


def _current(field_id: str) -> dict[str, Any]:
    """The form field the current core pins."""
    _, stem = FIELDS[field_id]
    version = core_v1.member_version(field_id)
    name = f"{stem}.form-field.json" if version == "v1" else f"{stem}.form-field.{version}.json"
    return core_v1.load_content(name)


def _survey() -> Any:
    return evidence_loader.load(SURVEY, "credit_line_survey")


# --- running -----------------------------------------------------------------------------


def _return(*, answered: bool = True) -> list[dict[str, object]]:
    """Single parent, wages $30,000, one qualifying child who also lived with a grandparent:
    the child tax credit (line 19), the earned income credit (line 27a) and the additional
    child tax credit (line 28) all publish. With ``answered`` false the dependent tie-breaker
    questions for the child are left unanswered, so the credit lines are blocked."""
    ret_answers = {
        OD: "yes",
        "tax.us.2025.eic.age-25-under-65": "yes",
        "tax.us.2025.eic.main-home-in-us": "yes",
    }
    acts = build(wages=30000.0, filing_status="single", children={"demo-child-1": ctc_child()},
                 return_answers=ret_answers)
    acts.append(_act(len(acts), "bundle-adoption", {"bundle": _load("dtb-questions.bundle.json")}))
    if answered:
        for k, v in {"another-could-claim": "yes", "multiple-other-claimants": "no",
                     "filer-is-parent": "yes", "other-is-parent": "no"}.items():
            fid = f"{DTB_PREFIX}{k}|child=demo-child-1,tax-year=2025"
            acts.append(_act(len(acts), "assertion", {"finding": _attested(f"demo.dtb.{k}", fid, v)}))
    acts = _complete(acts)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    return acts


@functools.lru_cache(maxsize=None)
def _present(closed: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    run_id = f"demo.cle.{'closed' if closed else 'open'}"
    finished = _finish(copy.deepcopy(_return(answered=closed)), note=run_id)
    finished = _handover(finished, surface=core_v1.SURFACE, reconfirm=True)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": "2025"},
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        assert outcome.refusal is None, f"{run_id} refused: {outcome.refusal}"
        assert outcome.presentation_path is not None
        model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
        assert outcome.output_path is not None
        report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
    pubs = {str(item.finding["symbol"]): item.finding for item in outcome.publications or ()}
    rows = [r for r in report.get("dispositions", []) if r.get("disposition") == "blocked"]
    blocked = {str(r["artifact_id"]) for r in rows}
    return model, {"pubs": pubs, "blocked": blocked, "rows": rows}


def _embedded_fields(node: Any, found: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    """Every form field the saved presentation embeds, by id."""
    if isinstance(node, dict):
        if isinstance(node.get("dispositions"), dict) and isinstance(node.get("id"), str) and "line" in node:
            found.setdefault(node["id"], []).append(node)
        for value in node.values():
            _embedded_fields(value, found)
    elif isinstance(node, list):
        for value in node:
            _embedded_fields(value, found)
    return found


def _texts(field: dict[str, Any]) -> dict[str, str]:
    return {code: row["explain"] for code, row in field["dispositions"].items()}


# --- the current fields ------------------------------------------------------------------


@pytest.mark.parametrize("field_id", sorted(FIELDS))
def test_current_texts_are_the_lines_own(field_id: str) -> None:
    line, _ = FIELDS[field_id]
    field = _current(field_id)
    assert field["id"] == field_id
    texts = _texts(field)
    assert set(texts) == set(LINE27A_TEXTS)
    for code, text in texts.items():
        assert "earned income credit" not in text.lower(), (code, text)
        assert text != LINE27A_TEXTS[code]["explain"], code
    assert texts["published_value"] == field["description"]
    assert texts["published_value"].startswith(line)


def test_corrected_descriptions_cover_both_credits_the_gates_and_part_ii_b() -> None:
    line19 = _current(P + "form1040.line-19")["description"]
    assert "child tax credit and the credit for other dependents" in line19
    line14 = _current(P + "form.sch8812.line-14")["description"]
    assert "never below zero" in line14 and "filer and spouse gates" in line14
    line28 = _current(P + "form1040.line-28")["description"]
    assert "three or more children" in line28 and "line 20 is below line 17" in line28


# --- the copy-check as a regression test ------------------------------------------------


def test_copy_check_finds_no_shared_text_among_the_seven() -> None:
    survey = _survey()
    fields = survey.form_fields(core_v1.package())
    assert [row for row in survey.shared_texts(fields) if set(row["fields"]) & set(FIELDS)] == []


def test_copy_check_flags_a_whole_text_copy_that_names_no_line() -> None:
    """Line 14's non-published texts planted on line 19 are caught by the shared-text check;
    a generic allowlisted phrase shared by two fields is not flagged."""
    survey = _survey()
    fields = {key: body for key, body in survey.form_fields(core_v1.package()).items() if key[0] in FIELDS}
    assert survey.shared_texts(fields) == []
    line14, line19 = (_current(fid) for fid in (P + "form.sch8812.line-14", P + "form1040.line-19"))
    planted = copy.deepcopy(line19)
    for code in ("blocked", "closure_backed_zero", "computed_zero", "guard_inapplicable"):
        planted["dispositions"][code]["explain"] = line14["dispositions"][code]["explain"]
    swapped = dict(fields)
    swapped[(P + "form1040.line-19", line19["version"])] = planted
    flagged = survey.shared_texts(swapped)
    assert {tuple(row["fields"]) for row in flagged} == {(P + "form.sch8812.line-14", P + "form1040.line-19")}
    assert len(flagged) == 4
    # a text that names no line and is shared by two fields is flagged unless it is allowlisted
    generic = copy.deepcopy(line19)
    generic["dispositions"]["blocked"]["explain"] = "Something went wrong."
    other = copy.deepcopy(line14)
    other["dispositions"]["blocked"]["explain"] = "Something went wrong."
    assert len(survey.shared_texts({("a", "v1"): generic, ("b", "v1"): other})) == 1
    other["dispositions"]["blocked"]["explain"] = generic["dispositions"]["blocked"]["explain"] = "Blocked."
    assert survey.shared_texts({("a", "v1"): generic, ("b", "v1"): other}) == []


# --- a saved presentation ----------------------------------------------------------------


@pytest.mark.parametrize("closed", [True, False], ids=["published", "blocked"])
def test_saved_presentation_shows_each_lines_own_text(closed: bool) -> None:
    model, run = _present(closed)
    fields = _embedded_fields(model, {})
    for fid in (P + "form1040.line-19", P + "form1040.line-28"):
        assert fields[fid], fid
        for field in fields[fid]:
            assert field["version"] == core_v1.member_version(fid)
            texts = _texts(field)
            assert texts == _texts(_current(fid))
            assert not any("earned income credit" in t.lower() for t in texts.values())
    if closed:
        assert SYMBOL_19 in run["pubs"] and SYMBOL_28 in run["pubs"]
    else:
        assert SYMBOL_19 not in run["pubs"] and SYMBOL_28 not in run["pubs"]
        assert P + "rule.ctc-form1040-line19" in run["blocked"]


def test_published_credit_values() -> None:
    _, run = _present(True)
    assert [Decimal(str(run["pubs"][s]["value"])) for s in (SYMBOL_19, P + "payments.line27a", SYMBOL_28)] == [
        Decimal(1475), Decimal(3261), Decimal(725)]
