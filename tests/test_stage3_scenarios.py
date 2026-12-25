"""The Stage 3 walkthrough workspaces are current, and each opens with its assumptions visible.

The live witness for a committed act log read as a workspace with both postures
on, through the coordinator to the rendered page. Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

from functools import cache
import json
from pathlib import Path
import shutil
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.kernel.act_log import ActLog
from packages.tax.loader import tax_registry
from tests import core_v1
from tools import generate_stage3_scenarios as stage3
from tools import reference_outputs as ro

pytestmark = pytest.mark.live

P = "tax.us.2025."
LINE = P + "form1040.line-"


@cache
def _logs() -> dict[Path, bytes]:
    return stage3.rendered()


def _open(name: str, root: Path) -> tuple[dict[str, Any], bytes]:
    """Read the committed log, run it, and render the product page."""
    workspace = root / "workspace"
    shutil.copytree(core_v1.ROOT / stage3.OUT / name / "workspace", workspace)
    contents = ActLog(workspace, tax_registry()).read()
    capability = WorkspaceCapability(root / "L")
    outcome = live_coordinate_run(
        capability, repo_root=core_v1.ROOT, authoritative_acts=contents.acts,
        workspace_revision=contents.revision, run_scope=ro.RUN_SCOPE, scope_user=ro.SCOPE_USER,
        request={"schema": "run-request.v1"}, run_id=f"demo.stage3.{name}", governance_pins=[],
        surface=core_v1.SURFACE, output_name="out.json",
    )
    assert outcome.refusal is None and outcome.presentation_path is not None
    model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
    return model, _render_page(core_v1.ROOT, capability, outcome.presentation_path)


def _lines(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["field"]["id"].removeprefix(LINE): s["resolved"] for s in model["sections"]
            if s["field"]["id"].startswith(LINE)}


def _node(model: dict[str, Any], symbol: str) -> dict[str, Any]:
    [node] = [n for n in model["assumptionTree"]["nodes"].values() if n["symbol"].partition("|")[0] == P + symbol]
    found: dict[str, Any] = node
    return found


def test_the_committed_workspaces_are_current() -> None:
    stale = [str(path) for path, body in _logs().items() if (core_v1.ROOT / path).read_bytes() != body]
    assert not stale, "run python3 tools/generate_stage3_scenarios.py"


@pytest.mark.parametrize(("name", "line", "value", "assumed"), [
    ("wages-interest-student-loan", "34", "887", "schedule1-adjustments-scope.no-line16-se-retirement-effective"),
    ("sales-mortgage", "37", "47", "f1098.effective-owes-the-loan"),
    ("exception-itemized", "34", "1145", "schedule1-adjustments-scope.no-line16-se-retirement-effective"),
])
def test_a_scenario_reaches_its_bottom_line_on_visible_assumptions(
    name: str, line: str, value: str, assumed: str, tmp_path: Path,
) -> None:
    model, page = _open(name, tmp_path)
    assert str(_lines(model)[line]["value"]) == value
    assert _node(model, assumed)["level"] == "standing_default"
    assert not [n["symbol"] for n in model["assumptionTree"]["nodes"].values() if n.get("conflict")]
    assert (P + assumed).encode() in page


def test_an_answer_replaces_the_assumed_standard_deduction(tmp_path: Path) -> None:
    model, _ = _open("exception-itemized", tmp_path)
    assert str(_lines(model)["12e"]["value"]) == "17900"
    assert not [n for n in model["assumptionTree"]["nodes"].values() if n["symbol"] == P + "deductions.itemized"]


def test_a_cosigner_withholds_the_mortgage_and_the_lines_after_it(tmp_path: Path) -> None:
    model, _ = _open("exception-cosigned-mortgage", tmp_path)
    lines = _lines(model)
    assert lines["11a"]["disposition"] == "published_value"
    assert {lines[line]["disposition"] for line in ("12e", "15", "24", "37")} == {"blocked"}
    node = _node(model, "f1098.effective-no-one-else-owes-it")
    assert (node["level"], node["value"]) == ("granular", "no")
    assert [item["source"] for item in node["said"]] == [P + "f1098.no-one-else-owes-it"]
    assert _node(model, "f1098.effective-owes-the-loan")["level"] == "standing_default"


def test_the_corpus_holds_every_posture_list() -> None:
    """Built from the same returns; the reference records hold what each one publishes."""
    assert {key for key in ro.load_inputs() if key.startswith("demo/posture/")} == set(stage3.posture_demos())
