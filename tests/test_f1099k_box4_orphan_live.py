"""Live controls for resolving unmatched Form 1099-K box 4 findings.

A Form 1099-K box 4 amount with no matching statement is surfaced for review
(the line 25b question names it; the review shows it), never silently summed
or dropped. Runs on the current core (v1). The v119-to-v120 upgrade controls
were history and were retired in Stage 2A-3.
"""

import json
from pathlib import Path
import subprocess
from copy import deepcopy
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.records import RecordStream
from packages.kernel.act_log import ActLog
from packages.kernel.currency import compute_currency
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import project
from packages.kernel.horizons import current_horizon_id
from packages.tax import f1099k_box4 as box4
from packages.tax import f1099k_statement_recording as recording
from packages.tax import f1099k_statement_review as review
from packages.tax.statements import statement_entity_id, statement_key
from tests.helpers.chrome_startup_slot import browser_startup_slot
from tests import core_v1
from tests.test_f1099k_box4_withholding_live import (
    AT,
    CLOSURE_QUESTION,
    KEYS_A,
    KEYS_B,
    REVIEW_QUESTION,
    amount,
    answer,
    base,
    blocked,
    close,
    line,
    provenance,
    reachable,
    saved,
)
from tests.test_form_1099_k_income import _splice_many, _supported_answers
from tests.test_form_1099_withholding import ROOT, USER
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.helpers.browsers import dump_chrome
from tools import recorded_replay as rr
from tools.sale_amounts_migration import act_finding, registry

BROWSER = dump_chrome()

pytestmark = pytest.mark.live

LEGACY_ID = "demo.fk.f1099k.box4"
EVIDENCE_ID = "demo.f1099k-box4-orphan.no-match"
IDENTITY = tuple(sorted(KEYS_A.items()))
V1 = core_v1.PACKAGE_VERSION


