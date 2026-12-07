# Stage 2A-3 retarget ledger: income-a

Batch `income-a`: the first twenty non-deferred files of
`docs/plans/stage-2a3/batches/income.txt`. Tests that still hold on the
current core read it through `tests/core_v1.py`. The reference outputs
(`tests/test_reference_outputs.py`) are the oracle for a full return.

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/derivation/test_bounded_nominee_selection_contract.py::test_predecessor_schemas_reject_the_additive_v9_shapes | Checked that rule-artifact v8 and artifact-package v29 reject the v9 shapes. The squash left one version of each schema. | `test_positive_schemas_package_and_corpus_validate` validates the shapes on the current schemas. |
| tests/derivation/test_nominee_package_v36.py::test_v35_bytes_and_catalog_checksum_untouched | Byte pin of removed package v35 and registry v31. | Nothing needed. |
| tests/derivation/test_nominee_package_v36.py::test_v36_does_not_claim_line2b_or_schedule_b_completeness | A v36-only property. Later cores route the derived reduction into line 2b (`rule.form1040-line2b` v8) and the Schedule B attachment (v7) on purpose. | `tests/derivation/test_bounded_nominee_selection_contract.py` (the line 2b selection); the reference outputs. |
| tests/derivation/test_nominee_package_v36.py::test_v36_keeps_line2b_v6_and_legacy_nominee_subtotal_v1 | Member version pins of removed v35 and v36. | Nothing needed. |
| packages/sample_data/core_tax_conditions/negatives/bundle.v2.unversioned-member.json (a case of `test_isolated_negative_instances_reject`) | The squash wrote `"version": "v1"` into its one member, removing the defect; and `bundle.v1` accepts an unversioned member by design ("one that names none is version v1"). | Nothing needed. |
| packages/sample_data/core_tax_conditions/negatives/operation-semantics.v2.categorical-fallback.json | `operation-semantics.v1` has no `categorical_compare` operation (round, range_lookup, bracket_fold only). | `operation-semantics.v1.round-without-unit.json`, a single-defect negative on a current operation. |
| tests/test_dsbs_t1_schema_citizens.py::AttachmentCitizenSurface::test_completeness_value_read_before_presence_is_unrepresentable (and its negative `attachment-rule.v1.value-before-presence.json`) | `attachment-rule.v1` admits a `value` completeness check with `equals` by design (the completeness-value layout). The negative was rejected only for spelling `value_equals`. | `tests/test_attachment_rule_v4_completeness_value.py`. |
| tests/test_dsbs_t1_schema_citizens.py::AdmissionGuards::test_collect_against_an_undeclared_source_set_is_rejected, ::test_collect_of_a_non_member_fact_type_is_rejected | The collect-target half of the ADR-0035 guard (`COLLECT_TARGET_NOT_FAMILY`) bound only package schemas in `PACKAGE_UNIVERSE_GUARD_SCHEMAS`. The v125 package (`artifact-package.v48`) was not one, so the squash removed the guard. | The universe half (`RECORDED_NON_COMPOSABLE_INPUT`) and the attachment answer guards stay tested in the same class. |
| tests/test_dsbs_t1_schema_citizens.py::AdmissionGuards::test_published_pre_adr_0035_package_generations_stay_exempt (unlisted) | Asserted that pre-ADR-0035 package generations skip a guard that no longer exists; vacuous after the squash. | Nothing needed. |

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| tests/derivation/test_bounded_nominee_selection_contract.py (eight tests) | Pass once the contract example package lists `rule-artifact.v1` once. The squash had renamed both v8 and v9 to v1, leaving a duplicate in `admitted_schemas`; the example (`packages/sample_data/derivation/examples/artifact-package.v30.nominee-contract.positive.json`, read only by this test) is deduplicated and its checksum recomputed (it was already stale). |
| ...::test_positive_schemas_manifest_package_and_corpus_validate | `test_positive_schemas_package_and_corpus_validate`: the pre-squash manifest checksum pins are dropped. |
| tests/derivation/test_nominee_bound_sources_integrity.py::test_kill_4_authorization_closure_on_the_real_v36_package | `test_kill_4_authorization_closure_on_the_current_package` on `core_v1.package()`. |
| tests/derivation/test_nominee_package_v36.py | Renamed `tests/derivation/test_nominee_package.py`, class `NomineePackage`. The member, entrypoint and no-source-family checks read `core_v1.package()`; `test_v36_is_artifact_package_v28_with_v8_admission` is `test_current_package_is_a_checksummed_artifact_package`. |
| tests/source_completeness/test_track4_interest_content.py rule tests | Read the B1 subtotal rule through `core_v1.load_content` (now `rule.f1099int-b1-subtotal.v3.json`); it still audits and publishes only the B1 subtotal. |
| ...::PackageClosure::test_interest_package_closes_and_owns_its_symbol | `test_the_core_package_owns_the_b1_subtotal_through_its_rule`. `package.interest-slice.json` is gone. Validating the whole core takes about 50 s and every live run does it, so the test checks the ownership claim: exactly one core member publishes `interest.b1-subtotal`, and it is the rule. |
| ...::ScenarioRuns::test_cli_goldens_are_stable | The three `packages/sample_data/tax/scenarios/*/expected/report.txt` goldens are regenerated. Only the derived finding ids changed (the finding schema is v1 now); the values 120, 155 and 0 are unchanged. |
| tests/source_completeness/test_track1_contract_schemas.py | The source-authority mapping example and its two pair negatives take the current mapping shape: pinned `member_fact_type` and `closure_fact_type`, and the required `closure_question`. The example still pairs with its family; the negatives are still refused for their own defect (narrow-subtotal substitution, claim/predicate mismatch). |
| tests/tax/test_track1_vocabulary.py | `packages/sample_data/tax/examples/form-field.demo.json` takes the current shape: a `citation` pin instead of `citation_ref`, and blocked `codes`. |
| tests/test_core_tax_conditions_track1_contract_schemas.py | Examples `npe-walk.v1.json` (root id plus `nodes` and `explanation_graph`), `operation-semantics.v2.json` (a `round` operation) and `source-closure-mapping.v2.json` (with `closure_question`) take current shapes. Negatives keep one defect each: `npe-walk.v1.singular-rule-reference.json` in the node map, and `source-closure-mapping.v2.bare-fact-id.json` gains its question so the bare id is the only defect. The registry-immutability cases mutate `fact-type.v1`, `rule-artifact.v1` and `form-field.v1`. |
| tests/test_dsbs_t1_schema_citizens.py | Content through `core_v1` (`f1099div.bundle.v2`, closure mappings v2, `dividend-universe.v4`). The `dsbs_t1` examples and negatives take current shapes: the universe with five composable boxes and recorded boxes 3 and 5 (each negative keeps its named defect), attachment itemizations with `authority` and `row_sets`, and npe-walk node maps. The surface test reads the `required_equals_parts` layout and checks no layout has a schedule-named key. The npe-walk code enum is read from the node map. `test_form_field_v3_carries_the_emitted_code_and_line_2b_v6_rides_it` is `test_line_2b_form_field_carries_the_emitted_code`; the v4 compatibility read is dropped and the version is the package's. |

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| tests/test_dsbs_t1_schema_citizens.py dividend vocabulary | five fact types, including `f1099div.recorded-boxes` | four fact types (boxes 1a and 1b and their closures); recorded boxes are in `f1099div-box7.bundle.json` | The current core moved the recorded-boxes fact type to the box 7 bundle (v4). |
| tests/test_dsbs_t1_schema_citizens.py recorded boxes | boxes 2a, 3, 5, 7, 12 | boxes 3 and 5; each composable box is refused on the recorded surface | Boxes 2a, 12 and 7 are composable families in `dividend-universe.v4`. |
| tests/test_dsbs_t1_schema_citizens.py universe pins | composable 1a and 1b; signal `{box 2a, CAPITAL_GAIN_DISTRIBUTION_RECORDED}` | composable 1a, 1b, 2a, 12, 7, each bound to its `tax.us.2025.f1099div.<box>` family; the signal adds `source: current_successor_family_member` | That is the current universe. The capital-gain signal is still box 2a. |
