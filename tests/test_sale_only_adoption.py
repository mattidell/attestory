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
from packages.tax.sale_only_adoption import adopt_sale_only_core, retired_surface, sale_only_migration
from packages.tax.sale_recording import correct_sale, record_sale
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
def _classed_acts(*, orphan: bool) -> tuple[dict[str, Any], ...]:
    """A no-1099-B sale with a disagreeing proceeds row, a noncovered sale with
    no basis row, and a noncovered long-term proceeds row with no sale."""
    h = REPLAY.rr._get_harness()
    acts = h.opened()
    acts = h.sale(acts, "no1099b", "st", proceeds=1000, basis=2000, wash=20, tag="demo.adopt.disagree",
                  rows={"proceeds": 1500, "adjustment": 20})
    acts = h.sale(acts, "noncovered", "st", proceeds=3000, basis=1000, tag="demo.adopt.missing",
                  rows={"basis": None})
    if orphan:
        acts = h._member(acts, "noncovered", "lt", "proceeds", 700, "demo.adopt.orphan")
    acts = h.answer(acts, **h.honest({"no1099b", "noncovered"}, loss=True))
    return tuple(h.renumber(acts))


def classed_acts(*, orphan: bool = True) -> list[dict[str, Any]]:
    return deepcopy(list(_classed_acts(orphan=orphan)))


def _adoption(core: Any, prior: dict[str, Any], revision: int, note: str) -> dict[str, Any]:
    """A package adoption that supersedes the workspace's current one."""
    h = REPLAY.rr._get_harness()
    adoption, = h._finish([], package_path=core.package_path, package_version=core.version,
                          release_path=core.release_path, release_version=core.release_version, note=note)
    payload = {**adoption["payload"], "revision": prior["payload"]["revision"] + 1, "supersedes": prior["act_id"]}
    return {**adoption, "act_id": f"demo.adopt.{note}", "committed_against": revision, "payload": payload}


def _log(directory: Path, acts: list[dict[str, Any]], *, version: str = "v78") -> ActLog:
    """Save the acts under the supplied core and release pins."""
    h = REPLAY.rr._get_harness()
    saved = REPLAY.rr.resolve_core(version)
    seeded = h._finish(acts, package_path=saved.package_path, package_version=saved.version,
                       release_path=saved.release_path, release_version=saved.release_version,
                       note=f"demo.adopt.{version}")
    log = ActLog(directory, _tool().registry())
    log.append_batch(seeded, expected_revision=0)
    return log


def _run(acts: list[dict[str, Any]], run_id: str, *, version: str = "v110") -> Any:
    h = REPLAY.rr._get_harness()
    successor = REPLAY.rr.resolve_core(version)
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


