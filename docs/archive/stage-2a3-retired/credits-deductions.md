# Stage 2A-3 retarget ledger: credits-deductions

Batch `credits-deductions`. Listed tests now run on core v1
(`tests/core_v1.py`) or are deleted. Returns that the old builders recorded
are completed through `tests/helpers/current_core_upgrade.py` (`finish`),
the same helper `_finish` in `tests/test_refund_or_amount_owed_track1.py`
already uses. A return-level answer the scenario leaves out is named in
`withhold`.

Two files outside this batch were edited because the assigned tests cannot
load content without them:

- `docs/phases/engine-breadth/milestones/sale-family-audit-evidence/audit_harness.py`
  `_read` falls back to `tests.core_v1.content_path`. A bundle that is truly
  gone reads as an empty fact-type list.
- `tests/test_collect_closure.py` `_package_index` loads `core_v1.PACKAGE`
  when the v61 package file is absent, and indexes a closure mapping that
  lists several families (`families[].family`) as well as one family.

`tests/test_f1098_statement_review.py` `_base_acts` is imported by
`tests/test_per_subject_binding.py` (not in this batch). The helper still
has the same signature. It now returns a current-core seed whose actor is
`demo.user.filer-1`. The seed leaves out the Form 1098 circumstance bundle
(`tax.us.2025.f1098-successor.vocabulary`) and every circumstance answer,
under both the current and the pre-squash answer names, so the review save
still adopts that bundle itself. Completion would add the bundle back for
box 9 (the helper picks the first bundle by id that declares a fact type),
so `_base_acts` drops that adoption after `finish`; box 9 stays declared by
the adopted `tax.us.2025.f1098.vocabulary`, which precedes it.

`tests/test_sch8812_line2b_v116_live.py` adopts
`tax.us.2025.sch8812-line2b-questions.vocabulary` explicitly in the Form 2555
amount case: no seeded answer asserts the amount fact, so completion would
not adopt the bundle that declares it.

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_eic_child_answers_v101.py::test_v101_blocks_what_v100_blocked_and_asks_where_v100_was_silent | Compares the removed v101 package with v100. | The other child-answer cases on v1. |
| tests/test_eic_table_child_columns.py::TestEICTableV2::test_v2_other_0_matches_v1 | The child-0 column must equal the removed v1 parameter. | `test_each_column_covers_to_its_completed_amount` and the reference outputs. |
| tests/test_eic_table_child_columns.py::TestEICTableV2::test_v2_joint_0_matches_v1 | Same, for the joint column. | Same. |
| tests/test_mortgage_borrowing_checksum_generator.py::MortgagePackageRebuildTests::test_build_is_independent_of_git_history_and_guards_base_bytes | Rebuilds removed package versions v56 and v57 from git history. | `test_write_mode_refuses_existing_candidate_outputs`. |
| tests/test_mortgage_borrowing_checksum_generator.py::MortgagePackageRebuildTests::test_rebuild_is_deterministic_and_keeps_selected_base_surfaces | Same rebuild. | Same. |
| tests/test_mortgage_borrowing_checksum_generator.py::MortgagePackageRebuildTests::test_rejects_duplicate_durable_delta_member | Same rebuild. | Same. |
| tests/test_sch8812_line2b_v116_live.py::test_saved_predecessor_still_runs_by_pin | Replays a removed predecessor core by pin. | `test_saved_component_and_magi_findings` on v1. |
| tests/test_senior_and_dependent_deductions_presentation.py::SeniorAndDependentDeductionsPresentationTests::test_v50_presentation_still_reads_as_before | Presentation bytes of the removed v50 core. | The remaining presentation cases on v1. |
| tests/test_senior_and_dependent_deductions_track2.py::DependentStandardDeductionTrack2Tests::test_non_dependent_v51_matches_v50_every_filing_status | Equivalence of removed cores v50 and v51. | The ordinary line 12e cases on v1. |
| tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_personal_v1_tokens_do_not_satisfy_v2_and_v44_remains_available | Its second half ran the removed v44 surface, and its first half selected the removed unversioned v1 circumstance bundle. The first half's invariant still holds and is restored as `test_legacy_personal_answers_do_not_satisfy_the_filing_unit_questions` (below). | The restored test, and the v2 review cases (`filing-unit-owns-home`, `shared-main-home`). |
| tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_versioned_answer_metadata_never_falls_back_or_depends_on_resolution_order | Its order half compared the removed unversioned bundle with v2. | The refusal half is kept as `test_v2_answer_metadata_refuses_a_bundle_missing_a_selected_answer_type`: the current package members with the v2 bundle lacking paid-the-interest refuse with "is not uniquely resolved"; the unmodified members label the answer. Response labels on the saved page: `test_v2_labels_defaults_joint_return_debt_limit_and_append_only_registry`. |

## Restored test

`tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_legacy_personal_answers_do_not_satisfy_the_filing_unit_questions`
carries the v1-token half of the retired test onto core v1. The v2 circumstance
bundle still declares the personal `owns-the-home` and
`lives-there-most-of-the-time` types, so a return that records them (with the
other seven answers) is still accepted. The test checks that both
`filing-unit-owns-home` and `shared-main-home` stay absent on the saved page
(state `absent`, no answer) and that line 8a stays blocked on the unpublished
`residence-interest-reason`. `_base_acts` and `_v45_seed` gained a
`legacy_answers` keyword (default off, so every other caller is unchanged) that
keeps the circumstance bundle adoption and the answers the recorded builders
assert, under their pre-squash names.

## Expected values that changed

