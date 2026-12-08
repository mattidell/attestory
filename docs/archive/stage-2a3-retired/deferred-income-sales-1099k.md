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
- The gambling tests rename the cases for no losses, smaller losses, other line 16 amounts, adoption requirements, and the guarded collection to describe their current assertions. `test_the_companion_declaration_for_v67_matches_v66` becomes `test_current_companion_declaration_admits_gambling_loss`. A losses-only itemizer now publishes Schedule A, and the current single filer can have two unrelated spouse-credit rows blocked. The unanswered-losses case retains an open family.

| Retired test in `test_gambling_losses.py` | Reason and coverage |
| --- | --- |
| `GamblingLossesCases::test_a_filer_who_says_they_have_losses_is_no_longer_refused` | Compared the former refusal with the supported route. The live loss cases assert the supported losses and deductions directly. |
| `V66ReturnsWithoutGamblingAreUnchanged::test_the_base_return` | Replayed a removed package on the base return. Current whole-dollar controls still check the baseline. |
| `V66ReturnsWithoutGamblingAreUnchanged::test_a_w2g_return_once_it_confirms_no_losses` | Compared the removed W-2G control. `test_w2g_with_no_losses_uses_the_standard_deduction` keeps the current case. |
| `V66ReturnsWithoutGamblingAreUnchanged::test_the_schedule_a_attachment_payload_of_a_return_without_gambling_is_unchanged` | Compared historical attachment payloads. Current itemization cases check the attachment directly. |
| `V66ReturnsWithoutGamblingAreUnchanged::test_a_schedule_a_itemizer_with_no_w2g` | Compared the removed package on an itemizer. The live deduction and loss-cap cases retain the current controls. |
| `Packages::test_the_change_set_is_the_whole_package_delta` | Compared removed package member lists. |
| `Packages::test_the_registry_only_adds` | Compared removed registry snapshots. |
| `Packages::test_published_files_are_untouched` | Compared removed publication bytes. |
| `Packages::test_the_release_change_set_is_the_committed_one` | Compared the publication delta of a removed release. |

## Statement withholding and line 12d

- In `test_statement_withholding_answer.py`, the former adoption test becomes `AnswerAndReclosure::test_the_amount_answer_requires_fresh_closure`. The renamed family, zero, two Form 1099-G, empty family, and surplus tests assert current withholding and downstream balances. The explanation test checks the current Form 1099-G question.
- `test_statement_withholding_pairing.py` retires the three parameterized `test_v76_row_matches_the_recorded_probe` historical controls. `test_current_statement_pairing` executes all 44 current scenarios. Three supported income sources use an explicitly absent or supplied same-statement box 4 answer. The no-form and joint cases now assert their current publication values directly. The shared-box and closed-empty cases run once on the adopted core.
- `test_line12d_boxes_v90.py` retires `test_v83_recorded_lists_keep_their_numbers`, the comparison against 298 historical recorded results. The renamed authority matrix uses its 34 line 12d and deduction expectations. It explicitly records HOH and QSS eligibility when testing those statuses. The rendered line 6c check expects the published unchecked status.

| Retired test in `test_statement_withholding_answer.py` | Reason and coverage |
| --- | --- |
| `StatementWithoutItsAnswerBlocks::test_no_form_1099_is_unchanged` | Compared removed packages. The current closed-empty case publishes zero withholding. |
| `SuccessorShape::test_registry_only_adds_and_release_matches` | Compared removed registries and releases. |
| `SuccessorShape::test_v71_replaces_only_line_25b` | Compared removed package member lists. |
| `SuccessorShape::test_rule_keeps_v3_guards_and_adds_one_count_check_per_family` | Compared removed rule bodies. Current same-statement pairing, closed-empty, and unmatched tests exercise the active guard. |
| `SuccessorShape::test_v71_companion_declaration_is_v70s` | Compared companion locks for two removed core versions. |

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

## Itemization cents and Form 1099-K withholding

| Test | Change | Reason and coverage |
| --- | --- | --- |
| `test_itemization_cents.py::PackageDeltas::test_registry_v64_only_adds_to_registry_v63` | Retired | Compared removed registry snapshots. |
| `test_itemization_cents.py::PackageDeltas::test_core_v66_replaces_and_adds_exactly_the_tracks_citizens` | Retired | Compared removed package members. Current cent-bearing subtotals and their readers are checked directly. |
| `test_itemization_cents.py::PackageDeltas::test_the_release_names_the_registry_it_ships_with` | Retired | Tested the removed release's registry checksum. The current package and release are checked in the nominee graph cluster. |
| `test_itemization_cents.py::PackageDeltas::test_core_v66_shares_v65s_companion_declaration` | Retired | Compared companion declarations for two removed core versions. |
| `test_f1099k_box4_withholding_live.py::test_pinned_v119_original_gaps` | Retired | Described the historical omission of Form 1099-K withholding. Current absent, zero, unmatched, and closed cases run live. |

