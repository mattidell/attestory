# Charter: P0 of a sale's amounts are captured once

Role: Builder (P0 design, no build). Source HEAD on
milestone/sale-amounts-once-2025.
Plan: docs/phases/engine-breadth/milestones/sale-amounts-once.md (read it
whole). Contracts to supersede in part: ADR 0054 and ADR 0061 (and ADR
0066, which replaced 0061 Decision 2); per-subject results in ADR 0077.
Precedent: the amounts-agree rules (for example
`rule.f8949.no1099b-st-txn.amounts-agree`), `collect` in
packages/derivation/evaluator.py, and the successor-core evidence of
recent milestones. Do not read governance.

## Scope

Do the plan's P0 stage. Write `sale-amounts-once-evidence/p0.md` next to
the plan: the duplicate-amount inventory, the collection test and its
result, the route, the scratch successor proof, replay result and
controls, the questions that disappear, how recorded returns read on the
successor, the trusted-input list, and a recommendation. Include any probe
script tests could reuse. Fill a "P0 result" section in the plan and list
the decisions needed from the foreman or owner. Put the ADR draft in
p0.md (status proposed). Do not edit docs/adr/.

## Rules

- Scratch builds outside the repo tree or under ignored paths (temp/);
  commit only evidence, not raw output larger than a summary. Synthetic
  demo.* only; no absolute or temp-directory paths in committed files,
  prose included.
- Do not edit packages/kernel/, any published file, or any product code.
- Run the full-surface replay in parallel shards with one shared run, and
  no resume cache unless it is keyed to the code under test. Baseline:
  main at `1aa46de4c` (a merge on main), checked with
  `git merge-base --is-ancestor` against HEAD only.
- Commit with separate simple commands (mkdir lock; git add <paths>;
  git commit -F file; rmdir lock) under
  `$(git rev-parse --git-dir)/collaboration-commit.lock`. Commit messages
  carry no session URL. Committed summaries name no working commit ids.
- Bound every command that can hang; never `rm -rf` or `rm -f`.
- Never --no-verify or a bare git stash. No push and no spawn.

## Stop conditions

Stop after committing the evidence and the plan's P0 result. Stop and
report early if collection cannot total per-subject derived results
without a kernel or evaluator change (say what change), or if the
question turns on Ontology or governance text (the foreman escalates).

## Report

Final message: inventory, collection result, recommended route, replay
totals, questions removed, controls, decisions needed, commits.
