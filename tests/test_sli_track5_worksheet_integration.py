"""Schedule 1 line 21 through the current worksheet and saved workspace.

Relationships are recorded through the real recorder and review flow. The
forward and reference runners must agree on the worksheet and its evidence.
"""
from __future__ import annotations

from tests.helpers.chrome_startup_slot import browser_startup_slot

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

import packages.derivation.live as live_module
from packages.derivation.live import (
    _resolve_run_authorization,
    _resolved_run_material,
    _statement_inclusion_applicability,
    live_coordinate_run,
)
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas, load_canon, workspace_registry
from packages.derivation.marshal import marshal_live_run_context
from packages.derivation.package_validation import validate_package
from packages.derivation.presentation_projection import build_presentation_model
from packages.derivation.reference_runner import run_reference
from packages.derivation.runner import RunResult, run
from packages.kernel.act_log import ActLog
from packages.kernel.currency import compute_currency
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import project
from packages.tax.loader import install_domain_scoped_supersession, load_sli_relationship_source_bundle
from packages.tax.sli_relationship_recording import introduce_borrowing_reference_durably
import tests.test_sli_relationship_recording as track14
import tests.test_sli_track4_support_chain as track4
from tests.support import act, demo_entity
from tests import core_v1
from tests.helpers.current_core_upgrade import upgrade

# The recorded-return cases run the full core on both runners from a saved ActLog.
pytestmark = pytest.mark.live

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages" / "content" / "tax" / "2025"
USER = track4.USER
SCOPE = track4.SCOPE

BOX1 = track4.BOX1
BOX2 = "tax.us.2025.f1098e.box2-checked-authority"
FAMILY = "tax.us.2025.f1098e.1"
LINE21 = "tax.us.2025.schedule1.line21-sli-deduction"
WORKSHEET = "tax.us.2025.rule.sli-worksheet"
STANDING = "tax.us.2025.sli.statement-line21-standing"
STANDING_RULE = "tax.us.2025.rule.sli-statement-line21-standing"
BOTH_TOKEN = "old-and-new-sli-inputs-both-present"
ANSWER_TAILS = (
    "no-related-person-interest",
    "no-qualified-employer-plan-interest",
    "no-non-qualified-loan-component",
    "no-employer-educational-assistance-interest",
    "no-qtp-earnings-used",
)
STATUS = {tail: f"tax.us.2025.sli.answer-status.{tail}" for tail in ANSWER_TAILS}
STATUS_RULE = {tail: f"tax.us.2025.rule.sli-answer-status-{tail}" for tail in ANSWER_TAILS}
WORKSHEET_FILE = "rule.sli-worksheet.json"
V40_PACKAGE = core_v1.PACKAGE  # Compatibility for downstream builders.
RELEASE_DIR = core_v1.RELEASE_DIR
COMBINED_STANDING = "tax.us.2025.sli.statement-combined-standing"
COMBINED_STANDING_FILE = "rule.sli-statement-combined-standing.json"
MARKER_REFUSAL = "rule.sli-applicability-marker-refusal.json"
REPLACED = "no-non-qualified-loan-component"
COMMON = tuple(tail for tail in ANSWER_TAILS if tail != REPLACED)


def _load(name: str) -> dict[str, Any]:
    return core_v1.load_content(name)


# ---------------------------------------------------------------------------
# A saved workspace: a full synthetic return plus recorded relationships
# ---------------------------------------------------------------------------

_BASES: dict[tuple[Any, ...], Path] = {}
_BASE_ROOT = tempfile.TemporaryDirectory(prefix="sli-track5-bases-")


def _registry() -> Any:
    return install_domain_scoped_supersession(workspace_registry())


