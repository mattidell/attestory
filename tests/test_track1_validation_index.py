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
        "members_sha": "7adc178ada19ddfb7310f0ad14fdbfb618e51d46339a8de7b1923d14c12f345b",
        "owners_sha": "435213ff768796550387c456a4d9d5015269f495e582bbe3f60b072c2c51a58a",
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
        "members_sha": "0e29dce0c05c447ff2e0b17b29e332c72a7d5bd6844aac33839341e367f77f5d",
        "owners_sha": "435213ff768796550387c456a4d9d5015269f495e582bbe3f60b072c2c51a58a",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 635,
        "codes": {
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 1,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 5,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 14,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 4,
            "BINDING_DEFAULT_ABSENT": 15,
            "BINDING_DEFAULT_MISSING": 1,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 1,
            "BINDING_STANDING_DEFAULT_REFUSED": 7,
            "BINDING_WHEN_RECORDED_INVALID": 1,
            "CATEGORY_LITERAL_PIN_STALE": 25,
            "CITATION_ABSENT": 81,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 11,
            "CLOSURE_MISSING_PARAMETER": 8,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 4,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 1,
            "ENTRYPOINT_DANGLING": 90,
            "FAMILY_ACCOUNTING_UNREACHED": 4,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 11,
            "FORM_FIELD_BINDING_MISSING": 14,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 17,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 5,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 13,
            "LINK_COUNT_INVALID": 30,
            "LINK_COUNT_RELATIONSHIP_INVALID": 76,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 10,
            "MEMBER_UNREACHABLE": 101,
            "NOMINEE_AGGREGATE_PRODUCER_MISSING": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 7,
            "RULE_JOINED_UNRESOLVED": 10,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 11,
            "RULE_SUBJECT_RESULTS_INVALID": 14,
            "RULE_SUBJECT_UNRESOLVED": 22,
            "SHARED_KEY_COUNT_INVALID": 8,
            "SUCCESSION_PACKAGE_INCOMPLETE": 1,
        },
        "issues_sha": "1ef5313af955ee2921abff71cd2ed0f194895e7c758f28a6cc6362f92a444571",
        "members_sha": "e402a158e21d25e958e2c6c6f463b0f0d5ac341d7261e510a49247feb77686a1",
        "owners_sha": "54e7b3fc0527cc9ab3120e04b398ed49e4f393450c90a76c02893efb79188ef8",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 7,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 1,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 3,
            "RULE_SUBJECT_RESULTS_INVALID": 1,
        },
        "issues_sha": "c90d49e10637180d0d417af1d39158454d67c6040e5687b916950322dcc48e6a",
        "members_sha": "4ba8065f6b29770a474c722d039f400c53b4a4c0d550e4c1a34ed95516b5cdfa",
        "owners_sha": "7c539f86153665f41c50e3d8a3c36ba2a6008acd3de32e4dce365448e21a1341",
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
        "members_sha": "a27a5fa627ac982ec79f1702b8204c400ff8774b4439b32c5afc37372a725702",
        "owners_sha": "435213ff768796550387c456a4d9d5015269f495e582bbe3f60b072c2c51a58a",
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
