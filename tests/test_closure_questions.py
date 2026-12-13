"""Track 1: a declared closure question on every source closure mapping, and its admission.

Core v69 gave every mapping a question (then source-closure-mapping.v3); since the squash the
one mapping schema, ``source-closure-mapping.v1``, requires it. Every admission point reads the
one CLOSURE_MAPPING_SCHEMAS set, and the live coordinator keeps the mapping. Every run is on
the current core (v1).
"""

from __future__ import annotations

import copy
import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

from packages.derivation.authorization_closure import build_dependency_edges
from packages.derivation.live import _resolved_run_material
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import CLOSURE_MAPPING_SCHEMAS
from packages.kernel.schema_registry import SchemaValidationError
from packages.derivation.live import live_coordinate_run
from packages.derivation.live_session import _render_page
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation_projection import validate_presentation_model
from packages.kernel.findings import FindingModelError
from packages.tax.loader import TAX_CONTENT_DIR, load_closure_mappings
from tests.test_form_1099_k_income import _handover
from tests import core_v1
from tests import test_collect_closure as cc
from tests import test_w2g_gambling as w2g
from tests.test_interest_cents import IRun, _interest
from tests.helpers.browsers import dump_chrome
from tests.test_refund_or_amount_owed_track1 import _finish
from tests.test_withholding_closure import _strip_closure

BROWSER = dump_chrome()

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_TABLE = ROOT / "docs/phases/engine-breadth/milestones/closure-questions-evidence/questions.md"

# Engine terms a filer should never meet in a question.
# Mappings later cores added after the core v69 questions table.
ADDED_AFTER_V69 = {
    "tax.us.2025.closure-mapping.f1099b.noncovered",
    "tax.us.2025.closure-mapping.f8949.no1099b",
    "tax.us.2025.closure-mapping.f1099b.code-b",
    "tax.us.2025.closure-mapping.f1099k-b4",
}
P = "tax.us.2025."
FORBIDDEN_TERMS = ("membership", "horizon", "closure", "source set", "family", "attest", "adr-", "adr ", "tax.us.", "fact type")

MAPPING_ID = "tax.us.2025.closure-mapping.f1099g-b4"


def _current() -> dict[str, Any]:
    return core_v1.load_content("closure-mapping.f1099g-b4.json")


def _corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in TAX_CONTENT_DIR.glob("*.json"):
        try:
            value = json.loads(path.read_text("utf-8"))
        except Exception:
            continue
        if isinstance(value, dict) and isinstance(value.get("id"), str) and isinstance(value.get("version"), str):
            corpus[(value["id"], value["version"])] = value
    return corpus


class ClosureMappingTest(unittest.TestCase):
    def test_schema_set_is_the_one_mapping_schema(self) -> None:
        self.assertEqual(CLOSURE_MAPPING_SCHEMAS, {"source-closure-mapping.v1"})

    def test_current_mapping_validates_with_its_question(self) -> None:
        mapping = _current()
        self.assertEqual(DerivationSchemas().validate_declared(mapping), "source-closure-mapping.v1")
        self.assertTrue(mapping["closure_question"])

    def test_empty_or_missing_question_is_refused(self) -> None:
        schemas = DerivationSchemas()
        empty = _current()
        empty["closure_question"] = ""
        with self.assertRaises(SchemaValidationError):
            schemas.validate_declared(empty)
        missing = _current()
        del missing["closure_question"]
        with self.assertRaises(SchemaValidationError):
            schemas.validate_declared(missing)

    def test_a_blank_question_is_refused(self) -> None:
        for blank in ("   ", "\t", " \n "):
            mapping = _current()
            mapping["closure_question"] = blank
            with self.subTest(blank=blank), self.assertRaises(SchemaValidationError):
                DerivationSchemas().validate_declared(mapping)

    def test_tax_loader_loads_the_current_mapping(self) -> None:
        mapping = load_closure_mappings()[MAPPING_ID]
        self.assertEqual(mapping["schema"], "source-closure-mapping.v1")
        self.assertEqual(mapping["version"], core_v1.member_version(MAPPING_ID))

    def test_the_mapping_contributes_dependency_edges(self) -> None:
        package = core_v1.package()
        corpus = _corpus()
        members = {m["id"]: corpus[(m["id"], m["version"])] for m in package["members"]}
        edges = build_dependency_edges(members, package=package)
        self.assertTrue(edges[MAPPING_ID], "the mapping contributes dependency edges")
        family_id = _current()["family"]["id"]
        self.assertIn(MAPPING_ID, edges[family_id], "the family depends on its mapping")

    def test_live_coordinator_keeps_the_mapping(self) -> None:
        graph = SimpleNamespace(resolved_members=[_current()], package={"input_bindings": []})
        material = _resolved_run_material(graph)
        self.assertEqual([m["schema"] for m in material[3]], ["source-closure-mapping.v1"])


