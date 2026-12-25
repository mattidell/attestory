"""What each form's line 21 row says counted it, on core v1.

Each case is recorded through the Track 1 populations and read from the
worksheet slice. The rows are the presentation model.
"""
from __future__ import annotations

import unittest
from typing import Any, cast

import pytest

import tests.test_sli_relationship_recording as track14
import tests.test_sli_track1_combined_standing as track1
import tests.test_sli_track5_worksheet_integration as track5
from packages.kernel.facts import fact_id_for
from tests.support import act, demo_entity
from tests.helpers.sli_worksheet import Outcome, run_worksheet

BOX2 = track5.BOX2
BOX1 = track5.BOX1
REPLACED = track5.REPLACED


def _run(ws: track5.Return, name: str, *, neighbors: bool = False) -> Outcome:
    """Both runners on the worksheet slice. Account rows come from its model."""
    return run_worksheet(
        ws.acts(), f"demo.run.track2.{name}", subject_id=track5.USER, neighbors=neighbors,
    )


def _row(outcome: Outcome, ws: track5.Return, statement: str) -> dict[str, Any]:
    keys = dict(ws.statement_keys[statement])
    want = {"lender": keys["lender"], "statement": keys["statement"], "taxYear": keys["tax-year"]}
    matches = [row for row in outcome.model["line21Explanation"]["rows"] if row.get("statementKeys") == want]
    if len(matches) != 1:
        raise AssertionError(f"{statement} matched {len(matches)} rows")
    return cast(dict[str, Any], matches[0])


def _prepare_row(name: str) -> tuple[Outcome, dict[str, dict[str, Any]]]:
    spec = track1.SPECS[name]
    ws = track5.Return(wages=spec.wages, amounts=spec.amounts, neighbors=False)
    with ws.raw:
        spec.populate(ws)
        track1.adopt_v42(ws)
        outcome = _run(ws, name)
        return outcome, {statement: _row(outcome, ws, statement) for statement in spec.amounts}


def _assert_reason_keys(test: unittest.TestCase, outcome: Outcome, row: dict[str, Any]) -> None:
    keys = row["statementKeys"]
    reasons = outcome.line21["reasons"]
    test.assertTrue(row["status"]["reasonIndices"])
    for index in row["status"]["reasonIndices"]:
        fact_id = reasons[index]["factId"]
        test.assertIn(f"lender={keys['lender']}", fact_id)
        test.assertIn(f"statement={keys['statement']}", fact_id)


