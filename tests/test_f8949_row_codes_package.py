"""Published core v119 inherits v118's calculation members and sale admissions."""

from __future__ import annotations

from hashlib import sha256
import json

from packages.derivation.package_validation import package_instance_checksum
from packages.tax.loader import (
    covered_flag_refusal_map,
    domain_package_companion_declarations,
    retired_sale_companions,
    shows_f8949_row_codes,
)
from tools.recorded_replay import resolve_core

CORE = "tax.us.2025.package.core-calculations"


def test_form_8949_sale_rows_start_with_core_v119() -> None:
    assert shows_f8949_row_codes(CORE, "v119")
    assert not shows_f8949_row_codes(CORE, "v118")
    assert not shows_f8949_row_codes(CORE, "latest")
    assert not shows_f8949_row_codes("demo.package", "v119")


def test_published_core_registry_release_successors() -> None:
    before, after = (resolve_core(version) for version in ("v118", "v119"))
    assert (after.registry, after.release_version) == ("v117", "v117")
    old_core = json.loads(before.package_path.read_bytes())
    new_core = json.loads(after.package_path.read_bytes())
    checksum = package_instance_checksum(new_core)
    assert new_core == {**old_core, "version": "v119", "package_checksum": checksum}

    old_registry = json.loads((before.content / "published-packages.v116.json").read_bytes())
    new_registry_bytes = (after.content / "published-packages.v117.json").read_bytes()
    assert json.loads(new_registry_bytes) == {
        **old_registry,
        "packages": [*old_registry["packages"], {"id": CORE, "version": "v119", "checksum": checksum}],
    }
    old_release = json.loads(before.release_path.read_bytes())
    assert json.loads(after.release_path.read_bytes()) == {
        **old_release, "version": "v117", "package_registry_sha256": sha256(new_registry_bytes).hexdigest(),
    }


def test_v119_inherits_v118_sale_admission() -> None:
    declarations = domain_package_companion_declarations()
    assert declarations[CORE, "v119"] == declarations[CORE, "v118"]
    assert covered_flag_refusal_map(CORE, "v119") == covered_flag_refusal_map(CORE, "v118")
    assert retired_sale_companions(CORE, "v119") == retired_sale_companions(CORE, "v118") != frozenset()
