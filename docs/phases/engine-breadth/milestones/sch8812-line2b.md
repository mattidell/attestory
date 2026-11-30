<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "sch8812-line2b",
  "status": "Open 2026-11-30. P0.",
  "scope": [
    "Schedule 8812 line 2b (Form 2555 lines 45 and 50: the foreign earned income exclusion and the housing deduction) is settled only by answers that cover both amounts, so line 2d and line 3 never publish while a housing deduction is unaccounted for",
    "if P0 shows the answers can then settle lines 2a, 2b and 2c separately, re-apply the parked broad-answers-prove A15 proof for lines 2a and 2c",
    "explicit answers keep precedence; returns the engine cannot handle keep blocking with a question"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no computation of Form 2555 amounts; returns with a Form 2555 amount stay refused or blocked as today",
    "no change to the arithmetic of any line"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/broad-answers-prove.md",
      "docs/milestone-retrospectives/2026-11-30-broad-answers-prove.md"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/broad-answers-prove.md",
      "docs/phases/engine-breadth/milestones/sch8812-line2b.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/sch8812-line2b.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-30-broad-answers-prove.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# Schedule 8812 Line 2b Counts the Housing Deduction (2025)

Milestone key: sch8812-line2b.
Branch: milestone/sch8812-line2b-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-30.
Starting point: main at `199ba2863` (core v115, registry v113, release v113).
Expected target: a successor core; no ADR expected.

## What we are trying to accomplish

Schedule 8812 line 2d adds back lines 2a (Puerto Rico income), 2b (Form
2555 lines 45 and 50) and 2c (Form 4563 line 15) to figure modified AGI
on line 3. The child tax credit's exclusion question asks only whether the
filer claimed the foreign earned income exclusion. A filer who answers
"not claimed" but takes a Form 2555 housing deduction gets line 2d and
line 3 published as if line 2b were zero, while line 19 stays blocked
(broad-answers-prove final re-review; the gap exists on v114 and v115).
broad-answers-prove parked its A15 proof for the same reason. This
milestone makes line 2b's absence rest on answers that cover both Form
2555 amounts, then re-applies A15 for lines 2a and 2c if the pieces allow.

## Stages

1. **P0 (design, no build).** On core v115: the line 2a, 2b, 2c and 2d
   rules, facts, questions and gates (CTC and ODC paths, filer and
   spouse); every answer in the content that speaks to Form 2555 and
   which of lines 45 and 50 it covers, cited from the local Form 2555,
   Schedule 8812 and Form 1040 instructions; a design in which line 2b is
   settled only when both amounts are known absent (reusing an existing
   answer that covers the whole of Form 2555 where one exists, otherwise
   a reworded successor question); whether lines 2a, 2b and 2c can then
   be settled separately so A15 applies to 2a and 2c; which recorded and
   synthetic returns change, and that every change is a line 2d or line 3
   that should not have published, or a question the record now
   answers. Prove on a scratch successor with a full-surface replay in
   parallel shards, pinned census and error set, and controls (a
   housing-deduction-only return; exclusion-only; both; neither; explicit
   answers; corrected answers). Stop for owner questions only where the
   question wording is a product choice.
2. **Tracks (build)**, set after P0, each with a fresh review and repair;
   then closeout, final review, merge.

## Decisions

Pending P0.

## Contracts

Pending P0.
