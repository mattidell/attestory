"""Exercise Schedule 8812 addbacks on the saved surface and durable entry path."""

from __future__ import annotations

import hashlib
import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.production_resolver import PublicationSurface, resolve_adopted_surface
from packages.kernel.act_log import ActLog
from packages.tax.sale_only_adoption import adopt_sale_only_core
from tests.evidence_loader import load
from tools import recorded_replay as rr
from tools.sale_amounts_migration import members, migrate_recorded_acts, registry

# These tests save real coordinator runs, including repeated runs of one durable history.
pytestmark = pytest.mark.live

EVIDENCE = rr.REPO / "docs/phases/engine-breadth/milestones/sch8812-line2b-evidence"
CORE = rr.resolve_core("v116")
ALL_COMPONENTS = {"2a", "2b", "2c", "2d"}


def _probe() -> Any:
    return load(EVIDENCE / "probe.py", "sch8812_line2b_live")


@cache
def _controls() -> dict[str, Any]:
    probe = _probe()
    return {**probe.cases(), **probe.schedule1_controls()}


def _assert_lines(saved: dict[str, Any], components: set[str], *, magi: bool) -> None:
    assert saved["outcome"] == "success", saved.get("error")
    lines = _probe().ruled_lines(saved)
    assert {line: value for line, value in lines.items() if line != "3"} == dict.fromkeys(components, "0")
    assert ("3" in lines) is magi
    if magi:
        findings = {finding["symbol"]: finding["value"] for finding in saved["findings"].values()}
        assert lines["3"] == findings[_probe().P + "ctc.sch8812.line-1"]


def _by_symbol(saved: dict[str, Any]) -> dict[str, Any]:
    return {finding["symbol"]: finding for finding in saved["findings"].values()}


def _input_pins(finding: dict[str, Any]) -> set[str]:
    return {pin["id"] for pin in finding["pins"] if pin["role"] == "input"}


def _assert_subtotal_and_magi_pins(saved: dict[str, Any]) -> None:
    probe = _probe()
    findings = _by_symbol(saved)
    line2d = findings[probe.LINES["2d"]]
    assert _input_pins(line2d) == {findings[probe.LINES[line]]["id"] for line in ("2a", "2b", "2c")}
    assert _input_pins(findings[probe.LINES["3"]]) == {
        findings[probe.P + "ctc.sch8812.line-1"]["id"], line2d["id"],
    }


@pytest.mark.parametrize(
    "control",
    [
        "odc/schedule1/housing-deduction-only/legacy",
        "odc/schedule1/housing-deduction-only/explicit",
        "ctc/schedule1/earned-income-exclusion-only/explicit",
        "ctc/schedule1/both-amounts/explicit",
        "all/neither-answered",
        "odc/explicit-present-wins",
        "ctc/explicit-absent-wins",
        "ctc/ssa-files-eic-denies",
        "odc/eic-proves",
        "ctc/ssa-legacy-ambiguous",
        "odc/a15-alone",
        "ctc/a15-and-eic",
        "odc/territory-explicit-wins",
        "ctc/eic.no-unsupported-situations/corrected-stops",
        "odc/ss-benefits-scope.no-form-2555/retracted",
        "odc/ss-benefits-scope.no-puerto-rico-or-samoa-income/corrected-proves",
    ],
)
def test_saved_component_and_magi_findings(control: str) -> None:
    acts, components = _controls()[f"synthetic/sch8812/{control}"]
    run_id = "demo.sch8812.live." + control.replace("/", ".")
    saved = rr.saved_output(CORE, migrate_recorded_acts(acts), run_id, capture_publications=True)
    # The single-filer template clears the whole-form answers the SSA worksheet needs for AGI.
    expected_magi = set(components) == ALL_COMPONENTS and control != "all/neither-answered"
    _assert_lines(saved, set(components), magi=expected_magi)


def _run_log(log: ActLog, location: Path, version: str) -> dict[str, Any]:
    harness = rr._get_harness()
    journal = log.read()
    scope = {"jurisdiction": "us", "year": harness.YEAR}
    surface = resolve_adopted_surface(
        journal.acts, run_scope=scope, scope_user=harness.ccr.USER, workspace_revision=journal.revision,
        release_dir=rr.RELEASES, member_dir=rr.CONTENT,
    )
    assert isinstance(surface, PublicationSurface)
    assert surface.package_registry_path == rr.resolve_core(version).surface().package_registry_path
    result = live_coordinate_run(
        WorkspaceCapability(location), repo_root=rr.REPO, authoritative_acts=journal.acts,
        workspace_revision=journal.revision, run_scope=scope, scope_user=harness.ccr.USER,
        request={"schema": "run-request.v1"}, run_id=f"demo.sch8812.saved.{journal.revision}",
        governance_pins=[], surface=surface, output_name="out.json",
    )
    assert result.refusal is None
    assert result.presentation_path is not None
    return {
        "outcome": "success",
        "model": json.loads(result.presentation_path.read_bytes()),
        "findings": {entry.finding["id"]: entry.finding for entry in result.publications or ()},
    }


