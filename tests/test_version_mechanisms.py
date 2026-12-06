"""Versioning mechanisms on a synthetic v1 -> v2 publication surface.

After the pre-1.0 squash every shipped schema and the core package are v1,
so the mechanisms that matter once a v2 exists are proven here on a tiny
demo surface (``tests/fixtures/version_mechanisms``, rebuilt by its
``build.py``): exact pinning, adoption supersession, and refusal of rewritten
published bytes. Schema immutability is covered by
``tests/test_schema_registry.py``; family handover by
``tests/test_family_handover_fold.py``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.production_resolver import (
    PublicationSurface,
    Refusal,
    ResolvedGraph,
    resolve_production_package,
)

HERE = Path(__file__).resolve().parent / "fixtures" / "version_mechanisms"
RELEASE_ID = "demo.release.mechanisms"
USER = "demo.user.filer-1"
SCOPE = {"jurisdiction": "us", "year": "2025"}


def _surface(root: Path = HERE) -> PublicationSurface:
    return PublicationSurface(root / "releases", root / "members" / "published-packages.json", root / "members")


def _adoption(version: str, *, act_id: str, revision: int, root: Path = HERE,
              supersedes: str | None = None) -> dict[str, Any]:
    package = json.loads((root / "members" / f"package.{version}.json").read_text("utf-8"))
    release = (root / "releases" / f"{RELEASE_ID}.{version}.json").read_bytes()
    payload: dict[str, Any] = {
        "audit": {"note": "demo.version-mechanisms"},
        "package": {"id": package["id"], "version": version, "checksum": package["package_checksum"]},
        "release": {"id": RELEASE_ID, "version": version, "checksum": hashlib.sha256(release).hexdigest()},
        "revision": revision,
        "scope": dict(SCOPE),
    }
    if supersedes is not None:
        payload["supersedes"] = supersedes
    return {
        "schema": "act.v1", "act_id": act_id, "kind": "package-adoption", "actor": USER,
        "at": "2026-01-01T00:00:00Z", "committed_against": revision - 1, "payload": payload,
    }


def _resolve(acts: list[dict[str, Any]], *, revision: int = 10, root: Path = HERE) -> ResolvedGraph | Refusal:
    return resolve_production_package(
        acts, run_scope=SCOPE, scope_user=USER, workspace_revision=revision, surface=_surface(root),
    )


def _rate(result: ResolvedGraph | Refusal) -> tuple[str, str]:
    assert isinstance(result, ResolvedGraph), result
    (parameter,) = [m for m in result.resolved_members if m["id"] == "demo.parameter.mechanism-rate"]
    return parameter["version"], parameter["values"]["rate"]


def test_each_adoption_resolves_exactly_the_pinned_members() -> None:
    # Both versions are published side by side; neither leaks into the other.
    assert _rate(_resolve([_adoption("v1", act_id="demo.adopt.1", revision=1)])) == ("v1", "10")
    assert _rate(_resolve([_adoption("v2", act_id="demo.adopt.2", revision=1)])) == ("v2", "12")


def test_a_pinned_v1_run_reproduces_after_v2_is_published() -> None:
    acts = [_adoption("v1", act_id="demo.adopt.1", revision=1)]
    first = _resolve(acts)
    again = _resolve(acts)
    assert isinstance(first, ResolvedGraph) and isinstance(again, ResolvedGraph)
    assert first.package == again.package
    assert first.resolved_members == again.resolved_members


def test_a_later_adoption_supersedes_the_earlier_one() -> None:
    v1 = _adoption("v1", act_id="demo.adopt.1", revision=1)
    v2 = _adoption("v2", act_id="demo.adopt.2", revision=3, supersedes="demo.adopt.1")
    assert _rate(_resolve([v1, v2])) == ("v2", "12")
    # At a workspace revision before the successor was committed, v1 is current.
    assert _rate(_resolve([v1, v2], revision=1)) == ("v1", "10")


def test_a_supersession_that_does_not_advance_is_refused() -> None:
    v1 = _adoption("v1", act_id="demo.adopt.1", revision=3)
    v2 = _adoption("v2", act_id="demo.adopt.2", revision=3, supersedes="demo.adopt.1")
    refusal = _resolve([v1, v2])
    assert isinstance(refusal, Refusal) and refusal.reason == "ADOPTION_SUPERSESSION_INVALID"


@pytest.fixture
def copied(tmp_path: Path) -> Path:
    root = tmp_path / "surface"
    shutil.copytree(HERE, root, ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    return root


def _rewrite(path: Path, **changes: Any) -> None:
    body = json.loads(path.read_text("utf-8"))
    body.update(changes)
    path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", "utf-8")


def test_a_rewritten_published_member_is_refused(copied: Path) -> None:
    adoption = _adoption("v1", act_id="demo.adopt.1", revision=1, root=copied)
    _rewrite(copied / "members" / "demo.parameter.mechanism-rate.v1.json", values={"rate": "11"})
    refusal = _resolve([adoption], root=copied)
    assert isinstance(refusal, Refusal) and refusal.reason == "MEMBER_ABSENT_OR_MISMATCH"


def test_a_rewritten_published_package_is_refused(copied: Path) -> None:
    adoption = _adoption("v1", act_id="demo.adopt.1", revision=1, root=copied)
    path = copied / "members" / "package.v1.json"
    body = json.loads(path.read_text("utf-8"))
    body["members"][0]["version"] = "v2"
    from packages.derivation.package_validation import package_instance_checksum

    body["package_checksum"] = package_instance_checksum(body)
    path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", "utf-8")
    refusal = _resolve([adoption], root=copied)
    assert isinstance(refusal, Refusal) and refusal.reason == "PACKAGE_ABSENT_OR_MISMATCH"


def test_a_registry_that_no_release_attests_is_refused(copied: Path) -> None:
    adoption = _adoption("v1", act_id="demo.adopt.1", revision=1, root=copied)
    registry = copied / "members" / "published-packages.json"
    registry.write_text(registry.read_text("utf-8") + " ", "utf-8")
    refusal = _resolve([adoption], root=copied)
    assert isinstance(refusal, Refusal) and refusal.reason == "REGISTRY_CHECKSUM_MISMATCH"
