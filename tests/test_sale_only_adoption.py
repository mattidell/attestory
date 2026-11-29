"""A saved return adopts the v110 sale-only core through its own act log.

ADR 0092 Decision 5: the product's adoption appends the migration (successor
vocabularies, companion removals and retractions) and the v110 adoption in one
save. A synthetic ``demo.*`` workspace saved under an older core, holding a
disagreeing, a missing and an orphaned companion, adopts v110 that way, and its run equals the Track 3 replay
of the same list. History is only appended. A companion written after
adoption is refused, and adopting an older core appends only the adoption.
"""

from __future__ import annotations

from copy import deepcopy
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.kernel.act_log import ActLog
from packages.tax.sale_only_adoption import adopt_sale_only_core, sale_only_migration
from tests import evidence_loader

REPO = Path(__file__).resolve().parents[1]
EVIDENCE = REPO / "docs/phases/engine-breadth/milestones/sale-amounts-once-evidence"
for _name in ("collection_probe", "track1_probe", "track2_sales", "track2_replay"):
    evidence_loader.load(EVIDENCE / f"{_name}.py", _name, owner=__name__)
REPLAY = evidence_loader.load(EVIDENCE / "track3_replay.py", "track3_replay", owner=__name__)
P = "tax.us.2025."

pytestmark = pytest.mark.live


def _tool() -> Any:
    from tools import sale_amounts_migration

    return sale_amounts_migration


@cache
def _classed_acts() -> tuple[dict[str, Any], ...]:
    """A no-1099-B sale with a disagreeing proceeds row, a noncovered sale with
    no basis row, and a noncovered long-term proceeds row with no sale."""
    h = REPLAY.rr._get_harness()
    acts = h.opened()
    acts = h.sale(acts, "no1099b", "st", proceeds=1000, basis=2000, wash=20, tag="demo.adopt.disagree",
                  rows={"proceeds": 1500, "adjustment": 20})
    acts = h.sale(acts, "noncovered", "st", proceeds=3000, basis=1000, tag="demo.adopt.missing",
                  rows={"basis": None})
    acts = h._member(acts, "noncovered", "lt", "proceeds", 700, "demo.adopt.orphan")
    acts = h.answer(acts, **h.honest({"no1099b", "noncovered"}, loss=True))
    return tuple(h.renumber(acts))


def classed_acts() -> list[dict[str, Any]]:
    return deepcopy(list(_classed_acts()))


def _adoption(core: Any, prior: dict[str, Any], revision: int, note: str) -> dict[str, Any]:
    """A package adoption that supersedes the workspace's current one."""
    h = REPLAY.rr._get_harness()
    adoption, = h._finish([], package_path=core.package_path, package_version=core.version,
                          release_path=core.release_path, release_version=core.release_version, note=note)
    payload = {**adoption["payload"], "revision": prior["payload"]["revision"] + 1, "supersedes": prior["act_id"]}
    return {**adoption, "act_id": f"demo.adopt.{note}", "committed_against": revision, "payload": payload}


def _log(directory: Path, acts: list[dict[str, Any]]) -> ActLog:
    """Save ``acts`` under core v78, which admits a companion without its sale."""
    h = REPLAY.rr._get_harness()
    saved = REPLAY.rr.resolve_core("v78")
    seeded = h._finish(acts, package_path=saved.package_path, package_version=saved.version,
                       release_path=saved.release_path, release_version=saved.release_version,
                       note="demo.adopt.v78")
    log = ActLog(directory, _tool().registry())
    log.append_batch(seeded, expected_revision=0)
    return log


def _run(acts: list[dict[str, Any]], run_id: str) -> Any:
    h = REPLAY.rr._get_harness()
    successor = REPLAY.CORES[1]
    finished = h._handover(deepcopy(acts), surface=successor.surface(), reconfirm=True)
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"), repo_root=REPO, authoritative_acts=finished,
            workspace_revision=len(finished), run_scope={"jurisdiction": "us", "year": h.YEAR},
            scope_user=h.ccr.USER, request={"schema": "run-request.v1"}, run_id=run_id,
            governance_pins=[], surface=successor.surface(), output_name="out.json",
        )
        if outcome.refusal:
            return {"outcome": "refused", "message": outcome.refusal.reason}
        import json

        assert outcome.presentation_path is not None
        assert outcome.output_path is not None
        return {
            "outcome": "success",
            "model": json.loads(outcome.presentation_path.read_text(encoding="utf-8")),
            "report": json.loads(outcome.output_path.read_text(encoding="utf-8")),
            "findings": {pub.finding["id"]: pub.finding for pub in outcome.publications or ()},
        }


def _adopted_log(directory: Path) -> tuple[list[dict[str, Any]], ActLog]:
    tool = _tool()
    log = _log(directory, classed_acts())
    before = list(log.read().acts)
    revision = len(before)
    adopt_sale_only_core(
        log, _adoption(REPLAY.CORES[1], before[-1], revision, "v110"),
        predecessor=tool.members(tool.LEGACY_VERSION), successor=tool.members(tool.SALE_ONLY_VERSION),
        expected_revision=revision, act_prefix="demo.adopt.migration",
    )
    return before, log


def test_census_has_every_migration_class() -> None:
    assert sorted(REPLAY.census(classed_acts())) == ["disagreeing", "missing", "orphaned"]


def test_product_adoption_equals_the_track3_replay() -> None:
    with TemporaryDirectory() as tmp:
        before, log = _adopted_log(Path(tmp))
        after = list(log.read().acts)
    assert after[:len(before)] == before
    appended = after[len(before):]
    assert appended[-1]["kind"] == "package-adoption"
    assert appended[-1]["payload"]["package"]["version"] == "v110"
    assert {act["kind"] for act in appended[:-1]} == {"bundle-adoption", "member-transition", "finding-retracted"}
    assert not REPLAY.current_retired(after)

    product = _run(after, "demo.adopt.product")
    replayed = REPLAY.rr.saved_output(REPLAY.CORES[1], REPLAY.migrate_recorded_acts(classed_acts()),
                                      "demo.adopt.product", capture_publications=True)
    assert product["outcome"] == replayed["outcome"] == "success"
    assert REPLAY.changes(product, replayed) == []
    assert REPLAY.check_sale_publications(product, after) == REPLAY.check_sale_publications(
        replayed, REPLAY.migrate_recorded_acts(classed_acts())) > 0


def test_companion_written_after_adoption_is_refused() -> None:
    h = REPLAY.rr._get_harness()
    with TemporaryDirectory() as tmp:
        _, log = _adopted_log(Path(tmp))
        acts = [dict(act) for act in log.read().acts]
    sale = next(finding for finding in REPLAY.current_sale_findings(acts).values()
                if finding["fact_id"].startswith(P + "f1099b.noncovered-st-txn|"))
    sale_type, _, keys = sale["fact_id"].partition("|")
    h._add(acts, "assertion", {"finding": h._attested(
        "demo.adopt.late-basis", f"{sale_type}.basis|{keys}", 9999)})
    assert _run(h.renumber(acts), "demo.adopt.late") == {
        "outcome": "refused", "message": "RETIRED_SALE_COMPANION"}


def test_older_core_adoption_appends_only_the_adoption() -> None:
    tool = _tool()
    acts = classed_acts()
    assert sale_only_migration(
        acts, package=(tool.CORE_ID, tool.LEGACY_VERSION), predecessor=tool.members("v108"),
        successor=tool.members(tool.LEGACY_VERSION), registry=tool.registry(),
        actor="demo.user", at="2026-11-29T00:00:00Z", act_prefix="demo.adopt.older",
    ) == []
