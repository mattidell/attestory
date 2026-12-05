# Retrospective: The Box 7 Loss Reason Reads Plainly on Every Line

Milestone key: box7-reason-polish. Plan:
`docs/phases/engine-breadth/milestones/box7-reason-polish.md`.
Closed 2026-12-05. Core v125, registry v123, release v123; content
successors and projection change; ADR 0089 fifth amendment.

## What happened

The milestone took three gaps the box7-loss-reason final review parked.
P0 found the line 16 wording read as the current line on 29 dependents,
repeated wording only on two demo cases, and an unlabelled box 7
question on 165 recorded lists, the largest filer effect. The link for
that question stayed under the owner's hold. Grok ran every unit because
Codex was at its usage limit. The fresh review found the page grouped
reasons by searching sentence text; the repair has the projection stamp
a declared grouping key that the page joins on.

## What worked

- Ranking the gaps by recorded counts showed the label mattered most,
  though the roadmap listed it last.
- Naming the shape-matching risk in the review brief, from the previous
  milestone's lesson, let the reviewer find it in one pass.

## What to change

- A builder's design note that says a page acts "when the model contains
  the new sentence" is a shape match; the brief should require a
  declared field for any presentation switch.
