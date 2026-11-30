<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "capture-once-inventory",
  "status": "Open 2026-11-30. P0.",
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

Pending P0.

## Contracts

Pending P0.
