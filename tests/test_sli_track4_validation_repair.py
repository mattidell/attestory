"""Track 4 repair: package validation runs nominee and entrypoint checks on core v1.

Core calculations v1 is on ``artifact-package.v1``. The nominee return
cross-checks and the exact entrypoint-pin checks must run on the current
package and on later package versions without silent skips. Each case below
mutates the published core v1 package and shows validation catches it.
"""
from __future__ import annotations

import copy
import functools
import json
import unittest
from typing import Any

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import package_instance_checksum, validate_package
from tests import core_v1

# Each case validates the published core-calculations package, or that package with one mutant.
pytestmark = pytest.mark.live

SCHEDULE_B = "tax.us.2025.rule.attachment.schedule-b"


@functools.cache
def _schemas() -> DerivationSchemas:
    return DerivationSchemas()


@functools.cache
def _cached_corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in core_v1.CONTENT.glob("*.json"):
        body = json.loads(path.read_text("utf-8"))
        if isinstance(body, dict) and isinstance(body.get("id"), str) and isinstance(body.get("version"), str):
            corpus[(body["id"], body["version"])] = body
    return corpus


def _corpus() -> dict[tuple[str, str], dict[str, Any]]:
    return dict(_cached_corpus())


def _package() -> dict[str, Any]:
    return copy.deepcopy(core_v1.package())


def _codes(package: dict[str, Any], corpus: dict[tuple[str, str], dict[str, Any]] | None = None) -> set[str]:
    package["package_checksum"] = package_instance_checksum(package)
    result = validate_package(package, corpus if corpus is not None else _corpus(), _schemas())
    return {issue.code for issue in result.issues}


class CoreNomineeCrossChecks(unittest.TestCase):
    def test_published_v1_validates(self) -> None:
        self.assertEqual(_codes(_package()), set())

    def test_v1_rejects_split_attachment_and_line2b_pins(self) -> None:
        package = _package()
        package["members"] = [
            {**member, "version": "v6"} if member["id"] == SCHEDULE_B else member
            for member in package["members"]
        ]
        package["entrypoints"] = [
            {**entry, "version": "v6"} if entry["id"] == SCHEDULE_B else entry
            for entry in package["entrypoints"]
        ]
        self.assertIn("NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED", _codes(package))

    def test_v1_rejects_divergent_schedule_b_and_line2b_nominee_symbols(self) -> None:
        corpus = _corpus()
        schedule_b_version = core_v1.member_version(SCHEDULE_B)
        schedule_b = copy.deepcopy(corpus[(SCHEDULE_B, schedule_b_version)])
        nominee_row = schedule_b["itemizations"][0]["adjustment_rows"][0]
        nominee_row["selection"]["paths"][1]["subtotal_symbol"] = "demo.wrong-derived-nominee-subtotal"
        corpus[(SCHEDULE_B, schedule_b_version)] = schedule_b
        self.assertIn("NOMINEE_RETURN_SYMBOL_MISMATCH", _codes(_package(), corpus))

    def test_a_later_version_is_checked_without_another_edit(self) -> None:
        package = _package()
        package["version"] = "v2"
        package["members"] = [
            {**member, "version": "v6"} if member["id"] == SCHEDULE_B else member
            for member in package["members"]
        ]
        self.assertIn("NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED", _codes(package))


class PackageEntrypointPins(unittest.TestCase):
    def test_v1_rejects_a_stale_entrypoint_version(self) -> None:
        package = _package()
        self.assertEqual(package["schema"], "artifact-package.v1")
        package["entrypoints"] = [
            {**entry, "version": "v0"} if entry["id"] == "tax.us.2025.rule.sli-statement-loan-support" else entry
            for entry in package["entrypoints"]
        ]
        self.assertIn("ENTRYPOINT_VERSION_MISMATCH", _codes(package))

    def test_v1_rejects_a_dangling_entrypoint(self) -> None:
        package = _package()
        package["entrypoints"] = [*package["entrypoints"], {"id": "demo.rule.no-such-member", "version": "v1"}]
        self.assertIn("ENTRYPOINT_DANGLING", _codes(package))


if __name__ == "__main__":
    unittest.main()
