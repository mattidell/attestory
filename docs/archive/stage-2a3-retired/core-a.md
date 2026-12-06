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
| tests/derivation/test_date_compare.py::DateCompareSchemaAdmission::test_v13_rejects_the_same_rule_body | A refusal only the removed rule schema had. | `test_v14_rule_with_date_compare_validates` (current rule schema). |
| tests/derivation/test_date_compare.py::DateCompareSchemaAdmission::test_artifact_package_v35_still_rejects_rule_artifact_v14 | A refusal only the removed package schema had. | `test_artifact_package_v36_admits_rule_artifact_v14`. |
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

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| test_adr0077_schema_versions.py::RuleArtifactV13::test_shared_key_count_is_valid_on_v13_and_rejected_on_v12 | `test_shared_key_count_is_valid` (the predecessor rejection dropped). |
| test_adr0077_schema_versions.py::ArtifactPackageV35::test_v13_member_must_be_admitted | `test_member_schema_must_be_admitted` (admitted schemas omit `rule-artifact.v1`). |
| test_adr0077_schema_versions.py::DerivedEntryPinSuccessors::test_derived_finding_v3_admits_derived_origin_and_v2_does_not | `test_derived_origin_is_admitted` (version `v1`; `inferred` still rejected). |
| test_adr0077_schema_versions.py::DerivedEntryPinSuccessors::test_derivation_record_v10_admits_derived_origin_and_v9_does_not | `test_derived_origin_is_admitted_on_a_record` (`inferred` still rejected). |
| test_artifact_package_v28.py::ArtifactPackageV28Schema::test_v8_member_requires_admitted_schemas_entry | `test_member_schema_must_be_admitted`. |
| test_rule_artifact_v17.py::test_v17_accepts_only_nonempty_unique_declared_names | Loads the current Schedule D line 3 rule through `content_path`. |
| test_date_compare.py::DateCompareSchemaAdmission::test_v13_content_is_unaffected_shared_key_count_still_validates | `test_shared_key_count_still_validates` (unlisted; the predecessor comment dropped). |

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| test_adr0077_schema_versions.py basis on the predecessor schema | predecessor schema rejects `basis` | assertion dropped | The current rule schema admits `basis`. The four-group constraints stay. |
| test_adr0077_schema_versions.py selection with one path | rejected | assertion dropped | The current rule schema allows a selection of one path (`minItems` 1). Closed `mode` and `conflict` stay. |
| closure_backed_zero_1099int expected report | finding id `finding:derived:d42720a0eafd9096f5c8979c` | `finding:derived:93204ee4cc7889da0e74f4e8` | The subtotal rule's current bytes change the derived finding id. The published value stays 0. |
