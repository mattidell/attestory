"""Citation buttons name the record they cite (citation-labels Track 1)."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.entry_loop import _resolve_adopted_core_surface
from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.presentation_projection import (
    PresentationModelError,
    _plain_title_clause,
    build_presentation_model,
    validate_presentation_model,
)
from packages.derivation.runner import Publication
from packages.kernel.findings import EvidenceLifecycle, FindingState
from tools import generate_presentation_l2_golden as golden

REPO = Path(__file__).resolve().parents[1]
PAGE = REPO / "packages/presentation/pages/citation-walk.v1.html"
CENSUS = REPO / "docs/phases/engine-breadth/milestones/citation-labels-evidence/census.mjs"
USER = "demo.user.filer-1"
FALLBACKS = {"Supporting record", "Line reference"}
# The Track 1 review's marker list. A button that draws any of these, or an
# ADR id, or a tax.us. / demo. id, fails the saved-page control.
CONTRACT_MARKERS = (
    "ADR-",
    "Contributed categorical",
    "presence-before-value",
    "free supersession",
    "never boolean",
    "never a boolean",
    "milestone plan",
    "fact type",
    "guard_inapplicable",
    "conditional_dependency",
    "keyed by",
    "keyed on",
    "categorical domain",
    "successor to",
    "successor of",
    "never proves",
)
ENGINE_ID = re.compile(r"(?:tax\.us|demo)\.[A-Za-z0-9]")
ADR_ID = re.compile(r"(?i)(?<![A-Za-z0-9])ADR(?:-\s*|\s+)\d")
# A component tag with no declaration after it. "Exception 1 component C1"
# and "Completeness boundary component" match; a tag followed by ": {sentence}" does not.
_TAG_ONLY = re.compile(r"(?i)^[^.?:\n]{0,120}\bcomponent(?:\s+[A-Z]\d+)?$")
# A cut that stops on a function word or an open parenthesis. "for" is absent:
# a complete title may end "paid for".
_FUNCTION_WORD_END = re.compile(
    r"(?i)(?:\b(?:a|an|the|of|to|and|or|by|from|with|into|see|uses|whose|that)|\()\s*$"
)
WAGES_BUTTON = "W-2 — Synthetic employer, box 1"


def _buttons(model: dict[str, Any]) -> list[dict[str, Any]]:
    payload = json.dumps({"key": "case", "model": model}) + "\n"
    proc = subprocess.run(
        ["node", str(CENSUS), str(PAGE)],
        input=payload,
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
        env=os.environ.copy(),
    )
    rec = json.loads(proc.stdout.splitlines()[0])
    assert rec.get("error") is None, rec.get("error")
    return list(rec["buttons"])


def test_shared_field_citation_draws_each_line_name() -> None:
    field = {
        "schema": "form-field.v1",
        "id": "demo.field.line-a",
        "version": "v1",
        "form": {"authority": "IRS", "form_id": "1040", "tax_year": 2025, "jurisdiction": "US-federal"},
        "line": "a",
        "label": "Worksheet A line 1",
        "description": "Synthetic field",
        "binds_symbol": "demo.symbol.a",
        "citation": {"id": "demo.citation.shared", "version": "v1"},
        "dispositions": {
            "published_value": {"render": "{value}", "explain": "Saved explanation."},
        },
    }
    field_two = dict(field, id="demo.field.line-b", line="b", label="Worksheet A line 2", binds_symbol="demo.symbol.b")
    model = {
        "schema": "presentation-model.flat",
        "runId": "demo.run.citation-labels.shared",
        "pinLabels": {},
        "sections": [
            {
                "id": "line-a",
                "field": field,
                "resolved": {"disposition": "published_value", "value": 1},
                "citationSites": [],
            },
            {
                "id": "line-b",
                "field": field_two,
                "resolved": {"disposition": "published_value", "value": 2},
                "citationSites": [],
            },
        ],
        "citationGroups": [],
        "attachments": [],
        "unsupportedSourceFindings": [],
    }
    labels = [button["label"] for button in _buttons(model)]
    assert labels == ["Worksheet A line 1", "Worksheet A line 2"]


def test_live_page_names_a_source_finding_and_an_answer(tmp_path: Path) -> None:
    acts = golden.canonical_acts()
    cap = WorkspaceCapability(tmp_path / "L")
    outcome = live_coordinate_run(
        cap,
        repo_root=REPO,
        authoritative_acts=acts,
        workspace_revision=len(acts),
        run_scope=golden.SCOPE,
        scope_user=USER,
        request={"schema": "run-request.v1"},
        run_id="demo.citation-labels.live",
        governance_pins=[],
        surface=golden._surface(),
        output_name="out.json",
    )
    assert outcome.refusal is None
    assert outcome.presentation_path is not None
    model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
    validate_presentation_model(model)
    page = tmp_path / "page.html"
    page.write_bytes(_render_page(REPO, cap, outcome.presentation_path))
    buttons = _buttons(model)
    by_pin = {button["pinId"]: button["label"] for button in buttons}
    assert by_pin["demo.presentation-l2.finding.wages"] == "W-2 — Synthetic employer, box 1"
    assert by_pin["demo.presentation-l2.finding.status"] == "Filing status for tax year 2025"
    named = model.get("pinLabels") or {}
    for button in buttons:
        pin_id = button["pinId"]
        if pin_id in named:
            assert button["label"] == named[pin_id]
            assert button["label"] not in FALLBACKS
        elif (button.get("title") or "").startswith(pin_id + "@"):
            # Field citations that share an id keep the line name from the page.
            assert button["label"] not in FALLBACKS or button["label"] in {
                section["field"]["label"]
                for section in model["sections"]
                if ((section.get("field") or {}).get("citation") or {}).get("id") == pin_id
            }
    wages_line = next(
        section for section in model["sections"]
        if any(site.get("pinId") == "demo.presentation-l2.finding.wages" for site in section.get("citationSites") or [])
        and any(site.get("pinId") == "demo.presentation-l2.finding.status" for site in section.get("citationSites") or [])
    )
    assert wages_line["field"]["label"]


def test_plain_leading_clause_keeps_words_before_the_contract_note() -> None:
    wages = (
        "Wages, tips, other compensation in box 1 of one W-2 slip: keyed by employer, "
        "tax year, and the W-2-slip thing, never by submitted evidence (ADR-0011)"
    )
    gain = (
        "Whether the taxpayer has capital-gain distributions to declare for 2025 "
        "(ADR-0038 decision 1: declared-absence taxpayer-assertion pattern - value domain "
        "{yes, no}, never boolean, no default)"
    )
    schedule_d = (
        "Whether Schedule D is required for 2025 (ADR-0038 decision 1: "
        "this fact type names the declaration only. conditional_dependency_set guard)"
    )
    successor = (
        "Taxpayer assertion: the return claims no deduction for qualified tips "
        "(Schedule 1-A Parts II-IV). Successor to tax.us.2025.schedule1a."
        "no-additional-deductions-declared, narrowed to Parts II-IV."
    )
    contributed = (
        "Schedule 1 line 11 educator expenses adjustment is not present for tax year 2025. "
        "Contributed categorical assertion, domain {yes, no}, no default."
    )
    assert _plain_title_clause(wages) == (
        "Wages, tips, other compensation in box 1 of one W-2 slip"
    )
    assert _plain_title_clause(gain) == (
        "Whether the taxpayer has capital-gain distributions to declare for 2025"
    )
    assert _plain_title_clause(schedule_d) == "Whether Schedule D is required for 2025"
    assert _plain_title_clause(successor) == (
        "Taxpayer assertion: the return claims no deduction for qualified tips "
        "(Schedule 1-A Parts II-IV)."
    )
    assert _plain_title_clause(contributed) == (
        "Schedule 1 line 11 educator expenses adjustment is not present for tax year 2025."
    )
    assert _plain_title_clause("Filing status for tax year 2025") == "Filing status for tax year 2025"
    assert _plain_title_clause(
        "Rounding convention asserted for the 2025 US federal income-tax computation."
    ) == "Rounding convention asserted for the 2025 US federal income-tax computation."


def test_title_with_no_plain_clause_stores_nothing() -> None:
    assert _plain_title_clause(
        "Successor to tax.us.2025.schedule1a.no-additional-deductions-declared, narrowed."
    ) is None
    assert _plain_title_clause("(ADR-0038) declared-absence pattern, never boolean") is None
    assert _plain_title_clause("Contributed categorical assertion, domain {yes, no}") is None
    assert _plain_title_clause("   ") is None
    # The words before the id are only the function word "See", so there is no name.
    assert _plain_title_clause("See demo.fact.wages (ADR-0011)") is None


def test_contract_title_clause_is_what_the_projector_stores() -> None:
    model = _project_leaf(
        raw_id="demo.raw.status",
        fact_id="demo.fact-type.status|tax-year=2025",
        title=(
            "Whether Schedule D is required for 2025 (ADR-0038 decision 1: "
            "guard_inapplicable disposition, this fact type names the declaration only)"
        ),
        evidence_label=None,
    )
    assert model["pinLabels"]["demo.raw.status"] == "Whether Schedule D is required for 2025"
    assert model["pinLabels"]["demo.citation.line-x"] == "Demo line"

    unlabeled = _project_leaf(
        raw_id="demo.raw.absent",
        fact_id="demo.fact-type.absent|tax-year=2025",
        title="Successor to tax.us.2025.schedule1a.no-additional-deductions-declared.",
        evidence_label=None,
    )
    assert "demo.raw.absent" not in unlabeled["pinLabels"]
    assert unlabeled["pinLabels"]["demo.citation.line-x"] == "Demo line"

    evidence_wins = _project_leaf(
        raw_id="demo.raw.wages",
        fact_id="demo.fact-type.wages|tax-year=2025",
        title="Wages, tips, other compensation in box 1 of one W-2 slip: keyed by employer (ADR-0011)",
        evidence_label=WAGES_BUTTON,
    )
    assert evidence_wins["pinLabels"]["demo.raw.wages"] == WAGES_BUTTON


def test_conflicting_citation_labels_fail_closed() -> None:
    with pytest.raises(PresentationModelError, match="conflicting citation labels for pin 'demo.citation.line-x'"):
        _project_leaf(
            raw_id="demo.citation.line-x",
            fact_id="demo.fact.line|tax-year=2025",
            title="Filing status for tax year 2025",
            evidence_label="Evidence name",
            field_label="Demo line",
            citation_id="demo.citation.line-x",
        )


def test_naming_sentence_and_sentence_boundary() -> None:
    """The shapes the re-review named, and the boilerplate it probed."""
    completeness = (
        "Completeness boundary component (ADR-0052 Decision 2; milestone plan item 5): "
        "whether the return has no inbound capital-loss carryovers. "
        "Contributed categorical assertion, domain {yes, no}, no default, presence-before-value, "
        "free supersession."
    )
    exceptions = {
        "C1": "whether the return's only capital gains are Form 1099-DIV box-2a capital-gain distributions.",
        "C2": "whether the return has no capital losses.",
        "C3": "whether no capital gain is being deferred through a qualified opportunity fund.",
        "C4": "whether no Form 1099-DIV or substitute statement has an amount in box 2b, 2c, or 2d.",
    }
    for code, sentence in exceptions.items():
        title = (
            f"Exception 1 component {code} (ADR-0050): {sentence} "
            "Contributed categorical assertion, domain {yes, no}, no default."
        )
        assert _plain_title_clause(title) == sentence

    assert _plain_title_clause(completeness) == (
        "whether the return has no inbound capital-loss carryovers."
    )

    repayment = (
        "Schedule 1 / Form 1099-G residual scope completeness component: "
        "No unemployment compensation repayment of prior- or current-year overpayment is present "
        "for the bounded unemployment claim. "
        "Correction of a statement uses free supersession; repayment is unsupported and blocks."
    )
    assert _plain_title_clause(repayment) == (
        "Schedule 1 / Form 1099-G residual scope completeness component: "
        "No unemployment compensation repayment of prior- or current-year overpayment is present "
        "for the bounded unemployment claim."
    )
    box2 = (
        "Schedule 1 / Form 1099-G residual scope completeness component: "
        "No Form 1099-G box 2 state or local income tax refund, credit, or offset is present "
        "for the bounded unemployment claim. "
        "Box-1 family closure never proves box 2 absent."
    )
    assert _plain_title_clause(box2) == (
        "Schedule 1 / Form 1099-G residual scope completeness component: "
        "No Form 1099-G box 2 state or local income tax refund, credit, or offset is present "
        "for the bounded unemployment claim."
    )
    other_boxes = (
        "Schedule 1 / Form 1099-G residual scope completeness component: "
        "No Form 1099-G boxes 5–7 or 9 are present for the bounded unemployment claim. "
        "Box-1 closure never proves other boxes absent."
    )
    assert _plain_title_clause(other_boxes) == (
        "Schedule 1 / Form 1099-G residual scope completeness component: "
        "No Form 1099-G boxes 5–7 or 9 are present for the bounded unemployment claim."
    )

    # Leak probes. Each used to come back whole, or cut onto a function word.
    assert _plain_title_clause(
        "Whether Schedule D is required for 2025. Read only inside the conditional_dependency_set guard."
    ) == "Whether Schedule D is required for 2025."
    assert _plain_title_clause("Read only inside the conditional_dependency_set guard.") is None
    assert _plain_title_clause("Capital-gain distributions (see ADR 0038).") == "Capital-gain distributions"
    assert _plain_title_clause("Capital-gain distributions (see ADR-0038).") == "Capital-gain distributions"
    assert _plain_title_clause("Wages slip keyed by employer") == "Wages slip"
    assert _plain_title_clause("keyed by employer and tax year") is None
    assert _plain_title_clause(
        "Filing status for tax year 2025. contributed categorical assertion, domain {yes, no}."
    ) == "Filing status for tax year 2025."
    assert _plain_title_clause("Filing status for tax year 2025, never a boolean.") is None
    assert _plain_title_clause("categorical domain {yes, no}") is None
    assert _plain_title_clause(
        "Whether Schedule D is required for 2025. categorical domain {yes, no}."
    ) == "Whether Schedule D is required for 2025."
    assert _plain_title_clause(
        "Successor of tax.us.2025.schedule1a.no-additional-deductions-declared."
    ) is None


def _ends_mid_phrase(label: str) -> bool:
    stripped = label.rstrip()
    if re.search(r"[.?!][\"')\]]*$", stripped):
        return False
    if re.search(r"\([^)]*$", stripped):
        return True
    return _FUNCTION_WORD_END.search(stripped) is not None


def _assert_buttons_name_records(model: dict[str, Any]) -> None:
    bad: list[tuple[str, list[str], str]] = []
    for button in _buttons(model):
        label = button["label"]
        folded = label.casefold()
        hits = [marker for marker in CONTRACT_MARKERS if marker.casefold() in folded]
        if ADR_ID.search(label):
            hits.append("ADR id")
        if ENGINE_ID.search(label):
            hits.append("engine id")
        if _TAG_ONLY.search(label):
            hits.append("tag only")
        if _ends_mid_phrase(label):
            hits.append("mid-phrase")
        if label in FALLBACKS:
            hits.append("fallback")
        if hits:
            bad.append((button["pinId"], hits, label[:160]))
    assert bad == []


def test_canonical_page_rejects_contract_text(tmp_path: Path) -> None:
    model = _run_case(
        tmp_path,
        "canonical",
        golden.canonical_acts(),
        golden.SCOPE,
        USER,
        golden._surface(),
    )
    _assert_buttons_name_records(model)
    by_pin = {button["pinId"]: button["label"] for button in _buttons(model)}
    assert by_pin["demo.presentation-l2.finding.wages"] == WAGES_BUTTON


def test_entry_loop_t1_page_rejects_contract_text(tmp_path: Path) -> None:
    _assert_buttons_name_records(_run_recorded(tmp_path, "t1", "entry_loop_t1/workspace/acts.jsonl"))


def test_entry_loop_v70_page_rejects_contract_text(tmp_path: Path) -> None:
    _assert_buttons_name_records(_run_recorded(tmp_path, "v70", "entry_loop_v70/workspace/acts.jsonl"))


def test_complete_core_page_rejects_contract_text(tmp_path: Path) -> None:
    _assert_buttons_name_records(
        _run_recorded(tmp_path, "core", "entry_loop_v70/complete-core-return.jsonl")
    )


def _project_leaf(
    *,
    raw_id: str,
    fact_id: str,
    title: str,
    evidence_label: str | None,
    field_label: str = "Demo line",
    citation_id: str = "demo.citation.line-x",
) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "schema": "finding.v1",
        "id": raw_id,
        "fact_id": fact_id,
        "value": 7,
        "basis": "attested",
        "evidence_ids": ["demo.evidence.a"] if evidence_label else [],
    }
    evidence = {}
    if evidence_label is not None:
        evidence["demo.evidence.a"] = EvidenceLifecycle(
            evidence={
                "schema": "evidence.v1",
                "id": "demo.evidence.a",
                "kind": "demo.statement.x",
                "label": evidence_label,
                "content": {},
            },
            status="current",
        )
    state = FindingState(findings={raw_id: raw}, evidence=evidence)
    bundle = {
        "schema": "bundle.v1",
        "id": "demo.bundle.labels",
        "version": "v1",
        "fact_types": [{"id": fact_id.split("|", 1)[0], "title": title}],
    }
    field = {
        "schema": "form-field.v1",
        "id": "demo.field.line-x",
        "version": "v1",
        "form": {"authority": "IRS", "form_id": "1040", "tax_year": 2025, "jurisdiction": "US-federal"},
        "line": "x",
        "label": field_label,
        "description": "Synthetic field",
        "binds_symbol": "demo.symbol.line-x",
        "citation": {"id": citation_id, "version": "v1"},
        "dispositions": {"published_value": {"render": "{value}", "explain": "Saved explanation."}},
    }
    rule = {"id": "demo.rule.line-x", "schema": "rule-artifact.v1", "publishes": "demo.symbol.line-x"}
    finding = {
        "schema": "derived-finding.v1",
        "id": "demo.derived.x",
        "symbol": "demo.symbol.line-x",
        "value": "7",
        "version": "v1",
        "pins": [{"role": "input", "id": raw_id, "version": "v1"}],
    }
    row = {
        "artifact_id": "demo.rule.line-x",
        "disposition": "published",
        "finding_id": "demo.derived.x",
        "symbol": "demo.symbol.line-x",
        "pins": finding["pins"],
    }
    return build_presentation_model(
        run_id="demo.run.citation-labels",
        resolved_members=[field, rule, bundle],
        state=state,
        publications=[Publication(act={}, finding=finding)],
        dispositions=[row],
    )


def _run_case(tmp_path: Path, name: str, acts: list[dict[str, Any]], scope: dict[str, Any], user: str, surface: Any) -> dict[str, Any]:
    outcome = live_coordinate_run(
        WorkspaceCapability(tmp_path / name),
        repo_root=REPO,
        authoritative_acts=acts,
        workspace_revision=len(acts),
        run_scope=scope,
        scope_user=user,
        request={"schema": "run-request.v1"},
        run_id=f"demo.citation-labels.{name}",
        governance_pins=[],
        surface=surface,
        output_name="out.json",
    )
    assert outcome.refusal is None
    assert outcome.presentation_path is not None
    model = cast(dict[str, Any], json.loads(outcome.presentation_path.read_text(encoding="utf-8")))
    validate_presentation_model(model)
    return model


def _run_recorded(tmp_path: Path, name: str, relative: str) -> dict[str, Any]:
    path = REPO / "packages" / "sample_data" / relative
    acts = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    adoption = next(act["payload"] for act in acts if act["kind"] == "package-adoption")
    scope = adoption["scope"]
    surface = _resolve_adopted_core_surface(
        acts,
        run_scope=scope,
        workspace_revision=len(acts),
        repo_root=REPO,
        schemas=DerivationSchemas(),
    )
    return _run_case(tmp_path, name, acts, scope, acts[0]["actor"], surface)
