# Retrospective: A Blocked Line Keeps the Reason It Blocked

Milestone key: block-code-kept. Plan:
`docs/phases/engine-breadth/milestones/block-code-kept.md`.
Closed 2026-12-01. derivation-record v11; runner, projection and page
change; no ADR.

## What happened

P0 found no recorded list on core v117 that reaches the code collapse;
synthetic returns showed line 12e's gambling block and a sale family's
failed check. Track 1 added derivation-record v11 with five codes, page
sentences, and a proposed ADR. The fresh review blocked on a regression
(Box C/F sale questions lost the sale name because the projection
matched the old code), remedies that named actions the rule does not
accept, and the ADR contradicting ADR 0084. The owner asked whether the
fix covered the general case and then dropped the ADR: a new record
version is governed by the schema publication protocol, and the
covered-flag row keeps ADR 0084's code. The repair kept four codes and
added a coverage test that derives every block code the engine emits
from source; the re-review proved it missed the pairing and nominee
paths with a mutation, and the second repair closed them.

## What worked

- Asking "does this cover the general case?" turned a five-code fix into
  a rule a test enforces: every block code is recorded and worded, or
  listed as a deliberate collapse.
- A reviewer mutation (a new pairing code that the test let through)
  showed the coverage gap more clearly than reading the scan.

## What to change

- A code-set change must grep every reader that matches on the old code
  value (here `fixes` in the projection) before the build, and run the
  live tests that read them; the fast lane did not cover it.
- Decide whether an ADR is needed from what it would decide, not from
  the word "schema": a new version under the publication protocol needs
  none.
- Builder briefs for `packages/derivation/` changes run the full suite
  in the foreground; a backgrounded suite ended one builder's run
  uncommitted.
