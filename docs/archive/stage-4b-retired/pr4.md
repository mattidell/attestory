# Stage 4b retirement ledger for PR 4

Classification for Deliverable 2 PR 1 (mortgage). All sixteen modules have
moved. The U3 record lists nine retirements with covering tests and one
page-copy retirement. No calculation test was retired.
Each row is one test. CI seconds are the `durations` entries in
`tools/ci-node-durations.json` (run 49159659745): junit testcase time, worker wall
seconds. The live column records a call to `live_coordinate_run`, in the test or
through the helper named there. A `pytest.mark.live` mark with no such call is `no`.
The target is the lowest layer in `docs/workflow.md` (Test layers) that can show the
behavior is wrong. One target per test, the behavior the test exists for.

## Count

214 tests, 2563.079 worker-s, in 16 modules.
`tests/test_mortgage_borrowing_calculation.py` is 72 tests and 1981.240 worker-s.
The fixture-fold pin's 8.420s is the local call. The other seconds are from run 49159659745.

| Target | Tests | Worker-s |
| --- | ---: | ---: |
| unit | 74 | 334.140 |
| rule slice | 106 | 1851.940 |
| view model | 19 | 293.058 |
| live witness | 5 | 67.392 |
| retire | 10 | 16.549 |

## Live witnesses

One existing test per mortgage input path. The whole test stays the witness.
Public recorders in this tree record answers and borrowing claims. The statement
document itself is admitted as findings, so the statement-entry witness builds
those findings and then calls the coordinator.

| Path | Witness | CI s | Why this test |
| --- | --- | ---: | --- |
| statement entry | `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_corrected_statement_publishes_line8a` | 2.052 | Same-identity statement correction reaches the coordinator and publishes Schedule A line 8a. |
| borrowing recording | `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_five_effective_mappings_use_exact_real_recorded_links` | 18.323 | Records through the durable borrowing recorders, then the coordinator, and the five effective mappings pin those shared findings. |
| answers | `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_incomplete_first_answer_stays_unresolved_on_real_coordinator` | 3.897 | One real review answer reaches the coordinator, saves no mortgage interest account, and blocks line 8a. |
| review and repair | `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_single_answer_adopts_selected_questions_and_conflicting_save_is_atomic` | 3.922 | A conflicting save is refused with the revision unchanged, and one reviewed answer adopts the successor questions on the real coordinator. |
| saved explanation | `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_actual_live_run_is_associated_only_at_its_recorded_revision` | 39.198 | Reloads the presentation the coordinator wrote and associates it only at the recorded revision. |

The borrowing-recording witness also checks explanation fields. The review witness
also checks that the conflicting save is atomic. The saved-explanation witness also
reads account content. Those extra checks stay inside the chosen test. The timing
grid in the statement-review module is a case grid and moves to the view model.
The two-report offered-review result in the calculation module is a tax outcome and
moves to the rule slice. The qualified-account rows in the explanation module move
to the view model.

## Rule-slice harness

`tests/helpers/rule_slice.py` `run_slice` passes
`mortgage_payment_applicability` from
`current_mortgage_payment_comparison_applicability` on the projection it already
built. An empty reading leaves student-loan slices valid. `statement_claims`
stays the student-loan path.

`tests/helpers/mortgage_slice.py` cuts that run to the mortgage topic.
`slice_from_validation` keeps the mortgage borrowing, Form 1098, and Schedule A
mortgage-interest members the calculation tests read, including line 12e and
the Schedule A attachment, plus the parameters, source families, and closure
mappings those members read. The cut then adds their compiled producers. The
sealed core package stays the adoption pin. Each worker caches the cut by name
for its fixed core validation. No mortgage caller rewrites the compiled rules.
A test with modified rules must build a separate slice from its own validation.
The measured mortgage cut is 86 members. It is not the whole compiled package.
`return` keeps Form 1040 lines 13a through 16 and the producers those lines
name. `student-loan` adds the Form 1098-E members beside that return. The slice helper
calls `production_executor._record_safe_result` on a copy of the forward
dispositions. The report and optional completion record use those normalized
rows. The raw slice result retains its fixture metadata.

`tests/helpers/view_model.py` builds the presentation from a `SliceRun`.
The borrowing-recording witness and the duplicated-reading probe call the
coordinator through `tests/helpers/mortgage_coordinator.py`.

## Stage 6B patches

Three of the five mortgage `patch.object` sites are retired. All three now
exercise the public presentation builder through `build_view_model`.

| Retired site | Coverage |
| --- | --- |
| `projection._mortgage_interest_explanation` in `test_incidental_parameter_pin_does_not_change_recorded_reason` | Add an unrelated parameter pin to the slice’s line 8a publication and check the saved reason and zero amount. |
| `projection._mortgage_interest_explanation` in `test_completed_singleton_with_broken_publication_identity_fails` | Remove exactly one box 1 input pin from line 8a and require the statement identity error. |
| `presentation_projection._mortgage_borrowing_explanation` in `_project_borrowing_explanation_both_orders` | Project the same slice in both finding orders and compare the borrowing explanation, named conflict and payment slots. |

The two `packages.kernel.currency.compute_currency` patches in
`_project_borrowing_explanation_both_orders` remain for Stage 6B. They supply
ascending and descending walks to the borrowing projector.

`tests/test_mortgage_projection_reuse.py` line 58 patches `project` as a fold-count
spy. That is a counter for the unit tests in that module, and those tests still need
a counter. It is outside the five Stage 6B mortgage patches.

`tests/derivation/test_f1098_circumstance_defaults.py` defines `SCOPE` on line 26
and copies it into rules (lines 56 and 141), the slice spec (line 62) and the
validation package (line 292). The four outcome tests use `prepare_slice`
(line 67). No scope patches remain.

## Recorded decisions

- None of these 16 modules open a browser. Node claim rows inside
  `tests/test_mortgage_borrowing_calculation.py` (`test_payment_comparison_rows_name_each_statement`,
  `test_support_marker_row_names_its_statement`) keep their meaning on the view model.
  The payment-comparison test expects exactly two claims whose statement keys are
  `demo.f1098.stmt.a` and `demo.f1098.stmt.b`, each value `different-payments`, and
  each finding id in the group's `consumedFindingIds`. The page derives "used in this
  result" from that field. The support-marker test expects value `ready` and that
  finding id absent from `consumedFindingIds`. The page derives "not shown as used"
  from that absence. Statement labels and the must-name rule stay. The rendered
  English sentences are page copy and drop when those tests move.
  `tests/test_plain_line_texts_v96.py` is outside this inventory.
- Slice runs do not re-read saved files. The removal case does not check that
  earlier slice outputs stayed byte-for-byte, and the two offered-review cases
  do not copy a report and compare it to the model just returned. Saved-output
  behavior is
  `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_actual_live_run_is_associated_only_at_its_recorded_revision`.
- A retire row names the test that already asserts the same outcome. The ten retire
  rows are the only ones. Distinct debt-limit boundaries, the acquisition-use-missing
  case, the connected multiple-statement block, and each uncertain shared question
  stay, because each asserts a fact the covering test does not.
- The circumstance-default module runs both runners on a synthetic consumer. Its four
  outcome tests are already a rule slice. Its validation failure is a unit. None of
  them is a live witness.

## Modules

### `tests/test_mortgage_borrowing_calculation.py`

