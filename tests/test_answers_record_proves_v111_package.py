"""Fast publication tests for core v111 (answers-record-proves).

Core v111 adds two presence helpers (rule-artifact.v16), three
effective-answer rules (rule-artifact.v17) and six consumer successors that
read the effective answer where their predecessor read the answer. Form
1098's effective answer reads the closed family (Decision 9), so no Form 1098
presence helper exists. Nothing else in the package moves; registry v109 is
add-only and release v109 moves only the registry. The loader treats v111 as
v110. The live paths are in test_answers_record_proves_v111_live.py.
"""

from __future__ import annotations

import hashlib
import json
import re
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
from tools.required_versus_read import latest_core_package

REPO = Path(__file__).resolve().parents[1]
CONTENT = REPO / "packages/content/tax/2025"
RELEASES = REPO / "packages/sample_data/student_loan_worksheet_integration/publication_surface/releases"
STEM = "demo.release.sli-worksheet-integration.2025"
P = "tax.us.2025."
CORE = P + "package.core-calculations"

ANSWERS = {
    P + "line2a-scope.no-f1099int-tax-exempt": P + "line2a-scope.f1099int-tax-exempt-effective",
    P + "ctc.no-other-dependent": P + "ctc.other-dependent-effective",
    P + "f1098-scope.no-mortgage-statement": P + "f1098-scope.mortgage-statement-effective",
}
HELPERS = {  # rule id -> file
    P + "rule.f1099int.b8-recorded-amount": "rule.f1099int.b8-recorded-amount.json",
    P + "rule.odc.other-dependent-marked-rows": "rule.odc.other-dependent-marked-rows.json",
}
EFFECTIVE = {
    P + "rule.line2a-scope.f1099int-tax-exempt-effective": "rule.line2a-scope.f1099int-tax-exempt-effective.json",
    P + "rule.ctc.other-dependent-effective": "rule.ctc.other-dependent-effective.json",
    P + "rule.f1098-scope.mortgage-statement-effective": "rule.f1098-scope.mortgage-statement-effective.json",
}
# consumer -> (predecessor on v110, successor, file the successor expression is copied from, answer)
CONSUMERS = {
    P + "rule.form1040-line2a": ("v4", "v5", "rule.form1040-line2a.v4.json", P + "line2a-scope.no-f1099int-tax-exempt"),
    P + "rule.form1040-line12e": ("v4", "v5", "rule.form1040-line12e.v3.json", P + "f1098-scope.no-mortgage-statement"),
    P + "rule.ctc-sch8812-line-6": ("v2", "v3", "rule.ctc-sch8812-line-6.v2.json", P + "ctc.no-other-dependent"),
    P + "rule.odc-dependent-present": ("v1", "v2", "rule.odc-dependent-present.json", P + "ctc.no-other-dependent"),
    P + "rule.odc-child-marked-conflict": ("v1", "v2", "rule.odc-child-marked-conflict.json", P + "ctc.no-other-dependent"),
    P + "rule.odc-relative-marked-conflict": ("v1", "v2", "rule.odc-relative-marked-conflict.json",
                                              P + "ctc.no-other-dependent"),
}


def test_latest_core_is_v113() -> None:
    path, package = latest_core_package(CONTENT)
    assert Path(path).name == "package.core-calculations.v113.json"
    assert (package["id"], package["version"]) == (CORE, "v113")


def _read(path: Path) -> dict[str, Any]:
    body = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(body, dict)
    return body


def _successor_file(rule_id: str, version: str) -> Path:
    return CONTENT / f"{rule_id.removeprefix(P)}.{version}.json"


def _members(package: dict[str, Any]) -> dict[str, tuple[str, str]]:
    return {m["id"]: (m["version"], m["schema"]) for m in package["members"]}


def _strip(node: Any, names: dict[str, str]) -> Any:
    """``node`` with every effective answer read back as the answer it replaces."""
    if isinstance(node, list):
        return [_strip(item, names) for item in node]
    if isinstance(node, dict):
        return {key: _strip(value, names) for key, value in node.items()}
    return names.get(node, node) if isinstance(node, str) else node


