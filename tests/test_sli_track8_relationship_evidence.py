"""Track 8 evidence boundary for borrowing relationships.

The supported production surface records Form 1098-E statement amounts and
the statement-level witnesses in ``f1098e.bundle.json``. These tests run that
statement path on the reader slice and read its calculation view. The
synthetic act list is assembled by the existing Track 6 test helper; it is
not a production ordinary-fact producer for schooling or borrowing
relationships.
"""

from __future__ import annotations

import json
import unittest
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.production_resolver import Refusal, resolve_production_package
from packages.kernel.findings import FindingModelError, project
from tests.helpers.sli_reader_slice import run_reader
from tests.helpers.sli_reader_surface import (
    ROOT, PreparedCase, prepare_case, prototype_relationship_acts, snapshot, track6b_generator,
)
from tests.helpers.view_model import build_view_model


def _read(
    acts: list[dict[str, Any]], case: PreparedCase, run_id: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Reader-slice snapshots and the calculation view for one act prefix."""
    generator = track6b_generator()
    outcome = run_reader(case.package, case.validation, acts, run_id, subject_id=generator.USER)
    return snapshot(outcome.forward), snapshot(outcome.reference), build_view_model(outcome)


def _route_publication(snapshot: dict[str, Any], generator: Any, statement: str) -> tuple[Any, ...]:
    statement_fact_id = (
        f"{generator.BOX1}|lender=demo.lender.reader.{statement.lower()},"
        f"statement=demo.statement.reader.{statement.lower()},tax-year=2025"
    )
    symbol = f"{generator.COUNT}|{statement_fact_id}"
    return next(row for row in snapshot["publications"] if row[0] == symbol)


class CurrentStatementPath(unittest.TestCase):
    @pytest.mark.live  # rule-slice case: 2.3 s per call on CI runners; runs in verify
    def test_two_equal_manual_link_rows_correct_and_recover_with_statement_isolation(self) -> None:
        generator = track6b_generator()
        case, initial_acts, corrected_acts, retracted_finding = prototype_relationship_acts(generator)
        link_rule = next(member for member in case.validation.resolved_members
                         if member.get("id") == generator.LINKER)

        # These claims are distinct records with equal values. Before the
        # correction, the admitted package and both runners retain both rows.
        before_forward, before_reference, saved_before = _read(
            initial_acts, case, "demo.track8.relationship.before",
        )
        self.assertEqual(before_forward, before_reference)
        before_s1 = _route_publication(before_forward, generator, "S1")
        self.assertEqual(before_s1[1], "2")
        before_s1_pins = {pin["id"] for pin in before_s1[2] if pin.get("role") == "input"}
        self.assertEqual(before_s1_pins, {
            "demo.f1098e.box1.0",
            "demo.finding.track8.statement-borrowing.s1.a",
            "demo.finding.track8.statement-borrowing.s1.b",
        })
        self.assertIn({"role": "computation", "id": generator.LINKER, "version": link_rule["version"]}, before_s1[2])
        self.assertEqual(
            [act["payload"]["finding"]["value"] for act in initial_acts
             if act.get("kind") == "assertion"
             and act.get("payload", {}).get("finding", {}).get("id") in before_s1_pins
             and "statement-borrowing.s1." in act["payload"]["finding"]["id"]],
            [{}, {}],
        )

        after_forward, after_reference, saved_after = _read(
            corrected_acts, case, "demo.track8.relationship.after",
        )
        self.assertEqual(after_forward, after_reference)
        route_s1 = _route_publication(after_forward, generator, "S1")
        route_s2 = _route_publication(after_forward, generator, "S2")
        s1_pins = {pin["id"] for pin in route_s1[2] if pin.get("role") == "input"}
        self.assertEqual(route_s1[1], "1")
        self.assertEqual(s1_pins, {"demo.f1098e.box1.0", "demo.finding.track8.statement-borrowing.s1.b"})
        self.assertNotIn(retracted_finding, s1_pins)
        self.assertEqual(route_s2[1], "1")
        self.assertEqual({pin["id"] for pin in route_s2[2] if pin.get("role") == "input"},
                         {"demo.f1098e.box1.1", "demo.finding.track8.statement-borrowing.s2.a"})
        self.assertIn({"role": "computation", "id": generator.LINKER, "version": link_rule["version"]}, route_s1[2])
        self.assertIn({"role": "computation", "id": generator.LINKER, "version": link_rule["version"]}, route_s2[2])

        before_groups = {group["statementLabel"]["statement"]: group
                         for group in saved_before["calculationView"]["groups"]}
        groups = {group["statementLabel"]["statement"]: group
                  for group in saved_after["calculationView"]["groups"]}
        self.assertEqual(before_groups["S1"]["statementOutcome"]["route"]["value"], "2")
        before_s1_route = before_groups["S1"]["statementOutcome"]["route"]
        self.assertEqual(
            {pin["id"] for pin in before_s1_route["pins"] if pin.get("role") == "input"},
            {"demo.f1098e.box1.0", "demo.finding.track8.statement-borrowing.s1.a",
             "demo.finding.track8.statement-borrowing.s1.b"},
        )
        self.assertIn({"role": "computation", "id": generator.LINKER, "version": link_rule["version"]},
                      before_s1_route["pins"])
        s1, s2 = groups["S1"], groups["S2"]
        s1_route_pins = {pin["id"] for pin in s1["statementOutcome"]["route"]["pins"]
                         if pin.get("role") == "input"}
        s2_route_pins = {pin["id"] for pin in s2["statementOutcome"]["route"]["pins"]
                         if pin.get("role") == "input"}
        self.assertEqual(s1_route_pins, {"demo.f1098e.box1.0", "demo.finding.track8.statement-borrowing.s1.b"})
        self.assertEqual(s2_route_pins, {"demo.f1098e.box1.1", "demo.finding.track8.statement-borrowing.s2.a"})
        self.assertIn("borrowing=demo.track8.borrowing.a", json.dumps(s2))
        self.assertEqual(s1["statementOutcome"]["route"]["value"], "1")
        self.assertEqual(s2["statementOutcome"]["route"]["value"], "1")
        self.assertEqual(s2["value"], "700.0")
        self.assertEqual(before_groups["S2"], s2)
        # These snapshots have a current connection and its input identity,
        # but no schooling record or adopted mixed-period tax result. The
        # route meaning "linked" does not imply a tax classification.

    @pytest.mark.live  # slice case: 1.9 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_genuine_silence_differs_from_present_link_without_borrowing_identity(self) -> None:
        generator = track6b_generator()
        case = prepare_case(generator, "ordinary", ROOT)
        # The no-link control reads the prepared acts unchanged.
        no_link_acts = json.loads(json.dumps(case.acts))
        acts = case.acts
        adoption = acts.pop()
        malformed_fact_id = (
            f"{generator.LINKS}|lender=demo.lender.reader.s1,"
            "statement=demo.statement.reader.s1,tax-year=2025"
        )
        acts.append({
            "schema": "act.v1", "act_id": "demo.track8.unresolved-link",
            "actor": generator.USER, "at": "2026-09-28T14:00:00Z",
            "committed_against": len(acts), "kind": "assertion",
            "payload": {"finding": generator._attested(
                "demo.finding.track8.unresolved-link", malformed_fact_id, {})},
        })
        acts.append(adoption)
        acts = generator._renumber(acts)

        schemas = DerivationSchemas()
        resolved = resolve_production_package(
            acts, run_scope=generator.SCOPE, scope_user=generator.USER,
            workspace_revision=len(acts), surface=generator._surface(case.surface), schemas=schemas,
        )
        self.assertNotIsInstance(resolved, Refusal)
        # Package resolution accepts the graph; kernel projection then
        # rejects a present link without the fact type's required borrowing
        # key. It cannot become a saved unresolved-link disposition.
        with self.assertRaisesRegex(FindingModelError, "finding references unknown fact"):
            project(tuple(dict(act) for act in acts), schemas.registry)

        # In the no-link control the same package runs and records the
        # existing zero-link route, which is genuine silence.
        no_link_forward, no_link_reference, silence_model = _read(
            no_link_acts, case, "demo.track8.relationship.silence",
        )
        self.assertEqual(no_link_forward, no_link_reference)
        no_link_route = _route_publication(no_link_forward, generator, "S1")
        self.assertEqual(no_link_route[1], "0")
        self.assertEqual({pin["id"] for pin in no_link_route[2] if pin.get("role") == "input"},
                         {"demo.f1098e.box1.0"})
        silence_s1 = next(group for group in silence_model["calculationView"]["groups"]
                          if group["statementLabel"]["statement"] == "S1")
        # The bare route is this prototype reader's no-link route, not a
        # schooling eligibility conclusion or proof of the milestone default.
        self.assertEqual(silence_s1["statementOutcome"]["route"]["interpretation"], "bare")


if __name__ == "__main__":
    unittest.main()