- The renamed cents cases drop the old-core comparisons and preserve the current line and schedule tie-outs. Form 1099-G records same-statement zero withholding. The W-2G control confirms no losses. The covered short-term transaction used to make Schedule D applicable records the proceeds and basis on one sale, with the box 4 and box 7 absence answers. Whole-dollar and cent-bearing controls verify the rounded outputs and the downstream refund uses current payments and total tax.
- `test_current_box4_answers_preserve_history_and_enforce_lifecycle` replaces the old upgrade and downgrade comparison. It verifies the prior saved presentation stays byte-identical, a legacy amount is superseded by the current answer, and late or removed forms require reclosure. The empty save is refused because it has no acts. `test_zero_box4_preserves_other_form_withholding` compares a closed empty family with a closed explicit zero. The earlier withholding questions are preserved by comparing the current return before and after box 4 reclosure.
- `test_rendered_box4_trace_names_each_colliding_statement_and_its_amount[harness]` is a strict expected failure on the current core. The example citation-walk page treats presentation-model.v1 as a flat model and returns before reading its explanation graph. The current saved model has a graph and a line 25b root. The product page passes the same named-finding, value, and label assertions.

## Noncovered sales and sales without Form 1099-B

| Test | Change | Reason and coverage |
| --- | --- | --- |
| `test_noncovered_sales_v79.py::test_v78_pinned_returns_keep_their_dollars` | Retired, ten parameterized cases | Loaded the removed predecessor on nine neighboring returns and a covered-route refusal. The live current counterparts verify the nine returns' line 15 and line 16 amounts and the covered-route refusal. |
| `test_no1099b_sales_v80.py::test_v80_matches_track0[d3_b_orphan_basis]` | Retired | Checked the companion requirement for a removed standalone basis fact. Incomplete current sale objects still fail the value schema. |
| `test_no1099b_sales_v80.py::test_v80_matches_track0[w_b_scalar_only_on_gain]` | Retired | Checked a disagreement with a removed independent adjustment fact. Current code W and adjustment limits are covered by the live sale explanation tests. |
| `test_no1099b_sales_v80.py::test_v80_matches_track0[w_c_scalar_only_on_gain]` | Retired | Checked the removed Form 8949 adjustment scalar in isolation. The current box C gain with code W still blocks. |
| `test_no1099b_sales_v80.py::test_v80_matches_track0[w_c_amounts_disagree]` | Retired | The current sale records amounts once, so the former object/scalar disagreement cannot occur. |
| `test_no1099b_sales_v80.py::test_v79_returns_on_v80_under_the_new_no[t0_b_w_scalar_only_on_gain]` | Retired | Checked the removed adjustment scalar in an earlier-core control. The current sale object checks remain. |

- `test_current_noncovered_sale_cases` runs the 31 current cases. An unconfirmed or contradicted sales list now blocks Schedule D line 7 when the affected amount cannot be determined. With both boundary answers negative and no supportable admission, downstream Schedule D and Form 1040 outcomes block. The code W case expects the current sale-level repair text.
- `test_current_box_c_and_f_cases` combines the former new and carried sale matrices. An absent retired proceeds or basis companion leaves complete sale objects sufficient. The two 6,000 loss cases publish a 3,000 deduction and Form 1040 lines 15 and 16 of 31,250 and 3,515. The long-term gain cases publish 4,000 on line 7a and 38,250 and 3,875 on lines 15 and 16. The two-sales object controls publish a 1,000 net loss and 33,250 and 3,755 on lines 15 and 16. The box C wash-adjustment object with no retired scalar publishes a 2,000 loss and 32,250 and 3,635 on lines 15 and 16. The original incomplete-object refusals remain.
- The boundary with no admissible sale path still blocks and leaves the in-class question absent. The same-sale collision on boxes C and F checks both current identity rules. The renamed late-sale and missing-list tests verify that the current page asks for fresh authority. The Path B cases retain their term-line results and block downstream while asking the current adjustment question.

The noncovered-sales module explicitly uses the live marker because its evidence harness calls the real coordinator through an imported module.
