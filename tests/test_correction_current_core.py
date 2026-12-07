"""Track 1: the correction session recalculates on the core the workspace has adopted.

The session's public entry point (``CorrectionRuntime.open`` then ``.calculate``) is
driven over workspaces that adopt the canonical core (``tests/core_v1.py``) and
compared with a fresh ``live_coordinate_run`` on that core. The returns are
committed reference-output inputs (``tools/reference_outputs.py``) materialized on
the current tree, and the committed correction seed. An adoption the release
surface cannot supply still ends in the session's existing outcomes, and a later
adoption governs the next calculation. Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from packages.derivation.correction_session import (
    CORE_CONTENT,
    CORE_RELEASE_DIR,
    RUN_SCOPE,
    SCOPE_USER,
    CorrectionRuntime,
    CorrectionSessionError,
    _line21_view,
    adopted_core_surface,
    load_seed_acts,
)
from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability, bootstrap_workspace
from packages.derivation.loader import DerivationSchemas
from packages.derivation.production_resolver import PublicationSurface, Refusal, resolve_adopted_surface
from packages.kernel.act_log import ActLog
from packages.tax.loader import install_domain_scoped_supersession
from tests import core_v1
from tools.reference_outputs import load_inputs, materialize

ROOT = Path(__file__).resolve().parents[1]
TESTS_USER = "demo.user.filer-1"
SURFACE = PublicationSurface(ROOT / CORE_RELEASE_DIR, core_v1.REGISTRY, ROOT / CORE_CONTENT)

# The current core asks both spouse identification questions on every return;
# answering them leaves a complete reference return with no blocked row.
SPOUSE_ANSWERS = (
    ("demo.cc.ctc.spouse-ssn-or-itin", "tax.us.2025.ctc.spouse-ssn-or-itin|tax-year=2025"),
    ("demo.cc.odc.spouse-tin", "tax.us.2025.odc.spouse-tin|tax-year=2025"),
)
W2_CLOSURE = "tax.us.2025.w2.source-closure|"


def _reference_return(key: str, *, drop_prefix: str | None = None) -> list[dict[str, Any]]:
    """A committed reference return on the current core, both spouse questions answered."""
    person = copy.deepcopy(load_inputs()[key])
    if drop_prefix is not None:
        kept = [a for a in person["acts"]
                if not str((a["payload"].get("finding") or {}).get("fact_id", "")).startswith(drop_prefix)]
        assert len(kept) == len(person["acts"]) - 1, drop_prefix
        person["acts"] = kept
    for finding_id, fact_id in SPOUSE_ANSWERS:
        person["acts"].append({"act_id": f"{finding_id}.assert", "kind": "assertion", "payload": {"finding": {
            "schema": "finding.v1", "id": finding_id, "fact_id": fact_id, "value": "yes",
            "basis": "attested", "evidence_ids": []}}})
    return materialize(person)


def _as_session_user(acts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = json.loads(json.dumps(acts).replace(TESTS_USER, SCOPE_USER))
    for index, row in enumerate(rows):
        row["committed_against"] = index
    return rows  # type: ignore[no-any-return]


def _adoption(acts: list[dict[str, Any]], act_id: str, *, checksum: str | None = None) -> dict[str, Any]:
    """A later adoption of the canonical core and release (or of an unknown release)."""
    adoption: dict[str, Any] = copy.deepcopy(next(a for a in reversed(acts) if a["kind"] == "package-adoption"))
    revision = max(a["payload"]["revision"] for a in acts if a["kind"] == "package-adoption") + 1
    adoption["act_id"] = act_id
    adoption["committed_against"] = len(acts)
    adoption["payload"] = core_v1.adoption_payload(revision=revision, scope=RUN_SCOPE)
    if checksum is not None:
        adoption["payload"]["release"]["checksum"] = checksum
    return adoption


class _Workspace:
    """A session workspace holding ``acts``, opened through the public entry point."""

    def __init__(self, acts: list[dict[str, Any]]) -> None:
        self._tmp = TemporaryDirectory()
        self.capability = WorkspaceCapability(Path(self._tmp.name) / "L")
        schemas = DerivationSchemas()
        registry = install_domain_scoped_supersession(schemas.registry)
        self.log = ActLog(bootstrap_workspace(self.capability, repo_root=ROOT).location, registry)
        for index, act in enumerate(acts):
            row = dict(act)
            row["committed_against"] = index
            self.log.append(row, expected_revision=index)
        self.runtime = CorrectionRuntime.open(self.capability, repo_root=ROOT)

    def close(self) -> None:
        self._tmp.cleanup()


def _fresh(acts: list[dict[str, Any]], run_id: str) -> dict[str, Any]:
    with TemporaryDirectory() as tmp:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"), repo_root=ROOT, authoritative_acts=acts,
            workspace_revision=len(acts), run_scope=RUN_SCOPE, scope_user=SCOPE_USER,
            request={"schema": "run-request.v1"}, run_id=run_id, governance_pins=[],
            surface=SURFACE, output_name="out.json")
        assert outcome.refusal is None and outcome.presentation_path is not None, outcome.refusal
        assert outcome.output_path is not None
        report = json.loads(outcome.output_path.read_text("utf-8"))
        return {
            "model": json.loads(outcome.presentation_path.read_text("utf-8")),
            "values": {str(p.finding["symbol"]): json.dumps(p.finding["value"], sort_keys=True)
                       for p in outcome.publications or ()},
            "blocked": sorted(
                (str(r.get("artifact_id")), str(r.get("code")))
                for r in report.get("dispositions", []) if r.get("disposition") == "blocked"),
        }


def _shown(model: dict[str, Any]) -> dict[str, Any]:
    """The lines, values and dispositions of a presentation model, with the run id and the
    ids derived from it replaced (they are the only things that differ between two runs)."""
    text = json.dumps(
        {"sections": model["sections"], "dispositionNodes": model["dispositionNodes"]}, sort_keys=True)
    text = text.replace(str(model["runId"]), "RUN")
    text = re.sub(r"[0-9a-f]{24}", "H", text)
    shown: dict[str, Any] = json.loads(text)
    return shown


class CurrentCoreCalculation(unittest.TestCase):
    def _same_as_fresh(self, acts: list[dict[str, Any]], name: str) -> dict[str, Any]:
        session_acts = _as_session_user(acts)
        fresh = _fresh(session_acts, f"demo.cc.{name}.fresh")
        ws = _Workspace(session_acts)
        self.addCleanup(ws.close)
        self.assertEqual(ws.runtime.calculate(), {"calculated": True})
        saved = ws.runtime._saved_presentation
        self.assertIsNotNone(saved)
        # The session's saved result shows every line, value and blocked row a fresh run shows
        # (the run id and the ids derived from it are the only things that differ).
        assert saved is not None
        self.assertEqual(_shown(saved), _shown(fresh["model"]))
        self.assertTrue(_shown(saved)["sections"])
        return fresh

    def test_complete_return_on_the_current_core(self) -> None:
        fresh = self._same_as_fresh(_reference_return("demo/coverage/wages-50000"), "wages")
        self.assertEqual(fresh["blocked"], [])
        self.assertGreater(len(fresh["values"]), 200)

    def test_form_w2g_on_the_current_core(self) -> None:
        fresh = self._same_as_fresh(_reference_return("demo/coverage/w2g-6000"), "w2g")
        self.assertEqual(fresh["blocked"], [])

    def test_unconfirmed_family_blocks_in_the_session_as_in_the_fresh_run(self) -> None:
        acts = _reference_return("demo/coverage/wages-50000", drop_prefix=W2_CLOSURE)
        fresh = self._same_as_fresh(acts, "w2open")
        self.assertIn(("tax.us.2025.rule.closure-check.w2", "SOURCE_SET_UNCLOSED"), fresh["blocked"])

    def test_line21_view_tolerates_a_return_with_no_student_loan_interest(self) -> None:
        # A complete return with no Form 1098-E: the view reports no line 21 rows
        # without raising.
        ws = _Workspace(_as_session_user(_reference_return("demo/coverage/wages-50000")))
        self.addCleanup(ws.close)
        self.assertEqual(ws.runtime.calculate(), {"calculated": True})
        view = _line21_view(ws.runtime._saved_presentation or {}, ws.log.read().acts, ws.runtime.registry)
        self.assertIn(view["line21_value"], (None, 0))
        self.assertEqual(view["line21_rows"], [])

    def test_line21_view_shows_the_line_21_rows_of_the_correction_seed(self) -> None:
        # The committed correction seed: Forms 1098-E from Cedar (1500) and Birch (800).
        # The view shows one row per statement at its own amount and the line at the sum.
        ws = _Workspace(load_seed_acts(ROOT))
        self.addCleanup(ws.close)
        self.assertEqual(ws.runtime.calculate(), {"calculated": True})
        view = _line21_view(ws.runtime._saved_presentation or {}, ws.log.read().acts, ws.runtime.registry)
        self.assertEqual(view["line21_value"], 2300)
        self.assertEqual(view["line21_disposition"], "published_value")
        self.assertEqual(sorted(row["amount"] for row in view["line21_rows"]), [800.0, 1500.0])
        self.assertEqual(
            sorted(row["statementKeys"]["statement"] for row in view["line21_rows"]),
            ["demo.track5.statement.birch", "demo.track5.statement.cedar"])
        # The session's state carries the same rows, as the correction page reads them.
        state = ws.runtime.state()
        self.assertEqual(state["line21_value"], 2300)
        self.assertEqual(len(state["line21_rows"]), 2)


class ResolverChoosesFromTheAdoption(unittest.TestCase):
    def _surface(self, acts: list[dict[str, Any]]) -> PublicationSurface | Refusal:
        return adopted_core_surface(ROOT, acts, len(acts))

    def test_seed_resolves_the_current_registry(self) -> None:
        surface = self._surface(load_seed_acts(ROOT))
        assert isinstance(surface, PublicationSurface)
        self.assertEqual(surface.package_registry_path, ROOT / CORE_CONTENT / core_v1.REGISTRY.name)
        self.assertEqual(surface.release_dir, ROOT / CORE_RELEASE_DIR)

    def test_no_adoption_unknown_release_and_unknown_registry_refuse(self) -> None:
        seed = load_seed_acts(ROOT)
        none = self._surface([a for a in seed if a["kind"] != "package-adoption"])
        self.assertIsInstance(none, Refusal)
        self.assertEqual(none.reason, "ADOPTION_NONE_CURRENT")  # type: ignore[union-attr]
        unknown = self._surface([*seed, _adoption(seed, "demo.cc.adopt.bad", checksum="0" * 64)])
        self.assertIsInstance(unknown, Refusal)
        self.assertEqual(unknown.reason, "RELEASE_ABSENT_OR_MISMATCH")  # type: ignore[union-attr]
        # A release the surface holds, with no registry in the member directory to match it.
        with TemporaryDirectory() as empty:
            absent = resolve_adopted_surface(
                [*seed, _adoption(seed, "demo.cc.adopt.nr")], run_scope=RUN_SCOPE,
                scope_user=SCOPE_USER, workspace_revision=len(seed) + 1,
                release_dir=ROOT / CORE_RELEASE_DIR, member_dir=Path(empty))
        assert isinstance(absent, Refusal)
        self.assertEqual(absent.reason, "REGISTRY_ABSENT")


class SessionOutcomes(unittest.TestCase):
    def test_seed_workspace_calculates(self) -> None:
        ws = _Workspace(load_seed_acts(ROOT))
        self.addCleanup(ws.close)
        self.assertEqual(ws.runtime.calculate(), {"calculated": True})

    def test_readoption_mid_session_governs_the_next_calculation(self) -> None:
        seed = load_seed_acts(ROOT)
        # The filer's current adoption names a release the surface cannot supply.
        ws = _Workspace([*seed, _adoption(seed, "demo.cc.adopt.bad", checksum="0" * 64)])
        self.addCleanup(ws.close)
        self.assertEqual(ws.runtime.calculate(), {"calculated": False})
        contents = ws.log.read()
        ws.log.append(
            _adoption(list(contents.acts), "demo.cc.adopt.later") | {"committed_against": contents.revision},
            expected_revision=contents.revision)
        surface = adopted_core_surface(ROOT, ws.log.read().acts, ws.log.read().revision)
        assert isinstance(surface, PublicationSurface)
        self.assertEqual(surface.package_registry_path.name, core_v1.REGISTRY.name)
        self.assertEqual(ws.runtime.calculate(), {"calculated": True})

    def test_a_correction_saved_recalculates_on_the_adopted_core(self) -> None:
        ws = _Workspace(load_seed_acts(ROOT))
        self.addCleanup(ws.close)
        self.assertEqual(ws.runtime.calculate(), {"calculated": True})
        choices = ws.runtime.state()["choices"]
        [cedar] = [c for c in choices.values()
                   if any(f.get("statement", "").startswith("2025 Form 1098-E from Cedar") for f in c["forms"])]
        chosen = ws.runtime.choose(cedar["finding_id"])
        # The save-time recalculation (``_recalculate``) is the run under test.
        result = ws.runtime.confirm(chosen["token"], "no")
        self.assertEqual(result["outcome"], "saved-and-calculated")
        # A later calculation over the post-correction log shows what a fresh run shows.
        self.assertEqual(ws.runtime.calculate(), {"calculated": True})
        acts = list(ws.log.read().acts)
        saved = ws.runtime._saved_presentation
        assert saved is not None
        self.assertEqual(_shown(saved), _shown(_fresh(acts, "demo.cc.corr.fresh")["model"]))

    def test_initialize_on_the_committed_seed(self) -> None:
        with TemporaryDirectory() as tmp:
            capability = WorkspaceCapability(Path(tmp) / "L")
            runtime = CorrectionRuntime.initialize(capability, repo_root=ROOT)
            contents = runtime._log.read()
            surface = adopted_core_surface(ROOT, contents.acts, contents.revision)
            assert isinstance(surface, PublicationSurface)
            self.assertEqual(surface.package_registry_path.name, core_v1.REGISTRY.name)
            self.assertEqual(runtime.calculate(), {"calculated": True})

    def test_unsupplied_adoptions_end_in_the_existing_outcome(self) -> None:
        seed = load_seed_acts(ROOT)
        for label, acts in (
            ("none", [a for a in seed if a["kind"] != "package-adoption"]),
            ("unknown-release", [*seed, _adoption(seed, "demo.cc.adopt.bad", checksum="0" * 64)]),
        ):
            with self.subTest(label):
                ws = _Workspace(acts)
                self.addCleanup(ws.close)
                self.assertEqual(ws.runtime.calculate(), {"calculated": False})

    def test_initialize_refuses_with_the_existing_message_when_no_core_resolves(self) -> None:
        with TemporaryDirectory() as tmp, self.assertRaises(CorrectionSessionError) as ctx:
            from unittest import mock
            from packages.derivation import correction_session as cs
            with mock.patch.object(cs, "adopted_core_surface", return_value=Refusal("X", "x")):
                CorrectionRuntime.initialize(WorkspaceCapability(Path(tmp) / "L"), repo_root=ROOT)
        self.assertEqual(str(ctx.exception), "correction-opening-calculation-refused")


if __name__ == "__main__":
    unittest.main()
