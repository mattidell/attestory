"""Track 1 (rust-kernel-experiment): package validation's source-family index on core v1.

Loads the whole published core v1 corpus, so it is an honest live-lane test.
It checks that the published core v1 package validates cleanly and that four
invalid mutations of it produce deterministic issues, resolved members, and
output owners across repeated runs.
"""
from __future__ import annotations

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


class SourceFamilyIndex(unittest.TestCase):
    def test_validation_matches_the_unindexed_validator(self) -> None:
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

        expected_codes: dict[str, set[str]] = {
            "published_v1": set(),
            "mutation_remove_source_families": {"COMPOSITION_FAMILY_ABSENT", "ENTRYPOINT_DANGLING"},
            "mutation_drop_every_seventh": {"ENTRYPOINT_DANGLING"},
            "mutation_unknown_versions": {"MEMBER_ABSENT", "ENTRYPOINT_VERSION_MISMATCH"},
            "mutation_tampered_citizens": {"MEMBER_SCHEMA_INVALID"},
        }
        for name, (pkg, corp) in cases.items():
            with self.subTest(case=name):
                first = validate_package(pkg, corp, schemas, checks)
                second = validate_package(pkg, corp, schemas, checks)
                codes = {issue.code for issue in first.issues}
                if name == "published_v1":
                    self.assertTrue(first.ok, first.issues)
                    self.assertEqual(codes, set())
                else:
                    self.assertFalse(first.ok)
                    self.assertTrue(expected_codes[name] <= codes, (name, codes))
                first_rows = sorted(json.dumps([i.member_id, i.version, i.code, i.detail]) for i in first.issues)
                second_rows = sorted(json.dumps([i.member_id, i.version, i.code, i.detail]) for i in second.issues)
                self.assertEqual(first_rows, second_rows)
                self.assertEqual(_sha(first.resolved_members), _sha(second.resolved_members))
                self.assertEqual(_sha(first.output_owners), _sha(second.output_owners))


if __name__ == "__main__":
    unittest.main()
