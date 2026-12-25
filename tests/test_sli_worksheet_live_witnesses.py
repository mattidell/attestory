"""Live witnesses for the two recorded worksheet input paths."""

from __future__ import annotations

import unittest
from typing import Any

import pytest

from packages.tax.sli_relationship_review import save_review
from tests.helpers.rule_slice import pin_ids, subject_publications
from tests.helpers.sli_live import run_live
from tests.helpers.sli_recording import BOX1, COMMON, USER, Return
from tests.helpers.sli_worksheet import COMBINED_STANDING, QUALIFICATION, QUALIFIED_INTEREST, STANDING, Outcome, published

pytestmark = pytest.mark.live


def _lineage(outcome: Outcome, root: dict[str, Any]) -> set[str]:
    findings = {publication.finding["id"]: publication.finding for publication in outcome.forward.publications}
    seen: set[str] = set()
    pending = list(pin_ids(root))
    while pending:
        finding_id = pending.pop()
        if finding_id not in seen:
            seen.add(finding_id)
            if finding_id in findings:
                pending.extend(pin_ids(findings[finding_id]))
    return seen


class WorksheetInputWitnesses(unittest.TestCase):
    def test_linked_case_publishes_and_pins_combined_standing_and_four_answers(self) -> None:
        """W-links follows both clauses of one reviewed save into the deduction."""
        ws = Return()
        with ws.raw:
            ws.common_answers()
            saved = save_review(
                ws.log, ws.registry, ws._review("both-links"),
                borrowing_ref=ws.borrowing["autumn"], schooling_fact_id=ws.school["autumn"],
                statement_fact_id=ws.statement["cedar"], financing_response="yes", inclusion_response="yes",
                actor=USER, at="2026-10-03T10:01:00Z", submission_id="demo.submission.both-links",
                evidence_id="demo.evidence.both-links",
            )
            ws.answer("loan", "autumn", "yes")
            ws.answer("enroll", "autumn", "yes")
            outcome = run_live(ws.acts(), "demo.run.track5.new-plain")
            self.assertEqual(outcome.value(), 2500)
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "none"})
            combined = subject_publications(outcome.forward, COMBINED_STANDING)[ws.statement["cedar"]]
            self.assertEqual(combined["value"], "none")
            finding = outcome.line21["act"]["finding"]
            derived = {pin["id"] for pin in finding["pins"] if pin.get("origin") == "derived"}
            self.assertEqual(derived, {
                subject_publications(outcome.forward, symbol)[ws.statement["cedar"]]["id"]
                for symbol in (QUALIFIED_INTEREST,)
            })
            counted = subject_publications(outcome.forward, QUALIFIED_INTEREST)[ws.statement["cedar"]]
            self.assertTrue({
                subject_publications(outcome.forward, symbol)[ws.statement["cedar"]]["id"]
                for symbol in (QUALIFICATION, "tax.us.2025.sli.worksheet-standing")
            } <= {pin["id"] for pin in counted["pins"]})
            self.assertIn(combined["id"], _lineage(outcome, finding))
            for tail in COMMON:
                answer = ws.current_finding(f"tax.us.2025.f1098e.{tail}", ws.statement_keys["cedar"])
                self.assertIn(answer, _lineage(outcome, finding))
            standing = subject_publications(outcome.forward, STANDING)[ws.statement["cedar"]]
            self.assertIn(standing["id"], pin_ids(combined))
            conclusion = subject_publications(outcome.forward, "tax.us.2025.sli.statement-loan-support")[ws.statement["cedar"]]
            self.assertIn(conclusion["id"], pin_ids(standing))
            lineage = _lineage(outcome, finding)
            self.assertTrue({saved["claims"][kind]["finding_id"]
                             for kind in ("financing", "statement-inclusion")} <= lineage)

    def test_an_amount_only_correction_changes_the_deduction(self) -> None:
        """W-statement-amendment follows the reviewed Box 1 correction into replay."""
        with (ws := Return()).raw:
            ws.plain()
            previous = ws.current_finding(BOX1, ws.statement_keys["cedar"])
            ws.reviewed_amount_only("cedar", 1000.0)
            current = ws.current_finding(BOX1, ws.statement_keys["cedar"])
            outcome = run_live(ws.acts(), "demo.run.track5.amended-statement")
            self.assertEqual(outcome.value(), 1000)
            self.assertNotEqual(current, previous)
            lineage = _lineage(outcome, outcome.line21["act"]["finding"])
            self.assertIn(current, lineage)
            self.assertNotIn(previous, lineage)
            self.assertIn(ws.claims[("statement-inclusion", "autumn", "cedar")], lineage)
