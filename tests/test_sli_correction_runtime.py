"""The correction runtime's contracts, below the coordinator and the page.

Choices, the resolver, holding and confirming a review, the three honest
outcomes, recovery by token, retry and the redacted refusals. Every
calculation goes through the runtime's ``coordinate_run`` seam: the slice
(``SliceCalculation``) where a result is needed, a refusal or an exception
where the check is about what happens when calculating fails. The real
coordinator path is the live witness
``tests/test_sli_correction_session.py::CorrectionSessionWitness::test_outcome_routes``.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import packages.derivation.correction_session as correction_session_mod
from tests.helpers import sli_recording as T4

import pytest
from packages.derivation.correction_session import (
    CorrectionRuntime,
    CorrectionSessionError,
    SCOPE_USER,
    STATE_DESCRIPTIONS,
    STATE_HISTORICAL,
    STATE_SEED_LOGS,
    build_correction_surface,
    enumerate_choices,
    load_seed_acts,
    resolve_correction_surface,
    resolve_displayed_answer_to_target,
)
from packages.derivation.live import LiveCoordinatorOutcome
from packages.tax import sli_relationship_review as review_mod
from packages.tax.sli_relationship_recording import RelationshipRecordingRefused
from tests.helpers.correction_runtime import (
    AUTUMN_PERIOD,
    BIRCH,
    CEDAR,
    REPO,
    SPRING_PERIOD,
    RefusedCalculation,
    SliceCalculation,
    assert_redacted,
    assert_refusal_text_absent,
    choice_on,
    correction_evidence,
    opened_runtime,
    row_for,
    session_workspace,
    small_runtime,
    twin_runtime,
    withdraw_financing,
)

# Opens a committed seed and calculates it on the worksheet slice (both runners and
# the presentation model): 2 to 4.5 s a call under xdist, over the fast-lane budget.
SEEDED = pytest.mark.live


class _Opened(unittest.TestCase):
    """A base-seed runtime opened in a temporary directory."""

    def open(self, state: str = "base") -> tuple[CorrectionRuntime, SliceCalculation]:
        directory = TemporaryDirectory(prefix="demo-correction-runtime-")
        self.addCleanup(directory.cleanup)
        return opened_runtime(Path(directory.name), state)

    def small(self, seed_acts: Any, **kwargs: Any) -> CorrectionRuntime:
        directory = TemporaryDirectory(prefix="demo-correction-small-")
        self.addCleanup(directory.cleanup)
        return small_runtime(Path(directory.name), seed_acts, **kwargs)

    def twins(self, label_a: str, label_b: str) -> tuple[CorrectionRuntime, str]:
        directory = TemporaryDirectory(prefix="demo-correction-twins-")
        self.addCleanup(directory.cleanup)
        return twin_runtime(Path(directory.name), label_a, label_b)


class ChoicesEnumeration(unittest.TestCase):
    """Dedup by finding id, across both saved row shapes."""

    def test_shared_borrowing_two_forms_is_one_choice(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.link("statement-inclusion", "autumn", "birch")
            ws.answer("loan", "autumn", "yes")
            ws.answer("enroll", "autumn", "yes")
            acts = ws.acts()
            finding_id = ws.current_finding(T4.LOAN, (("borrowing", ws.borrowing["autumn"]),))
            presentation = {"line21Explanation": {"rows": [
                {"statementLabel": {"lender": "Cedar Servicing", "statement": "2025 Form 1098-E from Cedar"},
                 "basis": {"answers": [{"findingId": finding_id, "factType": T4.LOAN, "response": "yes"}]}},
                {"statementLabel": {"lender": "Birch Servicing", "statement": "2025 Form 1098-E from Birch"},
                 "account": {"said": {"current": [
                     {"findingId": finding_id, "factType": T4.LOAN, "response": "yes"}]}}},
            ]}}
            choices = enumerate_choices(presentation, acts, ws.registry)
            self.assertEqual(len(choices), 1)
            [entry] = list(choices.values())
            self.assertEqual(entry["finding_id"], finding_id)
            forms = {f["lender"] for f in entry["forms"]}
            self.assertEqual(forms, {"Cedar Servicing", "Birch Servicing"})

    def test_two_distinct_borrowings_stay_two_choices(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()  # autumn/autumn/cedar
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            acts = ws.acts()
            autumn_id = ws.current_finding(T4.LOAN, (("borrowing", ws.borrowing["autumn"]),))
            spring_id = ws.current_finding(T4.LOAN, (("borrowing", ws.borrowing["spring"]),))
            presentation = {"line21Explanation": {"rows": [
                {"statementLabel": {"lender": "Cedar Servicing"},
                 "basis": {"answers": [{"findingId": autumn_id, "factType": T4.LOAN, "response": "yes"}]}},
                {"statementLabel": {"lender": "Birch Servicing"},
                 "basis": {"answers": [{"findingId": spring_id, "factType": T4.LOAN, "response": "yes"}]}},
            ]}}
            choices = enumerate_choices(presentation, acts, ws.registry)
            self.assertEqual(set(choices), {autumn_id, spring_id})

    def test_empty_presentation_yields_no_choices(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            acts = ws.acts()
        choices = enumerate_choices({"line21Explanation": {"rows": []}}, acts, ws.registry)
        self.assertEqual(choices, {})


class ResolveOutcomes(unittest.TestCase):
    """The resolver's four outcomes: current, superseded, no-target, not-a-target."""

    def test_current(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()
            acts = ws.acts()
            answer_id = ws.current_finding(T4.LOAN, (("borrowing", ws.borrowing["autumn"]),))
            result = resolve_displayed_answer_to_target(acts, ws.registry, answer_id)
            self.assertEqual(result["status"], "current")
            self.assertEqual(result["finding_id"], answer_id)
            self.assertEqual(result["borrowing_ref"], ws.borrowing["autumn"])

    def test_superseded_names_the_current_one(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()
            answer_id = ws.current_finding(T4.LOAN, (("borrowing", ws.borrowing["autumn"]),))
            review = review_mod.prepare_borrowing_answer_review(
                ws.log, ws.registry, review_id="demo.test.review.superseded",
                shown_at="2026-10-09T00:00:00Z", borrowing_refs=(ws.borrowing["autumn"],))
            corrected = review_mod.correct_borrowing_answer_review(
                ws.log, ws.registry, review, finding_id=answer_id, borrowing_ref=ws.borrowing["autumn"],
                question="loan-paid-only-school-costs", response="no", actor=T4.USER,
                at="2026-10-09T00:00:01Z", submission_id="demo.test.submission.superseded",
                evidence_id="demo.evidence.test.superseded")
            acts = ws.acts()
            result = resolve_displayed_answer_to_target(acts, ws.registry, answer_id)
            self.assertEqual(result["status"], "superseded")
            self.assertEqual(result["current_finding_id"], corrected["finding_id"])
            self.assertNotEqual(result["current_finding_id"], answer_id)

    def test_no_target_after_withdrawal(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()
            answer_id = ws.current_finding(T4.LOAN, (("borrowing", ws.borrowing["autumn"]),))
            review_mod.withdraw_borrowing_answer_review(
                ws.log, ws.registry, finding_id=answer_id, actor=T4.USER, at="2026-10-09T00:00:02Z")
            acts = ws.acts()
            result = resolve_displayed_answer_to_target(acts, ws.registry, answer_id)
            self.assertEqual(result["status"], "no-target")

    def test_box_witness_is_not_a_target(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()
            box1_id = ws.current_finding(T4.BOX1, ws.statement_keys["cedar"])
            acts = ws.acts()
            result = resolve_displayed_answer_to_target(acts, ws.registry, box1_id)
            self.assertEqual(result["status"], "not-a-target")


class Cancel(unittest.TestCase):
    def test_cancel_leaves_log_revision_unchanged(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()
            before_revision = ws.log.read().revision
            review_mod.prepare_borrowing_answer_review(
                ws.log, ws.registry, review_id="demo.test.review.cancel",
                shown_at="2026-10-09T00:00:00Z", borrowing_refs=(ws.borrowing["autumn"],))
            after_revision = ws.log.read().revision
            self.assertEqual(before_revision, after_revision)


class SurfaceArtifact(unittest.TestCase):
    def test_resolves_and_serves_bytes_equal_to_manifest_entry(self) -> None:
        resolved = resolve_correction_surface(REPO)
        self.assertEqual(resolved.entry_count, 1)
        with TemporaryDirectory(prefix="sli-correction-surface-") as tmp:
            dist = build_correction_surface(session_workspace(Path(tmp)), repo_root=REPO)
            entrypoint = dist / resolved.manifest["entrypoint_html"]
            self.assertTrue(entrypoint.is_file())
            self.assertEqual(
                entrypoint.read_bytes(),
                (resolved.content_dir / resolved.manifest["entrypoint_html"]).read_bytes())


class Neighbor(unittest.TestCase):
    """``prepare_review``'s cards are unchanged."""

    def test_prepare_review_cards_still_carry_no_clues(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()
            review = review_mod.prepare_review(
                ws.log, ws.registry, review_id="demo.test.review.neighbor",
                shown_at="2026-10-09T00:00:00Z", borrowing_refs=tuple(ws.borrowing.values()),
                schooling_fact_ids=tuple(ws.school.values()), statement_fact_ids=tuple(ws.statement.values()))
            for card in review["borrowing_choices"]:
                self.assertEqual(card["recognition_clues"], [])


@SEEDED
class Distinguishability(_Opened):
    """A choice that looks the same as another current borrowing is refused.

    ``choose`` reviews only the chosen borrowing, so the rule must compare it
    with every current borrowing in the workspace. Labels are compared as
    the page shows them: whitespace runs collapsed, ends trimmed, case kept.
    """

    def test_an_identical_unrelated_twin_refuses_redacted_and_writes_nothing(self) -> None:
        runtime, finding_id = self.twins("Sprout study loan", "Sprout study loan")
        before = runtime._log.read().revision
        chosen = runtime.choose(finding_id)
        self.assertEqual(chosen["status"], "indistinguishable")
        self.assertNotIn("token", chosen)
        self.assertEqual(chosen["reason"], correction_session_mod._REFUSAL_INDISTINGUISHABLE)
        assert_redacted(self, chosen["reason"])
        self.assertEqual(runtime._log.read().revision, before)

    def test_whitespace_only_label_difference_refuses(self) -> None:
        runtime, finding_id = self.twins("Sprout study loan", "Sprout  study loan")
        before = runtime._log.read().revision
        self.assertEqual(runtime.choose(finding_id)["status"], "indistinguishable")
        self.assertEqual(runtime._log.read().revision, before)

    def test_case_difference_alone_stays_distinguishable(self) -> None:
        runtime, finding_id = self.twins("Sprout study loan", "sprout study loan")
        self.assertEqual(runtime.choose(finding_id)["status"], "current")


_INCLUSION_PHRASES = {
    "affirmed": "included", "denied": "not included",
    "withdrawn": "inclusion withdrawn", "unresolved": "inclusion not yet known",
}
_FINANCING_PHRASES = {
    "affirmed": "financed", "denied": "did not finance",
    "withdrawn": "financing withdrawn for", "unresolved": "financing not yet known for",
}
_OUTCOME_RESPONSE = {"denied": "no", "unresolved": "cannot-tell"}  # "withdrawn" is a withdraw, not an answer


def _one_relationship_workspace(kind: str, outcome_name: str) -> dict[str, Any]:
    """One borrowing ('autumn'), one ``kind`` relationship at ``outcome_name``
    and a loan-cost 'yes' answer. Carries the relationship claim's finding id
    so a later step can change its outcome in place."""
    ws = T4.Workspace()
    with ws.raw:
        target = "autumn" if kind == "financing" else "cedar"
        ws.link(kind, "autumn", target)
        if outcome_name != "affirmed":
            response = "withdrawn" if outcome_name == "withdrawn" else _OUTCOME_RESPONSE[outcome_name]
            ws.outcome(kind, "autumn", target, response)
        ws.answer("loan", "autumn", "yes")
        loan_finding_id = ws.current_finding(T4.LOAN, (("borrowing", ws.borrowing["autumn"]),))
        return {
            "acts": ws.acts(), "borrowing_ref": ws.borrowing["autumn"],
            "schooling_fact_id": ws.school["autumn"], "statement_fact_id": ws.statement["cedar"],
            "loan_finding_id": loan_finding_id, "claim_finding_id": ws.claims.get((kind, "autumn", target)),
        }


def _mutate_relationship_outcome(runtime: CorrectionRuntime, *, kind: str, seed: dict[str, Any],
                                 new_outcome: str, serial: int) -> None:
    """Change the one relationship ``seed`` carries to ``new_outcome``,
    against the log the runtime already holds a review against."""
    finding_id = seed["claim_finding_id"]
    if new_outcome == "withdrawn":
        review_mod.withdraw_review_claim(
            runtime._log, runtime.registry, finding_id=finding_id, actor=SCOPE_USER,
            at=f"2026-10-09T00:10:{serial:02d}Z")
        return
    response = _OUTCOME_RESPONSE[new_outcome]
    financing = kind == "financing"
    review = review_mod.prepare_review(
        runtime._log, runtime.registry, review_id=f"demo.correction.test.matrix.review.{serial}",
        shown_at=f"2026-10-09T00:11:{serial:02d}Z", borrowing_refs=(seed["borrowing_ref"],),
        schooling_fact_ids=(seed["schooling_fact_id"],) if financing else (),
        statement_fact_ids=(seed["statement_fact_id"],) if not financing else ())
    review_mod.answer_review_claim(
        runtime._log, runtime.registry, finding_id=finding_id, review=review,
        borrowing_ref=seed["borrowing_ref"],
        schooling_fact_id=seed["schooling_fact_id"] if financing else None,
        statement_fact_id=seed["statement_fact_id"] if not financing else None,
        financing_response=response if financing else "unanswered",
        inclusion_response=response if not financing else "unanswered",
        actor=SCOPE_USER, at=f"2026-10-09T00:12:{serial:02d}Z",
        submission_id=f"demo.correction.test.matrix.submission.{serial}",
        evidence_id=f"demo.evidence.correction.test.matrix.{serial}")


class RelationshipMeaning(_Opened):
    """Each relationship outcome has its own plain words in the clues, and a
    change after the review was shown refuses the confirmation."""

    @pytest.mark.live  # rule-slice case: 3.7 s per call on CI runners; runs in verify
    def test_every_outcome_shows_its_own_plain_word_phrase(self) -> None:
        cases = ([("statement-inclusion", name, phrase) for name, phrase in _INCLUSION_PHRASES.items()]
                 + [("financing", name, phrase) for name, phrase in _FINANCING_PHRASES.items()])
        for kind, outcome_name, phrase in cases:
            with self.subTest(kind=kind, outcome=outcome_name):
                seed = _one_relationship_workspace(kind, outcome_name)
                chosen = self.small(seed["acts"]).choose(seed["loan_finding_id"])
                self.assertEqual(chosen.get("status"), "current")
                self.assertIn(phrase, " ".join(chosen["confirmation"]["recognition_clues"]))

    @pytest.mark.live  # rule-slice case: 2.5 s per call on CI runners; runs in verify
    def test_outcome_change_after_prepare_refuses_without_writing(self) -> None:
        cases = [(kind, outcome) for kind in ("statement-inclusion", "financing")
                 for outcome in ("denied", "unresolved", "withdrawn")]
        for serial, (kind, new_outcome) in enumerate(cases):
            with self.subTest(kind=kind, new_outcome=new_outcome):
                seed = _one_relationship_workspace(kind, "affirmed")
                runtime = self.small(seed["acts"])
                chosen = runtime.choose(seed["loan_finding_id"])
                self.assertEqual(chosen.get("status"), "current")
                _mutate_relationship_outcome(runtime, kind=kind, seed=seed,
                                             new_outcome=new_outcome, serial=serial)
                revision_before_confirm = runtime._log.read().revision
                result = runtime.confirm(chosen["token"], "no")
                self.assertEqual(result.get("outcome"), "not-saved")
                self.assertEqual(runtime._log.read().revision, revision_before_confirm)

    def test_saved_choices_shown_carries_the_outcome_phrase(self) -> None:
        for kind, phrase in (("statement-inclusion", "included"), ("financing", "financed")):
            with self.subTest(kind=kind):
                seed = _one_relationship_workspace(kind, "affirmed")
                runtime = self.small(seed["acts"])
                chosen = runtime.choose(seed["loan_finding_id"])
                self.assertEqual(chosen.get("status"), "current")
                result = runtime.confirm(chosen["token"], "no")
                self.assertEqual(result.get("outcome"), "saved-not-calculated")
                [evidence_act] = correction_evidence(runtime._log.read().acts)
                content = evidence_act["payload"]["evidence"]["content"]
                [card] = content["recognition_context"]["choices_shown"]["borrowing_choices"]
                self.assertIn(phrase, " ".join(card["recognition_clues"]))

    @SEEDED
    def test_financing_withdrawn_after_the_review_is_shown_is_not_saved(self) -> None:
        runtime, _calculation = self.open()
        cedar = choice_on(runtime.state()["choices"], CEDAR)
        chosen = runtime.choose(cedar["finding_id"])
        self.assertEqual(chosen["status"], "current")
        self.assertIn("financed", " ".join(chosen["confirmation"]["recognition_clues"]))
        withdraw_financing(runtime, cedar["borrowing_ref"], AUTUMN_PERIOD)
        revision = runtime._log.read().revision

        result = runtime.confirm(chosen["token"], "no")
        self.assertEqual(result["outcome"], "not-saved")
        self.assertEqual(result["reason"], correction_session_mod._REFUSAL_SHOWN_CHANGED)
        assert_redacted(self, result["reason"])
        self.assertEqual(runtime._log.read().revision, revision)
        self.assertEqual(correction_evidence(runtime._log.read().acts), [])


class RedactedRefusal(unittest.TestCase):
    def test_an_unclassified_recorder_refusal_reports_only_the_fixed_sentence(self) -> None:
        # The recorder's own terminal record can carry act, finding and
        # contribution identities. Whatever it says, the person sees one of
        # the declared sentences. The confirm path that calls this is
        # RelationshipMeaning.test_financing_withdrawn_after_the_review_is_shown_is_not_saved.
        refusal = RelationshipRecordingRefused(
            "contribution failed: {'record_id': 'sli.borrowing-answer.record.forced', "
            "'contribution_id': 'demo.contribution.forced', 'stop_reason': 'validation-failed'}")
        reason = correction_session_mod._classify_refusal(refusal)
        self.assertEqual(reason, correction_session_mod._REFUSAL_OTHER)
        assert_redacted(self, reason)


@SEEDED
class HonestOutcomes(_Opened):
    """Everything after the durable save reports saved-not-calculated with
    both ids. A token is consumed at save; a second confirm replays the
    recorded outcome and never saves again."""

    def _chosen(self) -> tuple[CorrectionRuntime, str]:
        runtime, _calculation = self.open()
        chosen = runtime.choose(choice_on(runtime.state()["choices"], CEDAR)["finding_id"])
        self.assertEqual(chosen["status"], "current")
        return runtime, chosen["token"]

    def _assert_saved_not_calculated(self, runtime: CorrectionRuntime, result: dict[str, Any]) -> None:
        self.assertEqual(result["outcome"], "saved-not-calculated")
        self.assertIsNotNone(result["predecessor_finding_id"])
        self.assertIsNotNone(result["successor_finding_id"])
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)

    def test_calculation_refusal_reports_saved_not_calculated(self) -> None:
        runtime, token = self._chosen()
        runtime.coordinate_run = RefusedCalculation()
        result = runtime.confirm(token, "no")
        self._assert_saved_not_calculated(runtime, result)
        assert_refusal_text_absent(self, result)

    def test_exception_while_calculating_reports_saved_not_calculated(self) -> None:
        runtime, token = self._chosen()

        def explode(*_args: Any, **_kwargs: Any) -> LiveCoordinatorOutcome:
            raise RuntimeError("demo recalculation failure")

        runtime.coordinate_run = explode
        result = runtime.confirm(token, "no")
        self._assert_saved_not_calculated(runtime, result)
        self.assertNotIn("demo recalculation failure", repr(result))

    def test_unreadable_result_reports_saved_not_calculated(self) -> None:
        runtime, token = self._chosen()
        missing = Path(runtime._repo_root) / "does-not-exist" / "presentation.json"

        def unreadable(*_args: Any, run_id: str, **_kwargs: Any) -> LiveCoordinatorOutcome:
            return LiveCoordinatorOutcome(refusal=None, output_path=missing, run_id=run_id,
                                          presentation_path=missing)

        runtime.coordinate_run = unreadable
        self._assert_saved_not_calculated(runtime, runtime.confirm(token, "no"))

    def test_second_confirm_on_same_token_returns_recorded_outcome(self) -> None:
        runtime, token = self._chosen()
        first = runtime.confirm(token, "no")
        self.assertEqual(first["outcome"], "saved-and-calculated")
        revision_after_first = runtime._log.read().revision

        second = runtime.confirm(token, "no")
        self.assertEqual(second["outcome"], first["outcome"])
        self.assertEqual(second["predecessor_finding_id"], first["predecessor_finding_id"])
        self.assertEqual(second["successor_finding_id"], first["successor_finding_id"])
        self.assertTrue(second["already_used"])
        self.assertEqual(runtime._log.read().revision, revision_after_first)
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)


@SEEDED
class Retry(_Opened):
    def test_retry_writes_no_act_and_recovers_the_saved_correction(self) -> None:
        runtime, calculation = self.open()
        cedar = choice_on(runtime.state()["choices"], CEDAR)
        token = runtime.choose(cedar["finding_id"])["token"]
        runtime.coordinate_run = RefusedCalculation(calculation, times=1)

        first = runtime.confirm(token, "no")
        self.assertEqual(first["outcome"], "saved-not-calculated")
        assert_refusal_text_absent(self, first)
        after_save = runtime._log.read()

        retried = runtime.retry(token)
        self.assertEqual(retried["outcome"], "saved-and-calculated")
        self.assertEqual(retried["predecessor_finding_id"], first["predecessor_finding_id"])
        self.assertEqual(retried["successor_finding_id"], first["successor_finding_id"])
        # The recalculated result is the one saved correction.
        cedar_row = row_for(retried["line21_rows"], "Cedar Servicing")
        [current] = [item for item in cedar_row["account"]["said"]["current"]
                     if item["factType"] == correction_session_mod.LOAN_COST_FACT_TYPE]
        self.assertEqual(current["findingId"], first["successor_finding_id"])
        self.assertEqual(current["response"], "no")
        self.assertIn(first["predecessor_finding_id"],
                      {item["findingId"] for item in cedar_row["account"]["said"]["history"]})
        # The calculation saw the log as it was right after the save.
        self.assertEqual(calculation.calls[-1]["workspace_revision"], after_save.revision)
        self.assertEqual(runtime._log.read().acts, after_save.acts)

        # Retrying again recalculates the same correction and writes nothing.
        runtime.coordinate_run = RefusedCalculation()
        again = runtime.retry(token)
        self.assertEqual(again["outcome"], "saved-not-calculated")
        self.assertEqual(again["successor_finding_id"], first["successor_finding_id"])
        self.assertEqual(runtime._log.read().acts, after_save.acts)

    def test_retry_before_any_correction_refuses(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()
            acts = ws.acts()
        runtime = self.small(acts)
        with self.assertRaises(CorrectionSessionError):
            runtime.retry("not-a-token")

    def test_retry_is_token_bound_and_a_superseded_correction_is_refused(self) -> None:
        runtime, calculation = self.open()
        cedar = choice_on(runtime.state()["choices"], CEDAR)
        refused = RefusedCalculation()
        runtime.coordinate_run = refused
        first_token = runtime.choose(cedar["finding_id"])["token"]
        first = runtime.confirm(first_token, "no")
        self.assertEqual(first["outcome"], "saved-not-calculated")
        second_chosen = runtime.choose(cedar["finding_id"])
        self.assertEqual(second_chosen["status"], "superseded")
        second_token = second_chosen["token"]
        second = runtime.confirm(second_token, "yes")
        self.assertEqual(second["outcome"], "saved-not-calculated")
        self.assertNotEqual(first["successor_finding_id"], second["successor_finding_id"])

        acts_after = runtime._log.read().acts
        calls = refused.calls
        retried_first = runtime.retry(first_token)
        self.assertEqual(refused.calls, calls)  # nothing ran
        self.assertEqual(retried_first["outcome"], "refused")
        self.assertEqual(retried_first["reason"], correction_session_mod._RETRY_NOT_CURRENT)
        assert_redacted(self, retried_first["reason"])
        self.assertEqual(runtime._log.read().acts, acts_after)
        self.assertEqual(len(correction_evidence(acts_after)), 2)
        still = runtime.outcome(first_token)
        self.assertEqual(still["outcome"], "saved-not-calculated")
        self.assertEqual(still["successor_finding_id"], first["successor_finding_id"])

        # The current correction's own token recalculates only that one and
        # replaces only its own recorded outcome.
        runtime.coordinate_run = calculation
        retried = runtime.retry(second_token)
        self.assertEqual(retried["outcome"], "saved-and-calculated")
        self.assertEqual(retried["successor_finding_id"], second["successor_finding_id"])
        self.assertEqual(runtime._log.read().acts, acts_after)
        updated = runtime.outcome(second_token)
        self.assertEqual(updated["outcome"], "saved-and-calculated")
        self.assertEqual(updated["line21_rows"], retried["line21_rows"])
        self.assertTrue(updated["recovered"])


@SEEDED
class Recovery(_Opened):
    """An outcome is recovered only by its own correction's token.
    ``state()`` keeps serving the opening result throughout."""

    def _opening(self) -> tuple[CorrectionRuntime, SliceCalculation, Path, bytes]:
        runtime, calculation = self.open()
        [opening] = list(calculation.outputs.iterdir())
        return runtime, calculation, opening, opening.read_bytes()

    def _assert_opening_kept(self, runtime: CorrectionRuntime, opening: Path, before: bytes) -> None:
        self.assertEqual(runtime.state()["line21_value"], 2300)
        self.assertEqual(opening.read_bytes(), before)

    def test_calculated_outcome_is_recovered_by_its_own_token(self) -> None:
        runtime, _calculation, opening, before = self._opening()
        choices = runtime.state()["choices"]
        cedar, birch = choice_on(choices, CEDAR), choice_on(choices, BIRCH)
        token = runtime.choose(cedar["finding_id"])["token"]
        result = runtime.confirm(token, "no")
        self.assertEqual(result["outcome"], "saved-and-calculated")
        self.assertIsNone(result["line21_value"])
        self.assertNotIn("recovered", result)

        recovered = runtime.outcome(token)
        self.assertEqual(recovered["outcome"], "saved-and-calculated")
        self.assertTrue(recovered["recovered"])
        self.assertEqual(recovered["predecessor_finding_id"], result["predecessor_finding_id"])
        self.assertEqual(recovered["successor_finding_id"], result["successor_finding_id"])
        self.assertEqual(recovered["line21_rows"], result["line21_rows"])
        self.assertIsNone(recovered["line21_value"])
        self.assertNotIn("already_used", recovered)
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)
        self._assert_opening_kept(runtime, opening, before)

    def test_a_second_token_refused_before_saving_keeps_its_own_outcome(self) -> None:
        runtime, _calculation, opening, before = self._opening()
        choices = runtime.state()["choices"]
        cedar, birch = choice_on(choices, CEDAR), choice_on(choices, BIRCH)
        token = runtime.choose(cedar["finding_id"])["token"]
        runtime.coordinate_run = RefusedCalculation()
        result = runtime.confirm(token, "no")
        self.assertEqual(result["outcome"], "saved-not-calculated")

        birch_token = runtime.choose(birch["finding_id"])["token"]
        withdraw_financing(runtime, birch["borrowing_ref"], SPRING_PERIOD)
        refused = runtime.confirm(birch_token, "no")
        self.assertEqual(refused["outcome"], "not-saved")
        other = runtime.outcome(birch_token)
        self.assertEqual(other["outcome"], "not-saved")
        self.assertEqual(other["reason"], refused["reason"])
        self.assertTrue(other["recovered"])
        self.assertNotIn("line21_rows", other)
        self.assertNotIn("successor_finding_id", other)
        self.assertEqual(runtime.outcome(token)["successor_finding_id"], result["successor_finding_id"])
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)
        self._assert_opening_kept(runtime, opening, before)

    def test_saved_not_calculated_outcome_is_recovered(self) -> None:
        runtime, _calculation, opening, before = self._opening()
        token = runtime.choose(choice_on(runtime.state()["choices"], CEDAR)["finding_id"])["token"]
        runtime.coordinate_run = RefusedCalculation()
        result = runtime.confirm(token, "no")
        self.assertEqual(result["outcome"], "saved-not-calculated")
        recovered = runtime.outcome(token)
        self.assertEqual(recovered["outcome"], "saved-not-calculated")
        self.assertTrue(recovered["recovered"])
        self.assertEqual(recovered["predecessor_finding_id"], result["predecessor_finding_id"])
        self.assertEqual(recovered["successor_finding_id"], result["successor_finding_id"])
        self.assertNotIn("line21_rows", recovered)
        self.assertNotIn("line21_value", recovered)
        assert_refusal_text_absent(self, recovered)
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)
        self._assert_opening_kept(runtime, opening, before)

    def test_pre_save_not_saved_is_recovered(self) -> None:
        runtime, _calculation, opening, before = self._opening()
        cedar = choice_on(runtime.state()["choices"], CEDAR)
        token = runtime.choose(cedar["finding_id"])["token"]
        withdraw_financing(runtime, cedar["borrowing_ref"], AUTUMN_PERIOD)
        result = runtime.confirm(token, "no")
        self.assertEqual(result["outcome"], "not-saved")
        self.assertNotIn("recovered", result)
        revision = runtime._log.read().revision
        recovered = runtime.outcome(token)
        self.assertEqual(recovered["outcome"], "not-saved")
        self.assertEqual(recovered["reason"], result["reason"])
        self.assertTrue(recovered["recovered"])
        assert_redacted(self, recovered["reason"])
        again = runtime.confirm(token, "no")
        self.assertEqual(again["outcome"], "not-saved")
        self.assertTrue(again["already_used"])
        self.assertEqual(runtime._log.read().revision, revision)
        self.assertEqual(correction_evidence(runtime._log.read().acts), [])
        self._assert_opening_kept(runtime, opening, before)

    def test_unconfirmed_token_is_not_saved_and_later_confirm_is_refused(self) -> None:
        runtime, _calculation, opening, before = self._opening()
        token = runtime.choose(choice_on(runtime.state()["choices"], CEDAR)["finding_id"])["token"]
        revision = runtime._log.read().revision
        recovered = runtime.outcome(token)
        self.assertEqual(recovered["outcome"], "not-saved")
        self.assertEqual(recovered["reason"], correction_session_mod._NO_CONFIRMATION)
        self.assertTrue(recovered["recovered"])
        assert_redacted(self, recovered["reason"])
        with self.assertRaises(CorrectionSessionError):
            runtime.confirm(token, "no")
        # The determination sticks: a second read is still "not saved".
        again = runtime.outcome(token)
        self.assertEqual(again["outcome"], "not-saved")
        self.assertEqual(again["reason"], correction_session_mod._NO_CONFIRMATION)
        self.assertEqual(runtime._log.read().revision, revision)
        self.assertEqual(correction_evidence(runtime._log.read().acts), [])
        self._assert_opening_kept(runtime, opening, before)

    def test_unknown_cancelled_and_foreign_tokens(self) -> None:
        runtime, _calculation, opening, before = self._opening()
        token = runtime.choose(choice_on(runtime.state()["choices"], CEDAR)["finding_id"])["token"]
        runtime.cancel(token)
        revision = runtime._log.read().revision
        unknown = {"outcome": "unknown", "reason": correction_session_mod._UNKNOWN_OUTCOME}
        for probed in (token, "foreign-token", f"{token.split('.', 1)[0]}.never-issued"):
            with self.subTest(token=probed):
                self.assertEqual(runtime.outcome(probed), unknown)
        assert_redacted(self, unknown["reason"])
        self.assertEqual(runtime._log.read().revision, revision)
        self.assertEqual(correction_evidence(runtime._log.read().acts), [])
        self._assert_opening_kept(runtime, opening, before)


@SEEDED
class Historical(_Opened):
    """A displayed answer that has since changed, and one withdrawn since."""

    def test_a_changed_answer_is_shown_as_such_and_the_save_targets_the_current_one(self) -> None:
        runtime, calculation = self.open()
        cedar = choice_on(runtime.state()["choices"], CEDAR)
        runtime.coordinate_run = RefusedCalculation()
        later = runtime.confirm(runtime.choose(cedar["finding_id"])["token"], "no")
        current_id = later["successor_finding_id"]
        outputs = {path.name: path.read_bytes() for path in calculation.outputs.iterdir()}

        shown = choice_on(runtime.state()["choices"], CEDAR)
        self.assertEqual(shown["finding_id"], cedar["finding_id"])
        self.assertEqual(shown["status"], "superseded")
        self.assertEqual(runtime.resolve(cedar["finding_id"])["current_finding_id"], current_id)
        chosen = runtime.choose(cedar["finding_id"])
        self.assertEqual(chosen["status"], "superseded")
        self.assertEqual(chosen["confirmation"]["displayed_answer"], "yes")
        self.assertEqual(chosen["confirmation"]["current_answer"], "no")

        result = runtime.confirm(chosen["token"], "yes")
        self.assertEqual(result["outcome"], "saved-not-calculated")
        self.assertEqual(result["predecessor_finding_id"], current_id)
        self.assertNotEqual(result["predecessor_finding_id"], cedar["finding_id"])
        self.assertEqual({path.name: path.read_bytes() for path in calculation.outputs.iterdir()}, outputs)

    def test_withdrawn_answer_shows_nothing_to_correct_and_writes_nothing(self) -> None:
        runtime, calculation = self.open()
        cedar = choice_on(runtime.state()["choices"], CEDAR)
        review_mod.withdraw_borrowing_answer_review(
            runtime._log, runtime.registry, finding_id=cedar["finding_id"],
            actor=SCOPE_USER, at="2026-10-09T00:40:00Z")
        revision = runtime._log.read().revision
        state = runtime.state()
        self.assertNotIn(cedar["finding_id"], state["choices"])
        [withheld] = [item for item in state["unavailable"] if item["finding_id"] == cedar["finding_id"]]
        self.assertIn("nothing to correct", withheld["reason"])
        self.assertEqual(withheld["borrowing_label"], "Autumn study loan")

        chosen = runtime.choose(cedar["finding_id"])
        self.assertEqual(chosen["status"], "no-target")
        self.assertNotIn("token", chosen)
        self.assertEqual(chosen["reason"], withheld["reason"])
        self.assertEqual(runtime._log.read().revision, revision)
        self.assertEqual(len(calculation.calls), 1)  # the opening only

    def test_historical_is_what_the_caller_states(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.plain()
            acts = ws.acts()
        self.assertFalse(self.small(acts).state()["historical"])
        self.assertTrue(self.small(acts, is_historical=True).state()["historical"])


class NamedStates(unittest.TestCase):
    """Every named state has a committed seed that seeds in order, a printed
    description, and a README command. Each state's opening is checked on
    the model in tests/test_sli_correction_view.py."""

    def test_every_committed_seed_is_committed_in_order(self) -> None:
        for state in sorted(STATE_SEED_LOGS):
            with self.subTest(state=state):
                acts = load_seed_acts(REPO, state)
                self.assertTrue(acts)
                self.assertEqual([act.get("committed_against") for act in acts], list(range(len(acts))))

    def test_every_state_including_historical_has_a_description(self) -> None:
        for state in (*STATE_SEED_LOGS, STATE_HISTORICAL):
            with self.subTest(state=state):
                self.assertIn(state, STATE_DESCRIPTIONS)
                self.assertIsInstance(STATE_DESCRIPTIONS[state], str)
                self.assertTrue(STATE_DESCRIPTIONS[state])

    def test_readme_names_each_state_command(self) -> None:
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        for state in (*STATE_SEED_LOGS, STATE_HISTORICAL):
            with self.subTest(state=state):
                self.assertIn(f"--state {state}", readme)


if __name__ == "__main__":
    unittest.main()
