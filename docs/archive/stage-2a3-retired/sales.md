# Stage 2A-3 retarget ledger: sales

Batch `sales`. Builders record a sale as one transaction fact. Scalar
proceeds and basis companions, and the gain-only covered-ltcg stack, are
gone. Runs go through `tests/helpers/current_core_upgrade.py` (`finish`)
onto core v1. Tax numbers that these tests still assert match the amounts
the removed cores published for the same facts. The reference outputs
(`tests/test_reference_outputs.py`) are the oracle for a full return.

A scenario that records a nonzero Form 1099-DIV box 2a also answers
`tax.us.2025.capital-gain-distributions` yes. The base return answers no,
and a nonzero box 2a against that answer is a declaration contradiction.
A sale also answers statement box 4 withholding 0 and box 7 "no".

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_capital_gain_distributions_line7a_t1_citizens.py manifest filename, sample positives, residual recorded-boxes v2, HistoricalImmutability byte pins, historical line 7b field pins | Pre-squash file lists, checksums, and version strings. | The remaining citizen checks load the current dividend universe, line 7a, and line 7b. |
| tests/test_capital_gain_distributions_line7a_t3_presentation.py::ProductionShapedGoldens | Regenerates presentation goldens against a removed core. | The unit loads in the same file. |
| tests/test_f1099k_box4_withholding_package.py::test_core_v120_publication_and_inherited_admission | Pins removed core v120. | `test_every_core_carrying_the_box4_route_is_gated` on the current package files. |
| tests/test_noncovered_sales_v78_switch.py four history tests | The v78 switch between removed cores. | `test_empty_refusal_leaves_the_recorded_block_unchanged`. |
| tests/test_sale_page_observation_reasons.py::test_older_schema_keeps_the_sentence_when_refs_are_present | The test passed schema `presentation-model.v1`, which renders the link. There is no older schema to keep the sentence. | The other tests in the file cover the link. |
| tests/test_schedule_d_current_year_losses_t1.py quantity-vocabulary and gain-only byte pins | The gain-only stack and its vocabulary version are gone. | `test_current_package_keeps_covered_sales_not_the_gain_only_stack`. |
| tests/test_code_b_sales_v81.py three live runners | Replayed removed cores. | The frozen census tables in the same file; the reference outputs. |
| tests/test_f1099b_backup_withholding_v83.py four live runners | Replayed removed cores. | `test_return_classes_are_the_decided_design`. Helpers stay; other tests import them. |
| tests/test_f1099b_box4_only_v85.py thirteen live runners | Replayed removed cores. | The census in the same file. `box4_cases` stays. |
| tests/test_f1099b_box7_loss_v84.py all ten test functions | Replayed removed cores. | The frozen tables those helpers still feed. `box7_cases` stays; the file has no tests left. |
| tests/test_f1099b_selection_keyed_collect_v86.py six live runners | Replayed removed cores. | The census in the same file. |
| tests/test_sale_family_audit_v82.py four live runners | The audit harness opens sale bundles the squash removed. | The two table tests in the same file. |
| tests/test_f8949_row_codes_package.py (file) | Pinned a removed package's row-code citizens. | Nothing in this batch re-proves row codes. The reference outputs do not name them. Coverage gap. |
| tests/test_f8949_row_codes_live.py (file) | Compared removed cores v118 and v119. | Same gap. Nothing imported the module. |
| tests/test_sale_only_adoption.py (file) | A package-adoption shape only an earlier core had. | Current adoption is `tests.core_v1.adoption_payload`. |
| tests/test_sale_amounts_once_track3_migration.py (file) | Migration between removed sale-amount cores. | `tests/test_sale_amounts_once_admission.py` admits the Form 8949 attachment on v1. |
| tests/test_sale_page_observation_temp_paths.py (file) | The v80 Chrome profile path. `CORE_SURFACES` has no v1. | `tests/test_sale_page_observation_diagnostics.py::test_owned_chrome_tmpdir_ignores_long_inherited_tmpdir_and_cleans_up`. |
| tests/test_sale_question_names_live.py (file) | The probe imports the sale-family audit harness, which reads `f1099b-noncovered-st.bundle.json`. That file is gone, so the probe cannot import. Not a measured tax-number change. | Not re-proven. Coverage gap. |
| tests/test_sale_page_observation_diagnostics.py::test_v89_covered_sale_carry_rekeys_companions_without_changing_values | Companion rekey on removed core v89. Scalar companions are gone. | The other diagnostics in the file. |
| tests/test_schedule_d_covered_ltcg_8a_t1_citizens.py family, identity, kernel, and named-negative tests that only loaded the gain-only stack, and the historical byte pin | The covered-ltcg family and its closure mapping are gone by design. | `schedule-d-boundary.bundle.json` still validates. Current-year loss tests record a covered sale. |
| tests/test_schedule_d_covered_ltcg_8a_t2_coordinator.py all nine test classes | They opened `core_calculations.bundle.v2.json` and the removed gain-only family. | Helpers (`_sdcl_t2_acts`, `BOUNDARY_DECLARATIONS`) stay. The presentation generator imports them. The file has no tests left. |
| tests/test_sale_amounts_once_controls_live.py (file) | Opened `package.core-calculations.v109.json` and the removed noncovered bundle. | `tests/test_sale_amounts_once_admission.py`. |
| tests/test_sale_amounts_once_track3_live.py (file) | Compared v109 with migrated v110. | The admission test and the reference outputs. |
| tests/test_schedule_d_presentation_t3.py (file) | Built the removed gain-only stack. | Nothing re-runs that presentation. The generator is left in place and still imports the coordinator helpers. |
| tests/test_f1099b_bartering_v97.py five live probe tests | The probe imports the same audit harness and cannot import. The nine-return tax numbers were not re-measured. | `test_the_five_schedule1_scope_questions_share_the_bartering_sentence` on the current questions. |
| tests/test_box4_no_prompt_v94.py (file) | Eight live cases on published v94 through the audit harness. | Not re-proven. Coverage gap. |
| tests/test_box7_loss_reason_live.py (file) | Compared removed cores v122 and v123, including a Chromium page. | Not re-proven. Coverage gap. The box 7 wording lives in the product content; this file did not re-check it. |
| tests/test_f1099k_box4_orphan_live.py (file) | Orphan review on removed cores v119 through v125, through a harness base return. | Not re-proven here. Coverage gap. The review functions stay in `packages/tax`. |
| tests/test_schedule_d_inbound_loss_carryovers_t1.py::PackageSurface::test_v16_validates_and_adopts_new_citizens | Validated removed package v16. | `test_current_package_adopts_the_carryover_citizens`. |
| tests/test_schedule_d_form8949_covered_wash_sale_t1.py::PackageSurface::test_v18_validates | Validated removed package v18. | `test_current_package_admits_covered_wash_sales`. The line 1a / 8a non-confusion kill test runs on the v1 package. |

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| tests/test_capital_gain_distributions_line7a_t2_package.py both guards | Load current citizens through `core_v1.content_path`. The mixed-graph guard uses a synthetic historical recorded-boxes bundle beside the current box 2a bundle. |
| tests/test_capital_gain_distributions_line7a_t1_citizens.py remaining citizens | `load_citizen` uses the file when it is still there, otherwise `content_path`. |
| tests/test_capital_gain_distributions_line7a_t3_presentation.py unit loads | `content_path`. |
| tests/test_sale_collision_explanation_unit.py | Family list comes from `core_v1.package()`. |
| tests/test_schedule_d_current_year_losses_t1.py and t2 | One covered transaction, `finish`, year 2025. |
| tests/test_sale_amounts_once_admission.py::test_v110_attachment_is_admitted | `test_the_form_8949_attachment_is_admitted` on `core_v1`. |
| tests/test_schedule_d_covered_ltcg_8a_t1_citizens.py remaining eight tests | `COMMITTED_CITIZENS` is only `schedule-d-boundary.bundle.json`. |
| tests/test_schedule_d_inbound_loss_carryovers_t1.py and t2 | Prior-year worksheet amounts and the presentation run through `finish`. |
| tests/test_schedule_d_form8949_covered_wash_sale_t1.py | Covered code W runs through `finish`. Dependency removal copies the v1 package. Both schedulers still compare on that run. |
| tests/test_f1099b_bartering_v97.py sentence check | `test_the_five_schedule1_scope_questions_share_the_bartering_sentence`. |

