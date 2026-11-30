"""Build the P0 candidates in a directory outside the repository."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import shutil

from tools import recorded_replay as rr
from tools.package_successor import generate_to_directory

P = "tax.us.2025."
BASE = "v112"
EIC = P + "eic.not-claimable-as-dependent"
LINE12A = P + "standard-deduction.can-be-claimed-as-dependent"
PROOF = P + "eic.line12a-proves-not-claimable"
EFFECTIVE = P + "eic.not-claimable-as-dependent-effective"
CONSUMER = P + "rule.eic-answer.not-claimable-as-dependent"
CONSUMER_OUTPUT = P + "eic.answer.not-claimable-as-dependent"
INERT = P + "odc.child.inert-path-unwritten"
DESIGNS = ("safe", "answer-blind", "two-way")


def ref(name):
    return {"op": "ref", "name": name}


def compare(op, left, right):
    return {"op": op, "cmp": "eq", "left": left, "right": right}


def category(fact, value):
    return {"op": "category_literal", "fact_type": {"id": fact, "version": "v1"}, "value": value}


def choose(when, then, otherwise):
    return {"op": "choose", "when": when, "then": then, "else": otherwise}


def branch(name, requires, value):
    return {
        "id": name, "reads_subject_results": [], "requires": requires,
        "pins": [{"id": item, "version": "v1", "role": "input", "origin": "assertion"} for item in requires],
        "when": True, "value": value,
    }


def selection(predecessor, symbol, schema, path, default):
    rule_id = P + "rule." + symbol.removeprefix(P)
    return {
        "schema": schema, "id": rule_id, "version": "v1", "scope": predecessor["scope"],
        "role": "computation", "requires": [], "pins": [], "when": True, "citations": [],
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []},
        "publishes": symbol,
        "selection": {
            "mode": "exclusive_presence", "conflict": "refuse", "paths": [path], "default": default,
            "refusal": {"code": "DEPENDENCY_INVALID", "missing": [rule_id + ".conflict"], "pins": []},
        },
    }


def source_path(name, fact, value, activity=None):
    return {
        **branch(name, [fact], value),
        "activity": {
            "kind": "source_nonempty",
            "member_fact_types": [{"id": activity or fact, "version": "v1"}],
        },
    }


def rules(consumer, design):
    # 1 proves eligibility on this test; 0 proves nothing. -1 is the two-way control.
    proof = selection(
        consumer, PROOF, "rule-artifact.v16",
        source_path("line12a", LINE12A, choose(
            compare("categorical_compare", ref(LINE12A), category(LINE12A, "no")),
            1, -1 if design == "two-way" else 0,
        )),
        branch("neither", [], 0),
    )
    proof["notes"] = "Line 12a no establishes that nobody can claim the filer. Zero leaves EIC claimability unresolved."
    ask = {"op": "block", "code": "DEPENDENCY_ABSENT", "missing": [EIC]}
    unresolved = choose(compare("compare", ref(PROOF), -1), category(EIC, "no"), ask) if design == "two-way" else ask
    effective = selection(
        consumer, EFFECTIVE, "rule-artifact.v17",
        source_path("answered", EIC, choose(
            compare("categorical_compare", ref(EIC), category(EIC, "yes")),
            category(EIC, "yes"), category(EIC, "no"),
        ), INERT if design == "answer-blind" else None),
        branch("neither", [PROOF], choose(compare("compare", ref(PROOF), 1), category(EIC, "yes"), unresolved)),
    )
    effective["notes"] = "Use the current EIC answer first. Otherwise use a conclusive line 12a answer or ask the EIC question."

    # Retain the existing lazy guard and numeric result. Change only the two
    # refs in the branch that previously read the explicit assertion.
    terms = consumer["value"]["else"]["when"]["args"]
    reads = (terms[0]["members"][0], terms[1]["left"])
    assert reads == (ref(EIC), ref(EIC))
    for read in reads:
        read["name"] = EFFECTIVE
    consumer["blocked"]["missing"].remove(EIC)
    consumer["blocked"]["missing"].append(EFFECTIVE)
    return proof, effective, consumer


def high_version(directory, stem):
    return max(int(path.stem.removeprefix(stem + ".v")) for path in directory.glob(stem + ".v*.json"))


def build(scratch, design):
    base = rr.resolve_core(BASE)
    content, releases = scratch / "content", scratch / "releases"
    shutil.copytree(base.content, content)
    shutil.copytree(base.releases, releases)
    package_version = f"v{high_version(content, 'package.core-calculations') + 1}"
    registry_version = f"v{high_version(content, 'published-packages') + 1}"
    release_version = f"v{high_version(releases, rr.RELEASE_STEM) + 1}"
    package = json.loads(base.package_path.read_bytes())
    old, = (member for member in package["members"] if member["id"] == CONSUMER)
    consumer_stem = CONSUMER.removeprefix(P)
    consumer = json.loads((content / f"{consumer_stem}.{old['version']}.json").read_bytes())
    consumer["version"] = f"v{high_version(content, consumer_stem) + 1}"
    members = []
    for rule in rules(consumer, design):
        path = content / f"{rule['id'].removeprefix(P)}.{rule['version']}.json"
        with path.open("x") as stream:
            json.dump(rule, stream, indent=2)
            stream.write("\n")
        new = {key: rule[key] for key in ("id", "role", "schema", "version")}
        members.append({"op": "replace", "old": old, "new": new} if rule is consumer else {"op": "add", "new": new})
    entry = {key: old[key] for key in ("id", "version")}
    entrypoints = []
    if entry in package["entrypoints"]:
        entrypoints.append({"op": "replace", "old": entry, "new": {**entry, "version": consumer["version"]}})
    changes = scratch / "changes.json"
    changes.write_text(json.dumps({
        "package_version": package_version, "release_version": release_version,
        "members": members, "entrypoints": entrypoints,
    }))
    out = scratch / "validated"
    report = generate_to_directory(
        base.package_path, base.content / f"published-packages.{base.registry}.json",
        base.release_path, content, changes, out,
    )
    assert not report.get("inherited_inconsistencies"), report["inherited_inconsistencies"]
    for name, target in (
        ("package.json", content / f"package.core-calculations.{package_version}.json"),
        ("registry.json", content / f"published-packages.{registry_version}.json"),
        ("release.json", releases / f"{rr.RELEASE_STEM}.{release_version}.json"),
    ):
        assert not target.exists()
        shutil.copy(out / name, target)
    pin = {
        "version": package_version, "registry": registry_version, "release_version": release_version,
        "content": str(content), "releases": str(releases), "loader_from": BASE,
    }
    (scratch / "core.json").write_text(json.dumps(pin))
    print(design, package_version, registry_version, release_version, consumer["version"])


@contextmanager
def scratch_loader(core):
    """Give the scratch run v112's exact retired-companion set in memory."""
    from packages.derivation import live
    original = live.retired_sale_companions

    def retired(package_id, version):
        if package_id == P + "package.core-calculations" and version == core.version:
            version = core.loader_from
        return original(package_id, version)

    live.retired_sale_companions = retired
    try:
        yield
    finally:
        live.retired_sale_companions = original


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("design", choices=DESIGNS)
    args = parser.parse_args()
    directory = args.directory.resolve()
    directory.mkdir(parents=True)
    build(directory, args.design)
