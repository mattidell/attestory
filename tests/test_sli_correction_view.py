"""What the correction session shows for each named state, on the slice model.

Each case opens a committed seed, calculates it on the validated worksheet
slice through the runtime's ``coordinate_run`` seam, and reads the rows,
choices and confirmation the runtime builds from that model: standing,
support, the reason a row is named by, what was said now and before, and
which borrowing each answer belongs to. The checks are by identity (finding
ids, statement and borrowing labels from the seed), not page text.

The coordinator's line 21 view of every state here, before and after the
same correction, was compared with the slice's while this module was built
(``docs/archive/stage-4b-retired/pr3.md``). The live witness for the
correction path is
``tests/test_sli_correction_session.py::CorrectionSessionWitness::test_outcome_routes``.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Mapping

from tests.helpers import sli_recording as T4

import pytest
from packages.derivation.correction_session import (
    ENROLL_FACT_TYPE,
    LOAN_COST_FACT_TYPE,
    STATE_BASE,
    STATE_BLOCKED,
    STATE_D1,
    STATE_DUPLICATE_LABELS,
    STATE_SHARED,
    CorrectionRuntime,
    _attribute_borrowing_labels,
    _REFUSAL_INDISTINGUISHABLE,
)
from packages.derivation.runners.sli_correction_evaluation import _current_loan_cost_target
from packages.kernel.facts import fact_id_for
from tests.helpers.correction_runtime import (
    BIRCH,
    CEDAR,
    SliceCalculation,
    choice_on,
    correction_evidence,
    opened_runtime,
    row_for,
)

LINE21_SECTION = "line-sch1-21"


# Opens a committed seed and calculates it on the worksheet slice (both runners and
# the presentation model): 2 to 4.5 s a call under xdist, over the fast-lane budget.
SEEDED = pytest.mark.live


def said(row: Mapping[str, Any], fact_type: str, part: str = "current") -> Mapping[str, Any]:
    [item] = [entry for entry in row["account"]["said"][part] if entry["factType"] == fact_type]
    found: Mapping[str, Any] = item
    return found


def model_reasons(calculation: SliceCalculation, run_index: int = -1) -> list[Mapping[str, Any]]:
    """The line 21 reasons of the model written by one calculation."""
    run_id = calculation.calls[run_index]["run_id"]
    [path] = [p for p in calculation.outputs.iterdir()
              if json.loads(p.read_text("utf-8")).get("runId") == run_id]
    model = json.loads(path.read_text("utf-8"))
    [section] = [s for s in model["sections"] if s["id"] == LINE21_SECTION]
    reasons: list[Mapping[str, Any]] = section["resolved"].get("reasons", [])
    return reasons


class _State(unittest.TestCase):
    def open(self, state: str) -> tuple[CorrectionRuntime, SliceCalculation]:
        directory = TemporaryDirectory(prefix=f"demo-correction-view-{state}-")
        self.addCleanup(directory.cleanup)
        return opened_runtime(Path(directory.name), state)


@SEEDED
class BaseCorrection(_State):
    """Two forms, two borrowings; Cedar's loan-cost answer goes from yes to no."""

    def test_the_opening_offers_both_borrowings(self) -> None:
        runtime, _calculation = self.open(STATE_BASE)
        state = runtime.state()
        self.assertFalse(state["historical"])
        self.assertEqual(state["line21_value"], 2300)
        self.assertEqual({choice["borrowing_label"] for choice in state["choices"].values()},
                         {"Autumn study loan", "Spring study loan"})
        for choice in state["choices"].values():
            self.assertTrue(choice["recognition_clues"])

    def test_correcting_cedar_blocks_its_row_by_its_own_reason_and_leaves_birch(self) -> None:
        runtime, calculation = self.open(STATE_BASE)
        [opening] = list(calculation.outputs.iterdir())
        opening_bytes = opening.read_bytes()
        state = runtime.state()
        cedar, birch = choice_on(state["choices"], CEDAR), choice_on(state["choices"], BIRCH)
        chosen = runtime.choose(cedar["finding_id"])
        self.assertEqual(chosen["confirmation"]["current_answer"], "yes")

        result = runtime.confirm(chosen["token"], "no")
        self.assertEqual(result["outcome"], "saved-and-calculated")
        predecessor, successor = result["predecessor_finding_id"], result["successor_finding_id"]
        self.assertEqual(predecessor, cedar["finding_id"])
        self.assertNotEqual(successor, predecessor)
        self.assertIsNone(result["line21_value"])
        self.assertEqual(result["line21_disposition"], "blocked")

        cedar_row = row_for(result["line21_rows"], "Cedar Servicing")
        self.assertEqual(cedar_row["standing"], "loan-cost-no")
        self.assertEqual(cedar_row["support"], "not-supported")
        self.assertEqual(cedar_row["status"]["kind"], "named-by-reason")
        # The row carries the sentence of the line 21 reason that names
        # Cedar's statement, resolved through the row's own reason index.
        [cedar_reason] = [reason for reason in model_reasons(calculation)
                          if reason["statementLabel"]["lender"] == "Cedar Servicing"]
        self.assertEqual(cedar_row["reasonSentences"], [cedar_reason["sentence"]])
        # And that reason is the one this correction causes: the loan did not
        # pay only for school costs.
        self.assertIn("did not pay only for school costs", cedar_reason["sentence"])
        now = said(cedar_row, LOAN_COST_FACT_TYPE)
        self.assertEqual((now["findingId"], now["response"]), (successor, "no"))
        self.assertIn(predecessor, {item["findingId"] for item in cedar_row["account"]["said"]["history"]})

        birch_row = row_for(result["line21_rows"], "Birch Servicing")
        self.assertEqual(birch_row["standing"], "none")
        self.assertEqual(birch_row["support"], "plain-case-supported")
        self.assertNotIn("reasonSentences", birch_row)
        [birch_answer] = [item for item in birch_row["basis"]["answers"]
                          if item["factType"] == LOAN_COST_FACT_TYPE]
        self.assertEqual(birch_answer["findingId"], birch["finding_id"])

        self.assertEqual(opening.read_bytes(), opening_bytes)
        self.assertEqual(len(correction_evidence(runtime._log.read().acts)), 1)
        self.assertEqual(runtime.resolve(predecessor)["status"], "superseded")
        self.assertEqual(runtime.resolve(predecessor)["current_finding_id"], successor)
        self.assertEqual(runtime.resolve(successor)["status"], "current")
        self.assertEqual(choice_on(runtime.state()["choices"], BIRCH)["finding_id"], birch["finding_id"])


