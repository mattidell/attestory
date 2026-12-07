# Stage 2A-3 retarget ledger: core-a

Batch `core-a`. Schema-history tests that compared a removed schema version
with its successor are retired. What the current schema still checks stays,
pointed at `v1`. The ADR 0077 worksheet fixture loads citizens through
`tests.core_v1.content_path`.

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/derivation/test_adr0077_schema_versions.py::RuleArtifactV13::test_v13_copies_v12_otherwise | Compares removed rule-artifact schema files. | The current rule-artifact checks in the same class. |
| tests/derivation/test_adr0077_schema_versions.py::ArtifactPackageV35::test_v34_does_not_admit_v13 | A refusal only the removed package schema had. | `test_member_schema_must_be_admitted` (current package schema). |
| tests/derivation/test_adr0077_schema_versions.py::ArtifactPackageV35::test_v35_copies_v34_admissions | Compares removed package schema files. | Nothing needed (history). |
| tests/derivation/test_adr0077_schema_versions.py::DerivedEntryPinSuccessors::test_derived_finding_v3_copies_v2_otherwise | Compares removed derived-finding schema files. | `test_derived_origin_is_admitted`. |
| tests/derivation/test_adr0077_schema_versions.py::DerivedEntryPinSuccessors::test_derivation_record_v10_copies_v9_otherwise | Compares removed derivation-record schema files. | `test_derived_origin_is_admitted_on_a_record`. |
| tests/derivation/test_date_compare.py::DateCompareSchemaAdmission::test_v13_rejects_the_same_rule_body | A refusal only the removed rule schema had. | `test_v1_rule_with_date_compare_validates` (current rule schema). |
| tests/derivation/test_date_compare.py::DateCompareSchemaAdmission::test_artifact_package_v35_still_rejects_rule_artifact_v14 | A refusal only the removed package schema had. | `test_artifact_package_v1_admits_rule_artifact_v1`. |
| tests/derivation/test_artifact_package_v28.py::ArtifactPackageV28Schema::test_v26_still_rejects_a_v8_member | A refusal only the removed package schema had. | `test_committed_example_validates`. |
| tests/derivation/test_artifact_package_v28.py::ArtifactPackageV28Schema::test_v26_manifest_entry_unchanged_and_v28_published | Pins removed manifest entries. | Nothing needed (history). |
| tests/derivation/test_derivation_record_v9.py::DerivationRecordV9Schema::test_v8_manifest_entry_unchanged_and_v9_published | Pins removed manifest entries. | Nothing needed (history). |
| tests/derivation/test_derivation_record_v9.py::DerivationRecordV9Schema::test_v8_still_rejects_new_code_and_no_groups_form | A refusal only the removed record schema had. | `test_committed_over_allocation_instance_validates` and `test_committed_c0_instance_validates`. |
| tests/derivation/test_record_codes_v8.py::DerivationRecordV8Schema::test_v8_is_published_and_v7_bytes_are_untouched | Pins removed manifest entries. | Nothing needed (history). |
| tests/derivation/test_record_codes_v8.py::DerivationRecordV8Schema::test_v7_still_rejects_every_new_code | A refusal only the removed record schema had. | `test_v8_accepts_every_new_code`. |
| tests/derivation/test_rule_artifact_v6_schema.py::RuleArtifactV6Schema::test_v4_schema_bytes_unchanged | Pins the removed v4 schema. | The multiply and divide admission tests on the current schema. |
| tests/derivation/test_rule_artifact_v6_schema.py::RuleArtifactV6Schema::test_v6_manifest_entry_present_and_v4_entry_unchanged | Pins removed manifest entries. | Nothing needed (history). |
| tests/derivation/test_rule_artifact_v7_field_ref.py::RuleArtifactV7Schema::test_v6_still_rejects_any_field_key | A refusal only the removed rule schema had. | `test_committed_example_validates` and `test_v7_accepts_correct_and_misspelled_field_at_schema_layer`. |
| tests/derivation/test_rule_artifact_v7_field_ref.py::RuleArtifactV7Schema::test_v6_manifest_entry_unchanged_and_v7_published | Pins removed manifest entries. | Nothing needed (history). |
| tests/derivation/test_rule_artifact_v8_bound_sources.py::RuleArtifactV8Schema::test_v7_still_rejects_bound_sources | A refusal only the removed rule schema had. | `test_committed_example_validates` and `test_bound_sources_minimal_shape_validates`. |
| tests/derivation/test_rule_artifact_v8_bound_sources.py::RuleArtifactV8Schema::test_v7_manifest_entry_unchanged_and_v8_published | Pins removed manifest entries. | Nothing needed (history). |
| tests/derivation/test_rule_artifact_v17.py::test_v16_schema_bytes_and_expression_behavior_are_stable | Pins the removed v16 schema. | `test_block_without_declared_names_is_unchanged`. |
| tests/derivation/test_rule_artifact_v17.py::test_v16_rejects_the_v17_property | A refusal only the removed rule schema had. | `test_v17_accepts_only_nonempty_unique_declared_names`. |
| tests/test_blocked_cause_named_collect.py::test_core_v118_republishes_v117_members_unchanged | Compares removed cores v117 and v118. | Nothing needed (history). |
| tests/test_blocked_cause_named_collect.py::test_registry_v116_is_add_only_and_release_v116_moves_only_the_registry | Registry and release history. | Nothing needed (history). |
| tests/derivation/test_declarative_validation_runtime.py::AttachmentVersionDispatchTest::test_v7_is_unknown_and_fails_loud | Unknown-version KeyError dispatch is gone. `attachment-rule.v1` is the only attachment. | The remaining attachment checks in that class. |
| tests/derivation/test_declarative_validation_runtime.py::AttachmentVersionDispatchTest::test_v99_is_unknown_and_fails_loud | Same removed version dispatch. | Same. |
| tests/derivation/test_shared_key_count.py::SharedKeyCountValidation::test_v12_rule_and_v34_package_reject_the_operator | The current schemas accept the operator. | The acceptance tests in the same class. |
| tests/derivation/test_subject_relationship_declarations.py::RuleArtifactV11Schema::test_missing_subject_is_rejected | The current rule schema does not require `subject`. | `test_a_subject_rule_is_a_member_of_the_current_package_schema`. |
| tests/derivation/test_link_coverage_contract.py::LinkCoverageSchemaAndPackage::test_v30_package_rejects_the_same_rule | Both sides are `artifact-package.v1`, so the predecessor refusal cannot happen. | `test_v31_package_accepts_the_worked_example`. |
| tests/derivation/test_experimental_link_count.py::ExperimentalLinkCount::test_six_role_package_admits_and_enforces_dependencies (predecessor tail only) | The copied package was already `artifact-package.v1`, so `PACKAGE_SCHEMA_INVALID` cannot appear. | The same test's reader-role rejections. |
| tests/derivation/test_schema_version_dispatch_boundaries.py::PackageUnsupportedSemanticSchema::test_registry_unknown_schema_raises_registry_error | `validate_package` no longer raises `SchemaRegistryError` for an unknown schema. | `test_admitted_registry_recognized_member_is_exactly_unsupported`. |
| tests/derivation/test_schema_version_dispatch_boundaries.py::RegistryKnownUnhandledVersions::test_fact_type_v1_is_registry_known_and_semantically_unsupported | `fact-type.v1` is a current supported schema. | `test_selected_core_package_has_no_unsupported_members`. |
| tests/derivation/test_schema_version_dispatch_boundaries.py::RegistryKnownUnhandledVersions::test_source_closure_mapping_v1_is_registry_known_and_semantically_unsupported | `source-closure-mapping.v1` is a current supported schema. | `test_selected_core_package_has_no_unsupported_members`. |
| tests/derivation/test_schema_version_dispatch_boundaries.py::PresentationUnsupportedSuccessors::test_unknown_form_field_successor_fails_closed | The successor id is `form-field.v1`, the current schema. | `test_existing_field_model_remains_unchanged`. |
| tests/derivation/test_schema_version_dispatch_boundaries.py::PresentationUnsupportedSuccessors::test_unknown_attachment_successor_fails_closed | The successor id is `attachment-rule.v1`, the current schema. | `test_supported_attachment_rule_v6_model_includes_attachments_and_citation_groups`. |

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| test_adr0077_schema_versions.py::RuleArtifactV13::test_shared_key_count_is_valid_on_v13_and_rejected_on_v12 | `RuleArtifactV1::test_shared_key_count_is_valid` (class renamed off v13; predecessor rejection dropped). |
| test_adr0077_schema_versions.py::ArtifactPackageV35::test_v13_member_must_be_admitted | `ArtifactPackageV1::test_member_schema_must_be_admitted` (class renamed off v35; admitted schemas omit `rule-artifact.v1`). |
| test_adr0077_schema_versions.py::DerivedEntryPinSuccessors::test_derived_finding_v3_admits_derived_origin_and_v2_does_not | `test_derived_origin_is_admitted` (version `v1`; `inferred` still rejected). |
| test_adr0077_schema_versions.py::DerivedEntryPinSuccessors::test_derivation_record_v10_admits_derived_origin_and_v9_does_not | `test_derived_origin_is_admitted_on_a_record` (`inferred` still rejected). |
| test_artifact_package_v28.py::ArtifactPackageV28Schema::test_v8_member_requires_admitted_schemas_entry | `test_member_schema_must_be_admitted`. |
| test_rule_artifact_v17.py::test_v17_accepts_only_nonempty_unique_declared_names | Loads the current Schedule D line 3 rule through `content_path`. |
| test_date_compare.py::DateCompareSchemaAdmission::test_v13_content_is_unaffected_shared_key_count_still_validates | `test_shared_key_count_still_validates` (unlisted; the predecessor comment dropped). |
| test_date_compare.py::DateCompareSchemaAdmission::test_v14_rule_with_date_compare_validates | `test_v1_rule_with_date_compare_validates`. |
| test_date_compare.py::DateCompareSchemaAdmission::test_artifact_package_v36_admits_rule_artifact_v14 | `test_artifact_package_v1_admits_rule_artifact_v1`. |
| test_date_compare.py::DateComparePackageSchemaInheritance::test_v36_rejects_a_dangling_entrypoint_version_the_same_as_v35 | `test_v1_package_rejects_a_dangling_entrypoint_version` (duplicate v1 loop collapsed). |
| test_date_compare.py::DateComparePackageSchemaInheritance::test_v36_rejects_a_misplaced_linenote_the_same_as_v35 | `test_v1_package_rejects_a_misplaced_linenote` (duplicate v1 loop collapsed). |
| test_date_compare.py::DateCompareLiveCoordinator::test_v13_rule_body_is_unaffected_on_a_v13_surface | `test_numeric_compare_rule_body_is_unaffected`. |
| test_presence_selection_subject_reads.py::WorksheetValidates::test_the_track_1a4_declaration_validates_as_v13_in_a_v35_package | `test_the_track_1a4_declaration_validates_in_a_v1_package`. |
| test_subject_relationship_declarations.py::test_v11_rejected_as_member_of_v31_accepted_on_v32 | `test_a_subject_rule_is_a_member_of_the_current_package_schema` (accept on `artifact-package.v1`). |
| test_declarative_validation_runtime.py::test_unclosed_family_blocks_absent | Still asserts a block. The code is `SOURCE_SET_UNCLOSED` (`BLOCK_CLOSURE`). |
| test_schema_version_dispatch_boundaries.py::test_selected_core_package_has_no_unsupported_members | Loads `tests.core_v1.PACKAGE` (`package.core-calculations.v1.json`). |

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| test_adr0077_schema_versions.py basis on the predecessor schema | predecessor schema rejects `basis` | assertion dropped | The current rule schema admits `basis`. The four-group constraints stay. |
| test_adr0077_schema_versions.py selection with one path | rejected | assertion dropped | The current rule schema allows a selection of one path (`minItems` 1). Closed `mode` and `conflict` stay. |
| closure_backed_zero_1099int expected report | finding id `finding:derived:d42720a0eafd9096f5c8979c` | `finding:derived:93204ee4cc7889da0e74f4e8` | The subtotal rule's current bytes change the derived finding id. The published value stays 0. |
| link_coverage emission_only_names | `(LINKS,)` | `(LINKS, BOX1)` | A declared subject is an emission-only source. |
| link_coverage missing keys, keyless joined row | `link-coverage-keys-unavailable` | the finding id | A joined row with no keys is malformed and the block names it. A keyless reduction stays the sentinel. |
| link_coverage attempt outside dispatch | `blocked` / `link-coverage-scope-unbound` | `inapplicable`, nothing published | A subject rule is not evaluated on the scalar path. |
| link_coverage borrow-only joined row | `link-coverage-unjoinable` | `demo.finding.link.borrow-only` | The row lacks the subject's identity name, so it is malformed. It still blocks before the default. |
| test_sli_relationship_recording.py uncertain inclusion | `statement_fact_id` `""` | `None` | Bundle v2 treats a string as an identified statement. `None` is unidentified, so inclusion still creates no membership. |

