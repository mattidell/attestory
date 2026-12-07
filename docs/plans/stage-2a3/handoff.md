# Stage 2A-3 Handoff

Status on 2026-12-06, written for the next orchestrator. It assumes
`stage-2a/retarget` (this branch) has merged to `main`. Stage 2A-3 is the
row of that name in `docs/plans/simplification-and-python-plan.md`.

## What landed with this merge

- `tests/core_v1.py`: the current core in one place. `content_path(name)` and
  `load_content(name)` resolve any content name, with or without a version,
  to the file the tree holds now (content citizens kept only their newest
  file after the squash). It also exposes `PACKAGE`, `REGISTRY`, `RELEASE`,
  `SURFACE`, `adoption_payload(...)` and `member_version(id)`.
- `tests/conftest.py`: `RETARGET_2A3_UNSKIP=1` runs the tests that
  `tests/pending_retarget_2a3.json` otherwise skips.
- `tests/helpers/current_core_upgrade.py`: routed through `_finish` in
  `tests/test_refund_or_amount_owed_track1.py`. Before a run it upgrades a
  test's recorded return to v1 and completes whatever the return lacks from
  the reference return `demo/coverage/wages-50000`. `withhold=` leaves a fact
  out on purpose.
- Five shared hub modules on v1: refund track 1, 1099-G, 1099 withholding,
  1099-K, W-2G.
- The entry loop and the student-loan correction session on v1. The entry
  loop has one profile; its seed is `packages/sample_data/entry_loop_current/`,
  built by `tools/generate_entry_loop_current_fixture.py`. The v6 and v70
  profiles and their seeds are gone.
- Retirement ledgers: `docs/archive/stage-2a3-retired/{hubs,entry-correction}.md`.
- `docs/plans/stage-2a3/`: this handoff, the builder charter, and the lists of
  files not yet started.

## Open branches (pushed to `github`, not merged)

Each branch is cut from `stage-2a3/hubs` (970c4228d) or from this branch.
Merge each into `main` (or into a fresh integration branch) only after an
independent review comes back clean. Expect small conflicts in
`tests/test_collect_closure.py` and the sale audit harness, which several
branches touched.

| Branch | Head | State | Next step |
| --- | --- | --- | --- |
| `stage-2a3/credits-deductions` | 6c2958640 | 19 files done. Five review findings repaired. | Re-review the repair commits (704249395..6c2958640), then merge. |
| `stage-2a3/core-a` | 2c4672aa3 | All 52 files pass or are retired. Review fixes from part 1 are in ce0692315. | Review 8414d7823..2c4672aa3, then merge. `test_broad_answers_prove_v115_live.py` patches `test_collect_closure._package_index` until credits-deductions lands; drop the patch after. |
| `stage-2a3/sales` | 870ceb22e | 35 files. Must-keep orphan and Form 8949 row tests restored. Second review's findings half repaired. | Finish the repairs in the review findings below (uncommitted work exists only in the worktree: `tests/test_sale_only_v1_controls.py`, `tests/test_f8949_row_codes_live.py`). Then re-review. |
| `stage-2a3/hubs-2` | 025ecafce | Of the 15 remaining hubs: SLI relationship, SSA-1099, withholding closure, package wiring, collect closure, other dependents credit, 1098-E track 6, current_core_returns done. Review naming fixes applied (4cf787a74). | Finish: `tests/derivation/test_exact_version_authority.py`, `test_sli_track5_worksheet_integration.py`, `test_sli_track4_support_chain.py`, `test_f1099k_personal_item_sale_track1.py`, `test_refund_or_amount_owed_track2.py`, `test_f1098_mortgage_interest_line12e_track2.py`, `test_capital_gain_distributions_line7a_t2_coordinator.py`. Review 18de2ecff..head, then merge. |
| `stage-2a3/core-b` | 74932d897 | Started. Builder stopped at the usage limit; two uncommitted files in its worktree. | Continue `batches/core-b.txt` (61 files). Review, merge. |

Worktrees for these branches were under the local Claude worktrees folder
(`2a3-<batch>`). They may hold uncommitted work. A new orchestrator should
check them before re-cutting a branch.

### Sales review findings still open

