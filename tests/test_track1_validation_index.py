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
        "members_sha": "33592d69f30c7bade0eb1a37622f11c133f0eed7b0189c6880ee4e8f9ddd8b28",
        "owners_sha": "9ccc7f89c0c5411a00be4b4b904928bf5fd6482a46667d3f7a00a33bbfec56c7",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 259,
        "codes": {
            "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT": 2,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 55,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 14,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "ENTRYPOINT_DANGLING": 15,
            "FAMILY_ACCOUNTING_UNREACHED": 28,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 30,
            "MEMBER_UNREACHABLE": 48,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "65f397d0eca6a33fd60a67e7dc24c78ba280cb192c042bf96bbe1d87362644cc",
        "members_sha": "4f6f9b440151800da2d5300a63ce2b2db623adea48a7057f1a89d8d3d48d6e1b",
        "owners_sha": "9ccc7f89c0c5411a00be4b4b904928bf5fd6482a46667d3f7a00a33bbfec56c7",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 1061,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 8,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 5,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 8,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 7,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 1,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_ABSENT": 33,
            "BINDING_DEFAULT_MISSING": 15,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 16,
            "BINDING_WHEN_RECORDED_INVALID": 4,
            "CATEGORY_LITERAL_PIN_STALE": 141,
            "CITATION_ABSENT": 81,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 16,
            "CLOSURE_MISSING_PARAMETER": 5,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 2,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 3,
            "ENTRYPOINT_DANGLING": 98,
            "ENTRY_FACT_INVALID": 23,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 5,
            "FAMILY_ACCOUNTING_UNREACHED": 10,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 2,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 3,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 3,
            "FORM_FIELD_BINDING_MISSING": 12,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 39,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 2,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 18,
            "LINK_COUNT_INVALID": 90,
            "LINK_COUNT_RELATIONSHIP_INVALID": 90,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 12,
            "MEMBER_UNREACHABLE": 107,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 3,
            "REQUIRE_PAIRED_INVALID": 7,
            "RULE_JOINED_UNRESOLVED": 4,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 114,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 26,
            "RULE_SUBJECT_UNRESOLVED": 28,
            "SHARED_KEY_COUNT_INVALID": 1,
        },
        "issues_sha": "f967da8e24fdb6736842da771a1ca52c43b1d516ac3a84a5626ac2fef9deb76f",
        "members_sha": "a79525a11481b5ff0b38d64550e8917354c0c7c7a6e70dadae7c779b5ba5f8f6",
        "owners_sha": "bccea1426d732bd6cf587dde39345c3ded97f9e74048d1a234e4f741543d1b50",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 5,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "7f5f9b2d1257003ccd025732fd3761b86052e91aa94243c31289c02a55dabf0a",
        "members_sha": "129ec0938ddbce37a0b66d8cbc6e0abe715298bc32c7dc99dcea663201472ce0",
        "owners_sha": "9ccc7f89c0c5411a00be4b4b904928bf5fd6482a46667d3f7a00a33bbfec56c7",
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
        "members_sha": "6246c03a512fc8c88d729cc0609b19a0a8e9e9796efc7c77c979331d27c89f03",
        "owners_sha": "9ccc7f89c0c5411a00be4b4b904928bf5fd6482a46667d3f7a00a33bbfec56c7",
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
