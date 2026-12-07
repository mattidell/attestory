"""ADR-0074: rule-artifact.v8 bound_sources operator.

v8 is v7 plus one expr branch (`op`, `name`; no `source_set`;
`additionalProperties: false`). Predecessor bytes stay untouched.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from packages.derivation.loader import DERIVATION_SCHEMA_DIR
from packages.kernel.schema_registry import SchemaRegistry, SchemaValidationError

EXAMPLES = (
    Path(__file__).resolve().parents[2]
    / "packages"
    / "sample_data"
    / "derivation"
    / "examples"
)

def _example(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((EXAMPLES / name).read_text("utf-8"))
    return loaded


class RuleArtifactV8Schema(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = SchemaRegistry([DERIVATION_SCHEMA_DIR])

    def test_committed_example_validates(self) -> None:
        self.registry.validate_declared(_example("rule-artifact.v8.bound-sources.json"))

    def test_bound_sources_minimal_shape_validates(self) -> None:
        rule = _example("rule-artifact.v8.bound-sources.json")
        rule["value"] = {"op": "bound_sources", "name": "demo.allocation.amount"}
        self.registry.validate("rule-artifact.v1", rule)

    def test_bound_sources_with_source_set_is_rejected(self) -> None:
        rule = _example("rule-artifact.v8.bound-sources.json")
        rule["value"] = {
            "op": "bound_sources",
            "name": "demo.allocation.amount",
            "source_set": "demo.family",
        }
        with self.assertRaises(SchemaValidationError):
            self.registry.validate("rule-artifact.v1", rule)

    def test_bound_sources_missing_name_is_rejected(self) -> None:
        rule = _example("rule-artifact.v8.bound-sources.json")
        rule["value"] = {"op": "bound_sources"}
        with self.assertRaises(SchemaValidationError):
            self.registry.validate("rule-artifact.v1", rule)

if __name__ == "__main__":
    unittest.main()
