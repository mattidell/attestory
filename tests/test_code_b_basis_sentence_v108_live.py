"""Current-core live checks for code B basis sentences."""

from __future__ import annotations

import copy
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.presentation_projection import validate_presentation_model
from tests import core_v1, evidence_loader
from tests.helpers import current_core_returns as ccr
from tools.package_successor import load_corpus

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages" / "content" / "tax" / "2025"
MILESTONES = ROOT / "docs" / "phases" / "engine-breadth" / "milestones"
INVENTORY = MILESTONES / "sale-block-explanations-evidence" / "inventory_probe.py"
WORDING = MILESTONES / "code-b-basis-sentence-evidence" / "wording.json"
AUDIT_HARNESS = MILESTONES / "sale-family-audit-evidence" / "audit_harness.py"
PAGE = ROOT / "packages" / "presentation" / "pages" / "citation-walk.v1.html"
DOM_CHECKER = MILESTONES / "page-plain-words-evidence" / "check_page_dom.mjs"
P = "tax.us.2025."
WASH = {"CODE_W_ON_GAIN", "ADJUSTMENT_EXCEEDS_LOSS"}


def _wording() -> dict[tuple[str, str], dict[str, Any]]:
    rows = json.loads(WORDING.read_text(encoding="utf-8"))["replacements"]
    return {(r["family_id"], r["block_code"]): r for r in rows}


def _load() -> tuple[Any, Any]:
    h = evidence_loader.load(AUDIT_HARNESS, "cbbs_t1_audit_harness")
    probe = evidence_loader.load(INVENTORY, "cbbs_t1_inventory_probe")
    return h, probe


def _run(h: Any, core: Any, name: str, acts: list[dict[str, Any]]) -> dict[str, Any]:
    surface = core.surface()
    finished = h._handover(
        h._finish(copy.deepcopy(acts), package_path=core.package_path, package_version=core.version,
                  release_path=core.release_path, release_version=core.release_version, note=name),
        surface=surface, reconfirm=True,
    )
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"), repo_root=ROOT, authoritative_acts=finished,
            workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": h.YEAR},
            scope_user=ccr.USER, request={"schema": "run-request.v1"},
            run_id=f"demo.cbbs.t1.{name}", governance_pins=[], surface=surface, output_name="out.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.presentation_path is not None
        model: dict[str, Any] = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
        validate_presentation_model(model)
        return model


def test_current_core_validates() -> None:
    corpus, _ = load_corpus(CONTENT)
    result = validate_package(core_v1.package(), corpus, DerivationSchemas())
    assert result.ok, result.issues


def test_code_b_wash_sale_blocks_explain_corrected_basis() -> None:
    h, probe = _load()
    core = h.CURRENT
    for (family, variant), row in _wording().items():
        assert variant in WASH
        term = family.rsplit("-", 1)[-1]
        acts = probe.build_sale_case("codeb", term, variant, core, h, ccr)
        model = _run(h, core, f"{term}.{variant}", acts)
        line = next(s["resolved"] for s in model["sections"] if s["id"] == "line-7a")
        assert line["disposition"] == "blocked"
        sentences = [r["sentence"] for r in line["reasons"]]
        assert row["new"] in sentences, (term, variant, sentences)
        assert row["old"] not in sentences
        groups = {g["id"]: g for g in model.get("questionGroups", [])}
        refs = line["questionRefs"]
        assert len(refs) == 1
        assert groups[refs[0]["groupId"]]["answerTarget"]["factTypeId"] == (
            f"{P}f1099b.code-b-{term}-txn"
        )


def test_live_code_b_wash_sale_block_renders_the_correct_basis_sentence() -> None:
    h, probe = _load()
    core = h.CURRENT
    model = _run(h, core, "render.code_b", probe.build_sale_case("codeb", "st", "CODE_W_ON_GAIN", core, h, ccr))
    row = _wording()[(f"{P}f1099b.code-b-st", "CODE_W_ON_GAIN")]
    env = os.environ.copy()
    env["PPW_CHECK_DETAIL"] = "1"
    proc = subprocess.run(
        ["node", str(DOM_CHECKER), str(PAGE)],
        input=json.dumps({"key": "code_b", "model": model}) + "\n",
        text=True, capture_output=True, timeout=30, check=True, env=env,
    )
    report = json.loads(proc.stdout)["code_b"]
    assert report["section_errors"] == 0, report
    assert report["total_first_read_leaks"] == 0, report
    text = report["first_read_text"]
    assert row["new"] in text
    assert row["old"] not in text
    assert "See the question and affected lines above" in text