72 tests, 1981.240 worker-s. The fixture-fold pin's 8.420s is the local call.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_core_v1_admits_mortgage_successors_and_schedule_a_members` | 0.702 | no | Core v1 admits the mortgage successor rules, the Schedule A members, and the connected outputs. | unit |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_five_effective_mappings_use_exact_real_recorded_links` | 18.323 | yes, through _run_connected_case | A default connected case records borrowing links durably, and the five effective mappings pin those recorded shared findings. | live witness (borrowing recording) |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_offered_reviews_two_reports_publish_one_supported_result` | 45.629 | yes, through _run_connected_case | Two reviewed reports publish one supported line 8a result. Saved output is the statement-review witness. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_offered_refinance_answers_keep_truthful_recognition_and_withhold` | 36.853 | yes, through _run_connected_case | Refinance answers keep truthful recognition and withhold the favorable original-loan amount. Saved output is the statement-review witness. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_late_member_is_reclosed_and_recorded_through_offered_review` | 61.354 | yes, through _run_connected_case | A late member reclosed through offered review publishes its interest and blocks a singleton line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_reviewed_clear_keeps_other_debt_and_two_reports_do_not_become_singleton` | 38.558 | yes, through _run_connected_case | A reviewed clear keeps the other-debt answer, and two reports stay two reports. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_removed_exact_source_restores_only_after_fresh_assertion_and_link_confirmation` | 78.088 | yes, through _run_connected_case | Removing an exact source restores the amount only after a fresh assertion and a confirmed link. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_cannot_tell_shared_claim_withholds_favorable_local_value` | 28.088 | yes, through _run_connected_case | A cannot-tell shared claim withholds the favorable local value from line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_two_supported_reports_publish_and_save_the_full_line8a_sum` | 23.034 | yes, through _run_connected_case | Two supported reports publish and save the full line 8a sum. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_projection_keeps_unlinked_current_report_once` | 24.696 | yes, through _run_connected_case | An unlinked current report is kept once, line 8a stays blocked, and the current payment comparisons stay applicable. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_only_claims_feed_both_report_reasons_and_full_line8a_sum` | 16.641 | yes, through _run_connected_case | Shared-only claims feed both report reasons and the full line 8a sum. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_line12e_uses_schedule_a_and_saves_both_report_rows` | 23.606 | yes, through _run_connected_case | Connected line 12e uses Schedule A, and the saved explanation keeps both report rows. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_equal_copy_reports_withhold_line8a_and_line12e` | 43.937 | yes, through _run_connected_case | Equal copy reports withhold line 8a and line 12e. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_equal_distinct_payments_publish_both_lines_once` | 65.163 | yes, through _run_connected_case | Equal distinct payments publish line 8a and line 12e once. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_borrowing_explanation_ignores_current_finding_iteration_order` | 22.300 | yes, through _project_borrowing_explanation_both_orders | The borrowing explanation is the same when current findings are walked ascending and descending. | view model |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_one_report_two_borrowings_keeps_the_named_conflict_in_both_walks` | 21.571 | yes, through _project_borrowing_explanation_both_orders | One report with two borrowings keeps the named answer conflict in both finding-order walks. | view model |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_two_report_payment_comparisons_keep_both_slots_in_both_walks` | 24.021 | yes, through _project_borrowing_explanation_both_orders | Two report-payment comparisons keep both slots, in both finding-order walks. | view model |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_payment_comparison_rows_name_each_statement` | 25.737 | yes, through _run_connected_case | Exactly two payment-comparison claims name stmt.a and stmt.b, each value is different-payments, and each finding id is in consumedFindingIds. Statement labels and the must-name rule stay. | view model |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_support_marker_row_names_its_statement` | 36.060 | yes, through _run_connected_case | The support-marker claim names its own statement, its value is ready, and its finding id is not in consumedFindingIds. The other statement stays unnamed. | view model |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_missing_two_report_comparisons_withhold_both_final_lines` | 21.380 | yes, through _run_connected_case | Missing two-report comparisons withhold line 8a and line 12e. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_ordinary_asserted_support_markers_cannot_publish_two_report_total` | 33.835 | yes, through _run_connected_case | Ordinary asserted support markers do not publish the two-report total. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_duplicate_current_reading_cannot_cover_unresolved_peer_report` | 49.223 | yes, through _run_connected_case | A second copy of a current comparison reading is refused as MortgagePaymentApplicabilityInvalid. | unit |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_missing_peer_context_saves_a_blocked_comparison_explanation` | 23.501 | yes, through _run_connected_case | A saved comparison with no peer stays blocked and records that the peer report identity is unavailable. | view model |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_link_correction_keeps_old_comparison_visible_but_unusable` | 26.001 | yes, through _run_connected_case | After a link correction the old comparison stays visible, unresolved, and marked not used. | view model |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_exact_pair_survives_third_report_roundtrip_but_old_derived_amount_does_not` | 49.906 | yes, through _run_connected_case | An exact pair survives a third-report round trip, and the old derived amount does not. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_schedule_a_missing_one_boundary_blocks_attachment` | 27.039 | yes, through _run_connected_case | One missing Schedule A boundary blocks the attachment while line 8a still publishes. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_owes_claim_with_favorable_local_withholds_line8a` | 24.908 | yes, through _assert_uncertain_shared_claim_withholds_line8a | An uncertain shared owes-the-loan claim, with a favorable local answer, withholds line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_no_other_obligor_with_favorable_local_withholds_line8a` | 37.414 | yes, through _assert_uncertain_shared_claim_withholds_line8a | An uncertain shared no-other-obligor claim, with a favorable local answer, withholds line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_proceeds_with_favorable_local_withholds_line8a` | 22.699 | yes, through _assert_uncertain_shared_claim_withholds_line8a | An uncertain shared proceeds claim, with a favorable local answer, withholds line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_original_loan_with_favorable_local_withholds_line8a` | 26.187 | yes, through _assert_uncertain_shared_claim_withholds_line8a | An uncertain shared original-loan claim, with a favorable local answer, withholds line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_certificate_with_favorable_local_withholds_line8a` | 25.722 | yes, through _assert_uncertain_shared_claim_withholds_line8a | An uncertain shared certificate claim, with a favorable local answer, withholds line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_no_other_obligor_answer_is_not_favorable` | 22.987 | yes, through _assert_contrary_shared_claim_withholds_line8a | A shared no-other-obligor answer is treated as unfavorable and withholds line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_received_certificate_answer_is_not_favorable` | 26.176 | yes, through _assert_contrary_shared_claim_withholds_line8a | A shared received-certificate answer is treated as unfavorable and withholds line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_disagreeing_local_and_shared_answers_block_local_first` | 26.915 | yes, through _assert_disagreement_withholds_line8a | Disagreeing local and shared answers block line 8a when the local answer is recorded first. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_disagreeing_local_and_shared_answers_block_shared_first` | 37.362 | yes, through _assert_disagreement_withholds_line8a | Disagreeing local and shared answers block line 8a when the shared answer is recorded first. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_saved_original_loan_conflict_names_scopes_values_and_correction_path` | 32.748 | yes, through _run_connected_case | The saved original-loan conflict names both scopes, both values, the borrowing, and the correction path. | view model |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_report_b_local_answer_cannot_fill_missing_a` | 31.080 | yes, through _run_connected_case | Report B's local answer does not fill a missing answer on report A. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_correction_uses_only_current_favorable_finding` | 23.563 | yes, through _run_connected_case | A shared correction uses only the current favorable finding. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_withdrawal_leaves_independent_local_support` | 27.162 | yes, through _run_connected_case | Withdrawing the shared claim leaves the independent local support on the amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_kernel_rejects_test_only_candidate_finding_pins` | 27.733 | yes, through _run_connected_case | The kernel refuses a test-only candidate finding pin. | unit |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_retained_source_match_and_downstream_currency_on_box1_withdrawal` | 28.461 | yes, through _run_connected_case | Withdrawing box 1 keeps the retained source match and drops the current line 8a publication. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_retained_support_witness_currency_on_answer_withdrawal` | 28.124 | yes, through _run_connected_case | Withdrawing an answer marks the retained support witness not current. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_readiness_and_line12e_currency_through_ceiling_and_line8a` | 36.318 | yes, through _run_connected_case | Withdrawing the ceiling and line 8a marks readiness and line 12e currency not current. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_root_withdrawal_with_affirmed_link_does_not_restore_singleton` | 22.616 | yes, through _run_connected_case | Withdrawing the borrowing root while an affirmed link remains does not restore a singleton amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_explicit_clear_single_report_allows_only_local_legacy_amount` | 16.782 | yes, through _run_connected_case | An explicit clear of one report allows only the local legacy amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_explicit_clear_two_reports_blocks_subset_amount` | 37.597 | yes, through _run_connected_case | An explicit clear of two reports blocks a subset amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_explicit_clear_single_report_unpaid_interest_is_known_zero` | 15.940 | yes, through _run_connected_case | An explicit clear with unpaid interest publishes a known zero. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_explicit_clear_single_report_missing_local_answer_is_unresolved` | 14.854 | yes, through _run_connected_case | An explicit clear with a missing local answer stays unresolved and has no reason chain. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_withdrawn_final_report_link_does_not_restore_singleton` | 15.545 | yes, through _run_connected_case | A withdrawn final report link does not restore a singleton amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_missing_exact_report_link_blocks_connected_amount` | 22.293 | yes, through _run_connected_case | A missing exact report link blocks the connected amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_denied_exact_report_link_blocks_without_becoming_withdrawn` | 27.228 | yes, through _run_connected_case | A denied exact report link blocks, and the relationship stays denied. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_cannot_tell_exact_report_link_blocks_without_becoming_denied` | 27.031 | yes, through _run_connected_case | A cannot-tell exact report link blocks, and the relationship stays cannot-tell. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_closed_empty_f1098_family_is_not_a_mortgage_subject` | 2.889 | yes, through _run_empty_f1098_family | A closed empty Form 1098 family is not a mortgage subject and publishes no borrowing explanation. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_missing_f1098_closure_does_not_become_closed_empty` | 2.118 | yes, through _run_empty_f1098_family | A missing Form 1098 closure stays missing and does not take the closed-empty dispositions. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_removing_sole_linked_report_keeps_zero_total_and_blocks_orphaned_line12e` | 22.278 | yes, through _run_connected_case | Removing the sole linked report keeps a zero Schedule A total and blocks the orphaned line 12e. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_closed_empty_retained_account_claims_add_no_mortgage_prerequisite` | 3.645 | yes, through _run_empty_f1098_family | Retained account claims on a closed empty family add no mortgage prerequisite. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_affirmed_link_to_removed_report_is_orphan` | 24.956 | yes, through _run_connected_case | An affirmed link to a removed report is an orphan and blocks line 12e. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_withdrawn_link_to_removed_report_is_not_affirmative_orphan` | 20.219 | yes, through _run_connected_case | A withdrawn link to a removed report is not an affirmative orphan, and the remaining report can publish. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_two_active_borrowing_roots_do_not_merge_report_amounts` | 26.894 | yes, through _run_connected_case | Two active borrowing roots do not merge the report amounts into one line 8a publication. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_mfs_ceiling_above_375k_limit_blocks` | 26.310 | yes, through _run_connected_case | A connected married-filing-separately ceiling above 375000 blocks the group amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_single_ceiling_500k_with_lower_principal_publishes` | 25.000 | yes, through _run_connected_case | A connected single ceiling of 500000 with a lower principal publishes line 8a. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_origination_on_1987_cutoff_blocks_amount` | 23.466 | yes, through _run_connected_case | Origination on the 1987 cutoff date blocks the amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_origination_after_1987_cutoff_remains_supported` | 35.947 | yes, through _run_connected_case | Origination after the 1987 cutoff stays supported. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_dormant_borrowing_cannot_supply_a_missing_a_account_answer` | 27.788 | yes, through _run_connected_case | A dormant borrowing cannot supply a missing account answer for the active borrowing. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_dormant_borrowing_with_complete_a_support_does_not_add_a_subject` | 28.043 | yes, through _run_connected_case | A dormant borrowing beside complete support for A publishes A's amount and adds no second subject. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_dormant_borrowing_ceiling_cannot_supply_a_missing_a_ceiling` | 25.890 | yes, through _run_connected_case | A dormant borrowing's ceiling cannot supply a missing ceiling for the active borrowing. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_clear_a_does_not_transfer_its_other_debt_answer_to_b` | 42.150 | yes, through _run_connected_case | Clearing borrowing A does not transfer its other-debt answer onto borrowing B. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_second_report_principal_above_ceiling_blocks_group_amount` | 28.118 | yes, through _run_connected_case | A second report whose principal is above the ceiling blocks the group amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_disagreeing_box3_dates_block_group_amount` | 24.015 | yes, through _run_connected_case | Disagreeing box 3 origination dates block the group amount. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_ceiling_above_supported_cap_withholds_without_claiming_box2_excess` | 24.075 | yes, through _run_connected_case | A ceiling above the supported cap withholds the amount while each report reason stays qualified. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_new_package_without_borrowing_activity_does_not_fabricate_completed_legacy_result` | 8.328 | yes, through _run_connected_case | With no borrowing activity, line 8a stays the legacy qualified amount, with one report and no borrowing group. | rule slice |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_fixture_fold_matches_the_durable_recorders` | 8.420 | no | One connected case recorded through FixtureFold equals the same case recorded through the durable recorders. | unit |


