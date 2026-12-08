"""Track 1: line 25b waits for every withholding family's closure.

Runs go through ``live_coordinate_run`` on the current core. An open Form
1099-INT, -DIV, -R, -G box 4 or SSA-1099 box 6 family blocks line 25b
``SOURCE_SET_UNCLOSED``, and the lines behind it wait. A return whose
withholding is complete publishes the recorded amounts. Synthetic ``demo.*``
data only.

``PACKAGE_V61``, ``RELEASE_V59`` and ``SURFACE_V61`` name the current core.
Importers still use those names; the v60 / v61 pair is gone.
"""

from __future__ import annotations

import copy
import unittest
from typing import Any, cast

from tests import core_v1
from tests.test_form_1099_k_income import (
    _handover,
    _run_finished,
    _values,
)
from tests.test_form_1099_withholding import (
    DIV_B4_FAMILY,
    G_B4,
    G_B4_CLOSURE,
    G_B4_FAMILY,
    INT_B4_FAMILY,
    IRA_B4_FAMILY,
    SSA_B6_CLOSURE,
    SSA_B6_FAMILY,
    YEAR,
    _base,
    _dividends,
    _interest,
    _retirements,
    _social_security,
    _social_security_withholding,
    _unemployment,
    _unemployment_withholding,
)
from tests.test_refund_or_amount_owed_track1 import _act, _attested, _finish

# Stage 2A squashed the core to v1; these names are kept for importers.
PACKAGE_V61 = core_v1.PACKAGE
RELEASE_V59 = core_v1.RELEASE
SURFACE_V61 = core_v1.SURFACE

L24 = "tax.us.2025.tax.line24-total-tax"
L25A = "tax.us.2025.payments.line25a"
L25B = "tax.us.2025.payments.line25b"
L25D = "tax.us.2025.payments.line25d"
L33 = "tax.us.2025.payments.line33"
L35A = "tax.us.2025.payments.line35a-refunded"
L37 = "tax.us.2025.payments.line37-amount-owed"
BEHIND = (L25D, L33, L35A, L37)

# family key -> (family id, closure fact, source set the guard reads, statement income)
FAMILIES: dict[str, tuple[str, str, str]] = {
    "int": (INT_B4_FAMILY, "tax.us.2025.f1099int.b4.source-closure", "tax.us.2025.f1099int.b4"),
    "div": (DIV_B4_FAMILY, "tax.us.2025.f1099div.b4.source-closure", "tax.us.2025.f1099div.b4"),
    "ira": (IRA_B4_FAMILY, "tax.us.2025.f1099r.box4.source-closure", "tax.us.2025.f1099r.box4"),
    "g": (G_B4_FAMILY, G_B4_CLOSURE, "tax.us.2025.f1099g.b4"),
    "ssa": (SSA_B6_FAMILY, SSA_B6_CLOSURE, "tax.us.2025.ssa1099.b6"),
}
AMOUNTS = {"g": (600.0, 400.0), "ssa": (800.0, 500.0), "int": (50.0, 30.0), "div": (40.0, 20.0), "ira": (1200.0, 800.0)}
ALL = set(FAMILIES)


# --- running -------------------------------------------------------------------


def _horizon_refs(payload: dict[str, Any]) -> set[str]:
    found: set[str] = set()
    if "horizon_id" in payload:
        found.add(str(payload["horizon_id"]))
    successor = payload.get("successor")
    if isinstance(successor, dict):
        if "id" in successor:
            found.add(str(successor["id"]))
        if "predecessor" in successor:
            found.add(str(successor["predecessor"]))
    finding = payload.get("finding")
    if isinstance(finding, dict) and "family-horizon=" in str(finding.get("fact_id", "")):
        fact_id = str(finding["fact_id"])
        for part in fact_id.split("|", 1)[-1].split(","):
            if part.startswith("family-horizon="):
                found.add(part.split("=", 1)[1])
    return found


