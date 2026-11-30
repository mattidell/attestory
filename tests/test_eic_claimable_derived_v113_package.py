"""Fast publication tests for core v113 (eic-claimable-derived).

Core v113 adds a line 12a helper (rule-artifact.v16) that emits 1 only for a
recorded No, an effective not-claimable answer (rule-artifact.v17) that keeps
a recorded credit answer, and the consumer successor that reads the effective
answer. Nothing else in the package moves. Registry v111 is add-only and
release v111 moves only the registry. The loader treats v113 as v112. The
live paths are in test_eic_claimable_derived_v113_live.py.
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
EIC = P + "eic.not-claimable-as-dependent"
LINE12A = P + "standard-deduction.can-be-claimed-as-dependent"
PROOF = P + "eic.line12a-proves-not-claimable"
EFFECTIVE = P + "eic.not-claimable-as-dependent-effective"
HELPER = P + "rule.eic.line12a-proves-not-claimable"
EFFECTIVE_RULE = P + "rule.eic.not-claimable-as-dependent-effective"
CONSUMER = P + "rule.eic-answer.not-claimable-as-dependent"
FILES = {
    HELPER: "rule.eic.line12a-proves-not-claimable.v1.json",
    EFFECTIVE_RULE: "rule.eic.not-claimable-as-dependent-effective.v1.json",
    CONSUMER: "rule.eic-answer.not-claimable-as-dependent.v5.json",
}


def _read(path: Path) -> dict[str, Any]:
    body = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(body, dict)
    return body


def _members(package: dict[str, Any]) -> dict[str, tuple[str, str]]:
    return {m["id"]: (m["version"], m["schema"]) for m in package["members"]}


def _strip(node: Any, names: dict[str, str]) -> Any:
    if isinstance(node, list):
        return [_strip(item, names) for item in node]
    if isinstance(node, dict):
        return {key: _strip(value, names) for key, value in node.items()}
    return names.get(node, node) if isinstance(node, str) else node


def test_latest_core_is_v113() -> None:
    path, package = latest_core_package(CONTENT)
    assert Path(path).name == "package.core-calculations.v113.json"
    assert (package["id"], package["version"]) == (CORE, "v113")


def test_core_v113_moves_only_the_not_claimable_consumer() -> None:
    predecessor = _read(CONTENT / "package.core-calculations.v112.json")
    successor = _read(CONTENT / "package.core-calculations.v113.json")
    assert (successor["id"], successor["version"], successor["schema"]) == (CORE, "v113", predecessor["schema"])
    assert successor["package_checksum"] == package_instance_checksum(successor)
    assert {k for k in successor if successor[k] != predecessor[k]} <= {
        "version", "members", "entrypoints", "package_checksum"}
    assert successor["entrypoints"] == predecessor["entrypoints"]
    old, new = _members(predecessor), _members(successor)
    assert old.keys() - new.keys() == set()
    assert {i: new[i] for i in new.keys() - old.keys()} == {
        HELPER: ("v1", "rule-artifact.v16"),
        EFFECTIVE_RULE: ("v1", "rule-artifact.v17"),
    }
    assert {i for i in old if old[i] != new[i]} == {CONSUMER}
    assert old[CONSUMER] == ("v4", "rule-artifact.v14")
    assert new[CONSUMER] == ("v5", "rule-artifact.v14")


def test_consumer_v5_is_v4_reading_the_effective_answer() -> None:
    successor = _read(CONTENT / FILES[CONSUMER])
    original = _read(CONTENT / "rule.eic-answer.not-claimable-as-dependent.v4.json")
    text = json.dumps(successor)
    assert f'"name": "{EIC}"' not in text
    assert text.count(f'"name": "{EFFECTIVE}"') == 2
    assert successor["blocked"]["missing"][-1] == EFFECTIVE
    differs = {k for k in successor if _strip(successor[k], {EFFECTIVE: EIC}) != original[k]}
    assert differs == {"version", "notes"}
    assert successor["notes"].startswith(original["notes"])


def test_helper_emits_one_only_for_a_recorded_no() -> None:
    rule = _read(CONTENT / FILES[HELPER])
    assert rule["schema"] == "rule-artifact.v16" and rule["publishes"] == PROOF
    (path,) = rule["selection"]["paths"]
    assert path["activity"] == {"kind": "source_nonempty", "member_fact_types": [{"id": LINE12A, "version": "v1"}]}
    assert path["requires"] == [LINE12A]
    assert path["value"]["when"]["op"] == "categorical_compare"
    assert path["value"]["when"]["right"]["value"] == "no"
    assert path["value"]["then"] == 1 and path["value"]["else"] == 0
    assert rule["selection"]["default"]["value"] == 0
    assert rule["selection"]["default"]["requires"] == []


def test_effective_answer_keeps_a_recorded_credit_answer() -> None:
    rule = _read(CONTENT / FILES[EFFECTIVE_RULE])
    assert rule["schema"] == "rule-artifact.v17" and rule["publishes"] == EFFECTIVE
    (path,) = rule["selection"]["paths"]
    assert path["activity"] == {"kind": "source_nonempty", "member_fact_types": [{"id": EIC, "version": "v1"}]}
    assert path["requires"] == [EIC]
    answered = json.dumps(path["value"])
    assert PROOF not in answered and LINE12A not in answered
    assert '"value": "yes"' in answered and '"value": "no"' in answered
    default = rule["selection"]["default"]
    assert default["requires"] == [PROOF]
    body = json.dumps(default)
    assert f'"name": "{EIC}"' not in body
    assert body.count('"missing": ["' + EIC + '"]') == 1
    assert '"code": "DEPENDENCY_ABSENT"' in body
    assert "F1098" not in body and "CONTRADICTION" not in body


def test_registry_v111_is_add_only_and_release_v111_moves_only_the_registry() -> None:
    before = _read(CONTENT / "published-packages.v110.json")
    after = _read(CONTENT / "published-packages.v111.json")
    assert {k for k in after if after[k] != before[k]} == {"citizens", "packages"}
    assert after["citizens"][: len(before["citizens"])] == before["citizens"]
    assert after["packages"][: len(before["packages"])] == before["packages"]
    added = after["citizens"][len(before["citizens"]):]
    assert sorted(entry["id"] for entry in added) == sorted(FILES)
    for entry in added:
        body = _read(CONTENT / FILES[entry["id"]])
        assert entry["version"] == body["version"]
        assert entry["checksum"] == citizen_checksum(body)
    successor = _read(CONTENT / "package.core-calculations.v113.json")
    assert after["packages"][len(before["packages"]):] == [
        {"id": CORE, "version": "v113", "checksum": successor["package_checksum"]}]
    release = _read(RELEASES / f"{STEM}.v111.json")
    digest = hashlib.sha256((CONTENT / "published-packages.v111.json").read_bytes()).hexdigest()
    assert release == {**_read(RELEASES / f"{STEM}.v110.json"), "version": "v111",
                       "package_registry_sha256": digest}


def test_successor_loader_entries_carry_v112() -> None:
    declarations = domain_package_companion_declarations()
    assert declarations[(CORE, "v113")] == declarations[(CORE, "v112")]
    assert covered_flag_refusal_map(CORE, "v113") == covered_flag_refusal_map(CORE, "v112")
    assert retired_sale_companions(CORE, "v113") == retired_sale_companions(CORE, "v112") != frozenset()
    assert (CORE, "v113") in SALE_ONLY_CORES and (CORE, "v109") not in SALE_ONLY_CORES


def test_no_scratch_in_the_published_rules_or_product_code() -> None:
    for name in FILES.values():
        assert not re.search(r"scratch|not a citizen|P0", (CONTENT / name).read_text(encoding="utf-8"), re.I), name
    for root in ("packages", "tools"):
        for path in (REPO / root).rglob("*.py"):
            assert "eic-claimable-derived-evidence" not in path.read_text(encoding="utf-8"), path


@pytest.mark.parametrize("version", ["v112"])
def test_core_v112_keeps_the_recorded_credit_fact(version: str) -> None:
    package = _read(CONTENT / f"package.core-calculations.{version}.json")
    assert _members(package)[CONSUMER] == ("v4", "rule-artifact.v14")
    assert HELPER not in _members(package) and EFFECTIVE_RULE not in _members(package)
