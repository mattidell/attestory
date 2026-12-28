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
        "members_sha": "05fc46a898a52f40b94185a6257e9a4833af728d69d3e00bd6ce72869799c644",
        "owners_sha": "bb6fab027d7523a35fd718f282a1395cd5e821280edd925987121df7e86581d0",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 261,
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
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "3b3985db186df6740699fb7dd39d33e71aa8455bca2b1a7431ecb59b72807674",
        "members_sha": "5984bdab209ce3598d3ab50666e5658fc0a057057ac7625894cb50f94396db72",
        "owners_sha": "bb6fab027d7523a35fd718f282a1395cd5e821280edd925987121df7e86581d0",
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
            "BINDING_DEFAULT_MISSING": 15,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 16,
            "BINDING_WHEN_RECORDED_INVALID": 2,
            "CATEGORY_LITERAL_PIN_STALE": 134,
            "CITATION_ABSENT": 78,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 14,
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
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 39,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 5,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 17,
            "LINK_COUNT_INVALID": 90,
            "LINK_COUNT_RELATIONSHIP_INVALID": 90,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 12,
            "MEMBER_UNREACHABLE": 119,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 3,
            "REQUIRE_PAIRED_INVALID": 7,
            "RULE_JOINED_UNRESOLVED": 4,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 103,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 26,
            "RULE_SUBJECT_UNRESOLVED": 30,
            "SHARED_KEY_COUNT_INVALID": 2,
        },
        "issues_sha": "f8180ec71b9843c056667bab8528a0ad32713e29fffa0a21a88d82b307383ae4",
        "members_sha": "5a7229303c9fb636db7ae4876a6b043ba530a7a45fbaf676af839f1e11f28d72",
        "owners_sha": "47a169338585fbbe7b0fe64bd7f0029d413b14af0b4b7384a788db1dd688d831",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 5,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "1fb61a5d1c42c9b3a3c18d9fa0656fd154586b42fe8dc4a816f601342bef3272",
        "members_sha": "ea9b3f828de2a793622bed2e050946c5aa369aff6027248814c02204950fc03f",
        "owners_sha": "bb6fab027d7523a35fd718f282a1395cd5e821280edd925987121df7e86581d0",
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
        "members_sha": "3a77688ab5a95cee07cc2872c86834c73becd3f95a2eb5807e1840eedc0db6d9",
        "owners_sha": "bb6fab027d7523a35fd718f282a1395cd5e821280edd925987121df7e86581d0",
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
