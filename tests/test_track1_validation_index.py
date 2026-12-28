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
        "members_sha": "3f9231bfd88319e8ac86866711481c6da6e74927b8096f6e87bab63ba4486473",
        "owners_sha": "f2a6fbef09f0ac4cb9e1d62b5ba3e248bce4f39d48960b25d009974ffcbc4689",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 262,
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
            "MEMBER_UNREACHABLE": 50,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 53,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "f94750dbe1efc78de2c5aa0764fc9a2b6ec9d9eb73687ba84e15784c84abe1cc",
        "members_sha": "29d93cd419b5df2b8edd07374c616b2cb029e97ff980169c502ebcbb157cca88",
        "owners_sha": "f2a6fbef09f0ac4cb9e1d62b5ba3e248bce4f39d48960b25d009974ffcbc4689",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 1033,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 10,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 3,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 10,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 7,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_MISSING": 14,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 15,
            "BINDING_WHEN_RECORDED_INVALID": 2,
            "CATEGORY_LITERAL_PIN_STALE": 134,
            "CITATION_ABSENT": 78,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 13,
            "CLOSURE_MISSING_PARAMETER": 13,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 2,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 7,
            "ENTRYPOINT_DANGLING": 97,
            "ENTRY_FACT_INVALID": 23,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 5,
            "FAMILY_ACCOUNTING_UNREACHED": 10,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 1,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 3,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 3,
            "FORM_FIELD_BINDING_MISSING": 14,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 38,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 5,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 17,
            "LINK_COUNT_INVALID": 90,
            "LINK_COUNT_RELATIONSHIP_INVALID": 90,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 10,
            "MEMBER_UNREACHABLE": 124,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 3,
            "REQUIRE_PAIRED_INVALID": 5,
            "RULE_JOINED_UNRESOLVED": 4,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 106,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 26,
            "RULE_SUBJECT_UNRESOLVED": 30,
            "SHARED_KEY_COUNT_INVALID": 2,
        },
        "issues_sha": "b91dd77d7662acd7e16ec30b74ed6257af29353b178112fa7e4d2233e3e25032",
        "members_sha": "6e4283e71d65a8de19d05457e2771f9a38dd018528d29d34f159b7ac73c195c6",
        "owners_sha": "4fe4ee95a148a363c39272cbf7c5edef18a07aa5e40e0e280cbefd2c5da2657c",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 14,
        "codes": {
            "BINDING_DEFAULT_MISSING": 1,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 1,
            "CATEGORY_LITERAL_PIN_STALE": 3,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 2,
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 1,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 1,
        },
        "issues_sha": "c3a19d51a029f8d40304f2f24aac74edfc01c9fad88fe9c66f494154a58d4df5",
        "members_sha": "d1940202aeb1671cc3581673fc4885e7b9f193a988570d2e7d2061d14369b0e4",
        "owners_sha": "f2a6fbef09f0ac4cb9e1d62b5ba3e248bce4f39d48960b25d009974ffcbc4689",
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
        "members_sha": "56a601b438ccef7fc9ee074ea634b9e1d8fcc12b7cd5e2cb86707245c66282a4",
        "owners_sha": "f2a6fbef09f0ac4cb9e1d62b5ba3e248bce4f39d48960b25d009974ffcbc4689",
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
