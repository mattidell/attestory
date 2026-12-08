"""Taxable interest and Schedule B round at the current line total."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
import unittest

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import load_published_citizen_checksums, validate_package
from packages.derivation.runner import ITEMIZATION_TIE_OUT_VIOLATION
from packages.kernel.findings import FindingModelError
from tests import core_v1
from tests import test_collect_closure as cc
from tests import test_w2g_gambling as w2g
from tests.test_form_1099_k_income import _handover
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.test_withholding_closure import _strip_closure

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages/content/tax/2025"

P = "tax.us.2025."
USER = "demo.user.filer-1"
YEAR = "2025"
pytestmark = pytest.mark.live
AGI = P + "income.agi"
TAXABLE = P + "income.taxable-income"
TAXABLE_INTEREST_TOTAL = P + "interest.taxable-total"
LINE_2B = P + "interest.line-2b"
B1_SUBTOTAL = P + "interest.b1-subtotal"
B3_SUBTOTAL = P + "interest.b3-subtotal"
POSITIVE_TOTAL = P + "interest.positive-total"
SCHEDULE_B_DISPOSITION = P + "scheduleb.disposition"

LINE_2B_FIELD = "tax.us.2025.form1040.line-2b"
GRAPH_CODE = "NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED"


def _corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        citizen = json.loads(path.read_text("utf-8"))
        if (
            isinstance(citizen, dict)
            and isinstance(citizen.get("id"), str)
            and isinstance(citizen.get("version"), str)
            and not ("citizens" in citizen and "packages" in citizen)
        ):
            corpus[(citizen["id"], citizen["version"])] = citizen
    return corpus


def _codes(package: dict[str, Any]) -> set[str]:
    return _codes_for(package, core_v1.REGISTRY)


def _codes_for(package: dict[str, Any], registry: Path) -> set[str]:
    corpus = _corpus()
    result = validate_package(
        copy.deepcopy(package), corpus, DerivationSchemas(), load_published_citizen_checksums(registry)
    )
    return {issue.code for issue in result.issues}


def _pin(package: dict[str, Any], member_id: str) -> dict[str, Any]:
    return next(m for m in package["members"] if m["id"] == member_id)


class SuccessorGraphTable(unittest.TestCase):
    def test_current_package_validates(self) -> None:
        package = core_v1.load_content(core_v1.PACKAGE.name)
        self.assertEqual(_codes_for(package, core_v1.REGISTRY), set())

    def test_current_package_refuses_an_obsolete_line2b_field(self) -> None:
        package = core_v1.load_content(core_v1.PACKAGE.name)
        _pin(package, LINE_2B_FIELD)["version"] = "v5"
        self.assertIn(GRAPH_CODE, _codes(package))

    def test_current_package_refuses_an_obsolete_schedule_b_attachment(self) -> None:
        package = core_v1.load_content(core_v1.PACKAGE.name)
        _pin(package, "tax.us.2025.rule.attachment.schedule-b")["version"] = "v6"
        self.assertIn(GRAPH_CODE, _codes(package))


WORKSHEET = "tax.us.2025.rule.ss-benefits-worksheet"
SUCCESSION_CODE = "SUCCESSION_PACKAGE_INCOMPLETE"
from packages.tax.schedule1_adjustments_succession import MIGRATION_ID, SUCCESSOR_BUNDLE_ID


def _with_worksheet(version: str, *, drop: str | None = None) -> Any:
    """The current package with the worksheet pinned at ``version`` (a copy of its current body), validated
    without the publication registry, which cannot know a version that is not yet published."""
    package = core_v1.load_content(core_v1.PACKAGE.name)
    corpus = _corpus()
    body = copy.deepcopy(corpus[(WORKSHEET, core_v1.member_version(WORKSHEET))])
    body["version"] = version
    corpus[(WORKSHEET, version)] = body
    for member in package["members"] + package["entrypoints"]:
        if member["id"] == WORKSHEET:
            member["version"] = version
    if drop is not None:
        package["members"] = [m for m in package["members"] if m["id"] != drop]
        package["entrypoints"] = [e for e in package["entrypoints"] if e["id"] != drop]
    members = {(m["id"], m["version"]): corpus[(m["id"], m["version"])] for m in package["members"]}
    return validate_package(package, members, DerivationSchemas(), None)


class SocialSecuritySuccessionCheck(unittest.TestCase):
    def test_worksheet_v3_and_later_are_accepted(self) -> None:
        for version in (core_v1.member_version(WORKSHEET), "v10"):
            with self.subTest(version=version):
                result = _with_worksheet(version)
                self.assertTrue(result.ok, result.issues)

    def test_worksheet_v2_is_still_refused(self) -> None:
        codes = {issue.code for issue in _with_worksheet("v2").issues}
        self.assertIn(SUCCESSION_CODE, codes)

    def test_missing_successor_bundle_or_migration_is_still_refused(self) -> None:
        codes = {issue.code for issue in _with_worksheet(core_v1.member_version(WORKSHEET), drop=SUCCESSOR_BUNDLE_ID).issues}
        self.assertIn(SUCCESSION_CODE, codes)
        codes = {issue.code for issue in _with_worksheet(core_v1.member_version(WORKSHEET), drop=MIGRATION_ID).issues}
        self.assertIn(SUCCESSION_CODE, codes)


@dataclass
class IRun:
    pubs: dict[str, dict[str, Any]]
    blocked: list[dict[str, Any]]

    def value(self, symbol: str) -> Decimal | None:
        return Decimal(str(self.pubs[symbol]["value"])) if symbol in self.pubs else None

    def values(self) -> dict[str, str]:
        """Every published value by symbol, numbers normalised (a subtotal that no longer rounds
        prints 200.0 where the rounded one printed 200; the amounts are equal)."""
        return {s: json.dumps(_numeric(f["value"]), sort_keys=True) for s, f in sorted(self.pubs.items())}

    def blocked_codes(self) -> set[tuple[str, str]]:
        return {(str(r.get("artifact_id", "")).replace(P, ""), str(r.get("code"))) for r in self.blocked}


def _numeric(node: Any) -> Any:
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


def _run(acts: list[dict[str, object]], run_id: str) -> IRun:
    """Runs the return on the current core; a base "none" declaration that a recorded member contradicts
    is withdrawn first (as a filer withdraws it by recording the member)."""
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
        if outcome.output_path is not None:
            report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
            blocked = [r for r in report.get("dispositions", []) if r.get("disposition") == "blocked"]
    return IRun(pubs, blocked)


def _interest(b1: list[float], b3: list[float] | None = None) -> list[dict[str, object]]:
    """The base return (wages 50,000, 4,500 withheld) plus Form 1099-INT box 1 (and box 3) amounts."""
    acts = w2g._w2g_return([])
    for family, amounts, tag in (("f1099int.b1", b1, "ib1"), ("f1099int.b3", b3 or [], "ib3")):
        for i, amount in enumerate(amounts):
            acts = cc._add_member(acts, P + family, amount, close=i == len(amounts) - 1, tag=f"{tag}{i}")
    return acts


class WholeDollarInterest(unittest.TestCase):
    def test_line2b_keeps_whole_dollar_interest(self) -> None:
        for name, amounts, expected in (
            ("none", ([], []), 0),
            ("b1", ([100., 100.], []), 200),
            ("b1b3", ([300.], [200.]), 500),
            ("over1500", ([800., 800.], []), 1600),
        ):
            with self.subTest(name):
                run = _run(_interest(*amounts), f"demo.interest.{name}")
                self.assertFalse(_tie_out_blocked(run))
                self.assertEqual(run.value(LINE_2B), Decimal(expected))
                self.assertEqual(run.value(TAXABLE_INTEREST_TOTAL), Decimal(expected))


def _tie_out_blocked(run: IRun) -> bool:
    return ("rule.attachment.schedule-b", ITEMIZATION_TIE_OUT_VIOLATION) in run.blocked_codes()


NOMINEE_FAMILY = "scheduleb.adjustment.nominee"
D = Decimal


def _with_nominee(b1: list[float], nominee: float) -> list[dict[str, object]]:
    acts = _interest(b1)
    return cc._add_member(acts, P + NOMINEE_FAMILY, nominee, close=True, tag="nom")


class InterestWithCents(unittest.TestCase):
    """The hand values are P0's (section 5 of ``itemization-cents-evidence/p0-trace-and-design.md``),
    with base return single, wages 50,000: AGI is 50,000 plus line 2b."""

    def test_two_box_1_amounts_of_100_40_round_once(self) -> None:
        # The subtotal retains cents, and the rounded line stays below the Schedule B threshold.
        new = _run(_interest([100.40, 100.40]), "b1pair")
        self.assertEqual(new.value(B1_SUBTOTAL), D("200.8"))
        self.assertEqual(new.value(LINE_2B), D("201"))
        self.assertEqual(new.value(AGI), D("50201"))
        self.assertEqual(new.value(TAXABLE), D("34451"))
        self.assertNotIn(SCHEDULE_B_DISPOSITION, new.pubs)

    def test_d1_box_1_and_box_3(self) -> None:
        new = _run(_interest([100.40], [100.40]), "d1")
        self.assertEqual(new.value(LINE_2B), D("201"))  # round(200.80)
        self.assertEqual(new.value(AGI), D("50201"))
        self.assertFalse(_tie_out_blocked(new), new.blocked_codes())

    def test_d2_two_halves(self) -> None:
        new = _run(_interest([100.50], [100.50]), "d2")
        self.assertEqual(new.value(LINE_2B), D("201"))  # round(201.00)
        self.assertEqual(new.value(AGI), D("50201"))

    def test_d3_a_nominee_adjustment(self) -> None:
        acts = _with_nominee([300.60], 100.40)
        new = _run(acts, "d3")
        self.assertEqual(new.value(TAXABLE_INTEREST_TOTAL), D("200.2"))  # 300.60 - 100.40
        self.assertEqual(new.value(LINE_2B), D("200"))
        self.assertEqual(new.value(AGI), D("50200"))
        self.assertFalse(_tie_out_blocked(new), new.blocked_codes())

    def test_the_schedule_b_threshold_reads_the_rounded_figure(self) -> None:
        below = _run(_interest([1500.40]), "thr.below")
        above = _run(_interest([1500.50]), "thr.above")
        self.assertEqual(below.value(POSITIVE_TOTAL), D("1500"))
        self.assertEqual(above.value(POSITIVE_TOTAL), D("1501"))
        self.assertNotIn(SCHEDULE_B_DISPOSITION, below.pubs)
        self.assertIn(SCHEDULE_B_DISPOSITION, above.pubs)
        self.assertFalse(_tie_out_blocked(above), above.blocked_codes())

    def test_over_the_threshold_with_cents(self) -> None:
        new = _run(_interest([800.40, 800.40]), "t3")
        self.assertFalse(_tie_out_blocked(new))
        self.assertEqual(new.value(B1_SUBTOTAL), D("1600.8"))
        self.assertEqual(new.value(LINE_2B), D("1601"))
        self.assertIn(SCHEDULE_B_DISPOSITION, new.pubs)


class ClosureRegression(unittest.TestCase):
    def test_interest_collects_have_closure_authority(self) -> None:
        from tests.test_collect_closure_regression import _flagged

        unguarded = _flagged(core_v1.PACKAGE)
        self.assertFalse({pin for pin in unguarded if "interest" in str(pin)})


if __name__ == "__main__":
    unittest.main()
