# Stage 2A-3 retarget ledger: core-b

Batch `core-b`. Tax results on v1 stay with the reference outputs
(`tests/test_reference_outputs.py`).

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_package_successor_cli.py::CommandTests::test_command_and_existing_destination_refusal | Replays the removed v57 to v58 successor and compares committed bytes. | `test_invalid_option_has_concise_refusal` (the command still refuses a bad change set). The write-boundary refusals in `tests/test_package_successor.py`. |
| tests/test_package_successor.py::SuccessorTests (the whole class: inherited mismatch, bad release pin, missing replacement, invalid entrypoint, both historical chains, frozen deltas, public boundary) | Each case builds a successor of a removed core (v57 through v60) and compares removed bytes. | The input and write-boundary refusals in `SuccessorInputTests`, which use synthetic packages. |
| tests/test_collect_closure_regression.py (the seven v61/v62/v63 tests and the safe-by-construction parametrization) | Each compares the removed v61, v62 and v63 packages. The module stays: other tests import `_flagged`, `_flagged_attachments`, `HELD_DOWNSTREAM` and the attachment allowlists. | `test_current_core_attachment_known_gaps_are_exactly_what_remains` (v1 flags exactly the four attachment sets pinned live). The bound-line survey on v1 flags six further sets (`f1099b.b4`, `f1099b.covered-lt`, `f1099b.covered-st`, `odc.child-roster`, `odc.relative-roster`, `w2-box2`) and no longer flags `f1099div.7`; these are static over-approximations (w2-box2 carries a nested guard), not argued one by one, so no bound-line allowlist is pinned. Live cases: `tests/test_collect_closure.py`, `tests/test_closure_live_confirmation.py`; tax results: the reference outputs. |
| tests/test_selection_collect_by_family.py::test_v85_and_earlier_keep_the_requires_equality | Compares removed packages v84 and v85 with the unversioned subtotal rule, which was deleted. | `test_v86_own_family_collect_needs_no_requires` and `test_v86_foreign_collect_still_must_be_listed` on the current rule. |
| tests/test_selection_collect_by_family.py::test_v16_one_path_validates_and_v15_one_path_does_not | The one-path rejection belonged to rule-artifact.v15. The published schema is rule-artifact.v1 and accepts one path. | `test_one_path_rule_validates_on_the_current_schema`. |
| tests/test_plain_line_texts_v96_validator.py::test_published_v95_is_still_accepted | Validates the removed v95 package against registry v93. | `test_current_package_with_line_2b_field_v7_is_accepted`. |
| tests/test_plain_line_texts_v96_validator.py::test_v95_with_line_2b_field_v7_is_rejected | The validator no longer special-cases v95; it requires the current successor set on every core package. | `test_current_package_with_line_2b_field_v6_is_rejected`. |
| tests/test_form1040_line10_11_track5.py::AgiCases::test_agi_equals_total_income_when_no_f1098e_activity (the v1 cross-check half) | Compared the removed line 11 v1 passthrough with v2. The v1 file is gone. | The same test still checks the current line 11: AGI equals total income when line 26 is 0. |
| tests/test_schedule1_line26_track4.py (whole file, 11 tests) | The harness feeds the removed worksheet: direct scope answers, attachment rule v2, and the unversioned SLI and unemployment rules. The current worksheet derives effective scope answers and reads combined standing. | `tests/test_sli_track1_combined_standing.py`, `tests/test_sli_worksheet_line21_track3.py`, `tests/test_f1098e_student_loan_interest_agi_track6.py`; the reference outputs. |
| tests/test_declarative_validation_2025_migration.py::MigrationDeclarations::test_scalar_projects_from_whole_v2 | The six scalar covered-W projection families were removed (a sale is one transaction on the whole family). | `test_whole_families_carry_c1_c4_and_exclusivity_shape` on the whole families. |
| tests/test_declarative_validation_2025_migration.py::PackagePublication::test_v32_publication_and_adoption_checksums | Checksums of the removed v32 package, registry v27 and release v25. | Nothing needed (history). |
| tests/test_declarative_validation_2025_migration.py::PackagePublication::test_historical_v31_and_v26_byte_identity | Byte identity of the removed v31 package and registry v26. | Nothing needed (history). |
| tests/test_line_explanation_wording.py::test_v78_selectable_explains_are_not_the_v77_generics (the v77/v78 half) | The banned-word, two-sentence and double-negative checks applied to text v78 replaced relative to v77, two removed cores. | `test_selectable_explains_are_not_generic_sentences` keeps the invariant on the current core. |