def _drop_repeat_genesis(acts: list[dict[str, object]]) -> list[dict[str, object]]:
    """Keep one horizon chain when a family is opened twice.

    The dependent-credit base opens an empty covered-sale chain, and the
    reference return inside that base opens another. The later chain is the
    one the current count rules read. Recorders take the first horizon
    (``_head``), which is a different family from these sale chains.
    """
    horizons_by_family: dict[str, list[str]] = {}
    for act in acts:
        payload = cast(dict[str, Any], act.get("payload") or {})
        family = payload.get("family")
        if act.get("kind") == "horizon-genesis" and isinstance(family, dict):
            horizons_by_family.setdefault(str(family.get("id")), []).append(str(payload.get("horizon_id")))
    dropped: set[str] = set()
    for horizons in horizons_by_family.values():
        if len(horizons) > 1:
            dropped.update(horizons[:-1])
    changed = True
    while changed:
        changed = False
        for act in acts:
            payload = cast(dict[str, Any], act.get("payload") or {})
            successor = payload.get("successor")
            if not isinstance(successor, dict):
                continue
            predecessor = str(successor.get("predecessor", ""))
            horizon = str(successor.get("id", ""))
            if predecessor in dropped and horizon not in dropped:
                dropped.add(horizon)
                changed = True
    kept: list[dict[str, object]] = []
    for act in acts:
        payload = cast(dict[str, Any], act.get("payload") or {})
        if act.get("kind") == "horizon-genesis":
            family = payload.get("family")
            if isinstance(family, dict) and str(payload.get("horizon_id")) in dropped:
                continue
        if _horizon_refs(payload) & dropped:
            continue
        kept.append(act)
    return kept


