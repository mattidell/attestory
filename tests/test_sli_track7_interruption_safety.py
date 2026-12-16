"""Track 7: relationship saves that write several records survive interruption.

Plan sentence 6. Every relationship writer that appends more than one act is
interrupted after each of its acts, once with a torn last line and once with a
clean stop. The recovered log holds none of the interrupted save, so it is the
log from before the save and is not recalculated. The next ordinary save is
read from the worksheet slice.

Commit ``e4a237db`` holds the first version of these cases, which ran each
writer to a crash at every act. Against the writers before Track 7 they
failed: partial saves, three more favorable line 21 results, and a torn line
that stranded the next save. Each writer now saves with one
``ActLog.append_batch``, so the sweep runs the writer once and replays its
batch with a crash after each act.

The readiness table is in
``docs/phases/tax-concept-derivation/milestones/student-loan-deduction-completion-evidence/track7-interruption-safety.md``.
The v1 answer witness lives beside this grid.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable
from unittest import mock

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.kernel.act_log import ActLog
from packages.kernel.currency import compute_currency
from packages.kernel.findings import FindingModelError, project
from packages.tax import sli_relationship_review as review_mod
from packages.tax.loader import install_domain_scoped_supersession
from packages.tax.sli_relationship_recording import (
    RelationshipRecordingRefused,
    introduce_borrowing_reference_durably,
    record_borrowing_answer_durably,
)
import tests.test_sli_track4_support_chain as track4
import tests.test_sli_track5_worksheet_integration as t5
from tests.helpers.act_log_faults import Interrupted as _Interrupted
from tests.helpers.act_log_faults import interrupt_at, recording_saves
from tests.helpers.sli_worksheet import run_worksheet
from tests.support import act as support_act

USER = t5.USER
AT = "2026-10-03T12:00:00Z"
LOAN_COST = "tax.us.2025.sli.loan-paid-only-school-costs"


class InterruptedSaves(unittest.TestCase):
    """One test per writer: sweep every act, torn and clean."""

    def sweep(self, ws: t5.Return, save: Callable[[t5.Return], Any], *, expected: str | int,
              tag: str) -> None:
        """Interrupt ``save`` after each of its acts, recover, then save once more.

        The writer runs once, crashing while it writes its last act with a
        torn line. Its save must be exactly one ``append_batch``. That batch
        is then committed again from the same starting log with a crash after
        each act, torn and clean. Every recovery must hold none of the save.
        The recovered log is the log from before the save, so it is not run.
        The next ordinary save must then work. ``expected`` is the completed
        save's line 21: a value, or ``"blocked"``.
        """
        with ws.raw:
            before_bytes = ws.log.path.read_bytes()
            before_acts = ws.acts()
            serial, claims = ws._serial, dict(ws.claims)

            # 1. The writer itself, crashing at its last act with a torn line.
            with recording_saves(refuse_single_appends=True) as saves, \
                    interrupt_at(lambda k: k == len(saves[-1][1]) - 1, torn=True), \
                    self.assertRaises(_Interrupted):
                save(ws)
            batches = [acts for kind, acts in saves if kind == "batch"]
            self.assertEqual(len(batches), 1, "a save is one batch")
            [items] = batches
            self.assertGreater(len(items), 1, "the save wrote one act; nothing to interrupt")
            self.assertEqual(ws.acts(), before_acts)

            # 2. The same save, interrupted after each act, torn and clean.
            for after in range(len(items)):
                for torn in (True, False):
                    with self.subTest(after_acts=after, torn=torn):
                        ws.log.path.write_bytes(before_bytes)
                        with interrupt_at(lambda k: k == after, torn=torn), self.assertRaises(_Interrupted):
                            ActLog(ws.log.path.parent, ws.registry).append_batch(
                                items, expected_revision=len(before_acts))
                        recovered = ActLog(ws.log.path.parent, ws.registry).read()
                        self.assertIsNone(recovered.incomplete_tail)
                        # All or nothing: the interrupted save left none of itself.
                        self.assertEqual(recovered.acts, before_acts)

            # 3. The next ordinary save, from the recovered log (a pending file
            # from the crash may still sit beside it).
            ws.log.path.write_bytes(before_bytes)
            ws._serial, ws.claims = serial, dict(claims)
            save(ws)
            done = run_worksheet(
                ws.acts(), f"demo.run.track7.{tag}.done", subject_id=USER, neighbors=False,
            )
            if expected == "blocked":
                self.assertEqual(done.line21["disposition"], "blocked", done.line21)
            else:
                self.assertEqual(
                    (done.line21["disposition"], done.value()), ("published_value", expected), done.line21,
                )

    # -- record_submission_durably ------------------------------------------

    def test_one_save_with_both_links(self) -> None:
        # The save links the loan to its first schooling, so it also ends the
        # enrollment answer given before any schooling was named (ADR 0077
        # Part 2): completed, the line blocks until that answer is given again.
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.answer("loan", "autumn", "yes")
        ws.answer("enroll", "autumn", "yes")
        ws.common_answers("cedar")

        def save(ws: t5.Return) -> None:
            name = ws._name("both-links")
            review_mod.save_review(
                ws.log, ws.registry, ws._review(name), borrowing_ref=ws.borrowing["autumn"],
                schooling_fact_id=ws.school["autumn"], statement_fact_id=ws.statement["cedar"],
                financing_response="yes", inclusion_response="yes", actor=USER, at=AT,
                submission_id=f"demo.track7.submission.{name}", evidence_id=f"demo.evidence.track7.{name}")

        self.sweep(ws, save, expected="blocked", tag="both-links")

    @pytest.mark.live  # rule-slice case: 1.8 s per call on CI runners; runs in verify
    def test_yes_after_a_withdrawn_link(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        ws.outcome("statement-inclusion", "autumn", "cedar", "withdrawn")
        self.sweep(ws, lambda ws: ws.link("statement-inclusion", "autumn", "cedar", "yes"),
                   expected=1500, tag="yes-after-withdrawn")

    # -- answers on an affirmed link ----------------------------------------

    def test_no_on_the_statement_link(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        self.sweep(ws, lambda ws: ws.outcome("statement-inclusion", "autumn", "cedar", "no"),
                   expected="blocked", tag="inclusion-no")

    def test_no_on_the_financing_link(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        self.sweep(ws, lambda ws: ws.outcome("financing", "autumn", "autumn", "no"),
                   expected="blocked", tag="financing-no")

    def test_cannot_tell_on_the_statement_link(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        self.sweep(ws, lambda ws: ws.outcome("statement-inclusion", "autumn", "cedar", "cannot-tell"),
                   expected="blocked", tag="inclusion-cannot-tell")

    @pytest.mark.live  # slice case: 1.6 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_withdrawing_the_statement_link(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        self.sweep(ws, lambda ws: ws.outcome("statement-inclusion", "autumn", "cedar", "withdrawn"),
                   expected="blocked", tag="inclusion-withdrawn")

    def test_correcting_the_only_link_beside_old_answers(self) -> None:
        # On core v1 (combined standing), an adverse borrowing answer overrides an
        # older yes on the statement. Correcting the link keeps an adverse-linked
        # borrowing on the statement; an interruption that dropped the link would
        # leave no current link and let the older yes deduct.
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.old_answers("cedar")
        ws.answer("loan", "autumn", "no")
        ws.answer("loan", "spring", "no")
        ws.link("statement-inclusion", "autumn", "cedar")

        def save(ws: t5.Return) -> None:
            name = ws._name("correct-link")
            review_mod.correct_review_claim(
                ws.log, ws.registry, finding_id=ws.claims[("statement-inclusion", "autumn", "cedar")],
                review=ws._review(name), borrowing_ref=ws.borrowing["spring"], schooling_fact_id=None,
                statement_fact_id=ws.statement["cedar"], financing_response="unanswered",
                inclusion_response="yes", actor=USER, at=AT,
                submission_id=f"demo.track7.submission.{name}", evidence_id=f"demo.evidence.track7.{name}")

        self.sweep(ws, save, expected="blocked", tag="correct-link")

    # -- the two borrowing answers ------------------------------------------

    def test_answering_a_borrowing_question(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.link("financing", "autumn", "autumn")
        ws.link("statement-inclusion", "autumn", "cedar")
        ws.answer("loan", "autumn", "yes")
        ws.common_answers("cedar")
        self.sweep(ws, lambda ws: ws.answer("enroll", "autumn", "yes"), expected=1500, tag="answer")

    def test_correcting_a_borrowing_answer(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        answer = ws.current_finding(LOAN_COST, (("borrowing", ws.borrowing["autumn"]),))

        def save(ws: t5.Return) -> None:
            name = ws._name("correct-answer")
            review = review_mod.prepare_borrowing_answer_review(
                ws.log, ws.registry, review_id=f"demo.track7.review.{name}", shown_at=AT,
                borrowing_refs=tuple(ws.borrowing.values()))
            review_mod.correct_borrowing_answer_review(
                ws.log, ws.registry, review, finding_id=answer, borrowing_ref=ws.borrowing["autumn"],
                question="loan-paid-only-school-costs", response="no", actor=USER, at=AT,
                submission_id=f"demo.track7.submission.{name}", evidence_id=f"demo.evidence.track7.{name}")

        self.sweep(ws, save, expected="blocked", tag="correct-answer")

    def test_first_answer_in_a_v1_workspace_adopts_bundle_v2(self) -> None:
        # Carried item 1: a workspace set up before the two questions existed
        # adopts relationship bundle v2 in the same save as its first answer.
        ws = t5.Return(amounts={"cedar": 1500.0}, bundle_version="v1", neighbors=False)
        ws.link("financing", "autumn", "autumn")
        ws.link("statement-inclusion", "autumn", "cedar")
        ws.common_answers("cedar")
        # The deduction still waits for the second answer.
        self.sweep(ws, lambda ws: ws.answer("loan", "autumn", "yes"), expected="blocked", tag="v1-adopt")

    # -- the reviewed statement correction ----------------------------------

    def _correction(self, ws: t5.Return, *, scope: str, borrowing: str | None, amount: float) -> None:
        name = ws._name(f"correction-{scope}")
        finding = (ws.claims[("statement-inclusion", borrowing, "cedar")]
                   if scope in {"inclusion-removed", "inclusion-uncertain"} and borrowing else None)
        review_mod.apply_statement_correction_review(
            ws.log, ws.registry, review=ws._review(name), statement_fact_id=ws.statement["cedar"],
            scope=scope, borrowing_ref=ws.borrowing[borrowing] if borrowing else None, finding_id=finding,
            corrected_box1_total=amount, source_correction_id=f"demo.track7.correction.{name}",
            actor=USER, at=AT, submission_id=f"demo.track7.submission.{name}",
            evidence_id=f"demo.evidence.track7.{name}")

    @pytest.mark.live  # slice case: 1.1 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_amount_only_correction(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        self.sweep(ws, lambda ws: self._correction(ws, scope="amount-only", borrowing=None, amount=1000.0),
                   expected=1000, tag="amount-only")

    @pytest.mark.live  # rule-slice case: 2.1 s per call on CI runners; runs in verify
    def test_correction_adding_a_loan(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        self.sweep(ws, lambda ws: self._correction(ws, scope="inclusion-added", borrowing="spring", amount=2200.0),
                   expected="blocked", tag="inclusion-added")

    @pytest.mark.live  # rule-slice case: 3.2 s per call on CI runners; runs in verify
    def test_correction_removing_a_loan(self) -> None:
        ws = t5.Return(amounts={"cedar": 2200.0}, neighbors=False)
        ws.plain()
        ws.link("financing", "spring", "spring")
        ws.link("statement-inclusion", "spring", "cedar")
        ws.answer("loan", "spring", "yes")
        ws.answer("enroll", "spring", "yes")
        self.sweep(ws, lambda ws: self._correction(ws, scope="inclusion-removed", borrowing="autumn", amount=1500.0),
                   expected=1500, tag="inclusion-removed")

    @pytest.mark.live  # rule-slice case: 1.8 s per call on CI runners; runs in verify
    def test_correction_with_an_uncertain_loan(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, neighbors=False)
        ws.plain()
        self.sweep(ws, lambda ws: self._correction(ws, scope="inclusion-uncertain", borrowing="autumn",
                                                   amount=1400.0),
                   expected="blocked", tag="inclusion-uncertain")

    # -- the v1 answer path (carried item 2) --------------------------------

    def test_v1_no_on_the_statement_link(self) -> None:
        # The v1 path ends the affirmation and saves the answer in one write.
        ws = t5.Return(amounts={"cedar": 1500.0}, bundle_version="v1", neighbors=False)
        ws.link("financing", "autumn", "autumn")
        ws.link("statement-inclusion", "autumn", "cedar")
        ws.common_answers("cedar")
        self.sweep(ws, lambda ws: ws.outcome("statement-inclusion", "autumn", "cedar", "no"),
                   expected="blocked", tag="v1-no")


class BundleAdoption(unittest.TestCase):
    """Carried item 1: adopt relationship bundle v2 on the first borrowing answer."""

    def test_v1_history_with_an_ended_link_is_refused_with_a_reason(self) -> None:
        # v1 kept no current fact for a withdrawal, a no or a cannot-tell. Under
        # v2 those would block or keep the new path present; adopting v2 over
        # them would read them as never said. The save is refused instead.
        for outcome in ("withdrawn", "no"):
            with self.subTest(outcome=outcome):
                ws = t5.Return(amounts={"cedar": 1500.0}, bundle_version="v1", neighbors=False)
                with ws.raw:
                    ws.link("statement-inclusion", "autumn", "cedar")
                    ws.link("statement-inclusion", "spring", "cedar")
                    ws.outcome("statement-inclusion", "spring", "cedar", outcome)
                    before = ws.log.path.read_bytes()
                    with self.assertRaisesRegex(RelationshipRecordingRefused, "before relationship bundle v2"):
                        ws.answer("loan", "autumn", "yes")
                    self.assertEqual(ws.log.path.read_bytes(), before)

    def test_a_workspace_without_the_relationship_bundle_is_not_given_one(self) -> None:
        # Nothing to upgrade: a workspace that never adopted the relationship
        # vocabulary keeps refusing the borrowing questions.
        registry = install_domain_scoped_supersession(DerivationSchemas().registry)
        with tempfile.TemporaryDirectory() as raw:
            log = ActLog(Path(raw) / "workspace", registry)
            log.append(support_act(0, "bundle-adoption", {"bundle": track4._load("f1098e.bundle.json")}),
                       expected_revision=0)
            introduce_borrowing_reference_durably(log, registry, reference_id="demo.track7.borrowing",
                                                  description="Study loan", actor=USER, at=AT)
            before = log.path.read_bytes()
            with self.assertRaisesRegex(RelationshipRecordingRefused, "not adopted"):
                record_borrowing_answer_durably(
                    log, registry, question="loan-paid-only-school-costs",
                    borrowing_ref="demo.track7.borrowing", response="yes",
                    submission_id="demo.track7.submission.bare", evidence_id="demo.evidence.track7.bare",
                    actor=USER, at=AT)
            self.assertEqual(log.path.read_bytes(), before)


class NewWriteRefusalLeavesNothing(unittest.TestCase):
    """Carried item 3: a refusal by the ADR 0077 Part 5 step leaves no act."""

    def test_a_correction_refused_at_its_box1_act_writes_nothing(self) -> None:
        ws = track4.Workspace()
        with ws.raw:
            ws.link("statement-inclusion", "autumn", "cedar")
            name = ws._name("scope")
            review = ws._review(name)
            shown = review_mod._shown_statement_finding_id(review, ws.statement["cedar"])
            review_mod.save_review(
                ws.log, ws.registry, review, borrowing_ref=None, schooling_fact_id=None,
                statement_fact_id=ws.statement["cedar"], financing_response="unanswered",
                inclusion_response="unanswered", actor=USER, at=AT,
                submission_id=f"demo.track7.submission.{name}", evidence_id=f"demo.evidence.track7.{name}",
                statement_correction={"statement_fact_id": ws.statement["cedar"], "scope": "amount-only",
                                      "included_borrowings_changed": False,
                                      "source_correction_id": "demo.track7.correction.scope",
                                      "corrected_box1_total": 1300.0,
                                      "reviewed_statement_finding_id": shown})
            before = ws.log.path.read_bytes()
            # The recorder's own amount check is bypassed, so only the new-write
            # step sees that 1999 is not the amount the review bound.
            with mock.patch.object(review_mod, "_amounts_equal", return_value=True), \
                    self.assertRaisesRegex(FindingModelError, "scoped supersession violated"):
                review_mod._append_statement_source_correction_durably(
                    ws.log, ws.registry, statement_fact_id=ws.statement["cedar"], corrected_total=1999.0,
                    correction_id="demo.track7.correction.scope",
                    scope_evidence_id=f"demo.evidence.track7.{name}", actor=USER, at=AT)
            self.assertEqual(ws.log.path.read_bytes(), before)
            # The bound correction is still available and is admitted.
            review_mod._append_statement_source_correction_durably(
                ws.log, ws.registry, statement_fact_id=ws.statement["cedar"], corrected_total=1300.0,
                correction_id="demo.track7.correction.scope",
                scope_evidence_id=f"demo.evidence.track7.{name}", actor=USER, at=AT)
            state = project(ws.acts(), ws.registry)
            current = compute_currency(state).current_finding_ids
            values = [row["value"] for fid, row in state.findings.items()
                      if fid in current and row.get("fact_id") == ws.statement["cedar"]]
            self.assertEqual(values, [1300.0])


@pytest.mark.live  # rule-slice case: 2.9 s per call on CI runners; runs in verify
class NoClaimWorkspace(unittest.TestCase):
    def test_a_workspace_with_no_relationship_claims_is_unchanged(self) -> None:
        # Old answers only: written act by act through ActLog.append as before,
        # never through a batch, and line 21 is the older-method result.
        # The prefix stays unfiltered so those answers are single appends.
        ws = t5.Return(amounts={"cedar": 1500.0})
        with ws.raw, recording_saves() as saves:
            before = len(ws.acts())
            ws.old_answers("cedar")
            self.assertEqual([kind for kind, _acts in saves], ["append"] * 15, "15 single appends, no batch")
            self.assertEqual(len(ws.acts()), before + 15)
            self.assertFalse((ws.log.path.parent / "acts.jsonl.pending").exists())
            outcome = run_worksheet(ws.acts(), "demo.run.track7.no-claims", subject_id=USER, neighbors=False)
            self.assertEqual((outcome.line21["disposition"], outcome.value()), ("published_value", 1500))


if __name__ == "__main__":
    unittest.main()
