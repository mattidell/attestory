# Stage 4b retirement ledger for PR 5

## Inventory

On the pre-change tree, search Python test modules for
`tests.helpers.browsers|chrome_startup_slot|sale_page_observation|live_viewing|correction_browser_owner|_test_browser_resources`.
Sum the entries of `tools/ci-node-durations.json` by path before the first
`::`. The 21 matches account for **856.287 worker-seconds** in CI run
49159659745. This includes every test in each module. Some never open a page.

The separate draw audit followed Chrome launches, dump-DOM and CDP calls,
Node subprocesses, JavaScript clients, fixture renderers and evidence
helpers, including indirect calls to `render`, and checked HTML readers.
Paths in the tables are relative to `tests/`. Test names below omit the
common `test_` prefix. A retained name covers all its original variants
unless the entry says otherwise.

| Helper match | Worker-s | Page use before and coverage now |
| --- | ---: | --- |
| test_eic_child_answers_v101.py | 156.169 | Chrome to saved roster and blocked-rule census |
| test_f1099k_box4_withholding_live.py | 142.477 | Both readers to input graph, separate disclosure control |
| test_f1099k_box4_orphan_live.py | 120.673 | Chrome to review cards and targets, synthetic navigation |
| test_line12d_boxes_v90.py | 89.395 | Chrome and coordinator to field slice and projection |
| test_box7_reason_polish_live.py | 68.601 | Both readers to ordered reasons and group keys |
| test_line6b_reason_v93.py | 55.790 | Chrome to saved scope questions and values |
| test_presentation_live_session.py | 41.493 | Stub process and HTTP delivery. Check template origin without a fixed tax title |
| test_page_alerts_v92.py | 33.198 | Chrome to full-model display prerequisites |
| test_f8949_row_codes_live.py | 30.771 | Chrome to cited rows, codes and part totals |
| test_chrome_test_resources.py | 24.874 | Kept synthetic correction journeys, launch count and resource controls |
| test_presentation_runner_cleanup.py | 21.868 | Kept process ownership, timeout and cleanup controls |
| test_explanation_saved_browser.py | 19.967 | Chrome to graph and saved loader, synthetic lazy walk |
| test_closure_questions.py | 17.905 | Chrome to closure mapping and line reasons |
| test_presentation_question_groups_v3.py | 14.559 | Chrome to producers, references, targets and synthetic links |
| test_correction_page_mechanics.py | 14.147 | Kept synthetic choose, confirm, reload, lost reply and recalculation |
| test_citation_walk_page_mechanics.py | 3.246 | Kept synthetic disclosures and isolated failures, added interactions below |
| test_sale_page_observation_diagnostics.py | 1.111 | Kept observer failure and comparator units. No page drawn |
| test_sale_page_observation_reasons.py | 0.022 | Kept hand-built comparator inputs. No page drawn |
| test_presentation_live_viewing_vehicle.py | 0.020 | Kept fake process and capability checks |
| test_sale_page_observation.py | 0.001 | Opt-in v79 Chrome batch to current-core saved projections |
| test_surface_t1_build_and_open.py | 0.000 | Kept conditional offline build and navigation, no content checks |

| Additional draw or HTML reader | Worker-s | Route before the change |
| --- | ---: | --- |
| test_entry_loop_t1.py | 290.702 | Chrome through six clients and an inline closure probe |
| test_same_label_members_live.py | 136.499 | Evidence probe invoking Node |
| test_sale_explanation_wording_v107_live.py | 129.686 | Node DOM |
| test_statement_question_labels_live.py | 101.568 | Node DOM |
| test_dtb_presentation.py | 87.458 | Node element reader |
| test_family_block_explanations_live.py | 85.177 | Node DOM |
| test_citation_labels_plain_live.py | 64.938 | Indirect Node census |
| test_sale_collision_explanation_live.py | 58.721 | Node DOM |
| test_blocked_text_with_questions_t1.py | 46.742 | Node DOM batch |
| test_attachment_limited_part.py | 34.497 | Embedded HTML bytes |
| test_box4_no_prompt_live.py | 21.034 | Model re-extracted from HTML |
| test_line16_names_v95.py | 19.871 | Model re-extracted from HTML |
| test_answer_explanations_live.py | 19.156 | Node DOM |
| test_block_code_kept_track1_live.py | 16.915 | Node DOM |
| test_question_wording_v87.py | 15.046 | Model re-extracted from HTML |
| test_code_b_basis_sentence_v108_live.py | 10.515 | Node DOM |
| test_citation_labels.py | 8.848 | Node citation census |
| test_blocked_plain_sentences_live.py | 3.269 | Shared Node reader |
| test_page_plain_words_render.py | 1.827 | Node DOM and reader dictionaries |

