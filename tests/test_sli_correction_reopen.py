"""Reopening a saved correction account, below the process boundary.

A runtime opened on a log that already holds acts reads the account from the
files: the current loan-cost answers and their predecessors, the latest
completed result, and whether a calculation was left unfinished. These
checks write the workspace the way a session does (the committed seed, a
calculation through the ``coordinate_run`` seam that leaves its records and
presentation, a confirmed correction), change files on disk where the case
is a damaged or missing file, and open the workspace again in a new runtime.

The process boundary is the live witness W-reopen,
tests/test_sli_correction_resumption.py::SavedAccountResumption::test_completed_correction_survives_process_kill.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Mapping


import pytest
from packages.derivation.correction_session import (
    LOAN_COST_FACT_TYPE,
    CorrectionRuntime,
    CorrectionSessionError,
    build_correction_surface,
)
from packages.derivation.loader import DerivationSchemas
from packages.derivation.records import RecordStream
from packages.kernel.act_log import ActLog
from packages.kernel.currency import compute_currency
from packages.kernel.facts import facts_of
from packages.kernel.findings import project
from packages.tax.loader import install_domain_scoped_supersession
from tests.helpers.correction_runtime import (
    CEDAR,
    REPO,
    RefusedCalculation,
    SliceCalculation,
    choice_on,
    opened_runtime,
    seeded_workspace,
    session_workspace,
)

# A session calculation's run id carries its runtime's own nonce.
_SESSION_RUN = re.compile(r"demo\.correction\.run\.c[0-9a-f]{12}\.s1")
_UNKNOWN = {"outcome": "unknown", "reason": "The outcome cannot be determined in this session."}


# Opens a committed seed and calculates it on the worksheet slice (both runners and
# the presentation model): 2 to 4.5 s a call under xdist, over the fast-lane budget.
SEEDED = pytest.mark.live


def _tree(root: Path) -> dict[str, bytes]:
    if not root.exists():
        return {}
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(root.rglob("*")) if path.is_file()}


def _opened(answers: list[Any], label: str) -> dict[str, Any]:
    [row] = [answer for answer in answers if answer.get("borrowing_label") == label]
    found: dict[str, Any] = row
    return found


def _completed(workspace: Path) -> list[str]:
    records = RecordStream(workspace / "records", DerivationSchemas()).read().records
    return [str(record["run_id"]) for record in records if record["phase"] == "completed"]


def _presentation(workspace: Path, run_id: str) -> Path:
    [path] = [p for p in (workspace / "outputs").glob("*.presentation.json")
              if p.read_bytes() and json.loads(p.read_text("utf-8")).get("runId") == run_id]
    return path


def _loans(workspace: Path) -> dict[str, dict[str, Any]]:
    """Current loan-cost answers by borrowing label, with the predecessor the
    log's correction evidence and currency both name."""
    registry = install_domain_scoped_supersession(DerivationSchemas().registry)
    acts = ActLog(workspace, registry, read_only=True).read().acts
    state = project(tuple(dict(act) for act in acts), registry)
    currency = compute_currency(state)
    lattice = facts_of(state.fact_state, include_displaced=True)
    found: dict[str, dict[str, Any]] = {}
    for finding_id in sorted(currency.current_finding_ids):
        finding = state.findings.get(finding_id)
        if not isinstance(finding, Mapping):
            continue
        fact = lattice.get(str(finding.get("fact_id", "")))
        if fact is None or fact.fact_type_id != LOAN_COST_FACT_TYPE:
            continue
        displaced = [
            str(other_id) for other_id, other in state.findings.items()
            if isinstance(other, Mapping) and other.get("fact_id") == finding["fact_id"]
            and other_id in currency.displaced_finding_ids
            and any(getattr(reason, "kind", None) == "correction" and getattr(reason, "by", None) == finding_id
                    for reason in currency.reasons.get(other_id, ()))
        ]
        evidence = {
            content.get("correction_of_finding_id")
            for evidence_id in finding.get("evidence_ids") or []
            for content in [getattr(state.evidence.get(evidence_id), "evidence", {}).get("content", {})]
            if isinstance(content, Mapping) and content.get("correction_of_finding_id")
        }
        predecessor = displaced[0] if len(displaced) == 1 and evidence == {displaced[0]} else (
            None if not displaced and not evidence else "<not-established>")
        borrowing = dict(fact.keys)["borrowing"]
        label = state.fact_state.entities[borrowing].entity["label"]
        found[label] = {"finding_id": str(finding_id), "value": finding.get("value"), "predecessor_id": predecessor}
    return found


