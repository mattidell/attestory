"""Current cent-bearing subtotals, rounded return lines, and attachment tie-outs."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast
import unittest

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.runner import ITEMIZATION_TIE_OUT_VIOLATION
from packages.kernel.findings import FindingModelError
from tests import core_v1
from tests import test_collect_closure as cc
from tests import test_w2g_gambling as w2g
from tests.test_attachment_closure import _add_member_with_companion
from tests.test_form_1099_k_income import _handover
from tests.test_statement_withholding_answer import family_return
from tests.test_sale_explanation_wording_v107_live import _load as _load_sale_harness
from tools.sale_amounts_migration import act_finding
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.helpers import current_core_returns as ccr
from tests.test_withholding_closure import _strip_closure

ROOT = Path(__file__).resolve().parents[1]


P = "tax.us.2025."
USER = "demo.user.filer-1"
YEAR = "2025"
pytestmark = pytest.mark.live

AGI = P + "income.agi"
TAXABLE = P + "income.taxable-income"
TAX = P + "tax.line24-total-tax"
REFUND = P + "payments.line35a-refunded"
LINE7 = P + "schedule1.line7-unemployment"
LINE8B = P + "schedule1.line8b-gambling"
LINE21 = P + "schedule1.line21-sli-deduction"
SCHEDULE1_DISPOSITION = P + "schedule1.disposition"
F1099G_SUBTOTAL = P + "unemployment.box1-subtotal"
W2G_SUBTOTAL = P + "gambling.b1-winnings-subtotal"
SLI_SUBTOTAL = P + "sli-worksheet.line1-total-interest-paid-subtotal"
SCHEDULE_D_DISPOSITION = P + "schedule-d.disposition"
SCHEDULE_B_DISPOSITION = P + "scheduleb.disposition"
LINE13 = P + "schedule-d.line-13"
LINE15 = P + "schedule-d.line-15"
LINE3B = P + "dividends.ordinary-total"
D2A_SUBTOTAL = P + "dividends.2a-subtotal"
D1A_SUBTOTAL = P + "dividends.1a-subtotal"
PREFERENTIAL_BASE = P + "capital-gains.selected-preferential-base"


@dataclass
class IRun:
    pubs: dict[str, dict[str, Any]]
    blocked: list[dict[str, Any]]
    held: list[dict[str, Any]] = field(default_factory=list)

    def value(self, symbol: str) -> Decimal | None:
        return Decimal(str(self.pubs[symbol]["value"])) if symbol in self.pubs else None

    def values(self) -> dict[str, str]:
        """Every published value, by symbol, numbers normalised (a subtotal that no longer rounds
        prints 200.0 where the rounded one printed 200; the amounts are equal)."""
        return {s: json.dumps(_numeric(f["value"]), sort_keys=True) for s, f in sorted(self.pubs.items())}

    def blocked_codes(self) -> set[tuple[str, str]]:
        return {(str(r.get("artifact_id", "")).replace(P, ""), str(r.get("code"))) for r in self.blocked}

    def itemization(self, subtotal_symbol: str, disposition: str = SCHEDULE1_DISPOSITION) -> dict[str, Any]:
        value = self.pubs[disposition]["value"]
        for part in value["itemizations"]:
            for row_set in part["row_sets"]:
                if row_set["subtotal"]["symbol"] == subtotal_symbol:
                    return {"row_sum": Decimal(str(row_set["row_sum"])), "subtotal": Decimal(str(row_set["subtotal"]["value"])), "part": part}
        raise AssertionError(subtotal_symbol)


def _run(acts: list[dict[str, object]], run_id: str) -> IRun:
    """Runs the return; a base "none" declaration that a recorded member contradicts is withdrawn first
    (as a filer withdraws it by recording the member), once per contradicted declaration."""
    for _ in range(5):
        try:
            return _run_once(acts, run_id)
        except FindingModelError as exc:
            found = re.search(r"contradiction: (\S+) is currently", str(exc))
            if not found:
                raise
            acts = _strip_closure(acts, found.group(1))
    raise AssertionError("too many declaration withdrawals")


def _run_once(acts: list[dict[str, object]], run_id: str) -> IRun:
    surface = core_v1.SURFACE
    finished = _finish(copy.deepcopy(acts), note=run_id)
    finished = _handover(finished, surface=surface, reconfirm=True)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": YEAR},
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=surface,
            output_name="out.json",
        )
        if outcome.refusal is not None:
            raise AssertionError(f"{run_id} refused: {outcome.refusal.reason} {outcome.refusal.detail}")
        pubs = {str(p.finding["symbol"]): p.finding for p in outcome.publications or ()}
        blocked: list[dict[str, Any]] = []
        held: list[dict[str, Any]] = []
        if outcome.output_path is not None:
            report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
            blocked = [r for r in report.get("dispositions", []) if r.get("disposition") == "blocked"]
            held = [r for r in report.get("dispositions", []) if r.get("disposition") not in ("blocked", "published")]
    return IRun(pubs, blocked, held)


def _numeric(node: Any) -> Any:
    """The same JSON with every number (or numeric string) normalised, so 200 and 200.0 compare equal."""
    if isinstance(node, dict):
        return {k: _numeric(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_numeric(v) for v in node]
    if isinstance(node, bool) or node is None:
        return node
    if isinstance(node, (int, float)) or (isinstance(node, str) and node[:1] in "-0123456789"):
        try:
            return format(Decimal(str(node)).normalize(), "f")
        except ArithmeticError:
            return node
    return node


def _members(family: str, amounts: list[float], tag: str, *, base: list[dict[str, object]] | None = None,
             companion: str | None = None) -> list[dict[str, object]]:
    """The base return plus one member per amount of ``family``, the family closed after the last."""
    acts = base if base is not None else w2g._w2g_return([])
    for i, amount in enumerate(amounts):
        if companion is not None:
            acts = _add_member_with_companion(acts, P + family, amount, tag=f"{tag}{i}", companion=P + companion)
        else:
            acts = cc._add_member(acts, P + family, amount, close=i == len(amounts) - 1, tag=f"{tag}{i}")
    return acts


def _tie_out_blocked(run: IRun, attachment: str) -> bool:
    return (f"rule.attachment.{attachment}", ITEMIZATION_TIE_OUT_VIOLATION) in run.blocked_codes()


def _f1099g(cents: bool) -> list[dict[str, object]]:
    acts = family_return("g", 2, [0.0, 0.0])
    for act in acts:
        finding = act_finding(cast(dict[str, Any], act))
        if str(finding.get("id", "")).startswith("demo.fw.g.box1."):
            finding["value"] = 100.40 if cents else 100.0
    return acts


def _w2g_statements(cents: bool) -> list[dict[str, object]]:
    return w2g._w2g_return([(100.40, None), (100.40, None)] if cents else [(100.0, None), (100.0, None)])


class Track1Schedule1(unittest.TestCase):
    def test_f1099g_cents_publish_tied_out_schedule1(self) -> None:
        new = _run(_f1099g(True), "g")
        self.assertFalse(_tie_out_blocked(new, "schedule-1"), new.blocked_codes())
        self.assertIn(SCHEDULE1_DISPOSITION, new.pubs)
        rows = new.itemization(F1099G_SUBTOTAL)
        self.assertEqual(rows["row_sum"], Decimal("200.80"))
        self.assertEqual(rows["subtotal"], Decimal("200.80"))
        # The subtotal carries cents and the line rounds it once (P0 t1).
        self.assertEqual(new.value(F1099G_SUBTOTAL), Decimal("200.8"))
        self.assertEqual(new.value(LINE7), Decimal("201"))
        self.assertEqual(new.value(AGI), Decimal("50201"))
        self.assertEqual(new.value(TAXABLE), Decimal("34451"))
        self.assertEqual(new.value(TAX), Decimal("3899"))
        payments = new.value(P + "payments.line25d")
        tax = new.value(TAX)
        assert payments is not None and tax is not None
        self.assertEqual(new.value(REFUND), payments - tax)

    def test_w2g_cents_publish_tied_out_schedule1(self) -> None:
        new = _run(ccr.add_gambling_losses(_w2g_statements(True), []), "w")
        self.assertFalse(_tie_out_blocked(new, "schedule-1"), new.blocked_codes())
        self.assertIn(SCHEDULE1_DISPOSITION, new.pubs)
        rows = new.itemization(W2G_SUBTOTAL)
        self.assertEqual((rows["row_sum"], rows["subtotal"]), (Decimal("200.80"), Decimal("200.80")))
        self.assertEqual(new.value(W2G_SUBTOTAL), Decimal("200.8"))
        self.assertEqual(new.value(LINE8B), Decimal("201"))
        self.assertEqual(new.value(TAXABLE), Decimal("34451"))
        payments = new.value(P + "payments.line25d")
        tax = new.value(TAX)
        assert payments is not None and tax is not None
        self.assertEqual(new.value(REFUND), payments - tax)

    def test_whole_dollar_returns_tie_out(self) -> None:
        for name, acts in (("g", _f1099g(False)), ("w", _w2g_statements(False))):
            new = _run(ccr.add_gambling_losses(acts, []), name + "whole")
            self.assertFalse(_tie_out_blocked(new, "schedule-1"))
            self.assertIn(SCHEDULE1_DISPOSITION, new.pubs)
            self.assertEqual(new.value(AGI), Decimal("50200" if name in {"g", "w", "d2a"} else "51600"))

    def test_the_explanation_shows_the_subtotal_with_cents_and_the_line_rounded(self) -> None:
        run = _run(_f1099g(True), "demo.ic.explain")
        line = run.pubs[LINE7]
        by_id = {str(f["id"]): f for f in run.pubs.values()}
        inputs = [by_id[str(p["id"])] for p in line["pins"] if p["role"] == "input" and str(p["id"]) in by_id]
        # The line's lineage reaches the subtotal finding, which carries the cents ...
        subtotal = next(f for f in inputs if f["symbol"] == F1099G_SUBTOTAL)
        self.assertEqual(Decimal(str(subtotal["value"])), Decimal("200.80"))
        # ... and the line, produced by the rounding operation, is the whole-dollar figure.
        self.assertEqual(str(line["value"]), "201")
        self.assertIn(("operation-semantics", "round"), {(str(p["role"]), str(p["id"])) for p in line["pins"]})

    def test_the_sli_line_one_subtotal_stops_rounding_and_the_worksheet_rounds_what_qualifies(self) -> None:
        """Form 1098-E: the worksheet's line 1 entry is the rounded subtotal (structure; see the handoff)."""
        subtotal = _load("rule.sli-worksheet-line1-subtotal.json")
        self.assertEqual(subtotal["value"]["op"], "add")
        self.assertEqual((subtotal["pins"], subtotal["requires"]), ([], []))
        worksheet = _load("rule.sli-worksheet.json")
        qualified = {"op": "add", "args": [{
            "op": "collect", "name": P + "sli.statement-qualified-interest", "source_set": P + "f1098e.1"}]}
        rounded: list[Any] = []
        bare: list[Any] = []

        def walk(node: Any, parent: Any) -> None:
            if node == qualified:
                (rounded if isinstance(parent, dict) and parent.get("op") == "round" else bare).append(node)
            elif isinstance(node, (dict, list)):
                for child in node.values() if isinstance(node, dict) else node:
                    walk(child, node)

        walk(worksheet, None)
        self.assertEqual((len(rounded), bare), (4, []))


