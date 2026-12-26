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
        "members_sha": "5d9b2747d7cb84d14492cbeb8723d78c7a646ca462b574b6d0f02934d1a9d81d",
        "owners_sha": "0075f84f2d30f6074e9c49292a756ed443bf0465498238a3607ad33cd5c72fc4",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 250,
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
            "MEMBER_UNREACHABLE": 42,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "a29699d91fa37671af14ff3920f0493f2a025f93bdd442ff87b719625da1583a",
        "members_sha": "12948e1c6ef1bc730a83b2befc6d6fc3a35b0314a230a94e2d90cf17c287ede2",
        "owners_sha": "0075f84f2d30f6074e9c49292a756ed443bf0465498238a3607ad33cd5c72fc4",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 871,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 2,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 3,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 2,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 6,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 12,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_ABSENT": 15,
            "BINDING_DEFAULT_MISSING": 11,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 11,
            "BINDING_POSTURE_ABSENT": 97,
            "BINDING_STANDING_DEFAULT_REFUSED": 7,
            "BINDING_WHEN_RECORDED_INVALID": 3,
            "CATEGORY_LITERAL_PIN_STALE": 51,
            "CITATION_ABSENT": 86,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 12,
            "CLOSURE_MISSING_PARAMETER": 7,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 4,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 1,
            "ENTRYPOINT_DANGLING": 98,
            "FAMILY_ACCOUNTING_UNREACHED": 7,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 3,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 13,
            "FORM_FIELD_BINDING_MISSING": 13,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 18,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 5,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 64,
            "LINK_COUNT_INVALID": 37,
            "LINK_COUNT_RELATIONSHIP_INVALID": 83,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 12,
            "MEMBER_UNREACHABLE": 99,
            "NOMINEE_AGGREGATE_PRODUCER_MISSING": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 5,
            "RULE_JOINED_UNRESOLVED": 10,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 17,
            "RULE_SUBJECT_RESULTS_INVALID": 15,
            "RULE_SUBJECT_UNRESOLVED": 21,
            "SHARED_KEY_COUNT_INVALID": 1,
            "SUCCESSION_PACKAGE_INCOMPLETE": 1,
        },
        "issues_sha": "c1c73980b178413bbdf6401ce70156d8d987dab09e3b5cf42360d02e1b0c369d",
        "members_sha": "b1a79d221229019f90c1f8a6d4050578828b6780740b941f0c86820bcbb24bb0",
        "owners_sha": "dfba1ed7e90f025d653b9d3340702af993c6ae81d53bfc1b9dcc1024e05c80b1",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 6,
        "codes": {
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 1,
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "8ef5e510db0c4e436eafbbfddf5d6579fb9cb296c1db0e71a79cedce626ab217",
        "members_sha": "ef77c66cc4d137977967eab104febbecea84f8968cc7d5a63007dfb34396d3e8",
        "owners_sha": "fec4d3ab9ccd52ed4733d89c349d2eab53d0e05f57cae2690d391b418cd742d1",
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
        "members_sha": "ac8297d861de26b4806571ca87e9694fe302539557a188faebb54051d7b777f2",
        "owners_sha": "0075f84f2d30f6074e9c49292a756ed443bf0465498238a3607ad33cd5c72fc4",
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
