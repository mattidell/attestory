"""Core v125 admits the eight box 7 loss-check successors and nothing else."""

from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from packages.derivation.package_validation import package_instance_checksum
from packages.tax.loader import (
    box7_loss_check_ids,
    box7_loss_reason_group,
    labels_empty_selection_blocks,
    polishes_box7_loss_reasons,
)
from tools.recorded_replay import resolve_core


CONTENT = Path(__file__).resolve().parents[1] / "packages/content/tax/2025"
CORE = "tax.us.2025.package.core-calculations"
SLUGS = (
    "covered-st", "covered-lt", "covered-w-st", "covered-w-lt",
    "noncovered-st", "noncovered-lt", "code-b-st", "code-b-lt",
)
WORDING = (
    "You answered yes to box 7 for each named statement, and each has a sale at a loss. "
    "Box 7 marks a sale whose loss is not allowed. This app cannot yet work out Schedule D line 16 "
    "when a statement with box 7 checked has a sale at a loss, so line 16 and the lines that use it "
    "are not worked out. If no sale on a named statement has box 7 checked, change your box 7 answer "
    "for it to no."
)


def _load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((CONTENT / name).read_bytes())
    return loaded


def test_each_v3_check_changes_only_version_and_wording() -> None:
    for slug in SLUGS:
        stem = f"rule.f1099b.{slug}-txn.box7-loss-check"
        before, after = _load(f"{stem}.v2.json"), _load(f"{stem}.v3.json")
        assert after["schema"] == before["schema"] == "rule-artifact.v15"
        assert {**before, "version": "v3", "wording": WORDING} == after


def test_core_v125_pins_those_checks_and_keeps_the_rest() -> None:
    before, after = (
        _load(f"package.core-calculations.{version}.json") for version in ("v124", "v125")
    )
    assert after["schema"] == before["schema"]
    assert after["version"] == "v125"
    assert after["package_checksum"] == package_instance_checksum(after)
    assert before["package_checksum"] == package_instance_checksum(before)

    def swapped(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        found = []
        for row in rows:
            if row["id"].endswith(".box7-loss-check") and row["version"] == "v2":
                found.append({**row, "version": "v3"})
            else:
                found.append(row)
        return found

    assert swapped(before["members"]) == after["members"]
    assert swapped(before["entrypoints"]) == after["entrypoints"]
    changed = [
        new["id"] for old, new in zip(before["members"], after["members"], strict=True)
        if old != new
    ]
    assert changed == [f"tax.us.2025.rule.f1099b.{slug}-txn.box7-loss-check" for slug in SLUGS]


def test_registry_and_release_v123_append_the_successor() -> None:
    resolved = resolve_core("v125")
    assert (resolved.registry, resolved.release_version) == ("v123", "v123")
    old = _load("published-packages.v122.json")
    registry_bytes = (CONTENT / "published-packages.v123.json").read_bytes()
    new = json.loads(registry_bytes)
    assert new["citizens"][:len(old["citizens"])] == old["citizens"]
    assert new["packages"][:len(old["packages"])] == old["packages"]
    extra = new["citizens"][len(old["citizens"]):]
    assert [(row["id"], row["version"]) for row in extra] == [
        (f"tax.us.2025.rule.f1099b.{slug}-txn.box7-loss-check", "v3") for slug in SLUGS
    ]
    package = _load("package.core-calculations.v125.json")
    assert new["packages"][len(old["packages"]):] == [{
        "checksum": package["package_checksum"],
        "id": CORE,
        "version": "v125",
    }]
    release = json.loads(resolved.release_path.read_bytes())
    assert release["version"] == "v123"
    assert release["package_registry_sha256"] == sha256(registry_bytes).hexdigest()


def test_box7_polish_starts_at_v125() -> None:
    assert labels_empty_selection_blocks(CORE, "v124")
    assert not polishes_box7_loss_reasons(CORE, "v124")
    assert polishes_box7_loss_reasons(CORE, "v125")
    assert not polishes_box7_loss_reasons("demo.package.other", "v125")


def test_group_key_is_the_declared_checks_from_v125() -> None:
    checks = box7_loss_check_ids()
    assert checks == tuple(f"tax.us.2025.rule.f1099b.{slug}-txn.box7-loss-check" for slug in SLUGS)
    key = "|".join(checks)
    for check in checks:
        assert box7_loss_reason_group(CORE, "v125", check) == key
        assert box7_loss_reason_group(CORE, "v124", check) is None
    assert box7_loss_reason_group(CORE, "v125", "tax.us.2025.rule.schedule-d-line16") is None
    assert box7_loss_reason_group("demo.package.other", "v125", checks[0]) is None