def _mappings() -> list[dict[str, Any]]:
    corpus = _corpus()
    return [corpus[(m["id"], m["version"])] for m in core_v1.package()["members"] if m["role"] == "source-closure-mapping"]


class EveryMappingInTheCurrentCoreAsksItsQuestion(unittest.TestCase):
    def test_every_closure_mapping_has_a_question(self) -> None:
        mappings = _mappings()
        self.assertEqual(len(mappings), 45)
        for mapping in mappings:
            with self.subTest(mapping["id"]):
                self.assertEqual(mapping["schema"], "source-closure-mapping.v1")
                self.assertTrue(mapping["closure_question"].strip())

    def test_no_question_uses_an_engine_term(self) -> None:
        for mapping in _mappings():
            question = mapping["closure_question"].lower()
            with self.subTest(mapping["id"]):
                for term in FORBIDDEN_TERMS:
                    self.assertNotIn(term, question)
                self.assertTrue(question.endswith("?"))

    def test_the_forbidden_term_check_is_live(self) -> None:
        self.assertTrue(any(term in "the membership horizon of this family" for term in FORBIDDEN_TERMS))

    def test_questions_are_distinct_and_tabled(self) -> None:
        mappings = _mappings()
        questions = [m["closure_question"] for m in mappings]
        self.assertEqual(len(set(questions)), len(questions))
        # The table is core v69's; the mappings later cores added are not in it.
        tabled = {}
        for line in QUESTIONS_TABLE.read_text("utf-8").splitlines():
            if line.startswith("| closure-mapping."):
                cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
                tabled[P + cells[0]] = cells[3]
        for mapping in mappings:
            if mapping["id"] in ADDED_AFTER_V69:
                self.assertNotIn(mapping["id"], tabled)
            else:
                self.assertEqual(mapping["closure_question"], tabled[mapping["id"]], mapping["id"])


def _present(acts: list[dict[str, object]], run_id: str) -> tuple[IRun, dict[str, Any], bytes]:
    """Run a return on the current core through ``live_coordinate_run`` and return what it
    published and blocked, the saved presentation model and the page built from it; a base
    "none" declaration that a recorded member contradicts is withdrawn first."""
    surface = core_v1.SURFACE
    for _ in range(5):
        finished = _finish(copy.deepcopy(acts), note=run_id)
        finished = _handover(finished, surface=surface, reconfirm=True)
        try:
            with TemporaryDirectory() as tmp:
                outcome = live_coordinate_run(
                    WorkspaceCapability(Path(tmp) / "L"),
                    repo_root=ROOT,
                    authoritative_acts=finished,
                    workspace_revision=len(finished),
                    run_scope={"jurisdiction": "us", "year": "2025"},
                    scope_user="demo.user.filer-1",
                    request={"schema": "run-request.v1"},
                    run_id=run_id,
                    governance_pins=[],
                    surface=surface,
                    output_name="out.json",
                )
                if outcome.refusal is not None:
                    raise AssertionError(f"{run_id} refused: {outcome.refusal.reason} {outcome.refusal.detail}")
                pubs = {str(p.finding["symbol"]): p.finding for p in outcome.publications or ()}
                blocked: list[dict[str, Any]] = []
                if outcome.output_path is not None:
                    report = json.loads(outcome.output_path.read_text(encoding="utf-8"))
                    blocked = [r for r in report.get("dispositions", []) if r.get("disposition") == "blocked"]
                assert outcome.presentation_path is not None
                model = json.loads(outcome.presentation_path.read_text(encoding="utf-8"))
                page = _render_page(ROOT, WorkspaceCapability(Path(tmp) / "L"), outcome.presentation_path)
            return IRun(pubs, blocked), model, page
        except FindingModelError as exc:
            found = re.search(r"contradiction: (\S+) is currently", str(exc))
            if not found:
                raise
            acts = _strip_closure(acts, found.group(1))
    raise AssertionError("too many declaration withdrawals")


G4_QUESTION = "Have you recorded every federal income tax withheld amount in box 4 of every Form 1099-G you or your spouse received for 2025?"
INT1_QUESTION = "Have you recorded every interest income amount in box 1 of every Form 1099-INT you or your spouse received for 2025?"
G4_LINES = ("line-25b", "line-25d", "line-33", "line-34", "line-35a", "line-37")