def _run_on(acts: list[dict[str, object]], run_id: str, core: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Runs ``acts`` on the current core. ``core`` is accepted for importers and ignored."""
    del core
    surface = SURFACE_V61
    finished = _finish(_drop_repeat_genesis(copy.deepcopy(acts)), note=run_id)
    finished = _handover(finished, surface=surface, reconfirm=True)
    return _run_finished(finished, run_id, surface)


def _run(acts: list[dict[str, object]], token: str) -> Result:
    return Result(*_run_on(acts, f"demo.wc.{token}", "v1"))


class Result:
    def __init__(self, pubs: dict[str, Any], blocked: list[dict[str, Any]]) -> None:
        self.pubs, self.blocked = pubs, blocked
        self.values = _values(pubs)

    def value(self, symbol: str) -> float:
        return float(self.values[symbol])

    def root(self, token: str) -> dict[str, Any]:
        rows = [r for r in self.blocked if str(r["artifact_id"]).endswith("rule." + token)]
        assert len(rows) == 1, (token, self.blocked)
        return rows[0]

    def roots(self) -> list[tuple[str, str, tuple[str, ...]]]:
        return sorted(
            (str(r["artifact_id"]), str(r["code"]), tuple(str(m) for m in r["missing"]))
            for r in self.blocked if r["code"] != "DEPENDENCY_ABSENT"
        )


# --- closure manipulation (as the P0 probe) --------------------------------------


def _payload(act: dict[str, object]) -> dict[str, Any]:
    return cast(dict[str, Any], act["payload"])


def _horizons(acts: list[dict[str, object]], family_id: str) -> list[str]:
    out: list[str] = []
    for act in acts:
        p = _payload(act)
        if act["kind"] == "horizon-genesis" and p["family"]["id"] == family_id:
            out.append(str(p["horizon_id"]))
        elif act["kind"] == "member-transition" and p["family"]["id"] == family_id:
            out.append(str(p["successor"]["id"]))
    return out


def _strip_closure(acts: list[dict[str, object]], closure_type: str) -> list[dict[str, object]]:
    kept = []
    for act in acts:
        finding = _payload(act).get("finding")
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(closure_type + "|"):
            continue
        kept.append(act)
    return kept


def _set_closure(acts: list[dict[str, object]], key: str, mode: str) -> list[dict[str, object]]:
    """mode: none (unanswered) | head (true at the current horizon) | first (true at the
    horizon after the first member, so any later member leaves it stale)."""
    family_id, closure_type, _ = FAMILIES[key]
    out = _strip_closure(acts, closure_type)
    horizons = _horizons(out, family_id)
    if mode == "none":
        return out
    horizon = horizons[-1] if mode == "head" else horizons[1]
    closure = _act(len(out), "assertion", {
        "finding": _attested(f"demo.wc.closure.{key}.{mode}", f"{closure_type}|family-horizon={horizon},tax-year={YEAR}", True),
    })
    if mode == "head":
        out.append(closure)
        return out
    for index, act in enumerate(out):
        p = _payload(act)
        if act["kind"] == "member-transition" and p["family"]["id"] == family_id and str(p["successor"]["id"]) == horizon:
            out.insert(index + 1, closure)
            return out
    raise AssertionError("first-member horizon not found")


# --- returns -------------------------------------------------------------------


def _family_return(key: str, n: int, amounts: list[float | None], mode: str) -> list[dict[str, object]]:
    """``n`` statements of one family, box 4/6 amounts as given, that family's closure per
    ``mode``, every other withholding family closed empty."""
    acts = _base(wages=50000.0, w2_withheld=4500.0)
    if key == "g":
        _unemployment(acts, [6000.0, 4000.0][:n], authority=None)
        _unemployment_withholding(acts, amounts, close=False)
        _social_security_withholding(acts, [])
    elif key == "ssa":
        _social_security(acts, [12000.0, 8000.0][:n], witness=None)
        _unemployment_withholding(acts, [])
        _social_security_withholding(acts, amounts, close=False)
    else:
        income = [10000.0, 5000.0][:n] if key == "ira" else [500.0, 300.0][:n]
        {"int": _interest, "div": _dividends, "ira": _retirements}[key](acts, list(zip(income, amounts)))
        _unemployment_withholding(acts, [])
        _social_security_withholding(acts, [])
    return _set_closure(acts, key, mode)


def _all_families(*, closed: set[str], joint: bool = False) -> list[dict[str, object]]:
    acts = _base(wages=80000.0 if joint else 50000.0, w2_withheld=7000.0 if joint else 4500.0, joint=joint)
    _unemployment(acts, [5000.0, 4000.0], authority=None)
    _unemployment_withholding(acts, [500.0, 400.0], close=False)
    _social_security(acts, [12000.0, 8000.0], witness=None)
    _social_security_withholding(acts, [800.0, 500.0], close=False)
    _interest(acts, [(500.0, 50.0), (300.0, 30.0)])
    _dividends(acts, [(400.0, 40.0), (200.0, 20.0)])
    _retirements(acts, [(10000.0, 1200.0), (5000.0, 800.0)])
    for key in FAMILIES:
        acts = _set_closure(acts, key, "head" if key in closed else "none")
    return acts


def _no_withholding() -> list[dict[str, object]]:
    acts = _base(wages=50000.0, w2_withheld=4500.0)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    return acts


_SPOUSE_ONLY_BLOCKED = {
    ("rule.odc.spouse-tin-effective", "DEPENDENCY_ABSENT"),
    ("rule.ctc.spouse-ssn-or-itin-effective", "DEPENDENCY_ABSENT"),
}


def _assert_25b_published(test: unittest.TestCase, result: Result) -> None:
    """Line 25b published and no rule is blocked apart from the single-return spouse rules."""
    test.assertIn(L25B, result.values)
    unexpected = {
        (str(row["artifact_id"]).removeprefix("tax.us.2025."), str(row["code"]))
        for row in result.blocked
    } - _SPOUSE_ONLY_BLOCKED
    test.assertEqual(unexpected, set())


def _assert_blocked_at_25b(test: unittest.TestCase, result: Result, source_set: str) -> None:
    row = result.root("form1040-line25b")
    test.assertEqual(row["code"], "SOURCE_SET_UNCLOSED")
    test.assertEqual(list(row["missing"]), [source_set])
    for symbol in (L25B, *BEHIND):
        test.assertNotIn(symbol, result.values, symbol)
    for symbol in (L24, L25A):
        test.assertIn(symbol, result.values, symbol)
    blocked_ids = {str(r["artifact_id"]) for r in result.blocked}
    for token in ("form1040-line25d", "form1040-line33"):
        test.assertTrue(any(b.endswith("rule." + token) for b in blocked_ids), token)


# --- tests ---------------------------------------------------------------------


class UnclosedFamilyBlocksLine25b(unittest.TestCase):
    def _check(self, key: str, cause: str, amounts: list[float | None], n: int, mode: str) -> None:
        a, b = AMOUNTS[key]
        blocked = _run(_family_return(key, n, amounts, mode), f"{key}.{cause}")
        _assert_blocked_at_25b(self, blocked, FAMILIES[key][2])
        # Answering the closure publishes line 25b with every recorded amount.
        done = _run(_family_return(key, n, amounts, "head"), f"{key}.{cause}.answered")
        self.assertEqual(done.value(L25B), a + b if n == 2 and amounts[-1] is not None else a)
        _assert_25b_published(self, done)
        for symbol in BEHIND:
            self.assertIn(symbol, done.values)

    def _family(self, key: str) -> None:
        a, b = AMOUNTS[key]
        self._check(key, "unanswered", [a], 1, "none")
        self._check(key, "stale", [a, b], 2, "first")

    def test_1099int(self) -> None:
        self._family("int")

    def test_1099div(self) -> None:
        self._family("div")

    def test_1099r(self) -> None:
        self._family("ira")

    def test_1099g(self) -> None:
        self._family("g")

    def test_ssa1099(self) -> None:
        self._family("ssa")


class TwoFamiliesUnanswered(unittest.TestCase):
    def test_names_the_first_then_the_second(self) -> None:
        blocked = _run(_all_families(closed=ALL - {"int", "g"}), "two.both")
        _assert_blocked_at_25b(self, blocked, FAMILIES["int"][2])
        second = _run(_all_families(closed=ALL - {"g"}), "two.second")
        _assert_blocked_at_25b(self, second, FAMILIES["g"][2])
        done = _run(_all_families(closed=ALL), "two.none")
        self.assertEqual(done.value(L25B), 4340)
        _assert_25b_published(self, done)

    def test_names_each_family_in_guard_order(self) -> None:
        # The guard lists INT, DIV, 1099-R, G, SSA; the block names the
        # first still open, so closing them in turn walks the whole order.
        order = ["int", "div", "ira", "g", "ssa"]
        for index, key in enumerate(order):
            result = _run(_all_families(closed=set(order[:index])), f"order.{key}")
            with self.subTest(open_first=key):
                _assert_blocked_at_25b(self, result, FAMILIES[key][2])

    def test_joint_return_with_one_family_unanswered(self) -> None:
        blocked = _run(_all_families(closed=ALL - {"g"}, joint=True), "joint.g")
        _assert_blocked_at_25b(self, blocked, FAMILIES["g"][2])


class CompleteWithholdingPublishesLine25b(unittest.TestCase):
    def test_every_family_complete(self) -> None:
        done = _run(_all_families(closed=ALL), "complete.single")
        self.assertEqual(done.value(L25B), 4340)
        _assert_25b_published(self, done)

    def test_every_family_complete_joint(self) -> None:
        done = _run(_all_families(closed=ALL, joint=True), "complete.joint")
        self.assertEqual(done.value(L25B), 4340)
        _assert_25b_published(self, done)

    def test_closed_empty(self) -> None:
        done = _run(_no_withholding(), "closed-empty")
        self.assertEqual(done.value(L25B), 0)

    def test_closed_over_a_statement_with_no_box_4_answer(self) -> None:
        # A closed family still has to pair each statement with its box 4.
        # No answer is not zero: line 25b names the missing box 4 fact.
        done = _run(_family_return("g", 1, [None], "head"), "g.blank")
        self.assertNotIn(L25B, done.values)
        row = done.root("form1040-line25b")
        self.assertEqual(row["code"], "DEPENDENCY_ABSENT")
        self.assertEqual(list(row["missing"]), [G_B4])


class W2BoxTwoClosure(unittest.TestCase):
    """Form W-2 box 2 blocks on its own closure."""

    def test_unanswered_box_2_closure_blocks_line_25a(self) -> None:
        done = _run(
            _strip_closure(_no_withholding(), "tax.us.2025.w2-box2.source-closure"),
            "w2.unanswered",
        )
        self.assertNotIn(L25A, done.values)
        row = done.root("form1040-line25a")
        self.assertEqual(row["code"], "SOURCE_SET_UNCLOSED")
        self.assertEqual(list(row["missing"]), ["tax.us.2025.w2-box2"])

    def test_answered_box_2_publishes_line_25a(self) -> None:
        done = _run(_no_withholding(), "w2.answered")
        self.assertEqual(done.value(L25A), 4500)


if __name__ == "__main__":
    unittest.main()
