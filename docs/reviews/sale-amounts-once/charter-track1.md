# Charter: Track 1 of a sale's amounts are captured once — derived attachment rows

Role: Builder (build). Source HEAD on milestone/sale-amounts-once-2025.
Plan: docs/phases/engine-breadth/milestones/sale-amounts-once.md (read it
whole, especially Tracks). Contract: docs/adr/0092-sale-columns-derived-from-the-sale.md
(accepted), Decision 3 above all. Evidence to build on:
sale-amounts-once-evidence/p0.md and collection_probe.py (the last
collection case locates the blocker: `_append_live_source_from_finding`,
the positive itemization loop in `attempt_attachment`, and
`_resolve_attachment` in the projector). Do not read governance.

## Scope

Track 1 only: the derived attachment row capability. No sale type is
switched and no companion is retired (Track 2).

- A new attachment-rule schema version (next unused number) that admits a
  positive row set declared over a per-subject derived result, naming its
  publishing rule and the subject coverage it shares with the subtotal.
  Add it with `packages.kernel.schema_registry.write_manifest`; the
  manifest diff may only add the new file. Admit it where packages
  declare attachment rules (a new package-schema version if admission
  requires it).
- Validation: the row set's result publisher, subject family, subtotal and
  closure must refer to the same authority; reject a row set that would
  read both a derived result and an asserted member for one column.
- Runner: itemize from the same exact-one current-subject resolution the
  subtotal uses; pin rows as derived findings, not assertions; block
  before tie-out on a missing, ambiguous or blocked subject.
- Projector and validator: resolve each derived row through its
  publication act and on to the sale; one shared function for the
  row-to-publication comparison used by more than one layer. Existing
  assertion-only row sets keep their exact behaviour.
- Prove it on a scratch successor (as P0 did) with derived proceeds rows
  for two box C sales: a valid saved attachment and page with citations
  to the sales, and the ADR 0092 acceptance cases that apply to one
  column (blocked, ambiguous and missing subjects, a real zero, removal,
  correction by superseding the sale, older cores unchanged). Controls
  fail when a row is deleted, duplicated, reordered, misattributed or
  replaced, or when both representations are admitted.
- Write `sale-amounts-once-evidence/track1.md`.

## Rules

- Edit no packages/kernel/ file except an add-only schema manifest via
  write_manifest. Never edit a published schema or package file.
- Substrate change: run the focused tests and the fast lane; CI verify
  runs the full suite.
- Synthetic demo.* only; no absolute or temp-directory paths in committed
  files, prose included.
- Commit with separate simple commands (mkdir lock; git add <paths>;
  git commit -F file; rmdir lock) under
  `$(git rev-parse --git-dir)/collaboration-commit.lock`. Commit each
  increment ('build(sale-amounts-once): ...', 'evidence(...)'). Commit
  messages carry no session URL. Committed summaries name no working
  commit ids.
- Bound every command that can hang; never `rm -rf` or `rm -f`.
- Never --no-verify or a bare git stash. No push and no spawn.

## Stop conditions

Stop after committing. Stop and report if the route needs a kernel or
evaluator-operation change, an edit to a published file, or if the
attachment tie-out cannot share the subtotal's subject coverage.

## Report

Final message: schema and admission changes, runner and projector changes,
cases and controls, test results, commits.
