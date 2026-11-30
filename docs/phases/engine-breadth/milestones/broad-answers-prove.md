<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "broad-answers-prove",
  "status": "Closed 2026-11-30. Core v115, registry v113, release v113.",
  "retrospective": "docs/milestone-retrospectives/2026-11-30-broad-answers-prove.md",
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

P0 findings and final review disposition ([P0 evidence](broad-answers-prove-evidence/p0.md),
[Track 1 evidence](broad-answers-prove-evidence/track1.md)).

1. **Fourteen narrower facts use a one-way proof.** A current recorded
   answer settles each one in the stated direction under its declared
   meaning (pair table rows A1–A14). Where the narrower fact has a question
   of its own, the proof also answers that question. Where it is one member
   of a grouped sentence, the proof answers that member's part only, and
   every other part of the sentence stays asked or gated:
   - Schedule 1 lines 24a–24z absent proves no line 24z write-in.
   - No line 20 IRA deduction proves no traditional IRA deduction to
     coordinate with benefits.
   - No Schedule 2 Part II tax proves no line 15 deduction.
   - No Schedule 2 amount on line 17 proves no Part I line 1a or 1z amount.
   - Line 12a "No" proves the SLI "not claimed" answer.
   - A credit or senior valid-SSN "yes" proves the ODC or CTC SSN-or-ITIN
     answer for the same person. The CTC and ODC spouse answers prove each
     other.
   - The credit's "no unsupported situations" proves the three "no Form
     2555" answers. The SSA answer proves the SLI and ODC ones.
   - The SSA PR/AS answer proves the Form 4563 and SLI PR answers. The SLI
     and SSA Form 4563 answers prove each other. The explicit CTC answer
     proves both, and the SLI PR answer.

   The SLI and CTC grouped sentence asks whether the filer claimed the
   foreign earned income exclusion (Form 2555) or excluded income as a bona
   fide resident of Puerto Rico or American Samoa (Form 4563). Its members:
   - A10, `sli-scope.no-form-2555`: the proof (no Form 2555 filed) covers
     the Form 2555 part. The Puerto Rico and Form 4563 parts are the
     separate SLI members below, asked until recorded or proven.
   - A13, `sli-scope.no-form-4563`, and A14,
     `sli-scope.no-puerto-rico-or-samoa-income`: the proof covers the Form
     4563 or Puerto Rico part only. The Form 2555 part is
     `sli-scope.no-form-2555`, asked until recorded or proven by a Form
     2555 answer (A10).
   - A15 is parked. The SSA PR/AS answer covers Schedule 8812 lines 2a
     and 2c. Line 2d also sums line 2b, which includes Form 2555 lines
     45 and 50. Downstream credit gates do not settle that amount before
     lines 2d and 3 can publish. The successor uses v114's line 2d.
2. **Not applied:** the credit and standard-deduction age answers (no
   implication); the credit and senior SSN answers (they differ on the due
   date and on card legend vs validity); and the SLI and CTC grouped
   exclusion answers as proof of other programs' Form 2555 or PR answers
   (displayed sentence and title differ). Members of one grouped
   sentence are already asked once. Different people, different lines and
   contrapositive proofs are also not applied (rows N1–N16).
3. **The existing language suffices.** The scratch design uses one
   `source_nonempty` helper per source answer and one effective rule per
   narrow fact. A current explicit narrow answer wins. Otherwise a proving
   helper gives `yes`. Otherwise the existing question is named. Consumer
   reads move to the effective symbol. No kernel, schema or rule-language
   change is needed. The current scratch and published candidates use core
   v115, registry v113 and release v113.
4. **Replay.** The [Track 1 replay](broad-answers-prove-evidence/track1.md#replay)
   compared 1,120 lists on v114 and published v115. Both saved 1,108
   and returned the same 12 migration errors. No recorded saved page
   moved. Of 199 milestone synthetic histories, 58 changed, and all
   788 fields that resolved agree with the fully answered v114 templates.
   The [historical P0 pins](broad-answers-prove-evidence/replay-pins.json)
   describe the original scratch package.

### Owner questions (P0 recommendations)

1. Grouped exclusion answers: should the displayed sentence or the fact
   title govern? **Recommend:** the displayed sentence. Apply N3–N5 only
   after a wording and title alignment milestone.
2. Credit and senior SSN answers: should they be reconciled? **Recommend:**
   not in this milestone. Park as an identification-capture question.
3. Should a recorded present answer settle the broader question?
   **Recommend:** no.
4. Line 12a helper: should the v113 helper be reused? **Recommend:** add a
   shared helper and leave v113's in place.

### Dispositions (foreman, 2026-11-30, under the owner's standing
direction to proceed on recommendations)

1. The displayed sentence governs; the rows that need wording and title
   alignment are not applied and are parked.
2. Not reconciled here; parked as an identification-capture question.
3. No: a recorded present answer does not settle the broader question.
4. A new shared line 12a helper; the published v113 helper stays.
5. Park A15 until there is separate return-wide evidence covering both
   Form 2555 amounts on Schedule 8812 line 2b, including the housing
   deduction. Keep the explicit CTC answer as a source for rows A12–A14.

## Contracts

Adopted with the final review repair:

- C1. The successor core adopts the 17 proof helpers, the 14 effective
  rules and the eight consumer successors at the next unused versions. No
  published file is edited and no kernel file changes.
- C2. A current explicit narrower answer takes precedence and no source is
  read for it.
- C3. A proof requires the current proving value of the source answer.
  A correction to that value proves. When no source has the current
  proving value and the explicit narrower answer is absent, the narrower
  question is asked exactly as on v114.
- C4. No recorded return's saved fields move on the full-surface replay.
  A saved field changes only from blocked by dropping proven narrower
  questions. The error set is unchanged.
- C5. Existing acts, question ids and older cores' replay stay as they are.

## Proposed tracks

1. **Track 1: publish the applied set** in one successor core. The SSA and
   SLI consumers are shared across rows, so splitting would publish them
   twice. The track includes tests through the saved input path for every
   narrow fact and source, a full-surface replay against the published core
   with the current census, pinned error set and controls, and a fresh
   review and repair.
2. **Closeout**, final review and merge. Owner questions 1–3 are parked on
   the roadmap unless answered first.