def _assert_line19_route(saved: dict[str, Any], fact: str, question: str, status: str) -> dict[str, Any]:
    harness = rr._get_harness()
    identity_keys = [{"name": "tax-year", "value": harness.YEAR}]
    group_identity = {"factTypeId": fact, "factTypeVersion": "v1", "identityKeys": identity_keys}
    canonical = json.dumps(group_identity, sort_keys=True, separators=(",", ":"))
    group_id = "question-" + hashlib.sha256(canonical.encode()).hexdigest()
    fact_id = harness.fact_id_for(fact, (("tax-year", harness.YEAR),))
    group, = [group for group in saved["model"]["questionGroups"] if group["id"] == group_id]
    assert group["answerTarget"] == {**group_identity, "factId": fact_id}
    assert group["question"] == question
    line19 = next(section["resolved"] for section in saved["model"]["sections"] if section["id"] == "line-19")
    ref, = [ref for ref in line19["questionRefs"] if ref["groupId"] == group_id]
    index, = [index for index, reason in enumerate(line19["reasons"]) if reason["sentence"] == question]
    assert ref == {"groupId": group_id, "reasonIndices": [index],
                   "scopes": [{"kind": "fact", "id": fact_id, "status": status}]}
    answer_target: dict[str, Any] = group["answerTarget"]
    return answer_target


def _adopt_v116(log: ActLog) -> None:
    harness = rr._get_harness()
    journal = log.read()
    predecessor = next(act for act in reversed(journal.acts) if act["kind"] == "package-adoption")
    adoption, = harness._finish(
        [], package_path=CORE.package_path, package_version=CORE.version,
        release_path=CORE.release_path, release_version=CORE.release_version, note="demo.sch8812.adopt-v116",
    )
    adoption["payload"].update(revision=predecessor["payload"]["revision"] + 1, supersedes=predecessor["act_id"])
    assert adopt_sale_only_core(
        log, adoption, predecessor=members("v115"), successor=members(CORE.version),
        expected_revision=journal.revision, act_prefix="demo.sch8812.v116-migration",
    ) == journal.revision + 2
    adopted = log.read().acts
    assert adopted[:journal.revision] == journal.acts
    assert [act["kind"] for act in adopted[journal.revision:]] == ["bundle-adoption", "package-adoption"]
    assert adopted[-2]["payload"]["bundle"] == _probe().amount_bundle()


@pytest.mark.parametrize("target", ["amount", "territory"])
def test_joint_answers_record_correct_and_retract_in_one_saved_history(tmp_path: Path, target: str) -> None:
    probe = _probe()
    harness = rr._get_harness()
    pattern = probe.prior()
    answers: dict[str, str | None]
    if target == "amount":
        fact, question = probe.AMOUNTS, probe.QUESTION_2B
        answers = {probe.TERRITORY: "yes", probe.SSA: "no", probe.EIC: "yes"}
        held = {"2a", "2c"}
    else:
        fact, question = probe.TERRITORY, probe.QUESTION_TERRITORY
        answers = {probe.TERRITORY: None, probe.SSA_TERRITORY: None, probe.SSA: None, probe.EIC: "yes"}
        held = {"2b"}

    acts = pattern.answered(pattern.template("odc"), answers, target)
    initial_core = rr.resolve_core("v115") if target == "amount" else CORE
    seeded = harness._finish(
        migrate_recorded_acts(acts), package_path=initial_core.package_path, package_version=initial_core.version,
        release_path=initial_core.release_path, release_version=initial_core.release_version, note=f"demo.sch8812.{target}",
    )
    seeded = harness._handover(seeded, surface=initial_core.surface(), reconfirm=True)
    log = ActLog(tmp_path / "journal", registry())
    log.append_batch(seeded, expected_revision=0)
    if target == "amount":
        _assert_lines(_run_log(log, tmp_path / "predecessor", initial_core.version), {"2d"}, magi=True)
        _adopt_v116(log)

    initial = _run_log(log, tmp_path / "initial", CORE.version)
    _assert_lines(initial, held, magi=False)
    fact_id = _assert_line19_route(initial, fact, question, "unanswered")["factId"]

    stages = [
        ("both-filers-absent", "yes", ALL_COMPONENTS, None),
        ("same-absence-corrected", "yes", ALL_COMPONENTS, None),
        ("spouse-present", "no", held, "current"),
        ("both-filers-absent-again", "yes", ALL_COMPONENTS, None),
        ("retracted", None, held, "stale"),
    ]
    current_answer_id = ""
    for stage, value, components, status in stages:
        journal = log.read()
        updated = list(journal.acts)
        if value is None:
            harness._add(updated, "finding-retracted", {"finding_id": current_answer_id})
        else:
            current_answer_id = f"demo.sch8812.{target}.{stage}"
            finding = harness._attested(current_answer_id, fact_id, value)
            harness._add(updated, "assertion", {"finding": finding})
        act = {**updated[-1], "actor": harness.ccr.USER, "committed_against": journal.revision}
        assert log.append(act, expected_revision=journal.revision) == journal.revision + 1
        stored = log.read().acts
        assert stored[:-1] == journal.acts
        if value is not None:
            assert stored[-1]["payload"]["finding"]["value"] == value
        saved = _run_log(log, tmp_path / stage, CORE.version)
        _assert_lines(saved, components, magi=components == ALL_COMPONENTS)
        if status is None:
            assert not any(group["answerTarget"]["factId"] == fact_id for group in saved["model"]["questionGroups"])
            findings = _by_symbol(saved)
            lines = ("2b",) if target == "amount" else ("2a", "2c")
            for line in lines:
                assert _input_pins(findings[probe.LINES[line]]) == {current_answer_id}
            _assert_subtotal_and_magi_pins(saved)
        else:
            sentence = probe.AMOUNT_REVIEW_PROMPT if target == "amount" and status == "current" else question
            assert _assert_line19_route(saved, fact, sentence, status)["factId"] == fact_id
            if sentence != question:
                line19 = next(section["resolved"] for section in saved["model"]["sections"]
                              if section["id"] == "line-19")
                index, = [index for index, reason in enumerate(line19["reasons"])
                          if reason["sentence"] == probe.AMOUNT_REVIEW]
                assert all(index not in ref["reasonIndices"] for ref in line19["questionRefs"])
                assert all(reason["sentence"] != question for section in saved["model"]["sections"]
                           for reason in section["resolved"].get("reasons", ()))