## Continuation (derivation schema copies)

No tests retired in this slice. Loaded example copies (not the shared JSON) now carry the v1 fields the schemas require: rule `pins`, package `admitted_schemas` / bindings / entrypoints / obligations / checksum and member `schema`, input-pin `origin`, and `finding_id` / `act_id` / `symbol` on a published disposition.

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| test_language_schemas.py round minimal and `test_round_without_stage_rejected` | round requires `stage`; mode may be `"half_up"` | mode is an expression ref; a round that still carries `stage` is rejected | `rule-artifact.v1` round has no `stage` and does not accept a string mode. |
| test_explanation_cli.py goldens | raw finding ids | comparison scrubs `finding:derived:<hex>` | Input pins now include origin, so the content-addressed id changed. Amounts 42000 and 1559 stay. |
| test_explanation_graph.py later collect | publication version `v2`, mismatch `v1` | publication `v1`, mismatch `v2` | A derived finding's version is `v1`. The later collect still keeps that exact version, and a different version is still refused. |
| test_explanation_graph.py historical saved graph | sha256 `cdeab129…` | `061e89734258a309a1cea2de533ff593a6ee336df1b885ea1a0330aefe3ba0bc` | Digest of the committed `presentation-model.v2.json`. The validator still refuses that snapshot. |
| test_portability.py attachment copies | `rows` on the attachment | `rows` lifted into `row_sets` | `attempt_attachment` reads `row_sets`. Both schedulers still agree: published, `ITEMIZATION_TIE_OUT_VIOLATION`, `DEPENDENCY_ABSENT`. |
| test_runner.py record gate | top-level `published` | published dispositions | The current record puts publications on dispositions. The same two symbols are asserted. |