def test_core_v111_moves_only_the_new_and_successor_rules() -> None:
    v110 = _read(CONTENT / "package.core-calculations.v110.json")
    v111 = _read(CONTENT / "package.core-calculations.v111.json")
    assert (v111["id"], v111["version"], v111["schema"]) == (CORE, "v111", v110["schema"])
    assert v111["package_checksum"] == package_instance_checksum(v111)
    assert {k for k in v111 if v111[k] != v110[k]} <= {"version", "members", "entrypoints", "package_checksum"}
    old, new = _members(v110), _members(v111)
    added = {i: new[i] for i in new.keys() - old.keys()}
    assert added == {
        **{i: ("v1", "rule-artifact.v16") for i in HELPERS},
        **{i: ("v1", "rule-artifact.v17") for i in EFFECTIVE},
    }
    assert P + "rule.f1098.statement-recorded-rows" not in new  # Decision 9
    assert old.keys() - new.keys() == set()
    moved = {i for i in old if old[i] != new[i]}
    assert moved == set(CONSUMERS)
    for rule_id, (before, after, _source, _answer) in CONSUMERS.items():
        assert old[rule_id][0] == before and new[rule_id] == (after, old[rule_id][1]), rule_id


@pytest.mark.parametrize("rule_id", sorted(CONSUMERS))
def test_each_consumer_is_its_source_expression_reading_the_effective_answer(rule_id: str) -> None:
    _before, after, source, answer = CONSUMERS[rule_id]
    successor = _read(_successor_file(rule_id, after))
    original = _read(CONTENT / source)
    text = json.dumps(successor, sort_keys=True)
    assert f'"name": "{answer}"' not in text and answer not in successor["requires"]
    assert f'"name": "{ANSWERS[answer]}"' in text
    names = {ANSWERS[answer]: answer}
    differs = {k for k in successor if _strip(successor[k], names) != original[k]}
    assert differs == {"version", "notes"}, (rule_id, differs)
    assert successor["notes"].startswith(original["notes"])


def test_line12e_v5_restores_the_v3_contradiction_check() -> None:
    def guards(node: Any) -> list[str]:
        """The ``when`` of every choose whose ``then`` is the contradiction block."""
        found: list[str] = []
        if isinstance(node, list):
            for item in node:
                found += guards(item)
        elif isinstance(node, dict):
            if node.get("op") == "choose" and node.get("then", {}).get("code") == "F1098_SCOPE_CONTRADICTION":
                found.append(json.dumps(node["when"]))
            for value in node.values():
                found += guards(value)
        return found

    (when,) = guards(_read(_successor_file(P + "rule.form1040-line12e", "v5")))
    assert '"name": "tax.us.2025.f1098-scope.mortgage-statement-effective"' in when
    assert '"op": "count"' in when  # the answer beside a recorded statement


@pytest.mark.parametrize("answer", sorted(ANSWERS))
def test_effective_answer_copies_a_current_answer_and_otherwise_proves_or_asks(answer: str) -> None:
    rule_id = P + "rule." + ANSWERS[answer].removeprefix(P)
    rule = _read(CONTENT / EFFECTIVE[rule_id])
    assert rule["publishes"] == ANSWERS[answer] and rule["schema"] == "rule-artifact.v17"
    selection = rule["selection"]
    (path,) = selection["paths"]
    assert path["activity"] == {"kind": "source_nonempty", "member_fact_types": [{"id": answer, "version": "v1"}]}
    assert path["requires"] == [answer]
    default = json.dumps(selection["default"])
    # The default never reads the answer; it names it as what is still asked (and types a category literal).
    assert f'"name": "{answer}"' not in default
    assert '"missing": ["' + answer + '"]' in default
    if answer.endswith("no-mortgage-statement"):
        assert '"source_set": "tax.us.2025.f1098"' in default and "recorded-rows" not in default
    else:
        assert "recorded-amount" in default or "marked-rows" in default


@pytest.mark.parametrize("rule_id", sorted(HELPERS))
def test_presence_helpers_need_no_closure_and_default_to_zero(rule_id: str) -> None:
    rule = _read(CONTENT / HELPERS[rule_id])
    assert rule["schema"] == "rule-artifact.v16"
    (path,) = rule["selection"]["paths"]
    assert path["activity"]["kind"] == "source_nonempty" and path["requires"] == []
    assert rule["selection"]["default"]["value"] == 0


