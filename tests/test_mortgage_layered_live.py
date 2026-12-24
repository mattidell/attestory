"""Live witness for Stage 2B-3c: mortgage recorders, confirmed supersession, and posture currency.

Witnesses the real input path through ActLog, the Form 1098 and mortgage borrowing
recorders, ``answer_supersession.py``, ``posture_recording.py``, ``live_coordinate_run``,
and ``workspace_currency``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.production_resolver import Refusal, resolve_production_package
from packages.derivation.projection import workspace_currency
from packages.derivation.supersession import AdoptedPackage
from packages.kernel.act_log import ActLog
from packages.tax.answer_supersession import (
    Answer,
    SupersessionRequired,
    previews_by_answer,
    question_previews,
    record_answers_durably,
    supersession_step,
)
from packages.tax.f1098_statement_recording import (
    answer_f1098_statement_answer_durably,
    record_f1098_statement_answers_durably,
)
from packages.tax.f1098_statement_review import (
    correct_f1098_statement_review_answer,
    prepare_f1098_statement_review,
)
from packages.tax.loader import tax_registry
from packages.tax.mortgage_borrowing_recording import (
    introduce_mortgage_borrowing_reference_durably,
    record_mortgage_borrowing_claim_durably,
)
from packages.tax.mortgage_borrowing_review import (
    correct_mortgage_borrowing_review_answer,
    prepare_mortgage_borrowing_review,
    record_mortgage_borrowing_review_answer,
)
from packages.tax.posture_recording import ORDINARY_DEFAULTS, set_posture
from tests import core_v1
from tests.helpers.mortgage_coordinator import run_mortgage_coordinator
from tests.helpers.mortgage_seed import append_minimal_f1098_seed
from tests.test_f1098_statement_review import BASE_ANSWERS

pytestmark = pytest.mark.live

USER = "demo.user.filer-1"
AT = "2026-01-01T00:00:00Z"
SCOPE = {"jurisdiction": "us", "year": "2025"}
STATEMENT = {"payer": "demo.f1098.lender.a", "statement": "demo.f1098.stmt.a", "tax-year": "2025"}
BORROWING = "demo.mortgage.borrowing.live"
CLAIM = "tax.us.2025.f1098.interest-qualifies"


def _adopted(log: ActLog) -> AdoptedPackage:
    schemas = DerivationSchemas()
    resolved = resolve_production_package(
        log.read().acts,
        run_scope=SCOPE,
        scope_user=USER,
        workspace_revision=log.read().revision,
        surface=core_v1.SURFACE,
        schemas=schemas,
    )
    assert not isinstance(resolved, Refusal), resolved
    return AdoptedPackage(resolved.package, resolved.resolved_members, schemas)


def _seed_linked_borrowing(tmp_path: Path) -> tuple[ActLog, Any, AdoptedPackage]:
    registry = tax_registry()
    log = ActLog(tmp_path / "workspace", registry)
    append_minimal_f1098_seed(log)
    rev = log.read().revision
    log.append({
        "schema": "act.v1",
        "act_id": "demo.live.adopt.core",
        "kind": "package-adoption",
        "actor": USER,
        "at": AT,
        "committed_against": rev,
        "payload": core_v1.adoption_payload(revision=rev, scope=SCOPE),
    }, expected_revision=rev)
    introduce_mortgage_borrowing_reference_durably(
        log, registry, reference_id=BORROWING, description="Demo mortgage borrowing", actor=USER, at=AT,
    )
    record_mortgage_borrowing_claim_durably(
        log, registry, claim="continuing-borrowing", borrowing_ref=BORROWING, value="yes",
        submission_id="demo.live.cont", evidence_id="demo.live.ev.cont", actor=USER, at=AT,
        expected_revision=log.read().revision,
    )
    record_mortgage_borrowing_claim_durably(
        log, registry, claim="report-inclusion", borrowing_ref=BORROWING, value="affirmed",
        statement_keys=STATEMENT, submission_id="demo.live.inc", evidence_id="demo.live.ev.inc",
        actor=USER, at=AT, expected_revision=log.read().revision,
    )
    return log, registry, _adopted(log)


def test_mortgage_recorders_confirm_supersession_and_keep_run_conflict_free(tmp_path: Path) -> None:
    """Live witness for mortgage borrowing review + Form 1098 recorders through answer_supersession."""
    log, registry, adopted = _seed_linked_borrowing(tmp_path)

    # 1. Record local Form 1098 answers (owes-the-loan = "yes").
    local_res = record_f1098_statement_answers_durably(
        log, registry, statement_keys=STATEMENT, answers=dict(BASE_ANSWERS),
        submission_id="demo.live.local.1",
        evidence_ids={question: f"demo.live.ev.local.1.{question}" for question in BASE_ANSWERS},
        actor=USER, at=AT, expected_revision=log.read().revision,
        supersede=supersession_step(adopted, submission_id="demo.live.local.1", actor=USER, at=AT),
    )
    local_owes_fid = next(fid for fid in local_res["finding_ids"] if "owes-the-loan" in str(
        local_res["state"].findings[fid]["fact_id"]
    ))

    # 2. Recording a contradicting shared owes-the-loan = "no" through the borrowing review
    #    recorder refuses with SupersessionRequired naming the local finding, writing nothing.
    rev_before = log.read().revision
    review = prepare_mortgage_borrowing_review(log, registry, review_id="demo.rev.1", shown_at=AT)
    with pytest.raises(SupersessionRequired) as exc_info:
        record_mortgage_borrowing_review_answer(
            log, registry, review, claim="owes-the-loan", borrowing_ref=BORROWING, value="no",
            submission_id="demo.live.shared.1", evidence_id="demo.live.ev.shared.1", actor=USER, at=AT,
            supersede=supersession_step(adopted, submission_id="demo.live.shared.1", actor=USER, at=AT),
        )
    preview = exc_info.value.preview
    assert log.read().revision == rev_before
    assert [row["finding_id"] for row in preview["supersede"]] == [local_owes_fid]

    # 3. Confirming the preview commits the shared answer and retracts the local answer atomically.
    shared_res = record_mortgage_borrowing_review_answer(
        log, registry, review, claim="owes-the-loan", borrowing_ref=BORROWING, value="no",
        submission_id="demo.live.shared.1", evidence_id="demo.live.ev.shared.1", actor=USER, at=AT,
        supersede=supersession_step(
            adopted, submission_id="demo.live.shared.1", actor=USER, at=AT,
            revision=preview["workspace_revision"], supersede=[local_owes_fid],
        ),
    )
    shared_owes_fid = shared_res["finding_id"]
    kernel_currency, _ = workspace_currency(log.read().acts, registry)
    assert local_owes_fid not in kernel_currency.current_finding_ids
    assert shared_owes_fid in kernel_currency.current_finding_ids

    # 4. Run the live coordinator: no LAYER_CONFLICT, effective-owes-the-loan publishes "no".
    run = run_mortgage_coordinator(
        tmp_path / "cap1", log.read().acts, "demo.live.run.1", "run1.json",
        workspace_revision=log.read().revision,
    )
    assert run.refusal is None
    owes_pubs = [
        pub.finding for pub in run.publications
        if str(pub.finding["symbol"]).startswith("tax.us.2025.f1098.effective-owes-the-loan|")
    ]
    assert len(owes_pubs) == 1 and owes_pubs[0]["value"] == "no"
    report = json.loads(run.output_path.read_text(encoding="utf-8"))
    assert not any(row.get("code") == "LAYER_CONFLICT" for row in report["dispositions"])

    # 5. The reverse direction: correcting the statement's answer in the Form 1098 review
    #    refuses, then confirms, a supersession of the shared answer.
    review2 = prepare_mortgage_borrowing_review(log, registry, review_id="demo.rev.2", shown_at=AT)
    shared_orig = record_mortgage_borrowing_review_answer(
        log, registry, review2, claim="this-is-the-original-loan", borrowing_ref=BORROWING, value="yes",
        submission_id="demo.live.shared.orig", evidence_id="demo.live.ev.shared.orig", actor=USER, at=AT,
        supersede=supersession_step(adopted, submission_id="demo.live.shared.orig", actor=USER, at=AT),
    )
    statement_review = prepare_f1098_statement_review(log, registry, review_id="demo.rev.1098", shown_at=AT)
    with pytest.raises(SupersessionRequired) as exc2:
        correct_f1098_statement_review_answer(
            log, registry, statement_review, question="this-is-the-original-loan", answer="no",
            submission_id="demo.live.local.orig.fix",
            evidence_id="demo.live.ev.local.orig.fix", actor=USER, at=AT,
            supersede=supersession_step(adopted, submission_id="demo.live.local.orig.fix", actor=USER, at=AT),
        )
    p2 = exc2.value.preview
    assert [row["finding_id"] for row in p2["supersede"]] == [shared_orig["finding_id"]]
    correct_f1098_statement_review_answer(
        log, registry, statement_review, question="this-is-the-original-loan", answer="no",
        submission_id="demo.live.local.orig.fix",
        evidence_id="demo.live.ev.local.orig.fix", actor=USER, at=AT,
        supersede=supersession_step(
            adopted, submission_id="demo.live.local.orig.fix", actor=USER, at=AT,
            revision=p2["workspace_revision"], supersede=[shared_orig["finding_id"]],
        ),
    )
    kernel_currency2, _ = workspace_currency(log.read().acts, registry)
    assert shared_orig["finding_id"] not in kernel_currency2.current_finding_ids

    # Correct the shared owes-the-loan answer via correct_mortgage_borrowing_review_answer (no conflict).
    review3 = prepare_mortgage_borrowing_review(log, registry, review_id="demo.rev.3", shown_at=AT)
    correct_mortgage_borrowing_review_answer(
        log, registry, review3, claim="owes-the-loan", borrowing_ref=BORROWING,
        finding_id=shared_owes_fid, value="yes", submission_id="demo.live.shared.2",
        evidence_id="demo.live.ev.shared.2", actor=USER, at=AT,
        supersede=supersession_step(adopted, submission_id="demo.live.shared.2", actor=USER, at=AT),
    )


def test_mortgage_standing_default_displaced_when_posture_toggles_off(tmp_path: Path) -> None:
    """Live witness: mortgage-interest standing default pins posture and displaces on toggle."""
    log, registry, _adopted = _seed_linked_borrowing(tmp_path)
    set_posture(
        log, posture=ORDINARY_DEFAULTS, default="off", overrides={"mortgage-interest": "on"},
        submission_id="demo.posture.1", actor=USER, at=AT, expected_revision=log.read().revision,
    )
    run = run_mortgage_coordinator(
        tmp_path / "cap", log.read().acts, "demo.live.posture.on", "posture_on.json",
        workspace_revision=log.read().revision,
    )
    assert run.refusal is None
    owes = next(
        pub.finding for pub in run.publications
        if str(pub.finding["symbol"]).startswith("tax.us.2025.f1098.effective-owes-the-loan|")
    )
    assert owes["value"] == "yes"
    assert owes["resolution"]["level"] == "standing_default"

    # Append the derived publication and then toggle mortgage-interest off.
    pub_act = {
        "schema": "act.v1",
        "act_id": "demo.pub.owes",
        "kind": "derived-publication",
        "actor": USER,
        "at": AT,
        "committed_against": log.read().revision,
        "payload": {"run_id": "demo.live.posture.on", "finding": owes},
    }
    log.append(pub_act, expected_revision=log.read().revision)
    assert owes["id"] in workspace_currency(log.read().acts, registry)[1].current_derived_ids

    set_posture(
        log, posture=ORDINARY_DEFAULTS, default="off", overrides={},
        submission_id="demo.posture.2", actor=USER, at=AT, expected_revision=log.read().revision,
    )
    assert owes["id"] not in workspace_currency(log.read().acts, registry)[1].current_derived_ids


def _unlinked_workspace(tmp_path: Path) -> tuple[ActLog, Any, AdoptedPackage]:
    registry = tax_registry()
    log = ActLog(tmp_path / "workspace", registry)
    append_minimal_f1098_seed(log)
    revision = log.read().revision
    log.append({
        "schema": "act.v1", "act_id": "demo.live.adopt.core", "kind": "package-adoption", "actor": USER, "at": AT,
        "committed_against": revision, "payload": core_v1.adoption_payload(revision=revision, scope=SCOPE),
    }, expected_revision=revision)
    return log, registry, _adopted(log)


def _claim(log: ActLog, adopted: AdoptedPackage, value: str, name: str, **confirm: Any) -> None:
    record_answers_durably(
        log, adopted, answers=[Answer(CLAIM, STATEMENT, value)], submission_id=name, actor=USER, at=AT,
        expected_revision=log.read().revision, **confirm,
    )


def _specific(log: ActLog, registry: Any, adopted: AdoptedPackage, question: str, value: str, name: str,
              **confirm: Any) -> None:
    answer_f1098_statement_answer_durably(
        log, registry, statement_keys=STATEMENT, question=question, answer=value, submission_id=name,
        evidence_id=f"{name}.evidence", actor=USER, at=AT, expected_revision=log.read().revision,
        supersede=supersession_step(adopted, submission_id=name, actor=USER, at=AT, **confirm),
    )


def test_a_specific_answer_replaces_the_answer_for_the_statement_only_when_it_settles_the_matter(
    tmp_path: Path,
) -> None:
    log, registry, adopted = _unlinked_workspace(tmp_path)
    _claim(log, adopted, "all", "demo.live.claim")

    # A refinance does not settle how much qualifies, so nothing is replaced.
    _specific(log, registry, adopted, "this-is-the-original-loan", "no", "demo.live.refinance")

    # A home that is not collateral settles it: none of the interest qualifies.
    before = log.read().revision
    with pytest.raises(SupersessionRequired) as caught:
        _specific(log, registry, adopted, "home-is-collateral", "no", "demo.live.collateral")
    preview = caught.value.preview
    assert log.read().revision == before
    assert [(row["fact_type"]["id"], row["value"]) for row in preview["supersede"]] == [(CLAIM, "all")]
    assert preview["supersede"][0]["question"] == (
        "How much of the interest on this statement qualifies for the mortgage deduction?")
    _specific(log, registry, adopted, "home-is-collateral", "no", "demo.live.collateral",
              revision=preview["workspace_revision"], supersede=[row["finding_id"] for row in preview["supersede"]])

    # Answering for the whole statement afterwards asks about the specific answer.
    with pytest.raises(SupersessionRequired) as reverse:
        _claim(log, adopted, "all", "demo.live.claim.2")
    assert [row["fact_type"]["id"] for row in reverse.value.preview["supersede"]] == [
        "tax.us.2025.f1098.home-is-collateral"]


@pytest.mark.parametrize(("borrowing_claim", "question", "value"), [
    (False, "tax.us.2025.f1098.home-is-collateral", "no"),
    (True, "tax.us.2025.mortgage.shared-credit-certificate", "received"),
])
def test_replacing_a_linked_statements_specific_answer_keeps_its_loan_link(
    tmp_path: Path, borrowing_claim: bool, question: str, value: str,
) -> None:
    log, registry, adopted = _seed_linked_borrowing(tmp_path)
    if borrowing_claim:
        record_answers_durably(
            log, adopted, answers=[Answer(question, {"borrowing": BORROWING, "tax-year": "2025"}, value)],
            submission_id="demo.live.shared", actor=USER, at=AT, expected_revision=log.read().revision,
        )
    else:
        _specific(log, registry, adopted, question.rsplit(".", 1)[-1], value, "demo.live.collateral")
    with pytest.raises(SupersessionRequired) as caught:
        _claim(log, adopted, "all", "demo.live.claim")
    assert [row["fact_type"]["id"] for row in caught.value.preview["supersede"]] == [question]
    assert caught.value.preview["not_retractable"] == []


def test_a_question_says_which_answers_would_replace_an_earlier_one(tmp_path: Path) -> None:
    log, registry, adopted = _unlinked_workspace(tmp_path)

    def replaced(question: str) -> dict[Any, list[tuple[str, Any]]]:
        before = log.read()
        previews = question_previews(
            log, adopted, fact_type=f"tax.us.2025.f1098.{question}", keys=STATEMENT, actor=USER, at=AT)
        assert log.read() == before
        return {
            value: [(row["fact_type"]["id"], row["value"]) for row in preview["supersede"]]
            for value, preview in previews.items()
        }

    assert replaced("home-is-collateral") == {}
    _claim(log, adopted, "all", "supersession.trial")
    assert replaced("home-is-collateral") == {"no": [(CLAIM, "all")]}
    assert replaced("this-is-the-original-loan") == {}

    with pytest.raises(ValueError, match="does not list its answers"):
        replaced("box2-outstanding-principal")

    # The question for the whole statement names the specific answer it would replace.
    _claim(log, adopted, "none", "demo.live.claim.2")
    _specific(log, registry, adopted, "home-is-collateral", "no", "demo.live.collateral")
    specific = [("tax.us.2025.f1098.home-is-collateral", "no")]
    assert replaced("interest-qualifies") == {"all": specific, "some": specific, "not-sure": specific}


def test_a_trial_refuses_a_recorder_that_skips_the_step(tmp_path: Path) -> None:
    _log, _registry, adopted = _unlinked_workspace(tmp_path)
    with pytest.raises(RuntimeError, match="did not run"):
        previews_by_answer(adopted, ["yes"], lambda answer, step: None)