The separate mortgage work owns `test_mortgage_borrowing_calculation.py`
(Node claim rows) and the mortgage-only `test_plain_line_texts_v96.py`
(embedded model). Both remain untouched. The mixed sale observation and
generic reader tests retain their existing boundary and mapping cases.
`test_presentation_chrome_lifecycle.py` tests launch and cleanup without
reading a page. Source-only checks such as `test_sli_saved_reader_page.py`
inspect scripts, markup or manifests without drawing a model. No recorded
replay tool, published content, sample file or golden changed.

## Return and statement tests

- **EIC and same-label members.** `the_saved_page_shows_each_members_label_beside_its_question`
  is covered by `two_members_each_missing_an_answer_are_both_asked_by_name`
  including all nine blocked lines of the mixed case. It and
  `a_members_missing_answer_is_asked_with_that_members_label` check every
  blocked section against the omitted facts and their declared questions.
  `a_return_with_every_answer_given_computes_with_no_question_and_no_block`
  checks the complete report. `the_page_draws_every_member_reason` folds
  into `each_member_missing_an_answer_gets_its_own_reason`, including
  multiplicities, order, ordinals and absent links. The separate child and
  parent control keeps the kind boundary.
- **Boxes.** `helpers/field_slice.py` follows the validated producer closure
  and uses `helpers/rule_slice.py` and `helpers/view_model.py`. The 34-row
  `authority_matrix_and_late_answers_on_current_core` keeps every hand value
  and correction. `drawn_page_shows_each_box_text` becomes
  `box_dispositions_and_election_status`. Checked, unchecked, hidden and
  blocked alternatives and the categorical election determine the box state.
  `unanswered_taxpayer_age_and_blindness_block` checks both alternatives,
  reason indices, declared questions and answer targets with both facts absent.
- **Benefits and alerts.** `chrome_draws_the_question_with_zero_safe_render_alerts`
  becomes `joint_return_links_the_missing_scope_question`. `required_cases_once`
  and `a_proving_answer_settles_the_scope_question` read the projection.
  `drawn_page_shows_not_checked_without_a_safe_render_alert` folds into
  `line_6c_and_the_top_entry_on_core_v1` for all five returns, both election
  fields, explanations, preserved amounts, display instructions and source
  citations. `closure_left_on_the_old_horizon_blocks_line_6a` keeps the stale case.
- **Withholding.** `rendered_box4_trace_names_each_colliding_statement_and_its_amount`
  becomes `box4_trace_names_each_colliding_statement_and_its_amount`.
  Follow the actual line root through its subtotal to the two labelled input
  IDs and amounts. The example's strict failure is separate below.
  `page_opens_each_same_payer_orphan_review` becomes
  `same_payer_orphan_reviews_link_each_statement_to_its_own_question`.
  Both label variants check the payer, amounts, positions, answer choices
  and the two targets on each of five lines. The bind and retract tests
  check the effects of those choices. Button phrasing is retired.
- **Box 7.** `two_statement_page_draws_one_sentence_in_entry_order`,
  `chromium_draws_one_box7_sentence_on_both_pages` and
  `grouping_follows_the_declared_key` are covered by
  `two_statement_losses_share_one_group_in_entry_order`, `named_line_wording`,
  `entry_order_wins_over_label_sort`, `equal_labels_keep_both_broker_names`
  and the mixed-family and unlinked question controls. The projected key,
  labels and order carry the distinction. HTML joins, mutated punctuation
  and example-page parity have no separate tax invariant.
- **Form 8949.** `page_shows_description_amounts_and_code_per_subject` becomes
  `each_description_matches_its_cited_subject_even_when_labels_collide`.
  `each_row_carries_its_own_code_and_the_return_publishes` and
  `part_subtotals_on_the_saved_model_are_the_hand_values` cover amounts,
  columns and codes. Saved-loader rejection of swapped or missing data stays.
