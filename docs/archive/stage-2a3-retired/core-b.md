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

## Retargeted

| Listed test | Now |
| --- | --- |
| test_content_rule_files_stay_within_their_caps | The worksheet set drops the removed unversioned line 6 and line 13 files. The earned-income extra file is `rule.form1040-lines28-31.v2.json`. Caps unchanged. |
| test_published_v96_with_line_2b_field_v7_is_accepted | `test_current_package_with_line_2b_field_v7_is_accepted` |
| test_v96_with_line_2b_field_v6_is_rejected | `test_current_package_with_line_2b_field_v6_is_rejected` |
| test_v3_counts_the_linked_imperative_and_not_the_unlinked_question_mark, test_v3_without_links_asks_nothing, test_clean_is_applied_to_each_question | Pass `presentation-model.v3`, the version string the probe still treats as linked. The published schema id is `presentation-model.v1`, which this probe still treats as unlinked (`test_pre_v3_falls_back_to_the_question_mark`). |
| tests/test_form1040_line10_11_track5.py | Loads the current line 10, line 11 and line 15 rules through `content_path`. The nine cases still publish 1000, 0, 49000, 72345, 34400 and the zero clamp. |

## Expected values changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| test_current_package_with_line_2b_field_v6_is_rejected | codes == [NOMINEE_RETURN_SUCCESSOR_GRAPH_MIXED] | that code is present, and MEMBER_ABSENT is present | The form-field v6 file was removed, so a pin at v6 is also an absent member. The graph check still fires. |
| test_member_edit_refusals_with_synthetic_inputs, second edit | replacement schema `rule-artifact.v1` (was v16 before the squash) | schema `fact-type.v1` | After the squash both sides were `rule-artifact.v1`, so the edit was a legal successor and then crashed on a missing `entrypoints` key. A different schema family is still refused. |
