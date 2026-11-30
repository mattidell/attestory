<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "capture-once-inventory",
  "status": "Closed 2026-11-30. Core v114, registry v112, release v112.",
  "retrospective": "docs/milestone-retrospectives/2026-11-30-capture-once-inventory.md",
  "scope": [
    "inventory every amount or answer the 2025 content captures in more than one form outside the sale stacks ADR 0092 covers (ADR 0054 and ADR 0061 twin and triple scalars, and any other duplicate capture found)",
    "classify each as a named model boundary with a known direction of flow, or a workaround that should capture once and derive",
    "retire the workarounds P0 shows can be retired the way sale-amounts-once did, each with a migration that keeps every recorded return's result explained"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to the arithmetic of any line",
    "no new filer-facing questions"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/sale-amounts-once.md",
      "docs/milestone-retrospectives/2026-11-29-sale-amounts-once.md"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/sale-amounts-once.md",
      "docs/phases/engine-breadth/milestones/capture-once-inventory.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/capture-once-inventory.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-29-sale-amounts-once.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# Every Amount Is Captured Once (2025)

Milestone key: capture-once-inventory.
Branch: milestone/capture-once-inventory-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-30.
Starting point: main at `be97041c9` (core v113, registry v111, release v111).
Expected target: a successor core if P0 finds a retirable duplicate; an ADR
amending ADR 0054 or ADR 0061 if a retirement needs a migration.

## What we are trying to accomplish

The owner's direction (2026-11-27) is that an amount is captured once. A
value may be stored in two forms only across a deliberate model boundary
whose direction of flow is known. sale-amounts-once retired the per-column
sale companions (ADR 0092). The roadmap parks every other twin and triple
scalar shape (ADR 0054 and ADR 0061 provisions outside the sale stacks) as an
open architecture question; nobody has inventoried them. This milestone
inventories them, names a boundary for each one that should stay, and
retires the ones that are workarounds.

## Stages

1. **P0 (design, no build).** On core v113: list every fact type, field or
   scalar that holds the same amount or answer as another recorded value
   (twin and triple scalars, companion facts, consistency checks that
   exist only to keep two copies equal, questions that re-ask a recorded
   value). For each: what records it, what reads it, what check guards it,
   and whether it is a boundary (name it and the direction of flow) or a
   workaround. For each workaround: whether the sale-amounts-once pattern
   (derive from the single capture, retire the companion, migrate) applies,
   what a migration would change on recorded and synthetic returns, and
   whether the rule language can express it. Prove the first candidate on
   a scratch successor with a full-surface replay in parallel shards,
   pinned census and error set, and controls. Stop for owner questions
   where a boundary is a product choice.
2. **ADR, if needed**, amending ADR 0054 or ADR 0061 for the retirement and
   its migration.
3. **Tracks (build)**, set after P0, each with a fresh review and repair;
   then closeout, final review, merge.

## Decisions

- **P0 inventory.** Core v113 has no adopted non-sale reader of the
  scalar companions introduced by ADR 0054 and ADR 0061. ADR 0092 already
  succeeds those sale stacks. Independent Form 1099-R boxes 1 and 2a,
  SSA-1099 boxes 3/4/5, and Form 1099-K reported gross versus the
  reconstructed amount cross source-to-admission boundaries. Their
  consistency checks protect evidence that could disagree.
- **P0 candidate.** A positive current residual Form 1099-B box 4 total
  establishes presence for that same return-level bucket. Existing
  rule selection can supply the affirmative to line 25b, preserve an
  explicit recorded answer, and keep the existing question when the
  amount is zero or missing. Statement-level amounts and independent
  scope questions keep their own meanings. The [P0 evidence](capture-once-inventory-evidence/p0.md)
  records the inventory, candidate and replay.
- **P0 replay.** Both cores saved 909 of 921 lists and kept the same 12
  error signatures. All 775 recorded lists kept their saved fields.
  The targeted positive-total-only case is the sole list whose saved
  fields moved, on line 25b and its payment dependents.
- **P0 migration.** The candidate reads existing v113 histories as
  recorded. It needs no rewrite, inferred persisted assertion, or
  retirement of historical question ids. Existing explicit `no`
  continues to exclude the unresolved amount in a disagreement. A
  positive residual amount with a missing presence answer is the
  one changed acceptance path. This revises Decision 4 of the
  [box 4-only milestone](f1099b-box4-only.md#decisions) for a successor core.

### Owner questions

1. Should a residual box 4 amount already recorded as a positive total
   settle the presence question for its bucket? **Recommend yes.**
   Preserve explicit `no`, preserve the amount question after explicit
   `yes` without an amount, and ask presence when the record is silent
   or zero.
2. Should adoption include a correction policy for legacy explicit
   `no` beside a positive residual total? **Recommend keeping the
   explicit answer in this milestone.** Decide any conflict policy
   against both meanings and their lineage in a separate design.
3. Should grouped scope answers, overlapping valid-SSN answers, the
   childless EIC and standard-deduction age questions, and the direct FTC
   line 17 and Schedule 2 regular-tax-addition absences move to shared
   upstream capture? Grouped scope includes the Schedule 1 lines 24a–24z
   absence and the SSA worksheet's narrower line 24z write-in absence.
   **Recommend deferring.** First establish
   exactly which predicates are equivalent, which implications are
   one-way, and how each existing scoped and contradictory answer
   would migrate.

### Dispositions (foreman, 2026-11-30, under the owner's standing
direction to proceed on recommendations)

1. Yes: a positive recorded residual box 4 total settles presence for its
   bucket; explicit `no` and explicit `yes` keep their meaning; a silent or
   zero record still asks.
2. Keep the explicit answer; a conflict policy is parked.
3. Deferred and parked on the roadmap.

## Contracts

- C1. The successor core adopts the proof and effective-presence rules and
  the line 25b successor at the next unused versions; no published file is
  edited and no kernel file changes.
- C2. Explicit recorded presence answers take precedence over the proof.
- C3. A zero or missing residual total leaves the presence question asked
  exactly as on v113.
- C4. No recorded return's saved fields move on the full-surface replay;
  any synthetic list that moves is named with its cause; the error set is
  unchanged.
- C5. Existing acts and question ids are kept; older cores stay
  replayable by their pins.

## Proposed tracks

Tracks 1 and 2 run as one Track 1 (small and coupled).

1. **Residual box 4 successor.** Adopt the proof and effective-presence
   rules, the line 25b successor, and the exact inherited loader
   declarations. Keep the prompt for the unresolved branch. Pin
   explicit-answer, absence, correction, provenance and statement
   separation controls; no arithmetic change.
2. **Recorded-return adoption.** Keep existing acts and question ids.
   Reuse the pinned replay census and error set against the published
   successor. Verify that only the named amount-only branch can change
   a return and that older-core replay stays available.

Each track receives fresh review and repair under Stage 3. Grouped scope
and identification capture remain design questions pending their own
authority and migration evidence.
