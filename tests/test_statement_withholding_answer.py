"""Current Form 1040 line 25b requires a withholding answer for each statement."""

from __future__ import annotations

import copy
import json
import unittest
from decimal import Decimal
from functools import lru_cache, partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Callable

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from tests import core_v1, test_w2g_gambling as w2g
from tests.helpers import current_core_returns as c
from tests.test_form_1099_k_income import _handover
from tests.test_form_1099_withholding import (
    DIV_B4_FAMILY,
    G_B4_FAMILY,
    INT_B4_FAMILY,
    IRA_B4_FAMILY,
    SSA_B6_FAMILY,
    YEAR,
    _base,
    _dividends,
    _interest,
    _introduce,
    _retirements,
    _social_security,
    _social_security_withholding,
    _transition,
    _unemployment,
    _unemployment_withholding,
)
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.test_withholding_closure import _horizons, _set_closure

ROOT = Path(__file__).resolve().parents[1]
CONTENT = c.CONTENT
RELEASE_DIR = c.RELEASE_DIR
P = c.P
CORE = "tax.us.2025.package.core-calculations"


L24, L25A, L25B = P + "tax.line24-total-tax", P + "payments.line25a", P + "payments.line25b"
L25D, L33, L35A, L37 = P + "payments.line25d", P + "payments.line33", P + "payments.line35a-refunded", P + "payments.line37-amount-owed"
LINES = (L24, L25A, L25B, L25D, L33, L35A, L37)
BEHIND = (L25D, L33, L35A, L37)

# family -> (box 4 / box 6 family, its fact, amounts of the two statements, hand line 24 with one statement)
FACTS = {
    "int": P + "f1099int.box4-withholding",
    "div": P + "f1099div.box4-withholding",
    "ira": P + "f1099r.ira-box4-withholding",
    "g": P + "f1099g.box4-withholding",
    "ssa": P + "ssa1099.box6-voluntary-withholding",
}
SECOND = {  # the second statement's family and identity keys, as the builders record it
    "int": (INT_B4_FAMILY, (("payer", "demo.fw.int.payer.1"), ("statement", "demo.fw.int.stmt.1"))),
    "div": (DIV_B4_FAMILY, (("payer", "demo.fw.div.payer.1"), ("statement", "demo.fw.div.stmt.1"))),
    "ira": (IRA_B4_FAMILY, (("payer", "demo.fw.r.payer.1"), ("statement", "demo.fw.r.stmt.1"))),
    "g": (G_B4_FAMILY, (("payer", "demo.fw.g.payer.1"), ("statement", "demo.fw.g.stmt.1"))),
    "ssa": (SSA_B6_FAMILY, (("statement", "demo.fw.ssa.stmt.1"),)),
}
FIRST_AMOUNT = {"int": 50.0, "div": 40.0, "ira": 1200.0, "g": 600.0, "ssa": 800.0}


class Run:
    def __init__(self, pubs: dict[str, dict[str, Any]], dispositions: list[dict[str, Any]], model: dict[str, Any]) -> None:
        self.pubs, self.dispositions, self.model = pubs, dispositions, model

    def value(self, symbol: str) -> Decimal | None:
        return Decimal(str(self.pubs[symbol]["value"])) if symbol in self.pubs else None

    def lines(self) -> dict[str, Decimal | None]:
        return {s: self.value(s) for s in LINES}

    def net(self) -> Decimal:
        """Refund minus amount owed."""
        return (self.value(L35A) or Decimal(0)) - (self.value(L37) or Decimal(0))

    def row(self, token: str) -> dict[str, Any]:
        return next(r for r in self.dispositions if str(r.get("artifact_id", "")).endswith("rule." + token))

    def roots(self) -> list[tuple[str, str, tuple[str, ...]]]:
        return sorted(
            (str(r["artifact_id"]).replace(P + "rule.", ""), str(r["code"]), tuple(str(m).replace(P, "") for m in r.get("missing", [])))
            for r in self.dispositions if r.get("disposition") == "blocked" and r.get("code") != "DEPENDENCY_ABSENT")


def run(acts: list[dict[str, object]], name: str, core: str = "v1") -> Run:
    surface = core_v1.SURFACE
    finished = _handover(_finish(copy.deepcopy(acts), note=name), surface=surface, reconfirm=True)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"), repo_root=ROOT, authoritative_acts=finished,
            workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": YEAR},
            scope_user=c.USER, request={"schema": "run-request.v1"}, run_id=name, governance_pins=[],
            surface=surface, output_name="out.json")
        assert outcome.refusal is None, f"{name} refused: {outcome.refusal}"
        assert outcome.output_path is not None and outcome.presentation_path is not None
        pubs = {str(p.finding["symbol"]): p.finding for p in outcome.publications or ()}
        report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
        model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
    return Run(pubs, list(report.get("dispositions", [])), model)