@SEEDED
class SharedBorrowing(_State):
    """One borrowing on two forms: one choice, and one correction reaches both."""

    def test_one_correction_reaches_both_forms(self) -> None:
        runtime, _calculation = self.open(STATE_SHARED)
        state = runtime.state()
        [choice] = list(state["choices"].values())
        self.assertEqual(choice["borrowing_label"], "Autumn study loan")
        self.assertEqual({form["lender"] for form in choice["forms"]}, {"Cedar Servicing", "Birch Servicing"})

        chosen = runtime.choose(choice["finding_id"])
        self.assertEqual(set(chosen["confirmation"]["forms_using_this_answer_now"]), {CEDAR, BIRCH})
        result = runtime.confirm(chosen["token"], "no")
        self.assertEqual(result["outcome"], "saved-and-calculated")
        cedar_row = row_for(result["line21_rows"], "Cedar Servicing")
        birch_row = row_for(result["line21_rows"], "Birch Servicing")
        self.assertEqual(cedar_row["standing"], "loan-cost-no")
        self.assertEqual(birch_row["standing"], "loan-cost-no")
        cedar_item, birch_item = said(cedar_row, LOAN_COST_FACT_TYPE), said(birch_row, LOAN_COST_FACT_TYPE)
        self.assertEqual(cedar_item["findingId"], result["successor_finding_id"])
        self.assertEqual(birch_item["findingId"], result["successor_finding_id"])
        self.assertEqual(cedar_item["response"], "no")
        self.assertEqual(cedar_item["borrowingLabel"], "Autumn study loan")
        self.assertEqual(birch_item["borrowingLabel"], "Autumn study loan")

    def test_an_inclusion_on_two_forms_carries_its_borrowing_on_both(self) -> None:
        ws = T4.Workspace()
        with ws.raw:
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.link("statement-inclusion", "autumn", "birch")
            acts = ws.acts()
            cedar_inclusion_id = ws.current_finding(
                T4.INCL, ws.statement_keys["cedar"] + (("borrowing", ws.borrowing["autumn"]),))
            birch_inclusion_id = ws.current_finding(
                T4.INCL, ws.statement_keys["birch"] + (("borrowing", ws.borrowing["autumn"]),))
            registry = ws.registry
        rows = [
            {"account": {"said": {"current": [
                {"findingId": finding_id, "factType": T4.INCL, "response": "yes"}], "history": []}}}
            for finding_id in (cedar_inclusion_id, birch_inclusion_id)
        ]
        for row in _attribute_borrowing_labels(rows, acts, registry):
            [item] = row["account"]["said"]["current"]
            self.assertEqual(item["borrowingLabel"], "Autumn study loan")


