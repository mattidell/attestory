# Retrospective: Every Amount Is Captured Once

Milestone key: capture-once-inventory. Plan:
`docs/phases/engine-breadth/milestones/capture-once-inventory.md`.
Closed 2026-11-30. Core v114, registry v112, release v112. No ADR.

## What happened

The owner's capture-once direction left every twin and triple scalar
outside the sale stacks as an open question. P0 inventoried core v113's
fact types, questions and cross-reference checks. No adopted rule outside
the sale stacks still reads an ADR 0054 or ADR 0061 companion. The Form
1099-R, SSA-1099 and Form 1099-K consistency checks compare independent
source boxes, so they are boundaries, not copies. One re-ask was
retirable: line 25b asked whether a return-level Form 1099-B box 4 amount
existed even when a positive one was recorded. Track 1 published v114,
where a positive current residual total answers that question; an
explicit answer still wins, and a zero or missing total still asks. No
recorded list moved; one synthetic list newly publishes line 25b. The
foreman took P0's recommendations and ran the two proposed tracks as one.
The review found the inventory short by two overlaps (the credit's adult
age band against the age-65 question; the foreign tax credit's two
absence declarations), a provenance control that stopped before line 25b,
a replay resume that could reuse a stale part, and an unrelated test over
the fast-lane budget. All were repaired. Codex Sol ran every unit.

## What worked

- Asking P0 to show its search let the reviewer repeat it and find what
  it missed, instead of trusting the table.
- The reviewer proved the replay-reuse defect with a one-amount change
  rather than arguing it.

## What to change

- An inventory charter should name the kinds of overlap to look for
  beyond the mechanism that prompted it (shared premises across
  questions, not only scalar companions).
- Replay parts written before input digests were bound need a fresh
  part; resume scripts that change slices between runs need adapting.
