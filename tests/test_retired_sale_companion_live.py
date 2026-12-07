"""A sale amount recorded beside the sale is refused on the current core (ADR 0092).

A saved return whose earlier vocabulary still declares a sale's basis
companion records one beside the v1 sale. ``live_coordinate_run`` refuses
the list with ``RETIRED_SALE_COMPANION`` before it derives anything. The
companion is added after the return is finished, because the finish leaves
retired companions out.

Live: the run resolves and validates the whole v1 package before the
refusal, measured at about 55 s per process, above the fast-lane budget.
Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.kernel.currency import compute_currency
from packages.kernel.findings import project
from tests import core_v1
from tests.test_sale_only_v1_controls import SALE_TYPE, Json, _sale, acts
from tools import recorded_replay as rr
from tools.sale_amounts_migration import registry

pytestmark = pytest.mark.live


def _legacy_vocabulary() -> Json:
    """A saved return's earlier sale vocabulary that still declared the basis companion."""
    current = core_v1.load_content("f8949.no1099b-st.vocabulary.json")
    sale_type, = (fact for fact in current["fact_types"] if fact["id"] == SALE_TYPE)
    return {
        "schema": current["schema"], "id": "demo.v1ctl.legacy-sale-vocabulary", "version": "v1",
        "label": "Demo earlier sale vocabulary with a basis companion",
        "fact_types": [{
            "schema": sale_type["schema"], "id": SALE_TYPE + ".basis", "version": "v1",
            "title": "Demo basis of one sale, recorded apart from the sale.", "nature": "determinable",
            "identity_keys": deepcopy(sale_type["identity_keys"]),
            "value_schema": {"type": "number", "minimum": 0}, "supersession": {"policy": "free"},
        }],
    }


def test_a_companion_beside_a_sale_is_refused(tmp_path: Path) -> None:
    entries = acts()
    sale = _sale(entries)
    sale_type, _, keys = sale["fact_id"].partition("|")
    assert sale_type == SALE_TYPE and sale["value"]["proceeds"] == 1000
    companion = f"{sale_type}.basis|{keys}"
    h = rr._get_harness()
    h._add(entries, "bundle-adoption", {"bundle": _legacy_vocabulary()})
    h._add(entries, "assertion", {"finding": h._attested("demo.v1ctl.late-basis", companion, 9999)})
    entries = h.renumber(entries)
    state = project(tuple(entries), registry())
    assert companion in {state.findings[fid]["fact_id"] for fid in compute_currency(state).current_finding_ids
                         if fid in state.findings}
    core = rr.resolve_core(core_v1.PACKAGE_VERSION)
    outcome = live_coordinate_run(
        WorkspaceCapability(tmp_path / "L"), repo_root=rr.REPO, authoritative_acts=entries,
        workspace_revision=len(entries), run_scope={"jurisdiction": "us", "year": h.YEAR},
        scope_user=h.ccr.USER, request={"schema": "run-request.v1"}, run_id="demo.v1ctl.companion",
        governance_pins=[], surface=core.surface(), output_name="out.json",
    )
    assert outcome.refusal is not None
    assert outcome.refusal.reason == "RETIRED_SALE_COMPANION"
    assert outcome.output_path is None and outcome.run_id is None
