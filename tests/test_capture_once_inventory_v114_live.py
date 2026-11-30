"""Residual box 4 controls on the published successor and the pinned predecessor."""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.evidence_loader import load
from tools import recorded_replay as rr

# The controls run the full coordinator and compare saved presentations.
pytestmark = pytest.mark.live

MILESTONES = Path(__file__).resolve().parents[1] / "docs/phases/engine-breadth/milestones"
EVIDENCE = MILESTONES / "capture-once-inventory-evidence"


def test_published_successor_matches_pinned_line25b_provenance_and_lifecycle_controls() -> None:
    probe = load(EVIDENCE / "probe.py", "capture_once_probe")
    controls = probe.run_controls(rr.resolve_core("v114"))
    assert controls["retraction_currency"] == {
        symbol: ["current", "displaced"] for symbol in (probe.PROOF, probe.EFFECTIVE, probe.LINE)
    }
    assert controls == json.loads((EVIDENCE / "replay-controls.json").read_bytes())


def test_statement_box4_and_residual_box4_stay_separate() -> None:
    capture = load(EVIDENCE / "probe.py", "capture_once_probe")
    box4 = MILESTONES / "f1099b-box4-only-evidence"
    history = load(box4 / "probe.py", "capture_once_statement_probe")
    grid = load(box4 / "track0.py", "capture_once_statement_grid")
    old_core = history.h.Core("v85", "v83", "v83")
    wage = grid.wage(history, old_core, kinds={"covered"}, box4_sales=False)
    statement = grid.set_stmt(history, old_core, wage, grid.SALE, 200)
    cores = (rr.resolve_core("v113"), rr.resolve_core("v114"))

    def run(name: str, acts: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
        before, after = capture.paired(f"synthetic/box4/{name}", acts, cores)
        assert before["outcome"] == after["outcome"] == "success"
        return capture.page(before)[capture.TARGET], capture.page(after)[capture.TARGET]

    # A current statement amount does not answer whether the residual bucket has withholding.
    before, after = run("statement-only", statement)
    assert before == after
    assert after["disposition"] == "blocked"
    presence_question, _, _ = grid.question_texts(old_core)
    assert any(reason["sentence"] == presence_question for reason in after["reasons"])

    # When both amounts are present, each contributes once.
    with_total = grid.with_present(history, old_core, statement, None, 125)
    before, after = run("statement-and-residual", with_total)
    assert before["disposition"] == "blocked"
    assert (after["disposition"], after["value"]) == ("published_value", 325)

    # The residual total cannot stand in for a required statement amount.
    reported = history.say_statement(
        wage, cores[1], capture.PREFIX + "f1099b.statement-box4-withholding-reported", grid.SALE, "yes",
    )
    missing_statement_amount = grid.with_present(history, old_core, reported, None, 125)
    _, after = run("residual-without-statement-amount", missing_statement_amount)
    assert after["disposition"] == "blocked"
    statement_question = json.loads((rr.CONTENT / "input-question.f1099b-box4.v2.json").read_bytes())["question"]
    assert any(reason["sentence"] == statement_question for reason in after["reasons"])
