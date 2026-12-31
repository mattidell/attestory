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
        "members_sha": "7ee59b8208daef29e5305349cffad0ec705e19e7191e502bdab315f75f69ba12",
        "owners_sha": "f7df3ca438d885ae3e86d082011b5f722a1895b7c807b92b137b0a467f1faf80",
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
        "members_sha": "67a44beb3271273b0f239703d79bca34ca097e8b19d12fc52df2a2ed973ae6ec",
        "owners_sha": "f7df3ca438d885ae3e86d082011b5f722a1895b7c807b92b137b0a467f1faf80",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 740,
        "codes": {
            "ANSWER_EXPLANATION_FACT_TYPE_NOT_ADMITTED": 6,
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 5,
            "ANSWER_EXPLANATION_VALUE_OUTSIDE_DOMAIN": 6,
            "ATTACHMENT_COMPOSITION_ABSENT": 2,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 16,
            "ATTACHMENT_LIMIT_SYMBOL_ABSENT": 1,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 4,
            "ATTACHMENT_TRIGGER_CITATION_ABSENT": 1,
            "BINDING_DEFAULT_MISSING": 23,
            "BINDING_FACT_TYPE_NOT_ADMITTED": 23,
            "BINDING_WHEN_RECORDED_INVALID": 1,
            "CATEGORY_LITERAL_PIN_STALE": 74,
            "CITATION_ABSENT": 83,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 9,
            "CLOSURE_MISSING_PARAMETER": 20,
            "COMPOSITION_MEMBER_MISSING": 2,
            "CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT": 14,
            "ENTRYPOINT_DANGLING": 103,
            "FAMILY_ACCOUNTING_UNREACHED": 7,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "FIELD_REF_UNKNOWN_FIELD": 13,
            "FORM_FIELD_BINDING_MISSING": 18,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 24,
            "LAYERED_CHILD_SYMBOL_UNPRODUCED": 6,
            "LAYERED_FACT_TYPE_NOT_ADMITTED": 6,
            "LINK_COUNT_INVALID": 1,
            "LINK_COUNT_RELATIONSHIP_INVALID": 2,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 16,
            "MEMBER_UNREACHABLE": 157,
            "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED": 1,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 16,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 25,
            "RULE_SUBJECT_RESULTS_INVALID": 32,
            "RULE_SUBJECT_UNRESOLVED": 13,
            "SHARED_KEY_COUNT_INVALID": 2,
        },
        "issues_sha": "82fc12880bb9efb5b10e889d96bf012b20889b439a5550a900baf5a1ca5fc4cd",
        "members_sha": "e10c089eb1283573527fead92c79d609481ef5d5274de613242326f6ffeb709d",
        "owners_sha": "5dc5aac55ddd5ba4b990915b2a06ad16bd1bf5cd66cc001f98ebfe7c77c85a20",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 7,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 2,
            "FAMILY_BLOCK_EXPLANATION_QUESTION_ABSENT": 2,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 1,
        },
        "issues_sha": "36d322f64738f82fcfc59adf5adf1c88037876cd314110b8f22e6a5a8b76214c",
        "members_sha": "2c46381aba52d6eb7717d8c12a9365d3d7a33faaa3df32dafefd37b1ab76fe28",
        "owners_sha": "f7df3ca438d885ae3e86d082011b5f722a1895b7c807b92b137b0a467f1faf80",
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
        "members_sha": "62115e6b07eb67e5393276b1890218909c6a5cc55f584ae8537de8392c51f8e7",
        "owners_sha": "f7df3ca438d885ae3e86d082011b5f722a1895b7c807b92b137b0a467f1faf80",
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
