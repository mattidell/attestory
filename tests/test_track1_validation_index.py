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
        "members_sha": "4975971d8c4f826b2433778c76685cd3b70b6531e21b4b397a0c5d097d5eab27",
        "owners_sha": "5f7e0068e545d5b3ba44f254e9e3c0f1b5010151efe567a7bd0890356e796fce",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 265,
        "codes": {
            "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT": 2,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 57,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 14,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "ENTRYPOINT_DANGLING": 15,
            "FAMILY_ACCOUNTING_UNREACHED": 28,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 30,
            "MEMBER_UNREACHABLE": 51,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 53,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "3546894b60226551a803112a978abe3c5deae0f24c8abbd12fd9b08ba7816528",
        "members_sha": "2ed7bbd3ffdba2931f902ec7da9d31f2b9b50d110a142137e919baafcf30c7d2",
        "owners_sha": "5f7e0068e545d5b3ba44f254e9e3c0f1b5010151efe567a7bd0890356e796fce",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 1216,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 6,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 4,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 6,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 7,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_LIMIT_SYMBOL_ABSENT": 1,
            "ATTACHMENT_LINE_AUTHORITY_MISMATCH": 1,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 8,
            "BINDING_DEFAULT_MISSING": 15,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 16,
            "BINDING_POSTURE_ABSENT": 120,
            "BINDING_WHEN_RECORDED_INVALID": 3,
            "CATEGORY_LITERAL_PIN_STALE": 127,
            "CITATION_ABSENT": 103,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 13,
            "CLOSURE_MISSING_PARAMETER": 9,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 2,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 5,
            "ENTRYPOINT_DANGLING": 104,
            "ENTRY_FACT_INVALID": 24,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 4,
            "FAMILY_ACCOUNTING_UNREACHED": 10,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FORM_FIELD_BINDING_MISSING": 11,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 33,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 2,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 64,
            "LINK_COUNT_INVALID": 90,
            "LINK_COUNT_RELATIONSHIP_INVALID": 90,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 9,
            "MEMBER_UNREACHABLE": 135,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 3,
            "REQUIRE_PAIRED_INVALID": 3,
            "RULE_JOINED_UNRESOLVED": 4,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 107,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 27,
            "RULE_SUBJECT_UNRESOLVED": 35,
            "SHARED_KEY_COUNT_INVALID": 3,
        },
        "issues_sha": "d0f6fb4258c712c64b05c74f4e85ef3067b7566a815ee033a2b0c8217968e2f8",
        "members_sha": "c80f66220b9b50021f5ff3a5e321f6c6c9c44f8cef5509eadf0948767644e8e3",
        "owners_sha": "4221896766fe629504d12f29b8c92a0b2a24f76677ecd254ffcbcd028a51d563",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 5,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "79771289d92029f34b8a7854fb6134b6ecd4a78e6f401cfb30f22f9b1e2f1ba9",
        "members_sha": "4776105acbe9919f7e57a97349c19b7451941ed9e917da22ffd815775c6d2730",
        "owners_sha": "5f7e0068e545d5b3ba44f254e9e3c0f1b5010151efe567a7bd0890356e796fce",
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
        "members_sha": "b52921e3409ed3cfed937a5acffbd8f93778baa19bc2e3238ce8828d688a4044",
        "owners_sha": "5f7e0068e545d5b3ba44f254e9e3c0f1b5010151efe567a7bd0890356e796fce",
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
