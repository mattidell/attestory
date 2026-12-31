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
        "members_sha": "d564edfe51191593470949f11cd951ed20144009bf4ab89493c445abd90fecb1",
        "owners_sha": "782c97fb282d377f1dcff47ef858cb9e9f3390ccef4113b0e15d33c7562c071c",
    },
    "mutation_remove_source_families": {
        "ok": False,
        "issue_count": 264,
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
            "MEMBER_UNREACHABLE": 51,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 53,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 10,
        },
        "issues_sha": "3ed0246fbcbd338c4ef51c0866ee229ed9e2ae82c332a50098a933f4b8ac6650",
        "members_sha": "0c7721e16a100d1644c0b57e64c952497f3ddcf2dd010998ccb85e49fc662394",
        "owners_sha": "782c97fb282d377f1dcff47ef858cb9e9f3390ccef4113b0e15d33c7562c071c",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 1184,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 3,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 5,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 3,
            "ATTACHMENT_ADJUSTMENT_FAMILY_ABSENT": 1,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 1,
            "ATTACHMENT_LIMIT_SYMBOL_ABSENT": 3,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 8,
            "ATTACHMENT_ROW_MEMBER_MISMATCH": 1,
            "ATTACHMENT_ROW_SUBTOTAL_MISMATCH": 1,
            "ATTACHMENT_SINGLE_FAMILY_BIJECTION_MISMATCH": 1,
            "BINDING_DEFAULT_ABSENT": 20,
            "BINDING_DEFAULT_MISSING": 11,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 12,
            "BINDING_WHEN_RECORDED_INVALID": 1,
            "CATEGORY_LITERAL_PIN_STALE": 87,
            "CITATION_ABSENT": 96,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 9,
            "CLOSURE_MISSING_PARAMETER": 19,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 2,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 1,
            "ENTRYPOINT_DANGLING": 101,
            "ENTRY_FACT_INVALID": 24,
            "EXCLUSIVITY_COUNTERPART_ABSENT": 3,
            "FAMILY_ACCOUNTING_UNREACHED": 8,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 4,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FORM_FIELD_BINDING_MISSING": 20,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 22,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 5,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 8,
            "LINK_COUNT_INVALID": 95,
            "LINK_COUNT_RELATIONSHIP_INVALID": 90,
            "LINK_COVERAGE_INVALID": 12,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 14,
            "MEMBER_UNREACHABLE": 216,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 3,
            "REQUIRE_PAIRED_INVALID": 11,
            "RULE_JOINED_UNRESOLVED": 17,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 147,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 1,
            "RULE_SUBJECT_RESULTS_INVALID": 29,
            "RULE_SUBJECT_UNRESOLVED": 50,
            "SHARED_KEY_COUNT_INVALID": 11,
        },
        "issues_sha": "46aa97cfbe805ea3481797ea8cbaa7bdbeca589fae6cf34700acb52682547d99",
        "members_sha": "83b5ce316a202dd3e8abb9798efae6cd9becfb1720513d3bcc61ddd60d0cdd14",
        "owners_sha": "b5f44d20a9ced403020035ca530f868f209d42b06f20aa608cdc1078708b03c4",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 5,
        "codes": {
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 1,
            "ENTRYPOINT_VERSION_MISMATCH": 1,
            "MEMBER_ABSENT": 2,
            "RULE_SUBJECT_RESULTS_INVALID": 1,
        },
        "issues_sha": "f5f421f7a717f82b8f089d22ef81d7879aa7736b9057b786ccd1fa2534042b49",
        "members_sha": "68b2bba3d7a285345860b6bd192e25503d467458402b51800c65bc7dc142eaa4",
        "owners_sha": "0aadf6eeb2803b960c996843e5535ee9572b7fe1680f5dd34a113e5aa971ef0a",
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
        "members_sha": "655dfadf9dd63608c3487e6909a65ecd92e0713fc0042d870c2232361d2e3fe5",
        "owners_sha": "782c97fb282d377f1dcff47ef858cb9e9f3390ccef4113b0e15d33c7562c071c",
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
