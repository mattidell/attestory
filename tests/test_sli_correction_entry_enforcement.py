"""Track 6: correction scope for a statement that already has an inclusion.

Each case uses the real recorder, a durable append, and a fresh ActLog read.
Applicability is the opt-in ``current_claim_applicability`` result. Case 6 is
the existing old-path file ``tests/test_f1098e_student_loan_interest_agi_track6.py``
and is not reimplemented here.

ADR 0077 Part 5: the recorder's ``ActLog`` carries the scoped-supersession
declaration, so ``ActLog.append`` refuses a new box 1 finding while a current
inclusion names that statement, unless it is the one bound successor. A write
the step would refuse reaches the log here only through ``_bypass``, a
test-only log over a registry without the declaration, which stands for a log
written before the step existed.
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from packages.derivation.loader import DerivationSchemas
from packages.kernel.act_log import ActLog, ActLogError
from packages.kernel.contribution import apply_contribution_batch
from packages.kernel.currency import compute_currency
from packages.kernel.facts import facts_of
from packages.kernel.findings import FindingModelError, project
from packages.tax.sli_relationship_recording import (
    STATEMENT_INCLUSION,
    RelationshipRecordingRefused,
    current_claim_applicability,
    introduce_borrowing_reference_durably,
    record_submission_durably,
)
import packages.tax.sli_relationship_recording as sli_recording
from packages.tax.sli_relationship_review import (
    _append_statement_source_correction_durably,
    answer_review_claim,
    apply_statement_correction_review,
    prepare_review,
)
import tests.test_sli_relationship_recording as track14
from tests.support import act, demo_entity

USER = "demo.user.filer"


def _affirmed_inclusion() -> tuple[tempfile.TemporaryDirectory[str], ActLog, Any, dict[str, str]]:
    """One current statement with one affirmed inclusion, through the real recorder."""
    raw, log, registry, refs = track14.OrdinaryRelationshipRecording()._workspace()
    saved = record_submission_durably(log, {
        "submission_id": "demo.track6.submission.inclusion",
        "evidence_id": "demo.evidence.track6.inclusion",
        "actor": USER,
        "at": "2026-10-02T12:00:00Z",
        "borrowing_ref": refs["borrowing"],
        "schooling_fact_id": refs["school"],
        "statement_fact_id": refs["statement"],
        "financing_response": "unanswered",
        "inclusion_response": "yes",
    }, registry)
    claim = saved["claims"]["statement-inclusion"]
    return raw, log, registry, {**refs, "inclusion_finding_id": claim["finding_id"],
                                "inclusion_fact_id": claim["fact_id"]}


def _recovered_acts(log: ActLog, registry: Any) -> tuple[dict[str, Any], ...]:
    """Reload the durable log from a fresh ActLog, then read its acts."""
    fresh = ActLog(log.path.parent, registry)
    return fresh.read().acts


def _bypass(log: ActLog) -> ActLog:
    """A test-only writer that skips the Part 5 step: no declaration on its registry."""
    return ActLog(log.path.parent, DerivationSchemas().registry, undeclared_test_log=True)


def _applicability(acts: tuple[dict[str, Any], ...], registry: Any) -> dict[str, dict[str, str]]:
    return {row["finding_id"]: row for row in current_claim_applicability(acts, registry)}


class CorrectionEntryEnforcement(unittest.TestCase):
    def test_case_3_direct_same_identity_append_is_refused_and_not_recorded(self) -> None:
        """ADR 0077 Part 5: an unscoped same-identity box-1 append is refused at ``ActLog.append``.

        The original box 1 stays current and the inclusion still applies to it.
        """
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            before = project(log.read().acts, registry)
            inclusion = before.findings[refs["inclusion_finding_id"]]
            self.assertEqual(
                facts_of(before.fact_state)[inclusion["fact_id"]].fact_type_id,
                STATEMENT_INCLUSION,
            )
            original = [
                (finding_id, finding) for finding_id, finding in before.findings.items()
                if finding_id in compute_currency(before).current_finding_ids
                and finding.get("fact_id") == refs["statement"]
            ]
            self.assertEqual(len(original), 1)
            keys = tuple(facts_of(before.fact_state)[refs["statement"]].keys)
            with self.assertRaisesRegex(FindingModelError, "scoped supersession violated"):
                track14._append_source(
                    log, registry, track14.STATEMENT_TYPE, keys, 1800.0, "track6-direct-box1",
                )
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            self.assertNotIn("demo.finding.track14.track6-direct-box1", state.findings)
            self.assertEqual(_current_box1(state, refs["statement"]), original)
            rows = _applicability(acts, registry)
            self.assertEqual(rows[refs["inclusion_finding_id"]]["applicability"], "current")

    def test_case_1_reviewed_amount_only_keeps_inclusion_and_both_amounts(self) -> None:
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            before_acts = _recovered_acts(log, registry)
            before_state = project(before_acts, registry)
            original_value = next(
                finding["value"] for finding_id, finding in before_state.findings.items()
                if finding_id in compute_currency(before_state).current_finding_ids
                and finding.get("fact_id") == refs["statement"]
            )
            _reviewed_correction(
                log, registry, refs, scope="amount-only", amount=1775.0,
                correction_id="demo.track6.amount-only", borrowing_ref=None, finding_id=None,
                suffix="amount-only",
            )
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            values = [finding["value"] for finding in state.findings.values()
                      if finding.get("fact_id") == refs["statement"]]
            current = [
                finding["value"] for finding_id, finding in state.findings.items()
                if finding_id in compute_currency(state).current_finding_ids
                and finding.get("fact_id") == refs["statement"]
            ]
            self.assertEqual(current, [1775.0])
            self.assertIn(original_value, values)
            self.assertIn(1775.0, values)
            self.assertIn(refs["inclusion_finding_id"], state.findings)
            real_predecessor = sli_recording._predecessor_statement_finding_id
            with mock.patch.object(
                sli_recording, "_predecessor_statement_finding_id", wraps=real_predecessor,
            ) as predecessor_read:
                rows = _applicability(acts, registry)
            self.assertGreaterEqual(predecessor_read.call_count, 1)
            self.assertEqual(rows[refs["inclusion_finding_id"]]["applicability"], "current")
            self.assertEqual(rows[refs["inclusion_finding_id"]]["source_fact_id"], refs["statement"])

    def test_case_2_reviewed_removal_drops_applicability_and_keeps_affirmation(self) -> None:
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            _reviewed_correction(
                log, registry, refs, scope="inclusion-removed", amount=1660.0,
                correction_id="demo.track6.removal", borrowing_ref=refs["borrowing"],
                finding_id=refs["inclusion_finding_id"], suffix="removal",
            )
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            self.assertIn(refs["inclusion_finding_id"], state.findings)
            self.assertNotIn(refs["inclusion_finding_id"], compute_currency(state).current_finding_ids)
            self.assertEqual(
                state.evidence["demo.evidence.track6.inclusion"].evidence["content"]["responses"]
                ["inclusion_response"],
                "yes",
            )
            self.assertNotIn(refs["inclusion_finding_id"], _applicability(acts, registry))

    def test_case_4_direct_append_without_claims_is_admitted(self) -> None:
        raw, log, registry, refs = track14.OrdinaryRelationshipRecording()._workspace()
        with raw:
            before = log.read().revision
            keys = tuple(facts_of(project(log.read().acts, registry).fact_state)[refs["statement"]].keys)
            fact_id = track14._append_source(
                log, registry, track14.STATEMENT_TYPE, keys, 1410.0, "track6-no-claim-box1",
            )
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            current = [
                finding for finding_id, finding in state.findings.items()
                if finding_id in compute_currency(state).current_finding_ids
                and finding.get("fact_id") == refs["statement"]
            ]
            self.assertEqual(fact_id, refs["statement"])
            self.assertGreater(log.read().revision, before)
            self.assertEqual(len(current), 1)
            self.assertEqual(current[0]["value"], 1410.0)
            self.assertEqual(_applicability(acts, registry), {})

    def test_case_5_unrelated_statement_inclusion_stays_applicable(self) -> None:
        """The touched append is refused; both inclusions stay current."""
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            other_fact = _append_other_statement(log, registry)
            other = record_submission_durably(log, {
                "submission_id": "demo.track6.submission.other-inclusion",
                "evidence_id": "demo.evidence.track6.other-inclusion",
                "actor": USER,
                "at": "2026-10-02T12:02:00Z",
                "borrowing_ref": refs["borrowing"],
                "schooling_fact_id": refs["school"],
                "statement_fact_id": other_fact,
                "financing_response": "unanswered",
                "inclusion_response": "yes",
            }, registry)
            other_id = other["claims"]["statement-inclusion"]["finding_id"]
            keys = tuple(facts_of(project(log.read().acts, registry).fact_state)[refs["statement"]].keys)
            other_before = _current_box1(project(log.read().acts, registry), other_fact)
            with self.assertRaises(FindingModelError):
                track14._append_source(
                    log, registry, track14.STATEMENT_TYPE, keys, 1800.0, "track6-direct-box1-beside-other",
                )
            acts = _recovered_acts(log, registry)
            rows = _applicability(acts, registry)
            self.assertEqual(rows[refs["inclusion_finding_id"]]["applicability"], "current")
            self.assertEqual(rows[other_id]["applicability"], "current")
            self.assertEqual(rows[other_id]["source_fact_id"], other_fact)
            self.assertEqual(_current_box1(project(acts, registry), other_fact), other_before)

    def test_case_7_reviewed_correction_after_a_refused_direct_append(self) -> None:
        """The direct append is refused; the reviewed correction admits the new amount."""
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            keys = tuple(facts_of(project(log.read().acts, registry).fact_state)[refs["statement"]].keys)
            with self.assertRaises(FindingModelError):
                track14._append_source(
                    log, registry, track14.STATEMENT_TYPE, keys, 1800.0, "track6-direct-before-review",
                )
            after_direct = _recovered_acts(log, registry)
            direct_rows = _applicability(after_direct, registry)
            self.assertEqual(direct_rows[refs["inclusion_finding_id"]]["applicability"], "current")
            _reviewed_correction(
                log, registry, refs, scope="amount-only", amount=1900.0,
                correction_id="demo.track6.restore", borrowing_ref=None, finding_id=None,
                suffix="restore",
            )
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            values = {finding["value"] for finding in state.findings.values()
                      if finding.get("fact_id") == refs["statement"]}
            self.assertEqual(values, {1250.0, 1900.0})
            rows = _applicability(acts, registry)
            self.assertEqual(rows[refs["inclusion_finding_id"]]["applicability"], "current")
            self.assertIn(refs["inclusion_finding_id"], compute_currency(state).current_finding_ids)

    def test_unreviewed_2900_citing_reviewed_1775_scope_evidence_is_not_current(self) -> None:
        """Reviewed $1,775, then an unreviewed $2,900 that cites that same scope evidence.

        The recorder refuses the second write, so the log keeps $1,775 and the
        inclusion stays current against it. A smuggle that skips the recorder is
        refused at ``ActLog.append`` and leaves no assertion. A log that already
        holds the $2,900 citation (a bypassing writer) does not report the
        inclusion current.
        """
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            scope_evidence_id = "demo.evidence.track6.reviewed-1775"
            _reviewed_correction(
                log, registry, refs, scope="amount-only", amount=1775.0,
                correction_id="demo.track1a3.reviewed-1775", borrowing_ref=None, finding_id=None,
                suffix="reviewed-1775",
            )
            reviewed_acts = _recovered_acts(log, registry)
            self.assertEqual(_current_box1_values(reviewed_acts, registry, refs["statement"]), [1775.0])
            self.assertEqual(
                _applicability(reviewed_acts, registry)[refs["inclusion_finding_id"]]["applicability"],
                "current",
            )
            revision = log.read().revision
            with self.assertRaises(RelationshipRecordingRefused):
                _append_statement_source_correction_durably(
                    log, registry, statement_fact_id=refs["statement"], corrected_total=2900.0,
                    correction_id="demo.track1a3.unreviewed-2900",
                    scope_evidence_id=scope_evidence_id, actor=USER, at="2026-10-02T12:06:00Z",
                )
            self.assertEqual(log.read().revision, revision)
            refused_acts = _recovered_acts(log, registry)
            self.assertEqual(_current_box1_values(refused_acts, registry, refs["statement"]), [1775.0])
            self.assertEqual(
                _applicability(refused_acts, registry)[refs["inclusion_finding_id"]]["applicability"],
                "current",
            )
            self.assertNotIn("demo.finding.track1a3.smuggle-2900", project(refused_acts, registry).findings)
            with self.assertRaisesRegex(FindingModelError, "scoped supersession violated"):
                _smuggle_box1_citing_scope(
                    log, registry, statement_fact_id=refs["statement"], value=2900.0,
                    label="smuggle-2900", scope_evidence_id=scope_evidence_id,
                    source_correction_id="demo.track1a3.smuggle-2900",
                )
            stepped = _recovered_acts(log, registry)
            self.assertEqual([item["kind"] for item in stepped[revision:]],
                             ["evidence-submitted", "contribution"])
            self.assertNotIn("demo.finding.track1a3.smuggle-2900", project(stepped, registry).findings)
            self.assertEqual(_current_box1_values(stepped, registry, refs["statement"]), [1775.0])
            _smuggle_box1_citing_scope(
                _bypass(log), registry, statement_fact_id=refs["statement"], value=2900.0,
                label="smuggle-2900-bypass", scope_evidence_id=scope_evidence_id,
                source_correction_id="demo.track1a3.smuggle-2900",
            )
            smuggled = _recovered_acts(log, registry)
            smuggled_state = project(smuggled, registry)
            current = _current_box1(smuggled_state, refs["statement"])
            self.assertEqual([finding["value"] for _finding_id, finding in current], [2900.0])
            self.assertIn(scope_evidence_id, current[0][1]["evidence_ids"])
            self.assertEqual(
                _applicability(smuggled, registry)[refs["inclusion_finding_id"]]["applicability"],
                "unresolved-applicability",
            )
            state = project(smuggled, registry)
            manual_rows = sli_recording._claim_applicability_from_current(
                smuggled, registry, state, compute_currency(state), facts_of(state.fact_state))
            self.assertEqual(manual_rows, current_claim_applicability(smuggled, registry))

    def test_reviewed_inclusion_uncertain_is_admitted_once_and_reuse_is_refused(self) -> None:
        """The uncertain route's own unresolved status cites the scope evidence.

        That status is not a box 1 finding, so it does not use up the scope
        evidence: the reviewed box 1 successor is admitted, through the
        recorder and through the ``ActLog.append`` step (a second inclusion on
        the statement stays current). A second box 1 finding citing the same
        evidence is still refused by the recorder and by the step.
        """
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            bundle = json.loads((Path(__file__).resolve().parents[1] / "packages/sample_data"
                                 "/student_loan_relationship_source"
                                 "/demo.tax.2025.sli-relationship-unresolved-vocabulary.v1.json")
                                .read_text("utf-8"))
            _append_act(log, act(log.read().revision, "bundle-adoption", {"bundle": bundle}))
            second_borrowing = "demo.track6.borrowing.second"
            introduce_borrowing_reference_durably(
                log, registry, reference_id=second_borrowing, description="Second borrowing",
                actor=USER, at="2026-10-02T12:00:30Z",
            )
            second = record_submission_durably(log, {
                "submission_id": "demo.track6.submission.second-inclusion",
                "evidence_id": "demo.evidence.track6.second-inclusion",
                "actor": USER, "at": "2026-10-02T12:00:40Z",
                "borrowing_ref": second_borrowing, "schooling_fact_id": refs["school"],
                "statement_fact_id": refs["statement"], "financing_response": "unanswered",
                "inclusion_response": "yes",
            }, registry)
            second_id = second["claims"]["statement-inclusion"]["finding_id"]
            scope_evidence_id = "demo.evidence.track6.uncertain"
            result = _reviewed_correction(
                log, registry, refs, scope="inclusion-uncertain", amount=1720.0,
                correction_id="demo.track6.uncertain", borrowing_ref=refs["borrowing"],
                finding_id=refs["inclusion_finding_id"], suffix="uncertain",
            )
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            self.assertEqual(_current_box1_values(acts, registry, refs["statement"]), [1720.0])
            source_id = result["source_correction"]["source_finding_id"]
            self.assertIn(scope_evidence_id, state.findings[source_id]["evidence_ids"])
            unresolved = [finding_id for finding_id, finding in state.findings.items()
                          if finding_id != source_id
                          and scope_evidence_id in (finding.get("evidence_ids") or [])]
            self.assertEqual(len(unresolved), 1)
            self.assertNotIn(refs["inclusion_finding_id"], compute_currency(state).current_finding_ids)
            self.assertEqual(_applicability(acts, registry)[second_id]["applicability"], "current")
            revision = log.read().revision
            with self.assertRaises(RelationshipRecordingRefused):
                _append_statement_source_correction_durably(
                    log, registry, statement_fact_id=refs["statement"], corrected_total=1730.0,
                    correction_id="demo.track6.uncertain-again",
                    scope_evidence_id=scope_evidence_id, actor=USER, at="2026-10-02T12:06:00Z",
                )
            self.assertEqual(log.read().revision, revision)
            with self.assertRaisesRegex(FindingModelError, "scoped supersession violated"):
                _smuggle_box1_citing_scope(
                    log, registry, statement_fact_id=refs["statement"], value=1720.0,
                    label="uncertain-reuse", scope_evidence_id=scope_evidence_id,
                    source_correction_id="demo.track6.uncertain",
                )
            after = _recovered_acts(log, registry)
            self.assertEqual(_current_box1_values(after, registry, refs["statement"]), [1720.0])
            self.assertEqual(_applicability(after, registry)[second_id]["applicability"], "current")

    def test_same_amount_reuse_of_scope_evidence_is_refused(self) -> None:
        """A second update that repeats $1,775 and cites the same evidence is refused."""
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            scope_evidence_id = "demo.evidence.track6.same-amount"
            _reviewed_correction(
                log, registry, refs, scope="amount-only", amount=1775.0,
                correction_id="demo.track1a3.same-amount-review", borrowing_ref=None,
                finding_id=None, suffix="same-amount",
            )
            revision = log.read().revision
            with self.assertRaises(RelationshipRecordingRefused):
                _append_statement_source_correction_durably(
                    log, registry, statement_fact_id=refs["statement"], corrected_total=1775.0,
                    correction_id="demo.track1a3.same-amount-again",
                    scope_evidence_id=scope_evidence_id, actor=USER, at="2026-10-02T12:06:00Z",
                )
            self.assertEqual(log.read().revision, revision)
            acts = _recovered_acts(log, registry)
            self.assertEqual(_current_box1_values(acts, registry, refs["statement"]), [1775.0])
            self.assertEqual(
                _applicability(acts, registry)[refs["inclusion_finding_id"]]["applicability"],
                "current",
            )

    def test_reviewed_correction_against_a_changed_box1_is_refused(self) -> None:
        """A review prepared against one box 1 finding is refused after that finding changes.

        Part 5 refuses the unscoped 1640 at ``ActLog.append``; the change is
        written through a bypassing writer to reach the recorder's own check.
        """
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            review = prepare_review(
                log, registry, review_id="demo.track1a3.review.stale",
                shown_at="2026-10-02T12:05:00Z", borrowing_refs=(refs["borrowing"],),
                schooling_fact_ids=(refs["school"],), statement_fact_ids=(refs["statement"],),
            )
            keys = tuple(facts_of(project(log.read().acts, registry).fact_state)[refs["statement"]].keys)
            with self.assertRaises(FindingModelError):
                track14._append_source(
                    log, registry, track14.STATEMENT_TYPE, keys, 1640.0, "track1a3-stale-box1",
                )
            # Only a bypassing writer can change box 1 under a current inclusion now.
            track14._append_source(
                _bypass(log), registry, track14.STATEMENT_TYPE, keys, 1640.0, "track1a3-stale-box1-bypass",
            )
            revision = log.read().revision
            with self.assertRaises(RelationshipRecordingRefused):
                apply_statement_correction_review(
                    log, registry, review=review, statement_fact_id=refs["statement"],
                    scope="amount-only", borrowing_ref=None, finding_id=None,
                    corrected_box1_total=1775.0, source_correction_id="demo.track1a3.stale",
                    actor=USER, at="2026-10-02T12:05:01Z",
                    submission_id="demo.track1a3.submission.stale",
                    evidence_id="demo.evidence.track1a3.stale",
                )
            self.assertEqual(log.read().revision, revision)
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            self.assertEqual(_current_box1_values(acts, registry, refs["statement"]), [1640.0])
            self.assertNotIn(1775.0, [finding["value"] for finding in state.findings.values()
                                      if finding.get("fact_id") == refs["statement"]])
            self.assertEqual(
                _applicability(acts, registry)[refs["inclusion_finding_id"]]["applicability"],
                "unresolved-applicability",
            )

    def test_scope_evidence_for_a_different_predecessor_does_not_refresh(self) -> None:
        """One citation is not enough when the finding is not the reviewed successor.

        Part 5 refuses the write at ``ActLog.append``; a bypassing writer's copy
        stays ``unresolved-applicability`` on the read side.
        """
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            before = project(log.read().acts, registry)
            original_id = next(
                finding_id for finding_id, finding in before.findings.items()
                if finding_id in compute_currency(before).current_finding_ids
                and finding.get("fact_id") == refs["statement"]
            )
            scope_evidence_id = "demo.evidence.track1a3.wrong-predecessor-scope"
            _submit_scope_evidence(
                log, evidence_id=scope_evidence_id, statement_fact_id=refs["statement"],
                reviewed_statement_finding_id="demo.finding.not-the-reviewed-box1",
                corrected_total=1888.0, correction_id="demo.track1a3.wrong-predecessor",
            )
            with self.assertRaises(FindingModelError):
                _smuggle_box1_citing_scope(
                    log, registry, statement_fact_id=refs["statement"], value=1888.0,
                    label="wrong-predecessor", scope_evidence_id=scope_evidence_id,
                    source_correction_id="demo.track1a3.wrong-predecessor",
                )
            _smuggle_box1_citing_scope(
                _bypass(log), registry, statement_fact_id=refs["statement"], value=1888.0,
                label="wrong-predecessor-bypass", scope_evidence_id=scope_evidence_id,
                source_correction_id="demo.track1a3.wrong-predecessor",
            )
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            current = _current_box1(state, refs["statement"])
            self.assertEqual(len(current), 1)
            self.assertNotEqual(current[0][0], original_id)
            self.assertEqual(current[0][1]["value"], 1888.0)
            self.assertIn(scope_evidence_id, current[0][1]["evidence_ids"])
            self.assertEqual(
                _applicability(acts, registry)[refs["inclusion_finding_id"]]["applicability"],
                "unresolved-applicability",
            )

    def test_wrong_kind_scope_evidence_does_not_refresh(self) -> None:
        """A perfect binding on the wrong evidence kind does not refresh the inclusion."""
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            before = project(log.read().acts, registry)
            original_id = next(
                finding_id for finding_id, finding in before.findings.items()
                if finding_id in compute_currency(before).current_finding_ids
                and finding.get("fact_id") == refs["statement"]
            )
            scope_evidence_id = "demo.evidence.track1a3.wrong-kind-scope"
            _submit_scope_evidence(
                log, evidence_id=scope_evidence_id, statement_fact_id=refs["statement"],
                reviewed_statement_finding_id=original_id, corrected_total=1888.0,
                correction_id="demo.track1a3.wrong-kind",
                kind="tax.other-answer",
            )
            revision = log.read().revision
            with self.assertRaises(RelationshipRecordingRefused):
                _append_statement_source_correction_durably(
                    log, registry, statement_fact_id=refs["statement"], corrected_total=1888.0,
                    correction_id="demo.track1a3.wrong-kind",
                    scope_evidence_id=scope_evidence_id, actor=USER, at="2026-10-02T12:06:00Z",
                )
            self.assertEqual(log.read().revision, revision)
            with self.assertRaises(FindingModelError):
                _smuggle_box1_citing_scope(
                    log, registry, statement_fact_id=refs["statement"], value=1888.0,
                    label="wrong-kind", scope_evidence_id=scope_evidence_id,
                    source_correction_id="demo.track1a3.wrong-kind",
                )
            _smuggle_box1_citing_scope(
                _bypass(log), registry, statement_fact_id=refs["statement"], value=1888.0,
                label="wrong-kind-bypass", scope_evidence_id=scope_evidence_id,
                source_correction_id="demo.track1a3.wrong-kind",
            )
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            current = _current_box1(state, refs["statement"])
            self.assertEqual(current[0][1]["value"], 1888.0)
            self.assertIn(scope_evidence_id, current[0][1]["evidence_ids"])
            self.assertEqual(
                _applicability(acts, registry)[refs["inclusion_finding_id"]]["applicability"],
                "unresolved-applicability",
            )

    def test_no_after_cannot_tell_write_failure_leaves_cannot_tell_current(self) -> None:
        """Replacing a current cannot-tell outcome with no is atomic on write failure.

        Exercises the ``finding_id not in current_ids`` replacement branch in
        ``sli_relationship_recording._stage_claim_answer``: a failed write
        leaves the log bytes and current ``cannot-tell`` outcome untouched and
        persists nothing of the failed ``no`` answer.
        """
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            uncertain_review = prepare_review(
                log, registry, review_id="demo.track6.review.cannot-tell-seed",
                shown_at="2026-10-02T12:10:00Z",
                borrowing_refs=(refs["borrowing"],),
                schooling_fact_ids=(refs["school"],),
                statement_fact_ids=(refs["statement"],),
            )
            uncertain = answer_review_claim(
                log, registry, finding_id=refs["inclusion_finding_id"],
                review=uncertain_review, borrowing_ref=refs["borrowing"],
                schooling_fact_id=refs["school"], statement_fact_id=refs["statement"],
                financing_response="unanswered", inclusion_response="cannot-tell",
                actor=USER, at="2026-10-02T12:10:01Z",
                submission_id="demo.track6.submission.cannot-tell-seed",
                evidence_id="demo.evidence.track6.cannot-tell-seed",
            )
            no_review = prepare_review(
                log, registry, review_id="demo.track6.review.no-after-cannot-tell",
                shown_at="2026-10-02T12:10:02Z",
                borrowing_refs=(refs["borrowing"],),
                schooling_fact_ids=(refs["school"],),
                statement_fact_ids=(refs["statement"],),
            )
            before_bytes = log.path.read_bytes()
            before_acts = _recovered_acts(log, registry)

            def fail_no_batch(items: Any, expected_revision: int) -> int:
                raise ActLogError("synthetic no-after-cannot-tell write interruption")

            with mock.patch.object(log, "append_batch", side_effect=fail_no_batch), \
                    self.assertRaisesRegex(ActLogError, "synthetic no-after-cannot-tell write interruption"):
                answer_review_claim(
                    log, registry, finding_id=refs["inclusion_finding_id"],
                    review=no_review, borrowing_ref=refs["borrowing"],
                    schooling_fact_id=refs["school"], statement_fact_id=refs["statement"],
                    financing_response="unanswered", inclusion_response="no",
                    actor=USER, at="2026-10-02T12:10:03Z",
                    submission_id="demo.track6.submission.failed-no",
                    evidence_id="demo.evidence.track6.failed-no",
                )

            self.assertEqual(log.path.read_bytes(), before_bytes)
            recovered_acts = _recovered_acts(log, registry)
            self.assertEqual(recovered_acts, before_acts)
            state = project(recovered_acts, registry)
            current_ids = compute_currency(state).current_finding_ids
            self.assertNotIn(refs["inclusion_finding_id"], current_ids)
            self.assertIn(uncertain["evidence_id"], state.evidence)
            self.assertNotIn("demo.evidence.track6.failed-no", state.evidence)
            unresolved_findings = [
                fid for fid, row in state.findings.items()
                if str(row.get("fact_id", "")).startswith(sli_recording.STATEMENT_INCLUSION_UNRESOLVED + "|")
            ]
            denied_findings = [
                fid for fid, row in state.findings.items()
                if str(row.get("fact_id", "")).startswith(sli_recording.STATEMENT_INCLUSION_DENIED + "|")
            ]
            self.assertEqual(len(unresolved_findings), 1)
            self.assertIn(unresolved_findings[0], current_ids)
            self.assertEqual(denied_findings, [])


def _reviewed_correction(log: ActLog, registry: Any, refs: dict[str, str], *, scope: str,
                         amount: float, correction_id: str, borrowing_ref: str | None,
                         finding_id: str | None, suffix: str) -> dict[str, Any]:
    review = prepare_review(
        log, registry, review_id=f"demo.track6.review.{suffix}",
        shown_at="2026-10-02T12:05:00Z", borrowing_refs=(refs["borrowing"],),
        schooling_fact_ids=(refs["school"],), statement_fact_ids=(refs["statement"],),
    )
    return apply_statement_correction_review(
        log, registry, review=review, statement_fact_id=refs["statement"], scope=scope,
        borrowing_ref=borrowing_ref, finding_id=finding_id, corrected_box1_total=amount,
        source_correction_id=correction_id, actor=USER, at="2026-10-02T12:05:01Z",
        submission_id=f"demo.track6.submission.{suffix}",
        evidence_id=f"demo.evidence.track6.{suffix}",
    )


def _current_box1(state: Any, statement_fact_id: str) -> list[tuple[str, dict[str, Any]]]:
    current_ids = compute_currency(state).current_finding_ids
    return [
        (finding_id, finding) for finding_id, finding in state.findings.items()
        if finding_id in current_ids and finding.get("fact_id") == statement_fact_id
    ]


def _current_box1_values(acts: tuple[dict[str, Any], ...], registry: Any,
                         statement_fact_id: str) -> list[Any]:
    return [finding["value"] for _finding_id, finding in _current_box1(project(acts, registry), statement_fact_id)]


def _append_act(log: ActLog, item: dict[str, Any]) -> None:
    log.append(item, expected_revision=log.read().revision)


def _submit_scope_evidence(log: ActLog, *, evidence_id: str, statement_fact_id: str,
                           reviewed_statement_finding_id: str, corrected_total: float,
                           correction_id: str,
                           kind: str = "tax.student-loan.relationship-answer") -> None:
    """Record scope evidence directly. This is not the reviewed route."""
    revision = log.read().revision
    evidence = {
        "schema": "evidence.v1", "id": evidence_id,
        "kind": kind,
        "label": "Unreviewed reuse of correction scope",
        "content": {"recognition_context": {"statement_correction": {
            "statement_fact_id": statement_fact_id,
            "scope": "amount-only",
            "source_correction_id": correction_id,
            "corrected_box1_total": corrected_total,
            "reviewed_statement_finding_id": reviewed_statement_finding_id,
            "refreshes_inclusion_applicability": True,
        }}},
    }
    _append_act(log, {
        "schema": "act.v1", "act_id": f"track1a3.scope-evidence.{evidence_id}",
        "kind": "evidence-submitted", "actor": USER, "at": "2026-10-02T12:07:00Z",
        "committed_against": revision, "payload": {"evidence": evidence},
    })


def _smuggle_box1_citing_scope(log: ActLog, registry: Any, *, statement_fact_id: str, value: float,
                               label: str, scope_evidence_id: str, source_correction_id: str) -> None:
    """Admit a box 1 finding through the kernel, then persist it.

    The tax recorder's binding check does not run. ``ActLog.append`` runs the
    ADR 0077 Part 5 step when ``log`` was built over a registry carrying the
    declaration; pass ``_bypass(log)`` to model a log written before the step.
    """
    contents = log.read()
    source_evidence_id = f"demo.evidence.track1a3.{label}"
    contribution_id = f"demo.contribution.track1a3.{label}"
    finding_id = f"demo.finding.track1a3.{label}"
    revision = contents.revision
    evidence = {
        "schema": "evidence.v1", "id": source_evidence_id,
        "kind": "tax.form-1098e-corrected-statement-source",
        "label": "Smuggled Form 1098-E box-1 source",
        "content": {"source_correction_id": source_correction_id},
    }
    evidence_act = {
        "schema": "act.v1", "act_id": f"track1a3.smuggle.evidence.{label}",
        "kind": "evidence-submitted", "actor": USER, "at": "2026-10-02T12:08:00Z",
        "committed_against": revision, "payload": {"evidence": evidence},
    }
    contribution_act = {
        "schema": "act.v1", "act_id": f"track1a3.smuggle.contribution.{label}",
        "kind": "contribution", "actor": USER, "at": "2026-10-02T12:08:01Z",
        "committed_against": revision + 1,
        "payload": {"contribution": {
            "schema": "contribution.v1", "id": contribution_id, "evidence_id": source_evidence_id,
            "content": {"mode": "manual-entry", "source": "corrected-form-1098e"},
        }},
    }
    assertion = {
        "schema": "act.v1", "act_id": f"track1a3.smuggle.assertion.{label}",
        "kind": "assertion", "actor": USER, "at": "2026-10-02T12:08:02Z",
        "committed_against": revision + 2,
        "payload": {"finding": {
            "schema": "finding.v1", "id": finding_id, "fact_id": statement_fact_id,
            "value": value, "basis": "attested",
            "evidence_ids": [source_evidence_id, scope_evidence_id],
            "contribution_id": contribution_id,
        }},
    }
    staged = list(contents.acts) + [evidence_act]
    base = project(tuple(staged), registry)
    admitted = apply_contribution_batch(
        base, contribution_act=contribution_act, successor_acts=[assertion], registry=registry,
        record_id=f"track1a3.smuggle.record.{label}",
    )
    if admitted.terminal_record["phase"] != "completed":
        raise AssertionError(admitted.terminal_record)
    for item in (evidence_act, contribution_act, assertion):
        _append_act(log, item)


def _append_other_statement(log: ActLog, registry: Any) -> str:
    lender = "demo.track6.lender.other"
    statement = "demo.track6.statement.other"
    for identity, label, kind in (
        (lender, "Other Servicing", "tax.us.student-loan-lender"),
        (statement, "Other 2025 Form 1098-E", "tax.us.1098e-statement"),
    ):
        revision = log.read().revision
        log.append(act(revision, "entity-introduced", {"entity": demo_entity(identity, label, kind)}),
                   expected_revision=revision)
    return track14._append_source(
        log, registry, track14.STATEMENT_TYPE,
        (("lender", lender), ("statement", statement), ("tax-year", "2025")),
        900.0, "track6-other-statement",
    )


class ApplicabilityProjectionReuse(unittest.TestCase):
    def _legacy_acts(self, acts: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
        legacy = copy.deepcopy(acts)
        for item in legacy:
            payload = item.get("payload")
            evidence = payload.get("evidence") if isinstance(payload, dict) else None
            if not isinstance(evidence, dict) or evidence.get("id") != "demo.evidence.track6.inclusion":
                continue
            content = evidence.get("content")
            if isinstance(content, dict):
                content.pop("confirmed_statement_finding_id", None)
        return tuple(legacy)

    def test_manual_current_inputs_match_public_cold_rows_and_cold_projects_freshly(self) -> None:
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            acts = _recovered_acts(log, registry)
            state = project(acts, registry)
            currency = compute_currency(state)
            lattice = facts_of(state.fact_state)
            supplied_rows = sli_recording._claim_applicability_from_current(
                acts, registry, state, currency, lattice)
            real_current = sli_recording._current
            real_facts = facts_of
            with mock.patch.object(sli_recording, "_current", wraps=real_current) as current_read, \
                    mock.patch.object(sli_recording, "facts_of", wraps=real_facts) as cold_lattice:
                cold_rows = current_claim_applicability(acts, registry)
            self.assertEqual(current_read.call_count, 1)
            self.assertEqual(cold_lattice.call_count, 1)
            self.assertEqual(supplied_rows, cold_rows)
            self.assertEqual(supplied_rows, [{
                "finding_id": refs["inclusion_finding_id"],
                "relationship_type": STATEMENT_INCLUSION,
                "source_fact_id": refs["statement"],
                "applicability": "current",
            }])

    def test_legacy_missing_confirmation_uses_admission_prefix_without_retargeting(self) -> None:
        raw, log, registry, refs = _affirmed_inclusion()
        with raw:
            legacy_before = self._legacy_acts(_recovered_acts(log, registry))
            state_before = project(legacy_before, registry)
            currency_before = compute_currency(state_before)
            real_admission = sli_recording._confirmed_statement_finding_at_admission
            with mock.patch.object(
                sli_recording, "_confirmed_statement_finding_at_admission", wraps=real_admission,
            ) as admission_read:
                before_rows = sli_recording._claim_applicability_from_current(
                    legacy_before, registry, state_before, currency_before,
                    facts_of(state_before.fact_state))
            self.assertEqual(admission_read.call_count, 1)
            before_row = next(row for row in before_rows if row["finding_id"] == refs["inclusion_finding_id"])
            self.assertEqual(before_row["applicability"], "current")
            keys = tuple(facts_of(state_before.fact_state)[refs["statement"]].keys)
            track14._append_source(
                _bypass(log), registry, track14.STATEMENT_TYPE, keys, 1800.0,
                "track6-legacy-unscoped-box1",
            )
            legacy_after = self._legacy_acts(_recovered_acts(log, registry))
            state_after = project(legacy_after, registry)
            currency_after = compute_currency(state_after)
            with mock.patch.object(
                sli_recording, "_confirmed_statement_finding_at_admission", wraps=real_admission,
            ) as admission_read:
                after_rows = sli_recording._claim_applicability_from_current(
                    legacy_after, registry, state_after, currency_after,
                    facts_of(state_after.fact_state))
            self.assertEqual(admission_read.call_count, 1)
            after_row = next(row for row in after_rows if row["finding_id"] == refs["inclusion_finding_id"])
            self.assertEqual(after_row["source_fact_id"], refs["statement"])
            self.assertEqual(after_row["applicability"], "unresolved-applicability")


if __name__ == "__main__":
    unittest.main()
