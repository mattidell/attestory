"""The canonical core of the current tree, for tests that run a return on it.

Stage 2A squashed the core-calculations package, its registry and release to
``v1``. Content citizens kept their own newest version (for example
``core_calculations.bundle.v4.json``) and every older file was removed. A test
that named an older file by version reads the current one through
``content_path`` or ``load_content``; a test that adopted an older core adopts
``PACKAGE`` with ``adoption_payload``.

Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import cache
from pathlib import Path
from typing import Any, Mapping

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import PackageValidation, validate_package
from packages.derivation.production_resolver import PublicationSurface
from packages.tax.core import CORE_ID, CORE_VERSION
from tools.package_successor import load_corpus

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "packages/content/tax/2025"
RELEASE_DIR = ROOT / "packages/sample_data/student_loan_worksheet_integration/publication_surface/releases"

PACKAGE_ID = CORE_ID
PACKAGE_VERSION = CORE_VERSION
PACKAGE = CONTENT / f"package.core-calculations.{CORE_VERSION}.json"
REGISTRY = CONTENT / "published-packages.v1.json"
RELEASE_ID = "demo.release.sli-worksheet-integration.2025"
RELEASE_VERSION = "v1"
RELEASE = RELEASE_DIR / f"{RELEASE_ID}.{RELEASE_VERSION}.json"
SURFACE = PublicationSurface(RELEASE_DIR, REGISTRY, CONTENT)

_VERSIONED = re.compile(r"^(?P<stem>.+?)(?:\.v(?P<number>\d+))?\.json$")


def _version_number(path: Path) -> int:
    match = _VERSIONED.match(path.name)
    return int(match.group("number")) if match and match.group("number") else 0


@cache
def content_path(name: str) -> Path:
    """The current file for a content name, with or without a version.

    ``core_calculations.bundle.v2.json`` and ``core_calculations.bundle.json``
    both resolve to the file the tree holds now. Raises ``FileNotFoundError``
    when no version of the citizen is left.
    """
    match = _VERSIONED.match(name)
    if match is None:
        raise FileNotFoundError(name)
    stem = match.group("stem")
    candidates = [CONTENT / f"{stem}.json", *CONTENT.glob(f"{stem}.v*.json")]
    found = [path for path in candidates if path.is_file() and _VERSIONED.match(path.name).group("stem") == stem]  # type: ignore[union-attr]
    if not found:
        raise FileNotFoundError(CONTENT / name)
    return max(found, key=_version_number)


def load_content(name: str) -> dict[str, Any]:
    """The JSON body of ``content_path(name)``."""
    return dict(json.loads(content_path(name).read_text("utf-8")))


@cache
def package() -> dict[str, Any]:
    return dict(json.loads(PACKAGE.read_text("utf-8")))


@cache
def validation() -> PackageValidation:
    """``package()`` checked against the whole corpus, once per process. Read it; don't change it.

    Loading and checking every citizen takes over a second, so the modules that
    slice the package share one result. ``conftest.py`` prepares it before the
    fast lane times its first test.
    """
    corpus, _ = load_corpus(CONTENT)
    return validate_package(package(), corpus, DerivationSchemas())


def member_version(member_id: str) -> str:
    """The version of one package member (any role)."""
    for member in package()["members"]:
        if member["id"] == member_id:
            return str(member["version"])
    raise KeyError(member_id)


def adoption_payload(
    *, revision: int, scope: Mapping[str, str], note: str = "demo.core-v1.adopt"
) -> dict[str, Any]:
    """A ``package-adoption`` payload adopting the core and release on ``scope``."""
    release_bytes = RELEASE.read_bytes()
    return {
        "audit": {"note": note},
        "package": {
            "id": PACKAGE_ID,
            "version": PACKAGE_VERSION,
            "checksum": package()["package_checksum"],
        },
        "release": {
            "id": RELEASE_ID,
            "version": RELEASE_VERSION,
            "checksum": hashlib.sha256(release_bytes).hexdigest(),
        },
        "revision": revision,
        "scope": dict(scope),
    }