class _Account(unittest.TestCase):
    def directory(self) -> Path:
        held = TemporaryDirectory(prefix="demo-correction-reopen-")
        self.addCleanup(held.cleanup)
        return Path(held.name)

    def saved_correction(self, *, calculated: bool = True) -> tuple[Path, dict[str, Any]]:
        """The base seed, its opening calculation, and Cedar corrected yes -> no,
        recalculated unless ``calculated`` is false."""
        directory = self.directory()
        runtime, calculation = opened_runtime(directory)
        if not calculated:
            runtime.coordinate_run = RefusedCalculation()
        choices = runtime.state()["choices"]
        cedar = choice_on(choices, CEDAR)
        [birch] = [c for c in choices.values() if c["finding_id"] != cedar["finding_id"]]
        saved = runtime.confirm(runtime.choose(cedar["finding_id"])["token"], "no")
        self.assertEqual(saved["outcome"], "saved-and-calculated" if calculated else "saved-not-calculated")
        return directory / "L", {
            "predecessor": saved["predecessor_finding_id"], "successor": saved["successor_finding_id"],
            "birch": birch["finding_id"], "save_run": calculation.calls[-1]["run_id"],
            "opening_run": calculation.calls[0]["run_id"], "line21_value": saved.get("line21_value"),
            "line21_disposition": saved.get("line21_disposition"),
        }

    def reopen(self, workspace: Path) -> CorrectionRuntime:
        return CorrectionRuntime.open(session_workspace(workspace.parent), repo_root=REPO)


class OpeningRefusals(_Account):
    def test_init_on_an_existing_log_and_open_on_a_missing_log_write_nothing(self) -> None:
        held = self.directory()
        (held / "L").mkdir()
        (held / "L" / "acts.jsonl").write_bytes(b"")
        before = _tree(held)
        with self.assertRaises(CorrectionSessionError) as caught:
            CorrectionRuntime.initialize(session_workspace(held), repo_root=REPO)
        self.assertEqual(str(caught.exception), "correction-workspace-not-empty")
        self.assertEqual(_tree(held), before)

        missing = self.directory()
        (missing / "L").mkdir()
        with self.assertRaises(CorrectionSessionError) as caught:
            CorrectionRuntime.open(session_workspace(missing), repo_root=REPO)
        self.assertEqual(str(caught.exception), "correction-workspace-missing")
        self.assertEqual(_tree(missing), {})
        (missing / "L" / "acts.jsonl").write_bytes(b"")
        with self.assertRaises(CorrectionSessionError) as blank:
            CorrectionRuntime.open(session_workspace(missing), repo_root=REPO)
        self.assertEqual(str(blank.exception), "correction-workspace-empty")
        self.assertEqual(_tree(missing), {"L/acts.jsonl": b""})


