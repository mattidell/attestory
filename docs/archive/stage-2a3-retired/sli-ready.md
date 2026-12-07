# Stage 2A-3 retarget ledger: sli-ready

Batch `sli-ready` (15 non-deferred files from `docs/plans/stage-2a3/batches/sli.txt`).
Tests were retargeted onto core `v1` (`tests/core_v1.py`, `rule-artifact.v1`,
`artifact-package.v1`) and the current `rule.sli-worksheet.v7.json` /
`sli-relationship-source.bundle.v2.json` content. `test_sli_track8_relationship_evidence._track6b_generator()`
wraps the disposable Track 6b reader onto a core `v1` surface so `track8` through
`track13` run directly against core `v1` without modifying deferred files.

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_f1098e_student_loan_interest_track8_explanation.py::ExplanationCliGoldens::test_json_report_matches_golden | Byte-compare against removed-core `v33` committed golden (`packages/sample_data/f1098e_student_loan_interest_track6/explanation/report.json`). | `ExplanationChainOnV1::test_report_recurses_through_the_route_own_pin_chain` walks the live core `v1` AGI -> line 26 -> line 21 -> line 1 subtotal + parameters pin chain directly. |
| tests/test_f1098e_student_loan_interest_track8_explanation.py::ExplanationCliGoldens::test_human_report_matches_golden | Byte-compare against removed-core `v33` committed golden (`report.txt`). | Same (`ExplanationChainOnV1::test_report_recurses_through_the_route_own_pin_chain`). |
| tests/test_sli_track3_recorder_facts.py::RelationshipBundleV2::test_v1_bytes_unchanged_and_v2_carries_v1_fact_types_unchanged | Hashed the removed `sli-relationship-source.bundle.json` (v1) file on disk and compared it to `v2`. | `test_v2_declares_each_new_fact_with_its_keys_and_values` and `test_one_hand_written_payload_instance_per_new_fact_is_admitted` check the current `v2` bundle; the other four v1-to-v2 migration/compatibility tests stay active using an in-memory 3-type v1 subset of `v2`. |

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| test_f1098e_student_loan_interest_track8_explanation.py::ExplanationCliGoldens::test_report_recurses_through_the_route_own_pin_chain | `ExplanationChainOnV1::test_report_recurses_through_the_route_own_pin_chain` (live core `v1` run). |
| test_f1098e_student_loan_interest_track8_presentation.py::ProductionShapedGoldens::test_regeneration_is_deterministic_and_matches_committed_goldens | `ProductionShapedPresentation::test_regeneration_is_deterministic_and_validates` (removed-core `v33` golden byte-compare dropped; live determinism and `validate_presentation_model` kept on core `v1`). |
| test_f1098e_student_loan_interest_track8_presentation.py::ProductionShapedGoldens::test_every_model_binds_all_four_form_field_symbols_exactly_once | `ProductionShapedPresentation::test_every_model_binds_all_four_form_field_symbols_exactly_once` (on core `v1`). |
| test_sli_track4_validation_repair.py::V39NomineeCrossChecks::test_published_v39_validates | `CoreNomineeCrossChecks::test_published_v1_validates`. |
| test_sli_track4_validation_repair.py::V39NomineeCrossChecks::test_v39_rejects_split_attachment_and_line2b_pins | `CoreNomineeCrossChecks::test_v1_rejects_split_attachment_and_line2b_pins`. |
| test_sli_track4_validation_repair.py::V39NomineeCrossChecks::test_v39_rejects_divergent_schedule_b_and_line2b_nominee_symbols | `CoreNomineeCrossChecks::test_v1_rejects_divergent_schedule_b_and_line2b_nominee_symbols`. |
| test_sli_track4_validation_repair.py::V39NomineeCrossChecks::test_a_later_version_is_checked_without_another_edit | `CoreNomineeCrossChecks::test_a_later_version_is_checked_without_another_edit` (mutates `v1` to `v2`). |
| test_sli_track4_validation_repair.py::V35EntrypointPins::test_v35_rejects_a_stale_entrypoint_version | `PackageEntrypointPins::test_v1_rejects_a_stale_entrypoint_version`. |
| test_sli_track4_validation_repair.py::V35EntrypointPins::test_v35_rejects_a_dangling_entrypoint | `PackageEntrypointPins::test_v1_rejects_a_dangling_entrypoint`. |

## Expected values and assertions changed

No tax figures changed (below-floor SLI deduction stays `2500`, AGI `47500`, phaseout deduction `1334`, above-ceiling and legal-zero `0`).

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| tests/test_sli_bare_statement_selection_probe.py::BareStatementSelectionProbe::test_07_unjoinable_and_keyless_do_not_publish | `missing == (LINK_COVERAGE_UNJOINABLE,)` | `missing == (unjoinable.finding_id,)` | Current `link_coverage` on `rule-artifact.v1` names the malformed joined finding id when a joined row lacks the subject's identity keys; keyless subject still reports `LINK_COVERAGE_KEYS_UNAVAILABLE`. |
| tests/test_sli_worksheet_line21_track3.py::BlockingDispositions::test_missing_eligibility_component_blocks_dependency_absent | `tax.us.2025.sli-scope.no-form-2555` in `blocked["missing"]` | `tax.us.2025.sli-scope.no-form-2555-effective` in `blocked["missing"]` | Current `rule.sli-worksheet.v7.json` reads the broad-answer `-effective` symbol for Form 2555. |
| tests/test_sli_worksheet_line21_track3.py (synthetic stand-in + closure test) | Production `rule.sli-statement-combined-standing` (removed-core input set) and `test_unclosed_family_blocks_on_closure` without all 22 conditional answers | Test-local `_combined_standing_rule` stand-in; `test_unclosed_family_blocks_on_closure` supplies all 22 conditional answers | Production `rule.sli-statement-combined-standing` now requires 17 inputs; the stand-in keeps the universal-violation check on the real answer-status rules while isolating the worksheet block on the missing closure alone. |
| tests/test_sli_track10_saved_account_evidence.py::SavedAccountEvidence::test_differing_values_block_required_consumer_with_recorded_missing_inputs | `unresolved_support` pin ids equal to `{"demo.ug.wlt.h0", "demo.ug.wst.h0"}` | All `unresolved_support` entries belong to `.member-validation` rules with family-horizon pin IDs, including `f1099b.covered-w-lt.member-validation` and `f1099b.covered-w-st.member-validation` | Core `v1` carries additional Form 1099-B/Form 8949 synthesized `member-validation` horizon rules beyond `v33`'s two covered-wash families. |
| tests/test_sli_track10_saved_account_evidence.py::SavedAccountEvidence::test_actual_coordinator_publications_reopen_with_exact_source_support | Exact set of 4 entries with `v33` derived finding hex IDs and `demo.ug.wlt.h0`/`demo.ug.wst.h0` | Non-empty `unresolved_support` where every entry is a `.member-validation` family-horizon pin (pin id in run's family horizons) and both `publication` and `disposition` owners appear for `f1099b.covered-w-lt.member-validation` and `f1099b.covered-w-st.member-validation` | Same: core `v1` adds synthesized `member-validation` horizon rules and produces core `v1` derived finding IDs/horizons; none of the Track 8/Track 10 statement or relationship rules are unresolved. |
