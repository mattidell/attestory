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
        "members_sha": "7ae090ca47cc331281c99db5b5c6b676a74bb0b3ecb2db3f6a5c6d9e9e9c8aa1",
        "owners_sha": "c3f28b21ebc981edc0c7b79455a7401818ceb902acadfb767bab82f2de17768f",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 265,
        "codes": {
            "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT": 2,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 58,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 14,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "ENTRYPOINT_DANGLING": 15,
            "FAMILY_ACCOUNTING_UNREACHED": 26,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 30,
            "MEMBER_UNREACHABLE": 52,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 53,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "19eba1120c72af9e1bd2eae72487c1e384cdca514e8085a5a8a6dd0cf41fd356",
        "members_sha": "2f48c921927e9477f829974bcb5a7091796bc2ed1bf3c144e1380135ea26b75e",
        "owners_sha": "c3f28b21ebc981edc0c7b79455a7401818ceb902acadfb767bab82f2de17768f",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 983,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 4,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 3,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 4,
            "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT": 1,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 10,
            "ATTACHMENT_ENUMERATE_FACT_TYPE_ABSENT": 1,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 8,
            "ATTACHMENT_TRIGGER_CITATION_ABSENT": 1,
            "BINDING_DEFAULT_ABSENT": 17,
            "BINDING_DEFAULT_MISSING": 12,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 12,
            "BINDING_WHEN_RECORDED_INVALID": 1,
            "CATEGORY_LITERAL_PIN_STALE": 71,
            "CITATION_ABSENT": 50,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 8,
            "CLOSURE_MISSING_PARAMETER": 15,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 7,
            "ENTRYPOINT_DANGLING": 109,
            "ENTRY_FACT_INVALID": 2,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 4,
            "FAMILY_ACCOUNTING_UNREACHED": 10,
            "FAMILY_BLOCK_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 1,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 6,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 5,
            "FORM_FIELD_BINDING_MISSING": 21,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 29,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 3,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 5,
            "LINK_COUNT_INVALID": 15,
            "LINK_COUNT_RELATIONSHIP_INVALID": 70,
            "LINK_COVERAGE_INVALID": 1,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 22,
            "MEMBER_UNREACHABLE": 244,
            "MIGRATION_SUCCESSOR_NOT_ADMITTED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 11,
            "REQUIRE_PAIRED_INVALID": 31,
            "RULE_JOINED_UNRESOLVED": 5,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SUBJECT_RESULTS_INVALID": 52,
            "RULE_SUBJECT_UNRESOLVED": 50,
            "SHARED_KEY_COUNT_INVALID": 6,
            "SUCCESSION_PACKAGE_INCOMPLETE": 1,
        },
        "issues_sha": "d77a5868548c5516ae1a1a3de8f2b504e7ab1208834aadf5e4ea12a7c84e0ef1",
        "members_sha": "006455e9b72ae56d039f9b59e48f64186397fa7449237841e8657fbc16fd78cb",
        "owners_sha": "5ebb70c36d8d525431695be0f953949156392945e1b9c58d4ef2dd7e7863f724",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 5,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "de150e879b5132b72f1c1b90fa526081d22703b191a9fe859ba9e2e309f16942",
        "members_sha": "2c9a42ef6ec3d8629a3894f6995c5697067a7b3f7652ee35e906bd936ec9af06",
        "owners_sha": "c3f28b21ebc981edc0c7b79455a7401818ceb902acadfb767bab82f2de17768f",
    },
    "mutation_tampered_citizens": {
        "ok": False,
        "issue_count": 53,
        "codes": {
            "CITATION_ABSENT": 47,
            "MEMBER_SCHEMA_INVALID": 4,
            "MEMBER_UNREACHABLE": 2,
        },
        "issues_sha": "cb862a5dbd60dc61d843408f4011f172d2493a615974c9bda028de7f0e7f8f25",
        "members_sha": "e71b0f41ca2621d6a8e52cb892bb9c2e38cb846b4d1cdb47f3d6f956f6d24cda",
        "owners_sha": "c3f28b21ebc981edc0c7b79455a7401818ceb902acadfb767bab82f2de17768f",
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
