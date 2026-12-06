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

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |
