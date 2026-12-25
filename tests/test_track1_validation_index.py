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
        "members_sha": "b8ee893417be0e660494dd25187e6ae52e6b327e904149986f1ee1ba2578abba",
        "owners_sha": "fb4cd66ab7df13f9bdad0311dd40c9e8f2894d52b106326c73707740b25d6559",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 246,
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
            "MEMBER_UNREACHABLE": 38,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "b3fa632eab7d8a8a9b4dc61b56d4a9a1c0e2bb216af53153e0b186c285df2d8f",
        "members_sha": "428178bfe901c7b51ce1a24508f1f8e6c06b9bff5bed0fa56e57dd01130a3af3",
        "owners_sha": "fb4cd66ab7df13f9bdad0311dd40c9e8f2894d52b106326c73707740b25d6559",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 702,
        "codes": {
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 1,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 6,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 15,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 10,
            "BINDING_DEFAULT_ABSENT": 15,
            "BINDING_DEFAULT_MISSING": 4,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 4,
            "BINDING_STANDING_DEFAULT_REFUSED": 7,
            "BINDING_WHEN_RECORDED_INVALID": 1,
            "CATEGORY_LITERAL_PIN_STALE": 33,
            "CITATION_ABSENT": 85,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 13,
            "CLOSURE_MISSING_PARAMETER": 5,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 4,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 2,
            "ENTRYPOINT_DANGLING": 90,
            "FAMILY_ACCOUNTING_UNREACHED": 10,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 4,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 5,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 17,
            "FORM_FIELD_BINDING_MISSING": 10,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 15,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 2,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 16,
            "LINK_COUNT_INVALID": 30,
            "LINK_COUNT_RELATIONSHIP_INVALID": 79,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 12,
            "MEMBER_UNREACHABLE": 90,
            "NOMINEE_AGGREGATE_PRODUCER_MISSING": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 11,
            "RULE_JOINED_UNRESOLVED": 10,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 24,
            "RULE_SUBJECT_RESULTS_INVALID": 23,
            "RULE_SUBJECT_UNRESOLVED": 35,
            "SHARED_KEY_COUNT_INVALID": 1,
            "SUCCESSION_PACKAGE_INCOMPLETE": 1,
        },
        "issues_sha": "41c1eb97e87d40e95968f4473d00b6a10b481e74cb3496d33ef20dc7b9a80412",
        "members_sha": "8f79c2cfbb7bf77461fea84ea5ce0450d8fe720a5e73bdc4e3a29576374ac7ab",
        "owners_sha": "336d79ae56436c97255f89b4790938a8bb5e653e5ea98fa3681fd78e3e1b7865",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 4,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 1,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "e5c7e6ac9a5f2c8883db18735f0d3f5ca26ecbb591caf0e863c6300b81be2ce3",
        "members_sha": "201965fbe6cc1a4d3938cb2aa2edd30866b49a95c9f791541f4b304cf4bd9416",
        "owners_sha": "fb4cd66ab7df13f9bdad0311dd40c9e8f2894d52b106326c73707740b25d6559",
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
        "members_sha": "3693578a02e95fe38c7b7036ba34eb9309201a314e605b447ca76ce8f2cc0f7e",
        "owners_sha": "fb4cd66ab7df13f9bdad0311dd40c9e8f2894d52b106326c73707740b25d6559",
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
