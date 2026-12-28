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
        "members_sha": "7d4fa677eea30b0eaf8f34d29f2c755f6f8c99cd765fe2dcd0627d26d2804c6d",
        "owners_sha": "07e66f10e1e97091839d0f1d057c893ef98055a71349266526d5951d21709199",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 263,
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
            "MEMBER_UNREACHABLE": 51,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 53,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "e31d514eef67dc50740e2334071fd0ca26375879d74a7dcb692abd7d44ef102b",
        "members_sha": "1facacd5d77a7a14c678f75b36704e3345353022dfe45abda8863c421de3f245",
        "owners_sha": "07e66f10e1e97091839d0f1d057c893ef98055a71349266526d5951d21709199",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 1165,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 7,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 5,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 7,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 7,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_ABSENT": 1,
            "BINDING_DEFAULT_MISSING": 21,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 22,
            "BINDING_WHEN_RECORDED_INVALID": 3,
            "CATEGORY_LITERAL_PIN_STALE": 140,
            "CITATION_ABSENT": 87,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 13,
            "CLOSURE_MISSING_PARAMETER": 9,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 2,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 12,
            "ENTRYPOINT_DANGLING": 104,
            "ENTRY_FACT_INVALID": 35,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 4,
            "FAMILY_ACCOUNTING_UNREACHED": 10,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FORM_FIELD_BINDING_MISSING": 15,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 44,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 5,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 16,
            "LINK_COUNT_INVALID": 90,
            "LINK_COUNT_RELATIONSHIP_INVALID": 90,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 13,
            "MEMBER_UNREACHABLE": 156,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 3,
            "REQUIRE_PAIRED_INVALID": 6,
            "RULE_JOINED_UNRESOLVED": 4,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 122,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 33,
            "RULE_SUBJECT_UNRESOLVED": 52,
            "SHARED_KEY_COUNT_INVALID": 8,
        },
        "issues_sha": "944ad56536754934b3e4f2d5ce28e55fd2538fbccf0959135c0449468890601c",
        "members_sha": "93594478a4817d87257211de12dcdd9d5a4fa85bdb1ccfbcf003f98922d62e63",
        "owners_sha": "8d3bf893f9331ff9186d644801e464ca118f30569c3d4d5699a39378934ed642",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 5,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "736ff273b05c9f0158f5d7b4e9e8557de64ba1196d1aea5f1ab7defa1d6dcd82",
        "members_sha": "015e337749c1bd0fa322787d8f155788c19a2d3d7f391693b042f17a8c7ff267",
        "owners_sha": "07e66f10e1e97091839d0f1d057c893ef98055a71349266526d5951d21709199",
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
        "members_sha": "239b61493c01eb7cbface31403d4b615045c8f097a0e5265b8ed38fbba289097",
        "owners_sha": "07e66f10e1e97091839d0f1d057c893ef98055a71349266526d5951d21709199",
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