def _dividends_2a(amounts: list[float]) -> list[dict[str, object]]:
    """Box 2a distributions, with a closed Form 1099-B family beside them so Schedule D attaches."""
    sale = {
        "proceeds": 1000, "basis": 1000, "covered_security": "yes", "basis_reported_to_irs": "yes",
        "long_term": "no", "box_1f_market_discount": "no", "box_1g_wash_sale_adjustment": "no",
        "ordinary_indicated": "no", "qof_indicated": "no", "taxpayer_side_adjustment": "no",
        "collectibles_or_special_rate": "no",
    }
    base = cc._add_member(w2g._w2g_return([]), P + "f1099b.covered-st", cast(Any, sale), close=True, tag="trig")
    cc._answer(base, P + "capital-gain-distributions", "yes", "demo.ic.capital-gain-distributions")
    h, probe = _load_sale_harness()
    base = cast(list[dict[str, object]], probe.add_standard_answers(
        base, h.CURRENT, h, ccr, has_1099b=True, tag="itemization.cents",
    ))
    return _members("f1099div.2a", amounts, "d", base=base)


def _dividends_1a(amounts: list[float]) -> list[dict[str, object]]:
    return _members("f1099div.1a", amounts, "o")


class Track2ScheduleDAndLine3b(unittest.TestCase):
    def test_box_2a_cents_publish_tied_out_schedule_d(self) -> None:
        new = _run(_dividends_2a([100.40, 100.40]), "d2a")
        self.assertFalse(_tie_out_blocked(new, "schedule-d"), new.blocked_codes())
        self.assertIn(SCHEDULE_D_DISPOSITION, new.pubs)
        rows = new.itemization(D2A_SUBTOTAL, SCHEDULE_D_DISPOSITION)
        self.assertEqual((rows["row_sum"], rows["subtotal"]), (Decimal("200.80"), Decimal("200.80")))
        # P0 t4: the subtotal carries cents; line 13 is the rounded 201.
        self.assertEqual(new.value(D2A_SUBTOTAL), Decimal("200.8"))
        self.assertEqual(new.value(LINE13), Decimal("201"))
        # Line 15 adds the rounded line 13: it equals the whole-dollar return with 201 of distributions.
        whole = _run(_dividends_2a([100.0, 101.0]), "demo.ic.d2a.whole201")
        self.assertEqual(new.value(LINE15), whole.value(LINE15))
        self.assertEqual(new.value(PREFERENTIAL_BASE), whole.value(PREFERENTIAL_BASE))
        parts = [new.value(P + "schedule-d." + tail) for tail in ("line-14", "line-8b", "line-8a-gain")]
        self.assertNotIn(None, parts)
        self.assertEqual(new.value(LINE15), Decimal("201") + sum((p for p in parts if p is not None), Decimal(0)))

    def test_box_1a_cents_publish_tied_out_schedule_b(self) -> None:
        new = _run(_dividends_1a([800.40, 800.40]), "d1a")
        self.assertFalse(_tie_out_blocked(new, "schedule-b"), new.blocked_codes())
        self.assertIn(SCHEDULE_B_DISPOSITION, new.pubs)
        rows = new.itemization(D1A_SUBTOTAL, SCHEDULE_B_DISPOSITION)
        self.assertEqual((rows["row_sum"], rows["subtotal"]), (Decimal("1600.80"), Decimal("1600.80")))
        # P0 t3's dividend analogue: the subtotal carries cents, line 3b is the rounded 1,601 and total income adds it.
        self.assertEqual(new.value(D1A_SUBTOTAL), Decimal("1600.8"))
        self.assertEqual(new.value(LINE3B), Decimal("1601"))
        self.assertEqual(new.value(AGI), Decimal("51601"))

    def test_whole_dollar_returns_tie_out(self) -> None:
        for name, acts in (("d2a", _dividends_2a([100.0, 100.0])), ("d1a", _dividends_1a([800.0, 800.0]))):
            new = _run(acts, name + "whole")
            self.assertEqual(new.value(AGI), Decimal("50200" if name in {"g", "w", "d2a"} else "51600"))
            self.assertFalse(_tie_out_blocked(new, "schedule-d") or _tie_out_blocked(new, "schedule-b"))

    def test_the_explanation_shows_the_subtotal_with_cents_and_line_13_rounded(self) -> None:
        run = _run(_dividends_2a([100.40, 100.40]), "demo.ic.explain13")
        line = run.pubs[LINE13]
        by_id = {str(f["id"]): f for f in run.pubs.values()}
        inputs = [by_id[str(p["id"])] for p in line["pins"] if p["role"] == "input" and str(p["id"]) in by_id]
        subtotal = next(f for f in inputs if f["symbol"] == D2A_SUBTOTAL)
        self.assertEqual(Decimal(str(subtotal["value"])), Decimal("200.80"))
        self.assertEqual(str(line["value"]), "201")
        self.assertIn(("operation-semantics", "round"), {(str(p["role"]), str(p["id"])) for p in line["pins"]})

    def test_line_13_is_its_own_rule_and_its_readers_move_to_it(self) -> None:
        field = _load("schedule-d.line-13.form-field.json")
        self.assertEqual(field["binds_symbol"], LINE13)
        for name in ("rule.schedule-d-line15.json", "rule.selected-preferential-base.json"):
            text = json.dumps(_load(name))
            self.assertIn(LINE13, text)
            self.assertNotIn(D2A_SUBTOTAL, text)
        subtotals = (("rule.f1099div-2a-subtotal.json", "f1099div.2a"), ("rule.f1099div-1a-subtotal.json", "f1099div.1a"))
        for name, source_set in subtotals:
            rule = _load(name)
            self.assertEqual(rule["value"]["op"], "add")
            self.assertEqual(rule["pins"], [])
        # The box-2a guard is kept; box 1a waits only for a box with no main amount on its form.
        self.assertEqual(_load("rule.f1099div-1a-subtotal.json")["requires"], [P + "f1099div.boxes-on-forms"])
        self.assertEqual(_load("rule.f1099div-2a-subtotal.json")["when"], {"op": "require_closed", "source_set": P + "f1099div.2a"})
        self.assertEqual(_load("rule.form1040-line3b.json")["value"]["op"], "round")


