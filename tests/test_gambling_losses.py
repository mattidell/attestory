"""Gambling losses and Schedule A line 16 on the current core."""

from __future__ import annotations

import unittest
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from packages.tax.loader import domain_package_companion_declarations
from tests import core_v1, test_w2g_gambling as w2g
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.helpers import current_core_returns as c

P = c.P
ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.live

LINE16 = P + "schedule-a.line16"
TOTAL = P + "schedule-a.total"
LINE12E = P + "deductions.line-12e"
AGI = P + "income.agi"
TAXABLE = P + "income.taxable-income"
TAX = P + "tax.line24-total-tax"
REFUND = P + "payments.line35a-refunded"
OWED = P + "payments.line37-amount-owed"
LOSSES_SUBTOTAL = P + "gambling.losses-subtotal"
WINNINGS = P + "gambling.b1-winnings-subtotal"
SCHEDULE_A = P + "scheduleA.disposition"


def _num(run: c.CurrentRun, symbol: str) -> str | None:
    value = run.value(symbol)
    return None if value is None else format(value.normalize(), "f")


def _expect(case: unittest.TestCase, run: c.CurrentRun, **want: str) -> None:
    names = {"l16": LINE16, "total": TOTAL, "l12e": LINE12E, "agi": AGI, "taxable": TAXABLE, "tax": TAX, "refund": REFUND, "owed": OWED}
    for key, expected in want.items():
        case.assertEqual(_num(run, names[key]), expected, (key, expected))


def _roots(run: c.CurrentRun) -> dict[str, tuple[str, list[str]]]:
    return {str(r["artifact_id"]).replace(P, ""): (str(r.get("code")), [str(m) for m in r.get("missing", [])]) for r in run.blocked}


def _w2g(statements: list[tuple[float | None, float | None]], losses: list[float] | None, *, closure: str = "closed",
         itemizer: float | None = None, assertion: float | None = None) -> list[dict[str, object]]:
    """Record Form W-2G statements, losses, and the itemization route."""
    acts = w2g._w2g_return(statements)
    if itemizer is not None:
        acts = c.add_mortgage_itemizer(acts, itemizer)
    if assertion is not None:
        acts = c.add_itemized_assertion(acts, assertion)
    return c.add_gambling_losses(acts, losses or [], closure="never" if losses is None else closure)


def _run(acts: list[dict[str, object]], name: str) -> c.CurrentRun:
    return c.run_current_core(acts, f"demo.gl.{name}")


class EnteredTotalBesideAForm1098(unittest.TestCase):
    """The entered figure is a total, so the gambling losses are already in it."""

    def test_a_total_that_cannot_beat_the_standard_deduction_is_not_asked_about(self) -> None:
        # Interest of 5,000 and losses of 8,000 come to 13,000; the standard deduction is 15,750.
        for entered, line12e in ((13000.0, "15750"), (10000.0, "15750"), (15750.0, "15750"), (0.0, "15750"), (16000.0, None)):
            with self.subTest(entered=entered):
                run = _run(_w2g([(8000.0, 1920.0)], [8000.0], itemizer=5000.0, assertion=entered), f"entered-{int(entered)}")
                self.assertEqual(_num(run, LINE12E), line12e)


