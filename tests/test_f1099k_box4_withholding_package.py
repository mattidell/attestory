"""The current core gates the Form 1099-K box 4 withholding route."""

import json

from packages.tax.f1099k_box4 import CORE, CORES
from tools.recorded_replay import resolve_core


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
