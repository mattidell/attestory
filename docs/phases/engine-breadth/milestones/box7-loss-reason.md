<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "box7-loss-reason",
  "status": "Closed 2026-12-03. Core v123; content successors and projection change; ADR 0089 fourth amendment.",
  "retrospective": "docs/milestone-retrospectives/2026-12-03-box7-loss-reason.md",
  "scope": [
    "when Schedule D line 16 is refused because of a loss on a Form 1099-B statement with box 7 checked, the page says that, names the statement, and gives the remedy for that cause"
  ],
  "non_goals": [
    "no change to any number, disposition or code, or to which rules refuse",
    "no code L row (an owner-held question)",
    "no kernel change; no edit to any published file"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/box7-loss-reason.md",
      "docs/phases/engine-breadth/milestones/f1099b-box7-loss.md#Decisions",
      "docs/phases/engine-breadth/milestones/f8949-code-l.md#P0 result"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/box7-loss-reason.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/box7-loss-reason.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions",
      "docs/milestone-retrospectives/2026-12-03-box7-loss-reason.md"
    ]
  }
}
-->

# A Box 7 Loss Says Why Line 16 Stops (2025)

Milestone key: box7-loss-reason.
Branch: milestone/box7-loss-reason-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-03.
Starting point: main after line10-both-questions (core v122).
Expected target: unknown until P0; the roadmap names a value rule that
carries a selection reason or a check that carries a subject, both
derivation changes.

## What we are trying to accomplish

From core v84 a loss on a Form 1099-B statement whose box 7 is checked
(a loss not allowed on the sale) refuses Schedule D line 16. The filer
sees the line 16 explanation, a disjunction of every cause that can
block the line, and a generic remedy. They cannot tell that the box 7
loss is the reason or which statement holds it. The useful outcome is a
reason that names only the cause that applies, names the statement, and
says what the filer can do.

## What we know

- f1099b-box7-loss (core v84) refuses line 16 on a box 7 loss; the code L
  row stays an owner-held question (f8949-code-l, closed on P0).
- The roadmap's parked note says a cause-specific reason needs a value
  rule to carry a selection reason, or a check to carry a subject.
- ADR 0089 labels per-statement questions with the statement.

**What we do not know.** Which rule refuses and with what code and
`missing`; what the projection draws from it today; whether an existing
mechanism (a block reason, a family block explanation, a check subject)
already carries a cause and a subject to the page; how many recorded
lists and synthetic cases hit it.

## Actions the team will take

1. **P0: census and design.** On core v122 with synthetic demo.* cases
   and the 775 recorded lists: find every line 16 refusal from a box 7
   loss, the refusing rule, its code and `missing`, and what the page
   shows (every sentence). List the mechanisms that can carry a
   cause-specific reason and a statement subject to the page today, and
   which ADRs bind them. Recommend the smallest design and its version
   route; stop and say so if it needs a new schema version or an ADR.
   Stop before building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base: a box 7
   loss shows a reason naming the box 7 loss and its statement, and
   other line 16 causes keep their current sentences.
4. **Fresh review, repair, close.** The full suite is the gate if
   `packages/derivation/` changes.

## P0 result

See the [P0 census and design](box7-loss-reason-evidence/p0.md). On core
v122 a box 7 loss refuses line 16 on 15 of 775 recorded lists and 15 of 20
targeted demo.* starts. The family's box 7 loss check (v1) blocks with
`DEPENDENCY_ABSENT` and an empty `missing`. Line 16 v4 then blocks naming
that check. The walk stops at the empty block, so no line shows a reason.
Line 16 shows the v5 disjunction and the generic "Add or confirm the missing
information", and its 29 dependents show only their own sentences. A loss
also hides another family's unanswered box 7 question. No mechanism carries
a cause and a statement today. Recommended: eight check successors with a
rule `wording` in core v123, and a projection step from v123 that explains a
selection rule's empty block per statement with `statementLabel`. No new
schema version. The route needs an ADR 0089 amendment (or short ADR) at Decide.

## Decisions

Foreman, 2026-12-03, on the P0 evidence.

1. **Route.** Core v123 with registry and release successors adds eight
   successors of the Form 1099-B box 7 loss checks whose only change is
   a rule-level `wording`; logic, `requires`, `missing`, code and values
   stay as v1. From v123 the projection explains such a check's empty
   block per statement, as the ADR 0089 fourth amendment states. No new
   schema version, runner, record or kernel change.
2. **Wording.** "You answered yes to box 7 for this statement, and a
   sale on it is at a loss. Box 7 marks a sale whose loss is not
   allowed. This app cannot yet work out Schedule D line 16 when a
   statement with box 7 checked has a sale at a loss, so the line is not
   worked out. If no sale on this statement has box 7 checked, change
   your box 7 answer for it to no." The recorded answer says only that
   box 7 is checked for some sale on the statement, so the sentence
   does not say which sale's loss is disallowed, and the limit is the
   app's. The code L route stays parked; the sentence does not promise
   it. (Revised 2026-12-03 on the fresh review.)
3. **Dependents.** The walk is shared: line 16's dependents show the
   reason wherever their walk is fully explained. No line 16 special
   case.
4. **ADR.** The ADR 0089 fourth amendment is proposed with this plan.
   The build may proceed; the PR does not merge until the owner accepts
   the amendment. The owner accepted it on 2026-12-03.
5. **Live controls** (P0 evidence section 6): one loss per family, two
   statements in one and two families, loss beside a gain, gain and loss
   on one statement, loss beside an unanswered statement in another
   family, line 21 and line 7a on a one-loss start; each fails on v122.
   The guard controls pass on both cores. On the 775 recorded lists only
   the 15 loss refusals change, and only in reasons.

## Outcome

From core-calculations v123 eight successors of the Form 1099-B box 7
loss checks carry the Decision 2 wording, with logic, `requires`,
`missing`, code and values unchanged. Under the ADR 0089 fourth
amendment, the saved page explains such a check's empty block once per
statement that has a sale at a loss and a box 7 "yes", labelled with the
statement (and its payer when labels repeat). Schedule D line 16 shows
the reason, and so does each dependent whose walk is fully explained. A
line that also waits on a cause without a sentence keeps its field
sentence, and an unanswered question still shows beside the reason. The
wording says what the record proves (a "yes" for the statement and a
sale at a loss), not which sale's loss is disallowed, and names the
limit as the app's. The product page and the harness copy draw the same
labels. Core v123 carries v122's members forward with registry and
release v121; v122 and earlier render byte-identically. On the recorded
lists 15 line 16 refusals and 435 dependent lines gain the reason; on
20 targeted demo starts 14 and 406. Because those walks are now fully
explained, existing declared question sentences also show as reasons,
without new links, on 285 recorded and 82 demo line occurrences.
Nothing else changes. See the
[Track 1 evidence](box7-loss-reason-evidence/track1.md).

## Contracts

- C1. A line 16 refusal caused by a box 7 loss says so, names the
  statement, and gives a remedy for that cause.
- C2. No value, disposition or code changes; other causes keep their
  sentences; earlier cores render byte-identically; no published file
  is edited; no kernel change.
