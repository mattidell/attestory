"""Publication contract for core v117 blocked-sentence successors.

Core v117 replaces 24 form-field citizens. Each successor changes only its
version and its blocked explain. Registry v115 and release v115 append that
surface. Loader declarations are the v116 declarations.
"""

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

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages" / "content" / "tax" / "2025"
RELEASES = ROOT / "packages" / "sample_data" / "student_loan_worksheet_integration" / "publication_surface" / "releases"
WORDING = ROOT / "docs" / "phases" / "engine-breadth" / "milestones" / "blocked-plain-sentences-evidence" / "wording.json"
CORE = "tax.us.2025.package.core-calculations"
STEM = "demo.release.sli-worksheet-integration.2025"
FORBIDDEN = (
    "authority",
    "input",
    "dependency",
    "derived",
    "finding",
    "component",
    "closed-empty",
    "unpublished",
    "schedule-d-required",
    "age or blindness",
)


def _read(path: Path) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return body


def _rows() -> list[dict[str, Any]]:
    rows = list(_read(WORDING)["replacements"])
    assert len(rows) == 24
    return rows


def test_core_v117_replaces_exactly_the_24_sentence_citizens() -> None:
    v116 = _read(CONTENT / "package.core-calculations.v116.json")
    v117 = _read(CONTENT / "package.core-calculations.v117.json")
    assert (v117["id"], v117["version"], v117["schema"]) == (CORE, "v117", v116["schema"])
    assert v117["package_checksum"] == package_instance_checksum(v117)
    assert v117["admitted_schemas"] == v116["admitted_schemas"]
    assert v117["input_bindings"] == v116["input_bindings"]
    assert v117["composition_obligations"] == v116["composition_obligations"]
    assert v117["scope"] == v116["scope"]

    rows = _rows()
    bump = {(row["id"], row["old_version"]): (row["id"], row["new_version"]) for row in rows}
    assert len(bump) == 24
    assert [(bump.get((m["id"], m["version"]), (m["id"], m["version"]))) for m in v116["members"]] == [
        (m["id"], m["version"]) for m in v117["members"]
    ]
    assert [(bump.get((e["id"], e["version"]), (e["id"], e["version"]))) for e in v116["entrypoints"]] == [
        (e["id"], e["version"]) for e in v117["entrypoints"]
    ]
    assert {row["id"] for row in rows if row["entrypoint"]} == {
        "tax.us.2025.form.sch8812.worksheet-a.line-5",
        "tax.us.2025.form1040.line-19",
        "tax.us.2025.form1040.line-28",
        "tax.us.2025.form.sch8812.line-14",
        "tax.us.2025.form.sch8812.line-17",
    }


def test_each_successor_changes_only_version_and_blocked_explain() -> None:
    for row in _rows():
        old = _read(ROOT / row["file"])
        new = _read(ROOT / row["successor"])
        assert old["dispositions"]["blocked"]["explain"] == row["old"]
        assert new["dispositions"]["blocked"]["explain"] == row["new"]
        assert new["version"] == row["new_version"]
        expected = json.loads(json.dumps(old))
        expected["version"] = row["new_version"]
        expected["dispositions"]["blocked"]["explain"] = row["new"]
        assert new == expected
        assert list(new) == list(old)
        lowered = row["new"].lower()
        assert "has no value yet" in lowered
        assert not [word for word in FORBIDDEN if word in lowered], row["new"]


def test_registry_v115_is_add_only_and_release_v115_moves_only_the_registry() -> None:
    reg114 = _read(CONTENT / "published-packages.v114.json")
    reg115 = _read(CONTENT / "published-packages.v115.json")
    assert reg115["citizens"][: len(reg114["citizens"])] == reg114["citizens"]
    assert reg115["packages"][: len(reg114["packages"])] == reg114["packages"]
    added = reg115["citizens"][len(reg114["citizens"]):]
    assert {(e["id"], e["version"]) for e in added} == {(r["id"], r["new_version"]) for r in _rows()}
    for row in _rows():
        entry = next(e for e in added if e["id"] == row["id"])
        assert entry["checksum"] == citizen_checksum(_read(ROOT / row["successor"]))
        assert list(entry) == ["checksum", "id", "version"]
    v117 = _read(CONTENT / "package.core-calculations.v117.json")
    assert reg115["packages"][len(reg114["packages"]):] == [
        {"checksum": v117["package_checksum"], "id": CORE, "version": "v117"}
    ]
    rel114 = _read(RELEASES / f"{STEM}.v114.json")
    rel115 = _read(RELEASES / f"{STEM}.v115.json")
    digest = hashlib.sha256((CONTENT / "published-packages.v115.json").read_bytes()).hexdigest()
    assert rel115 == {**rel114, "version": "v115", "package_registry_sha256": digest}


def test_v117_loader_entries_carry_v116() -> None:
    declarations = domain_package_companion_declarations()
    assert declarations[(CORE, "v117")] == declarations[(CORE, "v116")]
    assert covered_flag_refusal_map(CORE, "v117") == covered_flag_refusal_map(CORE, "v116")
    assert retired_sale_companions(CORE, "v117") == retired_sale_companions(CORE, "v116") != frozenset()
