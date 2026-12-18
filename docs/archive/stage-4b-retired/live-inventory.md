# Stage 4b live tests after #390

On `main`, run 50253236562 measured **13,689.8 worker-s** for 3,195 live tests
in 245 modules, or 99.1% of 13,809.2 worker-s across 5,310 tests.

Use pytest collection at the source commit in `tools/ci-node-durations.json`.
Select items with `item.get_closest_marker("live")` after the collection hook
in `tests/conftest.py` runs. Join each selected node ID to its JUnit time
(setup, call and teardown) and group by the path before `::`. This includes
explicitly marked slow slices and subprocess tests. Unmarked tests in the
same module contribute nothing to these totals.

Each module appears once, under its main subject. Cross-topic tests count
only there. Times measure the work that ran, including shared setup, and
do not estimate the savings from moving a test. Round after summing.

| Topic | Live tests | Worker-s |
| --- | ---: | ---: |
| Incremental lattice | 35 | 3,323.8 |
| Form 1099-B, sales and capital losses | 470 | 1,732.2 |
| Earned income credit and head of household | 319 | 1,235.8 |
| Mortgage and Form 1098 | 184 | 884.2 |
| Student loans and corrections | 300 | 875.0 |
| Questions, answers and closure | 229 | 758.4 |
| Form 1099 withholding and statement handling | 151 | 734.0 |
| Form 1099-K | 125 | 598.0 |
| Browser, page and session mechanics | 206 | 542.7 |
| Child tax credit, other dependents and Schedule 8812 | 105 | 540.0 |
| Explanations, citations and blocked results | 76 | 352.1 |
| Age, blindness and deductions | 58 | 323.3 |
| Social Security | 97 | 311.8 |
| Interest, Form 1099-INT and Schedule B | 147 | 290.2 |
| Wages, Forms 1099-G and 1099-R, gambling | 106 | 234.6 |
| Dividends and Form 1099-DIV | 94 | 205.7 |
| Tax, refund and amount owed | 54 | 161.5 |
| Dependent tie-breaker | 29 | 144.4 |
| Return integration, workspace and projection | 95 | 104.1 |
| Rules, dependencies and attachments | 99 | 95.9 |
| Reference outputs and replay | 5 | 73.3 |
| CI, repository and evidence tools | 58 | 64.5 |
| Packages, validation and migration | 128 | 48.4 |
| Schedule K-1 | 14 | 34.8 |
| Capital gain distributions | 11 | 21.2 |
| **Total** | **3,195** | **13,689.8** |

## Module lists

Paths are relative to `tests/`. Each entry gives the module and its live worker-seconds.

### Incremental lattice

- `test_incremental_lattice.py` (3323.807)

### Form 1099-B, sales and capital losses

- `test_no1099b_sales_v80.py` (431.675)
- `test_schedule_d_form8949_covered_wash_sale_t1.py` (289.865)
- `test_cf_loss_limit.py` (210.990)
- `test_sale_explanation_wording_v107_live.py` (126.770)
- `test_multiple_statement_sale_acceptance.py` (110.404)
- `test_noncovered_sales_v79.py` (98.999)
- `test_gain_break_even_v96.py` (89.365)
- `test_sale_collision_explanation_live.py` (68.975)
- `test_f1099b_bartering_v97.py` (43.610)
- `test_f8949_row_codes_live.py` (41.700)
- `test_schedule_d_inbound_loss_carryovers_t1.py` (40.712)
- `test_sale_page_observation.py` (35.041)
- `test_box7_reason_polish_live.py` (33.853)
- `test_schedule_d_current_year_losses_t1.py` (25.186)
- `test_schedule_d_current_year_losses_t2_presentation.py` (21.119)
- `test_schedule_d_inbound_loss_carryovers_t2_presentation.py` (20.191)
- `test_box7_loss_reason_wording_live.py` (14.835)
- `test_code_b_basis_sentence_v108_live.py` (9.749)
- `test_sale_amounts_once_admission.py` (6.271)
- `test_sale_only_v1_controls.py` (6.016)
- `test_multiple_statement_sale_input_transport_increment_b.py` (2.400)
- `test_retired_sale_companion_live.py` (1.798)
- `test_later_year_basis_reuse_track0.py` (1.553)
- `test_sale_page_observation_diagnostics.py` (1.137)
- `test_sale_family_audit_v82.py` (0.014)
- `test_code_b_sales_v81.py` (0.004)
- `test_f1099b_backup_withholding_v83.py` (0.001)
- `test_f1099b_box4_only_v85.py` (0.001)
- `test_f1099b_selection_keyed_collect_v86.py` (0.001)