class Track4OtherAddingLines(unittest.TestCase):
    """Lines 25b, 2a and Schedule 8812 line 21 add subtotals; they now add the cents and round once."""

    @staticmethod
    def _withholding(interest: float, dividends: float) -> list[dict[str, object]]:
        acts = cc._add_member(w2g._w2g_return([]), P + "f1099int.b1", 0.0, close=True, tag="i1")
        acts = cc._add_member(acts, P + "f1099int.b4", interest, close=True, tag="i4", form="i1")
        acts = cc._add_member(acts, P + "f1099div.1a", 0.0, close=True, tag="v1")
        return cc._add_member(acts, P + "f1099div.b4", dividends, close=True, tag="v4", form="v1")

    def test_line_25b_rounds_the_cents_sum_once(self) -> None:
        new = _run(self._withholding(100.40, 100.40), "d4")
        # P0 d4: 1099-INT box 4 100.40 + 1099-DIV box 4 100.40.
        self.assertEqual(new.value(P + "payments.line25b"), Decimal("201"))
        self.assertEqual(new.value(P + "payments.line25d"), Decimal("4701"))
        payments = new.value(P + "payments.line25d")
        tax = new.value(TAX)
        assert payments is not None and tax is not None
        self.assertEqual(new.value(REFUND), payments - tax)
        self.assertEqual(new.value(P + "interest.b4-withholding-subtotal"), Decimal("100.4"))
        self.assertEqual(new.value(P + "dividends.b4-withholding-subtotal"), Decimal("100.4"))

    def test_whole_dollar_withholding_sums(self) -> None:
        new = _run(self._withholding(100.0, 100.0), "d4whole")
        self.assertEqual(new.value(P + "payments.line25b"), Decimal("200"))

    def test_withholding_and_exempt_interest_subtotals_keep_cents(self) -> None:
        for name in ("f1099int-b4", "f1099div-b4", "f1099r-box4", "f1099g-b4", "ssa1099-b6", "f1099div-12", "f1099int-b8", "w2-box4", "w2-box6"):
            suffix = "total" if name.startswith("w2") else "subtotal"
            rule = _load(f"rule.{name}-{suffix}.json")
            self.assertNotIn("rounding.convention", rule["requires"], name)
            self.assertNotEqual(rule["value"]["op"], "round", name)

    def test_lines_2a_and_8812_line_21_round_the_sum_once(self) -> None:
        for name in ("rule.form1040-line2a.json", "rule.ctc-sch8812-line-21.json"):
            rule = _load(name)
            self.assertEqual(rule["value"]["op"], "round")
            self.assertEqual(rule["value"]["mode"], {"name": "rounding.convention", "op": "ref"})
            self.assertIn("rounding.convention", rule["requires"])


