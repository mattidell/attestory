"""Live witness: Track 10 saved accounts captured from the coordinator.

Input path: synthetic relationship claims recorded through contribution
admission into an act log, saved and reopened, resolved through the sealed
disposable package, run by ``live_coordinate_run``, and saved from the
coordinator's own output.

The whole sealed package runs here, including the covered wash-sale
member-validation producers. They pin family horizons the experimental
carrier does not serialize, so the saved account is incomplete and every
unresolved item is one of those pins. The reader slice in
``tests/test_sli_track10_saved_account_evidence.py`` does not run them; these
witnesses also check that the readers' own rows equal the slice's.
"""

from __future__ import annotations

import copy
import json
import unittest
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from tests.helpers.sli_experimental_live import coordinate_saved_account
from tests.helpers.sli_reader_surface import prototype_relationship_acts, snapshot, track6b_generator
from tests.helpers.sli_relationship_chain import (
    FINANCE_RULE,
    MEMBERSHIP_COUNT_RULE,
    MEMBERSHIP_RULE,
    append_contributed_claim,
    build_track10_chain,
    corrected_school,
    reader_rows,
    subject_id,
    surface_declaration,
)
from tests.helpers.sli_saved_reader import capture_run
from tests.helpers.sli_reader_surface import ROOT
from tools.sli_saved_account_evidence import SavedEvidenceError, dumps, loads

pytestmark = pytest.mark.live

COVERED_W = ("tax.us.2025.f1099b.covered-w-lt.member-validation",
             "tax.us.2025.f1099b.covered-w-st.member-validation")


def _horizon_ids(acts: list[dict[str, Any]]) -> set[str]:
    """Family-horizon citizen IDs introduced by horizon acts in ``acts``."""
    ids: set[str] = set()
    for entry in acts:
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            continue
        if "horizon_id" in payload:
            ids.add(str(payload["horizon_id"]))
        for key in ("horizon", "successor"):
            sub = payload.get(key)
            if isinstance(sub, dict):
                for field in ("id", "horizon_id"):
                    if field in sub:
                        ids.add(str(sub[field]))
    return ids


class SavedAccountWitness(unittest.TestCase):
    def _assert_slice_matches(self, record: dict[str, Any], surface: Any, name: str) -> None:
        """The readers' rows on the coordinator equal the slice's on the same package and acts."""
        declaration = surface_declaration(surface)
        _saved, outcome = capture_run(
            record["recovered_acts"], declaration.package, declaration.validation,
            run_id=f"demo.track10.{name}", subject_id=subject_id(),
            save_path=ROOT / "temp" / "track10" / f"{name}.slice.saved-account.json",
            round_trip=False,
        )
        live = reader_rows({"publications": record["live_publications"],
                            "dispositions": record["live_dispositions"]})
        self.assertTrue(live["publications"])
        self.assertEqual(reader_rows(snapshot(outcome.forward)), live)

    def test_differing_values_leave_the_account_incomplete_on_member_validation_horizons(self) -> None:
        chain = build_track10_chain(equal_pair=True)
        corrected = copy.deepcopy(chain.acts)
        claim = corrected_school(chain.school, "track10")
        append_contributed_claim(corrected, DerivationSchemas().registry, claim,
                                 claim["evidence_ids"][0], claim["contribution_id"])
        record = coordinate_saved_account(
            "track10", "differing-finance-values-block", corrected, chain.case.surface,
            selected_producers=(FINANCE_RULE, MEMBERSHIP_RULE, MEMBERSHIP_COUNT_RULE),
        )
        self.assertEqual(record["forward"], record["reference"])
        saved = record["saved"]
        blocked = [row for row in saved["dispositions"]
                   if row.get("disposition") == "blocked" and row.get("artifact_id") == MEMBERSHIP_RULE]
        self.assertEqual(len(blocked), 2)
        self.assertFalse(any(item.get("owner", {}).get("artifact_id") == MEMBERSHIP_RULE
                             for item in saved["unresolved_support"]))
        self.assertFalse(saved["complete"])
        self.assertTrue(saved["unresolved_support"])
        horizons = _horizon_ids(corrected)
        self.assertTrue(all(
            str(item["owner"].get("symbol", "")).endswith(".member-validation")
            and item["pin"]["id"] in horizons
            for item in saved["unresolved_support"]
        ))
        self.assertTrue(set(COVERED_W) <= {item["owner"].get("symbol") for item in saved["unresolved_support"]})
        self._assert_slice_matches(record, chain.case.surface, "differing-finance-values-block")

    def test_actual_coordinator_publications_reopen_with_unresolved_horizon_pins(self) -> None:
        case, _before, corrected, retracted = prototype_relationship_acts(track6b_generator())
        record = coordinate_saved_account("track10", "after", corrected, case.surface)
        self.assertEqual(record["forward"], record["reference"])
        saved_after = record["saved"]
        self.assertNotIn(retracted, {row["finding"]["id"] for row in saved_after["evaluated_support"]})
        # Track 8's broader publication contains family-horizon pins. This
        # experimental carrier does not serialize those target citizen types,
        # so it retains them as unresolved.
        self.assertFalse(saved_after["complete"])
        horizons = _horizon_ids(corrected)
        self.assertTrue(saved_after["unresolved_support"])
        self.assertTrue(all("pin" in item for item in saved_after["unresolved_support"]))
        unresolved = {(item["owner"]["type"], item["owner"].get("symbol"), item["pin"]["id"])
                      for item in saved_after["unresolved_support"]}
        self.assertTrue(all(
            str(symbol or "").endswith(".member-validation") and pin_id in horizons
            for _kind, symbol, pin_id in unresolved
        ))
        self.assertTrue(
            {(kind, symbol) for kind in ("publication", "disposition") for symbol in COVERED_W}
            <= {(kind, symbol) for kind, symbol, _pin in unresolved}
        )
        self.assertTrue(saved_after["recorded_blocked_dependencies"])
        self.assertTrue(saved_after["publications"])
        self.assertTrue(saved_after["dispositions"])
        self.assertTrue(all(row["fact"]["bindings"] for row in saved_after["evaluated_support"]))
        altered = json.loads(dumps(saved_after))
        altered["unresolved_support"][0]["owner"]["id"] = "finding:derived:wrong-owner"
        with self.assertRaises(SavedEvidenceError):
            loads(json.dumps(altered))
        self._assert_slice_matches(record, case.surface, "after")


if __name__ == "__main__":
    unittest.main()
