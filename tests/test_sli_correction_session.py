"""W-session: the live witness for the correction-session input path.

One correction goes the whole way: the runner's own opening (the committed
base seed appended to a new log and calculated by the live coordinator),
the page's routes over real HTTP, choose, confirm with the exact token, one
durable successor answer, one live recalculation, and the outcome recovered
by that token. Everything else about the session is asserted below the
coordinator: tests/test_sli_correction_runtime.py (runtime contracts),
tests/test_sli_correction_transport.py (routes), tests/test_sli_correction_view.py
(what each named state shows) and tests/test_correction_page_mechanics.py
(the page). The process boundary is W-reopen,
tests/test_sli_correction_resumption.py::SavedAccountResumption::test_completed_correction_survives_process_kill.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packages.derivation.correction_session import (
    LOAN_COST_FACT_TYPE,
    STATE_BASE,
    STATE_D1,
    CorrectionRuntime,
    CorrectionSessionServer,
    _line21_view,
    build_correction_surface,
)
from packages.derivation.live import live_coordinate_run
from packages.kernel.currency import compute_currency
from packages.kernel.findings import project
from tests.helpers.correction_runtime import (
    BIRCH,
    CEDAR,
    REPO,
    SliceCalculation,
    api,
    core_calculations_surface,
    choice_on,
    correction_evidence,
    row_for,
    seeded_workspace,
    session_workspace,
)


class CorrectionSessionWitness(unittest.TestCase):
    def test_outcome_routes(self) -> None:
        with TemporaryDirectory(prefix="demo-correction-session-") as held:
            capability = session_workspace(Path(held))
            runtime = CorrectionRuntime.initialize(capability, repo_root=REPO)
            self.assertIs(runtime.coordinate_run, live_coordinate_run)
            outputs = capability.location / "outputs"
            opening = outputs / "initial.presentation.json"
            opening_bytes = opening.read_bytes()
            dist = build_correction_surface(capability, repo_root=REPO)
            with CorrectionSessionServer(runtime, dist) as server:
                root = server.url.rsplit("/", 1)[0]
                state = api(root, "state")
                self.assertEqual(state["line21_value"], 2300)
                cedar, birch = choice_on(state["choices"], CEDAR), choice_on(state["choices"], BIRCH)

                chosen = api(root, "choose", {"finding_id": cedar["finding_id"]})
                self.assertEqual(chosen["status"], "current")
                self.assertEqual(chosen["confirmation"]["current_answer"], "yes")
                token = chosen["token"]
                result = api(root, "confirm", {"token": token, "response": "no"})
                self.assertEqual(result["outcome"], "saved-and-calculated")
                self.assertEqual(result["predecessor_finding_id"], cedar["finding_id"])
                successor = result["successor_finding_id"]
                self.assertNotEqual(successor, cedar["finding_id"])
                # The live recalculation's own line 21: no value, blocked,
                # Cedar's row named by the loan-cost reason, Birch's unchanged.
                self.assertIsNone(result["line21_value"])
                self.assertEqual(result["line21_disposition"], "blocked")
                cedar_row = row_for(result["line21_rows"], "Cedar Servicing")
                self.assertEqual(cedar_row["standing"], "loan-cost-no")
                self.assertEqual(cedar_row["support"], "not-supported")
                self.assertEqual(cedar_row["status"]["kind"], "named-by-reason")
                [sentence] = cedar_row["reasonSentences"]
                self.assertIn("did not pay only for school costs", sentence)
                [now] = [item for item in cedar_row["account"]["said"]["current"]
                         if item["factType"] == LOAN_COST_FACT_TYPE]
                self.assertEqual((now["findingId"], now["response"]), (successor, "no"))
                birch_row = row_for(result["line21_rows"], "Birch Servicing")
                self.assertEqual(birch_row["standing"], "none")
                self.assertEqual(birch_row["support"], "plain-case-supported")
                self.assertNotIn("reasonSentences", birch_row)

                recovered = api(root, "outcome", {"token": token})
                self.assertTrue(recovered["recovered"])
                self.assertEqual({k: v for k, v in recovered.items() if k != "recovered"}, result)
                self.assertNotIn(token, json.dumps(recovered))
                self.assertIsNone(recovered["line21_value"])
                # The page's earlier result stays the opening one.
                self.assertEqual(api(root, "state")["line21_value"], 2300)

            # One durable successor: one correction evidence act, and the
            # successor is the current answer while Birch's is untouched.
            acts = runtime._log.read().acts
            [evidence] = correction_evidence(acts)
            self.assertEqual(evidence["payload"]["evidence"]["content"]["correction_of_finding_id"],
                             cedar["finding_id"])
            current = compute_currency(project(tuple(dict(act) for act in acts), runtime.registry))
            self.assertIn(successor, current.current_finding_ids)
            self.assertNotIn(cedar["finding_id"], current.current_finding_ids)
            self.assertIn(birch["finding_id"], current.current_finding_ids)
            # One recalculation, under the successor's own name, beside the
            # unchanged opening result.
            self.assertEqual(sorted(path.name for path in outputs.glob("*.presentation.json")),
                             sorted(["initial.presentation.json", f"demo.correction.run.{successor}.presentation.json"]))
            self.assertEqual(opening.read_bytes(), opening_bytes)



def _comparable(view: dict[str, Any]) -> dict[str, Any]:
    """A line 21 view with generated derived finding ids set aside and rows
    in lender order; neither is something the stand-in has to reproduce."""
    text = re.sub(r"finding:derived:[0-9a-f]+", "finding:derived:*", json.dumps(view, sort_keys=True))
    comparable: dict[str, Any] = json.loads(text)
    comparable["line21_rows"] = sorted(comparable["line21_rows"], key=lambda row: row["statementLabel"]["lender"])
    return comparable


class _BothCalculations:
    """A ``coordinate_run`` that runs the live coordinator and the slice
    stand-in on the same acts, records both line 21 views, and returns the
    coordinator's outcome."""

    def __init__(self, registry: Any, stand_in_root: Path) -> None:
        self.registry = registry
        self.slice = SliceCalculation()
        # The stand-in keeps its records and model in a workspace of its own,
        # so the two runs of one run id never share a record stream.
        self.stand_in_workspace = session_workspace(stand_in_root)
        self.stand_in_workspace.location.mkdir(parents=True)
        self.views: list[tuple[dict[str, Any], dict[str, Any]]] = []

    def __call__(self, capability: Any, **kwargs: Any) -> Any:
        kwargs["surface"] = core_calculations_surface()
        live = live_coordinate_run(capability, **kwargs)
        stand_in = self.slice(self.stand_in_workspace, **kwargs)
        acts = kwargs["authoritative_acts"]
        views = []
        for path in (live.presentation_path, stand_in.presentation_path):
            assert path is not None
            views.append(_comparable(_line21_view(json.loads(path.read_text("utf-8")), acts, self.registry)))
        self.views.append((views[0], views[1]))
        return live