class Track4LinesDrivenLive(unittest.TestCase):
    """The checks ``test_lines_2a_and_8812_line_21_round_the_sum_once`` could only make on the rule bodies,
    and the Form 1098-E line 21 check, now run on the real coordinator over the current-core returns of
    ``tests/helpers/current_core_returns.py``. The structural check stays. Each hand value is the sum of
    the cents, rounded once: two amounts of 100.40 are 200.80, so 201 (rounding each first would give 200)."""

    def test_line_2a_over_two_box_8_amounts_rounds_the_sum_once(self) -> None:
        run = ccr.run_current_core(ccr.add_tax_exempt_interest_1099int(ccr.base_return(), [100.40, 100.40]), "demo.ic.live.2a.b8")
        self.assertEqual(run.blocked_names(), set())
        self.assertEqual(run.value(ccr.BOX8_SUBTOTAL), Decimal("200.8"))
        self.assertEqual(run.value(ccr.LINE2A), Decimal("201"))

    def test_line_2a_over_two_box_12_amounts_rounds_the_sum_once(self) -> None:
        run = ccr.run_current_core(ccr.add_exempt_interest_dividends_1099div(ccr.base_return(), [100.40, 100.40]), "demo.ic.live.2a.b12")
        self.assertEqual(run.blocked_names(), set())
        self.assertEqual(run.value(ccr.BOX12_SUBTOTAL), Decimal("200.8"))
        self.assertEqual(run.value(ccr.LINE2A), Decimal("201"))

    def test_line_2a_adds_box_8_and_box_12_before_it_rounds(self) -> None:
        acts = ccr.add_tax_exempt_interest_1099int(ccr.base_return(), [100.40])
        run = ccr.run_current_core(ccr.add_exempt_interest_dividends_1099div(acts, [100.40]), "demo.ic.live.2a.both")
        self.assertEqual(run.blocked_names(), set())
        self.assertEqual(run.value(ccr.LINE2A), Decimal("201"))  # 100.40 + 100.40 = 200.80, not 100 + 100

    def test_schedule_8812_line_21_rounds_the_box_4_and_box_6_sum_once(self) -> None:
        run = ccr.run_current_core(ccr.part_ii_b_return(box4=100.40, box6=100.40), "demo.ic.live.8812")
        self.assertEqual(run.blocked_names(), set())
        self.assertEqual(run.value(P + "w2.box4-total"), Decimal("100.4"))
        self.assertEqual(run.value(P + "w2.box6-total"), Decimal("100.4"))
        self.assertEqual(run.value(ccr.SCH8812_LINE21), Decimal("201"))
        # Lines 23 and 25 follow the whole-dollar line 21: 201, then max(201 - 6,761, 0) = 0.
        self.assertEqual(run.value(P + "ctc.sch8812.line-23"), Decimal("201"))
        self.assertEqual(run.value(P + "ctc.sch8812.line-25"), Decimal("0"))

    def test_schedule_1_line_21_rounds_the_two_form_1098_e_amounts_once(self) -> None:
        run = ccr.run_current_core(ccr.add_student_loan_interest_1098e(ccr.base_return(), [100.40, 100.40]), "demo.ic.live.sli")
        self.assertEqual(run.blocked_names(), {("rule.sli-loan-qualifies", "DEPENDENCY_ABSENT")})
        self.assertEqual(run.value(SLI_SUBTOTAL), Decimal("200.8"))
        self.assertEqual(run.value(LINE21), Decimal("201"))
        # Hand: AGI 50,000 - 201 = 49,799; taxable 49,799 - 15,750 = 34,049; Tax Table row 34,000-34,050
        # (midpoint 34,025) 1,192.50 + 12% of 22,100 = 3,844.50 -> 3,845; refund 4,500 - 3,845 = 655.
        self.assertEqual(run.value(AGI), Decimal("49799"))
        self.assertEqual(run.value(TAXABLE), Decimal("34049"))
        self.assertEqual(run.value(TAX), Decimal("3845"))
        self.assertEqual(run.value(REFUND), Decimal("655"))


