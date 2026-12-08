"""Track 1 verification: SSA-1099 vocabulary and boundary as published.

Validates the Form SSA-1099 fact types adopted by the current package:
- The adopted bundle loads and is valid schema.
- Box 6 is guarded against any non-zero value.
- Box 5 nonnegativity is enforced by the value schema, and is also refused
  live at the real production admission boundary.
- Recipient identity is a taxpayer/spouse enum.
"""

import unittest
from typing import Any

import jsonschema

from packages.kernel.findings import FindingModelError
from packages.kernel.schema_registry import SchemaRegistry
from packages.tax.loader import tax_registry
from tests import core_v1
from tests.test_ssa1099_benefits_line6_track2 import _renumber, _run, _ssa_acts


class TestSSA1099Track1(unittest.TestCase):
    registry: SchemaRegistry
    bundle: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = tax_registry()
        cls.bundle = core_v1.load_content("ssa1099.bundle.json")
        assert cls.bundle["version"] == core_v1.member_version(cls.bundle["id"])
        # Validate the bundle itself
        cls.registry.validate_declared(cls.bundle)

    def test_bundle_carries_track1_fact_types(self) -> None:
        fact_types = {ft["id"]: ft for ft in self.bundle["fact_types"]}
        self.assertIn("tax.us.2025.ssa1099.box3-benefits-paid", fact_types)
        self.assertIn("tax.us.2025.ssa1099.box4-repayment", fact_types)
        self.assertIn("tax.us.2025.ssa1099.box5-net-benefits", fact_types)
        self.assertIn("tax.us.2025.ssa1099.box6-withholding", fact_types)
        self.assertIn("tax.us.2025.ssa1099.recipient", fact_types)
        self.assertIn("tax.us.2025.ssa1099.source-closure", fact_types)

    def test_box6_withholding_is_restricted_to_zero(self) -> None:
        fact_types = {ft["id"]: ft for ft in self.bundle["fact_types"]}
        box6 = fact_types["tax.us.2025.ssa1099.box6-withholding"]

        # Test 0 is valid against the value_schema
        jsonschema.validate(0, box6["value_schema"])

        # Test any other value is rejected
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(100, box6["value_schema"])

    def test_box5_net_benefits_is_nonnegative(self) -> None:
        fact_types = {ft["id"]: ft for ft in self.bundle["fact_types"]}
        box5 = fact_types["tax.us.2025.ssa1099.box5-net-benefits"]

        jsonschema.validate(0, box5["value_schema"])
        jsonschema.validate(100, box5["value_schema"])

        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(-10, box5["value_schema"])

    def test_live_negative_box5_refuses(self) -> None:
        """The current value schema refuses a negative box 5 during live_coordinate_run."""
        acts = _renumber(
            _ssa_acts(benefits=[(100.0, 300.0, -200.0)], ira_amounts=[], wages=10000)
        )
        with self.assertRaisesRegex(
            FindingModelError, "tax.us.2025.ssa1099.box5-net-benefits"
        ):
            _run(acts, run_id="demo.ssa.track1.negative-box5")

    def test_recipient_identity_is_enum(self) -> None:
        fact_types = {ft["id"]: ft for ft in self.bundle["fact_types"]}
        recipient = fact_types["tax.us.2025.ssa1099.recipient"]

        jsonschema.validate("taxpayer", recipient["value_schema"])
        jsonschema.validate("spouse", recipient["value_schema"])

        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate("dependent", recipient["value_schema"])

    def test_family_mapping_validates(self) -> None:
        family = core_v1.load_content("family.ssa1099-benefits.json")
        self.registry.validate_declared(family)
        self.assertEqual(
            family["member_predicate"]["fact_type"],
            "tax.us.2025.ssa1099.box5-net-benefits",
        )


if __name__ == "__main__":
    unittest.main()