### Earned income credit and head of household

- `test_eic_no_ssn_child.py` (339.499)
- `test_hoh_eic_v99.py` (190.491)
- `test_eic_separated_married.py` (133.492)
- `test_eic_child_answers_v101.py` (124.551)
- `test_earned_income_credit_track1.py` (111.783)
- `test_eic_qualifying_children_track1.py` (110.732)
- `test_eic_answer_questions_v100.py` (74.850)
- `test_hoh_qualifying_person_v98.py` (66.484)
- `test_eic_claimable_derived_v113_live.py` (34.420)
- `test_hoh_no_worksheet_ceilings_v104.py` (34.106)
- `test_eic_qualifying_children_presentation.py` (8.968)
- `test_earned_income_credit_presentation.py` (6.256)
- `test_eic_table_child_columns.py` (0.136)

### Mortgage and Form 1098

- `test_mortgage_borrowing_calculation.py` (576.629)
- `test_f1098_production_review_repair.py` (100.160)
- `test_f1098_statement_review.py` (90.644)
- `test_f1098_circumstances_calculation.py` (47.143)
- `test_f1098_mortgage_interest_line12e_track2.py` (25.473)
- `test_f1098_circumstances_explanation.py` (21.933)
- `test_f1098_circumstances_vocabulary.py` (6.640)
- `test_f1098_v43_debt_limit_fix.py` (5.710)
- `test_mortgage_borrowing_recording.py` (4.107)
- `test_f1098_mortgage_interest_lifecycle.py` (2.451)
- `test_mortgage_projection_reuse.py` (1.396)
- `test_mortgage_borrowing_review.py` (1.121)
- `test_f1098_statement_recording.py` (0.782)

### Student loans and corrections

- `test_correction_current_core.py` (141.620)
- `test_sli_correction_runtime.py` (69.608)
- `test_sli_correction_reopen.py` (54.814)
- `test_sli_correction_session.py` (45.186)
- `test_sli_track13_explicit_relationship_recording.py` (44.990)
- `test_sli_correction_resumption.py` (38.865)
- `test_sli_track10_saved_account_evidence.py` (38.202)
- `test_sli_track10_saved_account_witness.py` (34.951)
- `test_sli_track1_combined_standing.py` (29.458)
- `test_sli_correction_view.py` (29.023)
- `test_sli_worksheet_live_witnesses.py` (27.753)
- `test_sli_correction_transport.py` (26.136)
- `test_sli_track11_collection_declarations.py` (25.792)
- `test_sli_track5_worksheet_integration.py` (21.844)
- `test_sli_track11_declaration_witness.py` (21.354)
- `test_sli_track12_account_reference_boundary.py` (20.729)
- `test_sli_line21_explanation_data.py` (17.489)
- `test_sli_track2_save_witness.py` (16.602)
- `test_f1098e_student_loan_interest_agi_track6.py` (16.297)
- `test_sli_bounded_method_transfer_p1.py` (14.298)
- `test_sli_replay_witness.py` (13.828)
- `test_sli_track7_interruption_safety.py` (13.794)
- `test_sli_track7_answers_witness.py` (13.642)
- `test_sli_enrollment_follows_schooling.py` (13.629)
- `test_sli_deduction_end_to_end.py` (11.323)
- `test_sli_track3_recorder_facts.py` (11.216)
- `test_sli_replay_requires_applicability.py` (8.798)
- `test_correction_page_mechanics.py` (8.332)
- `test_sli_deduction_story.py` (8.188)
- `test_sli_track4_support_chain.py` (7.900)
- `test_sli_track2_repair.py` (6.805)
- `test_sli_track2_explanation.py` (5.450)
- `test_sli_track4_validation_repair.py` (5.140)
- `test_sli_track8_relationship_evidence.py` (4.807)
- `test_sli_track9_recording_state.py` (3.140)
- `test_sli_track17_relationship_applicability.py` (1.621)
- `test_sli_track1e2_replay_marker.py` (1.477)
- `test_sli_track15_versioned_source_consumer.py` (0.509)
- `test_sli_circumstance_association_a4_pass2.py` (0.308)
- `test_f1098e_student_loan_interest_track2.py` (0.084)

### Questions, answers and closure

