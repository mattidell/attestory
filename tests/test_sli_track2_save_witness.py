"""W-save: a later run does not rewrite an earlier saved explanation.

The account rows themselves are read from the worksheet slice. This witness
reopens the file the coordinator wrote and checks that a later run leaves
those bytes alone.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast

import pytest

import tests.test_sli_track1_combined_standing as track1
import tests.test_sli_track2_explanation as track2
import tests.test_sli_track2_repair as repair
import tests.test_sli_track5_worksheet_integration as track5
from packages.derivation.live import live_coordinate_run
from tests.helpers.sli_worksheet import Outcome
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.production_resolver import PublicationSurface

pytestmark = pytest.mark.live


class _ModelShim:
    """Just enough of an outcome for ``track2._row`` to read a saved model."""

    def __init__(self, model: dict[str, Any]) -> None:
        self.model = model


class SavedPresentationWitness(unittest.TestCase):
    def test_h1_saved_presentation_is_not_rewritten_by_a_later_run(self) -> None:
        work = tempfile.mkdtemp(prefix="sli-track2repair-h1saved-")
        try:
            ws = track5.Return(wages=50000, amounts=track1.STANDARD)
            with ws.raw:
                repair._h1_populate(ws)
                track1.adopt_v42(ws)
                acts_before = tuple(ws.acts())
                capability = WorkspaceCapability(Path(work) / "workspace")
                surface = PublicationSurface(track5.RELEASE_DIR, track1.V40_REGISTRY, track5.CONTENT)
                before = live_coordinate_run(
                    capability, repo_root=track5.ROOT, authoritative_acts=acts_before,
                    workspace_revision=len(acts_before), run_scope=track5.SCOPE, scope_user=track5.USER,
                    request={"schema": "run-request.v1"}, run_id="demo.run.track2.h1-saved-before",
                    governance_pins=[], surface=surface, output_name="h1-before.json",
                )
                if before.refusal is not None or before.presentation_path is None:
                    raise AssertionError(f"H1-saved before: refused {before.refusal!r}")
                before_text = before.presentation_path.read_text("utf-8")
                before_model = json.loads(before_text)
                before_row = track2._row(cast(Outcome, _ModelShim(before_model)), ws, "cedar")
                self.assertEqual(before_row["account"]["said"]["history"], [])
                before_enroll = repair._by_fact_type(repair._said(before_row, "current"), repair.ENROLL)
                self.assertEqual(before_enroll["response"], "yes")

                track1._correct_enrollment(ws)
                acts_after = tuple(ws.acts())
                after = live_coordinate_run(
                    capability, repo_root=track5.ROOT, authoritative_acts=acts_after,
                    workspace_revision=len(acts_after), run_scope=track5.SCOPE, scope_user=track5.USER,
                    request={"schema": "run-request.v1"}, run_id="demo.run.track2.h1-saved-after",
                    governance_pins=[], surface=surface, output_name="h1-after.json",
                )
                if after.refusal is not None or after.presentation_path is None:
                    raise AssertionError(f"H1-saved after: refused {after.refusal!r}")

                reloaded_text = before.presentation_path.read_text("utf-8")
                self.assertEqual(reloaded_text, before_text)
                reloaded_model = json.loads(reloaded_text)
                reloaded_row = track2._row(cast(Outcome, _ModelShim(reloaded_model)), ws, "cedar")
                self.assertEqual(reloaded_row["account"]["said"]["history"], [])
                reloaded_enroll = repair._by_fact_type(repair._said(reloaded_row, "current"), repair.ENROLL)
                self.assertEqual(reloaded_enroll["response"], "yes")
        finally:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
