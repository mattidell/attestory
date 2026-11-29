"""Track 3 regressions for v110 sale identity guards and Schedule D block codes.

Each case runs synthetic ``demo.*`` sales on core v109 and on the migrated
v110 list through the real coordinate run (``live_coordinate_run``).
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from packages.derivation.runner import _Run
from tests import evidence_loader

EVIDENCE = (
    Path(__file__).resolve().parents[1]
    / "docs/phases/engine-breadth/milestones/sale-amounts-once-evidence"
)
for _name in ("collection_probe", "track1_probe", "track2_sales"):
    evidence_loader.load(EVIDENCE / f"{_name}.py", _name, owner=__name__)
IDENTITY = evidence_loader.load(EVIDENCE / "track3_identity.py", "track3_identity", owner=__name__)
BLOCKS = evidence_loader.load(EVIDENCE / "track3_block_codes.py", "track3_block_codes", owner=__name__)
SALES = evidence_loader.load(EVIDENCE / "track2_sales.py", "track2_sales", owner=__name__)
P = "tax.us.2025."


def test_code_b_identity_in_both_terms_does_not_double_line_7a() -> None:
    acts = IDENTITY.pair_acts(("codeb", "st"), ("codeb", "lt"))
    migrated = SALES.sale_only(acts)
    before = IDENTITY.run(IDENTITY.LEGACY, acts, "demo.track3.code-b-both-terms")
    after = IDENTITY.run(IDENTITY.SUCCESSOR, migrated, "demo.track3.code-b-both-terms")
    line_7a = P + "rule.form1040-line7a"
    assert SALES.numeric_line(after, line_7a) == SALES.numeric_line(before, line_7a)
    assert SALES.numeric_line(after, line_7a)[0] == "blocked"
    for term, line in (("st", "1b"), ("lt", "8b")):
        check = P + f"rule.f1099b.code-b-{term}-txn.identity-check"
        assert SALES.numeric_line(after, check) == ("blocked", "DEPENDENCY_INVALID", None)
        assert SALES.numeric_line(after, P + f"rule.schedule-d-line{line}") == (
            "blocked", "DEPENDENCY_ABSENT", None,
        )
    with IDENTITY.omit_guards("codeb"):
        mutant = IDENTITY.run(IDENTITY.SUCCESSOR, migrated, "demo.track3.code-b-without-guard")
    for line in ("1b", "8b"):
        assert SALES.numeric_line(mutant, P + f"rule.schedule-d-line{line}") == (
            "published", None, Decimal(-1180),
        )


@pytest.mark.parametrize(
    ("kind", "pair"),
    [
        ("codeb", (("codeb", "lt"), ("codeb", "st"))),
        ("noncovered", (("covered", "lt"), ("noncovered", "st"))),
        ("no1099b", (("no1099b", "lt"), ("no1099b", "st"))),
    ],
)
def test_identity_twin_matches_v109_and_needs_its_guard(kind: str, pair: tuple[tuple[str, str], tuple[str, str]]) -> None:
    assert IDENTITY.twin_differences(pair) == {}
    assert IDENTITY.twin_differences(pair, without=kind) != {}


def test_schedule_d_keeps_dependency_absent_on_v13_row_path() -> None:
    case = SALES.Case("demo.track3.covered-st-basis-refused", "covered", "st", "BASIS_NOT_REPORTED_ON_COVERED")
    acts = SALES.make_acts(case)
    migrated = SALES.sale_only(acts)
    legacy = BLOCKS.attachment_block(BLOCKS.run(IDENTITY.LEGACY, acts, case.name))
    assert legacy[:2] == ("blocked", "DEPENDENCY_ABSENT")
    assert P + "schedule-d.line-1a-gain" in legacy[2]
    assert BLOCKS.attachment_block(BLOCKS.run(IDENTITY.SUCCESSOR, migrated, case.name)) == legacy
    with patch.object(_Run, "attempt_attachment", BLOCKS.coverage_before_threshold):
        mutant = BLOCKS.attachment_block(BLOCKS.run(IDENTITY.SUCCESSOR, migrated, case.name))
    assert mutant == ("blocked", "SOURCE_SET_UNCLOSED", [P + "f1099b.covered-st"])
