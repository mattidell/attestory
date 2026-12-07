"""Track 2 package-validation kill tests for ADR-0050 successor graph guards."""

from __future__ import annotations

import json
import unittest
from typing import Any, cast

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from tests import core_v1

SCOPE = {"tax_year": 2025, "jurisdiction": "US-federal", "family": "individual-income-tax"}


def _load(name: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(core_v1.content_path(name).read_text()))


def _historical_recorded_boxes() -> dict[str, Any]:
    """The recorded-boxes v1 citizen is gone. The mixed-graph guard still
    rejects a package that admits that fact type beside the successor box 2a."""
    return {
        "schema": "bundle.v1",
        "id": "demo.bundle.recorded-boxes-v1",
        "version": "v1",
        "label": "Demo historical recorded boxes",
        "fact_types": [
            {
                "schema": "fact-type.v1",
                "id": "tax.us.2025.f1099div.recorded-boxes",
                "version": "v1",
                "title": "Demo historical recorded boxes",
                "nature": "determinable",
                "value_schema": {"type": "object", "properties": {"2a": {"type": "number"}}},
                "identity_keys": [{"kind": "literal", "name": "tax-year", "values": ["2025"]}],
                "supersession": {"policy": "free"},
            }
        ],
    }


def _corpus(*names: str) -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for name in names:
        obj = _load(name)
        corpus[(obj["id"], obj["version"])] = obj
    return corpus


class MixedBox2aGraph(unittest.TestCase):
    def test_historical_recorded_boxes_v1_with_successor_member_rejects(self) -> None:
        hist = _historical_recorded_boxes()
        succ = _load("f1099div-box2a.bundle.json")
        package = {
            "schema": "artifact-package.v1",
            "id": "demo.package.mixed-box2a",
            "version": "v1",
            "scope": SCOPE,
            "admitted_schemas": ["bundle.v1"],
            "members": [
                {"role": "fact-type-bundle", "schema": "bundle.v1", "id": hist["id"], "version": hist["version"]},
                {"role": "fact-type-bundle", "schema": "bundle.v1", "id": succ["id"], "version": succ["version"]},
            ],
            "input_bindings": [],
            "entrypoints": [
                {"id": hist["id"], "version": hist["version"]},
                {"id": succ["id"], "version": succ["version"]},
            ],
            "composition_obligations": [],
            "package_checksum": "0" * 64,
        }
        # Bypass schema validate by calling internal checks via validate_package;
        # if schema validate fails in env, exercise the guard directly.
        schemas = DerivationSchemas()
        result = validate_package(
            package,
            {(hist["id"], hist["version"]): hist, (succ["id"], succ["version"]): succ},
            schemas,
        )
        codes = {issue.code for issue in result.issues}
        self.assertIn("MIXED_BOX2A_GRAPH", codes)


class RawBox2aDownstreamRead(unittest.TestCase):
    def test_line9_collecting_raw_box2a_is_rejected(self) -> None:
        bad_line9: dict[str, Any] = {
            "schema": "rule-artifact.v1",
            "id": "demo.rule.line9-raw-box2a",
            "version": "v1",
            "scope": dict(SCOPE),
            "role": "computation",
            "requires": ["rounding.convention"],
            "pins": [],
            "when": True,
            "value": {
                "op": "collect",
                "name": "tax.us.2025.f1099div.box2a-capital-gain-distribution",
                "source_set": "tax.us.2025.f1099div.2a",
            },
            "publishes": "tax.us.2025.income.total-income",
            "blocked": {"code": "DEPENDENCY_ABSENT", "missing": ["rounding.convention"]},
        }
        family = _load("family.f1099div-2a.json")
        box2a = _load("f1099div-box2a.bundle.json")
        package = {
            "schema": "artifact-package.v1",
            "id": "demo.package.raw-box2a-line9",
            "version": "v1",
            "scope": SCOPE,
            "admitted_schemas": ["bundle.v1", "rule-artifact.v1", "source-family.v1"],
            "members": [
                {"role": "fact-type-bundle", "schema": "bundle.v1", "id": box2a["id"], "version": box2a["version"]},
                {"role": "source-family", "schema": "source-family.v1", "id": family["id"], "version": family["version"]},
                {"role": "computation", "schema": "rule-artifact.v1", "id": bad_line9["id"], "version": "v1"},
            ],
            "input_bindings": [],
            "entrypoints": [{"id": bad_line9["id"], "version": "v1"}],
            "composition_obligations": [],
            "package_checksum": "0" * 64,
        }
        corpus = {
            (box2a["id"], box2a["version"]): box2a,
            (family["id"], family["version"]): family,
            (bad_line9["id"], "v1"): bad_line9,
        }
        schemas = DerivationSchemas()
        result = validate_package(package, corpus, schemas)
        codes = {issue.code for issue in result.issues}
        self.assertIn("RAW_BOX2A_DOWNSTREAM_READ", codes)


if __name__ == "__main__":
    unittest.main()