class GamblingLossesCases(unittest.TestCase):
    def test_w2g_with_no_losses_uses_the_standard_deduction(self) -> None:
        run = _run(_w2g([(6000.0, 1440.0)], []), "c0")
        _expect(self, run, l16="0", l12e="15750", agi="56000", taxable="40250", tax="4595", refund="1345")
        self.assertEqual(run.blocked_names(), set())

    def test_smaller_losses_leave_the_standard_deduction_in_place(self) -> None:
        run = _run(_w2g([(6000.0, 1440.0)], [2000.0]), "c1")
        _expect(self, run, l16="2000", l12e="15750", agi="56000", taxable="40250", tax="4595", refund="1345")
        self.assertEqual(run.blocked_names(), set())
        self.assertNotIn(SCHEDULE_A, run.pubs)

    def test_case_2_losses_alone_decide_to_itemize(self) -> None:
        acts = c.declare_no_other_line16(_w2g([(20000.0, 4800.0)], [20000.0]))
        run = _run(acts, "c2")
        _expect(self, run, l16="20000", total="20000", l12e="20000", agi="70000", taxable="50000", tax="5920", refund="3380")
        self.assertEqual(run.blocked_names(), set())
        self.assertTrue(run.pubs[SCHEDULE_A]["value"]["required"])
        # The same winnings without the losses stay on the standard deduction.
        base = _run(_w2g([(20000.0, 4800.0)], []), "c2.base")
        _expect(self, base, l12e="15750", taxable="54250", tax="6855", refund="2445")

    def test_case_3_itemizer_with_losses_below_winnings(self) -> None:
        acts = c.declare_no_other_line16(_w2g([(6000.0, 1440.0)], [2000.0], itemizer=20000.0))
        run = _run(acts, "c3")
        _expect(self, run, l16="2000", total="22000", l12e="22000", taxable="34000", tax="3845", refund="2095")
        self.assertEqual(run.blocked_names(), set())
        value = run.pubs[SCHEDULE_A]["value"]
        self.assertTrue(value["required"])
        self.assertEqual(Decimal(str(value["triggers"][0]["value"])), 6250)
        control = _run(c.declare_no_other_line16(_w2g([(6000.0, 1440.0)], [], itemizer=20000.0)), "c3.base")
        _expect(self, control, l12e="20000", taxable="36000", tax="4085", refund="1855")

    def test_case_4_losses_above_winnings_are_limited(self) -> None:
        for losses in ([9000.0], [4000.0, 5000.0]):
            acts = c.declare_no_other_line16(_w2g([(6000.0, 1440.0)], losses, itemizer=20000.0))
            run = _run(acts, f"c4.{len(losses)}")
            _expect(self, run, l16="6000", total="26000", l12e="26000", taxable="30000", tax="3365", refund="2575")
            self.assertEqual(run.blocked_names(), set())
            # The part of the losses that does not count is the two published symbols' difference.
            self.assertEqual(run.value(LOSSES_SUBTOTAL) - run.value(LINE16), 3000)  # type: ignore[operator]

    def test_case_4b_losses_equal_to_winnings(self) -> None:
        run = _run(c.declare_no_other_line16(_w2g([(6000.0, 1440.0)], [6000.0], itemizer=20000.0)), "c4b")
        _expect(self, run, l16="6000", l12e="26000")

    def test_case_5_losses_with_no_winnings_count_as_zero(self) -> None:
        acts = c.declare_no_other_line16(c.add_gambling_losses(c.add_mortgage_itemizer(c.base_return(), 20000.0), [2000.0]))
        run = _run(acts, "c5")
        _expect(self, run, l16="0", total="20000", l12e="20000", taxable="30000", tax="3365", refund="1135")
        self.assertEqual(run.blocked_names(), set())
        std = _run(c.add_gambling_losses(c.base_return(), [2000.0]), "c5b")
        _expect(self, std, l16="0", l12e="15750", taxable="34250", tax="3875", refund="625")

    def test_case_6_an_unconfirmed_losses_family_is_unresolved_not_zero(self) -> None:
        for mode in ("never", "stale"):
            losses = [2000.0] if mode == "never" else [1000.0, 1000.0]
            run = _run(_w2g([(6000.0, 1440.0)], losses, closure=mode), f"c6.{mode}")
            code, missing = _roots(run)["rule.gambling-losses-subtotal"]
            self.assertEqual(code, "SOURCE_SET_UNCLOSED")
            self.assertEqual(_roots(run)["rule.schedule-a-line16"][0], "DEPENDENCY_ABSENT")
            self.assertEqual(missing, [P + "gambling.losses"])
            for symbol in (LINE16, LOSSES_SUBTOTAL, TOTAL, LINE12E, TAXABLE, TAX, REFUND):
                self.assertNotIn(symbol, run.pubs, (mode, symbol))
            self.assertEqual(_num(run, AGI), "56000")

    def test_a_w2g_return_that_never_answered_the_losses_question_stops_at_line_12e(self) -> None:
        run = _run(_w2g([(6000.0, 1440.0)], None), "d1")
        for symbol in (LINE16, LINE12E, TAXABLE, REFUND):
            self.assertNotIn(symbol, run.pubs, symbol)
        self.assertEqual(_num(run, AGI), "56000")

    def test_case_7_the_tie_goes_to_the_standard_deduction(self) -> None:
        run = _run(c.declare_no_other_line16(_w2g([(20000.0, 4800.0)], [15750.0])), "c7")
        _expect(self, run, l16="15750", total="15750", l12e="15750", taxable="54250", tax="6855", refund="2445")
        self.assertNotIn(SCHEDULE_A, run.pubs)

    def test_d2_a_hand_entered_total_and_line_16_are_refused_by_name(self) -> None:
        run = _run(_w2g([(6000.0, 1440.0)], [2000.0], assertion=20000.0), "d2")
        # The row keeps ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES. The reason stays in the rule's notes.
        code, _ = _roots(run)["rule.form1040-line12e"]
        self.assertEqual(code, "ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES")
        self.assertIn("ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES", core_v1.content_path("rule.form1040-line12e.json").read_text())
        for symbol in (LINE12E, TAXABLE, REFUND):
            self.assertNotIn(symbol, run.pubs, symbol)
        # Either alone is fine: the total with no losses, and losses with no total (case 2).
        alone = _run(_w2g([(6000.0, 1440.0)], [], assertion=20000.0), "d2.alone")
        _expect(self, alone, l12e="20000", taxable="36000", refund="1855")
        no_losses_above = _run(_w2g([(6000.0, 1440.0)], [2000.0], assertion=0.0), "d2.zero")
        _expect(self, no_losses_above, l12e="15750")

    def test_other_line16_amounts_keep_schedule_a_incomplete(self) -> None:
        itemizer = c.add_mortgage_itemizer(c.base_return(), 20000.0)
        complete = _run(c.declare_no_other_line16(itemizer), "complete")
        self.assertTrue(complete.pubs[SCHEDULE_A]["value"]["required"])
        held = _run(c.declare_no_other_line16(itemizer, "no"), "other-line16")
        self.assertIn(("rule.attachment.schedule-a", "COMPLETENESS_VALUE_VIOLATION"), held.blocked_names())


