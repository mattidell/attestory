"""The cost of a currency projection belongs only to reached admission rules."""

from pathlib import Path

import pytest

from packages.kernel.currency import observing_currency
from packages.kernel.findings import FindingState, project
from tests.support import act, registry_with_demo_kinds
from tests.test_assertion_standing_track0 import (
    ATTR, ATTR_PAT, BUNDLE_V1, ENTITY_KEYS, base_acts, fnd, ft,
)


@pytest.mark.parametrize("reached", [False, True])
def test_one_view_per_reached_admission(tmp_path: Path, reached: bool) -> None:
    registry = registry_with_demo_kinds(tmp_path)
    other = "demo.other"
    subordinate = ATTR if reached else "demo.unrelated"
    dominant = other if reached else "demo.unrelated-dominant"
    registry.subset_invariant_pairs = {subordinate: dominant}
    registry.companion_presence_pairs = {subordinate: dominant}
    registry.companion_equality_pairs = {subordinate: dominant}
    registry.declaration_signal_contradictions = [{
        "declaration_fact_type": dominant,
        "declaration_value": "yes",
        "signal_fact_type": subordinate,
    }]
    acts = base_acts()
    acts[0] = act(0, "bundle-adoption", {"bundle": {
        **BUNDLE_V1,
        "fact_types": [*BUNDLE_V1["fact_types"], ft(other, ENTITY_KEYS, {"type": "number"})],
    }})
    other_id = f"{other}|{ATTR_PAT.split('|', 1)[1]}"
    acts.extend([
        act(7, "assertion", {"finding": fnd("demo-first", other_id, 100)}),
        act(8, "assertion", {"finding": fnd("demo-second", ATTR_PAT, 100)}),
    ])
    states: list[FindingState] = []
    with observing_currency(lambda state, view: states.append(state)):
        final = project(tuple(acts), registry)
    if reached:
        assert [tuple(state.findings) for state in states] == [
            ("demo-first",), ("demo-first", "demo-second"),
        ]
        assert states[-1] is final
    else:
        assert states == []
