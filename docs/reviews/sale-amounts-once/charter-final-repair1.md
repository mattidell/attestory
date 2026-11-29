# Charter: final review Repair 1 of a sale's amounts are captured once

Role: Builder (repair). Source HEAD on milestone/sale-amounts-once-2025.
Read the plan (Decisions, Tracks, Closeout), ADR 0092 with its proposed
2026-11-29 amendment, and the evidence under
`sale-amounts-once-evidence/`. Do not read governance.

## Findings to repair (final publication review)

- **F3 — migration in the product.** Today the migration is a copy step
  inside the replay tool (`tools/sale_amounts_migration.py`); a live
  workspace that adopts v110 while holding a companion is refused
  (`RETIRED_SALE_COMPANION`). ADR 0092 Decision 5 says saved returns
  migrate. Make the product's own adoption path to v110 apply the same
  migration (sale wins; orphaned companions dropped; no note), using the
  project's existing adoption and act-append mechanism and keeping
  history append-only (supersede, never rewrite). The replay tool must
  use that same product code, not a parallel copy. Keep the refusal for a
  companion written after adoption. Older cores unchanged. Test it:
  a synthetic `demo.*` workspace with each class adopts v110 and its run
  equals the Track 3 replay result.
- **F5 — representation drift.** About 124 changed lists change no
  amount: values change form (`4000` to `4000.0`, `0` to `0.0`) and
  Form 8949 gains zero-amount rows. These are not explained by any class.
  Repair v110 so derived amounts keep v109's numeric form and the
  attachment itemizes exactly the rows v109 itemized for the same sale
  amounts (or, if a zero row is required by the form, stop and report
  with the case). Re-run the full Track 3 replay; update the pins,
  `track3-changes.md` and `track3.md` counts. Also check whether a
  missing-companion subtotal moves from published 0 to the sale amount,
  and report those cases so the ADR amendment can name them.
- **F2 — CI regressions for Tracks 1 and 2.** Pytest (fast lane where
  possible) for attachment-rule v13 admission refusals
  (`ATTACHMENT_DERIVED_ROW_AUTHORITY_MISMATCH`,
  `ATTACHMENT_ROW_SOURCE_CONFLICT`), the projector's delete, duplicate,
  reorder and forged-id controls, `record_sale` and `correct_sale_field`
  (validate before append), the sale-field question link, and the
  `RETIRED_SALE_COMPANION` refusal.
- **F9 — scratch versions.** Evidence probes (`collection_probe.py`,
  `track1_probe.py`, `track2_blocker.py`) must pick the next unused core
  version at run time, as Track 3 did for `trusted_inputs.py`; fix the
  "scratch v110" prose in `p0.md`.

## Rules

No kernel edits except add-only manifests via write_manifest; never edit
a published file (new versions only — v110 is unmerged on this branch
and may be repaired in place only if not yet listed in a published.json
on main); synthetic `demo.*` only; no absolute or temp paths in committed
files; commit each repair under
`$(git rev-parse --git-dir)/collaboration-commit.lock` with separate
simple commands; messages 'repair(sale-amounts-once): ...' ending with
only `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; no
working commit ids in committed prose; bound every command; never
`rm -rf`/`rm -f`, --no-verify or bare git stash; no push, no spawn. Run
focused tests and the fast lane; the full suite is CI's.

## Stop conditions

Stop after committing. Stop and report if the product migration needs a
kernel change, if a zero row is required, or if the replay shows a change
no class explains.

## Report

Per finding: fix, tests, result; replay totals before and after; any
missing-companion published-0 cases; commits.
