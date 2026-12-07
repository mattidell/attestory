"""ADR-0074 package admission on the current schema.

The ``artifact-package.v28.json`` example (schema ``artifact-package.v1``)
validates, and a package whose member schema is absent from
``admitted_schemas`` is rejected.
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


class ArtifactPackageV28Schema(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = SchemaRegistry([DERIVATION_SCHEMA_DIR])

    def test_committed_example_validates(self) -> None:
        self.registry.validate_declared(_example("artifact-package.v28.json"))

    def test_member_schema_must_be_admitted(self) -> None:
        package = _example("artifact-package.v28.json")
        package["admitted_schemas"] = ["parameter-declaration.v1"]
        with self.assertRaises(SchemaValidationError):
            self.registry.validate("artifact-package.v1", package)


if __name__ == "__main__":
    unittest.main()
