"""Form 1040 line 2b on the current core.

The removed interest-slice package is gone. These cases record the four
interest amounts on the reference base return and run them through
``live_coordinate_run`` (``tests.test_w2g_gambling._run`` adopts core v1).
"""

from __future__ import annotations

import copy
import unittest
from decimal import Decimal
from typing import Any

from packages.derivation.loader import DerivationSchemas
from packages.kernel.facts import fact_id_for
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.helpers import current_core_returns as returns
from tests.test_form_1099_withholding import _add, _assert, _close, _introduce
from tests.test_refund_or_amount_owed_track1 import _attested
from tests.test_w2g_gambling import _run, _set_answer

P = "tax.us.2025."
TOTAL = P + "interest.taxable-total"
ROUNDED = P + "interest.line-2b"
RULE = P + "rule.form1040-line2b"
NON_FORM_RULE = P + "rule.non-form-interest-subtotal"
FAMILIES = (
    P + "f1099int.b1",
    P + "f1099int.b3",
    P + "f1099oid.b1",
    P + "non-form-interest",
)


def _fact_type(fact_type_id: str) -> dict[str, Any]:
    for name in ("f1099int.bundle.json", "interest_composition.bundle.json", "f1098.bundle.json"):
        for fact_type in core_v1.load_content(name)["fact_types"]:
            if fact_type["id"] == fact_type_id:
                return dict(fact_type)
    raise KeyError(fact_type_id)


def _horizons(acts: list[dict[str, object]], family_id: str) -> list[str]:
    found: list[str] = []
    for act in acts:
        payload = act.get("payload")
        if not isinstance(payload, dict) or (payload.get("family") or {}).get("id") != family_id:
            continue
        if act["kind"] == "horizon-genesis":
            found.append(str(payload["horizon_id"]))
        elif act["kind"] == "member-transition":
            found.append(str(payload["successor"]["id"]))
    return found


def _without_closure(acts: list[dict[str, object]], closure_type: str) -> list[dict[str, object]]:
    prefix = closure_type + "|"
    kept: list[dict[str, object]] = []
    for act in acts:
        payload = act.get("payload")
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(prefix):
            continue
        kept.append(act)
    return kept


def record_family_amount(
    acts: list[dict[str, object]], stem: str, amount: float, *, close: bool, tag: str,
) -> list[dict[str, object]]:
    """One member of the current family, closed on the successor horizon when asked.

    ``tests.test_collect_closure._add_member`` still reads the removed v61
    package. This reads the family and mapping through ``core_v1``.
    """
    family = core_v1.load_content(f"family.{stem}.json")
    mapping = core_v1.load_content(f"closure-mapping.{stem}.json")
    family_id = str(family["id"])
    member_type = str(mapping["member_fact_type"]["id"])
    closure_type = str(mapping["closure_fact_type"]["id"])
    fact_type = _fact_type(member_type)
    out = _without_closure(copy.deepcopy(acts), closure_type)
    horizons = _horizons(out, family_id)
    scope = {"tax-year": "2025", "subject": "demo.primary"}
    if not horizons:
        genesis = f"demo.m.{tag}.g0"
        _add(out, "horizon-genesis", {
            "family": {"id": family_id, "version": family["version"]},
            "scope": scope,
            "horizon_id": genesis,
        })
        horizons = [genesis]
    declared: list[tuple[str, str]] = []
    for key in fact_type["identity_keys"]:
        if key["kind"] == "entity":
            entity_id = f"demo.m.{tag}.{key['name']}"
            _introduce(out, entity_id, key["entity_kind"])
            declared.append((key["name"], entity_id))
        else:
            declared.append((key["name"], key["values"][0]))
    successor = f"demo.m.{tag}.h1"
    _add(out, "member-transition", {
        "family": {"id": family_id, "version": family["version"]},
        "scope": scope,
        "member": {
            "action": "assert",
            "finding": _attested(
                f"demo.m.{tag}.member", fact_id_for(member_type, tuple(declared)), amount,
            ),
        },
        "successor": {"id": successor, "predecessor": horizons[-1]},
    })
    if close:
        _close(out, closure_type, successor, f"demo.m.{tag}.closure")
    return out


def itemized_mortgage(acts: list[dict[str, object]], interest: float) -> list[dict[str, object]]:
    """A Form 1098 of ``interest`` with the companions the itemizer route reads.

    ``current_core_returns.add_mortgage_itemizer`` records the statement
    through the removed v61 package index. The companion answers are the
    same ones that helper states.
    """
    out = record_family_amount(acts, "f1098", interest, close=True, tag="gl")
    keys = (("payer", "demo.m.gl.payer"), ("statement", "demo.m.gl.statement"))
    for index, (short, value) in enumerate(returns._F1098_COMPANIONS):
        _assert(out, f"demo.m.gl.c{index}", returns._F1098 + short, keys, value)
    _set_answer(out, returns.NO_MORTGAGE_STATEMENT, False)
    return out


def _interest(*, close_non_form: bool) -> list[dict[str, object]]:
    acts = base_return()
    acts = record_family_amount(acts, "f1099int-b1", 10.0, close=True, tag="b1")
    acts = record_family_amount(acts, "f1099int-b3", 20.0, close=True, tag="b3")
    acts = record_family_amount(acts, "f1099oid-b1", 30.0, close=True, tag="oid")
    acts = record_family_amount(acts, "non-form-interest", 5.0, close=close_non_form, tag="nf")
    return acts


class TestLine2bInterestComposition(unittest.TestCase):
    def test_package_validation_passes(self) -> None:
        package = core_v1.package()
        members = {member["id"] for member in package["members"]}
        self.assertIn(RULE, members)
        for family_id in FAMILIES:
            self.assertIn(family_id, members)
        DerivationSchemas().validate_declared(core_v1.load_content("rule.form1040-line2b.json"))

    def test_all_closed_totals_correctly(self) -> None:
        run = _run(_interest(close_non_form=True), "demo.line2b.closed")
        self.assertEqual(run.value(TOTAL), Decimal("65"))
        self.assertEqual(run.value(ROUNDED), Decimal("65"))

    def test_unclosed_source_blocks_line_2b(self) -> None:
        run = _run(_interest(close_non_form=False), "demo.line2b.open")
        self.assertNotIn(TOTAL, run.pubs)
        self.assertNotIn(ROUNDED, run.pubs)
        self.assertNotIn(P + "interest.non-form-subtotal", run.pubs)
        blocked = {str(row["artifact_id"]) for row in run.blocked}
        self.assertTrue(blocked & {RULE, NON_FORM_RULE}, blocked)


if __name__ == "__main__":
    unittest.main()
