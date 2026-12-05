"""Exact citation text, package switches and Form 8949 through the live run."""

from collections.abc import Sequence
from copy import deepcopy
from functools import cache
import json
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.presentation_projection import (
    PresentationModelError,
    validate_presentation_model,
)
from tests.test_f1099k_box4_withholding_live import adoption, journal, saved
from tools import recorded_replay as rr
from tools.sale_amounts_migration import act_finding, migrate_recorded_acts

pytestmark = pytest.mark.live

EVIDENCE = (
    Path(__file__).resolve().parents[1] / "docs/phases/engine-breadth/milestones"
)
BASE = "v123"
NEXT = "v124"
QBI = "tax.us.2025.qbi.no-qbi-deduction-declared"
QBI_BASE = "Taxpayer assertion: no-qbi-deduction-declared"
QBI_NAME = "Whether you claimed no qualified business income deduction"


@cache
def _census() -> Any:
    return rr._module("citation_names_live_census", EVIDENCE / "citation-labels-plain-evidence/census.py")


def _pins(acts: Sequence[dict[str, Any]], fact_type: str) -> set[str]:
    return {
        finding["id"] for act in acts if (finding := act_finding(act))
        if finding["fact_id"].split("|", 1)[0] == fact_type
    }


def _buttons(model: dict[str, Any], pins: set[str]) -> list[dict[str, Any]]:
    page = _census().render([("demo.citation-name.buttons", model)])["demo.citation-name.buttons"]
    return [button for button in page["buttons"] if button["pinId"] in pins]


def _assert_text(buttons: list[dict[str, Any]], count: int, text: str) -> None:
    assert [b["label"] for b in buttons] == [text] * count, "citation text differs"


@pytest.mark.parametrize(("demo", "fact_type", "count", "name"), [
    ("wages", QBI, 1, QBI_NAME),
    ("wages", "rounding.convention", 18, "How amounts were rounded for 2025 federal income tax"),
    ("tax-exempt-interest", "tax.us.2025.f1099int.box8-tax-exempt-interest", 1,
     "The tax-exempt interest amount in Form 1099-INT box 8"),
    ("tax-exempt-interest", "tax.us.2025.f1099int.box9-specified-pab-authority", 1,
     "Whether Form 1099-INT box 9 was blank or zero"),
    ("tax-exempt-interest", "tax.us.2025.f1099div.box13-specified-pab-authority", 1,
     "Whether Form 1099-DIV box 13 was blank or zero"),
    ("children", "tax.us.2025.ctc.child.under-17", 3, "Whether this child was under 17 at the end of 2025"),
])
def test_demo_citation_shows_exact_package_name(demo: str, fact_type: str, count: int, name: str) -> None:
    acts = migrate_recorded_acts(dict(_census().demo_lists())[f"demo.{demo}"])
    pins = _pins(acts, fact_type)
    if fact_type.endswith("-specified-pab-authority"):
        assert [finding["value"] for act in acts if (finding := act_finding(act))
                if finding["id"] in pins] == [None]
    before, after = (rr.saved_output(core, acts, "demo.citation-name.control") for core in (BASE, NEXT))
    assert before["outcome"] == after["outcome"] == "success"
    base = _buttons(before["model"], pins)
    assert len(base) == count
    with pytest.raises(AssertionError, match="citation text differs"):
        _assert_text(base, count, name)
    assert _buttons(after["model"], pins) == [{**button, "label": name} for button in base]


@pytest.fixture
def switched_journal(tmp_path: Path) -> list[tuple[str, tuple[dict[str, Any], ...], set[str], list[dict[str, Any]]]]:
    acts = dict(_census().demo_lists())["demo.wages"]
    log = journal(tmp_path / "workspace", acts, BASE)
    original = log.read()
    pins = _pins(original.acts, QBI)
    expected_button = None
    revisions = []
    for i, (version, text) in enumerate(((BASE, QBI_BASE), (NEXT, QBI_NAME), (BASE, QBI_BASE))):
        if i:
            state = log.read()
            log.append(adoption(state.acts, version), expected_revision=state.revision)
        state = log.read()
        assert state.acts[:original.revision] == original.acts
        assert [act["kind"] for act in state.acts[original.revision:]] == ["package-adoption"] * i
        run = saved(tmp_path / f"demo-switch-{i}", state.acts, version, "citation-name")
        buttons = _buttons(run["model"], pins)
        _assert_text(buttons, 1, text)
        if expected_button is None:
            expected_button = buttons[0]
        assert buttons == [{**expected_button, "label": text}]
        revisions.append((version, state.acts, pins, buttons))
    return revisions