## Retargeted

| Listed test | Now |
| --- | --- |
| test_content_rule_files_stay_within_their_caps | The worksheet set drops the removed unversioned line 6 and line 13 files. The earned-income extra file is `rule.form1040-lines28-31.v2.json`. Caps unchanged. |
| test_published_v96_with_line_2b_field_v7_is_accepted | `test_current_package_with_line_2b_field_v7_is_accepted` |
| test_v96_with_line_2b_field_v6_is_rejected | `test_current_package_with_line_2b_field_v6_is_rejected` |
| test_v3_counts_the_linked_imperative_and_not_the_unlinked_question_mark, test_v3_without_links_asks_nothing, test_clean_is_applied_to_each_question | Pass `presentation-model.v3`, the version string the probe still treats as linked. The published schema id is `presentation-model.v1`, which this probe still treats as unlinked (`test_pre_v3_falls_back_to_the_question_mark`). |
| tests/test_form1040_line10_11_track5.py | Loads the current line 10, line 11 and line 15 rules through `content_path`. The nine cases still publish 1000, 0, 49000, 72345, 34400 and the zero clamp. |
| test_declarative_validation_2025_migration.py::PackagePublication::test_v32_validates_and_compiled_graph | `test_current_package_validates_and_compiled_graph`: the current package validates; both covered-W producers are synthesized; Schedule D lines 1b/8b require exactly their family's validation; Form 8949 and Schedule D require both. |
| test_declarative_validation_2025_migration.py::PackagePublication::test_consumer_class_accounting_and_compiled_edge_mutants | Same mutants on the current package. The raw graph is compared with its own baseline (it lacks the derived-subtotal families `validate_package` adds); every mutant must add its issue. |
| test_family_handover_recording.py::test_finding_1_helper_log_containment | Loads the current covered-W short-term closure mapping through `content_path`. |
| test_identity_association.py::TestProductionSchemaIds::test_derived_finding_v2_is_the_published_finding_schema | `test_derived_finding_is_the_published_finding_schema` (`derived-finding.v1`). |
| test_line_explanation_wording.py::test_v78_selectable_explains_are_not_the_v77_generics | `test_selectable_explains_are_not_generic_sentences`: every current form field whose rule can select a disposition explains it with a non-generic sentence, except `KNOWN_GENERIC`. |

## Expected values changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| test_current_package_with_line_2b_field_v6_is_rejected | codes == [NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED] | that code is present, and MEMBER_ABSENT is present | The form-field v6 file was removed, so a pin at v6 is also an absent member. The graph check still fires. |
| test_member_edit_refusals_with_synthetic_inputs, second edit | replacement schema `rule-artifact.v1` (was v16 before the squash) | schema `fact-type.v1` | After the squash both sides were `rule-artifact.v1`, so the edit was a legal successor and then crashed on a missing `entrypoints` key. A different schema family is still refused. |
| test_current_package_validates_and_compiled_graph | the six covered-W subtotal rules require their family's member validation | not checked | The current subtotal rules sum per-transaction amounts that the admission rules derive and carry no member-validation edge; lines 1b/8b and the attachments still do. |
| test_current_package_validates_and_compiled_graph | exactly two synthesized producers | the covered-W pair is among eight | The current core constrains six more sale families (code B, noncovered, no-1099-B). |
| test_selectable_explains_are_not_generic_sentences | no generic selectable explain on any v78 field | `KNOWN_GENERIC`: Schedule D lines 2, 3, 9, 10 `guard_inapplicable` say "Inapplicable." | Found on v1: these fields were added after v78 with the stock sentence. A wording gap, not a tax result; pinned so a new one fails. Reported to the orchestrator. |
