# Stage 2A-3 retarget ledger: hubs

Batch `hubs`: the shared test modules other test files import. Their builders
record returns the way a removed core asked for them. The retarget keeps the
builders and runs what they record on the current core (v1) through
`tests/helpers/current_core_upgrade.py`:

- every bundle adoption carries the current bundle body; every family pin the
  current family version; acts on a retired family (the scalar sale families,
  the accrued-interest adjustment family) and assertions of retired fact types
  are left out;
- the return is completed from the reference outputs' complete base return
  (`demo/coverage/wages-50000`, the same builder chain migrated to v1 by
  `tools/reference_outputs.py`): a family the scenario never opened is opened
  and closed as the base does, and a return-level answer the scenario does not
  give is given as the base gives it; statement facts keyed on the scenario's
  own entities are never invented; a joint return states the spouse's age and
  blindness false;
- `_finish` (`tests/test_refund_or_amount_owed_track1.py`) always adopts the
  current core through it; its package and release arguments are accepted and
  ignored, so importers keep working unchanged. A test that leaves a
  return-level answer out on purpose passes `withhold=`.

Tax results on v1 are guarded by the reference outputs
(`tests/test_reference_outputs.py`).

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_refund_or_amount_owed_track1.py::LineTwentyWithoutForeignTax::test_v51_package_is_unaffected | Compares the removed v51 package with its v52 successor. | Nothing needed; the other line 20 / line 22 cases run on v1. |
| tests/test_form1099g_box1_schedule1_line7.py::PackageExclusivityCases::test_v20_package_validates | Validates the removed v20 package. | Retargeted as `test_current_package_validates` (the v1 package against the corpus and registry). |
| tests/test_form1099g_box1_schedule1_line7.py::PackageExclusivityCases::test_package_union_preserves_ratified_tip_members | Compares the removed v19 and v20 member lists. | Nothing needed (history). |
| tests/test_form1099g_box1_schedule1_line7.py::PackageExclusivityCases::test_historical_v17_still_validates | Validates the removed v17 package. | Nothing needed (history). |
| tests/test_form1099g_box1_schedule1_line7.py::PackageExclusivityCases::test_historical_line9_versions_immutable | Reads removed line 9 versions v1 to v4. | Nothing needed (history). |
| tests/test_form1099g_box1_schedule1_line7.py::CompatibilityCases::test_r1_line2a_and_box8_route_still_executes | Checks v20 members and re-runs another file's test by name. | The named tests in their own files; the reference outputs. |
| tests/test_form1099g_box1_schedule1_line7.py::CompatibilityCases::test_r2_schedule_b_route_still_executes | As r1. | As r1. |
| tests/test_form1099g_box1_schedule1_line7.py::CompatibilityCases::test_r3_schedule_d_and_carryover_routes_still_execute | As r1. | As r1. |
| tests/test_form1099g_box1_schedule1_line7.py::CompatibilityCases::test_r4_form8949_route_still_executes | As r1. | As r1. |
| tests/test_form1099g_box1_schedule1_line7.py::LiveEvidenceCases::test_n1_missing_box4_companion_rejected | The box 4 absent-or-zero companion was required by core v58 and earlier; the current core records Form 1099-G box 4 in its own family and does not require the companion. | `tests/test_form_1099_withholding.py` (box 4 family, line 25b). |
| tests/test_form1099g_box1_schedule1_line7.py::LiveEvidenceCases::test_p15b_box4_null_to_zero_displaces | Checks that correcting the retired companion re-derives line 8; the current line 8 does not read it. | Nothing needed; `test_p4` / `test_p15` keep the box 1 correction invariant. |
| tests/test_form_1099_withholding.py::SuccessionFromV58::test_before_the_social_security_handover_a_v58_answer_set_blocks_on_three_families | Migration between removed cores v58 and v59. | `NewFamilyClosures::test_an_unclosed_new_family_blocks_naming_the_family` (v1). |
| tests/test_form_1099_withholding.py::SuccessionFromV58::test_after_the_handover_and_before_the_reconfirmation_only_the_closure_blocks | The SSA family v1 to v2 hand-over between removed cores. | Nothing needed (history). |
| tests/test_form_1099_withholding.py::SuccessionFromV58::test_after_the_reconfirmation_and_both_closures_every_published_symbol_equals_its_v58_value | v58 / v59 equivalence. | The reference outputs. |
| tests/test_form_1099_withholding.py::SuccessionFromV58::test_a_v58_answer_set_with_no_ssa_1099_goes_through_the_same_path | v58 / v59 equivalence and hand-over. | The reference outputs. |
| tests/test_form_1099_withholding.py::EarlierPackagesStillRefuse::test_a_nonzero_1099g_box_4_is_still_refused_on_v58 | A refusal only v58 had. | Nothing needed. |
| tests/test_form_1099_withholding.py::EarlierPackagesStillRefuse::test_a_nonzero_ssa_box_6_is_still_refused_on_v58 | A refusal only v58 had. | Nothing needed. |
| tests/test_form_1099_withholding.py::EarlierPackagesStillRefuse::test_a_log_that_adopts_v59_is_refused_on_v58_by_the_registry_check | Coexistence of v58 and v59 registries. | Nothing needed. |
| tests/test_form_1099_withholding.py::EarlierPackagesStillRefuse::test_a_log_recorded_on_v59_with_1099g_withholding_is_refused_on_v58_naming_the_companion | A refusal only v58 had. | Nothing needed. |
| tests/test_form_1099_withholding.py::EarlierPackagesStillRefuse::test_a_log_recorded_on_v59_with_ssa_withholding_is_refused_on_v58_naming_the_companion | A refusal only v58 had. | Nothing needed. |
| tests/test_form_1099_withholding.py::SocialSecurityHandover::test_the_handover_is_refused_under_v58_because_v58_declares_the_family_the_chain_is_on | Hand-over between removed cores. | Nothing needed (history). |
| tests/test_form_1099_withholding.py::SocialSecurityHandover::test_a_second_handover_is_refused | Hand-over from the removed SSA family v1. | Nothing needed (history). |
| tests/test_form_1099_withholding.py::SocialSecurityHandover::test_the_durable_recorder_hands_over_once_on_a_real_log | Hand-over from the removed SSA family v1, resolved on the v59 surface. | Nothing needed (history). |
| tests/test_form_1099_withholding.py::SocialSecurityHandover::test_the_explanation_of_line_6a_and_6b_cites_the_v2_family | Checks citations of a statement recorded on the retired v1 chain. | Nothing needed (history). |
| tests/test_form_1099_k_income.py::V60AdmitsTheUnemploymentWithholdingReturn::test_v60_shares_the_v59_withholding_declaration | Compares removed cores' companion declarations. | Nothing needed. |
| tests/test_form_1099_k_income.py::V60AdmitsTheUnemploymentWithholdingReturn::test_v60_counts_the_track1_unemployment_withholding_return_as_v59_does | v59 / v60 equivalence. | `tests/test_form_1099_withholding.py::UnemploymentWithholding` (v1). |
| tests/test_form_1099_k_income.py::UnresolvedForm1099KBlocksLine10::test_box4_150_blocks_line10_and_keeps_line_25b | A box 4 amount no longer makes a Form 1099-K statement unresolved: the current core records box 4 in its own family and adds it to line 25b. | Reference outputs `demo/coverage/f1099k-box4-50`. |
| tests/test_form_1099_k_income.py::UnresolvedForm1099KBlocksLine10::test_a_v59_log_adopted_onto_v60_keeps_the_resolved_values | Adoption between removed cores. | Nothing needed. |
| tests/test_form_1099_k_income.py::UnresolvedForm1099KBlocksLine10::test_v59_still_publishes_downstream_lines_when_the_1099k_is_unresolved | Pins a gap only v59 had. | Nothing needed. |
| tests/test_form_1099_k_income.py::SocialSecurityWithholdingOnV60::test_form_ssa_1099_withholding_equals_v59 | v59 / v60 equivalence. | `tests/test_form_1099_withholding.py::SocialSecurityWithholding` (v1). |

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| test_form1099g_box1_schedule1_line7.py::CitizenContractCases::test_line9_v5_adds_line8_exactly_once | `test_line9_adds_line8_exactly_once` (the current line 9; the v4 history half dropped). |
| test_form1099g_box1_schedule1_line7.py::LiveEvidenceCases::test_p16_presentation_golden_structural_equality | `test_p16_presentation_line8_structure`: the structural checks stay; the equality with the committed v20-era presentation golden is dropped (presentation is not part of the invariant record; the golden and its generator are left in place, unused by tests). |
| test_form_1099_withholding.py::SuccessionFromV58::test_an_unclosed_new_family_blocks_naming_the_family | `NewFamilyClosures::test_an_unclosed_new_family_blocks_naming_the_family`. |
| test_form_1099_withholding.py::SuccessionFromV58::test_a_recorded_amount_counts_before_its_closure_exactly_as_1099int_box_4_does | `NewFamilyClosures::test_a_recorded_amount_does_not_stand_for_the_closure` (behaviour changed, below). |
| test_form_1099_withholding.py::UnemploymentWithholding::test_a_statement_with_no_box_4_amount_adds_nothing | `test_a_statement_with_no_box_4_answer_blocks_line_25b_naming_it` (behaviour changed, below). |
| test_form_1099_withholding.py::InterestWithoutItsBox4Answer::test_a_1099int_statement_with_no_box_4_answer_behaves_as_on_v58 | `StatementsWithoutTheirBox4Answer::test_a_1099int_statement_with_no_box_4_answer_blocks_line_25b`, plus `test_answered_box_4_amounts_reach_line_25b` for the old figures. |
| test_form_1099_withholding.py::DividendsAndRetirementWithoutTheirBox4Answer::test_a_1099div_statement_with_no_box_4_answer_behaves_as_on_v58 | `StatementsWithoutTheirBox4Answer::test_a_1099div_statement_with_no_box_4_answer_blocks_line_25b`. |
| test_form_1099_withholding.py::DividendsAndRetirementWithoutTheirBox4Answer::test_a_1099r_statement_with_no_box_4_answer_behaves_as_on_v58 | `StatementsWithoutTheirBox4Answer::test_a_1099r_statement_with_no_box_4_answer_blocks_line_25b`. |
| test_form_1099_k_income.py::UnresolvedForm1099KBlocksLine10::test_an_omitted_circumstance_answer_blocks_the_same_way | `test_an_omitted_circumstance_answer_blocks_line10_and_keeps_line_25b` (the v59 comparison dropped; line 25b still publishes). |
| test_form_1099_k_income.py::UnresolvedForm1099KBlocksLine10::test_supported_loss_publishes_the_v59_values | `test_supported_loss_publishes_the_values_of_the_return_without_it`. |
| test_form_1099_k_income.py::UnresolvedForm1099KBlocksLine10::test_no_form_1099k_publishes_the_v59_values | Folded into the supported-loss test (its baseline run). |
| test_form_1099_k_income.py::MixedForm1099KStatements::test_two_supported_statements_publish_the_v59_values | `test_two_supported_statements_publish_the_values_of_the_return_without_them`. |

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| test_form_1099_withholding.py `without` runs (unemployment, Social Security) | statement with no box 4 / box 6 answer | box 4 / box 6 answered 0 | The current line 25b requires a box 4 answer for every statement (statement withholding pairing); the figures asserted are unchanged. |
| test_form_1099_withholding.py, statement with no box 4 answer | counted as zero, line 25b published | line 25b blocks `DEPENDENCY_ABSENT` naming the statement's box 4 fact | Same pairing rule (Form 1099-G, 1099-INT, 1099-DIV, IRA Form 1099-R). Intended: the reference outputs record v125 behaviour, which v1 equals. |
| test_form_1099_withholding.py, recorded box 4 amount without the family closure | line 25b published the amount | line 25b blocks `SOURCE_SET_UNCLOSED` naming the box 4 family | The current line 25b reads each box 4 family's closure whether or not an amount is recorded. |
| test_form_1099_withholding.py walk from line 25b | box 1 finding not on the walk | assertion dropped | The pairing check makes line 25b read each statement's box 1 identity. |
| test_form_1099_k_income.py mixed statements | the unresolved statement had box 4 = 150 | the unresolved statement omits a circumstance answer | Box 4 no longer makes a statement unresolved (see the retired box 4 test). |
| test_form1099g_box1_schedule1_line7.py p4 / p15 | box 4 companion on the line 8 walk | assertion dropped | The current line 8 does not read the retired companion. |

