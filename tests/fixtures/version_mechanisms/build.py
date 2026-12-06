"""Build the synthetic v1 -> v2 publication surface for the version-mechanism tests.

Run from the repo root: ``python3 tests/fixtures/version_mechanisms/build.py``.
It rewrites the committed JSON beside it. Everything here is synthetic
(``demo.*``). Package v1 pins rate v1 (10); package v2 pins rate v2 (12).
Both are published in one registry; each release attests that registry.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
MEMBERS = HERE / "members"
RELEASES = HERE / "releases"
PACKAGE_ID = "demo.package.mechanisms"
RELEASE_ID = "demo.release.mechanisms"
SCOPE = {"tax_year": 2025, "jurisdiction": "US-federal", "family": "individual-income-tax"}


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode("utf-8") if isinstance(text, str) else text).hexdigest()


def parameter(version: str, rate: str) -> dict[str, Any]:
    return {
        "schema": "parameter-declaration.v1",
        "id": "demo.parameter.mechanism-rate",
        "version": version,
        "scope": dict(SCOPE),
        "values": {"rate": rate},
    }


RULE: dict[str, Any] = {
    "schema": "rule-artifact.v1",
    "id": "demo.rule.mechanism-amount",
    "version": "v1",
    "scope": dict(SCOPE),
    "role": "computation",
    "requires": [],
    "pins": [],
    "when": True,
    "value": {"op": "parameter", "key": "rate", "parameter_id": "demo.parameter.mechanism-rate"},
    "publishes": "demo.mechanism.amount",
    "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []},
}


def package(version: str, rate_version: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "schema": "artifact-package.v1",
        "id": PACKAGE_ID,
        "version": version,
        "scope": dict(SCOPE),
        "admitted_schemas": ["parameter-declaration.v1", "rule-artifact.v1"],
        "members": [
            {"id": "demo.parameter.mechanism-rate", "version": rate_version, "role": "parameter",
             "schema": "parameter-declaration.v1"},
            {"id": RULE["id"], "version": "v1", "role": "computation", "schema": "rule-artifact.v1"},
        ],
        "entrypoints": [{"id": RULE["id"], "version": "v1"}],
        "input_bindings": [],
        "composition_obligations": [],
    }
    body["package_checksum"] = sha(canonical(body))
    return body


def write(path: Path, value: Any) -> bytes:
    raw = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw


def main() -> None:
    citizens = [parameter("v1", "10"), parameter("v2", "12"), RULE]
    packages = [package("v1", "v1"), package("v2", "v2")]
    for citizen in citizens:
        write(MEMBERS / f"{citizen['id']}.{citizen['version']}.json", citizen)
    for body in packages:
        write(MEMBERS / f"package.{body['version']}.json", body)
    registry = {
        "citizens": sorted(
            ({"id": c["id"], "version": c["version"], "checksum": sha(canonical(c))} for c in citizens),
            key=lambda row: (row["id"], row["version"]),
        ),
        "packages": [
            {"id": p["id"], "version": p["version"], "checksum": p["package_checksum"]} for p in packages
        ],
    }
    registry_raw = write(MEMBERS / "published-packages.json", registry)
    for version in ("v1", "v2"):
        write(RELEASES / f"{RELEASE_ID}.{version}.json", {
            "id": RELEASE_ID, "version": version, "schema": "release-registry.v1",
            "package_registry_sha256": sha(registry_raw),
        })


if __name__ == "__main__":
    main()