# --- returns ---------------------------------------------------------------------------------


def family_return(key: str, n: int, amounts: list[float | None], *, joint: bool = False) -> list[dict[str, object]]:
    """``n`` statements of one family (each with its income box), box 4 / box 6 amounts as given (None
    records no amount), the family's closure attested at its horizon, every other withholding family
    closed empty."""
    acts = _base(wages=80000.0 if joint else 50000.0, w2_withheld=7000.0 if joint else 4500.0, joint=joint)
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
    acts = _set_closure(acts, key, "head")
    w2g._w2g(acts, [])
    return acts


def answer_second(acts: list[dict[str, object]], key: str, amount: float, *, reclose: bool) -> list[dict[str, object]]:
    """The second statement's answer recorded afterwards, on the current core. It is a
    member-transition, so the family's closure is behind its horizon until it is attested again."""
    family, keys = SECOND[key]
    out = copy.deepcopy(acts)
    head = _horizons(out, family)[-1]
    _transition(out, (family, "v1"), head, "demo.swa.adopt.h", "demo.swa.adopt.box4", FACTS[key], keys, amount)
    return _set_closure(out, key, "head") if reclose else out


def surplus_answer_return() -> list[dict[str, object]]:
    """Two 1099-INT statements, both answered, plus a third box 4 answer on a statement with no box 1."""
    acts = family_return("int", 2, [50.0, 30.0])
    keys = (("payer", "demo.swa.x.payer"), ("statement", "demo.swa.x.stmt"))
    _introduce(acts, "demo.swa.x.payer", "tax.us.interest-payer")
    _introduce(acts, "demo.swa.x.stmt", "tax.us.1099int-statement")
    _transition(acts, (INT_B4_FAMILY, "v1"), _horizons(acts, INT_B4_FAMILY)[-1], "demo.swa.x.h", "demo.swa.x.box4",
                FACTS["int"], keys, 7.0)
    return _set_closure(acts, "int", "head")


def _adopted(key: str, reclose: bool) -> list[dict[str, object]]:
    return answer_second(family_return(key, 2, [FIRST_AMOUNT[key], None]), key, 0.0, reclose=reclose)


@lru_cache(maxsize=None)
def cached(case: str, core: str = "v1") -> Run:
    return run(BUILDERS[case](), f"demo.swa.{case}.{core}", core)


BUILDERS: dict[str, Callable[[], list[dict[str, object]]]] = {
    **{f"{k}.one-unanswered": partial(family_return, k, 1, [None]) for k in FACTS},
    **{f"{k}.one-zero": partial(family_return, k, 1, [0.0]) for k in FACTS},
    **{f"{k}.two-second-unanswered": partial(family_return, k, 2, [FIRST_AMOUNT[k], None]) for k in FACTS},
    **{f"{k}.two-second-zero": partial(family_return, k, 2, [FIRST_AMOUNT[k], 0.0]) for k in FACTS},
    **{f"{k}.adopt-no-reclose": partial(_adopted, k, False) for k in FACTS},
    **{f"{k}.adopt-reclosed": partial(_adopted, k, True) for k in FACTS},
    "g.two-second-400": lambda: family_return("g", 2, [600.0, 400.0]),
    "int.joint-second-unanswered": lambda: family_return("int", 2, [50.0, None], joint=True),
    "int.joint-second-zero": lambda: family_return("int", 2, [50.0, 0.0], joint=True),
    "int.joint-second-30": lambda: family_return("int", 2, [50.0, 30.0], joint=True),
    "none": lambda: _no_withholding(),
    "surplus": surplus_answer_return,
}


def _no_withholding() -> list[dict[str, object]]:
    acts = _base(wages=50000.0, w2_withheld=4500.0)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    w2g._w2g(acts, [])
    return acts


def assert_blocks_at_25b(test: unittest.TestCase, result: Run, key: str) -> None:
    row = result.row("form1040-line25b")
    test.assertEqual((row["disposition"], row["code"]), ("blocked", "DEPENDENCY_ABSENT"))
    test.assertEqual(list(row["missing"]), [FACTS[key]])
    test.assertNotIn(L25B, result.pubs)
    for symbol in BEHIND:
        test.assertNotIn(symbol, result.pubs, symbol)
    for symbol in (L24, L25A):
        test.assertIn(symbol, result.pubs, symbol)


