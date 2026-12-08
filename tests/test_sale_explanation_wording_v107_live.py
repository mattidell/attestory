"""Current-core live checks for sale explanations."""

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
WORDING = MILESTONES / "sale-explanation-wording-evidence" / "wording.json"
AUDIT_HARNESS = MILESTONES / "sale-family-audit-evidence" / "audit_harness.py"
PAGE = ROOT / "packages" / "presentation" / "pages" / "citation-walk.v1.html"
DOM_CHECKER = MILESTONES / "page-plain-words-evidence" / "check_page_dom.mjs"
P = "tax.us.2025."
AMOUNT_CODES = {"CODE_W_ON_GAIN", "ADJUSTMENT_EXCEEDS_LOSS", "BOX_1G_FLAG_WITHOUT_AMOUNT"}
FLAG_CODE = "BOX_1G_AMOUNT_WITHOUT_FLAG"
FAMILY_PREFIX = {
    "w": P + "f1099b.covered-w-",
    "noncovered": P + "f1099b.noncovered-",
    "no1099b": P + "f8949.no1099b-",
    "codeb": P + "f1099b.code-b-",
}
QUESTION_STEM = {"w": "f1099b-covered-w", "noncovered": "f1099b-noncovered", "no1099b": "f8949-no1099b",
                 "codeb": "f1099b-code-b"}


def _wording() -> list[dict[str, Any]]:
    return list(json.loads(WORDING.read_text(encoding="utf-8"))["replacements"])


def _load() -> tuple[Any, Any]:
    h = evidence_loader.load(AUDIT_HARNESS, "sew_t1_audit_harness")
    probe = evidence_loader.load(INVENTORY, "sew_t1_inventory_probe")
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
            run_id=f"demo.sew.t1.{name}", governance_pins=[], surface=surface, output_name="out.json",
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


def test_current_sale_cases_show_the_declared_reasons_and_questions() -> None:
    h, probe = _load()
    core = h.CURRENT
    rows = _wording()
    explanation = {(r["family_id"], r["block_code"]): r["new"] for r in rows if r["property"] == "explanation"}
    code_b_wording = MILESTONES / "code-b-basis-sentence-evidence" / "wording.json"
    explanation.update({
        (r["family_id"], r["block_code"]): r["new"]
        for r in json.loads(code_b_wording.read_text(encoding="utf-8"))["replacements"]
    })
    checked = 0
    for kind, term, variants in probe.CASES:
        family = FAMILY_PREFIX[kind] + term
        for variant in variants:
            name = f"{kind}.{term}.{variant}"
            model = _run(h, core, name, probe.build_sale_case(kind, term, variant, core, h, ccr))
            line7a = next(s["resolved"] for s in model["sections"] if s["id"] == "line-7a")
            if variant == "valid_loss":
                assert line7a["disposition"] == "published_value", name
                assert line7a["value"] == -500, name
                continue
            assert line7a["disposition"] == "blocked", name
            sentences = [r["sentence"] for r in line7a["reasons"]]
            assert explanation[(family, variant)] in sentences, (name, sentences)
            groups = {g["id"]: g for g in model.get("questionGroups", [])}
            linked = [groups[r["groupId"]] for r in line7a.get("questionRefs", [])]
            if variant in AMOUNT_CODES or variant == FLAG_CODE:
                suffix = "box-1g-flag" if variant == FLAG_CODE else "sale-amount"
                asked = core_v1.load_content(f"input-question.{QUESTION_STEM[kind]}-{term}-{suffix}.json")
                assert [(g["question"], g["answerTarget"]["factTypeId"]) for g in linked] == [
                    (asked["question"], asked["fact_type"]["id"])
                ], (name, linked)
            else:
                assert linked == [], (name, linked)
            checked += 1
    assert checked == 30


def test_live_wash_sale_block_renders_the_new_words_and_its_question() -> None:
    h, probe = _load()
    core = h.CURRENT
    model = _run(h, core, "render.code_w", probe.build_sale_case("w", "st", "CODE_W_ON_GAIN", core, h, ccr))
    rows = _wording()
    plain = next(r["new"] for r in rows if r.get("family_id") == P + "f1099b.covered-w-st"
                 and r.get("block_code") == "CODE_W_ON_GAIN")
    asked = core_v1.load_content("input-question.f1099b-covered-w-st-sale-amount.json")["question"]
    env = os.environ.copy()
    env["PPW_CHECK_DETAIL"] = "1"
    proc = subprocess.run(
        ["node", str(DOM_CHECKER), str(PAGE)],
        input=json.dumps({"key": "code_w", "model": model}) + "\n",
        text=True, capture_output=True, timeout=30, check=True, env=env,
    )
    report = json.loads(proc.stdout)["code_w"]
    assert report["section_errors"] == 0, report
    assert report["total_first_read_leaks"] == 0, report
    text = report["first_read_text"]
    assert plain in text
    assert asked in text
    assert "See the question and affected lines above" in text
