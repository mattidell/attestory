"""Schedule 1 line 21 arithmetic, selection and reasons from the worksheet slice.

Relationships are recorded through the real recorder and review flow. The
forward and reference runners must agree on the worksheet and its evidence.
"""
from __future__ import annotations

import unittest
from typing import Any

import pytest

from tests import core_v1
from tests.helpers.rule_slice import blocks, pin_ids, subject_publications
from tests.helpers.sli_live import run_live
from tests.helpers.sli_recording import ANSWER_TAILS, BOX1, BOX2, COMMON, REPLACED, SCOPE, USER, Return, append_source
from tests.helpers.sli_worksheet import (
    COMBINED_STANDING, COMBINED_STANDING_FILE, LINE21, MARKER_REFUSAL,
    STANDING, STANDING_RULE, QUALIFICATION, QUALIFICATION_RULE, WORKSHEET, WORKSHEET_FILE,
    QUALIFIED_INTEREST, Outcome, amount_question, current_corpus, line21_text, marker_fact_id, published,
    run_worksheet, statement_reason, value_description,
)

# Compatibility imports for the remaining student-loan fixtures.
__all__ = [
    "BOX1", "BOX2", "COMMON", "Outcome", "REPLACED", "Return", "SCOPE", "STANDING", "STANDING_RULE",
    "USER", "line21_text", "published", "run_live",
]

ROOT = core_v1.ROOT
CONTENT = core_v1.CONTENT
RELEASE_DIR = core_v1.RELEASE_DIR
V40_PACKAGE = core_v1.PACKAGE
_load = core_v1.load_content


_corpus = current_corpus


class _Graph:
    def __init__(self, resolved_members: Any, package: dict[str, Any]) -> None:
        self.resolved_members = resolved_members
        self.package = package


# ---------------------------------------------------------------------------
# Worksheet selection, statement coverage, and provenance
# ---------------------------------------------------------------------------


