"""Track 1: Form W-2G winnings reach Schedule 1 line 8b and withholding reaches line 25c.

Every run goes through ``live_coordinate_run`` on the current core (Stage 2A: core v1,
``tests/core_v1.py``; ``_finish`` upgrades and completes the return for it), on
a complete return built the way the Form 1099 withholding tests build theirs. A Form W-2G
is recorded the way a filer does: the statement entities are introduced and each box is
recorded by a member-transition that advances its family's horizon, with each family's
closure attested at the horizon that results.

The hand values are those of the milestone's P0 (section 5 of
``w2g-gambling-evidence/p0-trace-and-design.md``), computed from the 2025 Tax Table before
the engine ran; the cases assert them. Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Sequence, cast
import unittest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.production_resolver import PublicationSurface
from packages.derivation.runner import ITEMIZATION_TIE_OUT_VIOLATION
from packages.kernel.findings import FindingModelError, project
from tests.test_collect_closure_regression import (
    HELD_DOWNSTREAM,
    KNOWN_GAP_ATTACHMENTS_V63,
    _flagged,
    _flagged_attachments,
)
from tools.collect_closure_survey import survey
from tests.test_form_1099_k_income import _handover, _splice
from tests.test_form_1099_withholding import (
    Run,
    _add,
    _assert,
    _base,
    _close,
    _introduce,
    _roots,
    _social_security_withholding,
    _transition,
    _unemployment_withholding,
    _walk_ids,
)
from tests import core_v1
from tests.test_f1099k_personal_item_sale_track1 import Q5
from tests.test_refund_or_amount_owed_track1 import _attested, _finish, _load

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages/content/tax/2025"
RELEASE_DIR = ROOT / "packages/sample_data/student_loan_worksheet_integration/publication_surface/releases"

# Stage 2A squashed the core to v1; the ``_V64`` / ``_V65`` names are kept for importers.
PACKAGE_V64 = PACKAGE_V65 = core_v1.PACKAGE
RELEASE_V62 = RELEASE_V63 = core_v1.RELEASE
SURFACE_V64 = SURFACE_V65 = core_v1.SURFACE

P = "tax.us.2025."
USER = "demo.user.filer-1"
YEAR = "2025"
SCOPE_KEY = {"tax-year": YEAR, "subject": "demo.primary"}

B1_FAMILY = P + "w2g.b1"
B4_FAMILY = P + "w2g.b4"
BOX1 = P + "w2g.box1-winnings"
BOX4 = P + "w2g.box4-withholding"
B1_CLOSURE = P + "w2g.b1.source-closure"
B4_CLOSURE = P + "w2g.b4.source-closure"
SCOPE_ANSWER = P + "w2g-scope.no-sch1-other-income-except-w2g"
OLD_OTHER_INCOME = P + "schedule1-part1-scope.no-sch1-other-income"
GAMBLING_DECLARED = P + "schedule-a-boundary.no-gambling-other-declared"
LOSSES_FAMILY = P + "gambling.losses"
LOSSES_CLOSURE = LOSSES_FAMILY + ".source-closure"
LOSSES_EMPTY = "demo.w2g.losses.h0"
B1_SUBTOTAL = P + "gambling.b1-winnings-subtotal"
B4_SUBTOTAL = P + "gambling.b4-withholding-subtotal"

LINE8B = P + "schedule1.line8b-gambling"
LINE10 = P + "schedule1.line10-additional-income"
LINE8 = P + "income.additional-income"
AGI = P + "income.agi"
TAXABLE = P + "income.taxable-income"
LINE24 = P + "tax.line24-total-tax"
LINE25C = P + "payments.line25c"
LINE25D = P + "payments.line25d"
LINE35A = P + "payments.line35a-refunded"
LINE37 = P + "payments.line37-amount-owed"
VALUE_SYMBOLS = (LINE8B, LINE10, LINE8, AGI, TAXABLE, LINE24, LINE25C, LINE25D, LINE35A, LINE37)

# Rows the complete base return leaves blocked on the current core whatever the W-2G
# (the spouse identification rules of the child and other-dependent credits, read on a
# single return with no spouse answer). The reference base return has the same two.
BASE_BLOCKED = {"rule.odc.spouse-tin-effective", "rule.ctc.spouse-ssn-or-itin-effective"}

# --- recording ---------------------------------------------------------------


def _set_answer(acts: list[dict[str, object]], fact_type: str, value: object) -> None:
    hits = 0
    for act in acts:
        finding = cast(dict[str, Any], act["payload"]).get("finding")
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(fact_type + "|"):
            finding["value"] = value
            hits += 1
    assert hits == 1, (fact_type, hits)


def _v64_return(*, wages: float = 50000.0, w2: float = 4500.0, joint: bool = False) -> list[dict[str, object]]:
    """A complete return as core v64 asks it: no W-2G fact exists, every earlier answer given."""
    acts = _base(wages=wages, w2_withheld=w2, joint=joint)
    _unemployment_withholding(acts, [])
    _social_security_withholding(acts, [])
    return acts


def _w2g(
    acts: list[dict[str, object]],
    statements: Sequence[tuple[float | None, float | None]],
    *,
    b1: str = "closed",
    b4: str = "closed",
    other_income: str | None = "yes",
    losses: bool = False,
) -> None:
    """Records Form W-2G statements as (box 1, box 4) pairs and the W-2G answers.

    ``losses=True`` also opens the gambling losses family and closes it empty
    ("no gambling losses"), which tests that do not add their own losses can opt
    into. Callers that add gambling losses (or leave the losses family unanswered)
    rely on the default ``losses=False``.

    ``b1`` / ``b4`` is ``"closed"`` (closure attested after the last member), ``"never"`` (no
    closure) or ``"stale"`` (closed after the first statement, then a later statement is
    recorded so the closure is behind the family's horizon). ``None`` for a box records no
    amount on that statement. ``other_income`` is the new Schedule 1 answer (None leaves it
    unanswered).
    """
    _add(acts, "bundle-adoption", {"bundle": _load("w2g.bundle.json")})
    heads = {B1_FAMILY: "demo.w2g.b1.h0", B4_FAMILY: "demo.w2g.b4.h0"}
    for family, head in heads.items():
        _add(acts, "horizon-genesis", {"family": {"id": family, "version": "v1"}, "scope": dict(SCOPE_KEY), "horizon_id": head})
    modes = {B1_FAMILY: b1, B4_FAMILY: b4}
    closures = {B1_FAMILY: B1_CLOSURE, B4_FAMILY: B4_CLOSURE}
    names = {B1_FAMILY: "b1", B4_FAMILY: "b4"}
    for i, (box1, box4) in enumerate(statements):
        keys = (("payer", f"demo.w2g.payer.{i}"), ("statement", f"demo.w2g.stmt.{i}"))
        _introduce(acts, f"demo.w2g.payer.{i}", "tax.us.gambling-payer")
        _introduce(acts, f"demo.w2g.stmt.{i}", "tax.us.w2g-statement")
        for family, fact_type, amount, tag in ((B1_FAMILY, BOX1, box1, "box1"), (B4_FAMILY, BOX4, box4, "box4")):
            if amount is None:
                continue
            heads[family] = _transition(
                acts, (family, "v1"), heads[family], f"demo.w2g.{names[family]}.h{i + 1}",
                f"demo.w2g.{tag}.{i}", fact_type, keys, amount,
            )
        if i == 0 and len(statements) > 1:
            for family in heads:
                if modes[family] == "stale":
                    _close(acts, closures[family], heads[family], f"demo.w2g.closure.{names[family]}.stale")
    for family in heads:
        if modes[family] == "closed":
            _close(acts, closures[family], heads[family], f"demo.w2g.closure.{names[family]}")
    if other_income is not None:
        _add(acts, "assertion", {"finding": _attested("demo.w2g.scope.other-income", f"{SCOPE_ANSWER}|tax-year={YEAR}", other_income)})
    if losses:
        _add(acts, "bundle-adoption", {"bundle": _load("gambling-losses.bundle.json")})
        _add(acts, "horizon-genesis", {"family": {"id": LOSSES_FAMILY, "version": "v1"}, "scope": dict(SCOPE_KEY), "horizon_id": LOSSES_EMPTY})
        _close(acts, LOSSES_CLOSURE, LOSSES_EMPTY, "demo.w2g.losses.closure")


def _w2g_return(
    statements: Sequence[tuple[float | None, float | None]],
    *,
    wages: float = 50000.0,
    w2: float = 4500.0,
    joint: bool = False,
    **kwargs: Any,
) -> list[dict[str, object]]:
    acts = _v64_return(wages=wages, w2=w2, joint=joint)
    _w2g(acts, statements, **kwargs)
    return acts


# --- running -----------------------------------------------------------------


@dataclass
class W2GRun(Run):
    """A run plus the rules the guards held as not applicable (they publish nothing, and are not blocked rows)."""

    held: list[dict[str, Any]] = field(default_factory=list)

    def held_names(self) -> set[str]:
        return {str(r["artifact_id"]).replace(P, "") for r in self.held}


def _run(
    acts: list[dict[str, object]], run_id: str, *, core: str = "v1", withhold: tuple[str, ...] = ()
) -> W2GRun:
    """Runs ``acts`` on the current core (``core`` is accepted for importers and ignored)."""
    del core
    surface = core_v1.SURFACE
    finished = _finish(copy.deepcopy(acts), note=run_id, withhold=withhold)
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
    return W2GRun(pubs, blocked, held)


def _values(run: Run) -> dict[str, str | None]:
    return {s: (format(Decimal(str(run.pubs[s]["value"])).normalize(), "f") if s in run.pubs else None) for s in VALUE_SYMBOLS}


def _expect(run: Run, **want: str) -> None:
    got = _values(run)
    names = {
        "l8b": LINE8B, "l10": LINE10, "l8": LINE8, "agi": AGI, "taxable": TAXABLE, "l24": LINE24,
        "l25c": LINE25C, "l25d": LINE25D, "refund": LINE35A, "owed": LINE37,
    }
    for key, expected in want.items():
        assert got[names[key]] == expected, (key, got[names[key]], expected)


def _blocked_names(run: Run) -> set[str]:
    return {str(r["artifact_id"]).replace(P, "") for r in run.blocked}


def _nothing_else_blocked(run: Run) -> bool:
    """Only the rows the base return itself leaves blocked are blocked."""
    return _blocked_names(run) <= BASE_BLOCKED


# --- the cases ---------------------------------------------------------------


class W2GWinningsAndWithholding(unittest.TestCase):
    def test_base_return_is_the_hand_baseline(self) -> None:
        run = _run(_w2g_return([], losses=True), "demo.w2g.b")
        _expect(run, l8b="0", l10="0", l8="0", agi="50000", taxable="34250", l24="3875", l25c="0", l25d="4500", refund="625", owed="0")
        self.assertEqual(run.value(B1_SUBTOTAL), 0)
        self.assertEqual(run.value(B4_SUBTOTAL), 0)
        self.assertTrue(_nothing_else_blocked(run), _blocked_names(run))

    def test_case_1_one_w2g_without_withholding(self) -> None:
        run = _run(_w2g_return([(1200.0, None)], losses=True), "demo.w2g.c1")
        # P0 case 1: tax 4,019 (+144), refund 481 (-144).
        _expect(run, l8b="1200", l10="1200", l8="1200", agi="51200", taxable="35450", l24="4019", l25c="0", l25d="4500", refund="481", owed="0")
        self.assertTrue(_nothing_else_blocked(run), _blocked_names(run))

    def test_case_2_a_w2g_with_twenty_four_percent_withheld(self) -> None:
        base = _run(_w2g_return([], losses=True), "demo.w2g.c2.base")
        run = _run(_w2g_return([(6000.0, 1440.0)], losses=True), "demo.w2g.c2")
        # P0 case 2: line 8b +6,000, line 25c +1,440, tax 4,595 (+720), refund 1,345 (+720).
        _expect(run, l8b="6000", l10="6000", l8="6000", agi="56000", taxable="40250", l24="4595", l25c="1440", l25d="5940", refund="1345", owed="0")
        self.assertEqual(run.value(LINE8B) - base.value(LINE8B), 6000)
        self.assertEqual(run.value(LINE25C) - base.value(LINE25C), 1440)
        self.assertEqual(run.value(LINE24) - base.value(LINE24), 720)
        self.assertEqual(run.net() - base.net(), 720)
        self.assertTrue(_nothing_else_blocked(run), _blocked_names(run))

    def test_case_3_a_joint_return_with_one_w2g_each(self) -> None:
        acts = _w2g_return([(3000.0, 720.0), (2000.0, None)], wages=80000.0, w2=7000.0, joint=True, losses=True)
        run = _run(acts, "demo.w2g.c3")
        # P0 case 3: 8b 5,000, 25c 720, AGI 85,000, taxable 53,500, tax 5,946, payments 7,720, refund 1,774.
        _expect(run, l8b="5000", l25c="720", agi="85000", taxable="53500", l24="5946", l25d="7720", refund="1774", owed="0")
        self.assertTrue(_nothing_else_blocked(run), _blocked_names(run))
        finding_ids, _ = _walk_ids(run, LINE8B)
        self.assertTrue({"demo.w2g.box1.0", "demo.w2g.box1.1"} <= finding_ids)

    def test_case_4a_an_unconfirmed_box_1_family_blocks_the_winnings(self) -> None:
        for mode in ("never", "stale"):
            statements = [(6000.0, 1440.0)] if mode == "never" else [(3000.0, 720.0), (3000.0, 720.0)]
            run = _run(_w2g_return(statements, b1=mode, losses=True), f"demo.w2g.c4a.{mode}")
            roots = _roots(run)
            code, missing = roots[P + "rule.w2g-b1-subtotal"]
            self.assertEqual(code, "SOURCE_SET_UNCLOSED")
            self.assertEqual(missing, [B1_FAMILY])
            for symbol in (B1_SUBTOTAL, LINE8B, LINE10, LINE8, AGI, TAXABLE, LINE24, LINE35A):
                self.assertNotIn(symbol, run.pubs, (mode, symbol))
            # Withholding is a separate family: line 25c and 25d still publish.
            self.assertEqual(run.value(LINE25C), 1440)
            self.assertEqual(run.value(LINE25D), 5940)

    def test_case_4b_an_unconfirmed_box_4_family_blocks_the_withholding_only(self) -> None:
        for mode in ("never", "stale"):
            statements = [(6000.0, 1440.0)] if mode == "never" else [(3000.0, 720.0), (3000.0, 720.0)]
            run = _run(_w2g_return(statements, b4=mode, losses=True), f"demo.w2g.c4b.{mode}")
            roots = _roots(run)
            code, missing = roots[P + "rule.w2g-b4-subtotal"]
            self.assertEqual(code, "SOURCE_SET_UNCLOSED")
            self.assertEqual(missing, [B4_FAMILY])
            for symbol in (B4_SUBTOTAL, LINE25C, LINE25D, LINE35A):
                self.assertNotIn(symbol, run.pubs, (mode, symbol))
            _expect(run, l8b="6000", l10="6000", l8="6000", agi="56000", taxable="40250", l24="4595")

    def test_case_5a_winnings_with_no_w2g_are_refused_by_the_answer(self) -> None:
        run = _run(_w2g_return([], other_income="no", losses=True), "demo.w2g.c5a")
        self.assertNotIn(LINE10, run.pubs)
        self.assertNotIn(AGI, run.pubs)
        self.assertNotIn(LINE35A, run.pubs)
        self.assertIn("rule.schedule1-line10", run.held_names())
        # The old answer does not clear it: current core reads only the current Schedule 1 answer.
        old_yes = _w2g_return([], other_income="no", losses=True)
        _set_answer(old_yes, OLD_OTHER_INCOME, "yes")
        self.assertNotIn(AGI, _run(old_yes, "demo.w2g.c5a.old-yes").pubs)

    def test_the_loss_declaration_is_not_read_when_no_w2g_is_recorded(self) -> None:
        acts = _w2g_return([], losses=True)
        _set_answer(acts, GAMBLING_DECLARED, "no")
        run = _run(acts, "demo.w2g.c5b.empty")
        _expect(run, l8b="0", l10="0", agi="50000", taxable="34250", l24="3875", refund="625")

    def test_line_8b_adds_to_line_10_on_the_form_1099k_statement_path(self) -> None:
        # P0's "Track 1 must prove": line 7 + line 8b inside the 1099-K path's `choose` branch.
        acts = _splice(_w2g_return([(6000.0, 1440.0)], losses=True), box4=0.0, omit=None, box4_family=True)
        run = _run(acts, "demo.w2g.k-path")
        _expect(run, l8b="6000", l10="6000", l8="6000", agi="56000", taxable="40250", l24="4595", l25c="1440", refund="1345")
        self.assertTrue(_nothing_else_blocked(run), _blocked_names(run))
        # An unresolved Form 1099-K still blocks line 10, winnings or not.
        unresolved = _run(
            _splice(_w2g_return([(6000.0, 1440.0)], losses=True), box4=0.0, omit=Q5, box4_family=True), "demo.w2g.k-path.unresolved"
        )
        self.assertNotIn(LINE10, unresolved.pubs)
        self.assertEqual(unresolved.value(LINE8B), 6000)

    def test_unclosed_w2g_families_block_their_subtotals_and_agi(self) -> None:
        # No W-2G family closures and no Schedule 1 other-income answer: both W-2G subtotals block on unclosed families.
        acts = _v64_return()
        _add(acts, "bundle-adoption", {"bundle": _load("w2g.bundle.json")})
        for family in (B1_FAMILY, B4_FAMILY):
            _add(acts, "horizon-genesis", {"family": {"id": family, "version": "v1"}, "scope": dict(SCOPE_KEY), "horizon_id": f"demo.w2g.{family[-2:]}.h0"})
        run = _run(acts, "demo.w2g.adopt", withhold=(SCOPE_ANSWER,))
        roots = _roots(run)
        self.assertEqual(roots[P + "rule.w2g-b1-subtotal"][0], "SOURCE_SET_UNCLOSED")
        self.assertEqual(roots[P + "rule.w2g-b4-subtotal"][0], "SOURCE_SET_UNCLOSED")
        self.assertNotIn(AGI, run.pubs)

    def test_r1_a_box_4_amount_without_box_1_is_refused_at_recording(self) -> None:
        with self.assertRaises(FindingModelError) as raised:
            _run(_w2g_return([(None, 1440.0)], losses=True), "demo.w2g.r1.b4only")
        message = str(raised.exception)
        self.assertIn("companion presence violated", message)
        self.assertIn(BOX1, message)
        # A normal W-2G, with and without box 4, is unchanged.
        self.assertEqual(_run(_w2g_return([(6000.0, 1440.0)], losses=True), "demo.w2g.r1.ok").value(LINE25C), 1440)
        self.assertEqual(_run(_w2g_return([(1200.0, None)], losses=True), "demo.w2g.r1.nob4").value(LINE8B), 1200)

    def test_r2_two_box_1_amounts_of_100_40_keep_their_cents_and_tie_out(self) -> None:
        # The gap core v65 had (the subtotal rounded to 201 and the attachment's tie-out
        # violated) is closed on the current core: the subtotal keeps its cents, line 8b
        # rounds once, and the Schedule 1 attachment is not blocked.
        run = _run(_w2g_return([(100.40, None), (100.40, None)], losses=True), "demo.w2g.r2")
        self.assertEqual(run.value(B1_SUBTOTAL), Decimal("200.8"))
        self.assertEqual(run.value(LINE8B), 201)
        self.assertNotIn("rule.attachment.schedule-1", _blocked_names(run))
        self.assertNotIn(ITEMIZATION_TIE_OUT_VIOLATION, {r.get("code") for r in run.blocked})

    def test_the_explanation_walks_from_line_8b_and_line_25c_to_each_statement(self) -> None:
        run = _run(_w2g_return([(3000.0, 720.0), (2000.0, 240.0)], losses=True), "demo.w2g.walk")
        finding_ids, symbols = _walk_ids(run, LINE8B)
        self.assertIn(B1_SUBTOTAL, symbols)
        self.assertTrue({"demo.w2g.box1.0", "demo.w2g.box1.1"} <= finding_ids)
        self.assertNotIn("demo.w2g.box4.0", finding_ids)
        finding_ids, symbols = _walk_ids(run, LINE25C)
        self.assertIn(B4_SUBTOTAL, symbols)
        self.assertTrue({"demo.w2g.box4.0", "demo.w2g.box4.1"} <= finding_ids)
        # On the current core a box 4 amount is pinned to its same-statement box 1 companion (R1), so the
        # box 1 finding is on the walk too; the box 4 findings are the amounts line 25c sums.
        self.assertIn("demo.w2g.box1.0", finding_ids)
        self.assertEqual(run.value(LINE25C), 960)
        self.assertEqual(run.value(LINE8B), 5000)

    def test_the_schedule_1_attachment_itemizes_line_8b(self) -> None:
        run = _run(_w2g_return([(6000.0, 1440.0)], losses=True), "demo.w2g.attachment")
        disposition = run.pubs[P + "schedule1.disposition"]
        text = json.dumps(disposition, sort_keys=True)
        self.assertIn("line-8b-gambling", text)


class W2GWitness(unittest.TestCase):
    def _registry(self) -> Any:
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

    def test_r4_the_witness_is_not_a_registered_fact_type_anywhere(self) -> None:
        from packages.tax.loader import W2G_UNREAD_WITNESS

        for root in (ROOT / "packages/content", ROOT / "packages/schemas"):
            for path in root.rglob("*.json"):
                self.assertNotIn(W2G_UNREAD_WITNESS, path.read_text("utf-8"), str(path))


class ClosureRegression(unittest.TestCase):
    """The two W-2G collects are guarded at their own site on the current core."""

    def test_the_two_w2g_collects_are_guarded_at_their_own_site(self) -> None:
        guarded = {e["source_set"]: e["guard"] for e in survey(core_v1.PACKAGE)["collects_guarded_at_their_own_site"]}
        for family in (B1_FAMILY, B4_FAMILY):
            self.assertEqual(guarded.get(family), "enclosing when", family)
            self.assertNotIn(family, _flagged(core_v1.PACKAGE))


if __name__ == "__main__":
    unittest.main()