## Builder comparisons

Generated finding ids, pins, resolved rule text, the workspace revision, and the run id were set aside. Dispositions of the slice's members (artifact, symbol, disposition, code, missing, and value) matched. The borrowing explanation, the legacy mortgage-interest explanation, and the line 12e section matched. Both runs reported `AUTHORIZATION_ABSENT`.

| Case | Basis | Mortgage publications | Explanation fields the test asserts |
| --- | --- | --- | --- |
| Two supported reports (`test_two_supported_reports_publish_and_save_the_full_line8a_sum`) | builder comparison | same; line 8a published | same; line 8a is 25500 and both report reasons are qualified |
| Missing peer (`test_missing_peer_context_saves_a_blocked_comparison_explanation`) | builder comparison | same; line 8a and line 12e blocked | same; applicability is unresolved, the peer is unavailable |
| Uncertain shared owes-the-loan (`test_uncertain_shared_owes_claim_with_favorable_local_withholds_line8a`) | builder comparison | same; line 8a blocked | same; no line 8a finding, and the effective rows are blocked |
| Explicit clear of two reports (`test_explicit_clear_two_reports_blocks_subset_amount`) | builder comparison | same; line 8a blocked | same; two reports and no line 8a finding |
| Married filing separately above 375000 (`test_connected_mfs_ceiling_above_375k_limit_blocks`) | builder comparison | same; line 8a blocked | same; no line 8a finding |
| Closed empty Form 1098 (`test_closed_empty_f1098_family_is_not_a_mortgage_subject`) | builder comparison | same; line 8a inapplicable, closed-empty total and line 12e published | same; no borrowing explanation, Schedule A total 0 |

## Fixture-act comparison

A grid case copies a base workspace built once per process, then appends the answer and claim acts in one save. The durable recorders stay on tests whose subject is recording, and on the borrowing-recording witness.

The two-supported sample was recorded both ways while the fold was built: interest 22000, box 3 date 2020-06-01, second interest 3500, annual ceiling 250000, the default shared claims, both links affirmed, and both payment comparisons `different-payments`. One log used the durable answer and claim recorders. The other copied the cached base and appended those same fixtures through one `append_batch`. Both logs held 423 acts. The acts were equal, including generated ids.
`test_fixture_fold_matches_the_durable_recorders` records that connected case both ways and asserts the acts are equal.

`test_core_v1_admits_mortgage_successors_and_schedule_a_members` already avoided the coordinator and stays that unit.

## Moved tests

No row in this module was retired. The basis words match PR 2. "Live witness" is the borrowing-recording coordinator test. "Slice only" means this PR did not diff that test against a fresh coordinator run; the test asserts what it asserted before. "Builder comparison" is one case from the group, run once through the coordinator and once through the slice while this PR was built. That comparison is not a test. "Unit" is the fixture-fold pin, which does not start a run.

| Test | Basis | What covers the invariant now |
| --- | --- | --- |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_five_effective_mappings_use_exact_real_recorded_links` | live witness | The same test. It names the borrowing-recording input path and still calls the coordinator. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_offered_reviews_two_reports_publish_one_supported_result` | slice only | The same test, on the validated slice. Saved output is `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_actual_live_run_is_associated_only_at_its_recorded_revision`. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_offered_refinance_answers_keep_truthful_recognition_and_withhold` | slice only | The same test, on the validated slice. Saved output is `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_actual_live_run_is_associated_only_at_its_recorded_revision`. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_late_member_is_reclosed_and_recorded_through_offered_review` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_reviewed_clear_keeps_other_debt_and_two_reports_do_not_become_singleton` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_removed_exact_source_restores_only_after_fresh_assertion_and_link_confirmation` | slice only | The same test, on the validated slice. Saved output is `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_actual_live_run_is_associated_only_at_its_recorded_revision`. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_cannot_tell_shared_claim_withholds_favorable_local_value` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_two_supported_reports_publish_and_save_the_full_line8a_sum` | builder comparison | The same test, on the validated slice. The two-supported-reports comparison above matched the coordinator. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_projection_keeps_unlinked_current_report_once` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_only_claims_feed_both_report_reasons_and_full_line8a_sum` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_line12e_uses_schedule_a_and_saves_both_report_rows` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_equal_copy_reports_withhold_line8a_and_line12e` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_equal_distinct_payments_publish_both_lines_once` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_borrowing_explanation_ignores_current_finding_iteration_order` | slice only | The same test builds the view model twice, patching currency for ascending and descending finding order. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_one_report_two_borrowings_keeps_the_named_conflict_in_both_walks` | slice only | The same test builds the view model twice, patching currency for ascending and descending finding order. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_two_report_payment_comparisons_keep_both_slots_in_both_walks` | slice only | The same test builds the view model twice, patching currency for ascending and descending finding order. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_payment_comparison_rows_name_each_statement` | slice only | The same test, on the view model. Two payment-comparison claims, the value different-payments, and consumed finding ids stay. Statement labels and the must-name rule stay. Citation-walk sentences are gone. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_support_marker_row_names_its_statement` | slice only | The same test, on the view model. The marker value ready and its finding id outside consumedFindingIds stay. The statement key and label stay. Citation-walk sentences are gone. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_missing_two_report_comparisons_withhold_both_final_lines` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_ordinary_asserted_support_markers_cannot_publish_two_report_total` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_duplicate_current_reading_cannot_cover_unresolved_peer_report` | slice only | The same test. The blocked lines run on the slice. The duplicated current reading is still refused by the coordinator probe in this test. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_missing_peer_context_saves_a_blocked_comparison_explanation` | builder comparison | The same test, on the view model built from the slice. The comparison-group comparison above matched the coordinator. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_link_correction_keeps_old_comparison_visible_but_unusable` | slice only | The same test, on the view model built from the slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_exact_pair_survives_third_report_roundtrip_but_old_derived_amount_does_not` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_schedule_a_missing_one_boundary_blocks_attachment` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_owes_claim_with_favorable_local_withholds_line8a` | builder comparison | The same test, on the validated slice. The shared-answers comparison above matched the coordinator. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_no_other_obligor_with_favorable_local_withholds_line8a` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_proceeds_with_favorable_local_withholds_line8a` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_original_loan_with_favorable_local_withholds_line8a` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_uncertain_shared_certificate_with_favorable_local_withholds_line8a` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_no_other_obligor_answer_is_not_favorable` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_received_certificate_answer_is_not_favorable` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_disagreeing_local_and_shared_answers_block_local_first` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_disagreeing_local_and_shared_answers_block_shared_first` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_saved_original_loan_conflict_names_scopes_values_and_correction_path` | slice only | The same test, on the view model built from the slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_report_b_local_answer_cannot_fill_missing_a` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_correction_uses_only_current_favorable_finding` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_shared_withdrawal_leaves_independent_local_support` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_kernel_rejects_test_only_candidate_finding_pins` | slice only | The same test. It projects the candidate pin and does not start a run. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_retained_source_match_and_downstream_currency_on_box1_withdrawal` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_retained_support_witness_currency_on_answer_withdrawal` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_readiness_and_line12e_currency_through_ceiling_and_line8a` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_root_withdrawal_with_affirmed_link_does_not_restore_singleton` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_explicit_clear_single_report_allows_only_local_legacy_amount` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_explicit_clear_two_reports_blocks_subset_amount` | builder comparison | The same test, on the validated slice. The clears-and-links comparison above matched the coordinator. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_explicit_clear_single_report_unpaid_interest_is_known_zero` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_explicit_clear_single_report_missing_local_answer_is_unresolved` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_withdrawn_final_report_link_does_not_restore_singleton` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_missing_exact_report_link_blocks_connected_amount` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_denied_exact_report_link_blocks_without_becoming_withdrawn` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_cannot_tell_exact_report_link_blocks_without_becoming_denied` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_closed_empty_f1098_family_is_not_a_mortgage_subject` | builder comparison | The same test, on the validated slice. The empty-family comparison above matched the coordinator. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_missing_f1098_closure_does_not_become_closed_empty` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_removing_sole_linked_report_keeps_zero_total_and_blocks_orphaned_line12e` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_closed_empty_retained_account_claims_add_no_mortgage_prerequisite` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_affirmed_link_to_removed_report_is_orphan` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_withdrawn_link_to_removed_report_is_not_affirmative_orphan` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_two_active_borrowing_roots_do_not_merge_report_amounts` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_mfs_ceiling_above_375k_limit_blocks` | builder comparison | The same test, on the validated slice. The ceilings comparison above matched the coordinator. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_single_ceiling_500k_with_lower_principal_publishes` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_origination_on_1987_cutoff_blocks_amount` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_connected_origination_after_1987_cutoff_remains_supported` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_dormant_borrowing_cannot_supply_a_missing_a_account_answer` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_dormant_borrowing_with_complete_a_support_does_not_add_a_subject` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_dormant_borrowing_ceiling_cannot_supply_a_missing_a_ceiling` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_clear_a_does_not_transfer_its_other_debt_answer_to_b` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_second_report_principal_above_ceiling_blocks_group_amount` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_disagreeing_box3_dates_block_group_amount` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_ceiling_above_supported_cap_withholds_without_claiming_box2_excess` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_new_package_without_borrowing_activity_does_not_fabricate_completed_legacy_result` | slice only | The same test, on the validated slice. |
| `tests/test_mortgage_borrowing_calculation.py::MortgageBorrowingPackageTests::test_fixture_fold_matches_the_durable_recorders` | unit | The same test. It records one connected case through FixtureFold and through the durable recorders and asserts equal acts. |