## tests/test_w2g_gambling.py

Retired:

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| W2GWinningsAndWithholding::test_case_6_a_v64_return_without_gambling_is_unchanged_on_v65 | v64 / v65 equivalence. | `test_base_return_is_the_hand_baseline` (v1); the reference outputs. |
| W2GWinningsAndWithholding::test_a_log_carrying_a_w2g_is_refused_on_v64_not_computed_without_it | A refusal only v64 had. | Nothing needed. |
| W2GWinningsAndWithholding::test_a_w2g_box_4_alone_is_refused_on_v64_naming_the_companion | A refusal only v64 had. | `test_r1_a_box_4_amount_without_box_1_is_refused_at_recording` (v1). |
| W2GWinningsAndWithholding::test_case_5b_losses_with_a_recorded_w2g_are_refused_by_the_declaration | The Schedule A "no gambling losses declared" answer no longer gates the winnings: the current core records gambling losses in their own family. | Reference outputs `demo/coverage/w2g-6000`; `tests/test_gambling_losses.py`. |
| PackageDeltas::test_registry_v63_only_adds_to_registry_v62 | Registry history. | Nothing needed. |
| PackageDeltas::test_core_v65_replaces_exactly_the_six_successors_and_adds_the_ten_citizens | Package history. | Nothing needed. |
| PackageDeltas::test_the_release_names_the_registry_it_ships_with | Pins release v63. | Nothing needed. |
| PackageDeltas::test_companion_declarations_for_v65 | Per-version companion declarations of removed cores. | `test_r1_a_box_4_amount_without_box_1_is_refused_at_recording`. |
| EarlierPackagesRefuseAW2G::test_r3_every_earlier_core_package_and_a_log_with_no_adoption_refuse_a_recorded_w2g | Sweeps removed core packages. | Nothing needed. |
| ClosureRegression::test_core_v65_has_no_unexplained_path_to_a_bound_line | Compares v65 with v64 survey results. | Nothing needed (the survey's own tests). |
| ClosureRegression::test_core_v65_attachment_known_gaps_are_unchanged | Pins the v63 known-gap list. | Nothing needed. |

Retargeted: `_run` always runs on v1 (`core` accepted and ignored); `_w2g` now also
opens and closes the gambling losses family empty (`losses=True`), which the current
core asks once a W-2G is recorded. `run.blocked == []` became "only the two rows the
base return itself leaves blocked" (`BASE_BLOCKED`: the spouse identification rules of
the child and other-dependent credits on a single return; the reference base has the
same two). `ClosureRegression::test_the_two_w2g_collects_are_guarded_at_their_own_site`
runs on the current package. `test_r1_..._on_v65` renamed `test_r1_a_box_4_amount_without_box_1_is_refused_at_recording`;
`EarlierPackagesRefuseAW2G` (keeping only r4) renamed `W2GWitness`.