## Continuation (attachment, worksheet, package, tax tracks)

`tests/derivation/adr0077_worksheet_fixture.py` loads the current SLI worksheet through `content_path`, re-ids that citizen, and adds synthetic publishers for the current subject reads. It does not add a `value` tree.

### Retired

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/derivation/test_attachment_rule_v11.py::AdmissionAndPresentation::test_v29_package_is_schema_validated_and_admits_v11 | A removed package revision admitting attachment-rule v11. | The positive payload validates as `attachment-rule.v1`. |
| tests/derivation/test_adr0077_derived_pins_and_closure.py::DerivedPinRecords::test_a_run_with_a_derived_entry_pin_closes_on_v10 | Derivation-record v9/v10 coexistence. | Nothing needed (history). Current records are v1. |
| tests/derivation/test_adr0077_derived_pins_and_closure.py::DerivedPinRecords::test_a_run_without_one_stays_on_v9 | Same. | Nothing needed (history). |
| tests/derivation/test_adr0077_derived_pins_and_closure.py::DerivedPinRecords::test_the_published_v9_and_v2_schemas_reject_a_derived_origin | Removed derived-finding v2. | `test_derived_origin_is_admitted` in `test_adr0077_schema_versions.py`. |
| tests/derivation/test_presence_selection_subject_reads.py::TrackOneA4Cases::test_old_only_publishes_2500_pinning_five_derived_entries | The current worksheet has no old/new value-tree paths. | `test_closed_empty_publishes_zero_with_no_derived_pin` and the combined-path block tests. |
| tests/derivation/test_presence_selection_subject_reads.py::TrackOneA4Cases::test_new_only_publishes_2500_while_the_inactive_path_is_blocked | Same removed shape. | Same. |
| tests/derivation/test_presence_selection_subject_reads.py::SelectedPathEntries::test_a_blocked_statement_on_the_selected_path_refuses_and_names_it | Statement-entry reads of the removed value tree. | The combined path names the five effective scope symbols (`test_nonempty_neither_blocks_naming_the_statements`). |
| tests/derivation/test_presence_selection_subject_reads.py::SelectedPathEntries::test_a_statement_with_no_result_refuses_and_names_it | Same. | Same. |
| tests/derivation/test_presence_selection_subject_reads.py::SelectedPathEntries::test_two_supported_statements_publish_with_both_entries_pinned | Same. | Same. |
| tests/derivation/test_presence_selection_subject_reads.py::SelectedPathEntries::test_a_not_supported_entry_reads_and_the_worksheet_refuses_on_its_own_value | Same. | Same. |
| tests/test_attachment_rule_v6.py::AttachmentRuleV6Schema::test_v11_package_admits_v6_fixture | Checksum of a removed package. | `test_v6_fixture_remains_valid` on an in-memory v1 copy. |
| tests/test_attachment_rule_v6.py::AttachmentRuleV6Schema::test_v12_package_admits_v6_fixture | Same. | Same. |
| tests/source_completeness/test_exact_family_version.py::ExactFamilyVersionAuthorityTests::test_v2_mapping_with_only_v1_chain_gets_no_v2_closure_admission | Dual-version coexistence. The tree has one family version. | `test_unadopted_version_does_not_authorize_the_current_mapping`. |
| tests/source_completeness/test_exact_family_version.py::ExactFamilyVersionAuthorityTests::test_dual_version_chains_containment_refusal | Same. | `test_multiple_scopes_for_the_current_version_refuses`. |
| tests/source_completeness/test_exact_family_version.py::ExactFamilyVersionAuthorityTests::test_real_coordinator_v1_only_vs_fresh_v2_empty_authority | Contrast of two removed cores. | `test_coverage_follows_the_current_version`. |
| tests/source_completeness/test_exact_family_version.py::ExactFamilyVersionAuthorityTests::test_coverage_parity_and_succession | The v1-chain half is history. | `test_coverage_follows_the_current_version`. |
| tests/source_completeness/test_exact_family_version.py::ExactFamilyVersionAuthorityTests::test_unadopted_version_and_scope_isolation | Same. | `test_unadopted_version_does_not_authorize_the_current_mapping`. |
| tests/source_completeness/test_exact_family_version.py::ExactFamilyVersionAuthorityTests::test_malformed_and_duplicate_mapping_refusal | Same. | `test_malformed_mapping_versions_are_refused`. |
| tests/source_completeness/test_exact_family_version.py::ExactFamilyVersionAuthorityTests::test_multiple_scopes_for_same_version_refuses | Same. | `test_multiple_scopes_for_the_current_version_refuses`. |
| tests/tax/test_track3_line1a_rule.py::PackageClosure::test_package_closes_with_only_existing_machinery_members | The first-slice package had one member. | `test_current_package_owns_the_line1a_symbol`. |
| tests/tax/test_track3_line1a_rule.py::PackageClosure::test_package_carries_exactly_the_line1a_rule_no_downstream_line | The current core includes the rest of the return by design. | The reference outputs. |
| tests/tax/test_track3_line1a_rule.py::DeriveCliGoldens::test_json_report_matches_golden_for_every_scenario | Byte-compare of a removed core's CLI report. Amounts were already equal. | `test_two_slip_report_shows_the_aggregated_total`. |
| tests/tax/test_track3_line1a_rule.py::DeriveCliGoldens::test_human_report_matches_golden_for_every_scenario | Same. | Same. |
| tests/tax/test_track6_integration.py::Track6IntegrationScenarios::test_cli_reports_match_committed_goldens | Byte-compare of removed CLI reports. | The v1 scenario tests in the same file. |
| tests/tax/test_track6_integration.py::Track6IntegrationScenarios::test_all_scenarios_have_forward_reference_parity | Fixture runner against the removed unversioned package. | `tests/tax/test_track3_line1a_rule.py` forward/reference tests. |
| tests/tax/test_track6_integration.py::Track6IntegrationScenarios::test_scenarios_cover_the_declared_lifecycle_outcomes | Old figures (standard 19000, tax 3968) from the pre-parameter core. | The v1 scenario tests below. |
| tests/tax/test_track6_integration.py::Track6IntegrationScenarios::test_acm_a1_projects_only_adopted_members | The fixture CLI on an unpinned rule. | `test_an_unpinned_rule_is_not_a_package_member`. |
| tests/test_all_questions_at_once.py::test_question_rounds_match_the_prototype | Compared removed cores v75 and v76, including per-field wash-sale questions the current core replaced with one closure question. | `test_later_ref_is_recorded_only_when_a_compared_set_has_a_member` and `test_mixed_closure_row_names_the_family_and_the_later_ref`. |
| tests/test_chrome_test_resources.py::test_two_real_correction_scenarios_share_one_browser | The saved presentation path is `None` on scenarios that pin a removed core. | `test_python_and_node_share_startup_slot` and the owner/protocol tests. |

