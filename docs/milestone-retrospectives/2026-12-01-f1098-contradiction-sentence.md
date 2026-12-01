# Retrospective: A Form 1098 Contradiction Says Why It Blocks

Milestone key: f1098-contradiction-sentence. Plan:
`docs/phases/engine-breadth/milestones/f1098-contradiction-sentence.md`.
Closed 2026-12-01 on evidence; no ADR.

## What happened

The roadmap parked a missing sentence for the restored Form 1098
contradiction (answers-record-proves Decision 10). Track 1 rendered the
block on the product page and found the sentence already there: the
page's block copy for `F1098_SCOPE_CONTRADICTION` landed with the
plain-words page six days before the item was parked. The builder
stopped before building, as the charter allowed. The foreman confirmed
the copy's history in Git and removed the parked item.

## What worked

- Rendering the block on the product page before designing a route
  showed there was nothing to build.

## What to change

- Before parking missing page text, render the case on the current page;
  a parked item that names a fixed defect costs a milestone to retire.
