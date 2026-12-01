<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "tiebreaker-step-shown",
  "status": "Closed 2026-12-01. Projection and page change only; no schema, content bundle or kernel change.",
  "retrospective": "docs/milestone-retrospectives/2026-12-01-tiebreaker-step-shown.md",
  "scope": [
    "when a child more than one person could claim is decided by the tie-breaker rules, the saved page says which tie-breaker step decided it and who it went to",
    "lines whose result does not depend on a tie-breaker read as before"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to any line value, block code, pin or to which returns compute",
    "no new tie-breaker coverage (Form 8332, decree releases, more than one other claimant, unsettled equal-AGI ties stay outside the class)"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/tiebreaker-step-shown.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/tiebreaker-step-shown.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-12-01-tiebreaker-step-shown.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# The Page Names the Tie-Breaker Step That Decided a Child (2025)

Milestone key: tiebreaker-step-shown.
Branch: milestone/tiebreaker-step-shown-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-01.
Starting point: main after citation-labels.
Expected target: a projection and page change; content only if the
deciding step is not already a finding the projection can read.

## What we are trying to accomplish

"A Child More Than One Person Could Claim (2025)" decides such a child
with the tie-breaker rules (parent over non-parent, then the parent the
child lived with longer, then higher AGI, and so on). The roadmap parks:
"No presentation line names the tie-breaker step that decided a child."
A filer whose credit depends on that decision sees the result but not
why the child counted for them or for the other person.

Lessons applied: render before designing (f1098-contradiction-sentence);
names a filer reads come from text written for the filer, not from
author titles (citation-labels); a change to projection output runs
every presentation golden module before the PR is marked ready.

## Stages

1. **Track 1 (confirm, design, then build).** First, in the evidence:
   render the saved page for the committed tie-breaker cases (the dtb
   presentation goldens: parent wins, grandparent loses) and record what
   the filer sees about the child today. If the page already names the
   deciding step, stop: the milestone closes on evidence. Otherwise:
   which finding records the deciding step (or whether only the outcome
   is recorded), what filer-facing wording already exists for each step
   (question text, rule descriptions, IRS step wording in the content),
   and the smallest route to one sentence per decided child. Recommended:
   the projection reads the deciding step from the current findings and
   the page draws one sentence beside the child, from wording the
   content already carries. Stop and report if the step is not recorded
   anywhere, or if every route needs a new ADR. Live controls that fail on
   the base; regenerate affected goldens through their generators and
   show each differs only in the new field.
2. Fresh review and repair; closeout, final review, merge. Full suite is
   the gate.

## Outcome

No finding records which tie-breaker step decided a child; the clear
rule publishes only 0 or 1. The projection walks the rule's adopted
expression over the publication's input pins, keeps the comparison whose
branch selects the literal, and refuses the model unless that literal
equals the published value. It attaches `tieBreakerDecisions` (child
label, deciding fact type, answer, route) to the Schedule 8812 line 4
section. The page draws one sentence per key from its own plain-words
copy, saying whom the child counts for and what decided it, and fails
closed on an unknown key. The walk matched the published value on all 13
in-class routes; block routes publish no clear value and draw nothing.
The two exact-pins goldens differ only in this field. See the
[Track 1 evidence](tiebreaker-step-shown-evidence/track1.md).

## Contracts

- C1. For every child decided by a tie-breaker step, the saved page says
  in plain words which step decided it and for whom.
- C2. Children not decided by a tie-breaker, and every other line, read
  as before.
- C3. Only the new field (and the goldens that carry it) change; no line
  value, block code or pin moves. Any new schema is a new version; no
  published file is edited; no kernel change.
