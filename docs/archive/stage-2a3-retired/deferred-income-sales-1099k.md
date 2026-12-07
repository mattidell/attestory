# Stage 2A-3 deferred income, sales, and Form 1099-K

Base commit `354b58826`.

## SSA-1099, line 7b, K-1 interest, and market discount

| Test | Change | Reason and coverage |
| --- | --- | --- |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::DeterministicSuccessors::test_committed_successor_content_matches_generator` | Retired | The generator reproduced removed publication files. The current production resolver validates the surviving package and field. |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::DeterministicSuccessors::test_successors_are_strictly_additive` | Retired | Compared removed package, registry, and field versions. Current field-to-rule binding is tested against the resolved graph. |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::ResolvedGraphAndDispositions::test_v7_live_control_remains_without_line7b_field_member` | Retired | Verified that a removed package lacked the field. The current-package test verifies exactly one binding. |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::ResolvedGraphAndDispositions::test_v8_resolves_exactly_one_line7b_field_successor` | Renamed to `test_core_resolves_exactly_one_line7b_field` | Checks the registered field and its producer. |
| `tests/test_capital_gain_distributions_line7a_line7b_prerequisite.py::ResolvedGraphAndDispositions::test_v8_live_run_exposes_all_existing_line7b_dispositions` | Renamed to `test_live_run_exposes_line7b_dispositions` | Runs the published, blocked, and inapplicable cases on the current package. The missing component cannot be supplied by completion. |
| `tests/test_k1_interest_breadth_integration.py::PresentationContainment::test_k1_p1_p2_committed_golden_is_live_deterministic` | Renamed to `test_current_projection_is_deterministic` | Compares two current live presentations from the same inputs instead of comparing current output with a historical golden. |
| `tests/test_market_discount_interest_integration.py::PresentationContainment::test_md_p10_committed_golden_is_live_deterministic` | Renamed to `test_current_projection_is_deterministic` | Compares two current live presentations from the same inputs instead of comparing current output with a historical golden. |

The K-1 threshold case checks that Schedule B is absent. The citation model
can now carry groups for other schedules. The itemization cases locate
Schedule B and Part I by identity. Both interest builders preserve open
source families and withhold omitted foreign-account and trust answers.
