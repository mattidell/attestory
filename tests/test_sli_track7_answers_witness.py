"""W-answers: the first borrowing answer adopts bundle v2 and reaches the worksheet.

The vocabulary upgrade is one save. Both recorded borrowing answers are read
back from that log through the coordinator. This is also the live witness that
a published line 21 pins the adopted core release; the slice grids pin their
own slice package.
"""
from __future__ import annotations

import unittest

import pytest

from tests import core_v1
import tests.test_sli_track5_worksheet_integration as t5

pytestmark = pytest.mark.live


class BundleAdoptionWitness(unittest.TestCase):
    def test_a_v1_workspace_records_its_answers_and_deducts(self) -> None:
        ws = t5.Return(amounts={"cedar": 1500.0}, bundle_version="v1")
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.common_answers("cedar")
            before = len(ws.acts())
            ws.answer("loan", "autumn", "yes")
            added = ws.acts()[before:]
            # One save: the adoption first, then the answer's three acts.
            self.assertEqual([row["kind"] for row in added],
                             ["bundle-adoption", "evidence-submitted", "contribution", "assertion"])
            self.assertEqual(added[0]["payload"]["bundle"]["version"], "v2")
            ws.answer("enroll", "autumn", "yes")
            # Bundle v2 is adopted once.
            adoptions = [row for row in ws.acts() if row["kind"] == "bundle-adoption"
                         and row["payload"]["bundle"]["id"] == "tax.us.2025.sli-relationship-source"]
            self.assertEqual([row["payload"]["bundle"]["version"] for row in adoptions], ["v1", "v2"])
            outcome = t5.run_live(ws.acts(), "demo.run.track7.v1-adopted")
            self.assertEqual(outcome.value(), 1500)
            # The published line 21 pins the adopted core release, once.
            finding = outcome.line21["act"]["finding"]
            self.assertEqual(
                [pin for pin in finding["pins"] if pin.get("role") == "adoption"],
                [{"role": "adoption", "id": core_v1.PACKAGE_ID, "version": core_v1.PACKAGE_VERSION}],
            )


if __name__ == "__main__":
    unittest.main()