def _adopted_log(directory: Path, *, version: str = "v110") -> tuple[list[dict[str, Any]], ActLog]:
    tool = _tool()
    log = _log(directory, classed_acts())
    before = list(log.read().acts)
    revision = len(before)
    adopt_sale_only_core(
        log, _adoption(REPLAY.rr.resolve_core(version), before[-1], revision, version),
        predecessor=tool.members(tool.LEGACY_VERSION), successor=tool.members(version),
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


def test_successor_retirement_matches_the_v109_sale_vocabulary() -> None:
    tool = _tool()
    predecessor, sale_only = tool.members("v109"), tool.members("v110")
    legacy_facts = tool.bundle_facts(predecessor) - tool.bundle_facts(sale_only)
    assert len(legacy_facts) == 68
    for version in ("v111", "v112", "v113", "v114", "v115"):
        surface = retired_surface((tool.CORE_ID, version), sale_only, tool.members(version))
        assert surface.retired_facts == legacy_facts


def _assert_sale_proceeds(acts: list[dict[str, Any]], run_id: str, sale_id: str, proceeds: str, *,
                          version: str = "v112") -> None:
    assert not REPLAY.current_retired(acts)
    output = _run(acts, run_id, version=version)
    assert output["outcome"] == "success"
    assert REPLAY.check_sale_publications(output, acts) > 0
    sale = next(f for f in REPLAY.current_sale_findings(acts).values() if f["id"] == sale_id)
    fact_type = sale["fact_id"].partition("|")[0]
    symbol = f"{fact_type}.derived-proceeds|{sale['fact_id']}"
    assert [f["value"] for f in output["findings"].values() if f["symbol"] == symbol] == [proceeds]


@pytest.mark.parametrize("source,target", [("v78", "v112"), ("v109", "v112"), ("v78", "v113"), ("v109", "v113")])
def test_direct_adoption_from_legacy_retires_current_companions(source: str, target: str) -> None:
    tool = _tool()
    with TemporaryDirectory() as tmp:
        # v78 admits an orphan companion. v109 requires its sale.
        log = _log(Path(tmp), classed_acts(orphan=source == "v78"), version=source)
        before = list(log.read().acts)
        assert REPLAY.current_retired(before)
        revision = adopt_sale_only_core(
            log, _adoption(REPLAY.rr.resolve_core(target), before[-1], len(before), target),
            predecessor=tool.members(source), successor=tool.members(target),
            expected_revision=len(before), act_prefix="demo.adopt.direct",
        )
        after = list(log.read().acts)
    assert revision > len(before) + 1
    assert after[:len(before)] == before
    sale = _noncovered_sale(after)
    _assert_sale_proceeds(after, "demo.adopt.direct", sale["id"], "3000", version=target)


def _noncovered_sale(acts: list[dict[str, Any]]) -> dict[str, Any]:
    sale: dict[str, Any] = next(f for f in REPLAY.current_sale_findings(acts).values()
                               if f["fact_id"].startswith(P + "f1099b.noncovered-st-txn|"))
    return sale


@pytest.mark.parametrize("source,target", [
    ("v110", "v112"), ("v111", "v112"), ("v110", "v113"), ("v111", "v113"), ("v112", "v113"),
])
def test_sale_only_successor_adoption_and_sale_correction(source: str, target: str) -> None:
    tool = _tool()
    with TemporaryDirectory() as tmp:
        _, log = _adopted_log(Path(tmp), version=source)
        before = list(log.read().acts)
        revision = adopt_sale_only_core(
            log, _adoption(REPLAY.rr.resolve_core(target), before[-1], len(before), target),
            predecessor=tool.members(source), successor=tool.members(target),
            expected_revision=len(before), act_prefix="demo.adopt.successor",
        )
        adopted = list(log.read().acts)
        assert revision == len(before) + 1
        assert adopted[:len(before)] == before
        assert adopted[-1]["kind"] == "package-adoption"
        sale = _noncovered_sale(adopted)
        corrected_value = {**sale["value"], "proceeds": 3456}
        correct_sale(log, fact_id=sale["fact_id"], value=corrected_value,
                     submission_id="demo.adopt.sale-correction", actor="demo.user",
                     at="2026-11-29T00:00:00Z", expected_revision=revision)
        corrected = list(log.read().acts)
    current = REPLAY.current_sale_findings(corrected)
    assert sale["id"] not in {f["id"] for f in current.values()}
    assert any(f["fact_id"] == sale["fact_id"] and f["value"] == corrected_value for f in current.values())
    _assert_sale_proceeds(adopted, "demo.adopt.successor", sale["id"], "3000", version=target)
    _assert_sale_proceeds(corrected, "demo.adopt.corrected", "demo.adopt.sale-correction.sale", "3456", version=target)


@pytest.mark.parametrize("version", ["v112", "v113"])
def test_fresh_sale_entry_on_the_sale_only_core(version: str, tmp_path: Path) -> None:
    h = REPLAY.rr._get_harness()
    acts = h.opened()
    identity = h._identity(acts, "noncovered", "demo.adopt.fresh")
    answers = h.honest({"noncovered"})
    completeness = answers.pop("q1")
    acts = h.answer(acts, **answers)
    log = _log(tmp_path, _tool().migrate_recorded_acts(acts), version=version)
    revision = log.read().revision
    submission = "demo.adopt.fresh-sale"
    saved = record_sale(
        log, fact_type=P + "f1099b.noncovered-st-txn", identity=identity,
        value={"proceeds": 1234, "basis": 1000, "basis_reported_to_irs": "no",
               "long_term": "no", "wash_disallowed": 0},
        scope={"tax-year": h.YEAR, "subject": "demo.primary"}, submission_id=submission,
        actor="demo.user", at="2026-11-29T00:00:00Z", expected_revision=revision,
    )
    assert saved == revision + 1
    entered = list(log.read().acts)
    # Confirm completeness after the writer advances the sale family's horizon.
    answered = h.answer(deepcopy(entered), q1=completeness)
    assert answered[:saved] == entered
    log.append_batch(answered[saved:], expected_revision=saved)
    _assert_sale_proceeds(list(log.read().acts), "demo.adopt.fresh", f"{submission}.sale", "1234", version=version)
