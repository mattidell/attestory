# Charter: Track 2 of a sale's amounts are captured once — the successor core

Role: Builder (build). Source HEAD on milestone/sale-amounts-once-2025.
Plan: docs/phases/engine-breadth/milestones/sale-amounts-once.md (read it
whole, especially Tracks). Contract: docs/adr/0092-sale-columns-derived-from-the-sale.md
(accepted), Decisions 1-4 and 6. Build on Track 1 (attachment-rule.v13,
artifact-package.v46, `publication_correspondence.py`) and its evidence
`sale-amounts-once-evidence/track1.md`. Inventory to implement:
`sale-amounts-once-evidence/p0.md` ("Duplicate amount inventory" and
"Duplicate prompts eligible for retirement"). Successor tooling:
`tools/package_successor.py` and recent successor-core milestones. Do not
read governance.

## Scope

Track 2 only. Recorded returns stay on their adopted cores in this track;
migration is Track 3.

- Publish core v110 (and its registry and release successors) in which,
  for all ten sale types and both terms, every Form 8949 and direct
  Schedule D column amount is a per-sale derived result read from the
  sale object (code B column (g) is reported basis less corrected basis
  plus the wash amount), the subtotals collect those results, and the
  attachments itemize them through attachment-rule.v13.
- Retire on v110 the 28 companion fact types, their families and
  closures, the amounts-agree and amounts-check rules, the loader's
  package-scoped companion pairs as they apply to v110, and the 20
  questions that target the companions. A blocked sale's amount question
  links to that sale's field. Keep ADR 0066 constraints, cross-family
  identity protections, `projects_from` validation inheritance (re-pointed
  as needed), covered W separation from 1a/8a, and statement box 4 and
  box 7 facts.
- The entry and recording surfaces for v110 write each amount once, on
  the sale; no companion is written.
- New synthetic `demo.*` returns on v110 covering ADR 0092's acceptance
  cases across every sale class: mixed terms, closed-empty and unclosed
  sources, a real zero, blocked and ambiguous subjects, correction by
  superseding the sale, removal and replacement, valid and invalid wash
  adjustments, code B with reported and corrected basis. For each, assert
  the Form 8949 and Schedule D numbers equal those of the matching v109
  return entered with both copies agreeing.
- Full-surface replay in parallel shards over every recorded and synthetic
  list on their adopted cores: zero differences (pinned outcome census and
  error set). Controls for every acceptance path, including one that
  admits both representations on v110 and one that drops a sale's result.
- Write `sale-amounts-once-evidence/track2.md`.

## Rules

- Edit no packages/kernel/ file except add-only schema manifests via
  write_manifest. Never edit a published schema, package, rule or other
  published file; new versions only.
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

Stop after committing. Stop and report if a sale type cannot derive a
column from its object, if retiring a companion would change a v110
number against its agreeing v109 twin, or if the work needs a kernel or
evaluator-operation change.

## Report

Final message: v110 contents, what was retired, entry changes, synthetic
cases and their v109 match, replay totals, controls, commits.
