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
        "members_sha": "453b9ae7d9a58dfc85296e99ab7f78770c49b9672fdcd0f63786db4ab1d27065",
        "owners_sha": "70c781596b52468738180ad9265988763da4f48824cc4d7e30a3f331e7504ec3",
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
            "ENTRYPOINT_DANGLING": 17,
            "FAMILY_ACCOUNTING_UNREACHED": 28,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 30,
            "MEMBER_UNREACHABLE": 38,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 52,
            "RULE_SELECTION_DEPENDENCIES_INVALID": 8,
        },
        "issues_sha": "0dc9f9e317ec5bb2a3d541462c1eb920a3a4dd312ac327d903648c2a63d5c5c5",
        "members_sha": "a595df197d740285bd6a2aa75a0100553eaff91b0cedab6c89875181a592e568",
        "owners_sha": "70c781596b52468738180ad9265988763da4f48824cc4d7e30a3f331e7504ec3",
    },
    "mutation_drop_every_seventh": {
        "ok": False,
        "issue_count": 510,
        "codes": {
            "ANSWER_EXPLANATION_QUESTION_ABSENT": 2,
            "ATTACHMENT_ANSWER_FACT_TYPE_ABSENT": 6,
            "ATTACHMENT_COMPOSITION_BIJECTION_MISMATCH": 2,
            "ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH": 12,
            "ATTACHMENT_ROW_FAMILY_ABSENT": 7,
            "BINDING_DEFAULT_ABSENT": 15,
            "BOUND_SOURCE_TARGET_UNDECLARED": 1,
            "CATEGORY_LITERAL_PIN_STALE": 39,
            "CITATION_ABSENT": 97,
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED": 5,
            "CLOSURE_MISSING_PARAMETER": 4,
            "COMPOSITION_CLOSURE_READS_MISMATCH": 1,
            "COMPOSITION_FAMILY_ABSENT": 4,
            "COMPOSITION_INPUT_PINS_MISMATCH": 1,
            "COMPOSITION_VALUE_REFS_MISMATCH": 1,
            "ENTRYPOINT_DANGLING": 91,
            "FAMILY_ACCOUNTING_UNREACHED": 7,
            "FAMILY_BLOCK_EXPLANATION_FAMILY_ABSENT": 4,
            "FIELD_REF_UNKNOWN_FIELD": 11,
            "FORM_FIELD_BINDING_MISSING": 12,
            "INPUT_QUESTION_FACT_TYPE_NOT_ADMITTED": 7,
            "LINK_COUNT_INVALID": 10,
            "LINK_COVERAGE_INVALID": 3,
            "MAPPING_FACT_TYPE_NOT_ADMITTED": 14,
            "MEMBER_UNREACHABLE": 80,
            "QUANTITY_VOCABULARY_ABSENT": 1,
            "REQUIRE_PAIRED_INVALID": 5,
            "RULE_JOINED_UNRESOLVED": 19,
            "RULE_SELECTION_ACTIVITY_SURFACE_INVALID": 14,
            "RULE_SUBJECT_RESULTS_INVALID": 11,
            "RULE_SUBJECT_UNRESOLVED": 23,
            "SHARED_KEY_COUNT_INVALID": 1,
        },
        "issues_sha": "8835580ea3690737af1d3d2c9d634e79befd332f70f19727f34c5aec012509e6",
        "members_sha": "76fc0540091b580bdb71c3dde33199c0cb8d502c1a8ea0542eacd32c087b1fc0",
        "owners_sha": "4f7bfa0b2c22e981329bde9ef37e5adb1fad769268d7bfb637c8079ca57fc577",
    },
    "mutation_unknown_versions": {
        "ok": False,
        "issue_count": 12,
        "codes": {
            "ENTRYPOINT_VERSION_MISMATCH": 1,
            "MEMBER_ABSENT": 2,
            "MEMBER_UNREACHABLE": 9,
        },
        "issues_sha": "948b5179062179d96ee1f4c76adf6a4dba31ece20a9ec88a3093698a563caf4a",
        "members_sha": "1753b6ed39fa18a1e24a0083f34d3558645094ac3248aeac5a72fc50c3990439",
        "owners_sha": "56a7dd429e94a447eac9b3daadd243e1e3c8adcf5e700e620ced4287c3f6de81",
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
        "members_sha": "2b179b694c4397087d9f709b27ca1498de21738cac7f3b3cc1b6a32fa36cf205",
        "owners_sha": "70c781596b52468738180ad9265988763da4f48824cc4d7e30a3f331e7504ec3",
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
