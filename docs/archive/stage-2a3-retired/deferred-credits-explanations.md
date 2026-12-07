# Stage 2A-3 retarget ledger: deferred-credits-explanations

Slice B of the deferred files: the child tax credit, other dependents
credit, earned income credit and tie-breaker files, and the explanation,
question and closure files. Tests run on the current core (v1) through
`tests/core_v1.py` and `tests/helpers/current_core_upgrade.py`. The
reference outputs (`tests/test_reference_outputs.py`) are the oracle for a
full return.

## Retired tests

| Test | Why | What covers the invariant now |
| --- | --- | --- |

## Retargeted and renamed

| Listed test | Now |
| --- | --- |
| tests/derivation/test_ambiguous_parameter_admission.py | Passes on the current tree with no change. |

## Expected values and expectations changed

| Test | Was | Now | Why |
| --- | --- | --- | --- |
| tests/derivation/test_derived_category_types.py::test_selected_branch_types_follow_value_and_preserve_guard_pins | a derived input pin had version `v2` | `v1` | The pin version of a derived input is the derived-finding schema version; the squash made that schema `derived-finding.v1`. The selected branch is still pinned and the unselected one is not. |