def finished(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The list on the current core. The finish leaves out retired sale companions."""
    core = rr.resolve_core(V1)
    staged = _finish(
        deepcopy(acts), package_path=core.package_path, package_version=core.version,
        release_path=core.release_path, release_version=core.release_version, note="demo.f1099k-box4",
    )
    return cast(list[dict[str, Any]], rr._get_harness()._handover(
        _box4_left_open(staged), surface=core.surface(), reconfirm=True,
    ))


def _box4_left_open(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The finish opens and closes every family the base return closes.

    These scenarios have not checked box 4 yet; the tests record that closure
    themselves. The scenario acts never touch the box 4 family before then,
    so every box 4 family act here is the completion's.
    """
    horizons = {
        str(act["payload"].get("horizon_id") or act["payload"].get("successor", {}).get("id"))
        for act in acts
        if (act["payload"].get("family") or {}).get("id") == box4.FAMILY
    }
    kept = [
        act for act in acts
        if (act["payload"].get("family") or {}).get("id") != box4.FAMILY
        and not any(f"family-horizon={horizon}" in str(act_finding(act).get("fact_id", "")) for horizon in horizons)
    ]
    for index, act in enumerate(kept):
        act["committed_against"] = index
    return kept


def journal(path: Path, acts: list[dict[str, Any]], version: str = V1) -> ActLog:
    assert version == V1
    log = ActLog(path, registry())
    entries = finished(acts)
    package_act, = (act for act in entries if act["kind"] == "package-adoption")
    ordered = [package_act, *(act for act in entries if act is not package_act)]
    for index, act in enumerate(ordered):
        act["committed_against"] = index
    log.append_batch(ordered, expected_revision=0)
    return log


def legacy_orphan(path: Path, base: list[dict[str, Any]], version: str) -> ActLog:
    orphan = [
        act for act in _splice_many([], statements=[(150.0, None)])
        if act["kind"] == "entity-introduced" or act_finding(act).get("id") == LEGACY_ID
    ]
    return journal(path, [*_splice_many(base, statements=[]), *orphan], version)


def snapshot(log: ActLog, **options: Any) -> dict[str, Any]:
    return review.prepare_f1099k_statement_review(
        log, log.registry, review_id="demo.f1099k-box4-orphan.review", shown_at=AT, **options,
    )


def shown_orphan(log: ActLog, finding_id: str) -> dict[str, Any]:
    result = snapshot(log, statement_keys=KEYS_A)
    statement = result["statement"]
    assert statement is not None, "review must show the unmatched box 4 instead of closed-empty"
    assert statement["box4Unmatched"] is True
    assert statement["keys"] == KEYS_A
    assert statement["box1a"] is None
    assert statement["box1aFindingId"] is None
    assert statement["box4"] == 150
    assert statement["box4FindingId"] == finding_id
    assert result["orphanAnswers"]["no-matching-statement"] == "No Form 1099-K shows this amount"
    return result


def statement_entry() -> dict[str, Any]:
    answers = _supported_answers()
    return {
        "box1a": 880.0,
        "box4": 150.0,
        "evidence_id": "demo.f1099k-box4-orphan.statement",
        "answers": answers,
        "answer_evidence_ids": {
            fact: f"demo.f1099k-box4-orphan.answer.{i}" for i, fact in enumerate(answers)
        },
    }


def deny(log: ActLog, shown: dict[str, Any]) -> dict[str, Any]:
    return review.retract_f1099k_box4_unmatched_review(
        log, log.registry, shown, submission_id="demo.f1099k-box4-orphan.deny",
        evidence_id=EVIDENCE_ID, actor=USER, at=AT,
    )


def assert_retracted(log: ActLog, result: dict[str, Any], finding_id: str) -> None:
    state = result["state"]
    assert state.findings[finding_id]["value"] == 150
    assert finding_id not in compute_currency(state).current_finding_ids
    evidence, = [
        act["payload"]["evidence"] for act in log.read().acts
        if act["kind"] == "evidence-submitted" and act["payload"]["evidence"]["id"] == EVIDENCE_ID
    ]
    assert evidence["content"] == {
        "submission_id": "demo.f1099k-box4-orphan.deny",
        "statement": KEYS_A, "target": finding_id, "shown": 150, "answer": "no-matching-statement",
    }


def assert_published_zero(result: dict[str, Any], removed: str) -> None:
    assert line(result, "25b")["disposition"] == "computed_zero"
    assert amount(result, "25b") == 0
    assert not line(result, "25b").get("questionRefs")
    assert removed not in reachable(result, "25b")


def test_legacy_orphan_review_retracts_with_filer_evidence(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    log = legacy_orphan(tmp_path / "log", base, V1)
    close(log, "orphan.deny")
    blocked(saved(tmp_path, log.read().acts, V1, "deny.before"), "DEPENDENCY_ABSENT", REVIEW_QUESTION)
    shown = shown_orphan(log, LEGACY_ID)
    assert snapshot(log) == shown
    stale = {**shown, "revision": shown["revision"] - 1}
    before = log.read()
    with pytest.raises(review.F1099KReviewRefused, match="stale"):
        deny(log, stale)
    with pytest.raises(recording.F1099KRecordingRefused, match="current unmatched"):
        recording.retract_f1099k_box4_unmatched_durably(
            log, log.registry, statement_keys=KEYS_A, finding_id="demo.wrong-finding",
            evidence_id=EVIDENCE_ID, **provenance(log, "orphan.wrong"),
        )
    assert log.read().acts == before.acts
    result = deny(log, shown)
    assert log.read().acts[:before.revision] == before.acts
    assert_retracted(log, result, LEGACY_ID)
    assert_published_zero(saved(tmp_path, log.read().acts, V1, "deny.after"), LEGACY_ID)


def test_legacy_orphan_binds_at_the_reviewed_identity(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    core = V1
    log = legacy_orphan(tmp_path / "log", base, core)
    close(log, "orphan.bind")
    before = saved(tmp_path, log.read().acts, core, "bind.before")
    blocked(before, "DEPENDENCY_ABSENT", REVIEW_QUESTION)
    refs = {ref["groupId"] for ref in line(before, "25b")["questionRefs"]}
    box1a_fact = fact_id_for(box4.BOX1A, IDENTITY)
    assert [
        group["answerTarget"]["factId"] for group in before["model"]["questionGroups"]
        if group["id"] in refs and group["question"].startswith(REVIEW_QUESTION)
    ] == [box1a_fact]
    shown = shown_orphan(log, LEGACY_ID)
    assert shown["orphanAnswers"]["matching-statement"] == "Here is the matching statement"
    result = review.record_f1099k_matching_statement_review(
        log, log.registry, shown, submission_id="demo.f1099k-box4-orphan.bind", actor=USER, at=AT,
        **statement_entry(),
    )
    assert result["statement_keys"] == KEYS_A
    state = result["state"]
    current = compute_currency(state).current_finding_ids
    statements = [
        row for fid, row in state.findings.items()
        if fid in current and row["fact_id"].startswith(box4.BOX1A + "|")
    ]
    assert [(row["fact_id"], row["value"]) for row in statements] == [(box1a_fact, 880)]
    assert LEGACY_ID in state.findings and LEGACY_ID not in current
    new_id, = (fid for fid in current if state.findings[fid]["fact_id"] == fact_id_for(box4.BOX4, IDENTITY))
    assert state.findings[new_id]["value"] == 150
    close(log, "orphan.bind.after")
    after = saved(tmp_path, log.read().acts, core, "bind.after")
    assert line(after, "25b")["disposition"] == "published_value"
    assert amount(after, "25b") == 150
    assert not line(after, "25b").get("questionRefs")
    assert new_id in reachable(after, "25b")
    assert after["model"]["pinLabels"][new_id] == shown["statement"]["statementLabel"]
    assert LEGACY_ID not in reachable(after, "25b")


def test_raw_box1a_removal_leaves_resolvable_successor_orphan(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    log = journal(tmp_path / "log", _splice_many(base, statements=[(0.0, None)]), V1)
    entered = answer(log, [(KEYS_A, 150.0)], "orphan.raw")
    successor_id, = entered["finding_ids"]
    state = close(log, "orphan.raw")["state"]
    (family, version, scope), head = next(
        (chain, head) for chain, head in state.horizon_state.current_by_chain.items() if chain[0] == recording.FAMILY_ID
    )
    revision = log.read().revision
    log.append_batch([{
        "schema": "act.v1", "act_id": "demo.f1099k-box4-orphan.raw-remove", "kind": "member-transition",
        "actor": USER, "at": AT, "committed_against": revision,
        "payload": {
            "family": {"id": family, "version": version}, "scope": dict(scope),
            "member": {"action": "remove", "fact_id": fact_id_for(box4.BOX1A, IDENTITY)},
            "successor": {"id": "demo.f1099k-box4-orphan.h-removed", "predecessor": head},
        },
    }], expected_revision=revision)
    blocked(saved(tmp_path, log.read().acts, V1, "raw.before"), "DEPENDENCY_ABSENT", REVIEW_QUESTION)
    shown = shown_orphan(log, successor_id)
    assert "matching-statement" not in shown["orphanAnswers"]
    before = log.read()
    with pytest.raises(recording.F1099KRecordingRefused, match="removed"):
        recording.record_f1099k_statement_durably(
            log, log.registry, statement_keys=KEYS_A, **statement_entry(), **provenance(log, "orphan.removed"),
        )
    assert log.read().acts == before.acts
    assert_retracted(log, deny(log, shown), successor_id)
    blocked(saved(tmp_path, log.read().acts, V1, "raw.open"), "SOURCE_SET_UNCLOSED", CLOSURE_QUESTION)
    close(log, "orphan.raw.after")
    assert_published_zero(saved(tmp_path, log.read().acts, V1, "raw.after"), successor_id)


def test_recorders_refuse_an_identity_without_an_orphan(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    log = journal(tmp_path / "log", _splice_many(base, statements=[(0.0, None)]), V1)
    matched = answer(log, [(KEYS_A, 150.0)], "orphan.matched")
    current_id, = matched["finding_ids"]
    before = log.read()
    with pytest.raises(recording.F1099KRecordingRefused, match="current unmatched"):
        recording.record_f1099k_statement_durably(
            log, log.registry, statement_keys=KEYS_A,
            **statement_entry(), **provenance(log, "orphan.missing"),
        )
    with pytest.raises(recording.F1099KRecordingRefused, match="current unmatched"):
        recording.retract_f1099k_box4_unmatched_durably(
            log, log.registry, statement_keys=KEYS_A, finding_id=current_id,
            evidence_id=EVIDENCE_ID, **provenance(log, "orphan.matched.retract"),
        )
    assert log.read().acts == before.acts
    assert current_id in compute_currency(project(log.read().acts, log.registry)).current_finding_ids


def test_matching_answer_refuses_a_different_box4_amount(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    log = legacy_orphan(tmp_path / "log", base, V1)
    close(log, "repair.adopt")
    shown = shown_orphan(log, LEGACY_ID)
    before = log.read()
    entry = {**statement_entry(), "box4": 0.0}
    with pytest.raises(review.F1099KReviewRefused) as refusal:
        review.record_f1099k_matching_statement_review(
            log, log.registry, shown, submission_id="demo.repair.mismatch", actor=USER, at=AT, **entry,
        )
    assert "$150.00" in str(refusal.value) and "$0.00" in str(refusal.value)
    assert "No Form 1099-K shows this amount" in str(refusal.value)
    assert log.read().acts == before.acts
    state = project(before.acts, log.registry)
    assert LEGACY_ID in compute_currency(state).current_finding_ids
    blocked(saved(tmp_path, before.acts, V1, "mismatch"), "DEPENDENCY_ABSENT", REVIEW_QUESTION)
    assert_retracted(log, deny(log, shown), LEGACY_ID)
    recording.record_f1099k_statement_durably(
        log, log.registry, payer_id=KEYS_A["payer"], statement_ref="demo.repair.correct-amount",
        **entry, **provenance(log, "repair.new-statement"),
    )
    close(log, "repair.new-statement")
    assert_published_zero(saved(tmp_path, log.read().acts, V1, "mismatch.after"), LEGACY_ID)


def test_saved_presentation_review_keeps_mixed_statement_results_local(
    tmp_path: Path, base: list[dict[str, Any]],
) -> None:
    sources: list[dict[str, Any]] = _splice_many([], statements=[(0.0, None), (150.0, None)])
    orphan = [
        act for act in sources
        if (act["kind"] == "entity-introduced" and
            act["payload"]["entity"]["id"] in (KEYS_B["payer"], KEYS_B["statement"]))
        or act_finding(act).get("id") == LEGACY_ID + ".1"
    ]
    log = journal(tmp_path / "log", [*_splice_many(base, statements=[(0.0, None)]), *orphan], V1)
    answer(log, [(KEYS_A, 0.0)], "repair.mixed")
    close(log, "repair.mixed")
    workspace = tmp_path / "run"
    run = saved(workspace, log.read().acts, V1, "mixed")
    top, = [
        section["resolved"] for section in run["model"]["sections"]
        if section["field"]["id"] == "tax.us.2025.schedule1.top-entry.form-field"
    ]
    assert top["disposition"] == "published_value" and top["value"] == 880
    blocked(run, "DEPENDENCY_ABSENT", REVIEW_QUESTION)
    model_path, = workspace.rglob("mixed.presentation.json")
    records = RecordStream(workspace / "records", DerivationSchemas())
    result = review.review_f1099k_statement_with_saved_presentation(
        log, log.registry, model_path, records, review_id="demo.repair.mixed", shown_at=AT, statement_keys=KEYS_B,
    )
    assert result["calculationAssociation"]["state"] == "current"
    assert result["savedState"] == "unmatched-box4"
    assert result["savedCalculation"] is None
    assert result["savedUnresolvedExplanation"] is None
    assert result["statement"]["box1a"] is None and result["statement"]["box4"] == 150
    assert result["statement"]["box4FindingId"] == LEGACY_ID + ".1"
    normal = review.review_f1099k_statement_with_saved_presentation(
        log, log.registry, model_path, records, review_id="demo.repair.normal", shown_at=AT, statement_keys=KEYS_A,
    )
    assert normal["savedCalculation"]["status"] == "supported-loss"
    assert normal["savedCalculation"]["box1a"] == 880


@pytest.mark.parametrize("check", ["wording", "labels", "position", "dependent-links"])
def test_page_opens_each_same_payer_orphan_review(
    tmp_path: Path, base: list[dict[str, Any]], check: str,
) -> None:
    sources: list[dict[str, Any]] = _splice_many([], statements=[(150.0, None), (150.0, None)])
    orphan_acts = [
        act for act in sources
        if (act["kind"] == "entity-introduced" and act["payload"]["entity"]["id"] != KEYS_B["payer"])
        or act_finding(act).get("id") in (LEGACY_ID, LEGACY_ID + ".1")
    ]
    for act in orphan_acts:
        entity = act["payload"].get("entity", {})
        if entity.get("id") == KEYS_A["payer"]:
            entity["label"] = "Demo Marketplace"
        elif entity.get("id") == KEYS_A["statement"]:
            entity["label"] = "Demo Spring Statement"
        elif entity.get("id") == KEYS_B["statement"]:
            entity["label"] = "Demo Spring Statement" if check == "position" else "Demo Fall Statement"
    orphan_acts = json.loads(json.dumps(orphan_acts).replace(KEYS_B["payer"], KEYS_A["payer"]))
    log = journal(tmp_path / "log", [*_splice_many(base, statements=[]), *orphan_acts], V1)
    close(log, "repair.page")
    acts = log.read().acts
    workspace = WorkspaceCapability(tmp_path / "run")
    outcome = live_coordinate_run(
        workspace, repo_root=ROOT, authoritative_acts=acts, workspace_revision=len(acts),
        run_scope={"jurisdiction": "us", "year": "2025"}, scope_user=USER,
        request={"schema": "run-request.v1"}, run_id="demo.repair.page", governance_pins=[],
        surface=rr.resolve_core(V1).surface(), output_name="page.json",
    )
    assert outcome.refusal is None and outcome.presentation_path is not None
    model = json.loads(outcome.presentation_path.read_text())
    blocked({"model": model}, "DEPENDENCY_ABSENT", REVIEW_QUESTION)
    cards = getattr(outcome, "f1099k_orphan_reviews", None) or {}
    product = (
        _render_page(ROOT, workspace, outcome.presentation_path, f1099k_orphan_reviews=cards)
        if cards else _render_page(ROOT, workspace, outcome.presentation_path)
    ).decode()
    # Only the product page. The evaluation copy under tools/presentation_harness
    # is a frozen baseline that reads presentation-model.v2/v3, not the
    # squashed presentation-model.v1.
    script = """{
    const check = CHECK;
    const links = [...document.querySelectorAll('#line-25b a[href^="#question-group-"]')];
    const targets = new Map();
    const untouched = new Set();
    for (const link of links) {
      if (!link.textContent.includes("$150.00") || !link.textContent.includes("Demo Marketplace")) continue;
      const card = document.getElementById(link.hash.slice(1));
      const details = card.querySelector("details[data-f1099k-orphan-review]");
      if (!details) continue;
      for (const line of ["25d", "33", "35a", "37"]) {
        const dependent = document.querySelector('#line-' + line + ' a[href="' + link.hash + '"]');
        if (!dependent) continue;
        details.open = false;
        dependent.click();
        if (!details.open && dependent.outerHTML ===
            '<a href="' + link.hash + '">See the question and affected lines above</a>') untouched.add(line + link.hash);
      }
      link.click();
      if (details.open && details.textContent.includes("$150.00") &&
          details.textContent.includes("Demo Marketplace") &&
          details.textContent.includes("Here is the matching statement") &&
          details.textContent.includes("included in line 25b") &&
          details.textContent.includes("No Form 1099-K shows this amount")) targets.set(card.id, details.textContent);
    }
    const panels = [...targets.values()];
    const matches = (phrase) => panels.filter(panel => panel.includes(phrase)).length;
    const passed = targets.size === 2 && {
      "wording": panels.every(panel => /remove this amount from line 25b/i.test(panel) && !panel.includes("retract")),
      "labels": matches("Demo Spring Statement") === 1 && matches("Demo Fall Statement") === 1,
      "position": matches("first statement entered for Demo Marketplace") === 1 &&
        matches("second statement entered for Demo Marketplace") === 1,
      "dependent-links": untouched.size === 8,
    }[check];
    document.body.appendChild(Object.assign(document.createElement("output"), {
      id: "review-check", textContent: String(passed)
    }));
    }""".replace("CHECK", json.dumps(check))
    assert BROWSER is not None
    for name, page in (("product", product),):
        path = tmp_path / f"{name}.html"
        path.write_text(page.replace("</body>", f"<script>{script}</script></body>"))
        with browser_startup_slot():
            dom = subprocess.run(
                [BROWSER, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp_path / name}",
                 "--dump-dom", path.as_uri()], check=True, capture_output=True, text=True, timeout=40,
            ).stdout
        assert '<output id="review-check">true</output>' in dom, (name, check)
    assert {
        group["answerTarget"]["factId"] for group in model["questionGroups"] if group["id"] in cards
    } == {
        fact_id_for(box4.BOX1A, IDENTITY),
        fact_id_for(box4.BOX1A, tuple(sorted({**KEYS_B, "payer": KEYS_A["payer"]}.items()))),
    }
    if check == "position":
        positions = {
            group["answerTarget"]["factId"]: cards[group["id"]]["statementPosition"]
            for group in model["questionGroups"] if group["id"] in cards
        }
        assert positions[fact_id_for(box4.BOX1A, IDENTITY)] == 1
        assert set(positions.values()) == {1, 2}


def test_ordinary_entry_checks_the_orphan_at_the_resolved_identity(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    reference = "demo.same-reference"
    statement = statement_entity_id(statement_key(payer_id=KEYS_A["payer"], tax_year="2025", payer_ref=reference))
    sources: list[dict[str, Any]] = _splice_many([], statements=[(150.0, None)])
    orphan = [
        json.loads(json.dumps(act).replace(KEYS_A["statement"], statement))
        for act in sources if act["kind"] == "entity-introduced" or act_finding(act).get("id") == LEGACY_ID
    ]
    log = journal(tmp_path / "log", [*_splice_many(base, statements=[]), *orphan], V1)
    close(log, "ordinary.before")
    before = log.read()
    specific: dict[str, Any] = {"payer_id": KEYS_A["payer"], "statement_ref": reference}
    with pytest.raises(recording.F1099KRecordingRefused) as refused:
        recording.record_f1099k_statement_durably(
            log, log.registry, **specific, **{**statement_entry(), "box4": 0.0}, **provenance(log, "ordinary.mismatch"),
        )
    assert "$150.00" in str(refused.value) and "$0.00" in str(refused.value)
    assert log.read().acts == before.acts
    blocked(saved(tmp_path, before.acts, V1, "ordinary.before"), "DEPENDENCY_ABSENT", REVIEW_QUESTION)
    entered = recording.record_f1099k_statement_durably(
        log, log.registry, **specific, **statement_entry(), **provenance(log, "ordinary.match"),
    )
    assert entered["statement_keys"] == {**KEYS_A, "statement": statement}
    assert LEGACY_ID not in compute_currency(entered["state"]).current_finding_ids
    close(log, "ordinary.after")
    result = saved(tmp_path, log.read().acts, V1, "ordinary.after")
    assert amount(result, "25b") == 150
    assert entered["finding_ids"][1] in reachable(result, "25b")


@pytest.mark.parametrize("remove_legacy", [True, False])
def test_conflicting_orphan_amounts_need_an_explicit_disposition(
    tmp_path: Path, base: list[dict[str, Any]], remove_legacy: bool,
) -> None:
    log = legacy_orphan(tmp_path / "log", base, V1)
    state = close(log, "conflict.genesis")["state"]
    horizon = current_horizon_id(state.horizon_state, family=recording.BOX4_FAMILY, scope=recording.DEFAULT_FAMILY_SCOPE)
    assert horizon is not None
    successor_id = "demo.conflict.successor"
    revision = log.read().revision
    log.append_batch([{
        "schema": "act.v1", "act_id": "demo.conflict.assert", "kind": "member-transition",
        "actor": USER, "at": AT, "committed_against": revision,
        "payload": {
            "family": recording.BOX4_FAMILY, "scope": recording.DEFAULT_FAMILY_SCOPE,
            "member": {"action": "assert", "finding": {
                **state.findings[LEGACY_ID], "id": successor_id,
                "fact_id": fact_id_for(box4.BOX4, IDENTITY), "value": 125.0,
            }},
            "successor": {"id": "demo.conflict.horizon", "predecessor": horizon},
        },
    }], expected_revision=revision)
    close(log, "conflict.both")
    before = log.read()
    blocked(saved(tmp_path, before.acts, V1, "conflict.before"), "DEPENDENCY_ABSENT", REVIEW_QUESTION)
    shown = snapshot(log)
    assert {
        row["findingId"]: row["amount"] for row in shown["statement"].get("box4Findings", [])
    } == {LEGACY_ID: 150, successor_id: 125}
    assert "matching-statement" not in shown["orphanAnswers"]
    with pytest.raises(recording.F1099KRecordingRefused, match="more than one"):
        recording.record_f1099k_statement_durably(
            log, log.registry, statement_keys=KEYS_A, **{**statement_entry(), "box4": 125.0},
            **provenance(log, "conflict.bind"),
        )
    with pytest.raises(review.F1099KReviewRefused, match="which"):
        deny(log, shown)
    assert log.read().acts == before.acts
    removed, kept = (LEGACY_ID, successor_id) if remove_legacy else (successor_id, LEGACY_ID)
    removed_result = review.retract_f1099k_box4_unmatched_review(
        log, log.registry, shown, finding_id=removed, submission_id="demo.conflict.remove",
        evidence_id=EVIDENCE_ID, actor=USER, at=AT,
    )
    state = removed_result["state"]
    current = compute_currency(state).current_finding_ids
    assert kept in current and removed in state.findings and removed not in current
    evidence = state.evidence[EVIDENCE_ID].evidence["content"]
    assert evidence["target"] == removed and evidence["shown"] == state.findings[removed]["value"]
    refreshed = snapshot(log)
    assert refreshed["statement"]["box4FindingId"] == kept
    submitted = review.record_f1099k_matching_statement_review(
        log, log.registry, refreshed, submission_id="demo.conflict.final", actor=USER, at=AT,
        **{**statement_entry(), "box4": refreshed["statement"]["box4"]},
    )
    if not remove_legacy:
        close(log, "conflict.after")
    result = saved(tmp_path, log.read().acts, V1, "conflict.after")
    assert amount(result, "25b") == (125 if remove_legacy else 150)
    assert submitted["finding_ids"][1] in reachable(result, "25b")
    assert removed not in reachable(result, "25b")


def test_corrected_form_keeps_the_bound_identity_current(tmp_path: Path, base: list[dict[str, Any]]) -> None:
    log = legacy_orphan(tmp_path / "log", base, V1)
    original = review.record_f1099k_matching_statement_review(
        log, log.registry, shown_orphan(log, LEGACY_ID),
        submission_id="demo.repair.bound", actor=USER, at=AT, **statement_entry(),
    )
    close(log, "repair.bound")
    old = log.read()
    corrected = recording.record_f1099k_statement_durably(
        log, log.registry, statement_keys=KEYS_A, corrected=True, box1a=881, box4=151.25,
        evidence_id="demo.repair.corrected", **provenance(log, "repair.corrected"),
    )
    assert log.read().acts[:old.revision] == old.acts
    assert original["statement_keys"] == corrected["statement_keys"] == KEYS_A
    state = corrected["state"]
    current = compute_currency(state).current_finding_ids
    box1a, = [state.findings[fid] for fid in current if state.findings[fid]["fact_id"].startswith(box4.BOX1A + "|")]
    successor, = [state.findings[fid] for fid in current if state.findings[fid]["fact_id"].startswith(box4.BOX4 + "|")]
    assert (box1a["fact_id"], box1a["value"]) == (fact_id_for(box4.BOX1A, IDENTITY), 881)
    assert (successor["fact_id"], successor["value"]) == (fact_id_for(box4.BOX4, IDENTITY), 151.25)
    assert set(original["finding_ids"][:2]).isdisjoint(current)
    after = saved(tmp_path, log.read().acts, V1, "corrected")
    assert after["findings"]["tax.us.2025.f1099k.b4-withholding-subtotal"]["value"] == "151.25"
    assert amount(after, "25b") == 151
    assert successor["id"] in reachable(after, "25b")