### `tests/test_mortgage_borrowing_checksum_generator.py`

1 tests, 0.001 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_mortgage_borrowing_checksum_generator.py::MortgagePackageRebuildTests::test_write_mode_refuses_existing_candidate_outputs` | 0.001 | no | Write mode refuses to replace candidate outputs that already exist. | unit |

### `tests/test_mortgage_borrowing_recording.py`

12 tests, 80.208 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_two_same_labeled_references_are_distinct_and_require_current_kind` | 3.360 | no | Two references with the same label stay distinct, and a write requires the current entity kind. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_exact_report_outcomes_and_claim_correction_keep_other_pair` | 3.935 | no | Correcting one exact-report claim keeps the other pair's finding. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_ceiling_validation_evidence_and_atomic_account_clear_preserve_other_debt` | 11.792 | no | Ceiling evidence is recorded, and an atomic account clear preserves the other borrowing's debt. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_retraction_and_stale_revision_are_scoped` | 4.017 | no | A retraction removes only its finding, and a stale revision is refused. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_all_five_shared_answers_use_distinct_types_and_evidence` | 8.995 | no | The five shared answers use distinct fact types, and each evidence row names its claim and value. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_payment_comparisons_bind_each_answer_to_the_exact_current_pair` | 10.420 | no | Each payment comparison binds to the exact current pair, and marshalling without the applicability rows is refused. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_payment_comparison_rejects_stale_or_foreign_pair_support` | 4.456 | no | A payment comparison rejects stale or foreign pair support and writes nothing. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_unresolved_comparison_is_omitted_from_every_marshal_route` | 3.830 | no | An unresolved comparison is omitted from every marshal route and keeps its unresolved value. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_payment_comparison_requires_live_support_and_link_correction_ends_pair` | 14.324 | no | A comparison requires current support, and correcting the link ends that pair's current reading. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_clear_ends_current_payment_comparison_answers` | 7.159 | no | Clearing the account ends the current payment-comparison answers. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_retracted_source_can_end_exact_orphan_link_but_cannot_create_affirmation` | 4.616 | no | A retracted source can end its orphan link and cannot create a new affirmation. | unit |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_incomplete_tail_and_reused_submission_or_evidence_refuse_atomically` | 3.304 | no | An incomplete tail, a reused submission, and reused evidence are each refused with the revision unchanged. | unit |

### `tests/test_mortgage_borrowing_review.py`

7 tests, 32.446 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_linked_report_offers_shared_facts_once_and_keeps_prior_local_correctable` | 8.045 | no | A linked report offers each shared fact once, and the prior local answer stays correctable. | unit |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_review_distinguishes_absent_ceiling_and_exact_report_links` | 1.482 | no | The review shows an absent ceiling apart from absent exact-report links, with the obligor help wording. | unit |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_obligor_help_is_conditional_on_joint_filing_on_both_review_surfaces` | 7.840 | no | Obligor help on both review surfaces is the joint-filing wording. | unit |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_reviewed_claim_write_rechecks_revision` | 2.672 | no | A reviewed claim write rechecks the revision and refuses a stale one. | unit |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_recognition_correction_and_withdrawal_keep_the_named_scope` | 6.414 | no | Recognition correction and withdrawal stay on the named borrowing scope. | unit |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_displayed_borrowing_scope_and_snapshot_are_bound_before_write` | 2.477 | no | The displayed borrowing scope and snapshot are bound before the write, and a mismatch is refused. | unit |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_displayed_borrowing_cannot_correct_withdraw_or_clear_another` | 3.516 | no | A displayed borrowing cannot correct, withdraw, or clear a different borrowing. | unit |

### `tests/test_mortgage_projection_reuse.py`

13 tests, 44.314 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_ensure_bundle_matches_a_fresh_fold_after_append_and_without_one` | 1.901 | no | Ensuring the bundle matches a fresh fold both after an append and when nothing was appended. | unit |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_separate_calls_do_not_share_a_projection` | 1.042 | no | Two separate calls each fold their own projection. | unit |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_first_answer_adopts_the_bundle_and_folds_twice` | 1.796 | no | The first answer adopts the bundle and folds twice. | unit |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_later_answer_reuses_the_adopted_bundle_projection` | 3.077 | no | A later answer reuses the adopted bundle projection. | unit |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_incomplete_record_refuses_without_writing` | 0.960 | no | An incomplete record is refused and the revision is unchanged. | unit |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_stale_revision_refuses_before_any_fold` | 0.795 | no | A stale revision is refused before any fold. | unit |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_correction_and_withdrawal_keep_current_support` | 4.016 | no | Correction and withdrawal leave only the current support finding. | unit |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_nine_answer_record_folds_twice_when_the_bundle_is_appended` | 1.911 | no | A nine-answer record folds twice when the bundle is appended, and every finding is current. | unit |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_support_called_alone_still_folds` | 4.548 | no | Reading support alone still folds once. | unit |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_review_reuses_one_projection_for_both_borrowings` | 6.635 | no | One review reuses a single projection for both borrowings. | unit |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_comparison_save_without_an_append_skips_the_repeated_fold` | 4.807 | no | Saving a comparison without an append skips the repeated fold. | unit |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_comparison_before_bundle_adoption_refreshes_after_the_append` | 3.244 | no | A comparison saved before bundle adoption is refused, the revision stays unchanged, and the bundle is not appended. | unit |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_correction_and_withdrawal_change_the_next_support_read` | 9.582 | no | A correction and a withdrawal change what the next support read returns. | unit |

### `tests/test_f1098_circumstances_calculation.py`

13 tests, 75.153 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_purchase_and_schedule_a_tie_out` | 1.880 | yes, through _run | A supported purchase publishes line 8a, ties Schedule A through line 12e and line 15, and completes the attachment. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_below_standard_and_zero_interest_stay_qualified` | 4.091 | yes, through _run | Supported interest below the standard deduction, including zero, stays qualified on line 8a and line 12e. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_determined_zeros_and_decisive_precedence` | 9.467 | yes, through _run | Determined zero reasons publish zero, and the decisive reason wins over a weaker one. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_partial_payment_and_payment_uncertainty_never_publish_amount` | 5.116 | yes, through _run | A partial payment and an uncertain payment publish no line 8a amount. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_personal_expense_timing_defaults_exceptions_and_grandfather_boundary` | 9.372 | yes, through _run | Personal-expense and timing defaults, their exceptions, and the grandfather boundary set the line 8a reason and amount. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_box2_limit_filing_status_and_missing_principal` | 10.581 | yes, through _run | The box 2 principal limit follows filing status, and a missing principal blocks the amount. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_uncertain_and_outside_coverage_reasons` | 15.177 | yes, through _run | Uncertain use and use outside coverage set their reasons and block line 12e. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_missing_new_answer_does_not_borrow_legacy_confirmation` | 1.721 | yes, through _run | A missing current answer does not borrow a legacy confirmation, and line 8a stays unresolved. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_opposite_legacy_confirmation_does_not_override_current_answer` | 4.230 | yes, through _run | An opposite legacy confirmation does not override the current answer. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_correction_and_withdrawal_use_only_current_or_reserved_default` | 5.318 | yes, through _run | A correction and a withdrawal use only the current answer or the reserved default. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_multiple_statement_and_unclosed_family_do_not_publish_single_amount` | 3.000 | yes, through _run | Multiple statements and an unclosed family block line 8a with DEPENDENCY_INVALID and publish no single amount. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_closed_empty_path_and_old_publication_bytes_remain_available` | 2.944 | yes, through _run | A closed empty path sets the line 8a and line 12e dispositions and the field disposition. | rule slice |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_nonempty_student_loan_case_remains_available_on_v44` | 2.256 | yes, through _run | A nonempty student-loan case beside the mortgage family still publishes the student-loan lines. | rule slice |