def _base_log(wages: float, bundle_version: str, amounts: tuple[tuple[str, float], ...]) -> Path:
    """Build (once per process) the saved return every case starts from.

    A synthetic return whose total income is the wages; the Form 1098-E
    family closed on its genesis horizon; the relationship bundle; two
    borrowings, two schoolings and the named statements, each box 1 with its
    box 2 companion first. Cases copy the saved log and record from there.
    """
    key = (wages, bundle_version, amounts)
    if key in _BASES:
        return _BASES[key]
    from tests.test_f1098e_student_loan_interest_agi_track6 import _f1098e_acts

    directory = Path(_BASE_ROOT.name) / f"base-{len(_BASES)}" / "workspace"
    registry = _registry()
    log = ActLog(directory, registry)
    rows = _f1098e_acts(statements=[], close=True, wages=wages)
    rows.pop()  # the Track 6 adoption; each case adopts its own package
    base_acts = upgrade(rows)
    for index, row in enumerate(base_acts):
        row["act_id"] = f"demo.track5.base.{index:03d}"
    log.append_batch(base_acts, expected_revision=0)

    def append(kind: str, payload: dict[str, Any]) -> None:
        revision = log.read().revision
        log.append(act(revision, kind, payload), expected_revision=revision)

    bundle = load_sli_relationship_source_bundle() if bundle_version == "v2" else track4._relationship_bundle_without_answers()
    append("bundle-adoption", {"bundle": bundle})
    for name, reference in Return.BORROWING.items():
        introduce_borrowing_reference_durably(log, registry, reference_id=reference,
                                              description=f"{name.title()} study loan", actor=USER,
                                              at="2026-10-03T09:00:00Z")
    for identity, label, kind in Return.ENTITIES:
        append("entity-introduced", {"entity": demo_entity(identity, label, kind)})
    track14._append_source(log, registry, track4.SCHOOL, Return.SCHOOL_KEYS["autumn"],
                           "Riverside College, BSc, autumn 2024", "track5-school-autumn")
    track14._append_source(log, registry, track4.SCHOOL, Return.SCHOOL_KEYS["spring"],
                           "Riverside College, BSc, spring 2025", "track5-school-spring")
    for statement, amount in amounts:
        keys = Return.STATEMENT_KEYS[statement]
        track14._append_source(log, registry, BOX2, keys, False, f"track5-box2-{statement}")
        track14._append_source(log, registry, BOX1, keys, amount, f"track5-box1-{statement}")
    _adopt(log, core_v1.PACKAGE, core_v1.RELEASE)
    _BASES[key] = directory
    return directory


def _adopt(log: ActLog, package_path: Path, release_path: Path) -> None:
    """Record the current core adoption in the saved workspace."""
    del package_path, release_path  # Kept for downstream callers.
    revision = log.read().revision
    item = act(revision, "package-adoption", core_v1.adoption_payload(revision=revision, scope=SCOPE))
    item["actor"] = USER
    log.append(item, expected_revision=revision)


class Return(track4.Workspace):
    """Track 4's recorder-built workspace on top of a full synthetic return."""

    BORROWING = {"autumn": "demo.track5.borrowing.autumn", "spring": "demo.track5.borrowing.spring"}
    ENTITIES = (
        ("demo.track5.period.autumn24", "Autumn 2024", "tax.us.educational-period"),
        ("demo.track5.period.spring25", "Spring 2025", "tax.us.educational-period"),
        ("demo.track5.institution.river", "Riverside College", "tax.us.educational-institution"),
        ("demo.track5.programme.bsc", "BSc", "tax.us.educational-programme"),
        ("demo.track5.lender.cedar", "Cedar Servicing", "tax.us.student-loan-lender"),
        ("demo.track5.lender.birch", "Birch Servicing", "tax.us.student-loan-lender"),
        ("demo.track5.statement.cedar", "2025 Form 1098-E from Cedar", "tax.us.1098e-statement"),
        ("demo.track5.statement.birch", "2025 Form 1098-E from Birch", "tax.us.1098e-statement"),
    )
    SCHOOL_KEYS = {
        "autumn": (("period", ENTITIES[0][0]), ("institution", ENTITIES[2][0]), ("programme", ENTITIES[3][0])),
        "spring": (("period", ENTITIES[1][0]), ("institution", ENTITIES[2][0]), ("programme", ENTITIES[3][0])),
    }
    STATEMENT_KEYS = {
        "cedar": (("lender", ENTITIES[4][0]), ("statement", ENTITIES[6][0]), ("tax-year", "2025")),
        "birch": (("lender", ENTITIES[5][0]), ("statement", ENTITIES[7][0]), ("tax-year", "2025")),
    }

    def __init__(self, *, wages: float = 50000, amounts: dict[str, float] | None = None,
                 bundle_version: str = "v2") -> None:
        amounts = {"cedar": 3000.0} if amounts is None else amounts
        base = _base_log(wages, bundle_version, tuple(sorted(amounts.items())))
        self.raw = tempfile.TemporaryDirectory(prefix="sli-track5-")
        shutil.copytree(base, Path(self.raw.name) / "workspace")
        self.registry = _registry()
        self.log = ActLog(Path(self.raw.name) / "workspace", self.registry)
        self.borrowing = dict(self.BORROWING)
        self.school = {name: fact_id_for(track4.SCHOOL, keys) for name, keys in self.SCHOOL_KEYS.items()}
        self.statement_keys = {name: self.STATEMENT_KEYS[name] for name in amounts}
        self.statement = {name: fact_id_for(BOX1, keys) for name, keys in self.statement_keys.items()}
        self.claims: dict[tuple[str, str, str], str] = {}
        self._serial = 0
        self._common: set[str] = set()

    def plain(self, borrowing: str = "autumn", school: str = "autumn", statement: str = "cedar") -> None:
        """Track 4's plain case, plus the four retained answers the statement still needs."""
        super().plain(borrowing, school, statement)
        if statement not in self._common:
            self.common_answers(statement)

    def common_answers(self, statement: str = "cedar", *, skip: tuple[str, ...] = (),
                       values: dict[str, str] | None = None) -> None:
        """Record the four statement answers the worksheet always reads."""
        self._common.add(statement)
        self.old_answers(statement, skip=(REPLACED, *skip), values=values)

    def old_answers(self, statement: str = "cedar", *, skip: tuple[str, ...] = (),
                    values: dict[str, str] | None = None) -> None:
        """The five older yes/no answers on one statement."""
        for tail in ANSWER_TAILS:
            if tail in skip:
                continue
            value = (values or {}).get(tail, "yes")
            track14._append_source(self.log, self.registry, f"tax.us.2025.f1098e.{tail}",
                                   self.statement_keys[statement], value,
                                   self._name(f"track5-{tail}-{statement}"))