Expectations changed:

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| test_r2_known_gap_two_box_1_amounts_of_100_40_block_the_attachment → test_r2_two_box_1_amounts_of_100_40_keep_their_cents_and_tie_out | subtotal 201, attachment blocked ITEMIZATION_TIE_OUT_VIOLATION | subtotal 200.8, line 8b 201, attachment not blocked | The known gap is closed on the current core (subtotals keep cents). |
| 1099-K path, unresolved statement | box 4 = 150 | a circumstance answer omitted; box 4 recorded in the box 4 family | Box 4 no longer makes a statement unresolved. |
| Hand values (cases 1 to 4) | — | unchanged | — |

Retired after review:

| Test | Why | Now covered by |
| --- | --- | --- |
| WithholdingLines::test_1099k_box4_recorded_and_summed_nowhere_is_a_parked_stop_condition | Claimed Form 1099-K box 4 is summed nowhere; on v1 line 25b requires the 1099-K box 4 subtotal. It checked a fact name the current rule never used, so it passed vacuously. | tests/test_f1099k_box4_withholding_live.py; reference output demo/coverage/f1099k-box4-50 |
| WithholdingLines::test_line25c_is_always_zero | Claimed line 25c has no route; on v1 it sums W-2G box 4. It passed only because the upgrade helper closed the W-2G family empty. | tests/test_w2g_gambling.py cases 1-2; reference outputs demo/coverage/w2g-6000 and wages-50000 |