- **Old sale capture.** `real_chrome_cases_match_supported_model_and_dom_properties`
  used a removed core and was opt-in. `test_noncovered_sales_v79.py`'s
  `current_noncovered_sale_cases` covers the covered gain, corrected basis
  refusal, noncovered gain, wash, zero, missing and stale cases and attachments.
  `box_e_column_subtotals`, `noncovered_answer_targets` and
  `schedule_a_boundary_on_the_saved_return` now check the two exact triples,
  shared question, closure, interest, deduction, declarations, missing symbol
  and attachment status on the current core. The historical release pins,
  historical renderer alerts and mutations of that capture are retired.
  Comparator units stay in the diagnostics and reasons modules. The current
  alert census and browser resource tests cover display prerequisites and cleanup.

## Graph, closure and reader mechanics

- `actual_saved_graph_browser_reuse_and_contained_refusal` splits into
  `saved_graph_reaches_the_wage_input_from_the_credit` and synthetic
  `shared_branches_are_lazy_and_reuse_focuses_the_first_visit` and
  `bad_shared_reference_is_contained`. Both published and blocked provenance
  mutation tests keep the kind and payload attacks at validation and saved load.
- `shared_explanation_disclosure_is_available` runs the same synthetic graph
  on both pages. The product must pass. Only the missing disclosure on a
  successfully drawn example section is a strict expected failure, Section 5a
  item 10, `tools/presentation_harness/examples/pages/citation-walk.v1.html`
  line 316. No example needs a tax return to reproduce the bug.
- `the_page_shows_the_question_as_the_reason` is covered by
  `unconfirmed_1099g_box4_names_its_question_on_every_line_it_blocks`
  plus the interest, combined-family and all-closed controls.
  `saved_page_groups_the_shared_answer_and_keeps_the_line_sentence` becomes
  `saved_model_groups_the_shared_answer_and_keeps_the_line_sentence`,
  including the two producers, stale scope, blocked reason and flat projection.
- `grouped_line21_reason_keeps_one_anchor_for_multiple_group_links` and
  `saved_reader_keeps_same_worded_distinct_targets` move to synthetic
  `review_links_open_only_their_target_and_other_links_only_navigate` and
  `same_worded_input_questions_keep_distinct_answer_targets`.
  `equal_text_statement_reasons_remain_visible_without_group_links` is
  covered by `duplicate_selection_sentences_do_not_receive_closure_group_links`
  and `saved_fact_question_cannot_link_to_equal_text_display_reason`.
  The special link handlers require their section IDs, with demo fields and targets.
- **Entry.** `compiled_client_drives_the_real_entry_api` uses the contribution
  token and real server. The response seam substitutes demo rows. The runtime
  and log check saved values. `closure_question_is_rendered_verbatim_in_compiled_page`
  duplicates `passes_through_question_for_single_unconfirmed_family`.
  `saved_blocked_correction_names_the_unanswered_question` checks the null
  value and dependent question. The malformed-response and lost-response
  journeys retain uncertainty, preserved revision, recovery, request counts
  and no resubmission. The declaration mutation reads only injected markers.
  Focus indicators, traversal, activation and defect controls remain.

## Node and embedded-model checks

- **Statements.** `the_saved_page_names_each_unanswered_statement` becomes
  `the_model_names_each_unanswered_statement`. It checks labels by fact,
  year, and absent links and groups. All 17 strict
  `_LINE25B_REGRESSION_XFAIL` cases in
  `line25b_names_unanswered_withholding_statements` remain, Section 5a
  item 8. The unclosed and blank-label controls still run normally.
- **Decisions.** `single_parent_wins_page_shows_the_decision` and
  `single_grandparent_loses_page_shows_the_decision` become the corresponding
  `model_carries_the_decision` tests. `each_in_class_terminal_draws_its_decision_sentence`
  becomes `each_in_class_terminal_carries_its_deciding_answer`, checking all
  13 outcomes, child, fact, answer and path. `uncontested_children_show_no_decision`
  checks absence. `deciding_pair_without_a_sentence_fails_closed` splits into
  `deciding_pair_rejects_a_gloss_instead_of_the_decision` and the synthetic
  `an_unmapped_decision_is_contained`.
- **Blocked reasons.** `live_page_draws_each_sentence_beside_its_question_link`
  folds into `each_named_no_answer_adds_only_its_declared_sentence`.
  `draws_the_age_box_sentence` becomes `age_box_explanation_targets_the_missing_answer`.
  `live_two_blocked_lines_with_questions_show_field_explain` checks field
  explanations, references and indexed reasons. `live_blocked_line_without_questions_still_shows_heading_and_remedy`
  becomes `saved_blocked_line_without_questions_keeps_its_explanation`.
  `live_probe_explains_match_the_classified_decisions` checks the projected
  inventory. `each_classified_explain_follows_its_decision` calls the reader's
  pure KEEP/SKIP filter without a DOM.
