<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "box7-reason-polish",
  "status": "Closed 2026-12-05. Core v125; content successors and projection change; ADR 0089 fifth amendment.",
  "retrospective": "docs/milestone-retrospectives/2026-12-05-box7-reason-polish.md",
  "scope": [
    "a page that explains a box 7 loss reads once per page, says which line is not worked out, and labels and links the box 7 question it asks"
  ],
  "non_goals": [
    "no change to any number, disposition or code, or to which rules refuse",
    "no per-sale box 7 recording and no code L row (owner-held)",
    "no kernel change; no edit to any published file"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/box7-reason-polish.md",
      "docs/phases/engine-breadth/milestones/box7-loss-reason.md#Decisions",
      "docs/phases/engine-breadth/milestones/box7-loss-reason.md#Outcome"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/box7-reason-polish.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/box7-reason-polish.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions",
      "docs/milestone-retrospectives/2026-12-05-box7-reason-polish.md"
    ]
  }
}
-->

# The Box 7 Loss Reason Reads Plainly on Every Line (2025)

Milestone key: box7-reason-polish.
Branch: milestone/box7-reason-polish-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-04.
Starting point: main after citation-labels-plain (core v124).
Expected target: unknown until P0; likely a content successor of the
eight box 7 loss check wordings and a projection change.

## What we are trying to accomplish

From core v123 a Schedule D line 16 refusal caused by a box 7 loss says
so and names the statement (box7-loss-reason). Its final review parked
three gaps a filer meets on the same page:

- On lines 21 and 7a the sentence "the line is not worked out" refers to
  line 16 but reads as if it meant the line the filer is looking at.
- Two statements with a box 7 loss repeat the full wording, once each.
- An unanswered box 7 question on another statement, shown beside a
  labelled reason, carries no statement label or link.

The useful outcome: each line names which line is not worked out, the
explanation of box 7 is said once with each affected statement named,
and every box 7 question on the page says which statement it asks about
and links to it.

## What we know

- Core v123 adds eight box 7 loss check successors with a rule-level
  `wording`; the projection explains their empty block per statement
  (ADR 0089 fourth amendment).
- ADR 0089 labels per-statement questions with the statement; the
  question-link gaps are inventoried in reason-question-links P0, held
  by the owner for saved-page rendering work (roadmap).
- The box 7 answer is recorded per statement, not per sale; that stays.

**What we do not know.** Where each of the three gaps comes from (the
wording, the projection's walk, the question collector); whether the
unlabelled question is the owner-held link gap or a separate label gap;
how many recorded lists and demo cases show each.

## Actions the team will take

1. **P0: census and design.** On core v124 with synthetic demo.* cases
   and the 775 recorded lists: for every page showing a box 7 loss
   reason, record every sentence and question on lines 16, 21, 7a and
   the other dependents, and classify each against the three gaps. Find
   the producing code for each. Recommend the smallest design and its
   version route, saying which ADRs bind it and whether any gap falls
   under the owner-held question-link hold. Stop before building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base.
4. **Fresh review, repair, close.** The full suite is the gate if
   `packages/derivation/` changes.

## P0 result

See the [P0 census and design](box7-reason-polish-evidence/p0.md). On
core v124 the v123 wording appears on all 15 recorded and 14 of 15 demo
line 16 refusals, and on the same 29 dependents (435 recorded and 406
demo line occurrences). Lines 21 and 7a draw that wording in full and
hide their own field sentences, so "the line is not worked out" reads as
the line on the page. Two demo lists with two loss statements repeat the
wording once per statement (0 recorded lists). An unanswered box 7
question is never labelled or linked on these walks (165 recorded lists,
3 demos); the mixed-family demo shows it beside the labelled loss
reason (0 recorded). The missing link is the owner-held
reason-question-links hold. The missing label is a separate ADR 0089
fail-closed gap. Recommended: core v125, registry/release v123, eight
wording successors naming Schedule D line 16, page grouping of repeated
wording, and labelling the box 7 question from v125. No new schema.
Amend ADR 0089 fourth amendment for the grouping and the label. Stop
here for Decide.

## Decisions

Foreman, 2026-12-04, on the P0 evidence.

1. **Route.** Core v125 with registry and release v123. Eight successors
   of the box 7 loss checks change only their rule-level `wording`
   (Decision 2). From v125 the projection draws the box 7 loss reason
   once per line with every affected statement's label (Decision 3) and
   labels the box 7 question (Decision 4). No new schema version, no
   kernel change, no number, disposition, code or refusal change.
2. **Wording.** "You answered yes to box 7 for each named statement,
   and each has a sale at a loss. Box 7 marks a sale whose loss is not
   allowed. This app cannot yet work out Schedule D line 16 when a
   statement with box 7 checked has a sale at a loss, so line 16 and the
   lines that use it are not worked out. If no sale on a named statement
   has box 7 checked, change your box 7 answer for it to no." It names
   line 16 on every line and reads the same for one statement or
   several.
3. **One reason per line.** Where a line's walk would show the same box
   7 loss reason for several statements, the page shows the sentence
   once with the statements' labels together, in entry order.
4. **Label the box 7 question.** From v125 an unanswered box 7 question
   on these walks carries its statement's label, whether or not a loss
   reason is beside it (165 recorded lists). It still has no link: the
   link is the owner-held reason-question-links hold and stays parked.
5. **ADR.** Decisions 3 and 4 need a fifth amendment of ADR 0089,
   proposed with Track 1 and accepted by the owner on 2026-12-05.
6. **Live controls** (P0 evidence): each fails on v124: lines 16, 21 and
   7a on a one-loss start show the new wording; a two-statement loss in
   one and in two families shows one sentence with both labels; the
   mixed-family case and an unanswered-alone case label the box 7
   question. On the 775 recorded lists only the 15 loss refusals and the
   165 lists with an unanswered box 7 question change, and only in those
   sentences and labels.

## Outcome

From core-calculations v125 (registry and release v123) the eight Form
1099-B box 7 loss checks carry the Decision 2 wording, which names
Schedule D line 16 on every line and reads the same for one statement or
several. The projection marks each box 7 loss reason with a declared
grouping key, and the saved page draws that sentence once per line with
the statements' labels together in entry order. The page joins reasons
that share the key and an equal recorded sentence and never selects its
renderer by wording; a model without the key is served the previous
page bytes. An unanswered box 7 question on these walks carries its
statement's label, one per unanswered statement, still without a link
(the owner-held reason-question-links hold). No number, disposition,
code or refusal changes; no schema version or kernel change. On the 775
recorded lists only the 15 loss refusals and the 165 lists with an
unanswered box 7 question change, and only in those sentences and
labels. See the [Track 1 evidence](box7-reason-polish-evidence/track1.md).
