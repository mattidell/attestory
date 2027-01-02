"""Shared allowlists and helpers for the static collect-closure survey.

Runs the static survey (``tools/collect_closure_survey.py``) over a core package. A
``collect`` is acceptable when its source set is required closed at its own site, or when
every path from the subtotal it feeds to a form-field-bound symbol or attachment citizen
passes a rule held for that set. ``_flagged`` and ``_flagged_attachments`` are imported by
other modules (the gambling, W-2G and interest tests).

Stage 2A-3: the v61, v62 and v63 regressions compared removed packages and are retired
(docs/archive/stage-2a3-retired/core-b.md). On the current core (v1) the attachment
survey still flags exactly ``KNOWN_GAP_ATTACHMENTS_V63`` (each pinned live), and the
bound-line survey still flags exactly ``KNOWN_BOUND_LINE_SURVEY_V1`` (disjoint from
``KNOWN_GAP_LINE_2B``), catching any new unguarded bound-line collect. The live cases
are in tests/test_collect_closure.py and tests/test_closure_live_confirmation.py.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from tests.core_v1 import PACKAGE
from tools.collect_closure_survey import survey


P = "tax.us.2025."

# Known gap on v62 (pinned history): line 2b v8 publishes the taxable-interest total with
# when=true and cannot take a guard, so nine interest sets still publish a partial sum on v62
# (confirmed live in tests/test_collect_closure.py). Core v63 guards the subtotal rules line
# 2b reads, so the list is empty on v63 (test_core_v63_has_no_unexplained_path_to_a_bound_line).
KNOWN_GAP_LINE_2B = {
    P + s for s in (
        "f1099int.b1", "f1099int.b3", "f1099int.b10", "f1099oid.b1", "f1099oid.b5",
        "non-form-interest", "form1065-k1.box5",
        "scheduleb.adjustment.nominee", "scheduleb.adjustment.abp-adjustment",
    )
}

# The static graph over-approximates (it follows refs in branches that may not run); it
# flags these three although a rule downstream of each is held on the unclosed set. Each is
# now confirmed live on core v66 (tests/test_closure_live_confirmation.py): a complete return
# with one member recorded, closure answered against closure unanswered. Unanswered, the rule
# that reads the subtotal blocks with SOURCE_SET_UNCLOSED, the target line is absent, and no
# other published value differs from the answered run (no partial amount publishes).
#  - f1099div.7: Schedule 3 line 1 (50.00 answered) is held by schedule3-line1-direct-ftc.
#  - f1098e.1: Schedule 1 line 21 (100 answered) is held by sli-worksheet, and the Schedule 1
#    attachment is withheld with it.
#  - f1099int.b8: Form 1040 line 2a (100 answered) is held by form1040-line2a.
HELD_DOWNSTREAM = {
    P + "f1099int.b8",   # form1040-line2a
    P + "f1099div.7",    # schedule3-line1-direct-ftc
    P + "f1098e.1",      # sli-worksheet
}

# Known gap on v62 (pinned history), closed on v63 except KNOWN_GAP_ATTACHMENTS_V63 below.
# An attachment citizen
# (attachment.schedule-d, schedule-1, schedule-b, f8949) is a published output like a
# form-field-bound line, and it reads these subtotals without the closure guard the bound
# lines now carry. Found by the extended survey on core v62 (24 source sets). The
# nine line 2b interest sets also appear here, through Schedule B and Schedule 1.
KNOWN_GAP_ATTACHMENTS = {
    P + s for s in (
        # Schedule D reads the four non-wash 1099-B basis and proceeds subtotals
        "f1099b.covered-lt-basis", "f1099b.covered-lt-proceeds",
        "f1099b.covered-st-basis", "f1099b.covered-st-proceeds",
        # Form 8949 / Schedule D read the wash-sale sets (closure forced by member
        # validation, but the attachment itemization is not checked)
        "f1099b.covered-w-lt-adjustment", "f1099b.covered-w-lt-basis", "f1099b.covered-w-lt-proceeds",
        "f1099b.covered-w-st-adjustment", "f1099b.covered-w-st-basis", "f1099b.covered-w-st-proceeds",
        # Schedule 1 reads unemployment compensation (box 1)
        "f1099g.1",
        # Schedule B reads dividend box 1a
        "f1099div.1a",
        # Schedule 1 and Schedule B read the interest sets and the adjustments
        "f1099int.b1", "f1099int.b3", "f1099int.b10", "f1099int.b8", "f1099oid.b1", "f1099oid.b5",
        "non-form-interest", "form1065-k1.box5",
        "scheduleb.adjustment.nominee", "scheduleb.adjustment.abp-adjustment",
        # Schedule 1 reads Form 1099-K and the student loan interest worksheet
        "f1099k", "f1098e.1",
    )
}

# What still reaches an attachment unguarded on v63, each with its reason. Core v63 guards the
# subtotal rules the other 20 sets feed (tests/test_attachment_closure.py).
KNOWN_GAP_ATTACHMENTS_V63 = {
    # Schedule B reads dividend box 1a; its requirement reads dividends.ordinary-total, which
    # the guarded line 3b rule holds. Pinned live (test_held_set_publishes_no_attachment_amount_on_v63).
    P + "f1099div.1a",
    # Schedule 1 reads Form 1099-K; its requirement reads schedule1.top-entry (guarded). Pinned live.
    P + "f1099k",
    # Schedule 1 reads the student loan worksheet; its deduction rule is held by the guarded
    # sli-worksheet. Pinned live.
    P + "f1098e.1",
    # Schedule 1 reads line 8r. Counting the listed students whose scholarship is income of the
    # student only decides whether to ask the amount, and one is enough to ask. It adds nothing.
    P + "form8863.student-roster",
    # Schedule A's foreign tax parts. The tax recorded so far decides whether itemizing could
    # matter. The amount each part shows requires its family closed.
    P + "f1099int.b6", P + "f1099div.7",
    # Schedule 1, line 20, counts forms with pay put into a retirement plan. One is enough to take
    # it that a plan at work covers the person. It adds nothing.
    P + "w2-box12",
    # Line 1h counts a disability pension, less what was rolled over. Forms are counted unconfirmed only to
    # see whether any shows money left out of income. The amounts wait for the list.
    P + "f1099r.ira-fully-taxable", P + "f1099r.pension",
    # Sales with a basis not reported to the IRS, or with no Form 1099-B. Schedule D's lines read them
    # unconfirmed only as $0 when nothing was sold; with a sale recorded, each line requires its list closed.
    *(P + s for s in ("f1099b.noncovered-st", "f1099b.noncovered-lt", "f8949.no1099b-st", "f8949.no1099b-lt")),
    # Sales at a loss are counted only to see whether one is recorded when the person said there was one.
    # It adds nothing.
    *(P + f"f1099b.{kind}-{term}" for kind in ("covered", "covered-w", "code-b") for term in ("st", "lt")),
}

@cache
def _survey(package: Path) -> dict[str, Any]:
    return survey(package)


def _flagged(package: Path) -> set[str]:
    """Source sets whose subtotal reaches a bound field without passing a held rule."""
    out = _survey(package)
    return {
        e["source_set"] for e in out["inventory"]
        if e["auto_class"] == "unguarded" and e["reaches_bound_fields_unguarded"]
    }


def _flagged_attachments(package: Path) -> set[str]:
    """Source sets whose subtotal reaches an attachment citizen without passing a held rule."""
    out = _survey(package)
    return {e["source_set"] for e in out["inventory"] if e["reaches_attachments_unguarded"]}


# Bound-line source sets flagged by the static survey on core v1:
# - Two sets from HELD_DOWNSTREAM still over-approximated by the static graph
#   (f1099div.7 is now guarded directly on v1; the other two are confirmed live in
#   tests/test_closure_live_confirmation.py and tests/test_closure_question_coverage.py).
# - Nine sets added after v63 whose closure/readiness guards live in nested expressions or
#   downstream rules rather than a top-level require_closed on the collecting rule itself.
# Pinning the exact set ensures any newly introduced unguarded bound-line collect fails here.
KNOWN_BOUND_LINE_SURVEY_V1 = {
    P + s for s in (
        "f1098e.1",
        "f1099b.b4",
        "f1099b.covered-lt",
        "f1099b.covered-st",
        "f1099int.b8",
        "f1099int.b9",  # read unconfirmed only to notice an amount beside "I have none"; the total waits
        "form8863.student-roster",  # line 8r asks when one student is counted; no amount
        "f1099int.b6", "f1099div.7",  # read unconfirmed only to see if itemizing could matter; the deduction waits
        # Counted unconfirmed to see whether a form shows money left out of income. Lines 4a and 4b wait
        # for the list of IRA forms, 5a and 5b for the other, and total income for both.
        "f1099r.ira-fully-taxable", "f1099r.pension",
        "schedule-a.items",  # Schedule 3 line 1 asks when more foreign tax is listed than the forms show; no amount
        "w2-box12",  # one form with pay put into a plan is enough to take it that a plan covers the person; no amount
        "w2-box2",
        "w2-box4",
        "w2-box5",
        "w2-box6",
    )
}


def test_current_core_attachment_known_gaps_are_exactly_what_remains() -> None:
    assert _flagged_attachments(PACKAGE) == KNOWN_GAP_ATTACHMENTS_V63
    later = {P + "f1099r.ira-fully-taxable", P + "f1099r.pension", P + "form8863.student-roster",
             P + "f1099int.b6", P + "f1099div.7", P + "w2-box12",
             *(P + s for s in ("f1099b.noncovered-st", "f1099b.noncovered-lt", "f8949.no1099b-st", "f8949.no1099b-lt")),
             *(P + f"f1099b.{kind}-{term}" for kind in ("covered", "covered-w", "code-b") for term in ("st", "lt"))}
    assert KNOWN_GAP_ATTACHMENTS_V63 - later < KNOWN_GAP_ATTACHMENTS


def test_current_core_bound_line_survey_has_no_new_unguarded_sets() -> None:
    flagged = _flagged(PACKAGE)
    assert flagged == KNOWN_BOUND_LINE_SURVEY_V1
    assert flagged.isdisjoint(KNOWN_GAP_LINE_2B)
