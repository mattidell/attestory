"""What a person sees as a statement moves through the layered walk.

Defaults on, one child overridden, a child unresolved, the shortcut answered,
then the two ways an answer can contradict the shortcut. Read from the
worksheet slice's view model. The last case is the live witness for confirming
a supersession through the correction session.
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.correction_session import RUN_SCOPE, SCOPE_USER, CorrectionRuntime
from packages.derivation.supersession import AdoptedPackage
from packages.tax.answer_supersession import Answer, record_answers_durably
from packages.tax.posture_recording import ORDINARY_DEFAULTS, set_posture
from packages.tax.sli_relationship_recording import LOAN_COST
from tests.helpers.correction_runtime import SliceCalculation, core_calculations_surface, session_workspace
from tests.helpers.sli_recording import USER, Return
from tests.helpers.sli_worksheet import Outcome, run_worksheet, worksheet_slice

ROOT = Path(__file__).resolve().parents[1]
NODE = "tax.us.2025.sli.loan-qualifies"
NODE_SYMBOL = NODE + "-effective"
CHILD = "tax.us.2025.f1098e.no-related-person-interest"
AT = "2026-10-03T11:00:00Z"


def _run(ws: Return) -> Outcome:
    return run_worksheet(ws.acts(), "demo.run.sli.walk", subject_id=USER)


def _node(outcome: Outcome) -> dict[str, Any]:
    [node] = [n for n in outcome.model["assumptionTree"]["nodes"].values()
              if n["symbol"].startswith(NODE_SYMBOL + "|")]
    found: dict[str, Any] = node
    return found


def _row(outcome: Outcome) -> dict[str, Any]:
    [row] = outcome.model["line21Explanation"]["rows"]
    found: dict[str, Any] = row
    return found


def _sources(items: list[dict[str, Any]]) -> set[str]:
    return {item["source"] for item in items}


def _on(ws: Return) -> None:
    set_posture(ws.log, posture=ORDINARY_DEFAULTS, default="on", overrides={},
                submission_id="demo.sli.walk.defaults", actor=USER, at=AT, expected_revision=ws.log.read().revision)


def _save(ws: Return, fact_type: str, value: str) -> None:
    sl = worksheet_slice()
    record_answers_durably(
        ws.log, AdoptedPackage(sl.package, sl.members, sl.schemas),
        answers=[Answer(fact_type, dict(ws.statement_keys["cedar"]), value)],
        submission_id="demo.walk." + fact_type, actor=USER, at=AT, expected_revision=ws.log.read().revision)


class Walk(unittest.TestCase):
    def test_defaults_on_computes_the_line_and_shows_what_was_assumed(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            _on(ws)
            outcome = _run(ws)
        self.assertEqual(outcome.line21["disposition"], "published_value")
        node = _node(outcome)
        self.assertEqual((node["status"], node["level"], node["value"]), ("published", "standing_default", "yes"))
        self.assertIn(CHILD, _sources(node["assumed"]))
        self.assertEqual(node["said"], [])
        self.assertTrue(node["leftWithPerson"])
        self.assertEqual(_row(outcome)["qualifiedBy"], "loan-qualification")

    def test_one_child_answered_no_fails_the_node_and_keeps_the_others_assumed(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            _on(ws)
            _save(ws, CHILD, "no")
            outcome = _run(ws)
        node = _node(outcome)
        self.assertEqual((node["level"], node["value"]), ("granular", "no"))
        self.assertEqual(_sources(node["said"]), {CHILD})
        self.assertNotIn("qualifiedBy", _row(outcome))

    def test_an_unresolved_child_is_named_and_counts_nothing(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            _on(ws)
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.answer("loan", "autumn", "cannot-tell")
            outcome = _run(ws)
        node = _node(outcome)
        self.assertEqual((node["status"], node["code"]), ("blocked", "DEPENDENCY_INVALID"))
        self.assertIn("tax.us.2025.sli.statement-loan-cost-answer", _sources(node["unresolved"]))
        self.assertEqual(outcome.line21["disposition"], "blocked")
        row = _row(outcome)
        self.assertNotIn("qualifiedBy", row)
        self.assertEqual([item["response"] for item in row["answers"]], ["cannot-tell"])

    def test_the_shortcut_answer_is_shown_as_said(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            _save(ws, NODE, "yes")
            outcome = _run(ws)
        node = _node(outcome)
        self.assertEqual((node["level"], node["value"]), ("shortcut", "yes"))
        self.assertIn(NODE, _sources(node["said"]))
        self.assertEqual(node["assumed"], [])
        self.assertEqual(_row(outcome)["qualifiedBy"], "loan-qualification")

    def test_a_loan_record_counts_while_the_qualification_stays_unanswered(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            ws.plain()
            outcome = _run(ws)
        self.assertEqual(outcome.line21["disposition"], "published_value")
        self.assertEqual(_node(outcome)["code"], "DEPENDENCY_ABSENT")
        row = _row(outcome)
        self.assertEqual(row["qualifiedBy"], "loan-record")
        self.assertTrue(row["takenAsGiven"] and row["leftWithPerson"])

    def test_a_shortcut_against_a_recorded_child_shows_both_sides(self) -> None:
        with (ws := Return(neighbors=False)).raw:
            _save(ws, NODE, "yes")
            ws.old_answers(values={"no-related-person-interest": "no"})
            outcome = _run(ws)
        node = _node(outcome)
        self.assertEqual(node["code"], "LAYER_CONFLICT")
        self.assertEqual(node["conflict"]["shortcut"]["source"], NODE)
        self.assertEqual(_sources(node["conflict"]["children"]), {CHILD})
        self.assertEqual(outcome.line21["disposition"], "blocked")
        self.assertNotIn("qualifiedBy", _row(outcome))


@pytest.mark.live
class ConfirmInTheCorrectionSession(unittest.TestCase):
    def test_an_answer_against_the_shortcut_is_saved_only_after_confirmation(self) -> None:
        with (ws := Return(neighbors=False)).raw, tempfile.TemporaryDirectory(prefix="demo-walk-") as raw:
            ws.plain()
            _save(ws, NODE, "yes")
            shortcut = ws.current_finding(NODE, ws.statement_keys["cedar"])
            loan_cost = ws.current_finding(LOAN_COST, (("borrowing", ws.borrowing["autumn"]),))
            saved = Path(raw) / "saved.json"
            saved.write_text(json.dumps({"line21Explanation": {"rows": []}}), encoding="utf-8")
            runtime = CorrectionRuntime(
                session_workspace(Path(raw)), repo_root=ROOT, surface=core_calculations_surface(),
                run_scope=RUN_SCOPE, scope_user=SCOPE_USER, saved_presentation_path=saved,
                saved_run_id="demo.walk.saved", seed_acts=ws.acts())
            runtime.coordinate_run = SliceCalculation()

            def rules() -> dict[str, Any]:
                return {name: copy.deepcopy(value) for name, value in vars(runtime.registry).items()
                        if name[0] != "_"}

            rules_before = rules()
            chosen = runtime.choose(loan_cost)
            self.assertEqual(chosen["status"], "current", chosen)
            token = chosen["token"]
            before = runtime._log.read()
            self.assertEqual(rules(), rules_before)

            [notice] = chosen["confirmation"]["replaces"]
            self.assertEqual((notice["answer"], notice["can_replace"]), ("no", True))

            asked = runtime.confirm(token, "no")

            self.assertEqual(asked["outcome"], "confirm-supersession")
            self.assertEqual(asked["supersede"], [shortcut])
            [earlier] = asked["earlier_answers"]
            self.assertEqual(notice["earlier_answers"], [earlier])
            self.assertEqual(earlier["answer"], "yes")
            self.assertIn("Cedar", earlier["about"])
            self.assertTrue(earlier["question"])
            self.assertEqual(runtime._log.read(), before)
            stale = runtime.confirm(token, "no", revision=asked["revision"] - 1, supersede=asked["supersede"])
            self.assertEqual(stale["outcome"], "confirm-supersession")
            self.assertEqual(runtime._log.read(), before)

            result = runtime.confirm(token, "no", revision=asked["revision"], supersede=asked["supersede"])

            self.assertEqual(result["outcome"], "saved-and-calculated")
            self.assertEqual(result["line21_disposition"], "blocked")
            [row] = result["line21_rows"]
            self.assertNotIn("qualifiedBy", row)
            self.assertEqual([a["response"] for a in row["answers"] if a["factType"] == LOAN_COST], ["no"])
            self.assertEqual(runtime.resolve(loan_cost)["status"], "superseded")
            self.assertEqual(runtime.resolve(shortcut)["status"], "not-a-target")

    def test_the_current_answer_is_checked_too_on_every_review(self) -> None:
        with (ws := Return(neighbors=False)).raw, tempfile.TemporaryDirectory(prefix="demo-walk-") as raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            _save(ws, NODE, "yes")
            # The record already holds both answers, because this save skips the guard.
            ws.answer("loan", "autumn", "no")
            loan_cost = ws.current_finding(LOAN_COST, (("borrowing", ws.borrowing["autumn"]),))
            saved = Path(raw) / "saved.json"
            saved.write_text(json.dumps({"line21Explanation": {"rows": []}}), encoding="utf-8")
            runtime = CorrectionRuntime(
                session_workspace(Path(raw)), repo_root=ROOT, surface=core_calculations_surface(),
                run_scope=RUN_SCOPE, scope_user=SCOPE_USER, saved_presentation_path=saved,
                saved_run_id="demo.walk.saved", seed_acts=ws.acts())
            for _ in range(2):
                chosen = runtime.choose(loan_cost)
                [notice] = chosen["confirmation"]["replaces"]
                self.assertEqual(notice["answer"], chosen["confirmation"]["current_answer"])
                asked = runtime.confirm(chosen["token"], notice["answer"])
                self.assertEqual(asked["outcome"], "confirm-supersession")
                self.assertEqual(asked["earlier_answers"], notice["earlier_answers"])


if __name__ == "__main__":
    unittest.main()