### Expected values

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| attachment-rule example schema | `attachment-rule.v11` | `attachment-rule.v1` | That is the only attachment-rule schema. |
| both worksheet paths active | old token | `DEPENDENCY_INVALID`, missing `[sli-worksheet-inert-path-conflict]` | The current selection is combined versus inert. Input pins are the box finding and the inert finding. |
| nonempty neither | named statement fact ids | `DEPENDENCY_ABSENT` naming the five effective scope symbols | The combined path activates on any box 1 and requires those effective answers. |
| MFS before statement reads | no effective facts | the five effective facts answered `yes`; code stays `SLI_MFS_INELIGIBLE` | The path can reach filing status. Statement reads stay unpinned. |
| package containment bad op | `multiply` | `not-an-operation` | `multiply` is a legal operation on the current rule schema. |
| track 2 line 2b | old composition | taxable interest and rounded line 2b `65` | 10 + 20 + 30 + 5 on the current families. An unclosed non-form family leaves the total unpublished. |
| single wages 50,000 | standard `15000` | standard and line 12e `15750`, taxable `34250`, tax `3875` | Reference `demo/coverage/wages-50000`. The $15,000 figure is the original 2025 standard deduction before OBBBA. |
| joint, spouse 65 or older, wages 50,000 | old standard | standard and line 12e `33100`, Schedule 1-A `6000`, taxable `10900`, tax `1093` | Age chart (31,500 + 1,600) plus the senior deduction. Spouse valid-SSN is `yes`, which line 36b requires. |
| single, 65 or older and blind, wages 50,000 | old standard | standard and line 12e `19750`, Schedule 1-A `6000`, taxable `24250`, tax `2675` | Age chart (15,750 + 4,000) plus the senior deduction. Taxpayer valid-SSN is `yes`. |
| itemized, wages 120,000, Form 1098 24,000 | old line 12 | standard `15750`, line 12e `24000`, taxable `96000`, tax `16040` | Reference `demo/coverage/mortgage-24000`. |
| wages 120,000 | old bracket | taxable `104250`, tax `17867` | Reference `demo/coverage/wages-120000`. |
| unclosed interest | older block code | non-form subtotal `SOURCE_SET_UNCLOSED`; line 2b blocked | Current closure code. |
| source-amount exposure | included bond premium and workers-comp box 3 | those two ids dropped | They are gone from content. The remaining five unfenced `source_amount` ids stay. |

