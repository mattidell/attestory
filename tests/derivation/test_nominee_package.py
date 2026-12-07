"""ADR-0074: the core package pins the nominee-reduction graph.

ADR-0074 added the graph at package v36. The current core (v1) still pins it,
adds no source-family or source-closure-mapping for
tax.us.nominee-allocation.amount. The v35/v36 byte and version pins, and v36's
"line 2b and Schedule B do not read the reduction" check, were retired in
Stage 2A-3: later cores route the reduction into both on purpose.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from packages.derivation.package_validation import package_instance_checksum
from tests import core_v1

CONTENT = Path(__file__).resolve().parents[2] / "packages" / "content" / "tax" / "2025"
ALLOCATION_TYPE = "tax.us.nominee-allocation.amount"
RULE_ID = "tax.us.2025.rule.interest.nominee-reduction"
REDUCTION_VOCAB = "tax.us.2025.interest.nominee-reduction.vocabulary"
ALLOCATION_VOCAB = "tax.us.nominee-allocation.vocabulary"
LEGACY_NOMINEE_AMOUNT = "tax.us.2025.scheduleb.adjustment.nominee.amount"


def _load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((CONTENT / name).read_text("utf-8"))
    return loaded


def _content_corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        try:
            value = json.loads(path.read_text("utf-8"))
        except Exception:
            continue
        if (
            isinstance(value, dict)
            and isinstance(value.get("id"), str)
            and isinstance(value.get("version"), str)
            and not ("citizens" in value and "packages" in value)
        ):
            corpus[(value["id"], value["version"])] = value
    return corpus


class NomineePackage(unittest.TestCase):
    def test_current_package_is_a_checksummed_artifact_package(self) -> None:
        pkg = core_v1.package()
        self.assertEqual(pkg["schema"], "artifact-package.v1")
        self.assertEqual(pkg["version"], core_v1.PACKAGE_VERSION)
        self.assertEqual(pkg["package_checksum"], package_instance_checksum(pkg))
        self.assertIn("rule-artifact.v1", pkg["admitted_schemas"])

    def test_two_entrypoint_pins_and_required_members(self) -> None:
        pkg = core_v1.package()
        member_ids = {m["id"] for m in pkg["members"]}
        entry_ids = {e["id"] for e in pkg["entrypoints"]}
        self.assertIn(RULE_ID, member_ids)
        self.assertIn(REDUCTION_VOCAB, member_ids)
        self.assertIn(ALLOCATION_VOCAB, member_ids)
        self.assertIn("tax.us.2025.citation.interest.nominee-reduction", member_ids)
        self.assertIn(RULE_ID, entry_ids)
        self.assertIn(REDUCTION_VOCAB, entry_ids)
        self.assertNotIn(ALLOCATION_VOCAB, entry_ids)

    def test_no_source_family_or_closure_mapping_for_allocation_type(self) -> None:
        pkg = core_v1.package()
        corpus = _content_corpus()
        for member in pkg["members"]:
            citizen = corpus[(member["id"], member["version"])]
            schema = citizen.get("schema")
            if schema in {"source-family.v1", "source-family.v1"}:
                self.assertNotEqual(
                    citizen.get("member_predicate", {}).get("fact_type"),
                    ALLOCATION_TYPE,
                )
            if schema in {"source-closure-mapping.v1", "source-closure-mapping.v1"}:
                self.assertNotEqual(
                    citizen.get("member_fact_type", {}).get("id"),
                    ALLOCATION_TYPE,
                )

    def test_nominee_rule_neither_consumes_nor_reinterprets_legacy_amount(self) -> None:
        rule = _load("rule.interest.nominee-reduction.json")
        blob = json.dumps(rule)
        self.assertNotIn(LEGACY_NOMINEE_AMOUNT, blob)
        self.assertNotIn(LEGACY_NOMINEE_AMOUNT, rule.get("requires", []))
        self.assertNotIn("accrued_interest_paid_to_seller", blob)
        bound_names = []

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                if node.get("op") == "bound_sources":
                    bound_names.append(node.get("name"))
                if node.get("op") == "ref":
                    self.assertNotEqual(node.get("name"), LEGACY_NOMINEE_AMOUNT)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(rule)
        self.assertEqual(set(bound_names), {ALLOCATION_TYPE})


if __name__ == "__main__":
    unittest.main()
