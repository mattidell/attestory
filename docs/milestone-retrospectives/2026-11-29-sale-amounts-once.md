# Retrospective: A Sale's Amounts Are Captured Once

Milestone key: sale-amounts-once. Plan:
`docs/phases/engine-breadth/milestones/sale-amounts-once.md`.
Closed 2026-11-29. Core v110, registry v108, release v108;
attachment-rule v13 and v14, artifact-package v46 and v47. ADR 0092
with its two migration amendments.

## What happened

The owner directed that a sale's amounts be captured once. P0 showed that
an attachment could not yet itemize per-sale derived results, so the owner
chose to derive the Form 8949 columns from the sale (ADR 0092) and to
migrate saved returns, with the sale winning silently where copies
disagreed. Track 1 built derived attachment rows. Track 2 published v110,
which retires the companion facts and their questions, and repaired six
review gaps. Track 3 migrated every recorded return. Its census found
three classes beyond disagreeing amounts, which an ADR amendment names.
The track also exposed two v110 gaps the Track 2 replay had missed. The
work crossed several Codex usage limits. The owner then moved
sub-agents to Opus for the Track 3 review and repair.

## What worked

- Replaying every recorded list on both cores during migration found
  the double-counted code B transaction and the block-code drift. The
  Track 2 replay ran each list on its own adopted core, so it could not
  see them.
- Batching divergences under one rule (any result that rested on a
  retired companion reads the sale; anything else is repaired to v109)
  ended a cycle of one stop per case.

## What to change

- A migration charter should enumerate how two copies can differ (both
  present and unequal, one missing, the other missing, a result resting
  on a copy) before the census, not after. The first charter named only
  disagreement, and the charter was amended three times as the census
  found the rest.
- A successor that retires guards should replay its own synthetic twins
  against every v109 identity and eligibility guard before review. Track
  2's review and Track 3's replay each found a dropped guard.
- A class check must test amounts, not only reachability; the first
  check let almost any change pass.
- A migration must be in the product, not only in the replay that proves
  it; the final review found it existed only as a replay copy step.
