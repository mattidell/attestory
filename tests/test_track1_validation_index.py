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
        "members_sha": "8936aed7a52c36634826250a6a5e689c2504cc37d52bc9dfe9dc8afafb3399ef",
        "owners_sha": "42f831fc43792a2c85d14c601b1b637bc93eec93e645f065754e0e5becc91347",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 253,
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
            "MEMBER_UNREACHABLE": 45,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "5e6cc02c1c4f6bca4d04f0c8ed457f13e8572fd7094586459c6d29f590e4ff9f",
        "members_sha": "d6f778445aad7d7bea89fe57c9d74a613d57635c79ed6166d32b413ac5e02fb3",
        "owners_sha": "42f831fc43792a2c85d14c601b1b637bc93eec93e645f065754e0e5becc91347",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 949,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 4,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 3,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 4,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 6,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 14,
            "ATTACHMENT_LINE_AUTHORITY_MISMATCH": 1,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 11,
            "BINDING_DEFAULT_ABSENT": 40,
            "BINDING_DEFAULT_MISSING": 24,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 24,
            "BINDING_STANDING_DEFAULT_REFUSED": 7,
            "BINDING_WHEN_RECORDED_INVALID": 9,
            "CATEGORY_LITERAL_PIN_STALE": 67,
            "CITATION_ABSENT": 95,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 16,
            "CLOSURE_MISSING_PARAMETER": 20,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 2,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_MEMBER_MISSING": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 19,
            "ENTRYPOINT_DANGLING": 101,
            "FAMILY_ACCOUNTING_UNREACHED": 12,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 3,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 5,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 14,
            "FORM_FIELD_BINDING_MISSING": 12,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 35,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 5,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 10,
            "LINK_COUNT_INVALID": 29,
            "LINK_COUNT_RELATIONSHIP_INVALID": 79,
            "LINK_COVERAGE_INVALID": 5,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 14,
            "MEMBER_UNREACHABLE": 109,
            "MIGRATION_SUCCESSOR_NOT_ADMITTED": 1,
            "NOMINEE_AGGREGATION_RULE_ABSENT": 1,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 22,
            "RULE_JOINED_UNRESOLVED": 9,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 40,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 31,
            "RULE_SUBJECT_UNRESOLVED": 32,
            "SHARED_KEY_COUNT_INVALID": 2,
            "SUCCESSION_PACKAGE_INCOMPLETE": 1,
        },
        "issues_sha": "49224bd884c926c2493ef6c92db45491ef5ecc551e9c80ebba8c7ff3f2fb6946",
        "members_sha": "5ae291e2f11fb9d4171bbbf0e8b5169cc2e6e9822f6ec69fae4c12dac49076ab",
        "owners_sha": "255136bcae1559045d0a708efb3ff5afd23fe220d14d41f4abf5f049572f4f21",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 6,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 1,
        },
        "issues_sha": "abe3508b74ba1c823bba88c6176b89c4810bc4e891d72a8b372655a7d953ff07",
        "members_sha": "3b4c6db35e80a52c1327e1d0b3b63d00966518d1c3e5b740e0c030c56056c2cb",
        "owners_sha": "747a7b68b6b4b264fa76f39c05be9a35aee12e25e64d255fe2b2f94317fc59af",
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
        "members_sha": "0487a592b13bff46ed8ae7338cebcc505924fe53f55ae7030e99bcff55a0bda8",
        "owners_sha": "42f831fc43792a2c85d14c601b1b637bc93eec93e645f065754e0e5becc91347",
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
