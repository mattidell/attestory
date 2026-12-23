"""Republish the pre-1.0 core v1, or check its generated files with --check.

Composition commands edit only the package. Run this tool without arguments
after replaying them to regenerate all dependent files.
    members add '{"id":"demo.rule","role":"computation","schema":"rule-artifact.v1","version":"v1"}'
    members remove demo.rule
    bindings add '{"symbol":"demo.value","mode":"required","fact_type":{"id":"demo.fact","version":"v1"}}'
    bindings remove demo.value
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Sequence

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from packages.kernel.json_schema import Validator
from packages.derivation.package_validation import (
    citizen_checksum, load_published_citizen_checksums, package_instance_checksum,
    verify_published_package,
)

CONTENT = Path("packages/content/tax/2025")
PACKAGE = CONTENT / "package.core-calculations.v1.json"
REGISTRY = CONTENT / "published-packages.v1.json"
SAMPLES = Path("packages/sample_data")
RELEASE = (SAMPLES / "student_loan_worksheet_integration/publication_surface/releases"
           / "demo.release.sli-worksheet-integration.2025.v1.json")
LOGS = [
    SAMPLES / "entry_loop_current/workspace/acts.jsonl",
    *(SAMPLES / "sli_correction_t1/workspace" / f"acts{suffix}.jsonl"
      for suffix in ("", ".blocked", ".d1", ".duplicate-labels", ".shared")),
    *(SAMPLES / "stage3" / name / "workspace/acts.jsonl" for name in (
        "wages-interest-student-loan", "sales-mortgage", "exception-itemized", "exception-cosigned-mortgage",
    )),
]
Json = dict[str, Any]


def pretty(body: Json) -> bytes:
    return (json.dumps(body, indent=2, ensure_ascii=False) + "\n").encode()


def identity(body: Json) -> tuple[str, str]:
    return body["id"], body["version"]


def publication(root: Path) -> dict[Path, bytes]:
    """Compute all outputs before writing any of them, including release pins."""
    package = json.loads((root / PACKAGE).read_bytes())
    registry = json.loads((root / REGISTRY).read_bytes())
    release = json.loads((root / RELEASE).read_bytes())
    # Validate the existing registry (including duplicate identities) before replacing it.
    load_published_citizen_checksums(root / REGISTRY)
    citizens = {}
    for path in (root / CONTENT).glob("*.json"):
        if path in (root / PACKAGE, root / REGISTRY):
            continue
        body = json.loads(path.read_bytes())
        key = identity(body)
        if key in citizens:
            raise ValueError(f"duplicate citizen {key}")
        citizens[key] = body

    checksums = {}
    for member in package["members"]:
        key = identity(member)
        if key in checksums:
            raise ValueError(f"duplicate member {key}")
        if key not in citizens:
            raise ValueError(f"missing citizen {key}")
        checksums[key] = citizen_checksum(citizens[key])
    registry["citizens"] = [
        {"checksum": checksum, "id": key[0], "version": key[1]}
        for key, checksum in sorted(checksums.items())
    ]
    package["package_checksum"] = package_instance_checksum(package)
    [entry] = registry["packages"]
    if identity(entry) != identity(package):
        raise ValueError("registry does not name the core package")
    entry["checksum"] = package["package_checksum"]
    verify_published_package(package, {identity(entry): entry["checksum"]})
    outputs = {PACKAGE: pretty(package), REGISTRY: pretty(registry)}
    release["package_registry_sha256"] = hashlib.sha256(outputs[REGISTRY]).hexdigest()
    outputs[RELEASE] = pretty(release)
    release_checksum = hashlib.sha256(outputs[RELEASE]).hexdigest()
    for log in LOGS:
        lines = []
        for line in (root / log).read_bytes().splitlines():
            act = json.loads(line)
            payload = act["payload"]
            if act["kind"] == "bundle-adoption":
                payload["bundle"] = citizens[identity(payload["bundle"])]
            elif act["kind"] == "package-adoption":
                if identity(payload["package"]) != identity(package) or identity(payload["release"]) != identity(release):
                    raise ValueError(f"unexpected adoption in {log}")
                payload["package"]["checksum"] = package["package_checksum"]
                payload["release"]["checksum"] = release_checksum
            lines.append(json.dumps(act, sort_keys=True, separators=(",", ":")) + "\n")
        outputs[log] = "".join(lines).encode()
    return outputs


def edit(path: Path, group: str, action: str, value: str) -> None:
    package = json.loads(path.read_bytes())
    field, key = ("members", "id") if group == "members" else ("input_bindings", "symbol")
    entries = package[field]
    if action == "add":
        item = json.loads(value, object_pairs_hook=lambda pairs: dict(sorted(pairs)))
        schema = json.loads((REPO / "packages/schemas/derivation/artifact-package.v1.schema.json").read_bytes())
        validator = Validator({"$defs": schema["$defs"], **schema["properties"][field]["items"]})
        for error in validator.errors(item):
            location = ".".join(map(str, (field, *error.path)))
            raise ValueError(f"invalid {location}: {error.message}")
        if any(row[key] == item[key] for row in entries):
            raise ValueError(f"duplicate {key}: {item[key]}")
        entries.append(item)
    else:
        matches = [row for row in entries if row[key] == value]
        if len(matches) != 1:
            raise ValueError(f"expected one {key}: {value}")
        entries.remove(matches[0])
    path.write_bytes(pretty(package))


def main(argv: Sequence[str] | None = None, *, root: Path = REPO) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    commands = parser.add_subparsers(dest="group")
    for group in ("members", "bindings"):
        command = commands.add_parser(group)
        command.add_argument("action", choices=("add", "remove"))
        command.add_argument("value", help="JSON object to add, or member id / binding symbol to remove")
    args = parser.parse_args(argv)
    if args.group:
        if args.check:
            parser.error("--check cannot edit composition")
        edit(root / PACKAGE, args.group, args.action, args.value)
        return 0
    drift = False
    for path, expected in publication(root).items():
        if (root / path).read_bytes() != expected:
            drift = True
            print(path)
            if not args.check:
                (root / path).write_bytes(expected)
    return int(args.check and drift)


if __name__ == "__main__":
    sys.exit(main())
