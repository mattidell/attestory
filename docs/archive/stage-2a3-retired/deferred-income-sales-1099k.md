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