## Continuation (blocked causes, box 7 wording, capture once)

The live files that used `tools.recorded_replay.saved_output` or the sale
audit harness (its bundle files are gone) now build synthetic returns on
`tests.helpers.current_core_upgrade.base_return()`, finish them through
`_finish` in `tests/test_refund_or_amount_owed_track1.py`, and call
`live_coordinate_run` on core v1. Old-core versus new-core comparisons become
direct assertions on the v1 result.

### Retired

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_blocked_cause_decided_collect.py::test_successor_publication_inherits_admissions | Compared package, registry and release bytes of removed cores v120 to v122. | Nothing needed (history). |
| tests/test_blocked_cause_decided_live.py::test_live_controls_fail_with_v120_in_place_of_v121 | Proved the controls fail on removed core v120. | The four v1 tests in the same file assert the causes directly. |
| tests/test_blocked_names_question_v89.py (whole file: `test_track0_authority_matrix_late_and_surface_on_v89`, `test_named_cases_reach_instruction_hand_values`, `test_v82_recorded_line16_and_below_name_their_questions`) | Built on the sale audit harness and removed cores v87 to v89; the harness reads bundle files the squash removed. | `tests/test_blocked_cause_named_live.py`, `tests/test_capture_once_inventory_v114_live.py` and `tests/test_box7_reason_polish_live.py` (blocked lines name their questions on v1); tax figures by the reference outputs. |
| tests/test_blocked_names_question_v89_recorded.py (whole file: `test_recorded_v83_numbers_on_v89`) | A migration check: v83 recorded numbers replayed on v89. | The reference outputs. |
| tests/test_box7_reason_polish_package.py::test_each_v3_check_changes_only_version_and_wording | Diffed removed v2 and v3 check files. | `test_named_line_wording` in `tests/test_box7_reason_polish_live.py` asserts the current wording. |
| tests/test_box7_reason_polish_package.py::test_core_v125_pins_those_checks_and_keeps_the_rest | Diffed removed packages v124 and v125. | Nothing needed (history). |
| tests/test_box7_reason_polish_package.py::test_registry_and_release_v123_append_the_successor | Removed registry and release files. | Nothing needed (history). |
| tests/test_capture_once_inventory_v114_live.py::test_published_successor_matches_pinned_line25b_provenance_and_lifecycle_controls | Replayed committed v114 controls through the evidence probe on removed cores. | Direct v1 controls in the same file: `test_residual_box4_amount_only_inference_precedence_and_correction` (silent, amount-only inference & pins, zero-only, explicit-no precedence, correction to zero), `test_residual_box4_retraction_displaces_derived_findings_within_one_history` (single-history retraction & `workspace_currency` displacement), and `test_statement_box4_and_residual_box4_stay_separate`. |