# ---------------------------------------------------------------------------
# Running a package over a fresh recovery
# ---------------------------------------------------------------------------


def _corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        body = json.loads(path.read_text("utf-8"))
        if isinstance(body, dict) and isinstance(body.get("id"), str) and isinstance(body.get("version"), str):
            corpus[(body["id"], body["version"])] = body
    return corpus


class _Graph:
    def __init__(self, resolved_members: Any, package: dict[str, Any]) -> None:
        self.resolved_members = resolved_members
        self.package = package


class Outcome:
    """One run: both runners' results and the line 21 presentation."""

    def __init__(self, forward: RunResult, reference: RunResult, model: dict[str, Any],
                 page_html: str | None = None) -> None:
        self.forward = forward
        self.reference = reference
        self.model = model
        self.page_html = page_html

    @property
    def section(self) -> dict[str, Any]:
        [section] = [s for s in self.model["sections"] if s["field"]["id"] == "tax.us.2025.schedule1.line-21"]
        found: dict[str, Any] = section
        return found

    @property
    def line21(self) -> dict[str, Any]:
        resolved: dict[str, Any] = self.section["resolved"]
        return resolved

    def value(self) -> Any:
        return self.line21.get("value")

    def worksheet_row(self) -> dict[str, Any]:
        [row] = [r for r in self.forward.dispositions if r.get("artifact_id") == WORKSHEET]
        return row


def run_package(acts: tuple[dict[str, Any], ...], package: dict[str, Any], run_id: str) -> Outcome:
    """Validate, marshal as the coordinator does, run both runners, project line 21."""
    schemas = DerivationSchemas()
    validation = validate_package(package, _corpus(), schemas)
    if not validation.ok:
        raise AssertionError([(issue.member_id, issue.code, issue.detail) for issue in validation.issues])
    state = project(acts, schemas.registry)
    currency = compute_currency(state)
    resolved = _Graph(list(validation.resolved_members), package)
    material = _resolved_run_material(resolved)
    rules, parameters, families, mappings, fact_types, bindings, collect_names = material
    authorization = _resolve_run_authorization(
        acts, run_scope=SCOPE, scope_user=USER, rules=rules,
        corpus={member["id"]: member for member in resolved.resolved_members}, package=package,
    )
    context = marshal_live_run_context(
        run_id=run_id, state=state, currency=currency, rules=rules, parameters=parameters,
        claim_applicability=_statement_inclusion_applicability(acts, schemas.registry, state, currency),
        canon=load_canon(schemas),
        adoption_pin={"role": "adoption", "id": package["id"], "version": package["version"]},
        governance_pins=[], family_declarations=families, closure_mappings=mappings, fact_types=fact_types,
        input_bindings=bindings, collect_source_names=collect_names,
        emission_only_source_names=list(material.emission_only_names), authorization=authorization,
        reporting_year=2025, parameter_index=material.parameter_index,
    )._context
    forward, reference = run(context, schemas), run_reference(context, schemas)
    if track4.surface(forward) != track4.surface(reference):
        raise AssertionError("forward and reference runners disagree")
    model = build_presentation_model(run_id=run_id, resolved_members=resolved.resolved_members, state=state,
                                     publications=forward.publications, dispositions=forward.dispositions)
    return Outcome(forward, reference, model)


def run_live(acts: tuple[dict[str, Any], ...], run_id: str, *, render_page: bool = False) -> Outcome:
    """The production path: release resolution, live_coordinate_run, its presentation.

    The coordinator's own marshalled context is captured and also run on the
    reference runner; both runners must agree. The line 21 presentation is
    the one the coordinator wrote.
    """
    captured: list[Any] = []

    def spy(**kwargs: Any) -> Any:
        marshalled = marshal_live_run_context(**kwargs)
        captured.append(marshalled._context)
        return marshalled

    with mock.patch.object(live_module, "marshal_live_run_context", side_effect=spy), \
            tempfile.TemporaryDirectory(prefix="sli-track5-live-") as work:
        outcome = live_coordinate_run(
            WorkspaceCapability(Path(work) / "workspace"), repo_root=ROOT, authoritative_acts=acts,
            workspace_revision=len(acts), run_scope=SCOPE, scope_user=USER,
            request={"schema": "run-request.v1"}, run_id=run_id, governance_pins=[],
            surface=core_v1.SURFACE, output_name="track5.json",
        )
        if outcome.refusal is not None or outcome.presentation_path is None:
            raise AssertionError(f"current core refused: {outcome.refusal!r}")
        model = json.loads(outcome.presentation_path.read_text("utf-8"))
        page_html = None
        if render_page:
            from packages.derivation.live_session import _render_page

            page_html = _render_page(ROOT, WorkspaceCapability(Path(work) / "workspace"),
                                     outcome.presentation_path).decode("utf-8")
    [context] = captured
    schemas = DerivationSchemas()
    forward, reference = run(context, schemas), run_reference(context, schemas)
    if track4.surface(forward) != track4.surface(reference):
        raise AssertionError("forward and reference runners disagree")
    assert outcome.publications is not None
    if sorted(json.dumps(p.finding, sort_keys=True) for p in outcome.publications) != sorted(
            json.dumps(p.finding, sort_keys=True) for p in forward.publications):
        raise AssertionError("the coordinator's publications differ from the forward runner's")
    return Outcome(forward, reference, model, page_html)


