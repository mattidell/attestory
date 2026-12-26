"""Exact citation text, re-adoption and Form 8949 through the live run, on core v1."""

from collections.abc import Iterator, Sequence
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
from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.kernel.act_log import ActLog
from tests import core_v1
from tests.helpers.current_core_returns import finished_acts
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.test_withholding_closure import _drop_repeat_genesis
from tools import recorded_replay as rr
from tools.sale_amounts_migration import act_finding, registry

pytestmark = pytest.mark.live

EVIDENCE = (
    Path(__file__).resolve().parents[1] / "docs/phases/engine-breadth/milestones"
)
CORE = core_v1.PACKAGE_VERSION
BUSINESS = "tax.us.2025.schedule1-part1-scope.no-sch1-line3-business"
BUSINESS_NAME = "Whether you had no income from a business of your own or pay treated as self-employment"
USER = "demo.user.filer-1"


def _demo(name: str) -> list[dict[str, Any]]:
    """A complete current-core demo return (it needs no migration).

    The base return opens some sale families twice; the later chain is kept, as
    ``finished_acts`` does.
    """
    return _drop_repeat_genesis(deepcopy(dict(_census().demo_lists())[f"demo.{name}"]))


def _journal(path: Path, acts: list[dict[str, Any]]) -> ActLog:
    """The demo return on an act log, its package adoption first."""
    log = ActLog(path, registry())
    entries = finished_acts(acts, "demo.citation-name")
    (package_act,) = (act for act in entries if act["kind"] == "package-adoption")
    ordered = [package_act, *(act for act in entries if act is not package_act)]
    for index, act in enumerate(ordered):
        act["committed_against"] = index
    log.append_batch(ordered, expected_revision=0)
    return log