@SEEDED
class DuplicateLabels(_State):
    """Two borrowings share a label; their clues tell them apart. A third
    pair is identical and cannot be reviewed."""

    def test_the_same_label_is_offered_twice_with_different_clues(self) -> None:
        runtime, _calculation = self.open(STATE_DUPLICATE_LABELS)
        starlight = [c for c in runtime.state()["choices"].values()
                     if c["borrowing_label"] == "Starlight study loan"]
        self.assertEqual(len(starlight), 2)
        self.assertTrue(all(choice["recognition_clues"] for choice in starlight))
        self.assertEqual(len({tuple(choice["recognition_clues"]) for choice in starlight}), 2)
        for choice in starlight:
            self.assertEqual(runtime.choose(choice["finding_id"])["status"], "current")

    def test_the_identical_pair_is_not_offered_and_is_refused_without_writing(self) -> None:
        runtime, _calculation = self.open(STATE_DUPLICATE_LABELS)
        finding_id, _borrowing = _current_loan_cost_target(
            runtime._log.read().acts, runtime.registry, borrowing_label="Twin study loan")
        before = runtime._log.read().revision
        self.assertNotIn(finding_id, runtime.state()["choices"])
        chosen = runtime.choose(finding_id)
        self.assertEqual(chosen["status"], "indistinguishable")
        self.assertEqual(chosen["reason"], _REFUSAL_INDISTINGUISHABLE)
        self.assertEqual(runtime._log.read().revision, before)


@SEEDED
class BlockedNoToYes(_State):
    """Cedar's answer is no, so line 21 is blocked; correcting it to yes unblocks."""

    def test_correcting_no_to_yes_unblocks_the_form(self) -> None:
        runtime, _calculation = self.open(STATE_BLOCKED)
        state = runtime.state()
        self.assertIsNone(state["line21_value"])
        self.assertEqual(state["line21_disposition"], "blocked")
        cedar = choice_on(state["choices"], CEDAR)
        self.assertEqual(cedar["borrowing_label"], "Autumn study loan")
        chosen = runtime.choose(cedar["finding_id"])
        self.assertEqual(chosen["confirmation"]["current_answer"], "no")

        result = runtime.confirm(chosen["token"], "yes")
        self.assertEqual(result["outcome"], "saved-and-calculated")
        self.assertEqual(result["line21_disposition"], "published_value")
        self.assertIsNotNone(result["line21_value"])
        cedar_row = row_for(result["line21_rows"], "Cedar Servicing")
        self.assertEqual(cedar_row["standing"], "none")
        self.assertEqual(row_for(result["line21_rows"], "Birch Servicing")["standing"], "none")
        now = said(cedar_row, LOAN_COST_FACT_TYPE)
        self.assertEqual(now["response"], "yes")
        self.assertEqual(now["borrowingLabel"], "Autumn study loan")
        self.assertIn(cedar["finding_id"], {item["findingId"] for item in cedar_row["account"]["said"]["history"]})


def _d1_identities(runtime: CorrectionRuntime) -> dict[str, str]:
    """The D1 seed's answer and relationship ids (``seed_acts_d1`` in
    ``tools/generate_sli_correction_t1_fixtures.py``)."""
    from tools.generate_sli_correction_t1_fixtures import Return as SeedReturn

    acts = runtime._log.read().acts
    borrowing = SeedReturn.BORROWING
    cedar = SeedReturn.STATEMENT_KEYS["cedar"]

    def current(fact_type: str, keys: tuple[tuple[str, str], ...]) -> str:
        return str(T4._current_source_finding(tuple(acts), runtime.registry, fact_id_for(fact_type, keys))["id"])

    return {
        "spring_denial": current(
            "tax.us.2025.sli.statement-inclusion-denied", cedar + (("borrowing", borrowing["spring"]),)),
        "autumn_loan": current(T4.LOAN, (("borrowing", borrowing["autumn"]),)),
        "autumn_financing": current(
            T4.FIN, (("borrowing", borrowing["autumn"]),) + SeedReturn.SCHOOL_KEYS["autumn"]),
        "autumn_ref": borrowing["autumn"],
        "spring_loan": current(T4.LOAN, (("borrowing", borrowing["spring"]),)),
        "spring_enroll": current(T4.ENROLL, (("borrowing", borrowing["spring"]),)),
        "spring_financing": current(
            T4.FIN, (("borrowing", borrowing["spring"]),) + SeedReturn.SCHOOL_KEYS["spring"]),
        "autumn_inclusion": current(T4.INCL, cedar + (("borrowing", borrowing["autumn"]),)),
    }


