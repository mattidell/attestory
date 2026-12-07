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
| tests/test_noncovered_sales_v78_switch.py four history tests | The v78 switch between removed cores. | `test_empty_refusal_leaves_the_recorded_block_unchanged`, in the file now named `tests/test_covered_flag_block.py`. |
| tests/test_sale_page_observation_reasons.py::test_older_schema_keeps_the_sentence_when_refs_are_present | The test passed schema `presentation-model.v1`, which renders the link. There is no older schema to keep the sentence. | The other tests in the file cover the link. |
| tests/test_schedule_d_current_year_losses_t1.py quantity-vocabulary and gain-only byte pins | The gain-only stack and its vocabulary version are gone. | `test_current_package_keeps_covered_sales_not_the_gain_only_stack`. |
| tests/test_code_b_sales_v81.py three live runners | Replayed removed cores. | The frozen census tables in the same file; the reference outputs. |
| tests/test_f1099b_backup_withholding_v83.py four live runners | Replayed removed cores. | `test_return_classes_are_the_decided_design`. Helpers stay; other tests import them. |
| tests/test_f1099b_box4_only_v85.py thirteen live runners | Replayed removed cores. | The census in the same file. `box4_cases` stays. |
| tests/test_f1099b_box7_loss_v84.py all ten test functions | Replayed removed cores. | The frozen tables those helpers still feed. `box7_cases` stays; the file has no tests left. |
| tests/test_f1099b_selection_keyed_collect_v86.py six live runners | Replayed removed cores. | The census in the same file. |
| tests/test_sale_family_audit_v82.py four live runners | They compare scratch core v82 with v81 returns against frozen tables of scalar companion rows. The harness loads again on v1, but the comparison is between two removed cores. | The two table tests in the same file. |
| tests/test_f8949_row_codes_package.py (file) | Both tests compare removed v118 and v119 files: the v119 package, registry and release as successors of v118's, and v119 inheriting v118's sale admission. | `tests/test_f8949_row_codes_live.py` on v1. |
| tests/test_f8949_row_codes_live.py::test_v118_saved_model_and_served_html_are_byte_identical | Byte digests of the v118 model and page. | The row-code tests in the same file on v1. |
| tests/test_f8949_row_codes_live.py::test_amounts_subtotals_schedule_d_and_1040_match_v118 | Compared v119 amounts with v118. | `test_each_row_carries_its_own_code_and_the_return_publishes` on v1 (zero-net row, Form 1040 and Schedule D publish; each published part's rows add to its subtotal, and the saved model prints it). `test_part_subtotals_on_the_saved_model_are_the_hand_values` reads all 24 part subtotals from the saved model and checks them against hand values. The page test checks columns d to g per row. |
| tests/test_sale_only_adoption.py (file) | A package-adoption shape only an earlier core had. | Current adoption is `tests.core_v1.adoption_payload`. The refusal of a companion written beside a sale is `tests/test_retired_sale_companion_live.py`; sale entry and correction are `tests/test_sale_only_v1_controls.py`. |
| tests/test_sale_amounts_once_track3_migration.py (file) | Migration between removed sale-amount cores. | `tests/test_sale_amounts_once_admission.py` admits the Form 8949 attachment on v1. |
| tests/test_sale_page_observation_temp_paths.py (file) | The v80 Chrome profile path. `CORE_SURFACES` has no v1. | `tests/test_sale_page_observation_diagnostics.py::test_owned_chrome_tmpdir_ignores_long_inherited_tmpdir_and_cleans_up`. |
| tests/test_sale_question_names_live.py (file) | The behaviour is gone from the current core by design. `_SaleQuestions` in `packages/derivation/presentation_projection.py` names a sale only on a question whose answer is a scalar companion (`<sale>.basis`, `.proceeds`, `.adjustment`). ADR 0092 (core v110) retired those companions and their 20 questions. The current core has none of them. Its amount question targets the sale itself (`input-question.f8949-no1099b-st-sale-amount`). The test always ran on v109, and v110 to v125 did not name sales either. | `tests/test_sale_amounts_once_admission.py::test_amount_question_links_to_the_sale_field` (the v1 question links to the sale's own field). `tests/test_core_v1_gates.py` still checks that the projector's gate is on for the core. |
| tests/test_sale_page_observation_diagnostics.py::test_v89_covered_sale_carry_rekeys_companions_without_changing_values | Companion rekey on removed core v89. Scalar companions are gone. | The other diagnostics in the file. |
| tests/test_schedule_d_covered_ltcg_8a_t1_citizens.py family, identity, kernel, and named-negative tests that only loaded the gain-only stack, and the historical byte pin | The covered-ltcg family and its closure mapping are gone by design. | `schedule-d-boundary.bundle.json` still validates. Current-year loss tests record a covered sale. |
| tests/test_schedule_d_covered_ltcg_8a_t2_coordinator.py all nine test classes | They opened `core_calculations.bundle.v2.json` and the removed gain-only family. | Helpers (`_sdcl_t2_acts`, `BOUNDARY_DECLARATIONS`) stay. The presentation generator imports them. The file has no tests left. |
| tests/test_sale_amounts_once_controls_live.py (file) | Opened `package.core-calculations.v109.json` and the removed noncovered bundle. | On v1: `tests/test_f8949_row_codes_live.py::test_projector_refuses_deleted_duplicated_reordered_and_forged_rows`; `tests/test_sale_only_v1_controls.py` (entry refuses a companion and records one member; corrections check the whole sale and the revision before appending); `tests/test_retired_sale_companion_live.py` (`RETIRED_SALE_COMPANION`); the attachment admission in `tests/test_sale_amounts_once_admission.py`. These run without the current-core finish after the companion is written, because the finish leaves companions out. `record_sale` does not check the sale's member constraints; the run blocks such a sale. |
| tests/test_sale_amounts_once_track3_live.py (file) | Compared v109 with migrated v110. | The admission test and the reference outputs. |
| tests/test_schedule_d_presentation_t3.py (file) | Built the removed gain-only stack. | Nothing re-runs that presentation. The generator is left in place and still imports the coordinator helpers. |
| tests/test_box4_no_prompt_v94.py (file) | Eight live cases pinned to published v94 through the audit harness, and the no-1099-B case compared with the v94 Track 0 matrix. | `tests/test_box4_no_prompt_live.py`: the same eight lists on v1, with hand values for lines 25b and 25d. The v94 matrix comparison is dropped; the no-1099-B case checks that no box 4 question is asked. |
| tests/test_box7_loss_reason_live.py (file) | Compared removed cores v122 and v123, including a Chromium page. It did check the box 7 loss wording, but the v123 sentence, which v125 later reworded. | `tests/test_box7_loss_reason_wording_live.py`: every family's box 7 loss check carries the current sentence (fast), and four v1 returns check it on lines 16, 21 and 7a, one per named statement in entry order, with the two controls that publish line 16. Not re-run on v1: the broker-name tie-break for equal statement labels, the age and blindness questions beside the reason, and the Chromium prefixes. |
| tests/test_f1099k_box4_orphan_live.py::test_v119_orphan_upgrades_and_pinned_revision_replays | Upgrade from removed v119 to v120 and replay of the pinned v119 revision. | The other ten orphan tests in the file on v1. |
| tests/test_f1099k_box4_orphan_live.py::test_upgrade_without_orphan_preserves_all_displayed_values | The v119-to-v120 upgrade. | Same. |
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
| tests/test_f1099b_bartering_v97.py | The nine probe returns run on v1 through the audit harness, which now reads current content through `tests/core_v1.py`. The probe names the scope answers a scenario leaves out (`withhold`), so the current-core finish does not copy them from the base return. The sentence check `test_the_five_schedule1_scope_questions_share_the_bartering_sentence` stays in the fast lane. |
| tests/test_f8949_row_codes_live.py | The census return runs on v1. Without the harness's v109-to-v110 migration: the current-core finish leaves out retired companions, and the sale objects carry the amounts. Row codes, page cells, payload validation and the saved boundary refusals all hold. Added on v1: the part subtotals from the saved model, and the projector refusals of deleted, duplicated, reordered and forged rows (the run's own projector inputs, edited and re-hashed so only the rows are wrong). The two v118 comparisons are retired (above). |
| tests/test_f1099k_box4_orphan_live.py | Ten tests run on v1 (the six-core binding parametrization is one v1 run). `journal` finishes the list on v1 and leaves the box 4 family open, so the tests record that closure themselves. `test_matching_answer_refuses_a_different_box4_amount` starts on v1 instead of adopting v120 over v119. The page check uses the product page only. The frozen copy under `tools/presentation_harness/examples/pages/` reads presentation-model v2/v3, not v1. |
| tests/test_noncovered_sales_v78_switch.py | Renamed `tests/test_covered_flag_block.py`: its one test checks `covered_flag_block`, not the v78 switch. |
| v81 to v86 table modules, the covered-LTCG coordinator, the wash-sale and carryover docstrings | Module docstrings say what is left: tables recorded on a removed core, and helpers other modules import. The file names stay; `tools/recorded_replay.py` and other tests import them by name. |
| Sale audit harness core | `CURRENT` names the v1 core. `V81` stays as an alias because the audit's evidence probes import it. |

Unlisted tests in these files were left in place and passed with the listed ones, except files whose every test was listed and deleted.

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| Dividend universe citizen | version v2, residual boxes `{3, 5, 7, 12}`, recorded-boxes v2 | universe v4, composable boxes include 7 and 12, residual is `{3, 5}`, recorded-boxes fact id has no version pin | That is the current dividend universe. The capital-gain signal is still box 2a. |
| Unclosed Schedule D line 1a | `SOURCE_SET_UNCLOSED` | `DEPENDENCY_ABSENT`, still naming `tax.us.2025.f1099b.covered-st` | The current line blocks on the missing family that way. Presentation `activeCodes` is the same code. The family's closure-check row (`rule.closure-check.f1099b-covered-st`) still blocks `SOURCE_SET_UNCLOSED` on that family, and the test asserts it. |
| Box 2a into line 15 | line 15 pinned the box 2a subtotal finding | line 15 pins line 13 and line 8a; line 13 pins the box 2a subtotal | `rule.schedule-d-line15` reads line 13. Line 13 rounds the box 2a subtotal once. The amounts did not change. |
| Omitted carryover boundary | selected-base missing named the boundary fact | selected-base missing is the two carryover symbols plus lines 16 and 15. The carryover rules' missing is the inbound declaration. Attachment code `DEPENDENCY_ABSENT` | Withholding the boundary does not put that fact id on selected-base. |
| Carryover answered "no" without prior-year amounts | `inapplicable` / `COMPLETENESS_VALUE_VIOLATION` | `blocked` / `DEPENDENCY_ABSENT` on the worksheet inputs (prior-return line 7 is in missing; the boundary fact is not). Presentation `activeCodes` is `['DEPENDENCY_ABSENT']` | Path B (the answer is not "yes") requires the prior-return lines. The attachment checks presence only, so a present "no" is not a value violation. |
| Schedule D loss presentation numbers | the committed goldens | unchanged | Re-run on v1. |
| Inbound carryover worksheet and presentation | the committed amounts (T1 both 5000, line 21 3000, and the other fixtures) | unchanged | Re-run on v1 through `finish`. |
| Covered wash-sale lines 1b and 8b | the committed amounts (for example 1000 − 5000 + 1500 = −2500) | unchanged | Re-run on v1. A sale is one transaction. |
| `no-other-form8949-adjustments` answered "no" | Schedule D attachment published, because attachment completeness is presence-only | attachment `blocked` / `DEPENDENCY_ABSENT`, missing `schedule-d.line-3` and `schedule-d.line-10` | Lines 3 and 10 publish only when that answer is "yes". Their else branch blocks. The attachment reads both lines. |
| Bartering returns answered no (`test_box_13_answered_no_still_computes_as_the_questions_are_worded`) | no blocked rules | only `ctc.spouse-ssn-or-itin-effective` and `odc.spouse-tin-effective` may be blocked | Those two rules came after v97. They read spouse facts a single filer never records, and no watched line depends on them. Every watched line matches v97: line 9 is 50,000 (70,000 with the sale), line 34 is 625, and line 37 is 0 (2,355 with the sale). |
| Form 8949 citation walk | line 1b and line 8b had three citation sites (proceeds, basis, adjustment), and the attachment's parts were only the six wash-sale columns | one citation site, the transaction finding; the six wash-sale columns remain and the attachment also explains the other Form 8949 boxes | Scalar companions are gone. One record is the sale. The column subtotals are unchanged. |
| Box 4 no-sale presence left unanswered (`tests/test_box4_no_prompt_live.py`) | line 25b missing `f1099b.no-sale-box4-present` | line 25b missing `f1099b.no-sale-box4-effective-presence`; that rule is blocked `DEPENDENCY_ABSENT` missing `f1099b.no-sale-box4-present`; the page asks the same presence question | Line 25b reads the derived presence, which later cores added. The question and the blocked lines are unchanged. |
| Box 7 loss sentence | "You answered yes to box 7 for this statement, and a sale on it is at a loss. …" with a statement label | "You answered yes to box 7 for each named statement, and each has a sale at a loss. …" with a statement label and a `box7LossGroup` | The current core carries the v125 rewording in every family's box 7 loss check. |

## Coverage gaps

These were not re-measured on v1. Do not read a deletion as a tax-number change.

- The gain-only covered long-term presentation (`tests/test_schedule_d_presentation_t3.py`).
- From the box 7 loss-reason page: the broker-name tie-break for equal statement labels, the age and blindness questions beside the reason, and the Chromium prefixes.