class GamblingLossAdmission(unittest.TestCase):
    def test_a_recorded_loss_requires_a_supporting_adoption(self) -> None:
        from packages.kernel.findings import FindingModelError, project

        registry = w2g_registry()
        acts = _finish(_w2g([(6000.0, 1440.0)], [2000.0]), note="demo.gl.current-adoption")
        unadopted = [act for act in acts if act["kind"] != "package-adoption"]
        with self.assertRaisesRegex(FindingModelError, "companion presence violated"):
            project(tuple(unadopted), registry)
        project(tuple(acts), registry)

    def test_the_witness_is_not_a_registered_fact_type_anywhere(self) -> None:
        from packages.tax.loader import GAMBLING_LOSS_UNREAD_WITNESS
        for root in (ROOT / "packages/content", ROOT / "packages/schemas"):
            for path in root.rglob("*.json"):
                self.assertNotIn(GAMBLING_LOSS_UNREAD_WITNESS, path.read_text("utf-8"), str(path))


def w2g_registry() -> Any:
    from packages.derivation.loader import DerivationSchemas
    from packages.tax.loader import (
        install_domain_companion_equalities,
        install_domain_companion_presence,
        install_domain_declaration_signal_contradictions,
    )

    registry = DerivationSchemas().registry
    install_domain_companion_presence(registry)
    install_domain_companion_equalities(registry)
    install_domain_declaration_signal_contradictions(registry)
    return registry


class ClosureRegression(unittest.TestCase):
    def test_the_losses_collect_is_guarded_at_its_own_site(self) -> None:
        from tools.collect_closure_survey import survey

        guarded = {e["source_set"]: e["guard"] for e in survey(core_v1.PACKAGE)["collects_guarded_at_their_own_site"]}
        self.assertEqual(guarded.get(P + "gambling.losses"), "enclosing when")

    def test_current_companion_declaration_admits_gambling_loss(self) -> None:
        declarations = domain_package_companion_declarations()
        pairs = declarations[(core_v1.PACKAGE_ID, core_v1.PACKAGE_VERSION)]["presence_pairs"]
        self.assertIn(P + "gambling.loss", pairs)
        self.assertIsNone(pairs[P + "gambling.loss"])


if __name__ == "__main__":
    unittest.main()
