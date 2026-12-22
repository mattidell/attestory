"""W-statement: the first Form 1098-E enters through the saved log.

A synthetic filer earns 50,000 in wages. Entering Cedar's statement, box 2
then box 1, blocks line 21. The reason names that statement. Later steps of
the same story, the trace and the blocks and restores, are read from the
worksheet slice.
"""
from __future__ import annotations

import unittest
from typing import Any, Sequence

import pytest

from packages.tax import sli_relationship_review as review_mod
from tests import core_v1
import tests.test_sli_relationship_recording as track14
import tests.test_sli_track4_support_chain as T4
import tests.test_sli_track5_worksheet_integration as t5

# The witness recovers the saved log and runs the current release. The rest of
# the story is the slice module beside this file.
pytestmark = pytest.mark.live

USER = t5.USER
AT = "2026-10-03T14:00:00Z"
CEDAR = "2025 Form 1098-E from Cedar / Cedar Servicing"
SUPPORT_RULE = "tax.us.2025.rule.sli-statement-loan-support"
WORKSHEET_RULE = "tax.us.2025.rule.sli-worksheet"
QUESTION = {"loan": "loan-paid-only-school-costs", "enroll": "enrolled-at-least-half-time"}
ANSWER_TYPE = {"loan": T4.LOAN, "enroll": T4.ENROLL}

MISSING_ANSWER_OR_LINK = (
    f"{CEDAR}: This statement is missing an answer or a loan link. Nothing is assumed."
)
NO_LOAN_LINK = (f"{CEDAR}: No student loan is linked to this statement. "
                "Say which student loan this statement covers.")
NOT_ENROLLED = (f"{CEDAR}: You said the student was not enrolled at least half-time in a degree or certificate "
                "program during the schooling this loan paid for. The deduction is worked out here only when "
                "they were. If that answer is wrong, change it.")
ENROLLMENT_MISSING = (f"{CEDAR}: The loan on this statement has no answer yet to: was the student enrolled at least "
                      "half-time in a degree or certificate program during the schooling it paid for? Answer that "
                      "question. A missing answer is not treated as no.")
SCHOOLING_WITHDRAWN = (f"{CEDAR}: A link between the loan on this statement and a schooling was withdrawn and "
                       "not answered again. Say which schooling the loan paid for.")


class Person(t5.Return):
    """Track 5's synthetic return before any Form 1098-E is entered."""

    def __init__(self, *, neighbors: bool | None = None) -> None:
        super().__init__(wages=50000, amounts={}, neighbors=neighbors)

    def enter_statement(self, amount: float) -> None:
        """Enter Cedar's Form 1098-E: box 2 first, then box 1."""
        keys = self.STATEMENT_KEYS["cedar"]
        track14._append_source(self.log, self.registry, t5.BOX2, keys, False, "track8-box2-cedar")
        self.statement_keys = {"cedar": keys}
        self.statement = {"cedar": track14._append_source(
            self.log, self.registry, t5.BOX1, keys, amount, "track8-box1-cedar")}

    def answer_id(self, question: str) -> str:
        return self.current_finding(ANSWER_TYPE[question], (("borrowing", self.borrowing["autumn"]),))

    def correct_answer(self, question: str, response: str) -> None:
        """Change the current answer to one of the two loan questions."""
        name = self._name(f"track8-correct-{question}-{response}")
        review = review_mod.prepare_borrowing_answer_review(
            self.log, self.registry, review_id=f"demo.track8.review.{name}", shown_at=AT,
            borrowing_refs=tuple(self.borrowing.values()))
        review_mod.correct_borrowing_answer_review(
            self.log, self.registry, review, finding_id=self.answer_id(question),
            borrowing_ref=self.borrowing["autumn"], question=QUESTION[question], response=response,
            actor=USER, at=AT, submission_id=f"demo.track8.submission.{name}",
            evidence_id=f"demo.evidence.track8.{name}")


