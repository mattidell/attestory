<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "claim-names-statement",
  "status": "Closed 2026-11-30. Projection and page change only; no schema, content bundle or kernel change.",
  "retrospective": "docs/milestone-retrospectives/2026-11-30-claim-names-statement.md",
  "scope": [
    "each row of the saved page's borrowing-wide answer list that belongs to one statement names that statement, so two reports' payment comparisons and support-marker rows no longer repeat one sentence",
    "rows that belong to the borrowing as a whole keep their current wording"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to any line value, block code or to which returns compute",
    "no other parked mortgage item (multiple Form 1098 support, allocation above the debt limit, the restored Form 1098 contradiction sentence)"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/claim-names-statement.md",
      "docs/phases/engine-breadth/milestones/mortgage-explanation-membership.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/claim-names-statement.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-30-claim-names-statement.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# Each Borrowing-Wide Answer Names Its Statement (2025)

Milestone key: claim-names-statement.
Branch: milestone/claim-names-statement-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-30.
Starting point: main after mortgage-explanation-membership.
Expected target: a projection and page change; a new presentation schema
version only if a published one constrains the rows.

## What we are trying to accomplish

mortgage-explanation-membership keyed `recordedApplicableClaims` by fact
type plus identity keys, so two reports' payment comparisons keep
separate slots. The saved page (`packages/presentation/pages/citation-walk.v1.html`)
draws each claim only as its title and value, so those two rows, and the
support-marker rows, read as the same sentence twice. The filer cannot
tell which Form 1098 each row is about. That milestone parked it as a
page change.

## Stages

1. **Track 1 (design, then build).** First, in the evidence: which claim
   fact types carry a statement identity key, what label each key
   resolves to (the existing recorded-entity label, with the payer when
   labels repeat, as the report cards already do), and every reader of
   `recordedApplicableClaims` (page, harness copy, recorded replay key
   order, tests). Recommended: the projection adds a statement label to
   each claim whose slot has a statement key, and the page appends it to
   the row ("… — for <statement>"); borrowing-wide claims are unchanged.
   Proceed on the recommendation unless the evidence shows it is wrong.
   Then build it with live controls (two reports, two payment
   comparisons, one borrowing; a support marker on one report) that fail
   on the base, and show on the mortgage synthetic cases and recorded
   returns that nothing else moved.
2. Fresh review and repair; closeout, final review, merge. Full suite is
   the gate (a `packages/derivation/` change).

## Outcome

Each claim in `recordedApplicableClaims` whose identity keys name a
statement carries `statementLabel`, the same heading as that statement's
report card (statement label, payer label, tax year). Both page copies
insert "— for <heading>" between the row's value and its consumption
clause; claims with no statement key carry
no label and render as before. The v4 explanation validator requires the
label exactly on statement-keyed claims, and earlier explanation versions
refuse it. Published presentation-model schemas leave the block
unconstrained, so no schema changed. Twelve before-and-after projections
have equal derivation reports and equal models once the label is
removed. Statements whose label and payer both repeat share one heading,
so their rows still match (C1). See the
[Track 1 evidence](claim-names-statement-evidence/track1.md).

## Contracts

- C1. Every claim row that belongs to one statement names that statement
  on the page, with the same label the report card for that statement
  uses; two such rows never render the same text when their report cards'
  headings differ. Two statements whose label and payer both repeat share
  one card heading, so their rows also match; telling them apart is the
  roadmap's parked repeated-label decision (ADR 0089), not this milestone.
- C2. Claims with no statement key render exactly as before.
- C3. Only the claim rows (and any field that carries the label) change;
  no line value, block code or other block moves on recorded or
  synthetic returns. Any new schema is a new version; no published file
  is edited; no kernel change.
