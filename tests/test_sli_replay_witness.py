"""W-replay: the coordinator reuses one projection and blocks an unscoped rewrite.

Same-identity Box 1 replay goes through currentness and the live marker
marshalling. Reviewed correction admission stays in the correction-entry grid.
"""
from __future__ import annotations

import copy
import unittest
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from packages.derivation.live import LiveRunObserver, observing_live_runs
from packages.kernel.currency import CurrencyView, observing_currency
from packages.kernel.facts import Fact, KernelState, LatticeObserver, observing_lattices
from packages.kernel.findings import FindingState, observing_projections
from packages.kernel.schema_registry import SchemaRegistry
import tests.test_sli_track4_support_chain as T4
import tests.test_sli_track5_worksheet_integration as t5

pytestmark = pytest.mark.live


class LiveCoordinateApplicabilityReuse(unittest.TestCase):
    def test_real_coordinator_reuses_exact_projection_and_blocks_unscoped_rewrite(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0})
        self.addCleanup(ws.raw.cleanup)
        with ws.raw:
            ws.plain()
            ws.unscoped_rewrite("cedar", 1900.0)
            acts = ws.acts()
            original_acts = copy.deepcopy(acts)

            project_calls: list[tuple[tuple[dict[str, Any], ...], SchemaRegistry, FindingState]] = []
            currency_calls: list[tuple[FindingState, CurrencyView]] = []
            lattice_calls: list[tuple[KernelState, Mapping[str, Fact], bool]] = []
            # Admission during the fold and marshalling after the handoff can
            # legitimately read the same state. Count only the handoff's reads.
            completed_full_project = False
            handoffs: list[tuple[
                Sequence[dict[str, Any]], SchemaRegistry, FindingState,
                CurrencyView, Mapping[str, Fact], list[dict[str, str]],
            ]] = []

            def record_project(
                projected_acts: tuple[dict[str, Any], ...], registry: SchemaRegistry,
                state: FindingState,
            ) -> None:
                nonlocal completed_full_project
                project_calls.append((projected_acts, registry, state))
                if projected_acts == acts:
                    completed_full_project = True

            def record_currency(state: FindingState, view: CurrencyView) -> None:
                if completed_full_project and not handoffs:
                    currency_calls.append((state, view))

            class Lattices(LatticeObserver):
                def on_public_read(
                    self, state: KernelState, lattice: Mapping[str, Fact], *, include_displaced: bool,
                ) -> None:
                    if completed_full_project and not handoffs:
                        lattice_calls.append((state, lattice, include_displaced))

            class Applicability(LiveRunObserver):
                def statement_inclusion_applicability(
                    self, acts: Sequence[dict[str, Any]], registry: SchemaRegistry,
                    state: FindingState, currency: CurrencyView, lattice: Mapping[str, Fact],
                    readings: list[dict[str, str]],
                ) -> None:
                    handoffs.append((acts, registry, state, currency, lattice, readings))

            with (
                observing_projections(record_project), observing_currency(record_currency),
                observing_lattices(Lattices()), observing_live_runs(Applicability()),
            ):
                outcome = t5.run_live(acts, "demo.run.replay-requires.live-reuse")

            self.assertEqual(acts, original_acts)
            self.assertEqual(len(handoffs), 1)
            row_acts, registry, state, currency, lattice, rows = handoffs[0]
            # The cold tax reader always projects the complete input too.
            # Historical admission checks may legitimately fold shorter prefixes.
            matching_full_projects = [call for call in project_calls if call[0] == acts]
            self.assertEqual(len(matching_full_projects), 1)
            projected_acts, projected_registry, projected_state = matching_full_projects[0]
            self.assertIs(row_acts, projected_acts)
            self.assertIs(registry, projected_registry)
            self.assertIs(state, projected_state)
            state_views = [view for source, view in currency_calls if source is state]
            self.assertEqual(len(state_views), 1)
            self.assertIs(state_views[0], currency)
            state_lattices = [view for source, view, displaced in lattice_calls
                              if source is state.fact_state and not displaced]
            self.assertEqual(len(state_lattices), 1)
            self.assertIs(state_lattices[0], lattice)
            inclusion_rows = [row for row in rows if row["relationship_type"] == T4.INCL]
            self.assertEqual(len(inclusion_rows), 1)
            current_inclusion_ids = [
                finding_id for finding_id, finding in state.findings.items()
                if finding_id in currency.current_finding_ids
                and lattice.get(finding.get("fact_id", "")) is not None
                and lattice[finding["fact_id"]].fact_type_id == T4.INCL
            ]
            self.assertEqual(len(current_inclusion_ids), 1)
            self.assertEqual(inclusion_rows[0], {
                "finding_id": current_inclusion_ids[0],
                "relationship_type": T4.INCL,
                "source_fact_id": ws.statement["cedar"],
                "applicability": "unresolved-applicability",
            })
            # run_live checks that the coordinator published these exact findings.
            self.assertEqual(t5.published(outcome.forward, t5.STANDING),
                             {ws.statement["cedar"]: "applicability-unestablished"})
            self.assertEqual(outcome.line21["disposition"], "blocked")


if __name__ == "__main__":
    unittest.main()
