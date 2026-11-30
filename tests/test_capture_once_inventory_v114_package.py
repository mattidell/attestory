"""Publication contracts for the residual Form 1099-B box 4 successor."""

import hashlib
import json
from pathlib import Path
from typing import Any

from packages.derivation.package_validation import citizen_checksum, package_instance_checksum
from packages.tax.loader import (
    SALE_ONLY_CORES,
    covered_flag_refusal_map,
    domain_package_companion_declarations,
    retired_sale_companions,
)
from tools.recorded_replay import CONTENT, RELEASE_STEM, RELEASES, core_fingerprint, resolve_core
from tools.required_versus_read import latest_core_package

PREFIX = "tax.us.2025."
CORE = PREFIX + "package.core-calculations"
LINE = "rule.form1040-line25b"
EVIDENCE = Path(__file__).resolve().parents[1] / (
    "docs/phases/engine-breadth/milestones/capture-once-inventory-evidence"
)
PRESENT = PREFIX + "f1099b.no-sale-box4-present"
EFFECTIVE = PREFIX + "f1099b.no-sale-box4-effective-presence"
RULES = (
    ("rule.f1099b.no-sale-box4-positive-total", "v1"),
    ("rule.f1099b.no-sale-box4-effective-presence", "v1"),
    (LINE, "v10"),
)


def _read(path: Path) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(path.read_bytes())
    return body


def test_latest_core_adopts_only_the_residual_box4_rules() -> None:
    path, successor = latest_core_package(CONTENT)
    assert Path(path) == resolve_core("v114").package_path
    predecessor = _read(resolve_core("v113").package_path)
    members = {m["id"]: m for m in predecessor["members"]}
    assert members[PREFIX + LINE]["version"] == "v9"
    for stem, version in RULES:
        members[PREFIX + stem] = {
            "id": PREFIX + stem, "version": version, "schema": "rule-artifact.v17", "role": "computation",
        }
    assert successor == {
        **predecessor, "version": "v114", "members": successor["members"],
        "package_checksum": package_instance_checksum(successor),
    }
    assert len(successor["members"]) == len(members)
    assert {m["id"]: m for m in successor["members"]} == members


def test_line25b_redirects_four_reads_and_keeps_the_existing_calculation() -> None:
    original = _read(CONTENT / f"{LINE}.v9.json")
    successor = _read(CONTENT / f"{LINE}.v10.json")
    notes = successor.pop("notes")
    assert "positive residual box 4 total supplies an affirmative" in notes
    assert "An explicit answer takes precedence" in notes
    original.pop("notes")
    effective_read = json.dumps({"op": "ref", "name": EFFECTIVE}, sort_keys=True)
    original_read = json.dumps({"op": "ref", "name": PRESENT}, sort_keys=True)
    text = json.dumps(successor, sort_keys=True)
    assert text.count(effective_read) == 4
    assert json.loads(text.replace(effective_read, original_read)) == {**original, "version": "v10"}


def test_published_replay_uses_the_pinned_core_versions_and_fingerprints() -> None:
    predecessor, successor = _read(EVIDENCE / "replay-pins.json")["cores"]
    assert core_fingerprint("v113") == predecessor
    published = core_fingerprint("v114")
    assert (published["version"], published["registry"], published["release_version"]) == ("v114", "v112", "v112")
    assert {**published, "loader_from": "v113"} == successor


def test_registry_extends_predecessor_and_release_attests_it() -> None:
    before = _read(CONTENT / "published-packages.v111.json")
    registry = CONTENT / "published-packages.v112.json"
    package = _read(resolve_core("v114").package_path)
    added = []
    for stem, version in RULES:
        rule = _read(CONTENT / f"{stem}.{version}.json")
        added.append({"id": PREFIX + stem, "version": version, "checksum": citizen_checksum(rule)})
    assert _read(registry) == {
        **before,
        "citizens": [*before["citizens"], *added],
        "packages": [*before["packages"], {"id": CORE, "version": "v114", "checksum": package["package_checksum"]}],
    }
    assert _read(RELEASES / f"{RELEASE_STEM}.v112.json") == {
        **_read(RELEASES / f"{RELEASE_STEM}.v111.json"),
        "version": "v112",
        "package_registry_sha256": hashlib.sha256(registry.read_bytes()).hexdigest(),
    }


def test_core_inherits_the_three_loader_declarations() -> None:
    declarations = domain_package_companion_declarations()
    assert declarations[(CORE, "v114")] == declarations[(CORE, "v113")]
    assert covered_flag_refusal_map(CORE, "v114") == covered_flag_refusal_map(CORE, "v113")
    assert retired_sale_companions(CORE, "v114") == retired_sale_companions(CORE, "v113") != frozenset()
    assert (CORE, "v114") in SALE_ONLY_CORES and (CORE, "v109") not in SALE_ONLY_CORES