def _readoption(acts: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """A later adoption of the same core that supersedes the journal's own."""
    act: dict[str, Any] = _finish([], note="demo.citation-name.readopt")[-1]
    predecessor = max((row for row in acts if row["kind"] == "package-adoption"),
                      key=lambda row: row["payload"]["revision"])
    act["act_id"] = f"demo.citation-name.adopt.{len(acts)}"
    act["committed_against"] = len(acts)
    act["payload"].update(revision=predecessor["payload"]["revision"] + 1, supersedes=predecessor["act_id"])
    return act


def _saved(path: Path, acts: Sequence[dict[str, Any]], note: str) -> dict[str, Any]:
    outcome = live_coordinate_run(
        WorkspaceCapability(path), repo_root=core_v1.ROOT, authoritative_acts=acts, workspace_revision=len(acts),
        run_scope={"jurisdiction": "us", "year": "2025"}, scope_user=USER,
        request={"schema": "run-request.v1"}, run_id=f"demo.{note}",
        governance_pins=[], surface=core_v1.SURFACE, output_name=f"{note}.json",
    )
    assert outcome.refusal is None and outcome.presentation_path is not None
    return {"model": json.loads(outcome.presentation_path.read_text(encoding="utf-8"))}


@cache
def _census() -> Any:
    return rr._module("citation_names_live_census", EVIDENCE / "citation-labels-plain-evidence/census.py")


def _pins(acts: Sequence[dict[str, Any]], fact_type: str) -> set[str]:
    return {
        finding["id"] for act in acts if (finding := act_finding(act))
        if finding["fact_id"].split("|", 1)[0] == fact_type
    }


def _citation_ids(value: Any) -> Iterator[str]:
    if isinstance(value, list):
        for item in value:
            yield from _citation_ids(item)
    elif isinstance(value, dict):
        if "pinId" in value:
            yield value["pinId"]
        for item in value.values():
            yield from _citation_ids(item)


def _citations(model: dict[str, Any], pins: set[str]) -> list[tuple[str, str]]:
    return [(pin, model["pinLabels"][pin]) for pin in _citation_ids(model) if pin in pins]


@pytest.mark.parametrize(("demo", "fact_type", "count", "name"), [
    ("wages", BUSINESS, 1, BUSINESS_NAME),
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
    acts = _demo(demo)
    pins = _pins(acts, fact_type)
    if fact_type.endswith("-specified-pab-authority"):
        assert [finding["value"] for act in acts if (finding := act_finding(act))
                if finding["id"] in pins] == [None]
    run = rr.saved_output(CORE, acts, "demo.citation-name.control")
    assert run["outcome"] == "success"
    citations = _citations(run["model"], pins)
    # A pin is cited at every site that reads it, so the count is a floor.
    assert len(citations) >= count
    assert {label for _, label in citations} == {name}
    assert not any(label.startswith("Taxpayer assertion:") for _, label in citations)


@pytest.fixture
def readopted_journal(tmp_path: Path) -> list[tuple[tuple[dict[str, Any], ...], set[str], list[tuple[str, str]]]]:
    """The journal as first adopted, then after a later adoption of the same core supersedes it."""
    log = _journal(tmp_path / "workspace", _demo("wages"))
    original = log.read()
    pins = _pins(original.acts, BUSINESS)
    expected_citations = None
    revisions = []
    for i in range(2):
        if i:
            state = log.read()
            log.append_batch([_readoption(state.acts)], expected_revision=state.revision)
        state = log.read()
        assert state.acts[:original.revision] == original.acts
        assert [act["kind"] for act in state.acts[original.revision:]] == ["package-adoption"] * i
        run = _saved(tmp_path / f"demo-readopt-{i}", state.acts, "citation-name")
        citations = _citations(run["model"], pins)
        assert citations
        assert {label for _, label in citations} == {BUSINESS_NAME}
        if expected_citations is None:
            expected_citations = citations
        assert citations == expected_citations
        revisions.append((state.acts, pins, citations))
    return revisions


def test_recorded_replay_matches_coordinator_at_each_adoption(
    readopted_journal: list[tuple[tuple[dict[str, Any], ...], set[str], list[tuple[str, str]]]],
) -> None:
    for acts, pins, citations in readopted_journal:
        replayed = rr.saved_output(CORE, acts, "demo.citation-name.replay")
        assert replayed["outcome"] == "success", replayed
        assert _citations(replayed["model"], pins) == citations


def test_recorded_replay_prepares_fixtures_with_only_a_prior_year_adoption() -> None:
    acts = _demo("wages")
    core = rr.resolve_core(CORE)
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
    pins = _pins(acts, BUSINESS)
    assert _citations(replayed["model"], pins) == _citations(expected["model"], pins)


@pytest.mark.parametrize("reason", ["ADOPTION_AMBIGUOUS", "ADOPTION_NONE_CURRENT"])
def test_recorded_replay_refuses_bad_in_scope_adoptions(reason: str) -> None:
    acts = _demo("wages")
    core = rr.resolve_core(CORE)
    harness = rr._get_harness()
    run_id = "demo.citation-name.bad-adoption"
    prepared = rr.prepare_replay_acts(core, acts, run_id, harness=harness)
    (original,) = (act for act in prepared if act["kind"] == "package-adoption")
    # Completion adds acts, so the prepared adoption names a later revision than
    # the unfinished list this test appends it to.
    original["committed_against"] = len(acts)
    original["payload"]["revision"] = len(acts)
    if reason == "ADOPTION_AMBIGUOUS":
        conflicting = {**original, "act_id": "demo.citation-name.conflicting-adoption"}
        adoptions = [original, conflicting]
    else:
        del original["payload"]["package"]
        adoptions = [original]
    with pytest.raises(ValueError, match=reason):
        rr.prepare_replay_acts(core, [*acts, *adoptions], run_id, harness=harness)


def test_recorded_evidence_keeps_precedence() -> None:
    acts = _demo("wages")
    pin, = _pins(acts, BUSINESS)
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
    saved_run = rr.saved_output(CORE, acts, "demo.citation-name.evidence-control")
    assert saved_run["outcome"] == "success"
    citations = _citations(saved_run["model"], {pin})
    assert citations
    assert {text for _, text in citations} == {label}


@pytest.mark.parametrize("with_pin_label", [True, False])
def test_form8949_description_and_pinned_sale_check_are_preserved(with_pin_label: bool) -> None:
    sale_census = rr._module("citation_names_sale_demo", EVIDENCE / "f8949-row-codes-evidence/census.py")
    model = sale_census.synthetic_run(CORE)[0]["model"]
    rows = _census().sale_rows(model)
    assert len(rows) == 12
    assert _citations(model, {r["citation"]["pinId"] for r in rows})
    validate_presentation_model(model)
    sale_row = next(row for row in rows if row["columnF"] == "W" and row["box"] == "A")
    if not with_pin_label:
        model["pinLabels"].pop(sale_row["citation"]["pinId"])
    sale_row["description"] = "Demo substituted sale description"
    with pytest.raises(PresentationModelError, match=r"saleRows\[.*pinned sale"):
        validate_presentation_model(model)