@SEEDED
class ReopenedAccount(_Account):
    def test_the_saved_correction_and_its_result_are_read_back_without_writing(self) -> None:
        workspace, saved = self.saved_correction()
        before = _tree(workspace)
        opened = self.reopen(workspace).state()
        self.assertTrue(opened["opened"])
        self.assertFalse(opened["historical"])
        self.assertFalse(opened["did_not_finish"])
        self.assertTrue(opened["calculate"])
        cedar = _opened(opened["answers"], "Autumn study loan")
        birch = _opened(opened["answers"], "Spring study loan")
        self.assertEqual((cedar["finding_id"], cedar["response"]), (saved["successor"], "no"))
        self.assertEqual(cedar["predecessor"]["finding_id"], saved["predecessor"])
        self.assertEqual(cedar["predecessor"]["response"], "yes")
        self.assertEqual((birch["finding_id"], birch["response"]), (saved["birch"], "yes"))
        self.assertIsNone(birch["predecessor"])
        earlier = opened["earlier_result"]
        self.assertEqual((earlier["status"], earlier["run_id"]), ("earlier", saved["save_run"]))
        self.assertEqual(earlier["line21_disposition"], "blocked")
        loans = _loans(workspace)
        self.assertEqual(loans["Autumn study loan"],
                         {"finding_id": saved["successor"], "value": "no", "predecessor_id": saved["predecessor"]})
        self.assertEqual(loans["Spring study loan"],
                         {"finding_id": saved["birch"], "value": "yes", "predecessor_id": None})
        self.assertEqual(_tree(workspace), before)

    def test_successive_runtimes_calculate_under_their_own_run_ids(self) -> None:
        directory = self.directory()
        opened_runtime(directory)
        workspace = directory / "L"
        acts = (workspace / "acts.jsonl").read_bytes()
        run_ids = []
        for _ in range(2):
            runtime = self.reopen(workspace)
            runtime.coordinate_run = SliceCalculation()
            self.assertEqual(runtime.calculate(), {"calculated": True})
            run_ids.append(runtime.state()["saved_run_id"])
            self.assertEqual((workspace / "acts.jsonl").read_bytes(), acts)
        self.assertNotEqual(run_ids[0], run_ids[1])
        for run_id in run_ids:
            self.assertRegex(run_id, _SESSION_RUN)
        self.assertEqual(_completed(workspace)[-2:], run_ids)
        self.assertEqual(self.reopen(workspace).state()["earlier_result"]["run_id"], run_ids[1])

    def test_correcting_again_after_reopening_names_the_saved_correction_as_predecessor(self) -> None:
        workspace, saved = self.saved_correction(calculated=False)
        outputs = _tree(workspace / "outputs")
        runtime = self.reopen(workspace)
        runtime.coordinate_run = SliceCalculation()
        self.assertEqual(runtime.calculate(), {"calculated": True})
        working = runtime.state()
        self.assertNotIn("opened", working)
        again = choice_on(working["choices"], CEDAR)
        self.assertEqual(again["finding_id"], saved["successor"])
        review = runtime.choose(again["finding_id"])
        self.assertEqual(review["confirmation"]["current_answer"], "no")
        acts_before = (workspace / "acts.jsonl").read_bytes()
        runtime.coordinate_run = RefusedCalculation()
        corrected = runtime.confirm(review["token"], "yes")
        self.assertEqual(corrected["predecessor_finding_id"], saved["successor"])
        after = (workspace / "acts.jsonl").read_bytes()
        self.assertTrue(after.startswith(acts_before))
        added = [json.loads(line) for line in after[len(acts_before):].splitlines() if line]
        kinds = [act.get("kind") for act in added]
        self.assertEqual((kinds.count("assertion"), kinds.count("evidence-submitted")), (1, 1))
        self.assertLessEqual(len(added), 4)
        loans = _loans(workspace)
        self.assertEqual(loans["Autumn study loan"]["finding_id"], corrected["successor_finding_id"])
        self.assertEqual(loans["Autumn study loan"]["predecessor_id"], saved["successor"])
        self.assertEqual(loans["Spring study loan"]["finding_id"], saved["birch"])
        for name, payload in outputs.items():
            self.assertEqual((workspace / "outputs" / name).read_bytes(), payload)

    def test_a_later_change_is_the_earlier_result_not_the_one_before_it(self) -> None:
        directory = self.directory()
        runtime, calculation = opened_runtime(directory)
        opening_run = calculation.calls[0]["run_id"]
        cedar = choice_on(runtime.state()["choices"], CEDAR)
        runtime.coordinate_run = RefusedCalculation()
        first = runtime.confirm(runtime.choose(cedar["finding_id"])["token"], "no")
        runtime.coordinate_run = calculation
        second = runtime.confirm(runtime.choose(cedar["finding_id"])["token"], "yes")
        self.assertEqual(second["predecessor_finding_id"], first["successor_finding_id"])
        later_run = calculation.calls[-1]["run_id"]
        self.assertEqual(_completed(directory / "L"), [opening_run, later_run])
        opened = self.reopen(directory / "L").state()
        earlier = opened["earlier_result"]
        self.assertEqual((earlier["status"], earlier["run_id"]), ("earlier", later_run))
        self.assertNotEqual(earlier["line21_disposition"], "blocked")
        cedar_answer = _opened(opened["answers"], "Autumn study loan")
        self.assertEqual((cedar_answer["finding_id"], cedar_answer["response"]), (second["successor_finding_id"], "yes"))
        self.assertEqual(cedar_answer["predecessor"]["finding_id"], first["successor_finding_id"])

    def test_a_log_with_no_completed_calculation_offers_calculate(self) -> None:
        directory = self.directory()
        seeded_workspace(directory)
        workspace = directory / "L"
        acts = (workspace / "acts.jsonl").read_bytes()
        runtime = self.reopen(workspace)
        opened = runtime.state()
        self.assertFalse(opened["did_not_finish"])
        self.assertFalse(opened["records_not_established"])
        self.assertEqual(opened["earlier_result"], {"status": "none"})
        self.assertTrue(opened["calculate"])
        cedar_answer = _opened(opened["answers"], "Autumn study loan")
        self.assertEqual(cedar_answer["response"], "yes")
        self.assertIsNone(cedar_answer["predecessor"])
        runtime.coordinate_run = SliceCalculation()
        self.assertEqual(runtime.calculate(), {"calculated": True})
        self.assertEqual((workspace / "acts.jsonl").read_bytes(), acts)
        self.assertRegex(runtime.state()["saved_run_id"], _SESSION_RUN)

    def test_opening_twice_writes_nothing_and_each_page_build_is_new(self) -> None:
        workspace, _saved = self.saved_correction()
        before = _tree(workspace)
        for _ in range(2):
            self.reopen(workspace).state()
        self.assertEqual(_tree(workspace), before)
        build_correction_surface(session_workspace(workspace.parent), repo_root=REPO, opening_id="demo-first")
        build_correction_surface(session_workspace(workspace.parent), repo_root=REPO, opening_id="demo-second")
        added = set(_tree(workspace)) - set(before)
        self.assertTrue(added)
        self.assertTrue(all(name.startswith(".correction-surface/") for name in added), added)
        self.assertTrue(any("/demo-first/" in name for name in added))
        self.assertTrue(any("/demo-second/" in name for name in added))

    def test_a_token_from_an_earlier_runtime_is_refused_and_writes_nothing(self) -> None:
        directory = self.directory()
        earlier, _calculation = opened_runtime(directory)
        token = earlier.choose(choice_on(earlier.state()["choices"], CEDAR)["finding_id"])["token"]
        workspace = directory / "L"
        acts = (workspace / "acts.jsonl").read_bytes()
        later = self.reopen(workspace)
        later.coordinate_run = SliceCalculation()
        self.assertEqual(later.calculate(), {"calculated": True})
        with self.assertRaises(CorrectionSessionError):
            later.confirm(token, "no")
        self.assertEqual(later.outcome(token), _UNKNOWN)
        with self.assertRaises(CorrectionSessionError):
            later.retry(token)
        self.assertEqual((workspace / "acts.jsonl").read_bytes(), acts)
        self.assertEqual(_loans(workspace)["Autumn study loan"]["value"], "yes")


