"""Fast publication tests for core v115 (broad-answers-prove, contracts C1-C5).

Core v115 adds 17 proof helpers and 14 effective answers and replaces eight
consumers. Schedule 8812 line 22 reads line 15 in its expression only.
Registry v113 is
add-only and release v113 moves only the registry. The loader treats v115
as v114. The saved-input paths are in test_broad_answers_prove_v115_live.py.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.package_validation import citizen_checksum, package_instance_checksum
from packages.tax.loader import (
    SALE_ONLY_CORES,
    covered_flag_refusal_map,
    domain_package_companion_declarations,
    retired_sale_companions,
)
from tests.evidence_loader import load
from tools.recorded_replay import CONTENT, RELEASE_STEM, RELEASES, core_fingerprint, resolve_core
from tools.required_versus_read import latest_core_package, walk_reads

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/phases/engine-breadth/milestones/broad-answers-prove-evidence"
P = "tax.us.2025."
CORE = P + "package.core-calculations"
CONSUMERS = {
    "rule.ss-benefits-worksheet": ("v4", "v5"),
    "rule.sli-worksheet": ("v6", "v7"),
    "rule.schedule3-line1-direct-ftc": ("v5", "v6"),
    "rule.schedule1-line26": ("v1", "v2"),
    "rule.odc-return-gate": ("v1", "v2"),
    "rule.odc-spouse-gate": ("v1", "v2"),
    "rule.ctc-spouse-gate": ("v1", "v2"),
    "rule.ctc-sch8812-line-22": ("v1", "v2"),
}


def _probe() -> Any:
    return load(EVIDENCE / "probe.py", "bap_package_probe")


def _read(path: Path) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(path.read_bytes())
    return body


def _rule(stem: str, version: str) -> dict[str, Any]:
    named = CONTENT / f"{stem}.{version}.json"
    return _read(named if named.exists() else CONTENT / f"{stem}.json")


def _new_rules() -> list[tuple[str, str]]:
    probe = _probe()
    proofs = [("rule." + source.proof.removeprefix(P), "v1") for source in probe.SOURCES.values()]
    effectives = [("rule." + narrow.effective.removeprefix(P), "v1") for narrow in probe.NARROWS.values()]
    return proofs + effectives


def test_applied_set_matches_the_contract_counts() -> None:
    probe = _probe()
    assert (len(probe.SOURCES), len(probe.NARROWS), len(probe.CONSUMERS)) == (17, 14, 8)
    assert {consumer.removeprefix(P) for consumer in probe.CONSUMERS} == set(CONSUMERS)
    # The shared line 12a helper is new; the published v113 credit helper stays as it is.
    assert ("rule.standard-deduction.can-be-claimed-as-dependent-current-no", "v1") in _new_rules()
    assert (CONTENT / "rule.eic.line12a-proves-not-claimable.v1.json").exists()


def test_latest_core_is_v115_and_moves_only_the_applied_set() -> None:
    path, successor = latest_core_package(CONTENT)
    assert Path(path) == resolve_core("v115").package_path
    predecessor = _read(resolve_core("v114").package_path)
    members = {m["id"]: m for m in predecessor["members"]}
    for stem, (old, new) in CONSUMERS.items():
        assert members[P + stem]["version"] == old
        members[P + stem] = {**members[P + stem], "version": new}
    for stem, version in _new_rules():
        assert P + stem not in members
        members[P + stem] = {"id": P + stem, "version": version, "schema": "rule-artifact.v17", "role": "computation"}
    entrypoints = [
        {**entry, "version": CONSUMERS[entry["id"].removeprefix(P)][1]}
        if entry["id"].removeprefix(P) in CONSUMERS else entry
        for entry in predecessor["entrypoints"]
    ]
    assert successor == {
        **predecessor, "version": "v115", "members": successor["members"], "entrypoints": entrypoints,
        "package_checksum": package_instance_checksum(successor),
    }
    assert len(successor["members"]) == len(members)
    assert {m["id"]: m for m in successor["members"]} == members


def test_new_rules_match_the_current_safe_design() -> None:
    probe = _probe()
    scope = _read(CONTENT / "rule.eic.line12a-proves-not-claimable.v1.json")["scope"]
    for source in probe.SOURCES.values():
        expected = {**probe.proof_rule(source, scope, "safe"), "version": "v1"}
        assert _rule("rule." + source.proof.removeprefix(P), "v1") == expected, source.key
    for narrow in probe.NARROWS.values():
        expected = {**probe.effective_rule(narrow, scope, "safe"), "version": "v1"}
        assert _rule("rule." + narrow.effective.removeprefix(P), "v1") == expected, narrow.key


def test_effective_answers_prefer_the_explicit_answer_and_read_only_current_sources() -> None:
    """C2 and C3 by construction: the explicit path activates on the narrow fact
    alone; the default reads only the proofs; each proof activates on a current
    source assertion and yields 1 only for the proving value."""
    probe = _probe()
    for narrow in probe.NARROWS.values():
        rule = _rule("rule." + narrow.effective.removeprefix(P), "v1")
        selection = rule["selection"]
        (answered,) = selection["paths"]
        assert answered["activity"] == {"kind": "source_nonempty",
                                        "member_fact_types": [{"id": narrow.fact, "version": "v1"}]}
        assert answered["requires"] == [narrow.fact] and [pin["id"] for pin in answered["pins"]] == [narrow.fact]
        proofs = [probe.SOURCES[key].proof for key in narrow.sources]
        default = selection["default"]
        assert default["requires"] == proofs and [pin["id"] for pin in default["pins"]] == proofs
        assert default["value"]["else"] == {"op": "block", "code": "DEPENDENCY_ABSENT", "missing": [narrow.fact]}
        assert default["value"]["then"] == probe.category(narrow.fact, "yes")
    for source in probe.SOURCES.values():
        rule = _rule("rule." + source.proof.removeprefix(P), "v1")
        (recorded,) = rule["selection"]["paths"]
        assert recorded["activity"]["member_fact_types"] == [{"id": source.fact, "version": "v1"}]
        assert recorded["value"] == probe.choose(probe.same(source.fact, source.proves), 1, 0)
        assert rule["selection"]["default"]["value"] == 0 and rule["selection"]["default"]["pins"] == []


def test_consumers_only_read_the_effective_answers() -> None:
    probe = _probe()
    for stem, (old, new) in CONSUMERS.items():
        predecessor, successor = _rule(stem, old), _rule(stem, new)
        expected = predecessor
        for narrow in (n for n in probe.NARROWS.values() if P + stem in n.consumers):
            counts: Counter[str] = Counter()
            expected = probe.redirect(expected, narrow.fact, narrow.effective, counts)
            assert counts["ref"] > 0, (stem, narrow.key)
        notes = successor.pop("notes")
        assert notes.startswith(predecessor.get("notes", "").rstrip())
        assert f"{new} (broad-answers-prove)" in notes
        expected.pop("notes", None)
        assert successor == {**expected, "version": new}, stem


def _declarations(node: Any, reads: set[str]) -> None:
    """Include declared dependencies and question routes alongside expression reads."""
    if isinstance(node, list):
        for child in node:
            _declarations(child, reads)
    elif isinstance(node, dict):
        for key, value in node.items():
            if key in {"requires", "missing"} and isinstance(value, list):
                reads.update(item for item in value if isinstance(item, str))
            elif key == "pins" and isinstance(value, list):
                reads.update(item["id"] for item in value if isinstance(item, dict) and "id" in item)
            else:
                _declarations(value, reads)


def _direct_readers(
    citizens: list[dict[str, Any]], narrower_facts: set[str],
) -> dict[str, list[str]]:
    readers = {}
    for citizen in citizens:
        reads: set[str] = set()
        walk_reads(citizen, reads)
        _declarations(citizen, reads)
        if hits := reads & narrower_facts:
            readers[citizen["id"]] = sorted(hits)
    return readers


def test_direct_reader_census_catches_expression_only_collect() -> None:
    probe = _probe()
    fact = probe.NARROWS["sch1-line15"].fact
    reader = {"id": "demo.bap.expression-reader",
              "value": {"op": "collect_categorical_all_equal", "name": fact,
                        "value": probe.category(fact, "yes")}}
    assert _direct_readers([reader], {fact}) == {reader["id"]: [fact]}


def test_only_effective_answers_and_proofs_read_a_narrower_fact() -> None:
    """No other adopted v115 citizen reads a narrower fact directly."""
    probe = _probe()
    narrow = {n.fact for n in probe.NARROWS.values()}
    allowed = {P + stem for stem, _version in _new_rules()}
    index: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        body = json.loads(path.read_bytes())
        if isinstance(body, dict) and isinstance(body.get("id"), str) and isinstance(body.get("version"), str):
            index.setdefault((body["id"], body["version"]), body)

    def readers(version: str) -> dict[str, list[str]]:
        package = _read(resolve_core(version).package_path)
        return _direct_readers([index[(m["id"], m["version"])] for m in package["members"]], narrow)

    assert set(readers("v114")) == set(probe.CONSUMERS)
    successor = readers("v115")
    assert successor and set(successor) <= allowed, sorted(set(successor) - allowed)


def test_registry_extends_predecessor_and_release_attests_it() -> None:
    before = _read(CONTENT / "published-packages.v112.json")
    registry = CONTENT / "published-packages.v113.json"
    package = _read(resolve_core("v115").package_path)
    added = []
    for stem, version in _new_rules():
        added.append({"id": P + stem, "version": version, "checksum": citizen_checksum(_rule(stem, version))})
    for stem, (_old, new) in CONSUMERS.items():
        added.append({"id": P + stem, "version": new, "checksum": citizen_checksum(_rule(stem, new))})
    after = _read(registry)
    assert after["citizens"][:len(before["citizens"])] == before["citizens"]
    assert sorted(after["citizens"][len(before["citizens"]):], key=json.dumps) == sorted(added, key=json.dumps)
    assert after == {
        **before,
        "citizens": after["citizens"],
        "packages": [*before["packages"], {"id": CORE, "version": "v115", "checksum": package["package_checksum"]}],
    }
    assert _read(RELEASES / f"{RELEASE_STEM}.v113.json") == {
        **_read(RELEASES / f"{RELEASE_STEM}.v112.json"),
        "version": "v113",
        "package_registry_sha256": hashlib.sha256(registry.read_bytes()).hexdigest(),
    }


def test_core_inherits_every_loader_declaration() -> None:
    declarations = domain_package_companion_declarations()
    assert declarations[(CORE, "v115")] == declarations[(CORE, "v114")]
    assert covered_flag_refusal_map(CORE, "v115") == covered_flag_refusal_map(CORE, "v114")
    assert retired_sale_companions(CORE, "v115") == retired_sale_companions(CORE, "v114") != frozenset()
    assert (CORE, "v115") in SALE_ONLY_CORES


def test_older_cores_stay_selectable_by_pin() -> None:
    for version, registry in (("v114", "v112"), ("v113", "v111")):
        core = resolve_core(version)
        assert (core.version, core.registry, core.release_version) == (version, registry, registry)
        assert core.package_path.exists() and core.release_path.exists()


# Builds the Part II-B templates (about 2.5 s locally); live so a slower
# CI runner cannot trip the fast-lane budget.
@pytest.mark.live
def test_published_replay_pins_match_the_current_census() -> None:
    """The current census adds Part II-B cases and withdraws the A15 histories."""
    p0 = _read(EVIDENCE / "replay-pins.json")
    track1 = _read(EVIDENCE / "track1-replay-pins.json")
    assert track1["cores"] == [core_fingerprint("v114"), core_fingerprint("v115")]
    assert p0["cores"][0] == track1["cores"][0]
    added, withdrawn = len(_probe().part_ii_b_cases()), 9
    assert added == 5 and track1["lists"] == p0["lists"] + added - withdrawn
    assert track1["outcomes"] == {**p0["outcomes"], "success": p0["outcomes"]["success"] + added - withdrawn}
    assert track1["errors"] == p0["errors"]

    def page_changes(pins: dict[str, Any]) -> dict[str, Any]:
        # Decode the question labels: the grouped sentence's label depended
        # on which narrower facts the package adopted.
        return {
            key: {
                field: [[disposition, value, [pins["question_labels"][label] for label in labels]]
                        for disposition, value, labels in sides]
                for field, sides in changes.items()
            }
            for key, changes in pins["page_changes"].items()
        }

    before, after = page_changes(p0), page_changes(track1)
    assert all(key.startswith("synthetic/") for key in after)
    removed = {key for key in before if key.startswith("synthetic/bap/ctc-exclusion/")}
    assert len(removed) == 2
    moved = "synthetic/bap/part-ii-b/proved"
    assert after.keys() == (before.keys() - removed) | {moved}
    changed = {key for key in before.keys() & after.keys() if after[key] != before[key]}
    assert changed == {
        f"synthetic/bap/{narrow}/ss-puerto-rico/{history}"
        for narrow in ("ss-4563", "sli-4563", "sli-puerto-rico")
        for history in ("proved", "corrected-proves")
    }
    for key in changed:
        assert after[key].keys() <= before[key].keys()
        still_blocked = []
        for field, (baseline, previously_proved) in before[key].items():
            old, new = after[key].get(field, (baseline, baseline))
            assert old == baseline
            if new != previously_proved:
                assert previously_proved[0] in {"computed_zero", "published_value"} and new[0] == "blocked"
                still_blocked.append(field)
        assert len(still_blocked) == 11, key
    assert {"line-28", "line-37"} <= after[moved].keys()