class StatementWithoutItsAnswerBlocks(unittest.TestCase):
    def test_each_family_requires_a_withholding_answer(self) -> None:
        for key in FACTS:
            with self.subTest(family=key):
                unanswered = cached(f"{key}.one-unanswered")
                zero = cached(f"{key}.one-zero")
                assert_blocks_at_25b(self, unanswered, key)
                self.assertEqual(unanswered.value(L24), zero.value(L24))
                self.assertEqual(unanswered.value(L25A), zero.value(L25A))

    def test_a_zero_answer_publishes_zero_withholding(self) -> None:
        for key in FACTS:
            with self.subTest(family=key):
                result = cached(f"{key}.one-zero")
                self.assertEqual(result.value(L25B), 0)
                self.assertEqual(result.value(L33), 4500)
                self.assertEqual(result.net(), Decimal(4500) - Decimal(result.pubs[L24]["value"]))

    def test_two_statements_one_unanswered(self) -> None:
        for key in FACTS:
            with self.subTest(family=key):
                assert_blocks_at_25b(self, cached(f"{key}.two-second-unanswered"), key)
                self.assertEqual(cached(f"{key}.two-second-zero").value(L25B), FIRST_AMOUNT[key])

    def test_two_forms_1099_g_sum_the_answered_withholding(self) -> None:
        assert_blocks_at_25b(self, cached("g.two-second-unanswered"), "g")
        answered = cached("g.two-second-400")
        self.assertEqual((answered.value(L25B), answered.value(L33)), (Decimal(1000), Decimal(5500)))
        self.assertEqual(answered.net(), Decimal(5500) - Decimal(answered.pubs[L24]["value"]))

    def test_joint_return_with_one_statement_unanswered(self) -> None:
        assert_blocks_at_25b(self, cached("int.joint-second-unanswered"), "int")
        zero = cached("int.joint-second-zero")
        full = cached("int.joint-second-30")
        self.assertEqual((zero.value(L25B), full.value(L25B)), (Decimal(50), Decimal(80)))
        self.assertEqual(full.net() - zero.net(), 30)

    def test_closed_empty_form_1099_families_publish_zero(self) -> None:
        result = cached("none")
        self.assertEqual((result.value(L25B), result.value(L33)), (Decimal(0), Decimal(4500)))
        self.assertEqual(result.net(), Decimal(4500) - Decimal(result.pubs[L24]["value"]))

    def test_surplus_withholding_answer_counts_once(self) -> None:
        self.assertEqual(cached("surplus").value(L25B), Decimal(87))

    def test_the_first_short_family_is_named(self) -> None:
        result = run(family_return("int", 2, [50.0, None]), "demo.swa.order")
        self.assertEqual(list(result.row("form1040-line25b")["missing"]), [FACTS["int"]])


class AnswerAndReclosure(unittest.TestCase):
    def test_the_amount_answer_requires_fresh_closure(self) -> None:
        for key in FACTS:
            with self.subTest(family=key):
                assert_blocks_at_25b(self, cached(f"{key}.two-second-unanswered"), key)
                stale = cached(f"{key}.adopt-no-reclose")
                row = stale.row("form1040-line25b")
                self.assertEqual((row["code"], list(row["missing"])), ("SOURCE_SET_UNCLOSED", [_set_of(key)]))
                self.assertNotIn(L25B, stale.pubs)
                done = cached(f"{key}.adopt-reclosed")
                self.assertEqual(done.lines(), cached(f"{key}.two-second-zero").lines())


def _set_of(key: str) -> str:
    return P + {"int": "f1099int.b4", "div": "f1099div.b4", "ira": "f1099r.box4", "g": "f1099g.b4", "ssa": "ssa1099.b6"}[key]


class ExplanationOfTheBlock(unittest.TestCase):
    """The current presentation traces the missing withholding answer."""

    def test_the_disposition_and_page_name_the_missing_withholding(self) -> None:
        model = cached("g.two-second-unanswered").model
        record = model["dispositionNodes"][L25B]["records"][0]
        self.assertEqual((record["disposition"], record["code"], record["missing"]), ("blocked", "DEPENDENCY_ABSENT", [FACTS["g"]]))
        self.assertIn(core_v1.PACKAGE_VERSION, {pin["version"] for pin in record["pins"]
                                                      if pin["role"] == "adoption"})
        section = next(s for s in model["sections"] if s["id"] == "line-25b")
        self.assertEqual(section["resolved"]["disposition"], "blocked")
        self.assertIn("an input it needs is missing or not yet closed",
                      section["field"]["dispositions"]["blocked"]["explain"])
        self.assertTrue(any("Form 1099-G" in reason["sentence"] for reason in section["resolved"]["reasons"]))


if __name__ == "__main__":
    unittest.main()
