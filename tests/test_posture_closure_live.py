"""Witness a posture-closed family through the real path and each way it goes stale."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation.validate import validate_presentation_model
from packages.derivation.presentation.shared import PresentationModelError
from packages.derivation.projection import workspace_currency
from packages.derivation.runner import _content_id
from packages.kernel.act_log import ActLog
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import SOURCE_COMPLETENESS, set_posture
from tests import core_v1
from tests.derivation.test_posture_closure import GROUPED, INT, Workspace
from tests.helpers.return_act_builders import USER

pytestmark = pytest.mark.live

SCOPE = {"jurisdiction": "us", "year": "2025"}
INT_SUBTOTAL = "tax.us.2025.interest.b1-subtotal"


class Recorded:
    """A run over an act log: the posture by its recorder, the rest by ordinary acts.

    With ``set_first`` false the person never sets the posture, so the package default decides."""

    def __init__(self, root: Path, *, set_first: bool = True) -> None:
        self.log = ActLog(root / "workspace", tax_registry())
        self.workspace = Workspace().genesis(INT).genesis(GROUPED)
        self.synced = 0
        self._sync()
        if set_first:
            self.posture("on")
        self._append("package-adoption", core_v1.adoption_payload(revision=self.revision + 1, scope=SCOPE))
        outcome = live_coordinate_run(
            WorkspaceCapability(root / "live"), repo_root=core_v1.ROOT, authoritative_acts=self.log.read().acts,
            workspace_revision=self.revision, run_scope=SCOPE, scope_user=USER,
            request={"schema": "run-request.v1"}, run_id="demo.run.posture-closure", governance_pins=[],
            surface=core_v1.SURFACE, output_name="out.json",
        )
        assert outcome.refusal is None and outcome.presentation_path, outcome.refusal
        self.view = json.loads(outcome.presentation_path.read_bytes())
        self.published = {p.finding["symbol"]: p.finding for p in outcome.publications or ()}
        for publication in outcome.publications or ():
            self._append("derived-publication", publication.act,
                         act_id=_content_id("act:publication:", publication.act))

    @property
    def revision(self) -> int:
        return self.log.read().revision

    def _append(self, kind: str, payload: dict[str, Any], *, act_id: str | None = None) -> None:
        revision = self.revision
        self.log.append({
            "schema": "act.v1", "act_id": act_id or f"demo.live.{revision}", "kind": kind, "actor": USER,
            "at": "2026-08-06T00:00:00Z", "committed_against": revision, "payload": payload,
        }, expected_revision=revision)

    def _sync(self) -> None:
        for row in self.workspace.acts[self.synced:]:
            self._append(str(row["kind"]), row["payload"])  # type: ignore[arg-type]
        self.synced = len(self.workspace.acts)

    def then(self, change: Callable[[Workspace], object]) -> None:
        change(self.workspace)
        self._sync()

    def posture(self, default: str) -> None:
        revision = self.revision
        set_posture(self.log, posture=SOURCE_COMPLETENESS, default=default, overrides={},
                    submission_id=f"demo.setting.{revision}", actor=USER, at="2026-08-06T00:00:00Z",
                    expected_revision=revision)

    def displaced(self, symbol: str) -> bool:
        derived = workspace_currency(self.log.read().acts, self.log.registry)[1]
        finding_id = self.published[symbol]["id"]
        assert finding_id in derived.current_derived_ids | derived.displaced_derived_ids
        return finding_id in derived.displaced_derived_ids


def _grouped_symbol(recorded: Recorded) -> str:
    return next(
        str(symbol) for symbol, finding in recorded.published.items()
        if "noncovered-st-proceeds" in symbol and "resolution" in finding
    )


@pytest.mark.parametrize("set_first", [True, False], ids=["set", "never-set"])
def test_an_unanswered_family_is_saved_as_an_assumption(tmp_path: Path, set_first: bool) -> None:
    recorded = Recorded(tmp_path, set_first=set_first)
    finding = recorded.published[INT_SUBTOTAL]
    assert finding["value"] == "0"
    assert [(r["family"], r["horizon_id"]) for r in finding["resolution"]["closure_basis"]] == [
        (INT, f"demo.pc.{INT}.g0"),
    ]
    line = next(s for s in recorded.view["sections"]
                if s["field"]["binds_symbol"] == "tax.us.2025.schedule-d.line-2")
    assert [row["family"] for row in line["resolved"]["assumedClosures"]] == [GROUPED]
    assert line["resolved"]["assumedClosures"][0]["question"]
    assert not line["resolved"].get("reasons")
    line["resolved"]["assumedClosures"] = []
    with pytest.raises(PresentationModelError, match="assumedClosures"):
        validate_presentation_model(recorded.view)
    assert not recorded.displaced(INT_SUBTOTAL)


@pytest.mark.parametrize("set_first", [True, False], ids=["set", "never-set"])
def test_adding_a_member_displaces_the_closed_result(tmp_path: Path, set_first: bool) -> None:
    recorded = Recorded(tmp_path, set_first=set_first)
    grouped = _grouped_symbol(recorded)
    recorded.then(lambda w: w.member(INT, 250))
    assert recorded.displaced(INT_SUBTOTAL)
    assert not recorded.displaced(grouped)


@pytest.mark.parametrize("family,value", [(INT, True), (INT, False), (GROUPED, "no"), (GROUPED, "yes")])
def test_an_explicit_answer_on_the_same_horizon_displaces_it(tmp_path: Path, family: str, value: object) -> None:
    recorded = Recorded(tmp_path)
    grouped = _grouped_symbol(recorded)
    recorded.then(lambda w: w.answer(family, value))
    assert recorded.displaced(INT_SUBTOTAL) is (family == INT)
    assert recorded.displaced(grouped) is (family == GROUPED)


@pytest.mark.parametrize("set_first", [True, False], ids=["set", "never-set"])
def test_turning_the_posture_off_displaces_it(tmp_path: Path, set_first: bool) -> None:
    recorded = Recorded(tmp_path, set_first=set_first)
    grouped = _grouped_symbol(recorded)
    recorded.posture("off")
    assert recorded.displaced(INT_SUBTOTAL)
    assert recorded.displaced(grouped)
