# Charter: Track 3 of a sale's amounts are captured once — migration

Role: Builder (build). Source HEAD on milestone/sale-amounts-once-2025.
Plan: docs/phases/engine-breadth/milestones/sale-amounts-once.md (Tracks).
Contract: docs/adr/0092-sale-columns-derived-from-the-sale.md (accepted),
Decision 5 and the Acceptance conditions' migration sentence. Build on
Tracks 1 and 2 and their evidence (`sale-amounts-once-evidence/track1.md`,
`track2.md`). Prior adoption migrations: `statement-label-payer.md`,
`statement-withholding-answer.md` and `tools/recorded_replay.py`. Do not
read governance.

## Scope

Track 3 only.

- Migrate every recorded return adopted on core v109 (or older cores that
  earlier milestones migrate forward) to core v110 and its registry and
  release, by the project's existing adoption mechanism. Published
  citizens, pins and older-core reads are unchanged.
- Before migrating, census the recorded returns whose sale object and
  companion amounts disagree on any column: name each return and column,
  with the sale-object and companion amounts. Committed evidence names
  only synthetic or anonymized return keys already used by earlier replay
  evidence; no real amounts or labels enter the repo.
- On migration, the sale object's amount is used, silently (no note).
  The dropped companion facts do not reach v110.
- Replay every recorded list, in parallel shards, on its migrated core.
  Assert the outcome census and error-key set equal the v109 pins except
  the named disagreeing returns, and that each named return changes only
  in the columns, subtotals and lines its sale-object amount drives, by
  the sale-object amount. Any other change is a stop condition.
- Controls: a migration that keeps a companion, one that takes the
  companion amount over the sale, and one that skips a return must each be
  detected.
- Write `sale-amounts-once-evidence/track3.md` (counts, named changes,
  replay totals, controls, reproduction commands with `PYTHONPATH=.`).

## Amendment (foreman, after the first census)

The census found three classes, not one. The sale record is the only
capture (ADR 0092 Decision 5; owner: the sale object wins), so each class
resolves to the sale:

1. **Disagreeing** — sale and companion both present, different amounts:
   the sale's amount is used.
2. **Missing companion** — sale present, companion absent (v109 blocked
   the line): the sale's amount is used and the line may now publish.
3. **Orphaned companion** — companion present with no sale (rows alone,
   sale removed): the companion is dropped; it carries no sale to
   supersede.

Name every recorded return in each class with its columns. The replay
assertion becomes: the census and error-key set equal the v109 pins
except the named returns, and each named return's change (numbers,
dispositions, codes, errors) is explained by its class alone. Any change
outside the named set, or not explained by its class, is still a stop
condition.

## Amendment 2 (foreman): restore cross-term identity protection first

The census found a recorded return with one code B transaction in both
holding terms. v109 blocks both entries; v110 publishes each, doubling
Form 1040 line 7a. This is a v110 defect against ADR 0092 Decision 6
(cross-family identity protections preserved), not a migration class.
Before migrating:

- Repair v110 (unmerged on this branch) so a transaction identity in more
  than one term or sale family blocks exactly as v109 does, with the same
  dispositions and codes. Add a synthetic `demo.*` twin case for it, and a
  control that removes the guard.
- Sweep every v109 identity protection (cross-term, cross-family,
  duplicate identity) for the same gap and pin each on v110.
- Commit the repair ('repair(sale-amounts-once): ...'), then continue the
  migration under the three classes above.

## Amendment 3 (foreman): block codes

A blocked result on v110 must carry v109's block code. Diagnose each
code change. If v110 can report v109's code without reading a retired
companion, repair v110 to do so. Only if v109's code named the absence
of a retired companion fact (so the absent dependency no longer exists)
may the new code stand: then name those returns as a fourth class,
"block reason re-attributed", and pin that the disposition stays blocked
and that the page's fixing question for the block still targets the same
sale field the user must answer. Anything else is a stop.

## Amendment 4 (foreman): one rule for every divergence; batch, don't stop per case

For any v110 result that differs from v109 outside classes 1-3:

- If v109's result (value, disposition, code) rested on a retired
  companion fact — its presence, its family's closure, or its absence —
  the v110 result reads the sale instead. Name the return in class 4,
  "dependence moved to the sale", with v109 and v110 results and the
  retired companion that drove v109. Pin it. A v110 result may be
  stricter (blocked where v109 published) only for this reason.
- Otherwise it is a v110 defect: repair v110 to match v109, pin it, and
  commit the repair.

Apply this to every case and keep going; do not stop per case. Stop only
when the full replay is complete, or if a repair needs a kernel or
evaluator-operation change, or contradicts ADR 0092. Report every class-4
return and every repair together. Amendment 3 is folded into this rule.

## Rules

- Edit no packages/kernel/ file except add-only schema manifests via
  write_manifest. Never edit a published schema, package, rule or other
  published file; new versions only.
- Run the focused tests and the fast lane; CI verify runs the full suite.
- Synthetic demo.* only in fixtures; no absolute or temp-directory paths in
  committed files, prose included. ADR-0031 data boundary is absolute.
- Commit with separate simple commands (mkdir lock; git add <paths>;
  git commit -F file; rmdir lock) under
  `$(git rev-parse --git-dir)/collaboration-commit.lock`. Commit each
  increment ('build(sale-amounts-once): ...', 'evidence(...)'). Commit
  messages carry no session URL. Committed summaries name no working
  commit ids.
- Bound every command that can hang; never `rm -rf` or `rm -f`.
- Never --no-verify or a bare git stash. No push and no spawn.

## Stop conditions

Stop after committing. Stop and report if a recorded return changes
outside the named disagreeing set or by anything other than its sale
amount, if migration would need recorded private values in the repo, or
if it needs a kernel or evaluator-operation change.

## Report

Final message: migrated count, disagreeing census, replay totals and named
changes, controls, commits.
