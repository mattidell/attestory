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
from tests.evidence_loader import load
from tools import recorded_replay as rr
from tools.sale_amounts_migration import registry

# These tests save real coordinator runs, including repeated runs of one durable history.
pytestmark = pytest.mark.live

EVIDENCE = rr.REPO / "docs/phases/engine-breadth/milestones/sch8812-line2b-evidence"
CORE = rr.resolve_core("v1")
ALL_COMPONENTS = {"2a", "2b", "2c", "2d"}
LINE_8 = "tax.us.2025.ctc.sch8812.line-8"


def _probe() -> Any:
    return load(EVIDENCE / "probe.py", "sch8812_line2b_live")


@cache
def _controls() -> dict[str, Any]:
    probe = _probe()
    return {**probe.cases(), **probe.schedule1_controls()}


def _held(probe: Any) -> tuple[str, ...]:
    """Return-level answers these cases leave out on purpose, so completion must not fill them."""
    return (
        probe.TERRITORY,
        probe.SSA_TERRITORY,
        probe.EIC,
        probe.SSA,
        probe.FORM_4563,
        probe.AMOUNTS,
        *probe.SCHEDULE1_EXCLUSION,
        *probe.SCHEDULE1_DEDUCTION,
    )


def _ready(acts: Any, run_id: str) -> list[dict[str, Any]]:
    harness = rr._get_harness()
    finished = harness._handover(
        harness._finish(list(acts), note=run_id, withhold=_held(_probe())),
        surface=CORE.surface(),
        reconfirm=True,
    )
    return list(finished)


def _assert_lines(saved: dict[str, Any], components: set[str], *, magi: bool) -> None:
    assert saved["outcome"] == "success", saved.get("error")
    lines = _probe().ruled_lines(saved)
    credit = _by_symbol(saved).get(LINE_8)
    if credit is None or credit["value"] == "0":
        assert lines == {}  # the income limit is worked out only for a credit there is
        return
    assert {line: value for line, value in lines.items() if line != "3"} == dict.fromkeys(components, "0")
    assert ("3" in lines) is magi
    if magi:
        findings = {finding["symbol"]: finding["value"] for finding in saved["findings"].values()}
        assert lines["3"] == findings[_probe().P + "ctc.sch8812.line-1"]


def _by_symbol(saved: dict[str, Any]) -> dict[str, Any]:
    return {finding["symbol"]: finding for finding in saved["findings"].values()}


def _input_pins(finding: dict[str, Any]) -> set[str]:
    return {pin["id"] for pin in finding["pins"] if pin["role"] == "input"}


def _assert_effective(findings: dict[str, Any], line: str) -> set[str]:
    """A line reads its effective answer, and line 2b also the filing check. Return what the answer reads."""
    probe = _probe()
    credit = findings[LINE_8]["id"]
    if line != "2b":
        answer = findings[probe.P + "ctc.no-puerto-rico-or-4563-exclusion-effective"]
        assert _input_pins(findings[probe.LINES[line]]) == {credit, answer["id"]}
        return _input_pins(answer)
    answer = findings[probe.P + "ctc.sch8812.no-form-2555-amounts-effective"]
    contrary = findings[probe.P + "ctc.sch8812.form-2555-indicated"]["id"]
    assert _input_pins(findings[probe.LINES[line]]) == {credit, answer["id"], contrary}
    return _input_pins(answer) - {contrary}


def _assert_subtotal_and_magi_pins(saved: dict[str, Any]) -> None:
    probe = _probe()
    findings = _by_symbol(saved)
    line2d = findings[probe.LINES["2d"]]
    credit = findings[LINE_8]["id"]
    assert _input_pins(line2d) == {credit} | {findings[probe.LINES[line]]["id"] for line in ("2a", "2b", "2c")}
    assert _input_pins(findings[probe.LINES["3"]]) == {
        credit, findings[probe.P + "ctc.sch8812.line-1"]["id"], line2d["id"],
    }


