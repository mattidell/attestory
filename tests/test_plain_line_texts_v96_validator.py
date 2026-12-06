"""The nominee-return successor graph on the current core package.

The v95 and v96 packages are gone. The check still requires the current
core to carry one successor set: interest composition v4, line 2b rule v8,
line 2b field v7, and the Schedule B attachment rule v7. A package that
moves the field off that set is rejected.

Measured reason for the live marker: loading the corpus and validating the
package sits above the fast-lane budget.
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import (
    load_published_citizen_checksums,
    package_instance_checksum,
    validate_package,
)
from tests.core_v1 import PACKAGE, PACKAGE_VERSION, REGISTRY
from tools.package_successor import load_corpus

pytestmark = pytest.mark.live

CONTENT = Path(__file__).resolve().parents[1] / "packages/content/tax/2025"
FIELD = "tax.us.2025.form1040.line-2b"
MIXED = "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED"


@lru_cache(maxsize=1)
def _corpus() -> Any:
    return load_corpus(CONTENT)[0]


def _package() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(PACKAGE.read_text(encoding="utf-8")))


def _codes(package: dict[str, Any], field_version: str | None = None) -> list[str]:
    body = copy.deepcopy(package)
    if field_version is not None:
        next(pin for pin in body["members"] if pin["id"] == FIELD)["version"] = field_version
        body["package_checksum"] = package_instance_checksum(body)
    checks = load_published_citizen_checksums(REGISTRY)
    return [issue.code for issue in validate_package(body, _corpus(), DerivationSchemas(), checks).issues]


def test_current_package_with_line_2b_field_v7_is_accepted() -> None:
    package = _package()
    assert package["version"] == PACKAGE_VERSION
    assert next(pin for pin in package["members"] if pin["id"] == FIELD)["version"] == "v7"
    assert _codes(package) == []


def test_current_package_with_line_2b_field_v6_is_rejected() -> None:
    """A field pin off the successor set is refused.

    The form-field v6 file was removed with the squash, so the package also
    reports that member absent. The successor-graph code still fires.
    """
    codes = _codes(_package(), "v6")
    assert MIXED in codes
    assert "MEMBER_ABSENT" in codes