def _answer_labels(items: list[Mapping[str, Any]]) -> dict[str, Any]:
    return {item["findingId"]: item.get("borrowingLabel") for item in items
            if item.get("factType") in (LOAN_COST_FACT_TYPE, ENROLL_FACT_TYPE)}


@SEEDED
class D1Attribution(_State):
    """Cedar carries Autumn (included) and Spring (inclusion denied), so its
    row shows answers from two borrowings. Each answer carries its own
    borrowing, found by identity, never by position or count."""

    def test_each_answer_and_relationship_carries_its_own_borrowing(self) -> None:
        runtime, _calculation = self.open(STATE_D1)
        ids = _d1_identities(runtime)
        state = runtime.state()
        cedar_row = row_for(state["line21_rows"], "Cedar Servicing")
        current = cedar_row["account"]["said"]["current"]
        labels = {item["findingId"]: item.get("borrowingLabel") for item in current}
        self.assertEqual(labels[ids["autumn_loan"]], "Autumn study loan")
        self.assertEqual(labels[ids["spring_loan"]], "Spring study loan")
        self.assertEqual(labels[ids["autumn_financing"]], "Autumn study loan")
        self.assertEqual(labels[ids["spring_financing"]], "Spring study loan")
        self.assertEqual(labels[ids["autumn_inclusion"]], "Autumn study loan")
        # Spring's denied inclusion is a current answer on Cedar's row, and
        # Spring's own answers are recorded there but not used.
        self.assertEqual(labels[ids["spring_denial"]], "Spring study loan")
        self.assertEqual({item["findingId"] for item in cedar_row["account"]["recordedNotUsed"]},
                         {ids["spring_loan"], ids["spring_enroll"]})
        [autumn] = [c for c in state["choices"].values() if c["borrowing_ref"] == ids["autumn_ref"]]
        self.assertEqual(autumn["finding_id"], ids["autumn_loan"])

    def test_correcting_autumn_keeps_every_answer_on_its_own_borrowing(self) -> None:
        runtime, _calculation = self.open(STATE_D1)
        ids = _d1_identities(runtime)
        [autumn] = [c for c in runtime.state()["choices"].values() if c["borrowing_ref"] == ids["autumn_ref"]]
        chosen = runtime.choose(autumn["finding_id"])
        self.assertEqual(chosen["confirmation"]["borrowing_label"], "Autumn study loan")
        result = runtime.confirm(chosen["token"], "no")
        self.assertEqual(result["outcome"], "saved-and-calculated")
        self.assertEqual(result["predecessor_finding_id"], ids["autumn_loan"])

        cedar_row = row_for(result["line21_rows"], "Cedar Servicing")
        now = _answer_labels(cedar_row["account"]["said"]["current"])
        before = _answer_labels(cedar_row["account"]["said"]["history"])
        self.assertEqual(now[result["successor_finding_id"]], "Autumn study loan")
        self.assertEqual(before[ids["autumn_loan"]], "Autumn study loan")
        self.assertEqual(now[ids["spring_loan"]], "Spring study loan")
        # The newer no now contradicts the older yes on this form, so the
        # row is named by a reason, and the one answer recorded but not used
        # is the older yes, not Spring's.
        self.assertEqual(cedar_row["status"]["kind"], "named-by-reason")
        self.assertEqual(len(cedar_row["reasonSentences"]), 1)
        [unused] = cedar_row["account"]["recordedNotUsed"]
        self.assertEqual(unused["findingId"], cedar_row["account"]["said"]["olderAnswer"]["findingId"])


if __name__ == "__main__":
    unittest.main()
