"""Publication and dependency contracts for Schedule 8812 lines 2a–2d."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from packages.derivation.package_validation import citizen_checksum, package_instance_checksum
from packages.tax.loader import (
    covered_flag_refusal_map,
    domain_package_companion_declarations,
    retired_sale_companions,
)
from tools.recorded_replay import CONTENT, resolve_core
from tools.required_versus_read import index_content, latest_core_package, rule_reads, rule_requires

P = "tax.us.2025."
CORE = P + "package.core-calculations"
BEFORE, AFTER = (resolve_core(version) for version in ("v115", "v116"))
COMPONENTS = {P + "rule.ctc-sch8812-line-" + line for line in ("2a", "2b", "2c")}
SUM = P + "rule.ctc-sch8812-line-2d"
TERRITORY = P + "ctc.no-puerto-rico-or-4563-exclusion"
AMOUNTS = P + "ctc.sch8812.no-form-2555-line45-or-line50-amount"
TERRITORY_QUESTION = P + "input-question.ctc-no-puerto-rico-or-4563-exclusion"
AMOUNT_QUESTION = P + "input-question.sch8812-line2b-no-form-2555-amounts"
NEW_MEMBERS = COMPONENTS | {
    AMOUNT_QUESTION,
    P + "answer-explanation.sch8812-line2b-form-2555-amount-present",
    P + "sch8812-line2b-questions.vocabulary",
    P + "rule.ss-benefits-scope.no-form-2555-current-no",
}
REPLACEMENTS = {SUM, TERRITORY_QUESTION}


def _read(path: Path) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(path.read_bytes())
    return body


def test_latest_core_changes_only_the_schedule_8812_members() -> None:
    path, successor = latest_core_package(CONTENT)
    assert Path(path) == AFTER.package_path
    predecessor = _read(BEFORE.package_path)
    old = {member["id"]: member for member in predecessor["members"]}
    new = {member["id"]: member for member in successor["members"]}
    assert new.keys() - old.keys() == NEW_MEMBERS
    assert old.keys() <= new.keys()
    assert {ident for ident, member in old.items() if new[ident] != member} == REPLACEMENTS
    assert all(new[ident] == {**old[ident], "version": "v2"} for ident in REPLACEMENTS)
    assert all(new[ident]["version"] == "v1" for ident in NEW_MEMBERS)

    expected_entries = {entry["id"]: entry["version"] for entry in predecessor["entrypoints"]}
    expected_entries[TERRITORY_QUESTION] = "v2"
    expected_entries.update({ident: "v1" for ident in NEW_MEMBERS if new[ident]["role"] != "fact-type-bundle"})
    assert {entry["id"]: entry["version"] for entry in successor["entrypoints"]} == expected_entries
    assert successor == {
        **predecessor, "version": "v116", "members": successor["members"],
        "entrypoints": successor["entrypoints"], "package_checksum": package_instance_checksum(successor),
    }


def test_registry_appends_each_changed_citizen_and_release_attests_it() -> None:
    previous_path = BEFORE.surface().package_registry_path
    registry_path = AFTER.surface().package_registry_path
    previous, registry, package = map(_read, (previous_path, registry_path, AFTER.package_path))
    index = index_content(CONTENT)
    additions = {
        (member["id"], member["version"]): citizen_checksum(index[member["id"], member["version"]][1])
        for member in package["members"] if member["id"] in NEW_MEMBERS | REPLACEMENTS
    }
    appended = registry["citizens"][len(previous["citizens"]):]
    assert len(appended) == len(additions)
    assert {(row["id"], row["version"]): row["checksum"] for row in appended} == additions
    assert registry == {
        **previous,
        "citizens": [*previous["citizens"], *appended],
        "packages": [*previous["packages"], {"id": CORE, "version": "v116", "checksum": package["package_checksum"]}],
    }
    assert _read(AFTER.release_path) == {
        **_read(BEFORE.release_path), "version": "v114",
        "package_registry_sha256": hashlib.sha256(registry_path.read_bytes()).hexdigest(),
    }


def test_only_component_rules_and_existing_territorial_proof_read_raw_answers() -> None:
    index = index_content(CONTENT)
    readers: dict[str, set[str]] = {AMOUNTS: set(), TERRITORY: set()}
    for member in _read(AFTER.package_path)["members"]:
        rule = index[member["id"], member["version"]][1]
        if not rule["schema"].startswith(("rule-artifact.", "attachment-rule.")):
            continue
        reads = rule_reads(rule) | rule_requires(rule).keys()
        for fact in readers.keys() & reads:
            readers[fact].add(rule["id"])
    assert readers == {
        AMOUNTS: {P + "rule.ctc-sch8812-line-2b"},
        TERRITORY: {
            P + "rule.ctc-sch8812-line-2a", P + "rule.ctc-sch8812-line-2c",
            P + "rule.ctc.no-puerto-rico-or-4563-exclusion-current-yes",
        },
    }
    subtotal = index[SUM, "v2"][1]
    components = [P + "ctc.sch8812.line-" + line for line in ("2a", "2b", "2c")]
    assert subtotal["requires"] == components
    assert subtotal["value"] == {"op": "add", "args": [{"op": "ref", "name": line} for line in components]}


def test_successor_inherits_the_loader_declarations() -> None:
    companions = domain_package_companion_declarations()
    assert companions[CORE, "v116"] == companions[CORE, "v115"]
    assert covered_flag_refusal_map(CORE, "v116") == covered_flag_refusal_map(CORE, "v115")
    assert retired_sale_companions(CORE, "v116") == retired_sale_companions(CORE, "v115") != frozenset()
