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
        "members_sha": "cea81e33aa4894804a965b6fbaa787769464207fd1cfd8282062aac9f1c8d12a",
        "owners_sha": "33e6e99326b009550a48685220edbc6886a0c356edbec368f55ab01e64ee1217",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 245,
        "codes": {
            "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT": 2,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 52,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 14,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "ENTRYPOINT_DANGLING": 17,
            "FAMILY_ACCOUNTING_UNREACHED": 28,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 30,
            "MEMBER_UNREACHABLE": 38,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 7,
        },
        "issues_sha": "c466b0722fb9b23c0048276e791681ed01a8579d96279486adbed8aceeef575d",
        "members_sha": "9ec09f92e9bfa29d6ede3ac2a20a5871f981a24a78eca9b3837d7215b60e66f0",
        "owners_sha": "33e6e99326b009550a48685220edbc6886a0c356edbec368f55ab01e64ee1217",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 652,
        "codes": {
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 1,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 5,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 15,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_ABSENT": 18,
            "BINDING_DEFAULT_MISSING": 2,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 2,
            "BINDING_STANDING_DEFAULT_REFUSED": 7,
            "BINDING_WHEN_RECORDED_INVALID": 5,
            "CATEGORY_LITERAL_PIN_STALE": 60,
            "CITATION_ABSENT": 80,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 14,
            "CLOSURE_MISSING_PARAMETER": 5,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 4,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 1,
            "ENTRYPOINT_DANGLING": 90,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 2,
            "FAMILY_ACCOUNTING_UNREACHED": 8,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 3,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 4,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 22,
            "FORM_FIELD_BINDING_MISSING": 11,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 20,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 7,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 15,
            "LINK_COUNT_INVALID": 6,
            "LINK_COUNT_RELATIONSHIP_INVALID": 1,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 12,
            "MEMBER_UNREACHABLE": 89,
            "NOMINEE_AGGREGATE_PRODUCER_MISSING": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 17,
            "RULE_JOINED_UNRESOLVED": 17,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 31,
            "RULE_SUBJECT_RESULTS_INVALID": 19,
            "RULE_SUBJECT_UNRESOLVED": 31,
            "SHARED_KEY_COUNT_INVALID": 8,
            "SUCCESSION_PACKAGE_INCOMPLETE": 1,
        },
        "issues_sha": "4fd8b97df764c6bba90fd7831119e50a423ed0e2bffb10f86cd21b2a7039e774",
        "members_sha": "814f5175e0e138115b6b10b1f2bfbf0d3851b1ee9d5317024ff9aad913a824c3",
        "owners_sha": "52a30a9346af9ff816ea0f2bc91c200a5c8d1650c8b2169da71b0e44b2f3eaa1",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 7,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 3,
        },
        "issues_sha": "2f227706b87590899078e1e7e6e656ccd3df8d238f29b6f843590b39f63e3986",
        "members_sha": "5e3fd381eb70777f790ee16c3f67a011437d3964cfcaca2aced2a0bfaf648540",
        "owners_sha": "7ce8d492307357c7de7920fd021667c25d0cc0e088c35b91a74a545df33c0e37",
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
        "members_sha": "40b40069c0f3958122769c9a3a29e0a09f1c1624a4527f3a9c3f60ca5b38c0c1",
        "owners_sha": "33e6e99326b009550a48685220edbc6886a0c356edbec368f55ab01e64ee1217",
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