@pytest.mark.parametrize(
    "control",
    [
        "odc/schedule1/housing-deduction-only/unanswered",
        "odc/schedule1/housing-deduction-only/explicit",
        "ctc/schedule1/earned-income-exclusion-only/explicit",
        "ctc/schedule1/both-amounts/explicit",
        "all/neither-answered",
        "odc/explicit-present-wins",
        "ctc/explicit-absent-wins",
        "ctc/ssa-files-eic-denies",
        "odc/eic-proves",
        "ctc/not-filed-proves",
        "odc/a15-alone",
        "ctc/a15-and-eic",
        "odc/territory-explicit-wins",
        "ctc/eic.no-unsupported-situations/corrected-stops",
        "odc/income-exclusions.no-form-2555/retracted",
        "odc/income-exclusions.no-excluded-puerto-rico-income/corrected-proves",
    ],
)
def test_saved_component_and_magi_findings(control: str) -> None:
    acts, components = _controls()[f"synthetic/sch8812/{control}"]
    run_id = "demo.sch8812.live." + control.replace("/", ".")
    saved = rr.saved_output(CORE, _ready(acts, run_id), run_id, capture_publications=True)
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


def _amount_bundle_adoption() -> dict[str, Any]:
    """Adopt the Schedule 8812 line 2b question bundle; finish() swaps in its current body."""
    bundle = _probe().amount_bundle()
    return {"schema": "act.v1", "act_id": "demo.sch8812.amount-bundle", "kind": "bundle-adoption",
            "actor": rr._get_harness().ccr.USER, "at": "2026-01-01T00:00:00Z", "committed_against": 0,
            "payload": {"bundle": bundle}}


@pytest.mark.parametrize("target", ["amount", "territory"])
def test_joint_answers_record_correct_and_retract_in_one_saved_history(tmp_path: Path, target: str) -> None:
    probe = _probe()
    harness = rr._get_harness()
    pattern = probe.prior()
    answers: dict[str, str | None]
    if target == "amount":
        fact, question = probe.AMOUNTS, probe.QUESTION_2B
        answers = {probe.TERRITORY: "yes", probe.SSA: None, probe.EIC: None, probe.AMOUNTS: None}
        held = {"2a", "2c"}
    else:
        fact, question = probe.TERRITORY, probe.QUESTION_TERRITORY
        answers = {probe.TERRITORY: None, probe.SSA_TERRITORY: None, probe.SSA: None, probe.EIC: "yes",
                   probe.FORM_4563: None, probe.AMOUNTS: None}
        held = {"2b"}

    acts = pattern.answered(pattern.template("odc"), answers, target)
    if target == "amount":
        # The amount fact is declared only by the line 2b question bundle, which
        # no answer here asserts, so the return adopts it explicitly.
        acts = [_amount_bundle_adoption(), *acts]
    seeded = _ready(acts, f"demo.sch8812.{target}")
    # finish() keeps the template's act ids. A later harness._add mints
    # demo.ug.act.<len>, which collides with one of those kept ids.
    for index, row in enumerate(seeded):
        row["act_id"] = f"demo.sch8812.seed.{target}.{index:04d}"
    log = ActLog(tmp_path / "journal", registry())
    log.append_batch(seeded, expected_revision=0)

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
                proofs = (probe.EIC, probe.SSA) if target == "amount" else ()
                assert _assert_effective(findings, line) == {
                    current_answer_id, *(findings[proof + "-current-yes"]["id"] for proof in proofs),
                }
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
        saved = rr.saved_output(
            CORE, _ready(history, "demo.sch8812.proof-pins"), "demo.sch8812.proof-pins",
            capture_publications=True,
        )
        components = ALL_COMPONENTS if eic_id else {"2a", "2c"}
        _assert_lines(saved, components, magi=eic_id is not None)
        findings = _by_symbol(saved)
        assert _input_pins(findings[probe.SSA_TERRITORY + "-current-yes"]) == {territorial_id}
        settled = {findings[probe.P + "ctc." + name]["id"]
                   for name in ("puerto-rico-income-excluded", "form-4563-filed")}
        for line in ("2a", "2c"):
            assert _assert_effective(findings, line) == settled
        eic_proof = findings[pattern.SOURCES["eic-unsupported"].proof]
        assert _input_pins(eic_proof) == ({eic_id} if eic_id else set())
        if eic_id:
            ssa_filing_check = findings[probe.SSA + "-current-no"]
            not_filed = findings[probe.SSA + "-current-yes"]["id"]
            assert _assert_effective(findings, "2b") == {eic_proof["id"], not_filed}
            assert ssa_filing_check["id"] in _input_pins(findings[probe.P + "ctc.sch8812.form-2555-indicated"])
            _assert_subtotal_and_magi_pins(saved)
