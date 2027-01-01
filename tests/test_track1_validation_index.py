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
        "members_sha": "379923b798eb5be95b2b06ec29d94d814429aeafcc2472527a5544bf5b1c8a50",
        "owners_sha": "c82a11e973adc54f5ea5ab638471d44650a37002964660ac107d74f9edd37bca",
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
        "members_sha": "10f0c8d8354719dd816e6df1688c4e7f6f224cea70ced86ee62f30107804fd46",
        "owners_sha": "c82a11e973adc54f5ea5ab638471d44650a37002964660ac107d74f9edd37bca",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 984,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 7,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 9,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 7,
            "ATTACHMENT_COMPOSITION_ABSENT": 2,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 16,
            "ATTACHMENT_LIMIT_SYMBOL_ABSENT": 1,
            "ATTACHMENT_LINE_AUTHORITY_MISMATCH": 1,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 5,
            "ATTACHMENT_ROW_MEMBER_MISMATCH": 1,
            "ATTACHMENT_ROW_SUBTOTAL_MISMATCH": 1,
            "ATTACHMENT_SINGLE_FAMILY_BIJECTION_MISMATCH": 1,
            "ATTACHMENT_TRIGGER_CITATION_ABSENT": 1,
            "BINDING_DEFAULT_MISSING": 25,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 25,
            "BINDING_POSTURE_ABSENT": 120,
            "BINDING_WHEN_RECORDED_INVALID": 1,
            "CATEGORY_LITERAL_PIN_STALE": 90,
            "CITATION_ABSENT": 96,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 9,
            "CLOSURE_MISSING_PARAMETER": 23,
            "COMPOSITION_MEMBER_MISSING": 2,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 15,
            "ENTRYPOINT_DANGLING": 101,
            "ENTRY_FACT_INVALID": 1,
            "FAMILY_ACCOUNTING_UNREACHED": 7,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 13,
            "FORM_FIELD_BINDING_MISSING": 11,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 28,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 3,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 61,
            "LINK_COUNT_INVALID": 2,
            "LINK_COUNT_RELATIONSHIP_INVALID": 3,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 20,
            "MEMBER_UNREACHABLE": 138,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 23,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 34,
            "RULE_SUBJECT_RESULTS_INVALID": 42,
            "RULE_SUBJECT_UNRESOLVED": 26,
            "SHARED_KEY_COUNT_INVALID": 4,
        },
        "issues_sha": "28d164aca25f47f06fbfc3680cef355650fff9bca10dd391ac70a802187551be",
        "members_sha": "050c55e9814398fca05735f8a6b394ab15ef1a1532c1d2cbf7e79c65fd6a1856",
        "owners_sha": "ef8a5e7af571696c0376c3179925432653fa1c5544cef2125f27528cf402bef4",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 5,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 1,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 2,
        },
        "issues_sha": "7f536959cc390cc19e4c6f8f9887ef15d08c25bad93429cb4558813d1717130e",
        "members_sha": "718d90e2022318d7fc5a4a38bc0db9ce29868b88c5b4b5380939f3b9128d24b4",
        "owners_sha": "c68885001b2db011d6e8c7265fa789332e8bf15b91bf5e1599aa7b422a7a398a",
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
        "members_sha": "49c221bec3b21e85ee4dd62297ede878c484ef2ac928a83aeb5152ce8bca32f0",
        "owners_sha": "c82a11e973adc54f5ea5ab638471d44650a37002964660ac107d74f9edd37bca",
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
