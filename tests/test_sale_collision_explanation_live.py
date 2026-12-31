"""Live integration and rendered-HTML checks for sale-collision-explanation."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation_projection import validate_presentation_model
from packages.tax.loader import SALE_COLLISION_CATEGORY_LABELS
from tests import evidence_loader
from tests.helpers import current_core_returns as ccr
from tests.helpers.current_core_upgrade import OTHER_ADJUSTMENT

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "phases" / "engine-breadth" / "milestones" / "sale-collision-explanation-evidence"
AUDIT_HARNESS = ROOT / "docs" / "phases" / "engine-breadth" / "milestones" / "sale-family-audit-evidence" / "audit_harness.py"
P = "tax.us.2025."

KIND_TO_FAMILY_PREFIX = {
    "covered": P + "f1099b.covered-",
    "w": P + "f1099b.covered-w-",
    "noncovered": P + "f1099b.noncovered-",
    "codeb": P + "f1099b.code-b-",
}


def _load_probe() -> tuple[Any, Any]:
    h = evidence_loader.load(AUDIT_HARNESS, "sce_t1_audit_harness")
    # The adopted core derives the proceeds and basis rows from the sale.
    h.SALE_KINDS["covered"]["kinds"] = ()
    probe = evidence_loader.load(EVIDENCE / "collision_probe.py", "sce_t1_collision_probe")
    return h, probe


def _no_other_adjustment(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``acts``, answering outright what each pair of kinds once needed its own answer for."""
    fact = P + "schedule-d-boundary.no-other-form8949-adjustments"
    out = [act for act in copy.deepcopy(acts) if "-in-class|" not in str((act["payload"].get("finding") or {}).get("fact_id"))]
    for act in out:
        finding = act["payload"].get("finding") or {}
        if str(finding.get("fact_id")).startswith(fact + "|"):
            finding.update(fact_id=finding["fact_id"].replace(fact, OTHER_ADJUSTMENT), value="no")
    return out


def _run_model(
    h: Any, core: Any, name: str, acts: list[dict[str, Any]], *, withhold: tuple[str, ...] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    surface = core.surface()
    finished = h._handover(
        h._finish(
            _no_other_adjustment(acts),
            package_path=core.package_path,
            package_version=core.version,
            release_path=core.release_path,
            release_version=core.release_version,
            note=name,
            withhold=withhold,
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
            run_id=f"demo.sce.t1.{core.version}.{name}",
            governance_pins=[],
            surface=surface,
            output_name="out.json",
        )
        assert outcome.refusal is None, (name, outcome.refusal)
        assert outcome.output_path is not None and outcome.presentation_path is not None
        model: dict[str, Any] = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
        validate_presentation_model(model)
        return json.loads(outcome.output_path.read_text(encoding="utf-8")), model


def _expected_pair_sentence(kind_a: str, term_a: str, kind_b: str, term_b: str) -> str:
    fam_a = KIND_TO_FAMILY_PREFIX[kind_a] + term_a
    fam_b = KIND_TO_FAMILY_PREFIX[kind_b] + term_b
    first, second = sorted((
        SALE_COLLISION_CATEGORY_LABELS[fam_a],
        SALE_COLLISION_CATEGORY_LABELS[fam_b],
    ))
    return (
        f"The same sale was entered as both {first} and {second}; "
        "keep this sale in only one category and remove the duplicate entry."
    )


def _validation_blocks(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        row for row in report["dispositions"]
        if row["disposition"] == "blocked" and row["artifact_id"].endswith(".member-validation.synthesized")
    ]


def _line7a(model: dict[str, Any]) -> dict[str, Any]:
    return next(s["resolved"] for s in model["sections"] if s["id"] == "line-7a")


def test_declared_sale_collisions_and_controls_run_live() -> None:
    h, probe = _load_probe()
    core = h.CURRENT
    for kind_a, term_a, kind_b, term_b, excl_id in probe.DECLARED_PAIRS:
        name = f"pair.{kind_a}_{term_a}.vs.{kind_b}_{term_b}"
        acts = probe.build_collision_pair(kind_a, term_a, kind_b, term_b, core, h, ccr)
        report, model = _run_model(h, core, name, acts)
        assert [row["missing"] for row in _validation_blocks(report)] == [
            ["IDENTITY_EXCLUSIVITY_COLLISION", f"identity_exclusivity:{excl_id}"]
        ], name
        line = _line7a(model)
        assert line["disposition"] == "blocked", name
        assert line["reasons"] == [
            {"sentence": _expected_pair_sentence(kind_a, term_a, kind_b, term_b)}
        ], name
        assert line.get("questionRefs", []) == [], name

    report, model = _run_model(h, core, "three_way", probe.build_three_way_collision(core, h, ccr))
    assert len(_validation_blocks(report)) == 2
    assert _expected_pair_sentence("w", "st", "noncovered", "st") in [
        reason["sentence"] for reason in _line7a(model)["reasons"]
    ]
    assert _line7a(model).get("questionRefs", []) == []

    collision = _expected_pair_sentence("w", "st", "covered", "st")
    age = P + "taxpayer-over-65"
    acts = probe.build_collision_pair("w", "st", "covered", "st", core, h, ccr, omit_over_65=True)
    _, model = _run_model(h, core, "missing_age", acts, withhold=(age,))
    groups = {g["id"]: g["answerTarget"]["factTypeId"] for g in model["questionGroups"]}
    assert P + "birth-date.taxpayer" in groups.values()
    assert any(
        collision in sentences and any("date of birth" in s for s in sentences)
        for section in model["sections"]
        for sentences in [[r["sentence"] for r in section["resolved"].get("reasons", [])]]
    )

    acts = probe.build_collision_pair("w", "st", "covered", "st", core, h, ccr, gain_for_w=True)
    _, model = _run_model(h, core, "wash_on_gain", acts)
    line = _line7a(model)
    sentences = [r["sentence"] for r in line["reasons"]]
    assert collision in sentences
    assert "What wash-sale loss was disallowed on this sale?" in sentences
    assert any("this sale has no loss" in s for s in sentences)
    assert any("more than this sale lost" in s for s in sentences)
    groups = {g["id"]: g["answerTarget"]["factTypeId"] for g in model["questionGroups"]}
    assert [groups[ref["groupId"]] for ref in line["questionRefs"]] == [
        P + "f1099b.covered-w-st-txn"
    ]

    acts = probe.build_collision_pair("w", "st", "covered", "st", core, h, ccr, distinct_identity=True)
    report, model = _run_model(h, core, "distinct", acts)
    assert _validation_blocks(report) == []
    assert _line7a(model)["disposition"] == "published_value"
    assert _line7a(model).get("questionRefs", []) == []
