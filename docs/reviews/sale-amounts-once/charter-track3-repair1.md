# Charter: Track 3 Repair 1 of a sale's amounts are captured once

Role: Builder (repair). Source HEAD on milestone/sale-amounts-once-2025.
Read the Track 3 charter (`charter-track3.md`, all amendments), ADR 0092
with its proposed 2026-11-29 amendment, and
`sale-amounts-once-evidence/track3.md`. Do not read governance.

## Findings to repair (fresh Track 3 review)

- **F1.** `track3_replay.py` class explanation is too broad: its seeds
  include the sale type, and identity-check rules connect every family to
  every gain line. Make each named list's allowed changes the dependents
  of the specific changed sale columns (or orphaned companion) only, and
  check that each changed subtotal and line moves by the sale amount's
  contribution (amount delta), not merely that it changed. Commit a
  readable per-list change table for the named lists (synthetic keys and
  amounts only), not only hashes.
- **F3.** Add pytest regression tests (fast lane where possible) for: the
  code B one-transaction-in-both-terms guard (line 7a not doubled); a
  representative identity twin for each guarded family; the runner's
  v13-path block-code ordering (Schedule D keeps `DEPENDENCY_ABSENT`);
  and one migration control.
- **F4.** Error-to-error on a classed list must keep the same error
  signature, checked, not only hash-pinned.
- **F5.** The skipped-return control must run the real migration with one
  real return left unmigrated and fail.
- **F6.** Removal controls for the noncovered and no-Form-1099-B
  identity-conflict rules, each proven to fail its twins.

## Rules

As in `charter-track3.md`: no kernel edits except add-only manifests; no
published-file edits; synthetic `demo.*` only; no absolute or temp paths
in committed files; commit under
`$(git rev-parse --git-dir)/collaboration-commit.lock` with separate
simple commands; messages 'repair(sale-amounts-once): ...', no session
URL, no working commit ids in committed summaries; bound every command;
never `rm -rf`/`rm -f`, --no-verify or bare git stash; no push, no spawn.
Run focused tests and the fast lane.

## Stop conditions

Stop after committing. Stop and report if the tighter F1 check exposes a
change no class explains, or a fix needs a kernel change.

## Report

Per finding: fix, test or control, and result; replay totals; commits.
