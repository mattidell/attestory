"""Track 1 (rust-kernel-experiment): package validation regression snapshot on core v1.

Loads the whole published core v1 corpus, so it is an honest live-lane test.
It checks that the published core v1 package validates cleanly and that four
invalid mutations of it produce exact pinned issue counts, error code multisets,
and SHA-256 digests of issues, resolved members, and output owners.
"""
from __future__ import annotations

from collections import Counter
import copy
import hashlib
import json
import unittest
from typing import Any

import pytest

from tests import core_v1

pytestmark = pytest.mark.live


def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=repr)
                          .encode("utf-8")).hexdigest()


EXPECTED_SNAPSHOTS: dict[str, dict[str, Any]] = {
    "published_v1": {
        "ok": True,
        "issue_count": 0,
        "codes": {},
        "issues_sha": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
        "members_sha": "5424c4f99aa3962d21f371f7e9ae0cc47cb16e4b9b3fe98d3569f3914724e7e5",
        "owners_sha": "1a58125078df776c0b0bfc21297f5b2fdf6e686efb6e6b737f4e3ca218ca105a",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 257,
        "codes": {
            "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT": 2,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 54,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 14,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "ENTRYPOINT_DANGLING": 15,
            "FAMILY_ACCOUNTING_UNREACHED": 28,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 30,
            "MEMBER_UNREACHABLE": 47,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "7ca7b2719123927225413ff068c11f5057b2ae2bd3f375a64778195948a01943",
        "members_sha": "33250ac5465cc2abae967aab4984798c360f90e0fa85d262906908d9a0c1c723",
        "owners_sha": "1a58125078df776c0b0bfc21297f5b2fdf6e686efb6e6b737f4e3ca218ca105a",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 999,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 5,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 4,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 5,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 7,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 1,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_ABSENT": 11,
            "BINDING_DEFAULT_MISSING": 13,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 14,
            "BINDING_WHEN_RECORDED_INVALID": 11,
            "CATEGORY_LITERAL_PIN_STALE": 111,
            "CITATION_ABSENT": 76,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 14,
            "CLOSURE_MISSING_PARAMETER": 5,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 2,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 2,
            "ENTRYPOINT_DANGLING": 100,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 6,
            "FAMILY_ACCOUNTING_UNREACHED": 10,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 3,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 3,
            "FIELD_REF_UNKNOWN_FIELD": 11,
            "FORM_FIELD_BINDING_MISSING": 12,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 34,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 2,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 16,
            "LINK_COUNT_INVALID": 90,
            "LINK_COUNT_RELATIONSHIP_INVALID": 91,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 10,
            "MEMBER_UNREACHABLE": 111,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 3,
            "REQUIRE_PAIRED_INVALID": 17,
            "RULE_JOINED_UNRESOLVED": 11,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 110,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 24,
            "RULE_SUBJECT_UNRESOLVED": 36,
            "SHARED_KEY_COUNT_INVALID": 1,
        },
        "issues_sha": "ae8cc1a6b5b1a541e1e729d9fbfb2df4e7182b6ff32bab1770c8e2549e482fc2",
        "members_sha": "ea6427990bc32baaddbf05faab58314eaa4c40b8cd33cd7cb79a4431e463aae3",
        "owners_sha": "dc71a371614b4049c2e6052c764c8861bc3b0766fcb41c32ac5c617b1b36ce96",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 4,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 1,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "b7733492efd9fdd6ad4f7b3ee2af5e4bb5838e8e0f0b999cc060e2d4932e631d",
        "members_sha": "dfdd4ee3329af9f6537efd118c2ff57eb259afda0018443ab6fe228def52c5e2",
        "owners_sha": "1a58125078df776c0b0bfc21297f5b2fdf6e686efb6e6b737f4e3ca218ca105a",
    },
    "mutation_tampered_citizens": {
        "ok": False,
        "issue_count": 9,
        "codes": {
            "CITATION_ABSENT": 3,
            "MEMBER_SCHEMA_INVALID": 4,
            "MEMBER_UNREACHABLE": 2,
        },
        "issues_sha": "58158e6a7f036ab469e24a0304f82db1f59f0646836fe8d0dc7d2f962cbc12ae",
        "members_sha": "7e0e258580c33ef91b25eef2a8044118b07546c534a0df0096c22cbe7219db44",
        "owners_sha": "1a58125078df776c0b0bfc21297f5b2fdf6e686efb6e6b737f4e3ca218ca105a",
    },
}


class SourceFamilyIndex(unittest.TestCase):
    def test_core_v1_validation_regression_snapshot(self) -> None:
        from packages.derivation.loader import DerivationSchemas
        from packages.derivation.package_validation import load_published_citizen_checksums, validate_package
        from tools.package_successor import load_corpus

        corpus, _ = load_corpus(core_v1.CONTENT)
        schemas = DerivationSchemas()
        checks = load_published_citizen_checksums(core_v1.REGISTRY)
        package = copy.deepcopy(core_v1.package())
        members = package["members"]

        cases: dict[str, tuple[dict[str, Any], dict[Any, Any]]] = {"published_v1": (package, corpus)}
        pkg1 = copy.deepcopy(package)
        pkg1["members"] = [m for m in pkg1["members"]
                           if not (corpus.get((m["id"], m["version"])) or {}).get("schema", "").startswith("source-family")]
        cases["mutation_remove_source_families"] = (pkg1, corpus)
        pkg2 = copy.deepcopy(package)
        pkg2["members"] = [m for i, m in enumerate(pkg2["members"]) if i % 7 != 3]
        cases["mutation_drop_every_seventh"] = (pkg2, corpus)
        pkg3 = copy.deepcopy(package)
        pkg3["members"][5]["version"] = "v999"
        pkg3["members"][len(pkg3["members"]) // 2]["version"] = "v998"
        cases["mutation_unknown_versions"] = (pkg3, corpus)
        corp4 = dict(corpus)
        for index in (1, 17, 41, 103):
            pin = members[index]
            body = copy.deepcopy(corp4[(pin["id"], pin["version"])])
            body["demo_tamper"] = index
            corp4[(pin["id"], pin["version"])] = body
        cases["mutation_tampered_citizens"] = (package, corp4)

        for name, (pkg, corp) in cases.items():
            with self.subTest(case=name):
                expected = EXPECTED_SNAPSHOTS[name]
                result = validate_package(pkg, corp, schemas, checks)
                rows = sorted(json.dumps([i.member_id, i.version, i.code, i.detail]) for i in result.issues)
                self.assertEqual(result.ok, expected["ok"])
                self.assertEqual(len(result.issues), expected["issue_count"])
                self.assertEqual(dict(sorted(Counter(i.code for i in result.issues).items())), expected["codes"])
                self.assertEqual(_sha(rows), expected["issues_sha"])
                self.assertEqual(_sha(result.resolved_members), expected["members_sha"])
                self.assertEqual(_sha(result.output_owners), expected["owners_sha"])


if __name__ == "__main__":
    unittest.main()
