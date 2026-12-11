"""Live witness: a Track 11 declaration where the two runners disagree.

Input path: the Track 10 claims recorded through contribution admission,
the membership declaration rewritten to drop its finance requirement and put
the consumer first, the package resealed on disk, the act log saved and
reopened, and ``live_coordinate_run`` on that sealed package.

The coordinator has to match the full-package forward runner, which blocks
the membership consumer on the financing observation it has not produced
yet, while the reference runner does not. The reader slice in
``tests/test_sli_track11_collection_declarations.py`` asserts the same block;
this witness also checks the readers' rows equal the slice's.
"""

from __future__ import annotations

import unittest

import pytest

from packages.derivation.loader import DerivationSchemas
from tests.helpers.sli_experimental_live import execute_track11_live
from tests.helpers.sli_reader_surface import ROOT, snapshot
from tests.helpers.sli_relationship_chain import (
    FINANCE_RESULT,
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
        self.assertNotEqual(forward, reference)
        self.assertEqual(set(record["source_finance_ids"]), expected_finance)
        saved = record["saved"]
        blocked = [row for row in saved["recorded_blocked_dependencies"]
                   if row.get("artifact_id") == MEMBERSHIP_RULE]
        self.assertTrue(blocked)
        self.assertEqual({missing for row in blocked for missing in row.get("missing", [])}, {FINANCE_RESULT})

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
