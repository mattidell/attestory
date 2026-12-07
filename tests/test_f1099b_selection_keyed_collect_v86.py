"""Frozen split of the 298 recorded v83 runs that removed core v86 replayed.

The test here reads the committed fixtures only. Stage 2A-3 retired the six
live runners: cores v83 to v86 are gone from the tree. The helpers stay
because ``tools/recorded_replay.py`` imports this module.

v86 was package core-calculations v86, registry v84 and release v84. Unique
act lists came from this milestone's track0.py. The 298 recorded v83 runs
were compared with ``tests/fixtures/f1099b_backup_withholding_v83/expected.json``
in place; the 91 that v85 asks were restored with present=no. Each case was
one live_coordinate_run.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest

from tests import evidence_loader

# The tests read the committed table. The module stays in the live lane: its
# regeneration code drives live_coordinate_run (several seconds a case).
pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/selection-keyed-collect-evidence"
BOX4_EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/f1099b-box4-only-evidence"
AUDIT = REPO / "docs/phases/engine-breadth/milestones/sale-family-audit-evidence/audit_harness.py"
RECORDED_PATH = REPO / "tests/fixtures/f1099b_backup_withholding_v83/expected.json"
TRACK0_NAME = "skc_t1_v86_live_track0"
RECORDED_NAME = "skc_t1_v86_recorded"
HARNESS_NAME = "skc_t1_v86_harness"
PRESENT = "tax.us.2025.f1099b.no-sale-box4-present"
AMOUNT = "f1099b.statement-box4-withholding"
SUBTOTAL = "f1099b.b4-withholding-subtotal"
SYMBOL = "rule.f1099b-b4-amount-symbol"

TRACK0_SPECS = (
    ("no_box4_amount", "cases_empty", (), 0, 0),
    ("one_amount", "cases_one", (150,), 150, 150),
    ("zero_amount", "cases_zero", (0,), 0, 0),
    ("two_statements", "cases_two", (150, 40), 190, 190),
    ("superseded", "cases_superseded", (250,), 250, 250),
    ("withdrawn", "cases_withdrawn", (), "blocked", 0),
)


def _module(name: str, path: Path) -> ModuleType:
    module = sys.modules.get(name)
    if module is None:
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def load_track0() -> ModuleType:
    """This milestone's Track 0 harness, under a name no other test uses. Nothing on it is assigned."""
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    return evidence_loader.load(EVIDENCE / "track0.py", TRACK0_NAME)


def load_recorded() -> ModuleType:
    """The published v83 live module, under a name no other test uses. Nothing on it is assigned."""
    return _module(RECORDED_NAME, REPO / "tests/test_f1099b_backup_withholding_v83.py")


def load_harness() -> ModuleType:
    """The sale-family audit harness, under a name no other test uses. Nothing on it is assigned."""
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    return evidence_loader.load(AUDIT, HARNESS_NAME)


def published(harness: Any) -> Any:
    """Published core v86. The loader entries live in packages/tax/loader.py."""
    core = harness.Core("v86", "v84", "v84")
    assert core.loader_from is None and core.content == REPO / "packages/content/tax/2025"
    return core


def _recorded() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(RECORDED_PATH.read_text(encoding="utf-8")))


def _neighbour() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((BOX4_EVIDENCE / "track0-neighbour.json").read_text(encoding="utf-8")))


RECORDED = _recorded()
NEIGHBOUR = _neighbour()
ASKS = tuple(NEIGHBOUR["asks_no_sale_present_ids"])
IDENTICAL = tuple(NEIGHBOUR["identical_ids"])


def test_recorded_split_is_207_identical_and_91_asks() -> None:
    assert len(IDENTICAL) == 207
    assert len(ASKS) == 91
    assert len(set(IDENTICAL) & set(ASKS)) == 0
    fixture_ids = (
        [f"track0/{key}" for key in RECORDED["track0"]]
        + [f"returns/{key}" for key in RECORDED["returns"]]
        + [f"zero/{key}" for key in RECORDED["zero_sample"]]
    )
    assert len(fixture_ids) == 298
    assert set(fixture_ids) == set(IDENTICAL) | set(ASKS)




def _neighbour_acts(catalog: dict[str, Any], neighbour_id: str) -> list[dict[str, Any]]:
    test = catalog["test"]
    if neighbour_id.startswith("track0/"):
        return cast(list[dict[str, Any]], catalog["track0"][neighbour_id[len("track0/"):]])
    if neighbour_id.startswith("returns/"):
        return cast(list[dict[str, Any]], catalog["returns"][neighbour_id[len("returns/"):]])
    if neighbour_id.startswith("zero/"):
        key = neighbour_id[len("zero/"):]
        return cast(list[dict[str, Any]], test.with_zero(catalog["harness"], catalog["returns"][key], catalog["core"]))
    raise AssertionError(neighbour_id)


def _recorded_pin(neighbour_id: str) -> dict[str, Any]:
    if neighbour_id.startswith("track0/"):
        return cast(dict[str, Any], RECORDED["track0"][neighbour_id[len("track0/"):]])
    if neighbour_id.startswith("returns/"):
        return cast(dict[str, Any], RECORDED["returns"][neighbour_id[len("returns/"):]]["v83"])
    if neighbour_id.startswith("zero/"):
        return cast(dict[str, Any], RECORDED["zero_sample"][neighbour_id[len("zero/"):]]["v83"])
    raise AssertionError(neighbour_id)


@pytest.fixture(scope="module")
def recorded_acts(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    test = load_recorded()
    harness = test.track0()
    exported = test.export_returns(tmp_path_factory.mktemp("skc-t1-v86"))
    harness_mod = load_harness()
    return {
        "test": test,
        "harness": harness,
        "harness_mod": harness_mod,
        "track0": dict(test.decided_cases(harness)),
        "returns": test.return_acts(harness, exported),
        "core": published(harness_mod),
    }


def _assert_recorded(catalog: dict[str, Any], neighbour_id: str, acts: list[dict[str, Any]]) -> None:
    test = catalog["test"]
    got = test.pin(test.track0().run_coordinate(
        catalog["core"], acts, "demo.skc.t1.v86.recorded." + neighbour_id.replace("/", ".")))
    assert got == _recorded_pin(neighbour_id), neighbour_id