1. Deleted tests guarded live v1 behaviour that nothing else covers:
   - the live refusal `RETIRED_SALE_COMPANION` in `packages/derivation/live.py`;
   - `record_sale`, `correct_sale` and `correct_sale_field` checking the whole
     sale before appending;
   - the projector refusing deleted, duplicated, reordered or forged Form
     8949 rows.

   Add fast v1 tests. Run them without `finish`, which drops companions.
2. The box 7 loss-reason wording and the 8 box-4-no-prompt cases are
   uncovered. Fix the ledger sentence that says the file did not check the
   wording.
3. `tests/test_schedule_d_current_year_losses_t1.py`: also assert the
   closure-check row is `SOURCE_SET_UNCLOSED`.
4. Fix the stale names, comments and module docstrings the review listed:
   v8x files, the v11 coordinator, v32 references, the v78 switch file.
5. `tests/test_f8949_row_codes_live.py`: assert the Form 8949 part subtotals
   from the saved model.

## Not started

- `batches/income.txt` (56 files) and `batches/sli.txt` (29 files).
- `batches/deferred.txt` (79 files): files that import a hub not yet finished
  on `hubs-2`. Assign them after hubs-2 merges, grouped with their batch.

## Finishing Stage 2A-3

1. Rebuild `tests/pending_retarget_2a3.json` from a run: drop every id that
   no longer exists or now passes with `RETARGET_2A3_UNSKIP=1`. Do this at
   every merge so `main` never skips a passing test.
2. When the list is empty, delete it, the conftest hook and
   `RETARGET_2A3_UNSKIP`.
3. Prune what only old cores needed: `tools/generate_*.py` generators for
   removed fixtures, old `packages/sample_data/*` adoptions and registries, and
   the v6 golden `tools/generate_presentation_l2_golden.py`. That golden is
   still imported by `test_presentation_l2_integration.py` and
   `test_presentation_live_session.py`.
4. Record the new CI and local baseline (suite time, test count) in the plan,
   and mark 2A-3 done.

## How builders work

`docs/plans/stage-2a3/charter.md` is the builder charter. In short:

- Preserve invariants, not old-core functionality.
- Retarget a test when what it checks holds on v1. Retire it when it only
  checks history, and record each retirement and changed expected value in
  `docs/archive/stage-2a3-retired/<batch>.md`.
- Builders don't edit the pending list or conftest.
- Run `-n 4` when several builders share the machine.

Lessons from the reviews so far:

- **The completion helper can hide the point of a test.** Twice it supplied
  the very fact or bundle a test was about: line 25c's W-2G family, and the
  Form 1098 successor bundle. Builders then bent the expected values to
  match. Every review must check this.
- **Builders over-retire.** They delete tests because a helper loads a removed
  file. The right move is to fix the helper. Must-keep tests were deleted
  this way and had to be restored.
- **Builders leave stale names.** Names and docstrings keep claiming old-core
  behaviour the assertions no longer check. Reviews should ask for renames.
- **Changed tax numbers need a check.** Every one so far was confirmed by
  hand arithmetic against 2025 parameters and the reference outputs: the QSS
  standard deduction 34,700, the SSA line 15 34,450, the joint line 22 15,018.

Dispatch: grok ran out of balance on 2026-12-06. The owner then chose Claude
sub-agents (builder and reviewer types).

## Open owner questions (product, not blocking 2A-3)

1. **Sale question names.** Naming the sale in a question never fires on v1.
   ADR 0092 retired the per-column sale facts at core v110, and the code only
   names those. Delete the naming code, or extend it to v1's per-sale
   question?
2. **Spouse questions on single returns.** v1 asks the spouse identification
   questions on every return. Unanswered, they block two rows, and the
   spouse-TIN credit rules are blocked on 912 of 929 reference returns. The
   entry-loop seed answers them to reach "complete". Intended?
3. **Question rationales.** The owner reviews the 26 yes/no questions where
   "no" is the answer that changes the result. The owner's intent is that
   "yes" changes the result, but exceptions exist and may be justified. The
   draft inventory of all 163 questions is in
   `docs/plans/question-rationale/` (`report.md`, `rationale.json`, drafted
   against core v125).
