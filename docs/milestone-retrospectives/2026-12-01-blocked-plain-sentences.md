# Retrospective: Blocked Lines Say What They Wait For

Milestone key: blocked-plain-sentences. Plan:
`docs/phases/engine-breadth/milestones/blocked-plain-sentences.md`.
Closed 2026-12-01. Content successors only (core v117, registry v115,
release v115); no ADR.

## What happened

Track 1 found 17 of the 21 skipped sentences still pinned on core v116;
the other four were already plain on their v116 pins and stayed. Line
12d's one shared sentence split by box, so 24 form fields gained a new
version whose blocked sentence names what the line waits for. The
replay of all 775 recorded lists moved only those sentences and their
version pins. The fresh review read each rule's inputs and blocked on
four sentences that named one cause and left out a sibling (line 27a's
early-stop checks, line 32's scope question, line 7b's code B sales,
the Schedule 8812 line 14 spouse number). The repair named every wait;
the replay stayed clean.

## What worked

- Writing to the voice the kept sentences already had ("has no value
  yet. It is waiting for …") left one wording question per sentence:
  what does the rule read.
- A reviewer who read the rule's requires, rather than the evidence
  table, found the omissions. A passing replay cannot: it classifies any
  new sentence as the expected change.

## What to change

- When a sentence names what a rule waits for, derive the list from the
  rule's requires and the requires of any derived input it reads, and
  check the sentence against that list in the evidence, before review.