def _unconfirmed(*families: str) -> list[dict[str, object]]:
    """The base return plus one recorded member in each named family and no closure answer."""
    acts = w2g._w2g_return([])
    for index, family in enumerate(families):
        acts = cc._add_member(acts, P + family, 600.0, close=False, tag=f"cq{index}")
    return acts


def _blocked_sections(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in model["sections"] if s["resolved"]["disposition"] == "blocked"}


def _reasons(section: dict[str, Any]) -> list[dict[str, str]]:
    value: list[dict[str, str]] = section["resolved"].get("reasons", [])
    return value


class BlockedLinesNameTheirQuestion(unittest.TestCase):
    def test_the_mapping_question_matches_the_asserted_text(self) -> None:
        self.assertEqual(_corpus()[("tax.us.2025.closure-mapping.f1099g-b4", "v2")]["closure_question"], G4_QUESTION)
        self.assertEqual(_corpus()[("tax.us.2025.closure-mapping.f1099int-b1", "v2")]["closure_question"], INT1_QUESTION)

    def test_unconfirmed_1099g_box4_names_its_question_on_every_line_it_blocks(self) -> None:
        _run, model, _page = _present(_unconfirmed("f1099g.b4"), "demo.cq.g4")
        blocked = _blocked_sections(model)
        for line in G4_LINES:
            with self.subTest(line):
                self.assertIn(line, blocked)
                self.assertEqual(_reasons(blocked[line]), [{"sentence": G4_QUESTION}])
        for section_id, section in blocked.items():
            self.assertTrue(_reasons(section), f"{section_id} blocked without its question")
        validate_presentation_model(model)

    def test_unconfirmed_1099int_box1_names_its_question_on_line_2b_and_every_line_behind_it(self) -> None:
        _run, model, _page = _present(_unconfirmed("f1099int.b1"), "demo.cq.int1")
        blocked = _blocked_sections(model)
        self.assertIn("line-2b", blocked)
        self.assertEqual(_reasons(blocked["line-2b"]), [{"sentence": INT1_QUESTION}])
        for section_id, section in blocked.items():
            self.assertEqual(_reasons(section), [{"sentence": INT1_QUESTION}], section_id)
        validate_presentation_model(model)

    def test_a_line_reached_by_two_unconfirmed_families_carries_both_questions_once(self) -> None:
        _run, model, _page = _present(_unconfirmed("f1099g.b4", "f1099int.b1"), "demo.cq.both")
        blocked = _blocked_sections(model)
        both = sorted({G4_QUESTION, INT1_QUESTION})
        self.assertEqual([r["sentence"] for r in _reasons(blocked["line-37"])], both)
        self.assertEqual([r["sentence"] for r in _reasons(blocked["line-25b"])], [G4_QUESTION])
        self.assertEqual([r["sentence"] for r in _reasons(blocked["line-2b"])], [INT1_QUESTION])
        for section in blocked.values():
            sentences = [r["sentence"] for r in _reasons(section)]
            self.assertEqual(sentences, sorted(set(sentences)))

    def test_a_return_with_every_family_closed_names_no_closure_question(self) -> None:
        # These returns leave the 1099-INT box 4 amount unrecorded, which the current core
        # asks for each statement, so the payment lines carry that question; none carries a
        # closure question.
        questions = {m["closure_question"] for m in _mappings()}
        for name, acts in (("b1", _interest([100.0, 100.0])), ("b1b3", _interest([300.0], [200.0]))):
            with self.subTest(name):
                run, model, _ = _present(acts, f"demo.cq.complete.{name}")
                self.assertTrue(run.pubs)
                for section in model["sections"]:
                    sentences = {r["sentence"] for r in section["resolved"].get("reasons", [])}
                    self.assertFalse(sentences & questions, section["id"])

    def test_the_page_shows_the_question_as_the_reason(self) -> None:
        if BROWSER is None:
            self.skipTest("no headless browser available")
        import subprocess

        _run, _model, page = _present(_unconfirmed("f1099g.b4"), "demo.cq.page")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.html"
            path.write_bytes(page)
            dom = subprocess.run(
                [BROWSER, "--headless", "--disable-gpu", "--no-sandbox", "--dump-dom", path.as_uri()],
                check=True, capture_output=True, text=True, timeout=60,
            ).stdout
        self.assertIn(G4_QUESTION, dom)
        self.assertIn("Why:", dom)


if __name__ == "__main__":
    unittest.main()