| What | Was | Now | Why |
| --- | --- | --- | --- |
| Qualifying surviving spouse, ordinary deduction, age and blindness both checked | 37900 | 34700 | Joint base 31500 plus the taxpayer's two boxes at the married additional amount 1600. Spouse boxes do not count for qualifying surviving spouse. |
| EIC when only `not-claimable-as-dependent` is removed, single / none / 7000, QSS / none / 16000, HOH / parent / 7000 / yes | blocked, question shown | credit 537, 236, and 537, question not shown | Line 12a is already "no" on the completed return, and that answer proves the EIC fact, so the credit publishes. |
| Several-missing EIC sentences | age, home, and not-claimable | age and home | The not-claimable question is not asked once line 12a has proved it. The lines still block. |
| HOH with a counted child and no separated-spouse answer | `design.SEP_QUESTION` | the married-taxpayer question (`input-question.eic-married-taxpayer.v1.json`) | That is the sentence the page shows. The separated-spouse rule is still blocked. The test is renamed `..._sees_the_married_question`; `tests/test_eic_married_one_path_v105.py` covers the married question. |
| Line 8a missing list after one filing-unit answer | includes `shared-main-home` | `tax.us.2025.f1098.residence-interest-reason` | Line 8a blocks on the unpublished reason. The review still shows shared-main-home unanswered. |
| Form 1098 circumstance vocabulary (`tests/test_f1098_circumstances_vocabulary.py`): bundle version | `v1` | `v2` | The unversioned v1 bundle is gone; the current bundle is `tax.us.2025.f1098-successor.vocabulary` v2. |
| Same: fact types in the bundle | 14 | 16 | v2 adds `filing-unit-owns-home` and `shared-main-home` and keeps the personal `owns-the-home` and `lives-there-most-of-the-time`. |
| Same: `residence-interest-reason` value schema, `oneOf` count | 19 | 28 | v2 publishes nine more reason values. |
| Qualified account `basis.said` | names the filing unit and the shared home | "report-local answers" readiness sentence | The filing-unit wording is on the person answers, which the same test still checks. The old "you own and live" wording is still absent. |

## Renamed

Names and docstrings that pinned a removed core were reworded. The behaviour is unchanged.

| Was | Now |
| --- | --- |
| tests/test_eic_answer_questions_v100.py::test_a_missing_answer_shows_its_question_and_blocks_what_v99_blocked | `..._blocks_the_lines_that_need_it` |
| tests/test_eic_answer_questions_v100.py::test_an_answered_return_computes_exactly_as_v99 | `test_an_answered_return_computes_the_hand_amounts` |
| tests/test_eic_child_answers_v101.py::test_a_return_with_every_answer_given_computes_exactly_as_v100 | `..._computes_with_no_question_and_no_block` |
| tests/test_hoh_qualifying_person_v98.py::test_answered_yes_keeps_the_v97_numbers | `test_answered_yes_keeps_the_unconditional_numbers` |
| tests/test_f1098_statement_review.py::...::test_actual_v44_live_run_is_associated_only_at_its_recorded_revision | `test_actual_live_run_is_associated_only_at_its_recorded_revision` |

The module docstrings of `tests/test_eic_answer_questions_v100.py`,
`test_eic_child_answers_v101.py`, `test_eic_claimable_derived_v113_live.py`,
`test_hoh_eic_v99.py`, `test_hoh_no_worksheet_ceilings_v104.py`,
`test_hoh_qualifying_person_v98.py` and
`test_senior_and_dependent_deductions_track2.py` now say they run on the
current core. The file names stay, because `tests/pending_retarget_2a3.json`
lists tests by file and name; the orchestrator regenerates that list.

Spouse-TIN effective blocks `ctc.spouse-ssn-or-itin-effective:DEPENDENCY_ABSENT` and `odc.spouse-tin-effective:DEPENDENCY_ABSENT` are ignored where a test required an empty blocked-rule list. The current core emits them on a return that never records a spouse TIN. Credit amounts in those tests were not changed.

EIC hand amounts that were kept: single none 7000 credit 537 refund 887; married filing jointly none 16000 credit 649 refund 1149; qualifying surviving spouse none 16000 credit 236. Dependent standard-deduction worksheet figures were kept. Joint age-65 presentation stays line 12e 34700 and line 13b 10800. Dependent 66 and blind stays 7450 and 6000.

## Goldens regenerated

`packages/sample_data/senior_and_dependent_deductions/presentation/joint-65-ssn.presentation-model.v1.json`
and `dependent-66-blind.presentation-model.v1.json` were regenerated on core
v1, and `tests/test_senior_and_dependent_deductions_presentation.py` compares
against them again. The diff was read before committing:

- 41 sections were added (45 to 86): the line 12d checkbox pairs, lines 19,
  24 through 38, the Schedule 8812 and EIC worksheet lines, and the household
  wage lines. No section was removed.
- Changed results: line 20 and Schedule 3 line 8 go from blocked to 0;
  Schedule 3 line 1 goes from guard-inapplicable to 0; line 22 goes from
  blocked to 15018 (joint: taxable income 114500 on the joint brackets, no
  credits) and to 0 (dependent: taxable income 0). Lines 12e and 13b are
  unchanged (34700 and 10800; 7450 and 6000).
- Payment lines 25a, 33, 34 and 37 are blocked on the W-2 box 2 question:
  the scenarios record wages and no withholding answer.
- Pin labels use the current question wording.

In `dependent-66-blind` the scenario records that the filer can be claimed as a
dependent. `_acts_dependent` now also records `eic.not-claimable-as-dependent`
as "no", so completion no longer adds "yes". Regenerating the golden gave
identical bytes: the presentation model carries no section for that answer.

`tests/test_refund_or_amount_owed_presentation.py::test_v51_presentation_still_reads_as_before`
(another batch, still skipped) compares a v51 run with the joint golden; it
checks history and is for that batch to retire.
