<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "eic-claimable-derived",
  "status": "Open. P0 chartered.",
  "retrospective": null,
  "scope": [
    "the earned income credit 'not claimable as a dependent' answer is taken from the line 12a 'someone can claim you' answer when that answer is recorded, so the filer is not asked the same thing twice (Pub. 596 Rule 12)",
    "an explicit not-claimable answer still wins; with neither answer recorded, the return asks as it does today",
    "uses the effective-answer pattern from answers-record-proves; P0 decides whether that suffices"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to the arithmetic of any line",
    "no other derived answers"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/eic-answer-questions.md",
      "docs/phases/engine-breadth/milestones/answers-record-proves.md",
      "docs/milestone-retrospectives/2026-11-29-answers-record-proves.md"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/eic-answer-questions.md",
      "docs/phases/engine-breadth/milestones/answers-record-proves.md",
      "docs/phases/engine-breadth/milestones/eic-claimable-derived.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/eic-claimable-derived.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-29-answers-record-proves.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# The Credit Stops Re-Asking Whether Someone Can Claim You (2025)

Milestone key: eic-claimable-derived.
Branch: milestone/eic-claimable-derived-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-29.
Starting point: main at `a4db0e9f8` (core v112, registry v110, release v110).
Expected target: a successor core; no ADR expected.

## What we are trying to accomplish

The earned income credit asks whether the filer can be claimed as a
dependent, and line 12a already asks whether someone can claim them.
Publication 596 Rule 12 makes these the same question, but content could not
prefer one answer and fall back to another (eic-answer-questions Decision
4), so the filer answers both. answers-record-proves built an
effective-answer rule from accepted parts that reads a recorded answer and
otherwise another source. This milestone applies it: the credit uses its own
answer when recorded, otherwise the line 12a answer, otherwise asks.

## Stages

1. **P0 (design, no build).** On core v112: the current not-claimable and
   line 12a facts, rules and questions (including spouse forms on a joint
   return); whether the two answers match in meaning for every filer the
   credit admits; what an effective-answer rule would read and pin; which
   recorded and synthetic returns change, and that none that publishes
   today newly blocks; what happens when the two answers disagree. Prove on
   a scratch successor with a full-surface replay in parallel shards,
   pinned census and error set, and controls. Stop for owner questions
   only if the language cannot express it.
2. **Tracks (build)**, set after P0, each with a fresh review and repair;
   then closeout, final review, merge.

## Decisions

## Tracks
