"""Which borrowing answers each row carries after a denial or a correction,
on core v1. Each case is read from the worksheet slice.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any

import pytest

import tests.test_sli_track1_combined_standing as track1
import tests.test_sli_track2_explanation as track2
import tests.test_sli_track5_worksheet_integration as track5
from packages.derivation.presentation.topics.student_loans.explanation import _sli_loan_names

ENROLL = "tax.us.2025.sli.enrolled-at-least-half-time"
LOAN = "tax.us.2025.sli.loan-paid-only-school-costs"


def _by_fact_type(row: dict[str, Any], fact_type: str) -> list[dict[str, Any]]:
    return [item for item in row["answers"] if item["factType"] == fact_type]


class DeniedBorrowingAnswers(unittest.TestCase):
    def test_d1_denied_borrowing_answers_stay_correctable(self) -> None:
        """Cedar has an affirmed borrowing missing its enrollment answer and a denied one."""
        ws = track5.Return(wages=50000, amounts=track1.STANDARD, neighbors=False)
        with ws.raw:
            ws.old_answers("cedar")
            track1._link_complete(ws, "autumn", "autumn", "cedar", enroll=None)
            track1._link_complete(ws, "spring", "spring", "cedar")
            ws.outcome("statement-inclusion", "spring", "cedar", "no")
            track1._birch_old(ws)
            loans = {ws.current_finding(LOAN, (("borrowing", ws.borrowing[name]),)) for name in ("autumn", "spring")}
            track1.adopt_v42(ws)
            outcome = track2._run(ws, "D1")
            cedar, birch = track2._row(outcome, ws, "cedar"), track2._row(outcome, ws, "birch")

        self.assertEqual(outcome.line21["value"], 2500)
        self.assertEqual(cedar["qualifiedBy"], "older-answer")
        self.assertEqual({item["findingId"] for item in _by_fact_type(cedar, LOAN)}, loans)
        self.assertEqual(len(_by_fact_type(cedar, ENROLL)), 1)
        # The person can tell the denied loan's answers from the statement's own.
        self.assertEqual({(item["loan"], item["inclusion"]) for item in cedar["answers"]},
                         {("Autumn study loan", "included"), ("Spring study loan", "denied")})
        self.assertEqual(birch["answers"], [])


class LoanNames(unittest.TestCase):
    def test_an_unresolved_inclusion_is_not_called_denied(self) -> None:
        ws = track5.Return(wages=50000, amounts=track1.STANDARD, neighbors=False)
        with ws.raw:
            ws.old_answers("cedar")
            track1._link_complete(ws, "autumn", "autumn", "cedar")
            ws.outcome("statement-inclusion", "autumn", "cedar", "cannot-tell")
            track1._birch_old(ws)
            track1.adopt_v42(ws)
            cedar = track2._row(track2._run(ws, "unresolved-link"), ws, "cedar")
        self.assertEqual({item["inclusion"] for item in cedar["answers"]}, {"unresolved"})
        self.assertEqual(cedar["loans"], [])

    def test_two_loans_with_one_label_are_named_apart(self) -> None:
        """Unit: the ordinary review refuses to link two loans it cannot tell apart."""
        def entity(label: str) -> Any:
            return SimpleNamespace(entity={"label": label})

        state: Any = SimpleNamespace(
            fact_state=SimpleNamespace(entities={
                "demo.twin-a": entity("Twin loan"), "demo.twin-b": entity("Twin loan"),
                "demo.school-a": entity("Autumn school"), "demo.other": entity("Other loan"),
            }),
            findings={"demo.financing": {"fact_id": "demo.fact"}},
        )
        facts = {"demo.fact": SimpleNamespace(
            fact_type_id="tax.us.2025.sli.financing-relationship",
            keys=(("borrowing", "demo.twin-a"), ("period", "demo.school-a")),
        )}
        borrowings = ["demo.other", "demo.twin-a", "demo.twin-b"]

        def names(current: frozenset[str]) -> dict[str, str]:
            return _sli_loan_names(borrowings, state=state, wide_map=facts, current=current)

        self.assertEqual(names(frozenset({"demo.financing"})), {
            "demo.other": "Other loan", "demo.twin-a": "Twin loan (financed Autumn school)",
            "demo.twin-b": "Twin loan",
        })
        self.assertEqual(names(frozenset()), {
            "demo.other": "Other loan", "demo.twin-a": "Twin loan (1)", "demo.twin-b": "Twin loan (2)",
        })
        # A loan already carrying a numbered name keeps it to itself.
        state.fact_state.entities["demo.other"] = entity("Twin loan (1)")
        self.assertEqual(len(set(names(frozenset()).values())), 3)


def _h1_populate(ws: track5.Return) -> None:
    track1._k1(ws)


class CorrectedAnswer(unittest.TestCase):
    @pytest.mark.live  # slice case: 1.5 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_h1_row_carries_the_corrected_enrollment(self) -> None:
        ws = track5.Return(wages=50000, amounts=track1.STANDARD, neighbors=False)
        with ws.raw:
            _h1_populate(ws)
            track1.adopt_v42(ws)
            track1._correct_enrollment(ws)
            corrected = ws.current_finding(ENROLL, (("borrowing", ws.borrowing["autumn"]),))
            outcome = track2._run(ws, "H1")
            cedar = track2._row(outcome, ws, "cedar")

        self.assertEqual(outcome.line21["disposition"], "blocked")
        self.assertNotIn("qualifiedBy", cedar)
        [enroll] = _by_fact_type(cedar, ENROLL)
        self.assertEqual((enroll["findingId"], enroll["response"]), (corrected, "no"))

    @pytest.mark.live  # rule-slice case: 2.0 s per call on CI runners; runs in verify
    def test_h2_unrelated_statements_borrowing_stays_off_cedar(self) -> None:
        ws = track5.Return(wages=50000, amounts=track1.STANDARD, neighbors=False)
        with ws.raw:
            ws.old_answers("cedar")
            track1._link_complete(ws, "autumn", "autumn", "cedar")
            track1._link_complete(ws, "spring", "spring", "birch")
            ws.common_answers("birch")
            track1.adopt_v42(ws)
            spring = ws.current_finding(ENROLL, (("borrowing", ws.borrowing["spring"]),))
            track1._correct_enrollment(ws)
            outcome = track2._run(ws, "H2")
            cedar, birch = track2._row(outcome, ws, "cedar"), track2._row(outcome, ws, "birch")

        self.assertEqual(outcome.line21["disposition"], "blocked")
        self.assertNotIn(spring, {item["findingId"] for item in cedar["answers"]})
        self.assertEqual([item["findingId"] for item in _by_fact_type(birch, ENROLL)], [spring])


if __name__ == "__main__":
    unittest.main()
