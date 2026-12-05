"""Package admission and reachability for ADR 0093 citation names."""

from pathlib import Path
from typing import Any
import json

import pytest

from packages.derivation.authorization_closure import (
    build_pinned_dependency_edges,
    package_boundary_digest,
    rule_scoped_closure,
)
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import package_instance_checksum, validate_package
from tools.package_successor import load_corpus

CONTENT = Path(__file__).resolve().parents[1] / "packages/content/tax/2025"
SCHEMA = "citation-name.v1"
ROLE = "citation-name"


@pytest.mark.parametrize(("package_version", "sibling", "root_sibling", "reverse"), [
    ("v1", None, False, False),
    ("v2", "demo.bundle.other", False, False),
    ("v2", "demo.bundle.pinned", False, False),
    ("v2", "demo.bundle.pinned", True, False),
    ("v2", "demo.bundle.pinned", True, True),
])
def test_citation_name_reaches_only_the_bundle_with_its_fact_pin(
    package_version: str, sibling: str | None, root_sibling: bool, reverse: bool,
) -> None:
    fact_id = "demo.fact.citation-subject"
    name_id = "demo.citation-name.subject"
    name = {
        "id": name_id, "version": "v1", "schema": SCHEMA,
        "fact_type": {"id": fact_id, "version": "v2"},
        "name": "Demo answer",
    }
    pinned_bundle = "demo.bundle.pinned"
    members: list[dict[str, Any]] = [name]
    bundles = [(pinned_bundle, "v2", "v2")]
    if sibling is not None:
        bundles.append((sibling, "v1", "v1"))
    if reverse:
        bundles.reverse()
    for bundle_id, bundle_version, fact_version in bundles:
        members.append({
            "id": bundle_id, "version": bundle_version, "schema": "bundle.v2", "label": "Demo bundle",
            "fact_types": [{
                "id": fact_id, "version": fact_version, "schema": "fact-type.v2",
                "title": "Demo fact", "nature": "determinable", "identity_keys": [],
                "value_schema": {"type": "boolean"}, "supersession": {"policy": "free"},
            }],
        })
    package: dict[str, Any] = {
        "id": "demo.package.citation-subject", "version": package_version,
        "schema": "artifact-package.v48",
        "scope": {"family": "individual-income-tax", "jurisdiction": "US-federal", "tax_year": 2025},
        "admitted_schemas": [SCHEMA, "bundle.v2"],
        "members": [
            {**{key: body[key] for key in ("id", "version", "schema")},
             "role": ROLE if body is name else "fact-type-bundle"}
            for body in members
        ],
        "entrypoints": [{"id": name_id, "version": "v1"}],
        "input_bindings": [], "composition_obligations": [],
    }
    if root_sibling:
        package["entrypoints"].append({"id": sibling, "version": "v1"})
    package["package_checksum"] = package_instance_checksum(package)
    corpus = {(body["id"], body["version"]): body for body in members}
    result = validate_package(package, corpus, DerivationSchemas())
    expected = {(sibling, "v1", "MEMBER_UNREACHABLE")} if sibling and not root_sibling else set()
    assert {(issue.member_id, issue.version, issue.code) for issue in result.issues} == expected, result.issues

    name_pin = (name_id, "v1")
    declaring_pin = (pinned_bundle, "v2")
    edges = build_pinned_dependency_edges(corpus, package=package)
    assert edges[name_pin] == {declaring_pin}
    assert rule_scoped_closure({name_id}, corpus, package=package) == {name_pin, declaring_pin}
    assert package_boundary_digest({name_id}, corpus, package=package) == package_boundary_digest(
        {name_id}, {pin: corpus[pin] for pin in (name_pin, declaring_pin)}, package=package,
    )