- `test_scope_answer_questions.py` (130.082)
- `test_answers_record_proves_live.py` (113.357)
- `test_line10_both_questions_live.py` (98.047)
- `test_collect_closure.py` (80.746)
- `test_broad_answers_prove_v115_live.py` (57.027)
- `test_derived_answers.py` (52.074)
- `test_input_questions.py` (49.023)
- `test_same_label_members_live.py` (48.812)
- `test_closure_live_confirmation.py` (41.314)
- `test_capture_once_inventory_v114_live.py` (22.149)
- `test_answer_explanations_live.py` (17.787)
- `test_question_wording_v87.py` (17.222)
- `test_closure_question_coverage.py` (12.820)
- `test_closure_questions.py` (12.409)
- `test_presentation_question_groups_v3.py` (5.570)

### Form 1099 withholding and statement handling

- `test_statement_withholding_answer.py` (147.451)
- `test_statement_withholding_pairing.py` (146.481)
- `test_withholding_closure.py` (116.715)
- `test_statement_question_labels_live.py` (103.349)
- `test_multiple_statement_candidate_repairs.py` (94.800)
- `test_form_1099_withholding.py` (57.167)
- `test_form_1099_withholding_presentation.py` (22.785)
- `test_box4_no_prompt_live.py` (22.445)
- `test_legacy_pairing_coexistence_migration.py` (18.877)
- `test_t8_statement_selection_live.py` (3.951)

### Form 1099-K

- `test_f1099k_box4_withholding_live.py` (145.005)
- `test_f1099k_statement_review.py` (144.580)
- `test_f1099k_box4_orphan_live.py` (99.146)
- `test_f1099k_personal_item_sale_track1.py` (65.493)
- `test_f1099k_computation_rules.py` (56.199)
- `test_f1099k_saved_presentation_increment_d.py` (33.708)
- `test_form_1099_k_income.py` (31.531)
- `test_f1099k_personal_item_sale_demonstration.py` (19.271)
- `test_f1099k_content_successors_increment_a.py` (2.482)
- `test_f1099k_statement_recording.py` (0.585)

### Browser, page and session mechanics

- `test_entry_loop_t1.py` (345.351)
- `test_presentation_live_session.py` (46.778)
- `test_citation_walk_page_mechanics.py` (35.356)
- `test_presentation_chrome_lifecycle.py` (34.651)
- `test_presentation_runner_cleanup.py` (22.174)
- `test_chrome_test_resources.py` (16.263)
- `test_explanation_saved_browser.py` (15.694)
- `test_page_alerts_v92.py` (14.259)
- `test_presentation_l2_integration.py` (11.201)
- `test_page_plain_words_render.py` (0.916)
- `test_presentation_live_viewing_vehicle.py` (0.020)
- `test_surface_t1_build_and_open.py` (0.000)

### Child tax credit, other dependents and Schedule 8812

- `test_other_dependents_credit_track1.py` (274.334)
- `test_sch8812_line2b_v116_live.py` (123.207)
- `test_child_tax_credit_track1.py` (100.567)
- `test_child_tax_credit_track1b.py` (20.034)
- `test_child_tax_credit_presentation.py` (11.674)
- `test_other_dependents_credit_presentation.py` (10.177)

### Explanations, citations and blocked results

- `test_family_block_explanations_live.py` (100.066)
- `test_citation_labels_plain_live.py` (57.642)
- `test_blocked_text_with_questions_t1.py` (53.005)
- `test_track6b_saved_model_fidelity.py` (42.735)
- `test_line_explanations.py` (32.331)
- `test_block_code_kept_track1_live.py` (19.106)
- `test_blocked_cause_named_live.py` (10.840)
- `test_credit_line_explanations.py` (9.127)
- `test_citation_labels.py` (8.243)
- `test_blocked_cause_decided_live.py` (7.106)
- `test_plain_line_texts_v96.py` (6.284)
- `test_blocked_plain_sentences_live.py` (2.010)
- `test_plain_line_texts_v96_validator.py` (1.732)
- `derivation/test_blocked_code_coverage.py` (1.368)
- `derivation/test_explanation_cli.py` (0.489)

### Age, blindness and deductions

- `test_age_blindness_asked.py` (158.595)
- `test_itemization_cents.py` (72.507)
- `test_senior_and_dependent_deductions_track2.py` (31.340)
- `test_senior_and_dependent_deductions_track1.py` (28.286)
- `test_line12d_boxes_v90.py` (23.874)
- `test_senior_and_dependent_deductions_presentation.py` (8.704)

### Social Security

- `test_ssa1099_benefits_line6_track2.py` (163.372)
- `test_ssa_no_activity_line6b_track1.py` (88.026)
- `test_line6b_reason_v93.py` (58.918)
- `tax/test_ssa1099_track1.py` (1.434)

### Interest, Form 1099-INT and Schedule B