- `blocked_line_with_questions_draws_its_own_explain`,
  `blocked_line_without_questions_is_unchanged`,
  `blocked_line_with_unlinked_reasons_still_omits_generic_explain` and
  `own_explain_is_not_drawn_twice_when_it_is_already_an_unlinked_reason`
  move to `supplied_reasons_replace_the_generic_explanation_and_disclosures_open`
  and `linked_questions_do_not_duplicate_an_existing_reason` on demo lines.
  `own_explain_that_repeats_the_question_is_skipped` counted occurrences of
  identical text. That layout check retires. Group identity and reason
  indices remain covered by the question group tests.
- **Sales.** `live_code_b_wash_sale_block_renders_the_correct_basis_sentence`
  folds into `code_b_wash_sale_blocks_explain_corrected_basis`.
  `live_blocked_model_renders_cleanly_in_citation_walk_html` folds into
  `all_38_synthetic_cases_plain_reasons_and_question_links` and
  `two_sale_disambiguation_targets_only_violating_sale`.
  `collision_models_render_cleanly_in_citation_walk_html` folds into
  `declared_sale_collisions_and_controls_run_live` including three-way and
  mixed failures. `live_wash_sale_block_renders_the_new_words_and_its_question`
  folds into `current_sale_cases_show_the_declared_reasons_and_questions`.
  `line_12e_records_and_shows_the_itemized_gambling_code` and
  `wash_on_gain_records_family_validation_and_keeps_the_constraint_names`
  check report, closing record, active codes and reasons directly.
- **Citations.** `live_page_names_a_source_finding_and_an_answer` becomes
  `live_projection_names_a_source_finding_and_an_answer`.
  `canonical_page_rejects_contract_text` and `entry_loop_page_rejects_contract_text`
  become the matching `model_rejects_contract_text` checks. Only the
  shared demo field citation uses the button reader.
  `demo_citation_shows_exact_package_name`,
  `recorded_replay_matches_coordinator_at_each_adoption`,
  `recorded_replay_prepares_fixtures_with_only_a_prior_year_adoption`,
  `recorded_evidence_keeps_precedence` and
  `form8949_description_and_pinned_sale_check_are_preserved` read citation
  occurrences and pin labels directly. Replay and adoption paths stay.
- **Reader units.** `page_copy_covers_every_mapped_code`,
  `blocked_line_words_come_from_the_code`, `blocked_attachment_words_come_from_the_code`,
  `known_mortgage_link_disposition_stays_plain` and
  `unknown_mortgage_link_disposition_fails_closed` call the JavaScript
  lookups without a DOM. These dictionaries exist only in the reader.
  Badge, raw-ID and unknown-code controls draw generic demo models.
  `page_is_repository_content_and_model_is_workspace_content` checks that
  the served prefix comes from the repository template.
- **HTML round trips.** `box4_no_needs_no_amount`,
  `current_core_names_from_current_facts_once` and
  `sli_dependent_question_display_conditions_on_core_v1` read the same
  fields directly. `the_limited_part_reads_as_one_sentence_and_an_omitted_part_is_absent`
  keeps the full tie-out, sites and omitted-part checks on the model.

## Measurement and limits

The local two-worker comparison used the first eight named tax modules in
the plan plus `test_explanation_saved_browser.py`, `test_closure_questions.py`,
`test_presentation_question_groups_v3.py`, `test_correction_page_mechanics.py`,
`test_citation_walk_page_mechanics.py` and `test_chrome_test_resources.py`.
One run each, wall time **169.46 s to 124.98 s**, user CPU **288.35 s to
212.32 s**. The deduction matrix went from 40.66 s to 8.21 s and stays
live. The other modules were checked in separate two-worker batches.
These are local measurements. The CI comparison awaits the PR run.

Whole-return projection cases use the saved coordinator path for cross-line
and report checks. Exploratory slices for roster and benefits cases did
not agree between runners on all publications or missing dependencies.
Those checks stay on the coordinator. No runner, parity check or fast-lane
budget changed. No tax matrix moved into the fast lane.