def trace(outcome: Any, finding: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Follow a finding's pins through this run's publications.

    Returns the input findings it rests on, directly or through derived
    findings, and the rules that computed any step.
    """
    by_id = {pub.finding["id"]: pub.finding for pub in outcome.forward.publications}
    inputs: set[str] = set()
    rules: set[str] = set()
    pending = [finding]
    while pending:
        for pin in pending.pop()["pins"]:
            if pin["role"] == "computation":
                rules.add(pin["id"])
            elif pin["role"] == "input" and pin["id"] not in inputs:
                inputs.add(pin["id"])
                if pin["id"] in by_id:
                    pending.append(by_id[pin["id"]])
    return inputs, rules


def standing_of(ws: Person, outcome: Any) -> dict[str, Any]:
    standing: dict[str, Any] = T4.published(outcome.forward, t5.STANDING)[ws.statement["cedar"]]
    return standing


def assert_deducts(case: unittest.TestCase, ws: Person, outcome: Any, amount: int,
                   adoption: dict[str, str]) -> None:
    """``adoption`` is the package that ran: the core release on the coordinator, the slice package on a slice."""
    case.assertEqual((outcome.line21["disposition"], outcome.value()), ("published_value", amount))
    case.assertNotIn("reasons", outcome.line21)
    case.assertEqual(standing_of(ws, outcome)["value"], "none")
    finding = outcome.line21["act"]["finding"]
    adoptions = [pin for pin in finding["pins"] if pin.get("role") == "adoption"]
    case.assertEqual(adoptions, [{"role": "adoption", **adoption}])
    inputs, rules = trace(outcome, finding)
    said = {
        "statement box 1": ws.current_finding(t5.BOX1, ws.statement_keys["cedar"]),
        "loan paid for the schooling": ws.claims[("financing", "autumn", "autumn")],
        "statement covers the loan": ws.claims[("statement-inclusion", "autumn", "cedar")],
        "loan paid only school costs": ws.answer_id("loan"),
        "enrolled at least half-time": ws.answer_id("enroll"),
        **{tail: ws.current_finding(f"tax.us.2025.f1098e.{tail}", ws.statement_keys["cedar"])
           for tail in t5.COMMON},
    }
    for what, finding_id in said.items():
        case.assertIn(finding_id, inputs, f"line 21 does not trace to: {what}")
    case.assertTrue({WORKSHEET_RULE, t5.STANDING_RULE, SUPPORT_RULE} <= rules, rules)
    # The rule that concludes `plain-case-supported` declares what that
    # conclusion rests on beyond what was said: no finding carries it.
    basis = t5._load("rule.sli-statement-loan-support.json")["basis"]
    case.assertEqual(set(basis), {"said", "derived", "assumed", "left_with_person"})
    case.assertTrue(basis["assumed"] and basis["left_with_person"])


def assert_blocks(case: unittest.TestCase, ws: Person, outcome: Any, reason: str, sentence: str,
                  because: Sequence[str] = ()) -> None:
    case.assertEqual(outcome.line21["disposition"], "blocked")
    case.assertNotIn("value", outcome.line21)
    case.assertEqual(t5.line21_text(outcome), [sentence])
    standing = standing_of(ws, outcome)
    case.assertEqual(standing["value"], reason)
    inputs, _ = trace(outcome, standing)
    for finding_id in because:
        case.assertIn(finding_id, inputs, f"the {reason} standing does not trace to {finding_id}")


class TheDeductionFollowsWhatThePersonSays(unittest.TestCase):

    def setUp(self) -> None:
        self.person = Person()
        self.addCleanup(self.person.raw.cleanup)
        self.step = 0

    def run_return(self) -> Any:
        """Recover the saved log fresh and run the return; runners must agree."""
        self.step += 1
        return t5.run_live(self.person.acts(), f"demo.run.track8.story.{self.step:02d}")

    def test_the_story(self) -> None:
        # They enter Cedar's Form 1098-E. Nothing yet says which loan it covers
        # (and the four statement-level answers are not answered yet). On core v1
        # combined standing reports the missing answer/link and one qualification question.
        ws = self.person
        ws.enter_statement(3000.0)
        entered = self.run_return()
        self.assertEqual(entered.line21["disposition"], "blocked")
        self.assertNotIn("value", entered.line21)
        self.assertEqual(standing_of(ws, entered)["value"], "no-loan-link")
        entered_text = t5.line21_text(entered)
        self.assertEqual(entered_text[0], MISSING_ANSWER_OR_LINK)
        self.assertEqual(len(entered_text), 2)
        self.assertEqual(entered.line21["reasons"][0]["factId"], ws.statement["cedar"])
        # A blocked section has no finding act. The findings this run did publish
        # still pin the adopted release.
        adoptions = [
            pin
            for publication in entered.forward.publications
            for pin in publication.finding.get("pins", [])
            if pin.get("role") == "adoption"
        ]
        self.assertIn(
            {"role": "adoption", "id": core_v1.PACKAGE_ID, "version": core_v1.PACKAGE_VERSION},
            adoptions,
        )


if __name__ == "__main__":
    unittest.main()