### `tests/test_f1098_circumstances_explanation.py`

12 tests, 40.480 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_qualified_and_qualified_zero_show_exact_basis_and_payer` | 6.408 | yes, through _saved_model -> circumstances_calculation._run | A qualified account and a qualified zero show the reason, deductible amount, payer, basis, and statement label. | view model |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_justified_zeros_use_their_own_content_not_qualified_basis` | 6.471 | yes, through _saved_model -> circumstances_calculation._run | Each justified zero uses its own reason and description, with no qualified basis. | view model |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_consumed_box9_default_keeps_exact_parameter_pin` | 2.159 | yes, through _saved_model -> circumstances_calculation._run | A consumed box 9 default keeps its parameter pin and is not promoted as a timing answer. | view model |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_incidental_parameter_pin_does_not_change_recorded_reason` | 1.729 | yes, through _saved_model -> circumstances_calculation._run | An unrelated parameter pin on line 8a leaves the recorded reason and a zero amount unchanged. | unit |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_completed_singleton_with_broken_publication_identity_fails` | 1.784 | yes, through _saved_model -> circumstances_calculation._run | Breaking the box 1 publication identity raises PresentationModelError. | unit |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_unresolved_and_multiple_statements_have_no_completed_account` | 8.740 | yes, through _saved_model -> circumstances_calculation._run | Unresolved and multiple-statement results save no completed mortgage interest account. | view model |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_withdrawn_timing_answer_is_not_current_account_support` | 2.668 | yes, through _saved_model -> circumstances_calculation._run | A withdrawn timing answer is absent from current account support, and the field stays unresolved. | view model |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_corrected_answer_replaces_old_support_in_saved_account` | 2.158 | yes, through _saved_model -> circumstances_calculation._run | A corrected answer replaces the old support in the saved account. | view model |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_cannot_tell_is_person_answer_and_default_is_not_promoted` | 3.753 | yes, through _saved_model -> circumstances_calculation._run | Cannot-tell stays a person answer, and the reserved default is not promoted into the account. | view model |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_strict_saved_model_rejects_ambiguous_or_malformed_accounts` | 4.607 | yes, through _saved_model -> circumstances_calculation._run | validate_presentation_model rejects an ambiguous or malformed saved account. | unit |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_page_and_rehearsal_render_the_saved_account` | 0.002 | no | The page and rehearsal sources name the mortgage renderer and the saved-account headings. | retire (none needed (page copy)) |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_borrowing_reader_functions_match_the_product_page` | 0.001 | no | The borrowing reader functions match the product page source. | unit |

### `tests/test_f1098_circumstances_vocabulary.py`

4 tests, 9.710 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_circumstances_vocabulary.py::CircumstanceVocabulary::test_bundle_loads_all_selected_types_and_exact_parameter_pins` | 0.007 | no | The circumstance bundle loads every selected type and the exact parameter pins. | unit |
| `tests/test_f1098_circumstances_vocabulary.py::CircumstanceVocabulary::test_payment_values_are_admitted_as_distinct_answers` | 0.091 | no | Distinct payment values are admitted as distinct answers, and a collision is refused. | unit |
| `tests/test_f1098_circumstances_vocabulary.py::CircumstanceVocabulary::test_every_bundle_type_and_selected_value_is_durably_admitted` | 9.519 | no | Every bundle type and selected value is admitted on a durable log. | unit |
| `tests/test_f1098_circumstances_vocabulary.py::CircumstanceVocabulary::test_statement_identity_is_separate_and_correction_displaces_only_one` | 0.093 | no | Statement identity is its own fact, and a correction displaces only that finding. | unit |

### `tests/test_f1098_mortgage_interest_lifecycle.py`

4 tests, 3.829 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_duplicate_statement_collapses_to_single_finding` | 0.025 | no | A duplicate statement at the same identity collapses to one finding, and the corrected value replaces the original. | unit |
| `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_distinct_statements_produce_multiple_findings` | 0.070 | no | Two distinct statement identities produce two findings with their own values. | unit |
| `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_corrected_statement_publishes_line8a` | 2.052 | yes, through _run | A same-identity statement correction reaches the coordinator and publishes Schedule A line 8a. | live witness (statement entry) |
| `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_multiple_statements_block_line8a_out_of_scope` | 1.682 | yes, through _run | Two unconnected statement identities block line 8a with DEPENDENCY_INVALID. | retire (tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_multiple_statement_and_unclosed_family_do_not_publish_single_amount) |

### `tests/test_f1098_mortgage_interest_line12e_track2.py`

26 tests, 50.991 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_current_package_resolves` | 1.728 | yes, through _run | Interest of 20000 resolves line 12e to published. | retire (tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_deductible_interest_greater_than_standard_requires_schedule_a) |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_deductible_interest_greater_than_standard_requires_schedule_a` | 2.215 | yes, through _run | Deductible interest above the standard deduction requires Schedule A and publishes line 12e. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_deductible_interest_less_than_standard_no_schedule_a_required` | 2.657 | yes, through _run | Deductible interest below the standard deduction publishes line 12e and does not require Schedule A. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_deductible_interest_equal_to_standard_ties_to_standard_not_required` | 1.560 | yes, through _run | Deductible interest equal to the standard deduction ties to the standard and does not require Schedule A. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_zero_interest_publishes_zero_schedule_a_not_required` | 1.614 | yes, through _run | Zero interest publishes zero on line 12e and does not require Schedule A. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_no_f1098_statement_uses_legacy_itemized_assertion` | 1.638 | yes, through _run | A closed empty family leaves the generic itemized assertion available for line 12e. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_no_f1098_statement_below_standard_uses_standard` | 1.693 | yes, through _run | With no Form 1098 and interest below the standard deduction, line 12e uses the standard deduction. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_f1098_present_guards_off_the_generic_itemized_assertion` | 1.603 | yes, through _run | Once a Form 1098 statement is admitted, line 12e ignores the raw itemized assertion. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_multiple_statements_without_borrowing_links_block` | 1.576 | yes, through _run | Multiple statements without borrowing links block line 12e. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_line13a_line13b_closed_absent_never_silent_zero` | 2.950 | yes, through _run | Lines 13a and 13b publish zero when their absence is declared, and the rules are published. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_line14_equals_line12e_plus_zero_plus_zero` | 2.090 | yes, through _run | Line 14 equals line 12e plus the two zero additions. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_taxable_income_recomputes_exactly_from_line14` | 1.930 | yes, through _run | Line 15 recomputes from line 14. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_downstream_recompute_below_standard` | 1.874 | yes, through _run | Below the standard deduction, line 14 and line 15 recompute from that smaller deduction. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_corrected_statement_recomputes_line12e` | 1.851 | yes, through _run | Correcting the same statement recomputes line 12e. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_line16_publishes_for_itemized_return` | 2.202 | yes, through _run | An itemized return publishes line 16 inside the line 15 bounds. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_path_a_no_statement_declared_reaches_line15_and_line16` | 2.877 | yes, through _run | A declared no-statement path reaches line 12e, line 15, and line 16. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_open_unanswered_family_blocks_line12e_and_cascade` | 2.342 | yes, through _run | An open unanswered family blocks line 12e and the downstream lines. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_closed_statement_proves_receipt_without_the_scope_answer` | 1.820 | yes, through _run | A closed statement proves receipt and publishes line 12e without the no-statement flag. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_no_statement_answer_conflicts_with_a_closed_statement` | 1.675 | yes, through _run | A no-statement answer that conflicts with a closed statement blocks line 12e and line 8a. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_schedule_a_boundary_missing_declaration_blocks_attachment` | 1.603 | yes, through _run | Omitting a Schedule A boundary declaration blocks the attachment as incomplete. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_schedule_a_boundary_declared_present_blocks_attachment` | 3.169 | yes, through _run | A Schedule A category declared present blocks the attachment. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_schedule_a_boundary_corrected_declaration_lifecycle` | 1.477 | yes, through _run | Correcting a present category to absent completes the Schedule A attachment. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_qbi_schedule1a_missing_declaration_blocks_line13a_line13b` | 0.859 | yes, through _run | Omitting the QBI and Schedule 1-A absence declarations blocks lines 13a and 13b with DEPENDENCY_ABSENT. | rule slice |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_citations_explanations_and_presentation` | 3.094 | yes, through _run | Line 12e carries walkable pins and citations, and the Schedule A attachment is on the presentation. | view model |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_package_and_registry_integrity` | 1.419 | no | The current package and its mortgage members validate against the registry. | unit |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_exact_entrypoints_refuse_stale_and_dangling_mutations` | 1.475 | no | A wrong version and an unknown entrypoint both fail package admission. | unit |

### `tests/test_f1098_mortgage_interest_t1.py`