def test_proof_pins_follow_current_a15_and_eic_assertions() -> None:
    probe = _probe()
    pattern = probe.prior()
    acts, _ = _controls()["synthetic/sch8812/ctc/a15-and-eic"]
    eic_correction = "demo.bap.sch8812.proof.eic.corrected"
    territorial_correction = "demo.bap.sch8812.proof.territorial.corrected"
    corrected = pattern.corrected(acts, probe.EIC, "yes", "sch8812.proof.eic")
    corrected = pattern.corrected(corrected, probe.SSA_TERRITORY, "yes", "sch8812.proof.territorial")
    histories = (
        (acts, pattern.answer_id("ctc.a15-and-eic", probe.EIC),
         pattern.answer_id("ctc.a15-and-eic", probe.SSA_TERRITORY)),
        (corrected, eic_correction, territorial_correction),
        (pattern.retracted(corrected, eic_correction), None, territorial_correction),
    )
    for history, eic_id, territorial_id in histories:
        saved = rr.saved_output(CORE, migrate_recorded_acts(history), "demo.sch8812.proof-pins",
                                capture_publications=True)
        components = ALL_COMPONENTS if eic_id else {"2a", "2c"}
        _assert_lines(saved, components, magi=eic_id is not None)
        findings = _by_symbol(saved)
        territory_proof = findings[pattern.SOURCES["ss-puerto-rico"].proof]
        assert _input_pins(territory_proof) == {territorial_id}
        for line in ("2a", "2c"):
            assert _input_pins(findings[probe.LINES[line]]) == {territory_proof["id"]}
        eic_proof = findings[pattern.SOURCES["eic-unsupported"].proof]
        assert _input_pins(eic_proof) == ({eic_id} if eic_id else set())
        if eic_id:
            ssa_filing_check = findings[probe.SSA + "-current-no"]
            assert _input_pins(findings[probe.LINES["2b"]]) == {eic_proof["id"], ssa_filing_check["id"]}
            _assert_subtotal_and_magi_pins(saved)


def test_saved_predecessor_still_runs_by_pin(tmp_path: Path) -> None:
    harness = rr._get_harness()
    core = rr.resolve_core("v115")
    acts, _ = _controls()["synthetic/sch8812/odc/housing-deduction-legacy-only"]
    seeded = harness._finish(
        migrate_recorded_acts(acts), package_path=core.package_path, package_version=core.version,
        release_path=core.release_path, release_version=core.release_version, note="demo.sch8812.pinned",
    )
    log = ActLog(tmp_path / "journal", registry())
    log.append_batch(harness._handover(seeded, surface=core.surface(), reconfirm=True), expected_revision=0)
    _assert_lines(_run_log(log, tmp_path / "pinned", core.version), {"2d"}, magi=True)