@SEEDED
class DamagedFiles(_Account):
    """The account stays visible whatever happened to the result files."""

    def _assert_account(self, opened: Mapping[str, Any], saved: Mapping[str, Any]) -> None:
        cedar = _opened(opened["answers"], "Autumn study loan")
        self.assertEqual((cedar["finding_id"], cedar["response"]), (saved["successor"], "no"))
        self.assertEqual(cedar["predecessor"]["finding_id"], saved["predecessor"])
        self.assertTrue(opened["calculate"])
        self.assertFalse(opened["did_not_finish"])

    def test_a_missing_result_file_is_unavailable_not_lost(self) -> None:
        workspace, saved = self.saved_correction()
        _presentation(workspace, saved["save_run"]).unlink()
        acts = (workspace / "acts.jsonl").read_bytes()
        runtime = self.reopen(workspace)
        opened = runtime.state()
        self._assert_account(opened, saved)
        self.assertEqual(opened["earlier_result"], {"status": "unavailable", "run_id": saved["save_run"]})
        runtime.coordinate_run = SliceCalculation()
        self.assertEqual(runtime.calculate(), {"calculated": True})
        self.assertEqual((workspace / "acts.jsonl").read_bytes(), acts)

    def test_a_duplicate_result_file_is_not_established(self) -> None:
        workspace, saved = self.saved_correction()
        original = _presentation(workspace, saved["save_run"])
        original.with_name("duplicate." + original.name).write_bytes(original.read_bytes())
        opened = self.reopen(workspace).state()
        self._assert_account(opened, saved)
        self.assertEqual(opened["earlier_result"], {"status": "not-established", "run_id": saved["save_run"]})

    def test_a_damaged_file_beside_the_match_is_its_own_status(self) -> None:
        workspace, saved = self.saved_correction()
        original = _presentation(workspace, saved["save_run"])
        original.with_name("damaged." + original.name).write_bytes(b"{not valid json")
        opened = self.reopen(workspace).state()
        self._assert_account(opened, saved)
        earlier = opened["earlier_result"]
        self.assertEqual((earlier["status"], earlier["run_id"]), ("damaged", saved["save_run"]))
        self.assertEqual(earlier["line21_value"], saved["line21_value"])
        self.assertEqual(earlier["line21_disposition"], saved["line21_disposition"])

    def test_an_unreadable_record_stream_leaves_the_answers_visible(self) -> None:
        workspace, saved = self.saved_correction()
        records = next((workspace / "records").iterdir())
        lines = records.read_bytes().split(b"\n")
        lines[0] = b"{not valid json"
        records.write_bytes(b"\n".join(lines))
        before = _tree(workspace)
        opened = self.reopen(workspace).state()
        self._assert_account(opened, saved)
        self.assertTrue(opened["records_not_established"])
        self.assertEqual(opened["earlier_result"], {"status": "records-not-established"})
        self.assertEqual(_tree(workspace), before)

    def test_an_uninterpretable_explanation_keeps_the_account_and_shows_none_of_it(self) -> None:
        workspace, saved = self.saved_correction()
        path = _presentation(workspace, saved["save_run"])
        intact = json.loads(path.read_text("utf-8"))

        def bad_reason_index(model: dict[str, Any]) -> dict[str, Any]:
            for row in model["line21Explanation"]["rows"]:
                if row.get("status", {}).get("kind") == "named-by-reason":
                    row["status"]["reasonIndices"] = [999]
                    return model
            raise AssertionError("no named-by-reason row to damage")

        def rows_not_objects(model: dict[str, Any]) -> dict[str, Any]:
            model["line21Explanation"]["rows"] = ["not a row"]
            return model

        for name, damage in (("reason index", bad_reason_index), ("rows", rows_not_objects)):
            with self.subTest(damage=name):
                path.write_text(json.dumps(damage(json.loads(json.dumps(intact)))), encoding="utf-8")
                acts = (workspace / "acts.jsonl").read_bytes()
                opened = self.reopen(workspace).state()
                self.assertEqual(opened["earlier_result"], {"status": "uninterpretable", "run_id": saved["save_run"]})
                self._assert_account(opened, saved)
                birch = _opened(opened["answers"], "Spring study loan")
                self.assertEqual(birch["response"], "yes")
                self.assertIsNone(birch["predecessor"])
                self.assertEqual((workspace / "acts.jsonl").read_bytes(), acts)


if __name__ == "__main__":
    unittest.main()
