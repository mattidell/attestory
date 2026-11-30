<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "sch8812-line2b",
  "status": "Closed 2026-11-30. Core v116, registry v114, release v114.",
  "retrospective": "docs/milestone-retrospectives/2026-11-30-sch8812-line2b.md",
  "scope": [
    "Schedule 8812 line 2b (Form 2555 lines 45 and 50: net foreign earned income and housing exclusions, and the housing deduction) is settled only by answers that cover both amounts, so line 2d and line 3 never publish while a housing deduction is unaccounted for",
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
on line 3. The Form 2555 clause in the displayed exclusion question asks
about the foreign earned income exclusion. The v115 rule for line 2d
reads the recorded territorial answer alone. It can publish zero even
when Schedule 1 records that an unsupported adjustment is present.
Line 3 also publishes if AGI resolves. The final broad-answers-prove
review parked A15 because the proof only covered the two territorial
components. This milestone makes line 2b's absence rest on evidence for
both Form 2555 amounts and then applies A15 to lines 2a and 2c.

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

Stage 1 findings are in the [P0 evidence](sch8812-line2b-evidence/p0.md).

1. Line 2b requires absence of both Form 2555 amounts for the return,
   including a joint spouse. Line 45 includes both kinds of exclusions
   net of allocable deductions, and line 50 is the housing deduction.
   The legacy CTC, SLI and ODC exclusions wording leaves at least the
   line 50 amount open. The EIC whole-form absence answer can establish
   both amounts. The saved SSA proposition covers foreign earned income
   and leaves the housing deduction open.
2. The scratch successor uses separate line 2a, 2b and 2c rules and sums
   them for line 2d. A15 establishes only the territorial components.
   A current explicit answer wins, and a corrected or retracted answer
   loses its prior standing. Unresolved or present Form 2555 amounts
   hold 2b, 2d and 3. A nonproving broad answer can leave a specific
   question without establishing an amount. The existing language
   and schemas suffice.
3. The CTC and ODC paths share the line 2d and line 3 computation.
   Their separate filer, spouse and earned-income gates do not establish
   those line amounts. The scratch successor retains those gates.
4. The scratch v116 replay covered 1,335 lists. Both cores saved 1,323
   and encountered the same 12 pre-run migration errors. None of the
   775 recorded fixture histories changed a visible page. All 215 new
   controls matched the component expectations. In 40 controls with
   consistent Form 2555 and Schedule 1 answers, v115 published line 2d
   while the existing Schedule 1 gate already held line 3. Scratch
   held both.

### Owner questions

- Should the fallback ask about amounts or filing the whole form?
  **Recommend asking about the two amounts**, naming the exclusion and
  deduction items, and explicitly including a spouse on joint returns.
- Should the territorial fallback ask one question or one per territory?
  **Recommend a single territorial question** scoped to Puerto Rico and
  Form 4563. The grouped recorded answer and A15 both cover the pair.
- Should the current EIC and SSA whole-form answers continue to be read
  at return scope for joint filers? **Recommend retaining that meaning**
  and making the joint scope explicit in new questions. Use the direct
  amount question when the SSA answer says a form is filed and a
  current explicit amount answer has yet to be recorded.

### Proposed tracks

1. Build and review the component rules and questions, including
   recording and correcting the direct answer through normal entry.
2. Assemble the successor core, registry and release, repeat the pinned
   replay on that surface, and review saved-return compatibility before
   closeout.

### Dispositions (foreman, 2026-11-30, under the owner's standing
direction to proceed on recommendations)

1. The fallback asks about the two Form 2555 amounts, naming the
   exclusion and deduction items and including a spouse on joint returns.
2. One territorial question, scoped to Puerto Rico and Form 4563.
3. The EIC whole-form absence answer covers both filers. An SSA answer
   that a form is filed prevents relying on the EIC proof. A legacy SSA
   absence assertion needs independent whole-form authority or the direct
   amount answer. The new questions state the joint scope. When no current
   answer or proof settles line 2b, ask about the two amounts. A current
   answer recording an amount holds the calculation and shows how to review
   or correct the recorded answer.

Tracks 1 and 2 run as one Track 1 (the component rules and the successor
surface are coupled).

## Contracts

- C1. The successor core, registry and release adopt separate line 2a, 2b
  and 2c rules, the line 2d sum and the new questions at the next unused
  versions; no published file is edited and no kernel or schema changes.
- C2. Line 2b is settled only by a current explicit answer or a current
  whole-form absence proof covering both Form 2555 lines 45 and 50; an
  unresolved or present amount holds lines 2b, 2d and 3.
- C3. A15 settles only lines 2a and 2c, from the current territorial
  answer.
- C4. A current explicit answer wins; a corrected or retracted answer stops
  settling; the filer, spouse and earned-income gates are unchanged.
- C5. No recorded return's saved page moves on the full-surface replay;
  every synthetic move is a line 2d or 3 that no longer publishes past an
  open Form 2555 amount or a question the record now answers; the error
  set is unchanged.
