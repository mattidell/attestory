# Retrospective: A Box 7 Loss Says Why Line 16 Stops

Milestone key: box7-loss-reason. Plan:
`docs/phases/engine-breadth/milestones/box7-loss-reason.md`.
Closed 2026-12-03. Core v123, registry v121, release v121; content
successors and projection change; ADR 0089 fourth amendment; no schema
file.

## What happened

P0 (a Claude builder while Codex was at its limit) found 15 recorded
lists where a box 7 loss refused line 16 with only a generic sentence,
and that no existing mechanism could carry the cause and the statement
to the page. It designed check successors with a wording that the
projection expands per statement, which needed an ADR 0089 amendment;
the foreman proposed it with the Decisions and built while it awaited
the owner. The fresh review rendered the page and found the foreman's
own wording overstated what the record proves: the box 7 answer is per
statement, so the page cannot say the loss is the one box 7 marks. The
wording was revised, the harness copy taught to draw the same labels,
and a weak control tightened. The final review found that explaining a
walk also surfaces its other question sentences as unlinked reasons
(285 recorded line occurrences), which the Outcome and the amendment
had not said; both now do, and the amendment is narrowed to
statement-keyed subjects.

## What worked

- Reading the rendered sentence against the form's own definition of
  the box caught a claim the tests could not: every control asserted
  the wording verbatim, including the wrong wording.
- Building while the ADR waited kept the milestone moving without
  merging past the owner.

## What to change

- Wording written at Decide is checked against what the recorded facts
  prove, at the grain they are recorded, before it goes into content.
- When a page has a harness copy, a label control asserts exact text on
  both copies; counting reasons hides a dropped prefix.