def line21_text(outcome: Outcome) -> list[str]:
    """What line 21 says, one line per reason: the statement, then its sentence."""
    lines: list[str] = []
    for reason in outcome.line21.get("reasons", []):
        label = reason.get("statementLabel", {})
        name = " / ".join(part for part in (label.get("statement"), label.get("lender")) if part)
        lines.append(f"{name}: {reason['sentence']}" if name else reason["sentence"])
    return lines


def published(result: RunResult, symbol: str) -> dict[str, str]:
    return {subject: str(row["value"]) for subject, row in track4.published(result, symbol).items()}


def values_by_symbol(result: RunResult) -> dict[str, str]:
    return {str(pub.finding["symbol"]): str(pub.finding["value"]) for pub in result.publications}


# ---------------------------------------------------------------------------
# Worksheet selection, statement coverage, and provenance
# ---------------------------------------------------------------------------


class WorksheetSelection(unittest.TestCase):
    def _run(self, ws: Return, tag: str) -> Outcome:
        return run_live(ws.acts(), f"demo.run.track5.{tag}")

    def test_current_worksheet_reads_combined_standing_per_statement(self) -> None:
        worksheet = _load(WORKSHEET_FILE)
        self.assertEqual(worksheet["version"], core_v1.member_version(WORKSHEET))
        combined = next(path for path in worksheet["selection"]["paths"] if path["id"] == "combined")
        reads = {read["symbol"] for read in combined["reads_subject_results"]}
        self.assertEqual(reads, {
            COMBINED_STANDING, *(STATUS[tail] for tail in COMMON), _load(MARKER_REFUSAL)["publishes"],
        })

    def test_complete_older_answers_publish_and_pin_statement_results(self) -> None:
        for wages, amount, expected in ((50000, 3000.0, 2500), (90000, 2000.0, 1334)):
            with self.subTest(wages=wages):
                ws = Return(wages=wages, amounts={"cedar": amount})
                with ws.raw:
                    ws.old_answers("cedar")
                    outcome = self._run(ws, f"old-only-{expected}")
                    self.assertEqual(outcome.value(), expected)
                    self.assertEqual(outcome.line21["disposition"], "published_value")
                    finding = outcome.line21["act"]["finding"]
                    derived = {pin["id"] for pin in finding["pins"] if pin.get("origin") == "derived"}
                    symbols = (COMBINED_STANDING, *(STATUS[tail] for tail in COMMON))
                    self.assertEqual(derived, {
                        track4.published(outcome.forward, symbol)[ws.statement["cedar"]]["id"]
                        for symbol in symbols
                    })

    def test_older_answers_require_coverage_for_each_statement(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.old_answers("cedar")
            ws.old_answers("birch", skip=("no-qtp-earnings-used",))
            outcome = self._run(ws, "old-missing")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            row = outcome.worksheet_row()
            self.assertEqual((row["code"], row["missing"]), ("DEPENDENCY_INVALID", [ws.statement["birch"]]))
            self.assertEqual(track4.blocks(outcome.forward, STATUS_RULE["no-qtp-earnings-used"]),
                             {ws.statement["birch"]: ("DEPENDENCY_ABSENT", ["tax.us.2025.f1098e.no-qtp-earnings-used"])})
            # A missing answer is never read as no.
            self.assertNotEqual(row["code"], "SLI_UNIVERSAL_COMPONENT_VIOLATION")

    def test_older_no_on_common_answer_blocks_deduction(self) -> None:
        ws = Return()
        with ws.raw:
            ws.old_answers("cedar", values={"no-related-person-interest": "no"})
            row = self._run(ws, "old-no").worksheet_row()
            self.assertEqual(row["code"], "SLI_UNIVERSAL_COMPONENT_VIOLATION")

    def test_linked_case_publishes_and_pins_combined_standing_and_four_answers(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            outcome = self._run(ws, "new-plain")
            self.assertEqual(outcome.value(), 2500)
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "none"})
            combined = track4.published(outcome.forward, COMBINED_STANDING)[ws.statement["cedar"]]
            self.assertEqual(combined["value"], "none")
            finding = outcome.line21["act"]["finding"]
            derived = {pin["id"] for pin in finding["pins"] if pin.get("origin") == "derived"}
            commons = {track4.published(outcome.forward, STATUS[tail])[ws.statement["cedar"]]["id"] for tail in COMMON}
            self.assertEqual(derived, {combined["id"], *commons})
            standing = track4.published(outcome.forward, STANDING)[ws.statement["cedar"]]
            self.assertIn(standing["id"], track4.pin_ids(combined))
            conclusion = track4.published(outcome.forward, track4.CONCLUSION)[ws.statement["cedar"]]
            self.assertIn(conclusion["id"], track4.pin_ids(standing))

    def test_the_four_retained_answers_alone_do_not_establish_support(self) -> None:
        ws = Return()
        with ws.raw:
            ws.common_answers("cedar")
            outcome = self._run(ws, "common-only")
            # The four answers do not establish the loan relationship.
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "no-loan-link"})

    def test_a_missing_retained_answer_cannot_be_bypassed_by_link_support(self) -> None:
        for tail in COMMON:
            with self.subTest(tail=tail):
                ws = Return()
                with ws.raw:
                    ws.link("financing", "autumn", "autumn")
                    ws.link("statement-inclusion", "autumn", "cedar")
                    ws.answer("loan", "autumn", "yes")
                    ws.answer("enroll", "autumn", "yes")
                    ws.common_answers("cedar", skip=(tail,))
                    outcome = self._run(ws, f"new-missing-{tail}")
                    # Relationship support is favorable; the missing answer still refuses.
                    self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "none"})
                    row = outcome.worksheet_row()
                    self.assertEqual((row["code"], row["missing"]), ("DEPENDENCY_INVALID", [ws.statement["cedar"]]))
                    self.assertEqual(track4.blocks(outcome.forward, STATUS_RULE[tail]),
                                     {ws.statement["cedar"]: ("DEPENDENCY_ABSENT", [f"tax.us.2025.f1098e.{tail}"])})

    def test_a_negative_retained_answer_cannot_be_bypassed_by_link_support(self) -> None:
        for tail in COMMON:
            with self.subTest(tail=tail):
                ws = Return()
                with ws.raw:
                    ws.link("financing", "autumn", "autumn")
                    ws.link("statement-inclusion", "autumn", "cedar")
                    ws.answer("loan", "autumn", "yes")
                    ws.answer("enroll", "autumn", "yes")
                    ws.common_answers("cedar", values={tail: "no"})
                    outcome = self._run(ws, f"new-no-{tail}")
                    self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "none"})
                    self.assertEqual(outcome.worksheet_row()["code"], "SLI_UNIVERSAL_COMPONENT_VIOLATION")

    def test_a_second_statement_beside_a_supported_one_needs_its_own_retained_answers(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            ws.common_answers("birch", skip=("no-related-person-interest",))
            outcome = self._run(ws, "second-missing")
            self.assertEqual(published(outcome.forward, STANDING),
                             {ws.statement["cedar"]: "none", ws.statement["birch"]: "none"})
            row = outcome.worksheet_row()
            self.assertEqual((row["code"], row["missing"]), ("DEPENDENCY_INVALID", [ws.statement["birch"]]))
            # Birch's no is not rescued by Cedar's yes either.
            ws.old_answers("birch", skip=(REPLACED, *[t for t in COMMON if t != "no-related-person-interest"]),
                           values={"no-related-person-interest": "no"})
            self.assertEqual(self._run(ws, "second-no").worksheet_row()["code"], "SLI_UNIVERSAL_COMPONENT_VIOLATION")
            ws.old_answers("birch", skip=(REPLACED, *[t for t in COMMON if t != "no-related-person-interest"]))
            self.assertEqual(self._run(ws, "second-yes").value(), 2300)

    def test_affirmative_older_answer_and_supported_link_can_coexist(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            ws.old_answers("cedar", skip=COMMON)
            outcome = self._run(ws, "both-affirmative")
            self.assertEqual(published(outcome.forward, COMBINED_STANDING), {ws.statement["cedar"]: "none"})
            self.assertEqual(outcome.value(), 2500)

    def test_denied_link_allows_affirmative_older_answer_to_supply_support(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            ws.old_answers("cedar", skip=COMMON)
            ws.outcome("statement-inclusion", "autumn", "cedar", "no")
            outcome = self._run(ws, "denied-with-older-answer")
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "no-loan-link"})
            self.assertEqual(published(outcome.forward, COMBINED_STANDING), {ws.statement["cedar"]: "none"})
            self.assertEqual(outcome.value(), 2500)

    def test_closed_empty_publishes_zero(self) -> None:
        ws = Return(amounts={})
        with ws.raw:
            outcome = self._run(ws, "closed-empty")
            self.assertEqual(outcome.value(), 0)
            self.assertEqual(outcome.line21["disposition"], "closure_backed_zero")

    def test_unanswered_statement_with_no_link_blocks(self) -> None:
        ws = Return()
        with ws.raw:
            outcome = self._run(ws, "neither")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(outcome.worksheet_row()["code"], "DEPENDENCY_INVALID")
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "no-loan-link"})

    def test_an_unrelated_supported_statement_never_rescues_a_blocked_one(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.common_answers("birch")
            outcome = self._run(ws, "unrelated")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(published(outcome.forward, STANDING),
                             {ws.statement["cedar"]: "none", ws.statement["birch"]: "enrollment-answer-missing"})
            ws.answer("enroll", "spring", "yes")
            self.assertEqual(self._run(ws, "unrelated-answered").value(), 2300)

    def test_a_stale_schooling_refuses_naming_its_statement(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            ws.retract_source(ws.school["autumn"])
            outcome = self._run(ws, "stale-schooling")
            row = outcome.worksheet_row()
            self.assertEqual((row["code"], row["missing"]), ("DEPENDENCY_INVALID", [ws.statement["cedar"]]))
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["birch"]: "none"})