class WorksheetSelection(unittest.TestCase):
    def _run(self, ws: Return, tag: str) -> Outcome:
        return run_worksheet(ws.acts(), f"demo.run.track5.{tag}", subject_id=USER)

    def test_current_worksheet_reads_combined_standing_per_statement(self) -> None:
        worksheet = _load(WORKSHEET_FILE)
        self.assertEqual(worksheet["version"], core_v1.member_version(WORKSHEET))
        combined = next(path for path in worksheet["selection"]["paths"] if path["id"] == "combined")
        reads = {read["symbol"] for read in combined["reads_subject_results"]}
        self.assertEqual(reads, {
            QUALIFIED_INTEREST, _load(MARKER_REFUSAL)["publishes"],
        })

    def test_complete_older_answers_publish_and_pin_statement_results(self) -> None:
        for wages, amount, expected in ((50000, 3000.0, 2500), (90000, 2000.0, 1334)):
            with self.subTest(wages=wages):
                ws = Return(neighbors=False, wages=wages, amounts={"cedar": amount})
                with ws.raw:
                    ws.old_answers("cedar")
                    outcome = self._run(ws, f"old-only-{expected}")
                    self.assertEqual(outcome.value(), expected)
                    self.assertEqual(outcome.line21["disposition"], "published_value")
                    finding = outcome.line21["act"]["finding"]
                    [income] = [pub.finding for pub in outcome.forward.publications
                                if pub.finding["symbol"] == "tax.us.2025.income.total-income"]
                    self.assertIn(income["id"], pin_ids(finding))
                    self.assertEqual(outcome.model["line21Explanation"]["working"]["totalIncome"], wages)
                    derived = {pin["id"] for pin in finding["pins"] if pin.get("origin") == "derived"}
                    symbols = (QUALIFIED_INTEREST,)
                    self.assertEqual(derived, {
                        subject_publications(outcome.forward, symbol)[ws.statement["cedar"]]["id"]
                        for symbol in symbols
                    })

    def test_older_answers_require_coverage_for_each_statement(self) -> None:
        ws = Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.old_answers("cedar")
            ws.old_answers("birch", skip=("no-qtp-earnings-used",))
            outcome = self._run(ws, "old-missing")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            row = outcome.worksheet_row()
            self.assertEqual((row["code"], row["missing"]), ("DEPENDENCY_INVALID", [ws.statement["birch"]]))
            self.assertEqual(blocks(outcome.forward, QUALIFICATION_RULE),
                             {ws.statement["birch"]: ("DEPENDENCY_ABSENT", ["tax.us.2025.f1098e.no-qtp-earnings-used"])})
            # A missing answer is never read as no.
            self.assertNotIn(ws.statement["birch"], published(outcome.forward, QUALIFICATION))

    def test_older_no_on_common_answer_blocks_deduction(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            ws.old_answers("cedar", values={"no-related-person-interest": "no"})
            outcome = self._run(ws, "old-no")
            self.assertEqual(outcome.worksheet_row()["missing"], [ws.statement["cedar"]])
            self.assertEqual(published(outcome.forward, QUALIFICATION), {ws.statement["cedar"]: "no"})

    def test_the_four_retained_answers_alone_do_not_establish_support(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            ws.common_answers("cedar")
            outcome = self._run(ws, "common-only")
            # The four answers do not establish the loan relationship.
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "no-loan-link"})

    @pytest.mark.live  # rule-slice case: 2.0 s per call on CI runners; runs in verify
    def test_a_missing_retained_answer_cannot_be_bypassed_by_link_support(self) -> None:
        for tail in COMMON:
            with self.subTest(tail=tail):
                ws = Return(neighbors=False)
                with ws.raw:
                    ws.link("financing", "autumn", "autumn")
                    ws.link("statement-inclusion", "autumn", "cedar")
                    ws.answer("loan", "autumn", "yes")
                    ws.answer("enroll", "autumn", "yes")
                    ws.common_answers("cedar", skip=(tail,))
                    outcome = self._run(ws, f"new-missing-{tail}")
                    # Relationship support is favorable; the missing answer still refuses.
                    self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "none"})
                    row = outcome.worksheet_row()
                    self.assertEqual((row["code"], row["missing"]), ("DEPENDENCY_INVALID", [ws.statement["cedar"]]))
                    self.assertEqual(blocks(outcome.forward, QUALIFICATION_RULE),
                                     {ws.statement["cedar"]: ("DEPENDENCY_ABSENT", [f"tax.us.2025.f1098e.{tail}"])})

    @pytest.mark.live  # rule-slice case: 2.8 s per call on CI runners; runs in verify
    def test_a_negative_retained_answer_cannot_be_bypassed_by_link_support(self) -> None:
        for tail in COMMON:
            with self.subTest(tail=tail):
                ws = Return(neighbors=False)
                with ws.raw:
                    ws.link("financing", "autumn", "autumn")
                    ws.link("statement-inclusion", "autumn", "cedar")
                    ws.answer("loan", "autumn", "yes")
                    ws.answer("enroll", "autumn", "yes")
                    ws.common_answers("cedar", values={tail: "no"})
                    outcome = self._run(ws, f"new-no-{tail}")
                    self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "none"})
                    self.assertEqual(outcome.worksheet_row()["missing"], [ws.statement["cedar"]])
                    self.assertEqual(published(outcome.forward, QUALIFICATION), {ws.statement["cedar"]: "no"})

    @pytest.mark.live  # rule-slice case: 2.0 s per call on CI runners; runs in verify
    def test_a_second_statement_beside_a_supported_one_needs_its_own_retained_answers(self) -> None:
        ws = Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            ws.common_answers("birch", skip=("no-related-person-interest",))
            outcome = self._run(ws, "second-missing")
            self.assertEqual(published(outcome.forward, STANDING),
                             {ws.statement["cedar"]: "none", ws.statement["birch"]: "none"})
            row = outcome.worksheet_row()
            self.assertEqual((row["code"], row["missing"]), ("DEPENDENCY_INVALID", [ws.statement["birch"]]))
            # Birch's no is not rescued by Cedar's yes either.
            ws.old_answers("birch", skip=(REPLACED, *[t for t in COMMON if t != "no-related-person-interest"]),
                           values={"no-related-person-interest": "no"})
            self.assertEqual(self._run(ws, "second-no").worksheet_row()["missing"], [ws.statement["birch"]])
            ws.old_answers("birch", skip=(REPLACED, *[t for t in COMMON if t != "no-related-person-interest"]))
            self.assertEqual(self._run(ws, "second-yes").value(), 2300)

    def test_denied_link_allows_affirmative_older_answer_to_supply_support(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            ws.plain()
            ws.old_answers("cedar", skip=COMMON)
            ws.outcome("statement-inclusion", "autumn", "cedar", "no")
            outcome = self._run(ws, "denied-with-older-answer")
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "no-loan-link"})
            self.assertEqual(published(outcome.forward, COMBINED_STANDING), {ws.statement["cedar"]: "none"})
            self.assertEqual(outcome.value(), 2500)

    def test_unanswered_statement_with_no_link_blocks(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            outcome = self._run(ws, "neither")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(outcome.worksheet_row()["code"], "DEPENDENCY_INVALID")
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "no-loan-link"})

    @pytest.mark.live  # rule-slice case: 2.0 s per call on CI runners; runs in verify
    def test_an_unrelated_supported_statement_never_rescues_a_blocked_one(self) -> None:
        ws = Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.common_answers("birch")
            outcome = self._run(ws, "unrelated")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(published(outcome.forward, STANDING),
                             {ws.statement["cedar"]: "none", ws.statement["birch"]: "enrollment-answer-missing"})
            ws.answer("enroll", "spring", "yes")
            self.assertEqual(self._run(ws, "unrelated-answered").value(), 2300)

    @pytest.mark.live  # rule-slice case: 1.8 s per call on CI runners; runs in verify
    def test_a_stale_schooling_refuses_naming_its_statement(self) -> None:
        ws = Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            ws.retract_source(ws.school["autumn"])
            outcome = self._run(ws, "stale-schooling")
            row = outcome.worksheet_row()
            self.assertEqual((row["code"], row["missing"]), ("DEPENDENCY_INVALID", [ws.statement["cedar"]]))
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["birch"]: "none"})