def test_recorded_replay_matches_coordinator_at_each_package_switch(
    switched_journal: list[tuple[str, tuple[dict[str, Any], ...], set[str], list[dict[str, Any]]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    track = rr._get_test().track0()
    original_projection = track.make_v82_projection
    pin_models: list[dict[str, Any]] = []

    def capture_projection(core: Any, outcome: Any) -> Any:
        pin_models.append(json.loads(outcome.presentation_path.read_text(encoding="utf-8")))
        return original_projection(core, outcome)

    monkeypatch.setattr(track, "make_v82_projection", capture_projection)
    for version, acts, pins, buttons in switched_journal:
        replayed = rr.saved_output(version, acts, "demo.citation-name.replay")
        assert replayed["outcome"] == "success", replayed
        assert _buttons(replayed["model"], pins) == buttons

        pin = rr.pin_run(version, acts, "demo.citation-name.pin")
        assert "error" not in pin, pin
        (model,) = pin_models
        pin_models.clear()
        assert _buttons(model, pins) == buttons


def test_recorded_replay_prepares_fixtures_with_only_a_prior_year_adoption() -> None:
    acts = dict(_census().demo_lists())["demo.wages"]
    core = rr.resolve_core(NEXT)
    fixture_adoption = rr.prepare_replay_acts(
        core, acts, "demo.citation-name.prior-year", harness=rr._get_harness(),
    )
    (prior,) = (act for act in fixture_adoption if act["kind"] == "package-adoption")
    prior["payload"]["scope"]["year"] = "2024"
    prior["committed_against"] = len(acts)
    with_prior = [*acts, prior]
    run_id = "demo.citation-name.prior-year"
    replayed = rr.saved_output(core, with_prior, run_id)
    assert replayed["outcome"] == "success", replayed
    expected = rr.saved_output(core, acts, run_id)
    pins = _pins(acts, QBI)
    assert _buttons(replayed["model"], pins) == _buttons(expected["model"], pins)

    pin = rr.pin_run(core, with_prior, run_id)
    assert "error" not in pin, pin
    assert pin == rr.pin_run(core, acts, run_id)


@pytest.mark.parametrize("reason", ["ADOPTION_AMBIGUOUS", "ADOPTION_NONE_CURRENT"])
def test_recorded_replay_refuses_bad_in_scope_adoptions(reason: str) -> None:
    acts = dict(_census().demo_lists())["demo.wages"]
    core = rr.resolve_core(NEXT)
    harness = rr._get_harness()
    run_id = "demo.citation-name.bad-adoption"
    prepared = rr.prepare_replay_acts(core, acts, run_id, harness=harness)
    (original,) = (act for act in prepared if act["kind"] == "package-adoption")
    if reason == "ADOPTION_AMBIGUOUS":
        conflicting = {**original, "act_id": "demo.citation-name.conflicting-adoption"}
        adoptions = [original, conflicting]
    else:
        del original["payload"]["package"]
        adoptions = [original]
    with pytest.raises(ValueError, match=reason):
        rr.prepare_replay_acts(core, [*acts, *adoptions], run_id, harness=harness)


def test_recorded_evidence_keeps_precedence() -> None:
    acts = deepcopy(dict(_census().demo_lists())["demo.wages"])
    pin, = _pins(acts, QBI)
    index = next(i for i, act in enumerate(acts) if act_finding(act).get("id") == pin)
    evidence_id = "demo.citation-name.evidence"
    label = "Demo business deduction answer"
    act_finding(acts[index])["evidence_ids"] = [evidence_id]
    acts.insert(index, {
        **{key: acts[index][key] for key in ("schema", "actor", "at")},
        "act_id": "demo.citation-name.submit-evidence", "kind": "evidence-submitted",
        "payload": {"evidence": {
            "schema": "evidence.v1", "id": evidence_id, "kind": "demo.citation-name.answer",
            "label": label, "content": {},
        }},
    })
    for revision, act in enumerate(acts):
        act["committed_against"] = revision
    saved_run = rr.saved_output(NEXT, migrate_recorded_acts(acts), "demo.citation-name.evidence-control")
    assert saved_run["outcome"] == "success"
    _assert_text(_buttons(saved_run["model"], {pin}), 1, label)


@pytest.mark.parametrize("with_pin_label", [True, False])
def test_form8949_description_and_pinned_sale_check_are_preserved(with_pin_label: bool) -> None:
    sale_census = rr._module("citation_names_sale_demo", EVIDENCE / "f8949-row-codes-evidence/census.py")
    models = [sale_census.synthetic_run(version)[0]["model"] for version in (BASE, NEXT)]
    rows = [_census().sale_rows(model) for model in models]
    assert len(rows[0]) == len(rows[1]) == 12
    assert json.dumps(rows[0]) == json.dumps(rows[1])
    assert _buttons(models[0], {r["citation"]["pinId"] for r in rows[0]}) == _buttons(
        models[1], {r["citation"]["pinId"] for r in rows[1]},
    )
    refusals = []
    for model, sale_rows in zip(models, rows, strict=True):
        validate_presentation_model(model)
        sale_row = next(row for row in sale_rows if row["columnF"] == "W" and row["box"] == "A")
        if not with_pin_label:
            model["pinLabels"].pop(sale_row["citation"]["pinId"])
        sale_row["description"] = "Demo substituted sale description"
        with pytest.raises(PresentationModelError, match=r"saleRows\[.*pinned sale") as refused:
            validate_presentation_model(model)
        refusals.append(str(refused.value))
    assert refusals[0] == refusals[1]
