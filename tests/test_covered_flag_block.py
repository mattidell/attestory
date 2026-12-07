"""``covered_flag_block``: an empty covered-flag refusal leaves a recorded block unchanged.

The file was ``tests/test_noncovered_sales_v78_switch.py``. Its tests of the
v78 switch between removed cores were retired in Stage 2A-3.
"""

from __future__ import annotations

from packages.derivation.source_authority import covered_flag_block


def test_empty_refusal_leaves_the_recorded_block_unchanged() -> None:
    code, missing = covered_flag_block(
        "SOURCE_SET_UNCLOSED",
        ["tax.us.2025.f1099b.covered-lt"],
        frozenset(),
        "BASIS_NOT_REPORTED_ON_COVERED",
    )
    assert code == "SOURCE_SET_UNCLOSED"
    assert missing == ["tax.us.2025.f1099b.covered-lt"]