class RecordedStatementMakesItsScheduleRequired(unittest.TestCase):
    """Intended behaviour, pinned: a recorded statement makes its schedule required, even when its
    rounded line is 0 (the schedule is required by the recorded amount, not by the rounded figure)."""

    def test_a_1099g_of_forty_cents_requires_schedule_1_with_line_7_zero(self) -> None:
        run = _run(_members("f1099g.1", [0.40], "tiny-g"), "demo.ic.tiny.g")
        self.assertIn(SCHEDULE1_DISPOSITION, run.pubs)
        self.assertFalse(_tie_out_blocked(run, "schedule-1"), run.blocked_codes())
        self.assertEqual(run.value(F1099G_SUBTOTAL), Decimal("0.4"))
        self.assertEqual(run.itemization(F1099G_SUBTOTAL)["row_sum"], Decimal("0.40"))
        self.assertEqual(run.value(LINE7), Decimal("0"))

    def test_a_w2g_of_thirty_cents_requires_schedule_1_with_line_8b_zero(self) -> None:
        run = _run(w2g._w2g_return([(0.30, None)]), "demo.ic.tiny.w")
        self.assertIn(SCHEDULE1_DISPOSITION, run.pubs)
        self.assertFalse(_tie_out_blocked(run, "schedule-1"), run.blocked_codes())
        self.assertEqual(run.value(W2G_SUBTOTAL), Decimal("0.3"))
        self.assertEqual(run.value(LINE8B), Decimal("0"))

    def test_a_box_2a_of_forty_cents_publishes_schedule_d(self) -> None:
        run = _run(_dividends_2a([0.40]), "demo.ic.tiny.d")
        self.assertIn(SCHEDULE_D_DISPOSITION, run.pubs)
        self.assertFalse(_tie_out_blocked(run, "schedule-d"), run.blocked_codes())
        self.assertEqual(run.value(D2A_SUBTOTAL), Decimal("0.4"))
        self.assertEqual(run.value(LINE13), Decimal("0"))

    def test_line_25b_field_says_cents_are_included_and_the_total_rounded_once(self) -> None:
        field = _load("form1040.line-25b.form-field.json")
        text = field["dispositions"]["published_value"]["explain"]
        self.assertIn("cents", text)
        self.assertIn("round", text)


def _load(name: str) -> dict[str, Any]:
    return core_v1.load_content(name)
