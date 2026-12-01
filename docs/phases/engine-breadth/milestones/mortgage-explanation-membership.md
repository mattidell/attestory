<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "mortgage-explanation-membership",
  "status": "Closed 2026-11-30. Projection change only; no schema, package or kernel change.",
  "retrospective": "docs/milestone-retrospectives/2026-11-30-mortgage-explanation-membership.md",
  "scope": [
    "the mortgage borrowing explanation shows every current answer conflict for a report linked to more than one borrowing, not whichever relationship the finding walk visited last",
    "every current report-specific payment comparison for a borrowing is shown, and consumedFindingIds names the findings actually consumed, independent of the hash seed"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to any line value or to which returns compute",
    "no other parked mortgage item (multiple Form 1098 support, allocation above the debt limit)"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/mortgage-explanation-membership.md",
      "docs/phases/engine-breadth/milestones/f1098-box-order.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/mortgage-explanation-membership.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-30-mortgage-explanation-membership.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# The Mortgage Explanation Shows Every Conflict and Comparison (2025)

Milestone key: mortgage-explanation-membership.
Branch: milestone/mortgage-explanation-membership-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-30.
Starting point: main at `f49226166`.
Expected target: a projection change; a new presentation schema version
only if the current one cannot carry the rows.

## What we are trying to accomplish

f1098-box-order parked two places in `_mortgage_borrowing_explanation`
(`packages/derivation/presentation_projection.py`) where the order of a
set walk decides which records the filer sees:

1. A report linked to two borrowings takes `answerConflicts` from
   whichever relationship is visited last, so a recorded conflict on one
   borrowing can vanish from the page.
2. Two report-specific payment comparisons for one borrowing overwrite
   one fact-type slot in `recordedApplicableClaims`, which also changes
   `consumedFindingIds`.

A page that hides a recorded conflict tells the filer their answers agree
when they do not.

## Stages

1. **Track 1 (design, then build).** First, in the evidence: how each
   field is read (by the page, tests, any schema), what each overwrite
   loses, and the membership rule. Recommended: show every current
   conflict, each naming its borrowing; key each comparison by report and
   borrowing so none overwrites another, with `consumedFindingIds` the
   findings actually consumed. Proceed on the recommendation unless the
   evidence shows it is wrong. Then build it with live controls (one
   report, two borrowings, a conflict on one; two reports, two
   comparisons, one borrowing) that fail on the base under either walk
   order, and show on the mortgage synthetic cases and recorded returns
   that nothing else moved.
2. Fresh review and repair; closeout, final review, merge. Full suite is
   the gate (a `packages/derivation/` change).

## Outcome

A report's `answerConflicts` now merges the conflicts of every borrowing
it is linked to; each row names its borrowing, and the page's existing
scope text carries the borrowing label. `recordedApplicableClaims` keys
a claim by its fact type plus any identity keys beyond borrowing and tax
year, so two reports' payment comparisons keep separate slots; two
current findings in one slot raise an error rather than one hiding the
other. The claims are listed in key order, and `consumedFindingIds` is
the sorted set of claims in the line 8a closure. Published
presentation-model schemas leave this block unconstrained, so no schema
or page template changed. Twelve before-and-after projections have equal
derivation reports; only these fields moved, and only on synthetic cases
with a conflict or a report-specific comparison. See the
[Track 1 evidence](mortgage-explanation-membership-evidence/track1.md).

## Contracts

- C1. Every current answer conflict of a report is shown, attributed to
  its borrowing, whatever the walk order.
- C2. No payment comparison overwrites another; `consumedFindingIds` is
  the set actually consumed and is seed-independent.
- C3. Only these two fields (and any field that must carry the new
  attribution) change; no line value, block code or other block moves on
  recorded or synthetic returns. Any new schema is a new version; no
  published file is edited; no kernel change.
