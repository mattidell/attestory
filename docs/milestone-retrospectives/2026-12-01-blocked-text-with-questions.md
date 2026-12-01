# Retrospective: A Blocked Line Keeps Its Own Words Beside Its Questions

Milestone key: blocked-text-with-questions. Plan:
`docs/phases/engine-breadth/milestones/blocked-text-with-questions.md`.
Closed 2026-12-01. Page change only; no ADR.

## What happened

The render confirmed the parked gap: beside its questions a blocked line
showed only a link, hiding sentences like line 16's list of what the tax
waits for. Track 1 drew the stored explanation whenever it was not a
repeat. The review rendered every blocked line with questions (433
pairings) and blocked on the engine-voice sentences that now appeared
beside questions that already ask the fact. The repair kept sentences
that name the wait and skipped the rest without rewording, and pinned
the decision for every distinct sentence in a test.

## What worked

- Classifying every distinct string in a test, rather than trusting a
  pattern, turns the next engine sentence into a failing test instead of
  a silent leak (the citation-labels lesson, applied).

## What to change

- Three milestones in a row blocked first on wording copied from stored
  text. A plan that draws stored text on the page should list the
  distinct strings in its first evidence step and classify them before
  building.
