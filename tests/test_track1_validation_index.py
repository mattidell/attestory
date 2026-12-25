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
        "members_sha": "b0e458712113b6a9878cb6f77eb4ca30bfc019bbec3981b58f25e356cbeee05f",
        "owners_sha": "66b986b35d29d80beccb27ad749aae4cc357950cae6529be5b594adc364b7184",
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
        "members_sha": "05e757ab6633cb52aa8134f8eeafc58840ba28223290a984d4778c24020bafaf",
        "owners_sha": "66b986b35d29d80beccb27ad749aae4cc357950cae6529be5b594adc364b7184",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 773,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 5,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 1,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 5,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 6,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 13,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_ABSENT": 15,
            "BINDING_DEFAULT_MISSING": 10,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 10,
            "BINDING_STANDING_DEFAULT_REFUSED": 7,
            "BINDING_WHEN_RECORDED_INVALID": 2,
            "CATEGORY_LITERAL_PIN_STALE": 84,
            "CITATION_ABSENT": 81,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 13,
            "CLOSURE_MISSING_PARAMETER": 10,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 4,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 3,
            "ENTRYPOINT_DANGLING": 98,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 2,
            "FAMILY_ACCOUNTING_UNREACHED": 6,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 2,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 3,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 15,
            "FORM_FIELD_BINDING_MISSING": 15,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 25,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 5,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 18,
            "LINK_COUNT_INVALID": 30,
            "LINK_COUNT_RELATIONSHIP_INVALID": 76,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 12,
            "MEMBER_UNREACHABLE": 98,
            "NOMINEE_AGGREGATE_PRODUCER_MISSING": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 5,
            "RULE_JOINED_UNRESOLVED": 10,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 23,
            "RULE_SUBJECT_RESULTS_INVALID": 17,
            "RULE_SUBJECT_UNRESOLVED": 23,
            "SHARED_KEY_COUNT_INVALID": 1,
            "SUCCESSION_PACKAGE_INCOMPLETE": 1,
        },
        "issues_sha": "06a74ce592537f4a1855db28593378c1262042ce6ab3d09133da20163289035f",
        "members_sha": "91f5885d373912b7dcc3f81d5c4a2800e89cb0a8eba371921c456dddabb83b50",
        "owners_sha": "d7124eddbb6162e461789cf4d96c75c93b938e164f8a2337aada4a9b4f711371",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 5,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "158874c74d8d793d8ecb982591e1b0c3cafd02e05c1e448784947b73c59aadb3",
        "members_sha": "f1d4ae7062c6f6c1b6c88c9990a7b2d4a38a0c152c292eb562e0a169ae2183c9",
        "owners_sha": "66b986b35d29d80beccb27ad749aae4cc357950cae6529be5b594adc364b7184",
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
        "members_sha": "428bf682670aa6578821b5f4694185373dea103a415960a53eabaa6fb6c287b1",
        "owners_sha": "66b986b35d29d80beccb27ad749aae4cc357950cae6529be5b594adc364b7184",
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