- `test_form1099int_box8_line2a.py` (58.459)
- `test_nominee_consequences_live.py` (49.286)
- `test_interest_cents.py` (45.245)
- `test_market_discount_interest_integration.py` (36.868)
- `test_schedule_b_interest_adjustments.py` (30.959)
- `test_nominee_interest_return_integration_track1.py` (29.905)
- `test_nominee_interest_return_integration_track2.py` (13.080)
- `tax/test_track2_line2b.py` (8.213)
- `test_t9_unsupported_neighbor_live.py` (7.959)
- `test_market_discount_interest_contracts.py` (4.626)
- `test_market_discount_interest_schedule_b.py` (3.799)
- `source_completeness/test_track4_interest_content.py` (1.831)

### Wages, Forms 1099-G and 1099-R, gambling

- `test_gambling_losses.py` (70.428)
- `test_w2g_gambling.py` (65.349)
- `test_form1099g_box1_schedule1_line7.py` (56.718)
- `test_form1099r_ira_line4b_track2.py` (28.929)
- `test_frrs_t4_w2_live_integration.py` (11.751)
- `tax/test_track3_line1a_rule.py` (1.396)

### Dividends and Form 1099-DIV

- `test_form1099div_box7_direct_ftc.py` (96.690)
- `test_form1099div_box12_line2a.py` (41.603)
- `test_dsbs_t2_schedule_b.py` (23.520)
- `test_dsbs_t3_line16_coordinator.py` (19.494)
- `test_dsbs_t2_coordinator.py` (13.194)
- `test_dsbs_t4_dividend_live_integration.py` (11.239)

### Tax, refund and amount owed

- `test_tax_on_taxable_income_track1.py` (49.055)
- `test_refund_or_amount_owed_track2.py` (41.890)
- `test_refund_or_amount_owed_track1.py` (25.949)
- `test_line16_names_v95.py` (21.341)
- `test_tax_on_taxable_income_track2.py` (13.336)
- `test_refund_or_amount_owed_presentation.py` (9.958)

### Dependent tie-breaker

- `test_dtb_tie_breaker_cases.py` (72.105)
- `test_dtb_presentation.py` (63.801)
- `test_dtb_v57_succession.py` (8.542)

### Return integration, workspace and projection

- `test_live_authorization_wiring.py` (41.145)
- `test_current_core_returns.py` (27.789)
- `tax/test_track6_integration.py` (17.343)
- `tax/test_track3_core_conditions.py` (14.895)
- `test_aggregate_supportability_live.py` (1.568)
- `test_inspect_workspace_runner.py` (0.584)
- `test_projection_reuse_track2.py` (0.498)
- `test_identity_association.py` (0.236)

### Rules, dependencies and attachments

- `test_attachment_limited_part.py` (45.045)
- `test_attachment_closure.py` (37.466)
- `test_per_subject_binding.py` (5.063)
- `test_attachment_rule_v2.py` (3.685)
- `test_required_versus_read_path.py` (3.332)
- `derivation/test_conditional_multi_dependency.py` (0.434)
- `derivation/test_presence_selection_subject_reads.py` (0.406)
- `test_per_subject_conditional_dependencies.py` (0.258)
- `derivation/test_date_compare.py` (0.165)

### Reference outputs and replay

- `test_recorded_replay_full_surface.py` (42.615)
- `test_reference_outputs.py` (30.670)

### CI, repository and evidence tools

- `test_evidence_loader.py` (53.700)
- `test_ci_historical_ref.py` (9.145)
- `test_envelope_hooks.py` (0.915)
- `test_push_envelope_posture.py` (0.532)
- `test_ci_gate.py` (0.172)

### Packages, validation and migration

- `test_scoped_supersession_new_write_step.py` (11.921)
- `test_fact_type_succession_schedule1_track1.py` (11.140)
- `test_frrs_t3_resolver_bootstrap.py` (7.323)
- `test_package_successor_cli.py` (5.846)
- `test_declarative_validation_2025_migration.py` (4.934)
- `test_track1_validation_index.py` (3.694)
- `test_package_membership_wiring.py` (2.321)
- `derivation/test_schema_version_dispatch_boundaries.py` (0.668)
- `test_package_scoped_companion_admission.py` (0.461)
- `derivation/test_declarative_validation_contract.py` (0.066)

### Schedule K-1

- `test_k1_interest_breadth_integration.py` (33.073)
- `test_k1_interest_breadth_contracts.py` (1.771)

### Capital gain distributions

- `test_capital_gain_distributions_line7a_t2_coordinator.py` (16.490)
- `test_capital_gain_distributions_line7a_line7b_prerequisite.py` (4.705)
