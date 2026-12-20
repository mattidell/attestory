"""Live integration and rendered-HTML checks for ADR 0088.

Core v106 wrote the plain sale-block reasons; later cores reworded them, and
since core v110 a sale is one object, so the correction question asks for the
sale itself rather than its adjustment row. Every case runs on the current core
(v1) through the sale audit harness, reads the explanation the core declares
for its block, and checks which blocks link a correction question.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation_projection import validate_presentation_model
from tests import core_v1, evidence_loader
from tests.helpers import current_core_returns as ccr

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "phases" / "engine-breadth" / "milestones" / "sale-block-explanations-evidence"
AUDIT_HARNESS = ROOT / "docs" / "phases" / "engine-breadth" / "milestones" / "sale-family-audit-evidence" / "audit_harness.py"
P = "tax.us.2025."
# Block codes whose correction is a wash-sale amount the filer can fix: the blocked line links
# the one question that asks for the sale again. Core v106 linked the first two; the box 1g
# codes link their question on the current core too.
QUESTION_CODES = {"CODE_W_ON_GAIN", "ADJUSTMENT_EXCEEDS_LOSS", "BOX_1G_FLAG_WITHOUT_AMOUNT", "BOX_1G_AMOUNT_WITHOUT_FLAG"}


def _explanations() -> dict[tuple[str, str], str]:
    """The declared explanation for each (family, block code) the current core pins."""
    found: dict[tuple[str, str], str] = {}
    for member in core_v1.package()["members"]:
        if member.get("role") != "family-block-explanation":
            continue
        slug = member["id"].removeprefix(P)
        name = f"{slug}.json" if member["version"] == "v1" else f"{slug}.{member['version']}.json"
        body = core_v1.load_content(name)
        found[(body["family_id"], body["block_code"])] = body["explanation"]
    return found


def _load_probe() -> tuple[Any, Any]:
    h = evidence_loader.load(AUDIT_HARNESS, "sbe_t1_audit_harness")
    probe = evidence_loader.load(EVIDENCE / "inventory_probe.py", "sbe_t1_inventory_probe")
    return h, probe


# One case per (kind, term, variant), so xdist spreads the live runs. An
# import-time load names its owner: no test hook has run for this module yet.
_CASES = evidence_loader.load(EVIDENCE / "inventory_probe.py", "sbe_t1_inventory_probe", owner=__name__).CASES
SALE_CASES = [(kind, term, variant) for kind, term, variants in _CASES for variant in variants]


def _run_case(h: Any, name: str, acts: list[dict[str, Any]]) -> dict[str, Any]:
    core = h.CURRENT
    surface = core.surface()
    finished = h._handover(
        h._finish(
            copy.deepcopy(acts),
            package_path=core.package_path,
            package_version=core.version,
            release_path=core.release_path,
            release_version=core.release_version,
            note=name,
        ),
        surface=surface,
        reconfirm=True,
    )
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": h.YEAR},
            scope_user=ccr.USER,
            request={"schema": "run-request.v1"},
            run_id=f"demo.sbe.t1.{core.version}.{name}",
            governance_pins=[],
            surface=surface,
            output_name="out.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.presentation_path is not None
        model: dict[str, Any] = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
        validate_presentation_model(model)
        return model


@pytest.mark.parametrize(("kind", "term", "variant"), SALE_CASES, ids=[".".join(case) for case in SALE_CASES])
def test_synthetic_case_plain_reasons_and_question_links(kind: str, term: str, variant: str) -> None:
    h, probe = _load_probe()
    explanations = _explanations()
    fam_prefix = {
        "w": P + "f1099b.covered-w-",
        "noncovered": P + "f1099b.noncovered-",
        "no1099b": P + "f8949.no1099b-",
        "codeb": P + "f1099b.code-b-",
    }

    fam_id = fam_prefix[kind] + term
    cname = f"{kind}.{term}.{variant}"
    m106 = _run_case(h, cname, probe.build_sale_case(kind, term, variant, h.CURRENT, h, ccr))

    blocked = [s for s in m106["sections"] if s["resolved"]["disposition"] == "blocked"]
    qgroups = m106.get("questionGroups", [])
    if variant == "valid_loss":
        assert blocked == [], cname
        assert qgroups == [], cname
        return

    assert len(blocked) > 0, cname
    sample = blocked[0]["resolved"]
    sentences = [r.get("sentence") for r in sample.get("reasons", [])]
    assert explanations[(fam_id, variant)] in sentences, (cname, sentences)
    if variant in QUESTION_CODES:
        assert len(qgroups) == 1, (cname, qgroups)
        [group] = qgroups
        assert group["answerTarget"]["factTypeId"] == fam_id + "-txn", (cname, group["answerTarget"])
        assert [ref["groupId"] for ref in sample.get("questionRefs", [])] == [group["id"]], (cname, sample)
        assert group["question"] in sentences, (cname, sentences)
        assert all(s["resolved"].get("questionRefs") for s in blocked), cname
    else:
        assert qgroups == [], (cname, qgroups)
        assert sample.get("questionRefs", []) == [], (cname, sample)


def test_two_sale_disambiguation_targets_only_violating_sale() -> None:
    h, probe = _load_probe()
    model = _run_case(h, "two_sale", probe.build_two_sale_case(h.CURRENT, h, ccr))
    qgroups = model.get("questionGroups", [])
    assert len(qgroups) == 1
    dumped = json.dumps(qgroups)
    assert "demo.sbe.two.bad.transaction" in dumped
    assert "demo.sbe.two.good" not in dumped