5 tests, 0.013 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_single_f1098_in_scope_is_true` | 0.001 | no | One in-scope Form 1098 makes the line 8a rule applicable and returns its value. | unit |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_multiple_f1098_blocks` | 0.004 | no | Multiple Form 1098 statements make the line 8a value evaluation block. | unit |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_zero_f1098_is_false` | 0.001 | no | Zero Form 1098 statements make the line 8a rule inapplicable. | unit |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_disqualified_reason_zeros_and_unhandled_reason_blocks` | 0.003 | no | A disqualified reason publishes zero, and an unhandled reason blocks evaluation. | unit |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_unclosed_f1098_blocks` | 0.004 | no | An unclosed Form 1098 blocks evaluation. | unit |

### `tests/test_f1098_production_review_repair.py`

7 tests, 103.515 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_timing_defaults_remain_structural_and_cannot_be_submitted` | 5.047 | no | Timing questions stay relevant, not-asked cannot be submitted, and the structural defaults remain on the type. | unit |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_recorder_uncertainty_correction_and_saved_statement_reasons` | 21.368 | yes, through _run_and_reload | Uncertainty, correction, and the saved statement reasons appear on the reloaded explanation. | view model |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_named_outside_cases_and_three_justified_zeros_keep_their_dispositions` | 53.445 | yes, through _run_and_reload | Named outside-coverage reasons and the three justified zeros keep their reason codes and amount dispositions. | rule slice |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_labels_defaults_joint_return_debt_limit_and_append_only_registry` | 8.912 | yes, through _run_and_reload | The successor questions show the joint-return response labels on the saved review. | view model |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_legacy_personal_answers_do_not_satisfy_the_filing_unit_questions` | 3.158 | yes, through _run_and_reload | Legacy personal facts leave the filing-unit questions unanswered and line 8a blocked. | rule slice |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_answer_metadata_refuses_a_bundle_missing_a_selected_answer_type` | 7.663 | yes, through _run_and_reload | A bundle missing a selected v2 answer type raises PresentationModelError. | unit |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_single_answer_adopts_selected_questions_and_conflicting_save_is_atomic` | 3.922 | yes | A conflicting save against bundle v1 is refused with the revision unchanged, and one reviewed answer adopts the v2 questions and blocks the amount. | live witness (review and repair) |

### `tests/test_f1098_statement_recording.py`

7 tests, 21.492 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_single_first_ordinary_answer_builds_incomplete_account` | 1.638 | no | One ordinary answer builds an incomplete account and leaves the other questions absent. | unit |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_direct_save_revalidates_the_expected_revision_and_reused_answers_refuse` | 1.873 | no | A direct save revalidates the expected revision, and a reused answer is refused. | unit |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_direct_save_accepts_exact_statement_among_multiple_current_statements` | 2.555 | no | A direct save accepts the exact statement among several current statements. | unit |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_direct_save_refuses_missing_exact_statement_among_multiple_current_statements` | 3.115 | no | A direct save refuses when the exact statement is missing among several current statements. | unit |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_two_exact_reports_keep_independent_answers_when_one_is_corrected` | 5.114 | no | Two exact reports keep independent answers when one report is corrected. | unit |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_evidence_records_normalized_answer_and_statement_identity` | 2.646 | no | Evidence records the normalized answer and the statement identity. | unit |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_public_withdrawal_rejects_non_answer_and_reused_submission_identity` | 4.551 | no | A public withdrawal rejects a non-answer and a reused submission identity. | unit |

### `tests/test_f1098_statement_review.py`

12 tests, 94.523 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_local_no_one_else_owes_wording_matches_yes_choice` | 1.405 | no | The local no-one-else-owes question text matches the yes choice and the joint-filing help. | unit |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_real_account_admission_and_one_atomic_nine_answer_save` | 3.805 | no | A real account admits one atomic nine-answer save and shows the statement boxes on the review. | unit |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_explicit_selection_reviews_one_of_two_current_statements` | 5.929 | no | An explicit selection reviews one of two current statements, and the other is refused. | unit |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_first_save_interruption_leaves_no_adoption_or_partial_answers` | 1.750 | no | An interrupted first save leaves the log bytes and revision unchanged. | unit |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_forged_readonly_snapshot_and_directly_malformed_presentation_fail_closed` | 1.462 | no | A forged readonly snapshot and a malformed presentation are refused. | unit |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_timing_zero_one_two_and_reserved_default_are_distinct` | 4.750 | no | Timing answers zero, one, and two, and the reserved default, are distinct review states. | unit |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_irrelevant_timing_submission_unknown_and_not_asked_refuse_without_write` | 3.354 | no | An irrelevant timing submission, an unknown value, and not-asked are refused without a write. | unit |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_correction_payment_replaces_current_answer_and_withdrawal_never_asserts_opposite` | 6.897 | no | A correction replaces the current payment answer, and a withdrawal does not assert the opposite. | unit |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_withdrawing_both_timing_answers_is_one_batch_and_use_correction_retains_them` | 6.688 | no | Withdrawing both timing answers is one batch, and a use correction retains them. | unit |
| `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_incomplete_first_answer_stays_unresolved_on_real_coordinator` | 3.897 | yes | One real paid-the-interest answer reaches the coordinator, saves no mortgage interest account, and blocks line 8a. | live witness (answers) |
| `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_recorder_timing_zero_one_two_has_distinct_live_outcomes` | 15.388 | yes | Timing answers zero, one, and two save distinct reasons, and timing two completes the account. | view model |
| `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_actual_live_run_is_associated_only_at_its_recorded_revision` | 39.198 | yes | The coordinator's saved presentation associates only at its recorded revision and refuses a stale revision. | live witness (saved explanation) |

### `tests/test_f1098_v43_debt_limit_fix.py`

14 tests, 24.848 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_package_checksum_and_route` | 0.007 | no | The package checksum, version, and line 8a member route match the current package. | unit |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_over_limit_blocks_value_invalid_no_line8a_published` | 1.542 | yes, through _run_current | Principal over the limit blocks line 8a with VALUE_INVALID and blocks line 12e. | rule slice |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_at_limit_publishes_box1` | 3.254 | yes, through _run_current | Principal at the limit publishes box 1 on line 8a and line 12e. | rule slice |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_under_limit_publishes_box1` | 1.990 | yes, through _run_current | Principal of 500000, under the single limit, publishes box 1 on line 8a and line 12e. | retire (tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_box2_limit_filing_status_and_missing_principal) |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_mfs_principal_between_375k_and_750k_blocks` | 1.678 | yes, through _run_current | Married filing separately with principal between 375000 and 750000 blocks line 8a and line 12e. | rule slice |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_mfs_principal_under_375k_publishes` | 1.480 | yes, through _run_current | Married filing separately with principal under 375000 publishes line 8a. | rule slice |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_box2_missing_blocks_dependency_absent` | 2.195 | yes, through _run_current | A missing box 2 blocks line 8a and line 12e with DEPENDENCY_ABSENT. | rule slice |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_admitted_20k` | 1.670 | yes, through _run_case | An admitted 20000 interest case publishes line 8a and line 12e. | retire (tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_purchase_and_schedule_a_tie_out) |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_admitted_zero` | 2.005 | yes, through _run_case | An admitted zero-interest case publishes line 8a and line 12e at zero. | retire (tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_below_standard_and_zero_interest_stay_qualified) |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_closed_empty_no_statement` | 1.856 | yes, through _run_case | A closed empty family with no statement sets the line 8a and line 12e dispositions. | retire (tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_closed_empty_path_and_old_publication_bytes_remain_available) |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_acquisition_use_no_20k` | 1.626 | yes, through _run_current | Acquisition use answered no publishes the outside-coverage reason and blocks line 8a and line 12e. | retire (tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_uncertain_and_outside_coverage_reasons) |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_acquisition_use_missing_20k` | 1.555 | yes, through _run_case | Omitting the acquisition-use confirmation blocks the reason, line 8a, and line 12e as missing. | rule slice |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_admitted_5k_below_standard` | 1.950 | yes, through _run_case | Admitted interest of 5000, below the standard deduction, publishes line 8a and line 12e. | retire (tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_below_standard_and_zero_interest_stay_qualified) |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_admitted_8k_below_standard` | 2.040 | yes, through _run_case | Admitted interest of 8000, below the standard deduction, publishes line 8a and line 12e. | retire (tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_below_standard_and_zero_interest_stay_qualified) |

### `tests/derivation/test_f1098_circumstance_defaults.py`

5 tests, 0.316 worker-s.

