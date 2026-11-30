<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "broad-answers-prove",
  "status": "Open 2026-11-30. P0.",
  "scope": [
    "for each overlapping-answer pair parked by capture-once-inventory, establish from the local instructions which answer implies which, and in which direction only",
    "where a recorded broad answer proves a narrower question (for example, no Schedule 1 adjustments on lines 24a-24z proves no line 24z write-in for the SSA worksheet), the return uses it and stops asking the narrower question",
    "explicit narrower answers keep precedence; with neither answer recorded the return asks as today"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to the arithmetic of any line",
    "no two-way merging of questions whose meanings differ; no new contradiction blocks"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/capture-once-inventory.md",
      "docs/phases/engine-breadth/milestones/eic-claimable-derived.md",
      "docs/milestone-retrospectives/2026-11-30-capture-once-inventory.md"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/eic-claimable-derived.md",
      "docs/phases/engine-breadth/milestones/capture-once-inventory.md",
      "docs/phases/engine-breadth/milestones/broad-answers-prove.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/broad-answers-prove.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-30-capture-once-inventory.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# A Broad Answer Settles the Narrower Question (2025)

Milestone key: broad-answers-prove.
Branch: milestone/broad-answers-prove-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-30.
Starting point: main at `670dd93fa` (core v114, registry v112, release v112).
Expected target: a successor core; no ADR expected.

## What we are trying to accomplish

capture-once-inventory found answers the filer gives twice in different
scopes: the Schedule 1 lines 24a-24z absence and the SSA worksheet's line
24z write-in absence; grouped scope answers; overlapping valid-SSN
answers; the credit's age-25-under-65 question and the age-65 question;
the direct foreign tax credit's line 17 absence and the narrower Schedule
2 absence. It deferred them until each pair's implications were known.
The owner's direction is not to ask for what the record already holds.
This milestone settles, pair by pair, which recorded answer proves which
other, and applies the one-way effective-answer pattern
(answers-record-proves, eic-claimable-derived) where it holds.

## Stages

1. **P0 (design, no build).** On core v114, for every pair named above and
   any further pair P0 finds: the two questions' exact scopes cited from
   the local instructions; which answer values imply which (one-way,
   two-way, or none); what readers each answer has. For each implication
   that holds: the proof and effective rules it needs, and which recorded
   and synthetic returns change, none newly blocking. Prove the applicable
   set on a scratch successor with a full-surface replay in parallel
   shards, pinned census and error set, and controls (explicit narrower
   answer wins; neither answer asks; a corrected broad answer stops
   proving). Stop for owner questions only where a pair's meaning is a
   product choice.
2. **Tracks (build)**, set after P0, each with a fresh review and repair;
   then closeout, final review, merge.

## Decisions

Pending P0.

## Contracts

Pending P0.
