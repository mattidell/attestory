# Stage 2A-3 retarget ledger: hubs-2

Batch `hubs-2`, continuing `hubs`. Shared test modules other files import.
Builders stay; what they load points at the current core (`tests/core_v1.py`)
and, where a return is recorded the way a removed core asked, through
`tests/helpers/current_core_upgrade.py`. Tax results on v1 are guarded by
the reference outputs (`tests/test_reference_outputs.py`).

## tests/test_sli_relationship_recording.py

Retargeted, none retired. The workspace adopts the current relationship
source bundle and the current Form 1098-E bundle (`core_v1.load_content`;
the unversioned relationship bundle file is gone, the current file is v2).

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| OrdinaryRelationshipRecording::test_known_financing_and_unresolved_inclusion_creates_no_membership | `statement_fact_id` is `""` | the statement reference is omitted | The current bundle records link outcomes. An empty string is a statement id that does not resolve, so the recorder refuses. Omitting the reference is "no statement named": financing is recorded and no statement-inclusion membership is created. |

## tests/test_ssa1099_benefits_line6_track2.py

Retargeted onto the current core through `upgrade` / `finish`. Scope token
names stay (other modules import them). An answer whose fact moved is
asserted under `demo.ssa.scope.current.<token>` so it does not collide with
the reference return's historical finding of the same id. The SSA-1099
family is the current v2. Head of household and qualifying surviving spouse
answer their eligibility questions yes. A separate return answers the spouse
separate-condition, age, and blindness facts the standard deduction now asks.

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| worksheet pins and scope guards | `interest.taxable-total`; raw `ss-benefits-scope` ids | `interest.line-2b`; Schedule 1 answers and the `-effective` pins the worksheet reads | The current worksheet pins those facts. |
| line 6d not-checked field | member version v1 | `core_v1.member_version` (form-field v3) | The field's current version. |
| member present, no closure | line 6a/6b published, or `DEPENDENCY_ABSENT` | blocked `SOURCE_SET_UNCLOSED` | The worksheet `require_closed` is unconditional. |
| late member, step 2 | the original closure still covers the new horizon | a closure on `demo.ssa.h.late` before the published 4000 | A new horizon leaves the prior closure stale. |
| downstream AGI section | `line-11` | `line-11a` | Form 1040 presents AGI on line 11a. |
| production-shaped line 15 / line 16 | 35200 / 3992 | 34450 / 3899 | 2025 single standard deduction is 15,750: 50,200 − 15,750 = 34,450, and the tax table on that income is 3,899. |
| qualified-dividend line 16 | 700 | 588 | Taxable income is 22,000 − 15,750 = 6,250. The qualified-dividend worksheet taxes 400 at 0% and the remaining 5,850 on the tax table (midpoint 5,875 at 10% rounds to 588). |

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaWorksheetLive::test_package_resolves_v28 | Pins removed core v28. | The live worksheet tests on v1. |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaWorksheetLive::test_v21_exact_entrypoints_hard_refuse_authenticated_mutations | Authenticated-mutation refusal against removed v21 entrypoints. | Nothing needed. |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaWorksheetLive::test_package_additive_only | v27 to v28 package diff. | Nothing needed. |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaWorksheetLive::test_manifest_only_adds | v27 to v28 manifest diff. | Nothing needed. |
| tests/test_ssa1099_benefits_line6_track2.py::TestSsaVerificationRepair::test_package_and_registry_semantic_integrity | Checksums of removed package and registry versions. | Nothing needed. |
