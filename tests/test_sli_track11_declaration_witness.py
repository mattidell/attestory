"""Live witness for optional financing rows in a consumer-first package.

After dropping the finance requirement, reseal the package and reopen the
saved claims. Both runners and the coordinator must still agree on the
membership results, including the reader slice.
"""

from __future__ import annotations

import unittest

import pytest

from packages.derivation.loader import DerivationSchemas
from tests.helpers.sli_experimental_live import execute_track11_live
from tests.helpers.sli_reader_surface import ROOT, snapshot
from tests.helpers.sli_relationship_chain import (
    FINANCE_RULE,
    MEMBERSHIP_RULE,
    append_contributed_claim,
    build_track10_chain,
    corrected_school,
    current_source_members,
    reader_rows,
    reseal_surface,
    subject_id,
    surface_declaration,
)
from tests.helpers.sli_saved_reader import capture_run

pytestmark = pytest.mark.live


class ConsumerFirstWitness(unittest.TestCase):
    def test_consumer_first_matches_the_forward_runner_on_the_coordinator(self) -> None:
        chain = build_track10_chain(equal_pair=True)
        acts = chain.acts
        correction = corrected_school(chain.school, "track11")
        append_contributed_claim(acts, DerivationSchemas().registry, correction,
                                 correction["evidence_ids"][0], correction["contribution_id"])
        expected_finance = current_source_members(acts)
        self.assertEqual(len(expected_finance), 5)
        order = reseal_surface(chain.case.surface, acts, reverse=True)
        self.assertLess(order.index(MEMBERSHIP_RULE), order.index(FINANCE_RULE))

        record, forward, reference = execute_track11_live("track11-consumer-first", acts, chain.case.surface, order)
        self.assertTrue(record["live_matches_forward"])
        self.assertTrue(record["live_dispositions_match_forward"])
        self.assertEqual(forward, reference)
        self.assertEqual(set(record["source_finance_ids"]), expected_finance)
        saved = record["saved"]
        blocked = [row for row in saved["recorded_blocked_dependencies"]
                   if row.get("artifact_id") == MEMBERSHIP_RULE]
        self.assertFalse(blocked)
        self.assertTrue(any({"role": "computation", "id": MEMBERSHIP_RULE, "version": "v1"}
                            in row["finding"]["pins"] for row in saved["publications"]))

        declaration = surface_declaration(chain.case.surface)
        _saved, outcome = capture_run(
            record["recovered_acts"], declaration.package, declaration.validation,
            run_id="demo.track11.track11-consumer-first", subject_id=subject_id(),
            save_path=ROOT / "temp" / "track11" / "track11-consumer-first.slice.saved-account.json",
            check_parity=False, round_trip=False,
        )
        live = reader_rows({"publications": record["live_publications"],
                            "dispositions": record["live_dispositions"]})
        self.assertTrue(live["dispositions"])
        self.assertEqual(reader_rows(snapshot(outcome.forward)), live)


if __name__ == "__main__":
    unittest.main()