| Node | CI s | live_coordinate_run | Asserts | Target |
| --- | ---: | --- | --- | --- |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_absent_values_resolve_from_exact_declarations_through_both_runners` | 0.021 | no | Absent values on the synthetic consumer resolve from the declared defaults on both runners. | rule slice |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_preexisting_box9_v1_finding_remains_usable_under_v2_binding` | 0.015 | no | A preexisting box 9 v1 finding stays usable under the v2 binding and is not re-pinned as a default. | rule slice |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_timing_answer_overrides_not_asked_default` | 0.079 | no | A timing answer overrides the not-asked default on both runners. | rule slice |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_retracting_timing_answer_restores_reserved_default` | 0.190 | no | Retracting the timing answer restores the reserved default and its parameter pin. | rule slice |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_missing_pinned_parameter_is_a_validation_failure` | 0.011 | no | A missing pinned parameter fails package validation with BINDING_DEFAULT_ABSENT. | unit |


## U3 moves

The other fifteen modules now run at the layer named in the classification.
Basis words match the calculation record. "Live witness" is one of the four
remaining coordinator tests, and its docstring names the input path. "Slice
only" is the same test on the named slice or on the view model built from it.
"Builder comparison" is the one case from that module group run through the
coordinator and through the slice while this unit was built. "Unit" means the
test already avoided the coordinator. Local calls around 0.4s or slower guided
manual live marking. Some marks apply to a whole class or module based on
its slowest call, so cheap cases can also run in the live lane. The source
checks and fast-lane budget in `tests/conftest.py` still apply.

The v43 module had these local pytest call times after caching the cut,
with automatic workers and a cold process per worker. Only the checksum
test is unmarked.

| v43 test | Call (s) |
| --- | ---: |
| `test_package_checksum_and_route` | 0.01 |
| `test_over_limit_blocks_value_invalid_no_line8a_published` | 1.56 |
| `test_at_limit_publishes_box1` | 1.60 |
| `test_mfs_principal_between_375k_and_750k_blocks` | 1.57 |
| `test_mfs_principal_under_375k_publishes` | 1.54 |
| `test_box2_missing_blocks_dependency_absent` | 1.56 |
| `test_acquisition_use_missing_20k` | 1.56 |

The saved-explanation witness
`tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_actual_live_run_is_associated_only_at_its_recorded_revision`
covers saved-run association. The review slice writes its own paired records
so that the tests can inspect saved content.

### Builder comparisons

Generated finding ids, pins, resolved rule text, the workspace revision, and
the run id were set aside. Dispositions of the slice's members matched the
coordinator on artifact, disposition, code, missing, and symbol. Publication
values matched for every symbol the slice publishes. The coordinator also
publishes the rest of the return. The account reason, deductible amount, and
payer matched where an account was present.

| Case | Group | Result |
| --- | --- | --- |
| Qualified purchase, interest 20000 | circumstances calculation | same; line 12e is 20000 and the account reason is qualified |
| The same purchase | circumstances explanation | same account: reason qualified, amount 20000, payer `demo.f1098.lender.a` |
| Qualified interest 20000 | line 12e | same; line 12e is 20000 and the account reason is qualified |
| Interest 20000, box 2 200000 | debt limit | same; line 12e is 20000 and the account reason is qualified |
| Home is not collateral | production review | same; account reason `not-collateral`, amount 0, line 12e is 15750 |
| Personal-expense answers before the timing answers | statement-review timing grid | same; neither side has a completed account or a line 12e value yet |
| Absent circumstance values | circumstance defaults | Synthetic consumer. `run_slice` matched the forward and reference runners: box 9 is 1 and both timing values are `not-asked`. This consumer does not call the coordinator. |

### Retired tests

| Test | Covering test |
| --- | --- |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_page_and_rehearsal_render_the_saved_account` | none needed (page copy) |
| `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_multiple_statements_block_line8a_out_of_scope` | `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_multiple_statement_and_unclosed_family_do_not_publish_single_amount` |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_current_package_resolves` | `test_deductible_interest_greater_than_standard_requires_schedule_a` |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_under_limit_publishes_box1` | `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_box2_limit_filing_status_and_missing_principal` |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_admitted_20k` | `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_purchase_and_schedule_a_tie_out` |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_admitted_zero` | `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_below_standard_and_zero_interest_stay_qualified` |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_admitted_5k_below_standard` | `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_below_standard_and_zero_interest_stay_qualified` |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_admitted_8k_below_standard` | `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_below_standard_and_zero_interest_stay_qualified` |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_closed_empty_no_statement` | `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_closed_empty_path_and_old_publication_bytes_remain_available` |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_acquisition_use_no_20k` | `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_uncertain_and_outside_coverage_reasons` |

### Warm case timing

After one warm-up, the median of nine qualified purchase calls
(`_run("supported-purchase", 20000.0)`, both runners and the view model)
went from 0.5402s to 0.4007s per case with the named cache.
The median warm `mortgage_slice("return")` lookup went from
125.07 ms to 0.12 µs. Each version ran in a fresh process.

### Local module wall times

Each column measures one separate pytest process per module, including startup
and automatic xdist workers. Before uses the parent of the U3 move. After uses
the branch immediately before these review repairs. Both used scratch exports.
These are elapsed seconds, so they differ from the summed CI worker times above.

| Module | Before (s) | After (s) |
| --- | ---: | ---: |
| `tests/test_mortgage_borrowing_checksum_generator.py` | 1.92 | 2.34 |
| `tests/test_mortgage_borrowing_recording.py` | 7.62 | 7.94 |
| `tests/test_mortgage_borrowing_review.py` | 4.58 | 4.61 |
| `tests/test_mortgage_projection_reuse.py` | 7.65 | 7.74 |
| `tests/test_f1098_circumstances_calculation.py` | 13.03 | 10.23 |
| `tests/test_f1098_circumstances_explanation.py` | 7.54 | 5.93 |
| `tests/test_f1098_circumstances_vocabulary.py` | 4.34 | 4.47 |
| `tests/test_f1098_mortgage_interest_lifecycle.py` | 3.92 | 3.28 |
| `tests/test_f1098_mortgage_interest_line12e_track2.py` | 6.96 | 6.0 |
| `tests/test_f1098_mortgage_interest_t1.py` | 1.95 | 2.31 |
| `tests/test_f1098_production_review_repair.py` | 25.61 | 21.28 |
| `tests/test_f1098_statement_recording.py` | 4.32 | 4.34 |
| `tests/test_f1098_statement_review.py` | 17.16 | 16.98 |
| `tests/test_f1098_v43_debt_limit_fix.py` | 5.39 | 3.59 |
| `tests/derivation/test_f1098_circumstance_defaults.py` | 2.03 | 2.42 |

The four durable suites below also ran separately with `--durations=0 -n 0`
before and after switching to a minimal Form 1098 seed. Wall time is pytest’s
elapsed time. Call totals sum the displayed durations. The seed admits the
filing status and closed statement family through `ActLog.append_batch`.
Production recorders still adopt their bundles and save the answers and claims.
Live routing and the completed statement-review seed are unchanged.