def _routes(rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {statement: row.get("qualifiedBy") for statement, row in rows.items()}


class Track2Explanation(unittest.TestCase):
    def _case(
        self, name: str, disposition: str, routes: dict[str, str | None], *, sentence: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        outcome, rows = _prepare_row(name)
        self.assertEqual(outcome.line21["disposition"], disposition)
        self.assertEqual(_routes(rows), routes)
        if disposition == "blocked":
            self.assertNotIn("working", outcome.model["line21Explanation"])
        else:
            self.assertEqual(outcome.line21["value"], 2500)
            self.assertFalse(outcome.line21.get("reasons"))
        if sentence is not None:
            _assert_reason_keys(self, outcome, rows["cedar"])
            reason = outcome.line21["reasons"][rows["cedar"]["status"]["reasonIndices"][0]]
            self.assertIn(sentence, reason["sentence"])
        return rows

    def test_k0a_old_only_counts_on_the_older_answer(self) -> None:
        rows = self._case("K0a", "published_value", {"cedar": "older-answer", "birch": "older-answer"})
        self.assertEqual((rows["cedar"]["amount"], rows["birch"]["amount"]), (3000, 1800))
        self.assertEqual(rows["cedar"]["answers"], [])

    @pytest.mark.live  # rule-slice case: 2.4 s per call on CI runners; runs in verify
    def test_k0b_plain_case_counts_on_the_loan_record(self) -> None:
        rows = self._case("K0b", "published_value", {"cedar": "loan-record", "birch": "loan-record"})
        for row in rows.values():
            self.assertTrue(any("Box 1 holds no loan" in sentence for sentence in row["takenAsGiven"]))

    def test_k1_plain_case_beside_an_older_yes(self) -> None:
        self._case("K1", "published_value", {"cedar": "loan-record", "birch": "older-answer"})

    def test_k3_plain_case_beside_an_old_only_sibling(self) -> None:
        self._case("K3", "published_value", {"cedar": "loan-record", "birch": "older-answer"})

    def test_k2_older_no_blocks_and_keeps_the_sibling(self) -> None:
        self._case("K2", "blocked", {"cedar": None, "birch": "older-answer"}, sentence="answered no")

    def test_l9a_missing_loan_cost_counts_on_the_older_answer(self) -> None:
        """The missing answer does not leave the statement waiting."""
        self._case("L9a", "published_value", {"cedar": "older-answer", "birch": "older-answer"})

    def test_k9_withdrawn_inclusion_counts_on_the_older_answer(self) -> None:
        self._case("K9-after", "published_value", {"cedar": "older-answer", "birch": "older-answer"})

    @pytest.mark.live  # slice case: 1.3 s per call on a CI verify shard, up to 3x that in quick; runs in verify
    def test_denied_loan_keeps_its_answers_correctable(self) -> None:
        rows = self._case(
            "denied-loan-no", "published_value", {"cedar": "older-answer", "birch": "older-answer"})
        self.assertEqual({answer["response"] for answer in rows["cedar"]["answers"]}, {"yes", "no"})
        self.assertEqual(rows["birch"]["answers"], [])

    def test_u3_cannot_tell_counts_nothing_on_cedar(self) -> None:
        self._case("U3", "blocked", {"cedar": None, "birch": "older-answer"}, sentence="cannot tell")

    def test_m1_contradiction_counts_nothing_on_cedar(self) -> None:
        self._case("M1", "blocked", {"cedar": None, "birch": "older-answer"}, sentence="school costs")

    def test_k6_component_block_counts_nothing_on_cedar(self) -> None:
        self._case("K6", "blocked", {"cedar": None, "birch": "older-answer"}, sentence="not all of the interest on this statement qualifies")

    @pytest.mark.live  # rule-slice case: 2.5 s per call on CI runners; runs in verify
    def test_two_forms_one_label_match_by_statement_keys(self) -> None:
        ws = track5.Return(wages=50000, amounts={}, neighbors=False)
        with ws.raw:
            def add_entity(entity_id: str, label: str, kind: str) -> None:
                revision = ws.log.read().revision
                ws.log.append(
                    act(revision, "entity-introduced", {"entity": demo_entity(entity_id, label, kind)}),
                    expected_revision=revision,
                )

            add_entity("demo.track2.lender.twin1", "Twin Lender", "tax.us.student-loan-lender")
            add_entity("demo.track2.statement.twin1", "Twin Statement", "tax.us.1098e-statement")
            add_entity("demo.track2.lender.twin2", "Twin Lender", "tax.us.student-loan-lender")
            add_entity("demo.track2.statement.twin2", "Twin Statement", "tax.us.1098e-statement")
            keys = {
                "twin1": (("lender", "demo.track2.lender.twin1"), ("statement", "demo.track2.statement.twin1"), ("tax-year", "2025")),
                "twin2": (("lender", "demo.track2.lender.twin2"), ("statement", "demo.track2.statement.twin2"), ("tax-year", "2025")),
            }
            for name, amount in (("twin1", 1100.0), ("twin2", 1300.0)):
                track14._append_source(ws.log, ws.registry, BOX2, keys[name], False, f"track2-box2-{name}")
                track14._append_source(ws.log, ws.registry, BOX1, keys[name], amount, f"track2-box1-{name}")
                ws.statement_keys[name] = keys[name]
                ws.statement[name] = fact_id_for(BOX1, keys[name])
                ws.old_answers(name, values={REPLACED: "no"})
            track1._link_complete(ws, "autumn", "autumn", "twin1")
            track1._link_complete(ws, "spring", "spring", "twin2")
            track1.adopt_v42(ws)
            outcome = _run(ws, "same-label")
            rows = [_row(outcome, ws, name) for name in ("twin1", "twin2")]
        self.assertEqual(outcome.line21["disposition"], "blocked")
        self.assertNotIn("working", outcome.model["line21Explanation"])
        self.assertEqual({row["statementLabel"]["statement"] for row in rows}, {"Twin Statement"})
        self.assertNotEqual(rows[0]["statementKeys"], rows[1]["statementKeys"])
        for row in rows:
            self.assertNotIn("qualifiedBy", row)
            _assert_reason_keys(self, outcome, row)
        self.assertNotEqual(rows[0]["status"]["reasonIndices"], rows[1]["status"]["reasonIndices"])


if __name__ == "__main__":
    unittest.main()