class SliceStandInMatchesTheCoordinator(unittest.TestCase):
    """The runtime and view modules calculate through ``SliceCalculation``.
    On the same acts, its line 21 view must equal the live coordinator's,
    at the opening and after one correction."""

    def test_the_stand_in_line21_view_equals_the_coordinators(self) -> None:
        for state, label in ((STATE_BASE, "Autumn study loan"), (STATE_D1, "Autumn study loan")):
            with self.subTest(state=state), TemporaryDirectory(prefix="demo-correction-stand-in-") as held:
                runtime = CorrectionRuntime.open(seeded_workspace(Path(held), state), repo_root=REPO)
                both = _BothCalculations(runtime.registry, Path(held) / "stand-in")
                runtime.coordinate_run = both
                self.assertEqual(runtime.calculate(), {"calculated": True})
                [choice] = [c for c in runtime.state()["choices"].values() if c["borrowing_label"] == label]
                result = runtime.confirm(runtime.choose(choice["finding_id"])["token"], "no")
                self.assertEqual(result["outcome"], "saved-and-calculated")
                self.assertEqual(len(both.views), 2)
                for live_view, stand_in_view in both.views:
                    self.assertEqual(len(live_view["line21_rows"]), 2)
                    self.assertEqual(stand_in_view, live_view)
                # The correction changed what line 21 says.
                self.assertNotEqual(both.views[0][0], both.views[1][0])


if __name__ == "__main__":
    unittest.main()