### Renamed

| Was | Now | Why |
| --- | --- | --- |
| tests/test_box7_reason_polish_package.py::test_group_key_is_the_declared_checks_from_v125 | `test_group_key_is_the_declared_checks` | Asserts the key on `v1`; the v124 negative case was history. |
| tests/test_box7_reason_polish_live.py::test_named_line_wording_fails_on_v124 | `test_named_line_wording` | Asserts the current wording on v1; no v124 run. |

### Expected values

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| tests/derivation/test_blocked_code_coverage.py::test_every_recorded_code_is_found_by_the_scan | `RECORD_CODES - emitted == []` | `["MULTIPLE_F1098_OUT_OF_SCOPE", "VALUE_INVALID"]` | Both stay in the record enum (`packages/derivation/runner.py`, `derivation-record.v1`) so older records validate. No current content or engine source emits them; the content that did was removed by the squash (mortgage rules now block with `DEPENDENCY_ABSENT` or `DEPENDENCY_INVALID`). |
| tests/test_blocked_cause_decided_live.py, tests/test_blocked_cause_named_live.py | missing lists equal to the v120 list plus the new causes | the causes are a subset of the v1 missing list | No v120 baseline exists; the invariant is that the cause is named. |
| tests/test_blocked_cause_decided_collect.py::test_line10_only_names_causes_reached_in_every_absence_completion | one unemployment `source_set` | every `require_closed` set in the guard; the Form 1099-K family left open | The current line 10 guard closes several families. |
| tests/test_blocked_cause_decided_collect.py selection cases | no `reads_subject_results` | `"reads_subject_results": []` | The squash tells a subject-reading selection by that key, not by a schema version. |
| tests/test_capture_once_inventory_v114_live.py | before/after equality on v113 and v114 | line 25b blocked naming the presence question; 200 + 125 = `325` published; statement question asked when the statement amount is missing | The same three outcomes, asserted on v1. 325 matches the v125 reference behaviour. |

