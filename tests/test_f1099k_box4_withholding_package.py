"""Core v120 pins the separate Form 1099-K withholding route."""

from hashlib import sha256
import json

from packages.derivation.package_validation import package_instance_checksum
from packages.tax.f1099k_box4 import BOX4, CORE, CORES
from packages.tax.loader import covered_flag_refusal_map, domain_package_companion_declarations, retired_sale_companions
from tools.recorded_replay import resolve_core


def test_core_v120_publication_and_inherited_admission() -> None:
    before, after = (resolve_core(version) for version in ("v119", "v120"))
    assert (after.registry, after.release_version) == ("v118", "v118")
    old = json.loads(before.package_path.read_bytes())
    new = json.loads(after.package_path.read_bytes())
    assert new["schema"] == old["schema"] == "artifact-package.v47"
    assert new["package_checksum"] == package_instance_checksum(new)
    old_registry = json.loads((before.content / "published-packages.v117.json").read_bytes())
    registry_bytes = (after.content / "published-packages.v118.json").read_bytes()
    registry = json.loads(registry_bytes)
    assert registry["citizens"][:len(old_registry["citizens"])] == old_registry["citizens"]
    assert registry["packages"] == [*old_registry["packages"], {
        "id": CORE[0], "version": CORE[1], "checksum": new["package_checksum"],
    }]
    assert json.loads(after.release_path.read_bytes())["package_registry_sha256"] == sha256(registry_bytes).hexdigest()
    predecessor = (CORE[0], "v119")
    assert retired_sale_companions(*CORE) == retired_sale_companions(*predecessor) != frozenset()
    assert covered_flag_refusal_map(*CORE) == covered_flag_refusal_map(*predecessor) is not None
    declarations = domain_package_companion_declarations()
    expected = declarations[predecessor]
    assert declarations[CORE] == {
        "presence_pairs": {**expected["presence_pairs"], BOX4: None},
        "value_domains": expected["value_domains"],
    }


def test_every_core_carrying_the_box4_route_is_gated() -> None:
    # The box 4 gates use the explicit set of cores. A later core that carries
    # the v11 line or the box 4 subtotal must be added to those gates first.
    route = {("tax.us.2025.rule.form1040-line25b", "v11"), ("tax.us.2025.rule.f1099k-b4-subtotal", "v1")}
    content = resolve_core(CORE[1]).package_path.parent
    carrying = set()
    for path in content.glob("package.core-calculations.v*.json"):
        package = json.loads(path.read_bytes())
        members = {(member["id"], member["version"]) for member in package["members"]}
        if members & route or any(member_id == "tax.us.2025.rule.f1099k-b4-subtotal" for member_id, _ in members):
            carrying.add((package["id"], package["version"]))
    assert carrying == CORES