| Module | Wall before (s) | Wall after (s) | Calls before (s) | Calls after (s) | Slowest before (s) | Slowest after (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `tests/test_f1098_statement_recording.py` | 8.14 | 0.49 | 7.97 | 0.34 | 1.84 | 0.10 |
| `tests/test_mortgage_borrowing_recording.py` | 25.20 | 1.41 | 25.01 | 1.34 | 4.29 | 0.27 |
| `tests/test_mortgage_borrowing_review.py` | 10.17 | 0.52 | 10.04 | 0.45 | 2.01 | 0.11 |
| `tests/test_mortgage_projection_reuse.py` | 14.99 | 0.85 | 14.87 | 0.72 | 2.78 | 0.14 |

The debt-limit comparison used the admitted 20000 case with principal 200000.
That case was retired in favor of the qualified purchase test. The remaining
boundary cases have no separate builder comparison.

### Moved tests

| Test | Basis | What covers the invariant now |
| --- | --- | --- |
| `tests/test_mortgage_borrowing_checksum_generator.py::MortgagePackageRebuildTests::test_write_mode_refuses_existing_candidate_outputs` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_two_same_labeled_references_are_distinct_and_require_current_kind` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_exact_report_outcomes_and_claim_correction_keep_other_pair` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_ceiling_validation_evidence_and_atomic_account_clear_preserve_other_debt` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_retraction_and_stale_revision_are_scoped` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_all_five_shared_answers_use_distinct_types_and_evidence` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_payment_comparisons_bind_each_answer_to_the_exact_current_pair` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_payment_comparison_rejects_stale_or_foreign_pair_support` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_unresolved_comparison_is_omitted_from_every_marshal_route` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_payment_comparison_requires_live_support_and_link_correction_ends_pair` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_clear_ends_current_payment_comparison_answers` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_retracted_source_can_end_exact_orphan_link_but_cannot_create_affirmation` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_recording.py::MortgageBorrowingRecordingTests::test_incomplete_tail_and_reused_submission_or_evidence_refuse_atomically` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_linked_report_offers_shared_facts_once_and_keeps_prior_local_correctable` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_review_distinguishes_absent_ceiling_and_exact_report_links` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_obligor_help_is_conditional_on_joint_filing_on_both_review_surfaces` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_reviewed_claim_write_rechecks_revision` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_recognition_correction_and_withdrawal_keep_the_named_scope` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_displayed_borrowing_scope_and_snapshot_are_bound_before_write` | unit | Same test (direct checks). |
| `tests/test_mortgage_borrowing_review.py::MortgageBorrowingReviewTests::test_displayed_borrowing_cannot_correct_withdraw_or_clear_another` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_ensure_bundle_matches_a_fresh_fold_after_append_and_without_one` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_separate_calls_do_not_share_a_projection` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_first_answer_adopts_the_bundle_and_folds_twice` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_later_answer_reuses_the_adopted_bundle_projection` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_incomplete_record_refuses_without_writing` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_stale_revision_refuses_before_any_fold` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_correction_and_withdrawal_keep_current_support` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::F1098ProjectionReuseTests::test_nine_answer_record_folds_twice_when_the_bundle_is_appended` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_support_called_alone_still_folds` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_review_reuses_one_projection_for_both_borrowings` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_comparison_save_without_an_append_skips_the_repeated_fold` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_comparison_before_bundle_adoption_refreshes_after_the_append` | unit | Same test (direct checks). |
| `tests/test_mortgage_projection_reuse.py::MortgageProjectionReuseTests::test_correction_and_withdrawal_change_the_next_support_read` | unit | Same test (direct checks). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_purchase_and_schedule_a_tie_out` | builder comparison | Same test (qualified purchase case above). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_supported_below_standard_and_zero_interest_stay_qualified` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_determined_zeros_and_decisive_precedence` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_partial_payment_and_payment_uncertainty_never_publish_amount` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_personal_expense_timing_defaults_exceptions_and_grandfather_boundary` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_box2_limit_filing_status_and_missing_principal` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_uncertain_and_outside_coverage_reasons` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_missing_new_answer_does_not_borrow_legacy_confirmation` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_opposite_legacy_confirmation_does_not_override_current_answer` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_correction_and_withdrawal_use_only_current_or_reserved_default` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_multiple_statement_and_unclosed_family_do_not_publish_single_amount` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_closed_empty_path_and_old_publication_bytes_remain_available` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_calculation.py::MortgageCircumstanceCalculation::test_nonempty_student_loan_case_remains_available_on_v44` | slice only | Same test (validated slice). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_qualified_and_qualified_zero_show_exact_basis_and_payer` | builder comparison | Same test (qualified account case above). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_justified_zeros_use_their_own_content_not_qualified_basis` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_consumed_box9_default_keeps_exact_parameter_pin` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_incidental_parameter_pin_does_not_change_recorded_reason` | slice only | Same test (unit checks with slice output). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_completed_singleton_with_broken_publication_identity_fails` | slice only | Same test (unit checks with slice output). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_unresolved_and_multiple_statements_have_no_completed_account` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_withdrawn_timing_answer_is_not_current_account_support` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_corrected_answer_replaces_old_support_in_saved_account` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_cannot_tell_is_person_answer_and_default_is_not_promoted` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_strict_saved_model_rejects_ambiguous_or_malformed_accounts` | slice only | Same test (unit checks with slice output). |
| `tests/test_f1098_circumstances_explanation.py::TestF1098CircumstancesExplanation::test_borrowing_reader_functions_match_the_product_page` | unit | Same test (direct checks). |
| `tests/test_f1098_circumstances_vocabulary.py::CircumstanceVocabulary::test_bundle_loads_all_selected_types_and_exact_parameter_pins` | unit | Same test (direct checks). |
| `tests/test_f1098_circumstances_vocabulary.py::CircumstanceVocabulary::test_payment_values_are_admitted_as_distinct_answers` | unit | Same test (direct checks). |
| `tests/test_f1098_circumstances_vocabulary.py::CircumstanceVocabulary::test_every_bundle_type_and_selected_value_is_durably_admitted` | unit | Same test (direct checks). |
| `tests/test_f1098_circumstances_vocabulary.py::CircumstanceVocabulary::test_statement_identity_is_separate_and_correction_displaces_only_one` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_duplicate_statement_collapses_to_single_finding` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_distinct_statements_produce_multiple_findings` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_lifecycle.py::TestF1098Lifecycle::test_corrected_statement_publishes_line8a` | live witness | Same test (statement entry through the coordinator). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_deductible_interest_greater_than_standard_requires_schedule_a` | builder comparison | Same test (interest 20000 case above). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_deductible_interest_less_than_standard_no_schedule_a_required` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_deductible_interest_equal_to_standard_ties_to_standard_not_required` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_zero_interest_publishes_zero_schedule_a_not_required` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_no_f1098_statement_uses_legacy_itemized_assertion` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_no_f1098_statement_below_standard_uses_standard` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_f1098_present_guards_off_the_generic_itemized_assertion` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_multiple_statements_without_borrowing_links_block` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_line13a_line13b_closed_absent_never_silent_zero` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_line14_equals_line12e_plus_zero_plus_zero` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_taxable_income_recomputes_exactly_from_line14` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_downstream_recompute_below_standard` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_corrected_statement_recomputes_line12e` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_line16_publishes_for_itemized_return` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_path_a_no_statement_declared_reaches_line15_and_line16` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_open_unanswered_family_blocks_line12e_and_cascade` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_closed_statement_proves_receipt_without_the_scope_answer` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_no_statement_answer_conflicts_with_a_closed_statement` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_schedule_a_boundary_missing_declaration_blocks_attachment` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_schedule_a_boundary_declared_present_blocks_attachment` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_schedule_a_boundary_corrected_declaration_lifecycle` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_qbi_schedule1a_missing_declaration_blocks_line13a_line13b` | slice only | Same test (validated slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_citations_explanations_and_presentation` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_package_and_registry_integrity` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_line12e_track2.py::TestF1098Line12eTrack2::test_exact_entrypoints_refuse_stale_and_dangling_mutations` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_single_f1098_in_scope_is_true` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_multiple_f1098_blocks` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_zero_f1098_is_false` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_disqualified_reason_zeros_and_unhandled_reason_blocks` | unit | Same test (direct checks). |
| `tests/test_f1098_mortgage_interest_t1.py::TestF1098MortgageInterestRule::test_unclosed_f1098_blocks` | unit | Same test (direct checks). |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_timing_defaults_remain_structural_and_cannot_be_submitted` | unit | Same test (direct checks). |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_recorder_uncertainty_correction_and_saved_statement_reasons` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_named_outside_cases_and_three_justified_zeros_keep_their_dispositions` | builder comparison | Same test (home is not collateral case above). |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_labels_defaults_joint_return_debt_limit_and_append_only_registry` | slice only | Same test (view model from the slice). |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_legacy_personal_answers_do_not_satisfy_the_filing_unit_questions` | slice only | Same test (validated slice). |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_answer_metadata_refuses_a_bundle_missing_a_selected_answer_type` | slice only | Same test (unit checks with slice output). |
| `tests/test_f1098_production_review_repair.py::F1098ProductionReviewRepairTests::test_v2_single_answer_adopts_selected_questions_and_conflicting_save_is_atomic` | live witness | Same test (review and repair through the coordinator). |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_single_first_ordinary_answer_builds_incomplete_account` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_direct_save_revalidates_the_expected_revision_and_reused_answers_refuse` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_direct_save_accepts_exact_statement_among_multiple_current_statements` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_direct_save_refuses_missing_exact_statement_among_multiple_current_statements` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_two_exact_reports_keep_independent_answers_when_one_is_corrected` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_evidence_records_normalized_answer_and_statement_identity` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_recording.py::F1098StatementRecordingTests::test_public_withdrawal_rejects_non_answer_and_reused_submission_identity` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_local_no_one_else_owes_wording_matches_yes_choice` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_real_account_admission_and_one_atomic_nine_answer_save` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_explicit_selection_reviews_one_of_two_current_statements` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_first_save_interruption_leaves_no_adoption_or_partial_answers` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_forged_readonly_snapshot_and_directly_malformed_presentation_fail_closed` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_timing_zero_one_two_and_reserved_default_are_distinct` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_irrelevant_timing_submission_unknown_and_not_asked_refuse_without_write` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_correction_payment_replaces_current_answer_and_withdrawal_never_asserts_opposite` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098StatementReviewTests::test_withdrawing_both_timing_answers_is_one_batch_and_use_correction_retains_them` | unit | Same test (direct checks). |
| `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_incomplete_first_answer_stays_unresolved_on_real_coordinator` | live witness | Same test (answers through the coordinator). |
| `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_recorder_timing_zero_one_two_has_distinct_live_outcomes` | builder comparison | Same test (before timing answers case above). |
| `tests/test_f1098_statement_review.py::F1098SavedRunAssociationTests::test_actual_live_run_is_associated_only_at_its_recorded_revision` | live witness | Same test (saved explanation through the coordinator). |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_package_checksum_and_route` | unit | Same test (direct checks). |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_over_limit_blocks_value_invalid_no_line8a_published` | slice only | Same test (validated slice). |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_at_limit_publishes_box1` | slice only | Same test (validated slice). |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_mfs_principal_between_375k_and_750k_blocks` | slice only | Same test (validated slice). |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_mfs_principal_under_375k_publishes` | slice only | Same test (validated slice). |
| `tests/test_f1098_v43_debt_limit_fix.py::TestLine8aV2DebtLimit::test_box2_missing_blocks_dependency_absent` | slice only | Same test (validated slice). |
| `tests/test_f1098_v43_debt_limit_fix.py::TestSevenP0CasesUnchangedOnV43::test_acquisition_use_missing_20k` | slice only | Same test (validated slice). |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_absent_values_resolve_from_exact_declarations_through_both_runners` | builder comparison | Same test (synthetic defaults case above). |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_preexisting_box9_v1_finding_remains_usable_under_v2_binding` | slice only | Same test (validated slice). |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_timing_answer_overrides_not_asked_default` | slice only | Same test (validated slice). |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_retracting_timing_answer_restores_reserved_default` | slice only | Same test (validated slice). |
| `tests/derivation/test_f1098_circumstance_defaults.py::SyntheticF1098DefaultConsumer::test_missing_pinned_parameter_is_a_validation_failure` | unit | Same test (direct checks). |

### Open items

`tests/helpers/current_core_returns.py` imports helpers from five test modules
at lines 36–48 and 521. The local import at line 521 also comes from
`test_form_1099_withholding`. These dependencies predate PR 1 and remain
outside its scope.