### Fast lane

`tests/test_attachment_rule_v2.py::StructuralAdmission` `test_k1_n7_*`,
`test_k1_n8_*` and `test_k1_n9_*` validate the whole v1 core package (about
1,250 citizens, tens of seconds of schema validation). They are marked
`@pytest.mark.live` with that reason.

## Continuation (broad answers prove)

`tests/test_broad_answers_prove_v115_live.py` builds its returns with the
shared builders (`tests/test_derived_answers.py`,
`tests/helpers/current_core_returns.py`,
`tests/test_other_dependents_credit_track1.py`) and runs them on v1. It no
longer loads the removed-core probe. `ccr._record_members` reads
`tests.test_collect_closure._package_index`, which still loads a removed
package; this file patches that one function, for the duration of its own
template builds only, with an index of the current package. No shared file is
edited.

### Retired

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_broad_answers_prove_v115_live.py::test_every_applied_narrow_is_covered | Checked the test's key list against the removed-core probe. | Nothing needed. |
| tests/test_broad_answers_prove_v115_live.py::test_published_successor_reproduces_pinned_provenance | Replayed every probe case on v115 and compared it to committed v115 provenance and to v114. | Direct v1 tests in the same file: `test_broad_answer_precedence_proof_pins_and_lifecycle_multi_source`, `test_broad_answer_no_proving_value_provenance_and_lifecycle` (explicit-answer precedence, exact proof pins including short-circuit order, correction, and retraction), `test_grouped_sli_question_keeps_both_unanswered_members`, `test_part_ii_b_line_22_reads_the_settled_line_15`, and the territorial tests. |
| tests/test_broad_answers_prove_v115_live.py::test_resolving_adopted_v115_history_keeps_saved_results | Resolved a v115 adoption over v114 and v113 histories. | Nothing needed (history). |
| tests/test_broad_answers_prove_v115_live.py::test_pinned_provenance_holds_the_contracts | Checked the committed v115 replay controls file. | Nothing needed (history). |

