"""Track 3 migration controls and replay checks on synthetic ``demo.*`` lists."""

from __future__ import annotations

from copy import deepcopy
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests import evidence_loader

EVIDENCE = (
    Path(__file__).resolve().parents[1]
    / "docs/phases/engine-breadth/milestones/sale-amounts-once-evidence"
)
for _name in ("collection_probe", "track1_probe", "track2_sales", "track2_replay"):
    evidence_loader.load(EVIDENCE / f"{_name}.py", _name, owner=__name__)
SALES = evidence_loader.load(EVIDENCE / "track2_sales.py", "track2_sales", owner=__name__)
REPLAY = evidence_loader.load(EVIDENCE / "track3_replay.py", "track3_replay", owner=__name__)
P = "tax.us.2025."
SALE = P + "f8949.no1099b-st-txn"


@pytest.fixture(scope="module", autouse=True)
def _surface() -> None:
    """Load both cores' member corpora in setup, outside the call budget."""
    REPLAY.migration_surface()
    REPLAY.dependency_edges()
    REPLAY.linear_rules()
    recorded_pair()


def recorded_pair() -> tuple[Any, Any, Any]:
    return deepcopy(_recorded_pair())


@cache
def _recorded_pair() -> tuple[Any, Any, Any]:
    original = SALES.make_acts(SALES.Case("demo.track3.recorded", "no1099b", "st"))
    companion = next(act for act in original
                     if REPLAY.act_finding(act).get("fact_id", "").partition("|")[0] == SALE + ".proceeds")
    REPLAY.act_finding(companion)["value"] = 1500
    return original, companion, REPLAY.migrate_recorded_acts(original)


def test_migration_drops_companions_and_keeps_the_sale() -> None:
    original, _, migrated = recorded_pair()
    REPLAY.check_migration(original, migrated)
    assert REPLAY.census(original) == {"disagreeing": [[SALE, "proceeds", "1000", "1500"]]}
    assert not any(REPLAY.act_finding(act).get("fact_id", "").partition("|")[0] in REPLAY.COMPANIONS
                   for act in migrated)


def test_migration_controls_are_rejected() -> None:
    original, companion, migrated = recorded_pair()
    with pytest.raises(ValueError, match="retained a retired fact"):
        REPLAY.check_migration(original, [*migrated, companion])
    companion_wins = deepcopy(migrated)
    sale = next(REPLAY.act_finding(act) for act in companion_wins
                if REPLAY.act_finding(act).get("fact_id", "").partition("|")[0] == SALE)
    sale["value"]["proceeds"] = 1500
    with pytest.raises(ValueError, match="changed the current sale findings"):
        REPLAY.check_migration(original, companion_wins)
    surface = REPLAY.migration_surface()
    unmigrated = deepcopy(migrated)
    for act in unmigrated:
        bundle = act["payload"].get("bundle")
        if bundle and surface.source.get(bundle["id"], bundle) != bundle:
            act["payload"]["bundle"] = surface.source[bundle["id"]]
    with pytest.raises(ValueError, match="left a bundle on its v109 declaration"):
        REPLAY.check_migration(original, unmigrated)


def test_error_to_error_must_keep_its_signature() -> None:
    row = {"baseline": "error", "candidate": "error", "baseline_error": "FindingModelError",
           "candidate_error": "FindingModelError", "baseline_digest": "a", "candidate_digest": "a"}
    assert REPLAY.check_error_signatures({"demo.kept": row}) == 1
    with pytest.raises(ValueError, match="error signature changed"):
        REPLAY.check_error_signatures({"demo.changed": {**row, "candidate_digest": "b"}})
    with pytest.raises(ValueError, match="error signature changed"):
        REPLAY.check_error_signatures({"demo.changed": {**row, "candidate_error": "ValueError"}})


def test_changed_line_must_move_by_the_sale_amount() -> None:
    classes = {"disagreeing": [[SALE, "proceeds", "1000", "1500"]]}
    line = {"rule": [P + "rule.schedule-d-line3", ""],
            "v109": ["published", None, "-500"], "v110": ["published", None, "-1000"]}
    subtotal = {"rule": [P + "rule.f8949-no1099b-st-proceeds-subtotal", ""],
                "v109": ["published", None, "1500"], "v110": ["published", None, "1000"]}
    table = REPLAY.explain_changes("demo.line", classes, [line, subtotal])
    assert [row["check"] for row in table] == ["line", "subtotal"]
    with pytest.raises(ValueError, match="not the sale amounts"):
        REPLAY.explain_changes("demo.line", classes, [{**line, "v110": ["published", None, "-900"]}])
    with pytest.raises(ValueError, match="no dependency on a named sale column"):
        REPLAY.explain_changes("demo.line", classes, [{**line, "rule": [P + "rule.schedule-d-line1b", ""]}])