Unlisted tests in these files were left in place and passed with the listed ones, except files whose every test was listed and deleted.

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| Dividend universe citizen | version v2, residual boxes `{3, 5, 7, 12}`, recorded-boxes v2 | universe v4, composable boxes include 7 and 12, residual is `{3, 5}`, recorded-boxes fact id has no version pin | That is the current dividend universe. The capital-gain signal is still box 2a. |
| Unclosed Schedule D line 1a | `SOURCE_SET_UNCLOSED` | `DEPENDENCY_ABSENT`, still naming `tax.us.2025.f1099b.covered-st` | The current line blocks on the missing family that way. Presentation `activeCodes` is the same code. |
| Box 2a into line 15 | line 15 pinned the box 2a subtotal finding | line 15 pins line 13 and line 8a; line 13 pins the box 2a subtotal | `rule.schedule-d-line15` reads line 13. Line 13 rounds the box 2a subtotal once. The amounts did not change. |
| Omitted carryover boundary | selected-base missing named the boundary fact | selected-base missing is the two carryover symbols plus lines 16 and 15. The carryover rules' missing is the inbound declaration. Attachment code `DEPENDENCY_ABSENT` | Withholding the boundary does not put that fact id on selected-base. |
| Carryover answered "no" without prior-year amounts | `inapplicable` / `COMPLETENESS_VALUE_VIOLATION` | `blocked` / `DEPENDENCY_ABSENT` on the worksheet inputs (prior-return line 7 is in missing; the boundary fact is not). Presentation `activeCodes` is `['DEPENDENCY_ABSENT']` | Path B (the answer is not "yes") requires the prior-return lines. The attachment checks presence only, so a present "no" is not a value violation. |
| Schedule D loss presentation numbers | the committed goldens | unchanged | Re-run on v1. |
| Inbound carryover worksheet and presentation | the committed amounts (T1 both 5000, line 21 3000, and the other fixtures) | unchanged | Re-run on v1 through `finish`. |
| Covered wash-sale lines 1b and 8b | the committed amounts (for example 1000 − 5000 + 1500 = −2500) | unchanged | Re-run on v1. A sale is one transaction. |
| `no-other-form8949-adjustments` answered "no" | Schedule D attachment published, because attachment completeness is presence-only | attachment `blocked` / `DEPENDENCY_ABSENT`, missing `schedule-d.line-3` and `schedule-d.line-10` | Lines 3 and 10 publish only when that answer is "yes". Their else branch blocks. The attachment reads both lines. |
| Form 8949 citation walk | line 1b and line 8b had three citation sites (proceeds, basis, adjustment), and the attachment's parts were only the six wash-sale columns | one citation site, the transaction finding; the six wash-sale columns remain and the attachment also explains the other Form 8949 boxes | Scalar companions are gone. One record is the sale. The column subtotals are unchanged. |

## Coverage gaps

These were not re-measured on v1. Do not read a deletion as a tax-number change.

- Form 8949 row codes (the v118 / v119 live replay and its package pin).
- Sale question names (the probe cannot import).
- The nine bartering returns' tax numbers (the probe cannot import). The box 13 sentence is still on the five Schedule 1 scope questions.
- The eight box-4-no-prompt cases, the box 7 loss-reason page, and the Form 1099-K box 4 orphan review.
- The gain-only covered long-term presentation (`tests/test_schedule_d_presentation_t3.py`).