### Added

- `test_broad_answer_precedence_proof_pins_and_lifecycle_multi_source` and
  `test_broad_answer_no_proving_value_provenance_and_lifecycle` in
  `tests/test_broad_answers_prove_v115_live.py`: direct v1 checks for
  explicit-answer precedence, exact proof pins (single- and multi-source
  short-circuit order, `"yes"`- and `"no"`-proving sources), correction, and
  retraction.
- `test_answered_exclusion_publishes_schedule_8812_magi` (ctc, odc): the
  territorial returns publish Schedule 8812 lines 2d and 3 once the child tax
  credit exclusion is answered, so the territorial test's blocked lines are
  caused by that missing answer and not by an incomplete return.
- `test_residual_box4_amount_only_inference_precedence_and_correction` and
  `test_residual_box4_retraction_displaces_derived_findings_within_one_history`
  in `tests/test_capture_once_inventory_v114_live.py`: direct v1 checks for
  residual Form 1099-B box 4 amount-only inference, exact pins, explicit-no
  precedence, correction to zero, and single-history retraction displacement.

### Expected values

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| test_grouped_sli_question_keeps_both_unanswered_members | the v115 page equals the v114 page minus the Form 2555 member | every asking field names exactly the Form 4563 and Puerto Rico members | No v114 baseline; same invariant stated directly. |
| test_territorial_absence_leaves_schedule_8812_magi_unpublished | lines 2d and 3 absent from the findings | the line 2d and line 3 rules are `blocked` in the record | The v1 record carries publications on dispositions. |
