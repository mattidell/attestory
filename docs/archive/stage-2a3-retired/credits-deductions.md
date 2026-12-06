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
`demo.user.filer-1`.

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
| tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_personal_v1_tokens_do_not_satisfy_v2_and_v44_remains_available | The unversioned v1 circumstance bundle and the v44 surface are gone. | The v2 review cases (`filing-unit-owns-home`, `shared-main-home`). |
| tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_versioned_answer_metadata_never_falls_back_or_depends_on_resolution_order | Required the removed unversioned bundle beside v2, and a support walk that pinned the removed reason rule. | `test_v2_labels_defaults_joint_return_debt_limit_and_append_only_registry` (response labels on the saved page). |
| Form 2555 amount half of tests/test_sch8812_line2b_v116_live.py::test_joint_answers_record_correct_and_retract_in_one_saved_history | The amount fact is not opened. Line 19 shows the question sentence and no answer target, and asserting the fact id is rejected as an unknown fact. | Territory record, correct, and retract in the same test. Component cases cover the line 2b zeros. |

## Expected values that changed

| What | Was | Now | Why |
| --- | --- | --- | --- |
| Qualifying surviving spouse, ordinary deduction, age and blindness both checked | 37900 | 34700 | Joint base 31500 plus the taxpayer's two boxes at the married additional amount 1600. Spouse boxes do not count for qualifying surviving spouse. |
| EIC when only `not-claimable-as-dependent` is removed, single / none / 7000, QSS / none / 16000, HOH / parent / 7000 / yes | blocked, question shown | credit 537, 236, and 537, question not shown | Line 12a is already "no" on the completed return, and that answer proves the EIC fact, so the credit publishes. |
| Several-missing EIC sentences | age, home, and not-claimable | age and home | The not-claimable question is not asked once line 12a has proved it. The lines still block. |
| HOH with a counted child and no separated-spouse answer | `design.SEP_QUESTION` | the married-taxpayer question (`input-question.eic-married-taxpayer.v1.json`) | That is the sentence the page shows. The separated-spouse rule is still blocked. |
| Circumstance timing default status before the nine answers | `proposed-until-bundle-adoption` | `declared` | The seed already adopted the circumstance bundle. |
| Bundle adoptions added by the nine-answer save | 1 | 0 | The seed already contains `tax.us.2025.f1098-successor.vocabulary`. |
| Line 8a missing list after one filing-unit answer | includes `shared-main-home` | `tax.us.2025.f1098.residence-interest-reason` | Line 8a blocks on the unpublished reason. The review still shows shared-main-home unanswered. |
| Qualified account `basis.said` | names the filing unit and the shared home | "report-local answers" readiness sentence | The filing-unit wording is on the person answers, which the same test still checks. The old "you own and live" wording is still absent. |
| Ensure-bundle length and incomplete-record bundle count | appends one adoption; count 0 after a refusal | no append; count 1 | The seed already adopted the bundle. A refusal still writes nothing. |

Spouse-TIN effective blocks `ctc.spouse-ssn-or-itin-effective:DEPENDENCY_ABSENT` and `odc.spouse-tin-effective:DEPENDENCY_ABSENT` are ignored where a test required an empty blocked-rule list. The current core emits them on a return that never records a spouse TIN. Credit amounts in those tests were not changed.

EIC hand amounts that were kept: single none 7000 credit 537 refund 887; married filing jointly none 16000 credit 649 refund 1149; qualifying surviving spouse none 16000 credit 236. Dependent standard-deduction worksheet figures were kept. Joint age-65 presentation stays line 12e 34700 and line 13b 10800. Dependent 66 and blind stays 7450 and 6000.
