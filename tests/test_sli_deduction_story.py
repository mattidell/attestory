"""The deduction story after the first statement, read from the worksheet slice.

A supported line is traced to the answers and to the support rule's basis.
Correcting or withdrawing what it rests on blocks, with a sentence, and
restoring it deducts again. An interrupted save leaves the log unchanged.
"""
from __future__ import annotations

import unittest

import pytest

from tests.helpers.act_log_faults import Interrupted as _Interrupted
from tests.helpers.act_log_faults import interrupt_at, recording_saves
from tests.helpers.sli_worksheet import run_worksheet
from tests.test_sli_deduction_end_to_end import (
    ENROLLMENT_MISSING,
    NO_LOAN_LINK,
    NOT_ENROLLED,
    SCHOOLING_WITHDRAWN,
    Person,
    assert_blocks,
    assert_deducts,
)
import tests.test_sli_track5_worksheet_integration as t5

# The slice is its own validated package. The live witness for a published
# line 21 pinning the core release is tests/test_sli_track7_answers_witness.py.
SLICE_PACKAGE = {"id": "demo.package.sli-worksheet", "version": "v1"}


class DeductionStory(unittest.TestCase):
    def setUp(self) -> None:
        self.step = 0

    def person(self) -> Person:
        ws = Person(neighbors=False)
        self.addCleanup(ws.raw.cleanup)
        ws.enter_statement(3000.0)
        return ws

    def run_return(self, ws: Person) -> object:
        self.step += 1
        return run_worksheet(
            ws.acts(), f"demo.run.track8.story.{self._testMethodName}.{self.step:02d}",
            subject_id=t5.USER, neighbors=False,
        )

    @pytest.mark.live  # rule-slice case: 1.6 s per call on CI runners; runs in verify
    def test_a_supported_return_traces_every_answer(self) -> None:
        ws = self.person()
        ws.plain()
        assert_deducts(self, ws, self.run_return(ws), 2500, SLICE_PACKAGE)

    @pytest.mark.live  # rule-slice case: 2.9 s per call on CI runners; runs in verify
    def test_removing_the_statement_link_blocks_and_restoring_it_deducts(self) -> None:
        ws = self.person()
        ws.plain()
        ws.outcome("statement-inclusion", "autumn", "cedar", "no")
        assert_blocks(self, ws, self.run_return(ws), "no-loan-link", NO_LOAN_LINK)
        ws.link("statement-inclusion", "autumn", "cedar", "yes")
        assert_deducts(self, ws, self.run_return(ws), 2500, SLICE_PACKAGE)

    @pytest.mark.live  # slice case: 1.2 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_an_enrollment_no_blocks_and_restoring_yes_deducts(self) -> None:
        ws = self.person()
        ws.plain()
        ws.correct_answer("enroll", "no")
        assert_blocks(self, ws, self.run_return(ws), "enrollment-no", NOT_ENROLLED,
                      because=[ws.answer_id("enroll")])
        ws.correct_answer("enroll", "yes")
        assert_deducts(self, ws, self.run_return(ws), 2500, SLICE_PACKAGE)

    def test_withdrawing_the_schooling_blocks_on_that_withdrawal(self) -> None:
        ws = self.person()
        ws.plain()
        ws.outcome("financing", "autumn", "autumn", "withdrawn")
        withdrawal = ws.current_finding(
            "tax.us.2025.sli.financing-withdrawn",
            (("borrowing", ws.borrowing["autumn"]), *ws.SCHOOL_KEYS["autumn"]),
        )
        assert_blocks(self, ws, self.run_return(ws), "financing-withdrawn", SCHOOLING_WITHDRAWN,
                      because=[withdrawal])

    @pytest.mark.live  # slice case: 1.4 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_an_interrupted_relink_leaves_the_withdrawn_log(self) -> None:
        ws = self.person()
        ws.plain()
        ws.outcome("financing", "autumn", "autumn", "withdrawn")
        before = ws.acts()
        with recording_saves() as saves, \
                interrupt_at(lambda line: line == len(saves[-1][1]) // 2, torn=True), \
                self.assertRaises(_Interrupted):
            ws.link("financing", "autumn", "autumn", "yes")
        sizes = [len(acts) for kind, acts in saves if kind == "batch"]
        self.assertEqual(len(sizes), 1)
        self.assertGreater(sizes[0], 1, "the save wrote one act; nothing was interrupted midway")
        self.assertEqual(ws.acts(), before)

    @pytest.mark.live  # rule-slice case: 1.9 s per call on CI runners; runs in verify
    def test_restoring_the_schooling_asks_enrollment_and_answering_deducts(self) -> None:
        ws = self.person()
        ws.plain()
        ws.outcome("financing", "autumn", "autumn", "withdrawn")
        ws.link("financing", "autumn", "autumn", "yes")
        assert_blocks(self, ws, self.run_return(ws), "enrollment-answer-missing", ENROLLMENT_MISSING)
        ws.answer("enroll", "autumn", "yes")
        assert_deducts(self, ws, self.run_return(ws), 2500, SLICE_PACKAGE)


if __name__ == "__main__":
    unittest.main()