class InterestThatQualifies(unittest.TestCase):
    """An entered amount settles a statement whose interest doesn't all qualify."""

    AMOUNT = "tax.us.2025.f1098e.interest-that-qualifies"

    def _run(self, ws: Return, tag: str) -> Outcome:
        return run_worksheet(ws.acts(), f"demo.run.track5.amount.{tag}", subject_id=USER)

    def _enter(self, ws: Return, statement: str, amount: float) -> None:
        append_source(ws.log, ws.registry, self.AMOUNT, ws.statement_keys[statement], amount, f"amount-{statement}")

    def test_the_amount_counts_beside_a_statement_that_all_qualifies(self) -> None:
        with (ws := Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})).raw:
            ws.old_answers("cedar")
            ws.old_answers("birch", values={"no-related-person-interest": "no"})
            self.assertEqual(self._run(ws, "before").line21["disposition"], "blocked")
            self._enter(ws, "birch", 300.0)
            outcome = self._run(ws, "after")
            self.assertEqual(outcome.value(), 1800)
            block = outcome.model["line21Explanation"]
            self.assertEqual(block["working"]["lineOneSubtotal"], 1800)
            rows = {row["statementLabel"]["lender"]: row for row in block["rows"]}
            self.assertEqual(rows["Cedar Servicing"]["qualifiedBy"], "older-answer")
            birch = rows["Birch Servicing"]
            self.assertEqual((birch["amount"], birch["qualifiedBy"], birch["qualifiedAmount"]), (800, "entered-amount", 300))

    def test_none_of_it_qualifies(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            self._enter(ws, "cedar", 0.0)
            self.assertEqual(self._run(ws, "none").value(), 0)

    def test_an_amount_above_box_1_is_asked_about_again(self) -> None:
        with (ws := Return(neighbors=False, amounts={"cedar": 500.0})).raw:
            ws.old_answers("cedar")
            self._enter(ws, "cedar", 600.0)
            line = self._run(ws, "above").line21
            self.assertEqual(line["disposition"], "blocked")
            self.assertEqual([reason["sentence"] for reason in line["reasons"]], [amount_question()])

    def test_income_past_the_phase_out_reads_no_statement(self) -> None:
        with (ws := Return(neighbors=False, wages=100000)).raw:
            ws.old_answers("cedar", values={"no-related-person-interest": "no"})
            outcome = self._run(ws, "over")
            self.assertEqual(outcome.value(), 0)
            # The interest that counts was never worked out, so the page shows no figures for it.
            self.assertNotIn("working", outcome.model["line21Explanation"])

    def test_no_sentence_says_a_partial_no_ends_the_deduction(self) -> None:
        for bundle in ("sli-combined-standing.bundle.json", "sli-worksheet-inputs.bundle.json"):
            for fact_type in _load(bundle)["fact_types"]:
                for entry in fact_type["value_schema"].get("oneOf", ()):
                    self.assertNotRegex(entry.get("description", ""), "rules out|worked out here only|not supported")


class LinkLifecycle(unittest.TestCase):
    """Sentence 8: a corrected answer changes the deduction, on the worksheet slice."""

    def _run(self, ws: Return, tag: str) -> Outcome:
        return run_worksheet(ws.acts(), f"demo.run.track5.{tag}", subject_id=USER)

    @pytest.mark.live  # rule-slice case: 2.0 s per call on CI runners; runs in verify
    def test_plain_case_and_phase_out(self) -> None:
        for wages, amount, expected in ((50000, 3000.0, 2500), (90000, 2000.0, 1334)):
            with self.subTest(wages=wages):
                ws = Return(neighbors=False, wages=wages, amounts={"cedar": amount})
                with ws.raw:
                    ws.plain()
                    outcome = self._run(ws, f"plain-{expected}")
                    self.assertEqual(outcome.value(), expected)
                    self.assertEqual(outcome.line21["disposition"], "published_value")

    def test_an_amount_only_correction_changes_the_slice_deduction(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            ws.plain()
            self.assertEqual(self._run(ws, "before-correction").value(), 2500)
            ws.reviewed_amount_only("cedar", 1000.0)
            self.assertEqual(self._run(ws, "amount-only").value(), 1000)

    @pytest.mark.live  # slice case: 1.2 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_correcting_a_link_away_blocks_and_restoring_it_returns_the_deduction(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            ws.plain()
            self.assertEqual(self._run(ws, "linked").value(), 2500)
            ws.outcome("statement-inclusion", "autumn", "cedar", "no")
            away = self._run(ws, "link-away")
            self.assertEqual(away.line21["disposition"], "blocked")
            self.assertEqual(published(away.forward, STANDING), {ws.statement["cedar"]: "no-loan-link"})
            ws.link("statement-inclusion", "autumn", "cedar", "yes")
            self.assertEqual(self._run(ws, "link-restored").value(), 2500)

    @pytest.mark.live  # rule-slice case: 1.6 s per call on CI runners; runs in verify
    def test_withdrawing_a_link_blocks_and_restoring_it_returns_the_deduction(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            ws.plain()
            ws.outcome("statement-inclusion", "autumn", "cedar", "withdrawn")
            withdrawn = self._run(ws, "link-withdrawn")
            self.assertEqual(published(withdrawn.forward, STANDING), {ws.statement["cedar"]: "inclusion-withdrawn"})
            self.assertEqual(withdrawn.line21["disposition"], "blocked")
            ws.link("statement-inclusion", "autumn", "cedar", "yes")
            self.assertEqual(self._run(ws, "withdrawn-restored").value(), 2500)

    @pytest.mark.live  # rule-slice case: 1.6 s per call on CI runners; runs in verify
    def test_missing_borrowing_answer_vocabulary_blocks(self) -> None:
        ws = Return(neighbors=False, bundle_version="v1")
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.common_answers("cedar")
            outcome = self._run(ws, "bundle-v1")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "loan-cost-answer-missing"})


CEDAR = "2025 Form 1098-E from Cedar / Cedar Servicing"
BIRCH = "2025 Form 1098-E from Birch / Birch Servicing"


def _qualification_question() -> str:
    return str(_load("rule.sli-statement-qualification.json")["wording"])


def _standing_reason(standing: str) -> str:
    return value_description("sli-combined-standing.bundle.json", COMBINED_STANDING, standing)


class LineReasons(unittest.TestCase):
    """Statement identity and the declared reason shown for each outcome."""

    def _run(self, ws: Return, tag: str) -> Outcome:
        return run_worksheet(ws.acts(), f"demo.run.track5.reasons.{tag}", subject_id=USER)

    def _reasons(self, outcome: Outcome, *expected: dict[str, Any]) -> None:
        self.assertEqual(outcome.line21["disposition"], "blocked")
        # Each statement named also asks how much of its interest does qualify.
        asked = {reason["factId"]: {**reason, "sentence": amount_question()} for reason in expected}
        self.assertCountEqual(outcome.line21["reasons"], [*expected, *asked.values()])

    def test_every_blocking_combined_standing_has_a_sentence(self) -> None:
        standing = next(
            fact_type for fact_type in _load("sli-combined-standing.bundle.json")["fact_types"]
            if fact_type["id"] == COMBINED_STANDING
        )["value_schema"]
        described = {entry["const"] for entry in standing["oneOf"] if "description" in entry}
        self.assertEqual(described, set(standing["enum"]) - {"none"})
        bundle = {ft["id"]: ft for ft in _load("sli-worksheet-inputs.bundle.json")["fact_types"]}
        [entry] = [e for e in bundle[QUALIFICATION]["value_schema"]["oneOf"] if "description" in e]
        self.assertEqual(entry["const"], "no")

    def test_missing_common_answers_name_the_statement_and_never_read_as_no(self) -> None:
        with (ws := Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})).raw:
            ws.old_answers("cedar")
            tails = ("no-qtp-earnings-used", "no-related-person-interest")
            ws.old_answers("birch", skip=tails)
            outcome = self._run(ws, "old-missing")
            self.assertEqual(outcome.line21["activeCodes"], ["DEPENDENCY_INVALID"])
            self._reasons(outcome, statement_reason(ws, "birch", _qualification_question()))

    def test_older_no_names_the_statement_even_with_a_supported_link(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            ws.plain()
            ws.old_answers("cedar", skip=COMMON, values={REPLACED: "no"})
            self._reasons(self._run(ws, "older-no"), statement_reason(ws, "cedar", _standing_reason("older-no")))

    @pytest.mark.live  # slice case: 1.0 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_unlinked_statement_and_denied_link_have_named_reasons(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            ws.common_answers()
            self._reasons(self._run(ws, "neither"), statement_reason(ws, "cedar", _load(COMBINED_STANDING_FILE)["wording"]))
            ws.plain()
            ws.outcome("statement-inclusion", "autumn", "cedar", "no")
            self._reasons(self._run(ws, "away"), statement_reason(ws, "cedar", _standing_reason("no-loan-link")))

    def test_the_owners_mixed_applicability_case(self) -> None:
        with (ws := Return(neighbors=False, amounts={"cedar": 1500.0})).raw:
            ws.plain()
            ws.unscoped_rewrite("cedar", 1800.0)
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "cedar")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            outcome = self._run(ws, "mixed")
            statement = ws.statement["cedar"]
            self.assertEqual(published(outcome.forward, STANDING), {statement: "applicability-unestablished"})
            rule = _load(MARKER_REFUSAL)
            marker = marker_fact_id(ws, "cedar", "autumn")
            worksheet = outcome.worksheet_row()
            self.assertEqual((worksheet["code"], worksheet["missing"]), ("DEPENDENCY_INVALID", [marker]))
            [row] = [row for row in outcome.forward.dispositions if row["artifact_id"] == rule["id"]]
            self.assertEqual(row["symbol"], f"{rule['publishes']}|{marker}")
            self.assertIn(ws.claims[("statement-inclusion", "autumn", "cedar")], pin_ids(row))
            self._reasons(outcome, statement_reason(ws, "cedar", rule["wording"], fact_id=statement))

    @pytest.mark.live  # rule-slice case: 1.8 s per call on CI runners; runs in verify
    def test_a_stale_schooling_names_only_its_statement(self) -> None:
        with (ws := Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})).raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            ws.retract_source(ws.school["autumn"])
            self._reasons(self._run(ws, "stale"), statement_reason(ws, "cedar", _load(COMBINED_STANDING_FILE)["wording"]))

    @pytest.mark.live  # rule-slice case: 2.6 s per call on CI runners; runs in verify
    def test_a_retained_answer_missing_or_no_on_a_second_statement(self) -> None:
        tail = "no-related-person-interest"
        with (ws := Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})).raw:
            ws.plain()
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            ws.common_answers("birch", skip=(tail,))
            self._reasons(self._run(ws, "common-missing"), statement_reason(ws, "birch", _qualification_question()))
            ws.old_answers("birch", skip=(REPLACED, *(t for t in COMMON if t != tail)), values={tail: "no"})
            reason = value_description("sli-worksheet-inputs.bundle.json", QUALIFICATION, "no")
            self._reasons(self._run(ws, "common-no"), statement_reason(ws, "birch", reason))

    def test_an_unrelated_supported_statement_is_not_named(self) -> None:
        with (ws := Return(neighbors=False, amounts={"cedar": 1500.0, "birch": 800.0})).raw:
            ws.plain()
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.common_answers("birch")
            self._reasons(self._run(ws, "unrelated"),
                          statement_reason(ws, "birch", _standing_reason("enrollment-answer-missing")))

    def test_missing_borrowing_answer_reason_names_the_statement(self) -> None:
        # The adopted relationship vocabulary does not declare the borrowing answers.
        with (ws := Return(neighbors=False, bundle_version="v1")).raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.common_answers("cedar")
            self._reasons(self._run(ws, "bundle-v1"),
                          statement_reason(ws, "cedar", _standing_reason("loan-cost-answer-missing")))

    def test_a_published_line_carries_no_reasons(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            ws.plain()
            outcome = run_worksheet(ws.acts(), "demo.run.track5.reasons.published", subject_id=USER)
            self.assertNotIn("reasons", outcome.line21)

    def test_retracting_the_only_statement_publishes_closed_empty_zero(self) -> None:
        ws = Return(neighbors=False)
        with ws.raw:
            ws.plain()
            ws.retract_source(ws.statement["cedar"])
            outcome = run_worksheet(ws.acts(), "demo.run.track5.sole-retracted-statement", subject_id=USER)

            self.assertEqual(outcome.line21["disposition"], "closure_backed_zero")
            self.assertEqual(outcome.value(), 0)
            self.assertNotIn("reasons", outcome.line21)
            # Replay still records the stale inclusion even on the empty worksheet route.
            marker_rule = _load(MARKER_REFUSAL)
            [row] = [row for row in outcome.forward.dispositions if row["artifact_id"] == marker_rule["id"]]
            self.assertEqual(row["symbol"], f"{marker_rule['publishes']}|{marker_fact_id(ws, 'cedar', 'autumn')}")
            self.assertEqual(row["code"], "DEPENDENCY_INVALID")
            self.assertIn(ws.claims[("statement-inclusion", "autumn", "cedar")], pin_ids(row))
