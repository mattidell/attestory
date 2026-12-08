# Stage 2A-3 deferred income, sales, and Form 1099-K

Base commit `354b58826`.

## SSA-1099, line 7b, K-1 interest, and market discount

| Test | Change | Reason and coverage |
| --- | --- | --- |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::DeterministicSuccessors::test_committed_successor_content_matches_generator` | Retired | The generator reproduced removed publication files. The current production resolver validates the surviving package and field. |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::DeterministicSuccessors::test_successors_are_strictly_additive` | Retired | Compared removed package, registry, and field versions. Current field-to-rule binding is tested against the resolved graph. |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::ResolvedGraphAndDispositions::test_v7_live_control_remains_without_line7b_field_member` | Retired | Verified that a removed package lacked the field. The current-package test verifies exactly one binding. |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::ResolvedGraphAndDispositions::test_v8_resolves_exactly_one_line7b_field_successor` | Renamed to `test_core_resolves_exactly_one_line7b_field` | Checks the registered field and its producer. |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::ResolvedGraphAndDispositions::test_v8_live_run_exposes_all_existing_line7b_dispositions` | Renamed to `test_live_run_exposes_line7b_dispositions` | Runs the published, blocked, and inapplicable cases on the current package. The missing component cannot be supplied by completion. |
| `tests/test_k1_interest_breadth_integration.py::PresentationContainment::test_k1_p1_p2_committed_golden_is_live_deterministic` | Renamed to `test_current_projection_is_deterministic` | Compares two current live presentations from the same inputs instead of comparing current output with a historical golden. |
| `tests/test_market_discount_interest_integration.py::PresentationContainment::test_md_p10_committed_golden_is_live_deterministic` | Renamed to `test_current_projection_is_deterministic` | Compares two current live presentations from the same inputs instead of comparing current output with a historical golden. |

The K-1 threshold case checks that Schedule B is absent. The citation model
can now carry groups for other schedules. The itemization cases locate
Schedule B and Part I by identity. Both interest builders preserve open
source families and withhold omitted foreign-account and trust answers.

## Sale explanations, code B wording, and collisions

| Test | Change | Reason and coverage |
| --- | --- | --- |
| `tests/test_sale_collision_explanation_live.py::test_v105_backward_compatibility_keeps_empty_collision_reasons` | Retired | Covered the missing explanation on a removed package. All 18 collision pairs and the mixed cases now check the explanation on the adopted core. |
| `tests/test_sale_collision_explanation_live.py::test_v106_all_18_declared_pairs_and_controls_via_live_coordinate_run` | Renamed to `test_declared_sale_collisions_and_controls_run_live` | Preserves exact refusals and line 7a reasons and checks the affected line instead of counting unrelated later form fields. |
| `tests/test_sale_collision_explanation_live.py::test_v106_collision_models_render_cleanly_in_citation_walk_html` | Renamed to `test_collision_models_render_cleanly_in_citation_walk_html` | Checks the current question and explanation in Chromium. |
| `tests/test_sale_explanation_wording_v107_live.py::test_core_v107_passes_full_validate_package` | Renamed to `test_current_core_validates` | Validates the registered current package. |
| `tests/test_sale_explanation_wording_v107_live.py::test_v107_all_38_cases_keep_every_result_and_link_and_read_the_new_words` | Renamed to `test_current_sale_cases_show_the_declared_reasons_and_questions` | Runs all 38 cases, checking the current losses, reasons, and exact question targets. |
| `tests/test_sale_explanation_wording_v107_live.py::test_live_v107_wash_sale_block_renders_the_new_words_and_its_question` | Renamed to `test_live_wash_sale_block_renders_the_new_words_and_its_question` | Uses the currently declared per-sale amount question. |
| `tests/test_code_b_basis_sentence_v108_live.py::test_core_v108_passes_full_validate_package` | Renamed to `test_current_core_validates` | Validates the registered current package. |
| `tests/test_code_b_basis_sentence_v108_live.py::test_v108_code_b_cases_keep_every_result_and_link_and_show_the_correct_basis_sentence` | Renamed to `test_code_b_wash_sale_blocks_explain_corrected_basis` | Checks the four corrected-basis reasons and question targets. The 38-case suite retains the valid and other blocked code B cases. |
| `tests/test_code_b_basis_sentence_v108_live.py::test_live_v108_code_b_wash_sale_block_renders_the_correct_basis_sentence` | Renamed to `test_live_code_b_wash_sale_block_renders_the_correct_basis_sentence` | Keeps browser verification of the corrected-basis reason. |

The current recording route stores amounts on the sale. Repair questions
now target that sale, including the missing box 1g amount and the conflicting
box 1g flag. The collision fixture records sale objects and lets the
current rules derive the proceeds and basis. The mixed collision and missing
age scenario leaves the age answer out of completion.

## Statement selection, unsupported neighbors, succession, and gambling

- `test_t8_statement_selection_live.py` completes the current return after recording the report and sale through each API. The selected statement assertions still compare both entry paths.
- `test_t9_unsupported_neighbor_live.py` uses a synthetic bond-premium source amount. The current core no longer registers the historical box 11 source type. The test still verifies that the amount is admitted, explicitly reported as untranslated, and leaves supported totals unchanged. It checks that removing the bundle adoption rejects the amount.
- `test_fact_type_succession_schedule1_track1.py` renames `test_empty_route_contract_is_byte_identical_except_the_retarget` to `test_worksheet_uses_current_dependencies_only_on_the_nonempty_route` and `test_published_v31_package_validates` to `test_current_package_validates`. It checks all 13 predecessor migrations using synthetic legacy declarations with the current migration and retains the no-RRB control. The stale reference rejection sets a matching categorical literal so the validator checks that dependency.
- `test_gambling_losses.py` retires `test_a_filer_who_says_they_have_losses_is_no_longer_refused`, the four `V66ReturnsWithoutGamblingAreUnchanged` comparisons, and the four historical publication checks in `Packages` covering the change set, old registry delta, preservation of removed files, and the committed historical release. Current standard deduction, itemization, closure, and admission cases remain.
- The gambling tests rename the cases for no losses, smaller losses, other line 16 amounts, adoption requirements, and the guarded collection to describe their current assertions. `test_the_companion_declaration_for_v67_matches_v66` becomes `test_current_companion_declaration_admits_gambling_loss`. A losses-only itemizer now publishes Schedule A, and the current single filer can have two unrelated spouse-credit rows blocked. The unanswered-losses case retains an open family.

## Statement withholding and line 12d

- `test_statement_withholding_answer.py` retires the four historical `SuccessorShape` checks and `test_no_form_1099_is_unchanged`. The former adoption test becomes `AnswerAndReclosure::test_the_amount_answer_requires_fresh_closure`. The renamed family, zero, two Form 1099-G, empty family, and surplus tests assert current withholding and downstream balances. The explanation test checks the current Form 1099-G question.
- `test_statement_withholding_pairing.py` retires the three parameterized `test_v76_row_matches_the_recorded_probe` historical controls. `test_current_statement_pairing` executes all 44 current scenarios. Three supported income sources use an explicitly absent or supplied same-statement box 4 answer. The no-form and joint cases now assert their current publication values directly. The shared-box and closed-empty cases run once on the adopted core.
- `test_line12d_boxes_v90.py` retires `test_v83_recorded_lists_keep_their_numbers`, the comparison against 298 historical recorded results. The renamed authority matrix uses its 34 line 12d and deduction expectations. It explicitly records HOH and QSS eligibility when testing those statuses. The rendered line 6c check expects the published unchecked status.

## Form 1099-K computation, recording, and saved review

- `test_f1099k_computation_rules.py` renames the absent box 4 case to `test_absent_box4_keeps_sale_review_and_blocks_withholding`. Sale computation reports no assumed amount and line 25b blocks. Two fully answered statements now have distinct supported-loss explanations and their own box 1a amounts.
- `test_f1099k_statement_review.py` renames the second-statement case to `test_case8_second_statement_preserves_first_review`. An unanswered second statement blocks aggregation while the first statement remains reviewable. The zero case checks the current closed-empty wording. The absent box 4 view removes the current amount transition. The shipping regression drops the removed release's gain comparison and retains the current recorded amounts and loss calculation.
- The statement review and demonstration scenarios that explicitly record a no-form answer begin with an open source family. `test_f1099k_saved_presentation_increment_d.py` adopts the current core and retains the matching-revision rule for a synthetic saved presentation with an unkeyed explanation.

## Nominee interest

- `test_nominee_consequences_live.py` renames the package reachability check and retargets the legacy/current coexistence case. Both local reductions retain their own provenance while line 2b blocks on the conflicting routes.
- The two integration modules adopt the current registered graph and keep testing aggregate ownership, attachment linkage, stale findings, and punctuation in identities. `test_current_core_package_registry_release_and_graph_are_coherent` and the renamed current-package negative checks use the registered current worksheet and Schedule B members. The field-binding case is now `test_i12_line2b_field_binds_the_current_amount`, and verifies the rounded line 2b publication alongside the precise taxable-interest total. The missing Part III case withholds both answers.

## Social Security worksheet, exempt-interest dividends, and interest cents

| Test | Change | Reason and coverage |
| --- | --- | --- |
| `test_ssa_no_activity_line6b_track1.py::TestDependencyCostWitness::test_worksheet_v1_already_required_line2a_total` | Retired | Loaded a removed worksheet citizen. The current dependency and omission checks still require line 2a. |
| `test_form1099div_box12_line2a.py::CitizenContractCases::test_historical_residual_v2_still_has_12` | Retired | Verified a removed residual. The package validation test injects property 12 on the current residual and still rejects the mixed graph. |
| `test_form1099div_box12_line2a.py::CitizenContractCases::test_historical_package_and_universe_bytes_unchanged` | Retired | Loaded removed publication files. The current universe and registered package are checked directly. |
| `test_form1099div_box12_line2a.py::CompatibilityCases::test_n11_v15_historical_package_still_validates` | Retired | Exercised a removed core. Current registry and graph validation remain. |
| `test_interest_cents.py::SuccessorGraphTable::test_v67_still_governed_by_the_v38_entry` | Retired | Checked the authority map of a removed core. The current validation and stale-member refusals are retained. |
| `test_interest_cents.py::SuccessorGraphTable::test_v67_with_the_v6_field_is_still_refused` | Retired | Checked the older half of the removed graph matrix. The current core tests still reject stale field and attachment pins. |
| `test_interest_cents.py::Packages::test_the_change_set_is_the_whole_package_delta` | Retired | Compared old package member lists. |
| `test_interest_cents.py::Packages::test_the_registry_only_adds` | Retired | Compared removed registry snapshots. |
| `test_interest_cents.py::Packages::test_release_v66_pins_registry_v66_and_the_companion_declaration_is_v67s` | Retired | Compared the old release and companion declarations. The current nominee integration covers registry, release and package checksum agreement. |

- The renamed SSA nonempty worksheet test checks the numeric outcomes of each current case. The interest case is 23,400 because the current worksheet uses rounded line 2b. The provenance test checks the resulting effective bindings and Schedule 1 successors. The two renamed unclosed-family tests check both the upstream line 6a and family as missing. Reclosing a late member activates the worksheet dependencies, one of which the current broader answer can prove.
- The renamed dividend residual and universe checks reflect that box 7 is now composable and only boxes 3 and 5 remain in the residual. The current package validation replaces the v17 check. When the filer reports Form 1099-INT tax-exempt interest, line 2a now reads the known closed box 8 family and publishes the 80 from the dividend statement. The other negative cases still block and the absent companion still refuses the run.
- `test_interest_cents.py` renames the registered graph and stale-pin checks. `WholeDollarInterest::test_line2b_keeps_whole_dollar_interest` preserves all four whole-dollar controls with explicit arithmetic. The cents and threshold cases preserve the precise subtotals and single rounded line. `test_interest_collects_have_closure_authority` checks the current interest collections with the closure survey.
