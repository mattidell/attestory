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

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| tests/derivation/test_bounded_nominee_selection_contract.py (eight tests) | Pass once the contract example package lists `rule-artifact.v1` once. The squash had renamed both v8 and v9 to v1, leaving a duplicate in `admitted_schemas`; the example (`packages/sample_data/derivation/examples/artifact-package.v30.nominee-contract.positive.json`, read only by this test) is deduplicated and its checksum recomputed (it was already stale). |
| ...::test_positive_schemas_manifest_package_and_corpus_validate | `test_positive_schemas_package_and_corpus_validate`: the pre-squash manifest checksum pins are dropped. |
| tests/derivation/test_nominee_bound_sources_integrity.py::test_kill_4_authorization_closure_on_the_real_v36_package | `test_kill_4_authorization_closure_on_the_current_package` on `core_v1.package()`. |
| tests/derivation/test_nominee_package_v36.py | Renamed `tests/derivation/test_nominee_package.py`, class `NomineePackage`. The member, entrypoint and no-source-family checks read `core_v1.package()`; `test_v36_is_artifact_package_v28_with_v8_admission` is `test_current_package_is_a_checksummed_artifact_package`. |

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
