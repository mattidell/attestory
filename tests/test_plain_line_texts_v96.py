"""Live core v1 check that mortgage borrowing notes draw in plain English on the saved page.

Restored for Stage 2A-3 on core v1: runs a mortgage-itemizer return through
``live_coordinate_run``, presentation projection, and ``_render_page``, and
verifies that the saved page model's ``mortgageBorrowingExplanation`` carries
the pinned plain-English calculation-chain notes and no retired jargon text.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1, test_collect_closure as cc
from tests.helpers import current_core_returns as ccr
from tests.test_form_1099_k_income import _handover
from tests.test_refund_or_amount_owed_track1 import _finish

pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/plain-line-texts-evidence"
P = "tax.us.2025."

# Pinned plain-English mortgage calculation-chain notes (non-tautological).
EXPECTED_MORTGAGE_NOTES: tuple[str, ...] = (
    "Counts the interest in box 1 in full when all of it qualifies or the recorded loan's own checks pass, and $0 when none of it qualifies. Otherwise the line waits. Several statements with no recorded loan also wait, because the debt limit covers them together.",
    "For each recorded borrowing and tax year, the principal must fit the applicable limit and each form must be connected to that borrowing. When two forms are used, both need current confirmation that they report different payments, tied to the forms and the answers that include them and identify the borrowing. A borrowing with one form does not need a two-form comparison.",
    "This check gives 1 when the interest on this linked Form 1098 qualifies and the outstanding principal in box 2 fits within the annual limit used for the borrowing; otherwise it gives 0.",
    "For each recorded borrowing and tax year, every linked Form 1098 must be connected to that borrowing and the shared answers about the loan must be complete. Each linked form is checked on its own; if a form-level answer disagrees with the shared answer, the line is blocked.",
    "The annual principal limit used for this borrowing and tax year is the current limit recorded for that borrowing.",
    "Each Form 1098 is counted only when it is linked to this borrowing by the recorded connection, not by matching names or amounts.",
)


def _not_plain() -> list[str]:
    rows = cast(list[dict[str, Any]], json.loads((EVIDENCE / "repair-drawn-texts.json").read_text())["texts"])
    return [row["text"] for row in rows if not row["plain"] and not row.get("parked")]


def _drawn_texts(model: dict[str, Any]) -> tuple[list[str], list[str]]:
    drawn: list[str] = []
    for section in model["sections"]:
        resolved = section["resolved"]
        disposition = resolved.get("disposition")
        instruction_key = "published_value" if disposition == "published_categorical" else disposition
        reasons = resolved.get("reasons") or []
        if disposition == "blocked" and reasons:
            continue
        instruction = (section["field"].get("dispositions") or {}).get(instruction_key) or {}
        explain = instruction.get("explain")
        if isinstance(explain, str) and explain:
            drawn.append(explain)
    for attachment in model.get("attachments") or []:
        title = attachment.get("title")
        if isinstance(title, str) and title:
            drawn.append(title.split(":", 1)[0].strip())
    mortgage_notes: list[str] = []
    chain = (model.get("mortgageBorrowingExplanation") or {}).get("calculationChain") or {}
    for member in chain.get("resolvedContent") or []:
        note = member.get("notes")
        if isinstance(note, str) and note:
            mortgage_notes.append(note)
            drawn.append(note)
    return drawn, mortgage_notes


def _v1_package_index() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    pkg = core_v1.package()
    idx: dict[tuple[str, str], dict[str, Any]] = {}
    for path in core_v1.CONTENT.glob("*.json"):
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(body, dict) and "id" in body and "version" in body:
            idx[(body["id"], body["version"])] = body
    members = [idx[(m["id"], m["version"])] for m in pkg["members"]]
    families = {m["id"]: m for m in members if str(m.get("schema", "")).startswith("source-family")}
    mappings = {
        m["family"]["id"]: m
        for m in members
        if str(m.get("schema", "")).startswith("source-closure-mapping") and isinstance(m.get("family"), dict)
    }
    fact_types: dict[str, Any] = {}
    bundles: dict[str, Any] = {}
    for m in pkg["members"]:
        if m["role"] == "fact-type-bundle":
            bundle = idx[(m["id"], m["version"])]
            for ft in bundle["fact_types"]:
                fact_types[ft["id"]] = ft
                bundles[ft["id"]] = bundle
    return families, mappings, fact_types, bundles


@contextlib.contextmanager
def _with_v1_package_index() -> Iterator[None]:
    """Supply core v1's package index to test_collect_closure without editing hubs-2."""
    saved = cc._package_index
    cc._package_index = _v1_package_index  # type: ignore[assignment]
    try:
        yield
    finally:
        cc._package_index = saved


def test_saved_page_draws_plain_mortgage_notes_on_core_v1(tmp_path: Path) -> None:
    with _with_v1_package_index():
        acts = ccr.add_mortgage_itemizer(ccr.base_return(), 18000.0)
    finished = _handover(
        _finish(
            acts,
            package_path=core_v1.PACKAGE,
            package_version=core_v1.PACKAGE_VERSION,
            release_path=core_v1.RELEASE,
            release_version=core_v1.RELEASE_VERSION,
            note="demo.plt.v1.mortgage-detail",
        ),
        surface=core_v1.SURFACE,
        reconfirm=True,
    )
    cap = WorkspaceCapability(tmp_path / "L")
    outcome = live_coordinate_run(
        cap,
        repo_root=REPO,
        authoritative_acts=finished,
        workspace_revision=len(finished),
        run_scope={"jurisdiction": "us", "year": "2025"},
        scope_user=ccr.USER,
        request={"schema": "run-request.v1"},
        run_id="demo.plt.v1.mortgage-detail",
        governance_pins=[],
        surface=core_v1.SURFACE,
        output_name="out.json",
    )
    assert outcome.refusal is None, outcome.refusal
    assert outcome.output_path is not None and outcome.presentation_path is not None
    report = cast(dict[str, Any], json.loads(outcome.output_path.read_text(encoding="utf-8")))
    assert report["stop_reason"] == "saturated"
    projected = cast(dict[str, Any], json.loads(outcome.presentation_path.read_text(encoding="utf-8")))
    page = tmp_path / "demo.plt.v1.mortgage.page.html"
    page.write_bytes(_render_page(REPO, cap, outcome.presentation_path))
    text = page.read_text(encoding="utf-8")
    marker = "const MODEL = Object.freeze("
    saved, _ = json.JSONDecoder().raw_decode(text, text.index(marker) + len(marker))
    assert saved == projected

    line12e = next(s for s in saved["sections"] if s["field"]["id"] == P + "form1040.line-12e")
    assert line12e["resolved"]["disposition"] == "published_value"
    assert line12e["resolved"]["value"] == 18000

    drawn, mortgage_notes = _drawn_texts(saved)
    assert mortgage_notes, "expected mortgageBorrowingExplanation calculation-chain notes on saved page"
    for expected in EXPECTED_MORTGAGE_NOTES:
        assert expected in mortgage_notes, expected
    leftover = [sentence for sentence in _not_plain() if sentence in drawn]
    assert leftover == [], leftover