def test_registry_v109_is_add_only_and_release_v109_moves_only_the_registry() -> None:
    reg108 = _read(CONTENT / "published-packages.v108.json")
    reg109 = _read(CONTENT / "published-packages.v109.json")
    assert {k for k in reg109 if reg109[k] != reg108[k]} == {"citizens", "packages"}
    assert reg109["citizens"][: len(reg108["citizens"])] == reg108["citizens"]
    assert reg109["packages"][: len(reg108["packages"])] == reg108["packages"]
    added = reg109["citizens"][len(reg108["citizens"]):]
    files = {**HELPERS, **EFFECTIVE}
    for rule_id, (_before, after, _source, _answer) in CONSUMERS.items():
        files[rule_id] = _successor_file(rule_id, after).name
    assert sorted(e["id"] for e in added) == sorted(files)
    for entry in added:
        assert entry["checksum"] == citizen_checksum(_read(CONTENT / files[entry["id"]])), entry["id"]
    v111 = _read(CONTENT / "package.core-calculations.v111.json")
    assert reg109["packages"][len(reg108["packages"]):] == [
        {"id": CORE, "version": "v111", "checksum": v111["package_checksum"]}]
    rel108 = _read(RELEASES / f"{STEM}.v108.json")
    rel109 = _read(RELEASES / f"{STEM}.v109.json")
    digest = hashlib.sha256((CONTENT / "published-packages.v109.json").read_bytes()).hexdigest()
    assert rel109 == {**rel108, "version": "v109", "package_registry_sha256": digest}


@pytest.mark.parametrize("version", ["v111", "v112"])
def test_successor_loader_entries_carry_v110(version: str) -> None:
    declarations = domain_package_companion_declarations()
    assert declarations[(CORE, version)] == declarations[(CORE, "v110")]
    assert covered_flag_refusal_map(CORE, version) == covered_flag_refusal_map(CORE, "v110")
    assert retired_sale_companions(CORE, version) == retired_sale_companions(CORE, "v110") != frozenset()
    assert (CORE, version) in SALE_ONLY_CORES and (CORE, "v109") not in SALE_ONLY_CORES


def test_core_v112_publishes_only_the_affirmative_mark_repair() -> None:
    predecessor = _read(CONTENT / "package.core-calculations.v111.json")
    successor = _read(CONTENT / "package.core-calculations.v112.json")
    assert successor["package_checksum"] == package_instance_checksum(successor)
    old, new = _members(predecessor), _members(successor)
    assert old.keys() <= new.keys()
    changed = {name: pin for name, pin in new.items() if old.get(name) != pin}
    assert changed == {
        P + "rule.odc.other-dependent-marked-rows": ("v2", "rule-artifact.v16"),
        P + "rule.odc-child-marked-conflict": ("v3", "rule-artifact.v14"),
        P + "rule.odc-relative-marked-conflict": ("v3", "rule-artifact.v14"),
        P + "rule.odc.child-affirmative-mark": ("v1", "rule-artifact.v14"),
        P + "rule.odc.relative-affirmative-mark": ("v1", "rule-artifact.v14"),
    }
    before = _read(CONTENT / "published-packages.v109.json")
    after = _read(CONTENT / "published-packages.v110.json")
    assert after["citizens"][:len(before["citizens"])] == before["citizens"]
    assert after["packages"][:len(before["packages"])] == before["packages"]
    assert after["packages"][len(before["packages"]):] == [
        {"id": CORE, "version": "v112", "checksum": successor["package_checksum"]}
    ]
    additions = after["citizens"][len(before["citizens"]):]
    assert {entry["id"] for entry in additions} == changed.keys()
    for entry in additions:
        name = entry["id"]
        version, schema = changed[name]
        assert entry["version"] == version
        path = (_successor_file(name, version) if name in old
                else CONTENT / f"{name.removeprefix(P)}.json")
        body = _read(path)
        assert body["schema"] == schema
        assert entry["checksum"] == citizen_checksum(body)
    release = _read(RELEASES / f"{STEM}.v110.json")
    digest = hashlib.sha256((CONTENT / "published-packages.v110.json").read_bytes()).hexdigest()
    assert release == {**_read(RELEASES / f"{STEM}.v109.json"),
                       "version": "v110", "package_registry_sha256": digest}


def test_no_scratch_in_the_published_rules_or_product_code() -> None:
    files = [CONTENT / name for name in (*HELPERS.values(), *EFFECTIVE.values())]
    files += [_successor_file(rule_id, after) for rule_id, (_b, after, _s, _a) in CONSUMERS.items()]
    for path in files:
        assert not re.search(r"scratch|not a citizen|P0", path.read_text(encoding="utf-8"), re.I), path.name
    for root in ("packages", "tools"):
        for path in (REPO / root).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert "answers-record-proves-evidence" not in text, path