class LinkLifecycle(unittest.TestCase):
    """Sentence 8: a corrected answer changes the deduction, through the production path."""

    def _run(self, ws: Return, tag: str) -> Outcome:
        return run_live(ws.acts(), f"demo.run.track5.{tag}")

    def test_plain_case_and_phase_out(self) -> None:
        for wages, amount, expected in ((50000, 3000.0, 2500), (90000, 2000.0, 1334)):
            with self.subTest(wages=wages):
                ws = Return(wages=wages, amounts={"cedar": amount})
                with ws.raw:
                    ws.plain()
                    outcome = self._run(ws, f"plain-{expected}")
                    self.assertEqual(outcome.value(), expected)
                    self.assertEqual(outcome.line21["disposition"], "published_value")

    def test_an_amount_only_correction_changes_the_deduction(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            self.assertEqual(self._run(ws, "before-correction").value(), 2500)
            ws.reviewed_amount_only("cedar", 1000.0)
            self.assertEqual(self._run(ws, "amount-only").value(), 1000)

    def test_correcting_a_link_away_blocks_and_restoring_it_returns_the_deduction(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            self.assertEqual(self._run(ws, "linked").value(), 2500)
            ws.outcome("statement-inclusion", "autumn", "cedar", "no")
            away = self._run(ws, "link-away")
            self.assertEqual(away.line21["disposition"], "blocked")
            self.assertEqual(published(away.forward, STANDING), {ws.statement["cedar"]: "no-loan-link"})
            ws.link("statement-inclusion", "autumn", "cedar", "yes")
            self.assertEqual(self._run(ws, "link-restored").value(), 2500)

    def test_withdrawing_a_link_blocks_and_restoring_it_returns_the_deduction(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            ws.outcome("statement-inclusion", "autumn", "cedar", "withdrawn")
            withdrawn = self._run(ws, "link-withdrawn")
            self.assertEqual(published(withdrawn.forward, STANDING), {ws.statement["cedar"]: "inclusion-withdrawn"})
            self.assertEqual(withdrawn.line21["disposition"], "blocked")
            ws.link("statement-inclusion", "autumn", "cedar", "yes")
            self.assertEqual(self._run(ws, "withdrawn-restored").value(), 2500)

    def test_the_owners_mixed_applicability_case_blocks(self) -> None:
        ws = Return(amounts={"cedar": 1500.0})
        with ws.raw:
            ws.plain()
            ws.unscoped_rewrite("cedar", 1800.0)
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "cedar")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            outcome = self._run(ws, "mixed-applicability")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(published(outcome.forward, STANDING),
                             {ws.statement["cedar"]: "applicability-unestablished"})

    def test_missing_borrowing_answer_vocabulary_blocks(self) -> None:
        ws = Return(bundle_version="v1")
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.common_answers("cedar")
            outcome = self._run(ws, "bundle-v1")
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertEqual(published(outcome.forward, STANDING), {ws.statement["cedar"]: "loan-cost-answer-missing"})


CEDAR = "2025 Form 1098-E from Cedar / Cedar Servicing"
BIRCH = "2025 Form 1098-E from Birch / Birch Servicing"


def _declared_sentences() -> set[str]:
    """Every sentence the line 21 reasons may show: declared on a citizen, never composed."""
    sentences: set[str] = set()
    for bundle in ("sli-worksheet-inputs.bundle.json", "sli-combined-standing.bundle.json"):
        for fact_type in _load(bundle)["fact_types"]:
            sentences.update(entry["description"] for entry in fact_type["value_schema"].get("oneOf", [])
                             if "description" in entry)
    for name in (*(f"rule.sli-answer-status-{tail}.json" for tail in ANSWER_TAILS),
                 "rule.sli-statement-line21-standing.json", COMBINED_STANDING_FILE, WORKSHEET_FILE, MARKER_REFUSAL):
        sentences.add(_load(name)["wording"])
    return sentences


def _marker(ws: Return, statement: str, borrowing: str) -> str:
    """The run-only marker subject replay puts in place of one unresolved inclusion."""
    from packages.tax.sli_relationship_recording import INCLUSION_APPLICABILITY_UNESTABLISHED

    keys = (*ws.statement_keys[statement], ("borrowing", ws.borrowing[borrowing]))
    return fact_id_for(INCLUSION_APPLICABILITY_UNESTABLISHED, keys)


class LineReasons(unittest.TestCase):
    """What a person reads on a blocked line 21, from the coordinator's presentation."""

    def _text(self, ws: Return, tag: str) -> list[str]:
        outcome = run_live(ws.acts(), f"demo.run.track5.reasons.{tag}")
        self.assertEqual(outcome.line21["disposition"], "blocked")
        declared = _declared_sentences()
        for reason in outcome.line21["reasons"]:
            self.assertIn(reason["sentence"], declared)
        return line21_text(outcome)

    def test_every_blocking_combined_standing_has_a_sentence(self) -> None:
        standing = next(
            fact_type for fact_type in _load("sli-combined-standing.bundle.json")["fact_types"]
            if fact_type["id"] == COMBINED_STANDING
        )["value_schema"]
        described = {entry["const"] for entry in standing["oneOf"] if "description" in entry}
        self.assertEqual(described, set(standing["enum"]) - {"none"})
        bundle = {ft["id"]: ft for ft in _load("sli-worksheet-inputs.bundle.json")["fact_types"]}
        for tail in COMMON:
            [entry] = [e for e in bundle[STATUS[tail]]["value_schema"]["oneOf"] if "description" in e]
            self.assertEqual(entry["const"], "no")

    def test_missing_common_answers_name_the_statement_and_never_read_as_no(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.old_answers("cedar")
            ws.old_answers("birch", skip=("no-qtp-earnings-used", "no-related-person-interest"))
            self.assertEqual(self._text(ws, "old-missing"), [
                f"{BIRCH}: This statement has no answer yet to: is any of this interest on a loan from a relative "
                "or other related person? Answer it for this statement. A missing answer is not treated as no.",
                f"{BIRCH}: This statement has no answer yet to: were earnings from a qualified tuition program "
                "(a 529 plan) used to pay any of this interest? Answer it for this statement. "
                "A missing answer is not treated as no.",
            ])

    def test_older_no_names_the_statement_even_with_a_supported_link(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            ws.old_answers("cedar", skip=COMMON, values={REPLACED: "no"})
            self.assertEqual(self._text(ws, "older-no"), [
                f"{CEDAR}: You answered no on this statement: the older answer stands. "
                "This result does not assume why you answered no. Later detail does not replace that answer.",
            ])

    def test_unlinked_statement_and_denied_link_have_named_reasons(self) -> None:
        no_link = (f"{CEDAR}: No student loan is linked to this statement. "
                   "Say which student loan this statement covers.")
        ws = Return()
        with ws.raw:
            ws.common_answers()
            self.assertEqual(self._text(ws, "neither"), [
                f"{CEDAR}: This statement is missing an answer or a loan link. Nothing is assumed.",
            ])
            ws.plain()
            ws.outcome("statement-inclusion", "autumn", "cedar", "no")
            self.assertEqual(self._text(ws, "away"), [no_link])

    def test_the_owners_mixed_applicability_case(self) -> None:
        ws = Return(amounts={"cedar": 1500.0})
        with ws.raw:
            ws.plain()
            ws.unscoped_rewrite("cedar", 1800.0)
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "cedar")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            self.assertEqual(self._text(ws, "mixed"), [
                f"{CEDAR}: The statement this link was confirmed against changed or was removed. "
                "Confirm the link again.",
            ])

    def test_a_stale_schooling_names_only_its_statement(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            ws.retract_source(ws.school["autumn"])
            self.assertEqual(self._text(ws, "stale"), [
                f"{CEDAR}: {_load(COMBINED_STANDING_FILE)['wording']}",
            ])

    def test_a_retained_answer_missing_or_no_on_a_second_statement(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.answer("enroll", "spring", "yes")
            ws.common_answers("birch", skip=("no-related-person-interest",))
            self.assertEqual(self._text(ws, "common-missing"), [
                f"{BIRCH}: This statement has no answer yet to: is any of this interest on a loan from a relative "
                "or other related person? Answer it for this statement. A missing answer is not treated as no.",
            ])
            ws.old_answers("birch", skip=(REPLACED, *[t for t in COMMON if t != "no-related-person-interest"]),
                           values={"no-related-person-interest": "no"})
            self.assertEqual(self._text(ws, "common-no"), [
                f"{BIRCH}: You answered that some of this interest is on a loan from a relative or other related "
                "person. The deduction is not worked out here when that is so. If that answer is wrong, change it.",
            ])

    def test_an_unrelated_supported_statement_is_not_named(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.link("financing", "spring", "spring")
            ws.link("statement-inclusion", "spring", "birch")
            ws.answer("loan", "spring", "yes")
            ws.common_answers("birch")
            self.assertEqual(self._text(ws, "unrelated"), [
                f"{BIRCH}: The loan on this statement has no answer yet to: was the student enrolled at least "
                "half-time in a degree or certificate program during the schooling it paid for? Answer that "
                "question. A missing answer is not treated as no.",
            ])

    def test_missing_borrowing_answer_reason_names_the_statement(self) -> None:
        # The adopted relationship vocabulary does not declare the borrowing answers.
        ws = Return(bundle_version="v1")
        with ws.raw:
            ws.link("financing", "autumn", "autumn")
            ws.link("statement-inclusion", "autumn", "cedar")
            ws.common_answers("cedar")
            self.assertEqual(self._text(ws, "bundle-v1"), [
                f"{CEDAR}: The loan on this statement has no answer yet to: did it pay only for school costs? "
                "Answer that question. A missing answer is not treated as no.",
            ])

    def test_a_published_line_carries_no_reasons(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            outcome = run_live(ws.acts(), "demo.run.track5.reasons.published")
            self.assertNotIn("reasons", outcome.line21)

    def test_retracting_the_only_statement_publishes_closed_empty_zero(self) -> None:
        ws = Return()
        with ws.raw:
            ws.plain()
            ws.retract_source(ws.statement["cedar"])
            outcome = run_live(ws.acts(), "demo.run.track5.sole-retracted-statement")

            self.assertEqual(outcome.line21["disposition"], "closure_backed_zero")
            self.assertEqual(outcome.value(), 0)
            self.assertNotIn("reasons", outcome.line21)
            # Replay still records the stale inclusion even on the empty worksheet route.
            marker_rule = _load(MARKER_REFUSAL)
            [row] = [row for row in outcome.forward.dispositions if row["artifact_id"] == marker_rule["id"]]
            self.assertEqual(row["symbol"], f"{marker_rule['publishes']}|{_marker(ws, 'cedar', 'autumn')}")
            self.assertEqual(row["code"], "DEPENDENCY_INVALID")
            self.assertIn(ws.claims[("statement-inclusion", "autumn", "cedar")], track4.pin_ids(row))

    def test_retracted_statement_names_only_it_and_keeps_the_other_statement_supported(self) -> None:
        ws = Return(amounts={"cedar": 1500.0, "birch": 800.0})
        with ws.raw:
            ws.plain()
            ws.plain("spring", "spring", "birch")
            before = run_live(ws.acts(), "demo.run.track5.retracted-statement-before")
            before_standing = published(before.forward, STANDING)
            # Two supported statements still deduct: the gate adds no refusal.
            self.assertEqual(before.line21["disposition"], "published_value")
            self.assertEqual(before.value(), 2300)
            ws.retract_source(ws.statement["cedar"])
            outcome = run_live(ws.acts(), "demo.run.track5.retracted-statement", render_page=True)

            # Birch alone would deduct 800; Cedar's unresolved inclusion blocks it.
            self.assertEqual(outcome.line21["disposition"], "blocked")
            self.assertNotIn("value", outcome.line21)
            self.assertEqual(outcome.worksheet_row()["missing"], [_marker(ws, "cedar", "autumn")])
            after_standing = published(outcome.forward, STANDING)
            self.assertEqual(before_standing, {ws.statement["cedar"]: "none", ws.statement["birch"]: "none"})
            self.assertEqual(after_standing, {ws.statement["birch"]: before_standing[ws.statement["birch"]]})
            self.assertEqual(line21_text(outcome), [
                f"{CEDAR}: The statement this link was confirmed against changed or was removed. "
                "Confirm the link again.",
            ])
            page_html = outcome.page_html
            assert page_html is not None
            from tests.test_sli_line21_page_reasons import BROWSER, _line_text

            if BROWSER is None:
                self.skipTest("no headless Chromium available for visible-page assertion")
            with tempfile.TemporaryDirectory(prefix="sli-track5-rendered-page-") as temporary:
                page_path = Path(temporary) / "page.html"
                page_path.write_text(page_html, encoding="utf-8")
                with browser_startup_slot():
                    rendered = subprocess.run(
                        [BROWSER, "--headless", "--disable-gpu", "--no-sandbox",
                         f"--user-data-dir={temporary}/profile", "--virtual-time-budget=5000",
                         "--dump-dom", page_path.as_uri()],
                        capture_output=True, text=True, timeout=60, check=True,
                    )
            visible_line = _line_text(rendered.stdout, outcome.section["field"]["label"])
            self.assertIn("Why: 2025 Form 1098-E from Cedar, Cedar Servicing: The statement this link was "
                          "confirmed against changed or was removed. Confirm the link again.", visible_line)


if __name__ == "__main__":
    unittest.main()
