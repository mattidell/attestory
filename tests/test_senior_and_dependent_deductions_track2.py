"""Track 2: a dependent's standard deduction (Standard Deduction Worksheet
for Dependents), proved through the real coordinator on core-calculations
v51 -- extended in place by Track 2 (same v51/registry v49/release v49;
unmerged, so no v52).

Reuses Track 1's own act-log builder and real-coordinator runner
(``tests.test_senior_and_dependent_deductions_track1``), which itself
reuses the tax-on-taxable-income P0 probe. Every case here drives
``live_coordinate_run`` transitively through Track 1's ``_run`` (named
here explicitly so the fast-lane budget's live-module heuristic in
``tests/conftest.py`` -- a source-token scan of this file, not a
transitive-import walk -- marks this module live correctly; it is an
honest integration test, not a fast-lane candidate).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import unittest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability

from tests import core_v1
from tests import test_senior_and_dependent_deductions_track1 as track1
from tests import test_tax_on_taxable_income_track1 as toti
from tests.helpers.current_core_upgrade import finish as _upgrade_finish

STD = toti.STD
LINE_13B = track1.LINE_13B
LINE_12E = track1.LINE_12E
LINE4C = "tax.us.2025.dependents-worksheet.line4c"
CAN_BE_CLAIMED = track1.CAN_BE_CLAIMED

_senior_acts = track1._senior_acts
_value = track1._value

# Ordinary 2025 standard deduction plus the additional amount for each age or
# blindness box the filing status counts (spouse boxes only when married).
_ORDINARY = {
    "single": Decimal(19750),
    "married_filing_jointly": Decimal(37900),
    "married_filing_separately": Decimal(22150),
    "head_of_household": Decimal(27625),
    # Qualifying surviving spouse uses the joint base. Only the taxpayer's
    # age and blindness boxes count, at the married additional amount.
    "qualifying_surviving_spouse": Decimal(34700),
}


def _finish_v51(
    acts: list[dict[str, object]], note: str, withhold: tuple[str, ...] = ()
) -> list[dict[str, object]]:
    """The name stays so the cases read as before; the adoption is the current core."""
    return _upgrade_finish(acts, note=note, withhold=withhold)


def _assert_fact(
    acts: list[dict[str, object]], finding_id: str, fact_type: str, value: object
) -> list[dict[str, object]]:
    """Record one return-level answer the current core asks and this case means to give."""
    probe = toti._probe()
    out = list(acts)
    out.append(
        probe._act(
            len(out),
            "assertion",
            {"finding": probe._attested(finding_id, f"{fact_type}|tax-year=2025", value)},
        )
    )
    return out


def _run(acts: list[dict[str, object]], run_id: str) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    probe = toti._probe()
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=track1.ROOT,
            authoritative_acts=acts,
            workspace_revision=len(acts),
            run_scope={"jurisdiction": "us", "year": "2025"},
            scope_user=probe.USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=core_v1.SURFACE,
            output_name="out.json",
        )
        pubs: dict[str, dict[str, Any]] = {}
        for pub in outcome.publications or ():
            pubs[str(pub.finding["symbol"])] = pub.finding
        blocked: list[dict[str, Any]] = []
        if outcome.output_path is not None:
            report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
            for row in report.get("dispositions", []):
                if row.get("disposition") == "blocked":
                    blocked.append(row)
        return pubs, blocked


class DependentStandardDeductionTrack2Tests(unittest.TestCase):
    def test_dependent_single_wages_3000(self) -> None:
        acts = _finish_v51(
            _senior_acts(wages=3000, can_be_claimed="yes"),
            "synthetic case: dependent, single, wages $3,000",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case1")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(3450))

    def test_dependent_wages_500(self) -> None:
        acts = _finish_v51(
            _senior_acts(wages=500, can_be_claimed="yes"),
            "synthetic case: dependent, wages $500",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case2")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(1350))

    def test_dependent_wages_20000_capped(self) -> None:
        acts = _finish_v51(
            _senior_acts(wages=20000, can_be_claimed="yes"),
            "synthetic case: dependent, wages $20,000 (capped)",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case3")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(15750))

    def test_dependent_66_and_blind_wages_3000(self) -> None:
        acts = _finish_v51(
            _senior_acts(
                wages=3000,
                can_be_claimed="yes",
                taxpayer_over_65=True,
                taxpayer_blind=True,
                taxpayer_ssn="yes",
            ),
            "synthetic case: dependent, 66 and blind, wages $3,000",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case4")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(7450))

    def test_earned_income_exactly_900(self) -> None:
        acts = _finish_v51(
            _senior_acts(wages=900, can_be_claimed="yes"),
            "synthetic boundary: earned income exactly $900",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case.boundary900")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(1350))

    def test_earned_income_exactly_901(self) -> None:
        acts = _finish_v51(
            _senior_acts(wages=901, can_be_claimed="yes"),
            "synthetic boundary: earned income exactly $901",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case.boundary901")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(1351))

    def test_joint_only_spouse_claimed(self) -> None:
        acts = _finish_v51(
            _senior_acts(
                wages=40000,
                filing_status="married_filing_jointly",
                can_be_claimed="yes",
            ),
            "synthetic case: joint, only the spouse can be claimed",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case.joint-spouse")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(31500))

    def test_dependent_also_65_gets_senior_deduction_too(self) -> None:
        """The law is silent on a dependent claiming the senior deduction;
        nothing bars it. Both the dependents' worksheet (line 12e/standard
        deduction) and Schedule 1-A Part V (line 13b) compute for the same
        return without conflict."""
        acts = _finish_v51(
            _senior_acts(
                wages=3000,
                can_be_claimed="yes",
                taxpayer_over_65=True,
                taxpayer_ssn="yes",
            ),
            "synthetic case: dependent who is also 65 or older",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case.dependent-senior")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(5450))
        self.assertEqual(_value(pubs, blocked, LINE_13B), Decimal(6000))

    def test_non_dependent_unchanged_from_track1(self) -> None:
        acts = _finish_v51(
            _senior_acts(wages=80000, can_be_claimed="no"),
            "synthetic case: non-dependent, unchanged",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case.nondependent")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(15750))

    def test_single_dependent_spouse_box_not_counted(self) -> None:
        """Repair round 1: line 1 gates the spouse boxes exactly as v2
        gates its own spouse additions -- single is not married_filing_
        jointly/_separately/qualifying_surviving_spouse, so a recorded
        spouse_over_65 on a single return adds no box, same as if it were
        never recorded (test_dependent_single_wages_3000)."""
        acts = _finish_v51(
            _senior_acts(wages=3000, can_be_claimed="yes", spouse_over_65=True),
            "synthetic case: single dependent, spouse_over_65 recorded true",
        )
        pubs, blocked = _run(acts, "demo.sdd2.case.spousegate")
        self.assertEqual(_value(pubs, blocked, STD), Decimal(3450))

    def test_non_dependent_line_12e_is_the_ordinary_standard_deduction(self) -> None:
        """A non-dependent who checks every age and blindness box gets the
        ordinary standard deduction: the base for the status plus the
        additional amount for each box that status counts."""
        for status, expected in _ORDINARY.items():
            with self.subTest(status=status):
                acts = _senior_acts(
                    wages=80000,
                    filing_status=status,
                    can_be_claimed="no",
                    taxpayer_over_65=True,
                    taxpayer_blind=True,
                    spouse_over_65=True,
                    spouse_blind=True,
                )
                if status == "married_filing_separately":
                    # Spouse age and blindness count only when this footnote is yes.
                    acts = _assert_fact(
                        acts,
                        "demo.sdd.spouse-separate-condition",
                        "tax.us.2025.standard-deduction.spouse-separate-condition",
                        True,
                    )
                elif status == "head_of_household":
                    acts = _assert_fact(acts, "demo.sdd.hoh-tests", "tax.us.2025.hoh.tests-met", "yes")
                elif status == "qualifying_surviving_spouse":
                    acts = _assert_fact(acts, "demo.sdd.qss-tests", "tax.us.2025.qss.tests-met", "yes")
                acts = _finish_v51(acts, f"synthetic ordinary deduction, {status}, all four boxes")
                pubs, blocked = _run(acts, f"demo.sdd2.case.ordinary.{status}")
                self.assertEqual(_value(pubs, blocked, LINE_12E), expected, status)

    def test_missing_dependent_answer_blocks(self) -> None:
        acts = _finish_v51(
            _senior_acts(wages=80000, can_be_claimed=None),
            "synthetic case: missing dependent answer",
            withhold=(CAN_BE_CLAIMED,),
        )
        pubs, blocked = _run(acts, "demo.sdd2.case.missing")
        self.assertNotIn(STD, pubs)
        found = any(CAN_BE_CLAIMED in str(row.get("missing", [])) for row in blocked)
        self.assertTrue(found, f"expected {CAN_BE_CLAIMED} named in a blocked disposition; blocked={blocked}")


if __name__ == "__main__":
    unittest.main()
