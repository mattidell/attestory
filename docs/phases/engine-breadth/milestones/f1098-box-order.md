<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "f1098-box-order",
  "status": "Closed 2026-11-30. Projection change only; core v116, registry v114, release v114 stand.",
  "retrospective": "docs/milestone-retrospectives/2026-11-30-f1098-box-order.md",
  "scope": [
    "the mortgage borrowing explanation lists its Form 1098 box observations in box order, and every other list in that block in a stated order, whatever the process hash seed",
    "any other presentation-model list whose order follows set iteration is listed; same-shaped fixes in packages/derivation/presentation_projection.py are made, others are parked"
  ],
  "non_goals": [
    "no kernel, schema, content or package change; no edit to any published file",
    "no change to any value, sentence or block membership, only list order"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/f1098-box-order.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/f1098-box-order.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-30-f1098-box-order.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# Form 1098 Boxes Show in Box Order (2025)

Milestone key: f1098-box-order.
Branch: milestone/f1098-box-order-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-30.
Starting point: main at `611a5a1c8` (core v116, registry v114, release v114).
Expected target: a projection change only; no core successor, no ADR.

## What we are trying to accomplish

The mortgage borrowing explanation
(`mortgageBorrowingExplanation.reports[].boxObservations`) is built by
iterating the run's current finding ids, a set of strings. Its order
therefore follows the process hash seed, so boxes 2 and 3 can swap
between two projections of the same run. sch8812-line2b parked this
after evidence captures had to fix `PYTHONHASHSEED`. A page that reads
the same record should draw it the same way every time.

## Stages

1. **Track 1 (build).** Inventory every list in the presentation model
   built by `packages/derivation/presentation_projection.py` whose order
   follows set or dict-of-set iteration. Give the mortgage borrowing
   explanation's lists a stated order (box observations by box number;
   the others by a key the builder names and justifies). Fix any other
   such list with the same shape of change; park the rest in the
   roadmap. A test fails if the order depends on the hash seed. Show
   that no value, sentence or membership changed on recorded and
   synthetic returns.
2. Fresh review and repair; closeout, final review, merge. Full suite is
   the gate (a `packages/derivation/` change).

## Outcome

Track 1 orders the borrowing block's lists in
`packages/derivation/presentation_projection.py`: box observations by
box number, then by finding identity, and relationships and effective
answers by their identity. The inventory found no other seed-dependent
list in the presentation model. Two paths choose members by set order
(a report's `answerConflicts` and one `recordedApplicableClaims` slot);
on those paths the same record can still give a different set of
entries under another hash seed, and fixing them changes membership, so
both are parked in the roadmap
([Parked work](../engine-breadth-roadmap.md#parked-work-and-open-questions)). See
the [Track 1 evidence](f1098-box-order-evidence/track1.md).

## Contracts

- C1. Every list in `mortgageBorrowingExplanation` has an order stated in
  code and independent of the hash seed; box observations follow box
  number. The order applies to the entries each list receives; the two
  set-order selections of which entries a list receives are parked (see
  Outcome).
- C2. Only list order changes: the same members, values and text, on the
  same runs. No kernel, schema, content or published-file change.
- C3. A test, honest about fast or live within the fast-lane budget,
  fails when that order depends on the hash seed.
- C4. Every other seed-dependent presentation list found is fixed here or
  named in the roadmap's parked list.
