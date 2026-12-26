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
        "members_sha": "5c3f2b445589b8e8172b603b7766f0ba925c3b623ad906f9eca4bca76371d6c7",
        "owners_sha": "455b25fe8a8050282e84530ccbcf0613a250f089cbf0d5ac9eb5542cdddcfa8f",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 252,
        "codes": {
            "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT": 2,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 52,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 14,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "ENTRYPOINT_DANGLING": 15,
            "FAMILY_ACCOUNTING_UNREACHED": 28,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 30,
            "MEMBER_UNREACHABLE": 44,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "5f0c0708c103ffbb8074dd153b58ca2340f6f5f27814b6d5a15a7291d0413d8d",
        "members_sha": "1cd6dcda5f643a9b60e41a13363ec7fbac13f0ec8a2a0a980f50176fa3a8cd78",
        "owners_sha": "455b25fe8a8050282e84530ccbcf0613a250f089cbf0d5ac9eb5542cdddcfa8f",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 729,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 1,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 3,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 1,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 6,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 12,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_ABSENT": 17,
            "BINDING_DEFAULT_MISSING": 7,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 7,
            "BINDING_STANDING_DEFAULT_REFUSED": 7,
            "BINDING_WHEN_RECORDED_INVALID": 1,
            "CATEGORY_LITERAL_PIN_STALE": 37,
            "CITATION_ABSENT": 92,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 13,
            "CLOSURE_MISSING_PARAMETER": 13,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 4,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 2,
            "ENTRYPOINT_DANGLING": 95,
            "FAMILY_ACCOUNTING_UNREACHED": 5,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 2,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 3,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 18,
            "FORM_FIELD_BINDING_MISSING": 11,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 17,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 4,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 16,
            "LINK_COUNT_INVALID": 30,
            "LINK_COUNT_RELATIONSHIP_INVALID": 78,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 11,
            "MEMBER_UNREACHABLE": 109,
            "NOMINEE_AGGREGATE_PRODUCER_MISSING": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 8,
            "RULE_JOINED_UNRESOLVED": 10,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 18,
            "RULE_SUBJECT_RESULTS_INVALID": 22,
            "RULE_SUBJECT_UNRESOLVED": 28,
            "SHARED_KEY_COUNT_INVALID": 1,
            "SUCCESSION_PACKAGE_INCOMPLETE": 1,
        },
        "issues_sha": "a03836d8eb3212555dcc12fe21b4bcaf894fa4057d49f78db84a1a3175db2d0e",
        "members_sha": "411f6deb8d251438cd1acd2c814b4c7074ada865191318d39a54930489eaa7d3",
        "owners_sha": "90840aee77757aa778ba91efb326348fb33baba3f2e246e712df62825f3f3da5",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 19,
        "codes": {
            "ATTACHMENT_ROW_FAMILY_ABSENT": 3,
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "FAMILY_ACCOUNTING_UNREACHED": 3,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 4,
            "MEMBER_ABSENT": 2,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 5,
        },
        "issues_sha": "50132ee58fae37eb04ce7148f3c1cef9d99579b002aa55bf1121ce3258cb9206",
        "members_sha": "b1a4e01d6b4630256fd2780fffc03baf2d819c32528c859f2a08d275212b3cd5",
        "owners_sha": "455b25fe8a8050282e84530ccbcf0613a250f089cbf0d5ac9eb5542cdddcfa8f",
    },
    "mutation_tampered_citizens": {
        "ok": False,
        "issue_count": 14,
        "codes": {
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 3,
            "CITATION_ABSENT": 3,
            "FAMILY_ACCOUNTING_UNREACHED": 3,
            "MEMBER_SCHEMA_INVALID": 4,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "865f55e9c29615e6073b9aa8b662ec8402300d40913e33ce9e84dda464401146",
        "members_sha": "b955ecfa908b9bc4cb088e9d4daae439412086c5864c2a3d4b8f5ae61de9e3dd",
        "owners_sha": "455b25fe8a8050282e84530ccbcf0613a250f089cbf0d5ac9eb5542cdddcfa8f",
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
