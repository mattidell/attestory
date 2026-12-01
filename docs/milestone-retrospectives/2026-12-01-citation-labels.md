# Retrospective: Every Citation Names Its Record

Milestone key: citation-labels. Plan:
`docs/phases/engine-breadth/milestones/citation-labels.md`.
Closed 2026-12-01. Projection and page change; no ADR.

## What happened

The parked item said buttons show `id@version`; a render showed they
already drew a label or a generic fallback, and almost all drew the
fallback. Track 1 filled `pinLabels` from evidence labels, fact-type
titles and field labels, and taught the page to use each line's label
for a shared citation id. The review blocked on the titles: most are
contract notes written for rule authors. The first repair cut each
title at the first marker; the re-review blocked again on labels that
were only a component tag or stopped mid-sentence. The second repair
took the naming sentence by structure and made the page control reject
those shapes. The foreman read all 58 resulting labels and parked the
remaining author framing as content.

## What worked

- Reading the whole rendered label set, not samples, settled each round:
  every defect the reviews found was visible in that list.

## What to change

- Fact-type titles are not filer names. Deriving names from author text
  costs repair rounds and still leaves framing; a milestone that needs
  filer-facing names should plan an authored label from the start.
