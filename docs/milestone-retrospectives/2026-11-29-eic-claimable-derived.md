# Retrospective: The Credit Stops Re-Asking Whether Someone Can Claim You

Milestone key: eic-claimable-derived. Plan:
`docs/phases/engine-breadth/milestones/eic-claimable-derived.md`.
Closed 2026-11-29. Core v113, registry v111, release v111. No ADR.

## What happened

The earned income credit asked whether the filer could be claimed as a
dependent beside line 12a's "someone can claim you". eic-answer-questions
had parked deriving one from the other because content could not prefer
an explicit answer and fall back. answers-record-proves had since built
the effective-answer pattern from accepted parts, so this milestone
applied it. P0 found the two questions agree only one way: a line 12a
"No" proves the credit answer, but a "Yes" leaves open the potential
claimant who files only for a refund. The foreman took P0's two
recommendations (one-way reuse; explicit precedence, no new block).
Track 1 published v113, and its review found nothing to repair. The
Codex P0 builder stopped on a usage limit; on the owner's direction a
grok builder adopted its uncommitted work and finished P0, and grok ran
Track 1 and its review.

## What worked

- Reusing a pattern the previous milestone proved, with its review
  lessons written into the track charter (test the recorded value, every
  adoption source, provenance on unchanged pages), left the review with
  no findings.
- P0 read the instructions before assuming the plan's "same question":
  the refund-only claimant exception turned a two-way derivation into a
  one-way one.

## What to change

- A plan that says two questions "match in meaning" should cite the
  source text that says so; this plan's premise was half right.