def test_core_keeps_v123_members_and_adds_citation_names() -> None:
    before, after = (
        json.loads((CONTENT / f"package.core-calculations.{v}.json").read_bytes())
        for v in ("v123", "v124")
    )
    names = [m for m in after["members"] if m["role"] == ROLE]
    assert len(names) == 90
    assert after["schema"] == "artifact-package.v48"
    assert after["members"] == before["members"] + names
    assert after["entrypoints"] == before["entrypoints"] + [
        {"id": m["id"], "version": m["version"]} for m in names
    ]
    assert after["admitted_schemas"] == before["admitted_schemas"] + [SCHEMA]
    assert after["package_checksum"] == package_instance_checksum(after)


# Resolves and validates the full published core and corpus.
@pytest.mark.live
def test_citation_name_validation_and_bundle_edge() -> None:
    corpus, _ = load_corpus(CONTENT)
    package = json.loads((CONTENT / "package.core-calculations.v124.json").read_bytes())
    attachment = corpus["tax.us.2025.rule.attachment.f8949", "v8"]
    shared = [
        row_set["rows"]["subject"]
        for part in attachment["itemizations"] if part["part_id"].endswith("-proceeds")
        for row_set in part["row_sets"] if row_set["rows"]["op"] == "collect_subject_results"
    ]
    assert len(shared) == 8
    members = {(m["id"], m["version"]): corpus[m["id"], m["version"]] for m in package["members"]}
    edges = build_pinned_dependency_edges(members, package=package)
    names = [body for body in members.values() if body["schema"] == SCHEMA]
    assert not {body["fact_type"]["id"] for body in names} & {pin["id"] for pin in shared}
    for citizen in names:
        fact_type = citizen["fact_type"]
        bundle, = (
            pin for pin, body in members.items() for ft in body.get("fact_types", [])
            if (ft["id"], ft["version"]) == (fact_type["id"], fact_type["version"])
        )
        assert bundle in edges[citizen["id"], citizen["version"]]

    def add(slug: str, fact_type: dict[str, Any], role: str = ROLE) -> str:
        ident = f"demo.citation-name.{slug}"
        pin = {"id": ident, "version": "v1"}
        corpus[ident, "v1"] = {
            **pin, "schema": SCHEMA, "fact_type": fact_type, "name": "Demo citation name",
        }
        package["members"].append({**pin, "schema": SCHEMA, "role": role})
        package["entrypoints"].append(pin)
        return ident

    later = {**shared[0], "version": "v2"}
    assert (later["id"], later["version"]) not in {(pin["id"], pin["version"]) for pin in shared}
    shared_ids = [add(f"shared-{i}", pin) for i, pin in enumerate(shared)]
    later_id = add("shared-later-version", later)
    expected = {
        add("unadmitted", {"id": names[0]["fact_type"]["id"], "version": "v999"}):
            "CITATION_NAME_FACT_TYPE_NOT_ADMITTED",
        add("duplicate", names[0]["fact_type"]): "CITATION_NAME_DUPLICATE",
        add("wrong-role", {"id": "demo.fact.unadmitted", "version": "v1"}, "input-question"):
            "ROLE_MISMATCH",
        **{ident: "CITATION_NAME_SHARED_LABEL" for ident in shared_ids},
    }
    package["package_checksum"] = package_instance_checksum(package)
    result = validate_package(package, corpus, DerivationSchemas())
    assert not result.ok
    for ident, code in expected.items():
        assert code in {issue.code for issue in result.issues if issue.member_id == ident}
    later_codes = {issue.code for issue in result.issues if issue.member_id == later_id}
    assert "CITATION_NAME_SHARED_LABEL" not in later_codes
    assert "CITATION_NAME_SHARED_LABEL" in {
        issue.code for issue in result.issues if issue.member_id == shared_ids[0]
    }

    older_schema = {**package, "schema": "artifact-package.v47"}
    older_schema["package_checksum"] = package_instance_checksum(older_schema)
    older_result = validate_package(older_schema, corpus, DerivationSchemas())
    assert {issue.code for issue in older_result.issues} == {"PACKAGE_SCHEMA_INVALID"}
