"""Track 1: Schedule 1 absence succession — admission, worksheet, live evidence."""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.production_resolver import PublicationSurface
from packages.kernel.currency import compute_currency
from packages.kernel.facts import facts_of
from packages.kernel.findings import project
from packages.kernel.schema_registry import SchemaRegistry
from packages.tax.loader import TAX_CONTENT_DIR
from packages.tax.schedule1_adjustments_succession import (
    LINE21_STANDIN_ID,
    MIGRATION_ID,
    NO_RRB_ID,
    NON_SCHEDULE1_SCOPE_IDS,
    PAIRS,
    PREDECESSOR_IDS,
    SUCCESSOR_BUNDLE_ID,
    SUCCESSOR_IDS,
)
from tests import core_v1
from tests.helpers import schedule1_adjustments as adjustments
from tests.helpers.current_core_upgrade import finish
from tests.test_form1099g_box1_schedule1_line7 import _act, _attested, _disposition, _published_numeric
from tests.test_ssa1099_benefits_line6_track2 import (
    _renumber,
    _ssa_acts,
)
from tests.test_ssa_no_activity_line6b_track1 import (
    USER,
    SCOPE,
    WORKSHEET_ONLY_TOKENS,
    line6b_rows,
    worksheet_rows,
)

ROOT = Path(__file__).resolve().parent.parent
CONTENT = TAX_CONTENT_DIR
WORKSHEET = "rule.ss-benefits-worksheet.json"
EFFECTIVE_SUCCESSORS = {symbol + "-effective" for symbol in SUCCESSOR_IDS}


def _load(name: str) -> dict[str, Any]:
    return core_v1.load_content(name)


def _corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        if path.name.startswith("package.") or path.name.startswith("published-packages"):
            continue
        try:
            citizen = json.loads(path.read_text("utf-8"))
        except json.JSONDecodeError:
            continue
        if isinstance(citizen, dict) and "id" in citizen and "version" in citizen:
            corpus[(citizen["id"], citizen["version"])] = citizen
    return corpus


def _surface() -> PublicationSurface:
    return core_v1.SURFACE


def _migration_act(index: int) -> dict[str, Any]:
    return _act(index, "migration-adoption", {"migration": _load("schedule1-adjustments-scope.succession.json")})


def _successor_bundle_act(index: int) -> dict[str, Any]:
    return _act(index, "bundle-adoption", {"bundle": _load("schedule1-adjustments-scope.bundle.json")})


def build_successor_acts(
    *,
    drop_tokens: tuple[str, ...] = (),
    extra: list[dict[str, object]] | None = None,
    **kwargs: Any,
) -> list[dict[str, object]]:
    """Complete the current SSA return, leaving worksheet-only answers out on demand."""
    acts = _ssa_acts(**kwargs)
    drop_ids = {
        item for item in (*SUCCESSOR_IDS, *NON_SCHEDULE1_SCOPE_IDS)
        if item.rsplit(".", 1)[-1] in drop_tokens
    }
    kept = []
    for item in acts:
        payload = cast(dict[str, Any], item.get("payload", {}))
        finding = cast(dict[str, Any], payload.get("finding", {}))
        if str(finding.get("fact_id", "")).split("|", 1)[0] not in drop_ids:
            kept.append(item)
    result = cast(list[dict[str, object]], finish(
        kept, note="demo.ssa.scope", actor=USER, withhold=tuple(sorted(drop_ids)),
    ))
    return _renumber([*result[:-1], *(extra or []), result[-1]])


def _legacy_answers() -> list[dict[str, object]]:
    """A synthetic record using the still-recognized predecessor identities."""
    current = {fact["id"]: fact for fact in _load("schedule1-adjustments-scope.bundle.json")["fact_types"]}
    legacy = {
        "schema": "bundle.v1", "id": "demo.ssa.predecessors", "version": "v1",
        "label": "Synthetic legacy worksheet answers",
        "fact_types": [{**current[successor], "id": predecessor} for predecessor, successor in PAIRS],
    }
    acts = [_act(0, "bundle-adoption", {"bundle": legacy})]
    for index, predecessor in enumerate(PREDECESSOR_IDS, 1):
        finding = _attested(f"demo.ssa.predecessor.{index}", f"{predecessor}|tax-year=2025", "yes")
        acts.append(_act(index, "assertion", {"finding": finding}))
    return acts


def execute(acts: list[dict[str, object]], run_id: str) -> tuple[dict[str, Any], dict[str, Any] | None, str | None]:
    with TemporaryDirectory() as tmp:
        result = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=acts,
            workspace_revision=len(acts),
            run_scope=SCOPE,
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=_surface(),
            output_name="out.json",
        )
        if result.refusal is not None:
            return {}, None, str(result.refusal)
        assert result.output_path is not None and result.presentation_path is not None
        return (
            json.loads(result.output_path.read_text("utf-8")),
            json.loads(result.presentation_path.read_text("utf-8")),
            None,
        )


class TestPublishedCitizens(unittest.TestCase):
    def test_successor_bundle_has_the_successors_and_amounts_and_no_predecessors(self) -> None:
        bundle = _load("schedule1-adjustments-scope.bundle.json")
        self.assertEqual(bundle["id"], SUCCESSOR_BUNDLE_ID)
        self.assertEqual(bundle["schema"], "bundle.v1")
        ids = [ft["id"] for ft in bundle["fact_types"]]
        self.assertEqual(tuple(ids), (*SUCCESSOR_IDS, *adjustments.AMOUNTS, *adjustments.IRA_ANSWERS, adjustments.IRA_OTHER_PAY))
        for predecessor in PREDECESSOR_IDS:
            self.assertNotIn(predecessor, ids)
        self.assertNotIn(NO_RRB_ID, ids)
        for other in NON_SCHEDULE1_SCOPE_IDS:
            self.assertNotIn(other, ids)
        for fact_type in bundle["fact_types"]:
            self.assertEqual(fact_type["schema"], "fact-type.v1")
            if fact_type["id"] in (*SUCCESSOR_IDS, *adjustments.IRA_ANSWERS):
                self.assertEqual(fact_type["value_schema"]["enum"], ["yes", "no"])
            else:
                self.assertEqual(fact_type["value_schema"], {"type": "number", "minimum": 0})
            self.assertEqual(fact_type["identity_keys"], [{"kind": "literal", "name": "tax-year", "values": ["2025"]}])
            self.assertNotIn("Social Security Benefits Worksheet", fact_type["title"])

    def test_migration_names_exactly_the_pairs(self) -> None:
        migration = _load("schedule1-adjustments-scope.succession.json")
        self.assertEqual(migration["id"], MIGRATION_ID)
        self.assertEqual(migration["finding_mapping"], {"policy": "presented-claim"})
        pairs = [(p["predecessor"], p["successor"]) for p in migration["pairs"]]
        self.assertEqual(tuple(pairs), PAIRS)
        named = {p["predecessor"] for p in migration["pairs"]}
        self.assertNotIn(NO_RRB_ID, named)
        self.assertTrue(set(NON_SCHEDULE1_SCOPE_IDS).isdisjoint(named))

    def test_worksheet_uses_current_dependencies_only_on_the_nonempty_route(self) -> None:
        worksheet = _load(WORKSHEET)
        self.assertIn(NO_RRB_ID + "-resolved", worksheet["requires"])
        guard = next(arg for arg in worksheet["when"]["args"] if arg["op"] == "conditional_dependency_set")
        recorded, above_zero = guard["condition"]["args"]
        self.assertEqual(recorded["left"]["source_set"], "tax.us.2025.ssa1099.benefits")
        self.assertEqual(above_zero["left"]["name"], "tax.us.2025.social-security.line6a")
        self.assertEqual({(test["cmp"], test["right"]) for test in (recorded, above_zero)}, {("gt", 0)})
        names = {member["name"] for member in guard["members"] if "name" in member}
        self.assertIn(adjustments.TOTAL, names)
        total = _load("rule.schedule1-adjustments-before-ira.v1.json")
        self.assertTrue(EFFECTIVE_SUCCESSORS <= set(total["requires"]))
        self.assertTrue(set(PREDECESSOR_IDS).isdisjoint(names))
        self.assertNotIn(NO_RRB_ID, names)
        self.assertNotIn(NO_RRB_ID + "-resolved", names)


class TestPackageAdmission(unittest.TestCase):
    def setUp(self) -> None:
        self.schemas = DerivationSchemas()
        self.corpus = _corpus()
        self.package = core_v1.package()

    def test_current_package_validates(self) -> None:
        result = validate_package(self.package, self.corpus, self.schemas)
        self.assertTrue(result.ok, result.issues)

    def test_rejects_migration_that_names_no_rrb(self) -> None:
        mutant = copy.deepcopy(self.package)
        migration = copy.deepcopy(self.corpus[(MIGRATION_ID, "v1")])
        migration["pairs"][0]["predecessor"] = NO_RRB_ID
        self.corpus[(MIGRATION_ID, "v1")] = migration
        result = validate_package(mutant, self.corpus, self.schemas)
        codes = {issue.code for issue in result.issues}
        self.assertNotIn("PACKAGE_SCHEMA_INVALID", codes, result.issues)
        self.assertIn("MIGRATION_PREDECESSOR_SET_INVALID", codes, result.issues)
        self.assertIn("MIGRATION_FORBIDDEN_PREDECESSOR", codes, result.issues)

    def test_rejects_package_that_claims_succession_without_the_migration(self) -> None:
        mutant = copy.deepcopy(self.package)
        mutant["members"] = [m for m in mutant["members"] if m["id"] != MIGRATION_ID]
        mutant["entrypoints"] = [e for e in mutant["entrypoints"] if e["id"] != MIGRATION_ID]
        result = validate_package(mutant, self.corpus, self.schemas)
        self.assertIn("SUCCESSION_PACKAGE_INCOMPLETE", {issue.code for issue in result.issues})

    def test_rejects_worksheet_still_bound_to_predecessor_ids(self) -> None:
        worksheet = _load(WORKSHEET)
        guard = next(arg for arg in worksheet["when"]["args"] if arg["op"] == "conditional_dependency_set")
        guard["members"].append({"op": "ref", "name": PREDECESSOR_IDS[0]})
        check = worksheet["when"]["args"][-1]["args"][-1]["args"]
        check.append({
            "op": "categorical_compare", "cmp": "eq",
            "left": {"op": "ref", "name": PREDECESSOR_IDS[0]},
            "right": {
                "op": "category_literal", "fact_type": {"id": PREDECESSOR_IDS[0], "version": "v1"},
                "value": "yes",
            },
        })
        self.corpus[(worksheet["id"], worksheet["version"])] = worksheet
        result = validate_package(self.package, self.corpus, self.schemas)
        self.assertIn("CONDITIONAL_DEPENDENCY_MEMBER_FACT_TYPE_ABSENT", {issue.code for issue in result.issues})



class TestLiveEvidence(unittest.TestCase):
    def test_fresh_successor_package_empty_route_still_publishes_zero(self) -> None:
        acts = build_successor_acts(drop_tokens=WORKSHEET_ONLY_TOKENS, benefits=[], close=True)
        report, model, refusal = execute(acts, "succession.fresh-empty")
        self.assertIsNone(refusal, refusal)
        assert model is not None
        rows = line6b_rows(report)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].get("disposition"), "published")
        self.assertEqual(_published_numeric(model, "line-6b"), 0)
        self.assertEqual(_disposition(model, "line-6b"), "computed_zero")

    def test_no_schedule1_return_is_not_asked_the_successors(self) -> None:
        worksheet = _load(WORKSHEET)
        self.assertTrue(set(SUCCESSOR_IDS).isdisjoint(set(worksheet["requires"])))
        acts = build_successor_acts(drop_tokens=WORKSHEET_ONLY_TOKENS, benefits=[], close=True)
        report, _model, refusal = execute(acts, "succession.no-extra-ask")
        self.assertIsNone(refusal, refusal)
        rows = worksheet_rows(report)
        self.assertEqual(rows[0].get("disposition"), "published")
        pin_ids = {pin["id"] for pin in rows[0].get("pins", [])}
        for successor in SUCCESSOR_IDS:
            self.assertNotIn(successor, pin_ids)

    def test_upgrade_displaces_predecessor_yes_and_leaves_no_rrb(self) -> None:
        current = build_successor_acts(benefits=[], close=True)
        acts = _renumber([*_legacy_answers(), *current[:-1], _migration_act(0), current[-1]])
        state = project(tuple(cast(dict[str, Any], a) for a in acts), SchemaRegistry())
        lattice = facts_of(state.fact_state)
        for predecessor in PREDECESSOR_IDS:
            self.assertNotIn(predecessor, state.fact_state.fact_types)
            self.assertFalse(any(fact.fact_type_id == predecessor for fact in lattice.values()))
        self.assertIn(NO_RRB_ID, state.fact_state.fact_types)
        for other in NON_SCHEDULE1_SCOPE_IDS:
            self.assertIn(other, state.fact_state.fact_types)
        view = compute_currency(state)
        for finding in state.findings.values():
            type_id = finding["fact_id"].split("|", 1)[0]
            if type_id in PREDECESSOR_IDS:
                self.assertIn(finding["id"], view.displaced_finding_ids)
        presented_preds = {c["predecessor_fact_id"].split("|", 1)[0] for c in state.presented_successor_claims}
        self.assertEqual(presented_preds, set(PREDECESSOR_IDS))
        self.assertNotIn(NO_RRB_ID, presented_preds)

    def test_package_omission_without_migration_act_leaves_findings_current(self) -> None:
        """Negatives: F(P) / package-dictionary omission is not retirement."""
        acts = _legacy_answers()
        state = project(tuple(cast(dict[str, Any], a) for a in acts), SchemaRegistry())
        view = compute_currency(state)
        predecessor_findings = [
            finding["id"]
            for finding in state.findings.values()
            if finding["fact_id"].split("|", 1)[0] in PREDECESSOR_IDS
        ]
        self.assertTrue(predecessor_findings)
        for finding_id in predecessor_findings:
            self.assertIn(finding_id, view.current_finding_ids)

    def test_line21_standin_does_not_revive_predecessors_or_touch_no_rrb(self) -> None:
        standin_type = {
            "schema": "fact-type.v1",
            "id": LINE21_STANDIN_ID,
            "version": "v1",
            "title": "Synthetic Schedule 1 line 21 stand-in; not Form 1098-E.",
            "nature": "determinable",
            "identity_keys": [{"kind": "literal", "name": "tax-year", "values": ["2025"]}],
            "value_schema": {"type": "string", "enum": ["yes", "no"]},
            "supersession": {"policy": "free"},
        }
        standin_bundle = {
            "schema": "bundle.v1",
            "id": "demo.schedule1-adjustments-scope.line21-standin.vocabulary",
            "version": "v1",
            "label": "Synthetic line-21 stand-in vocabulary",
            "fact_types": [standin_type],
        }
        extra = [
            _act(0, "bundle-adoption", {"bundle": standin_bundle}),
            _act(
                0,
                "assertion",
                {
                    "finding": {
                        "schema": "finding.v1",
                        "id": "demo.standin.line21.yes",
                        "fact_id": f"{LINE21_STANDIN_ID}|tax-year=2025",
                        "value": "yes",
                        "basis": "attested",
                        "evidence_ids": [],
                    }
                },
            ),
        ]
        acts = build_successor_acts(
            drop_tokens=WORKSHEET_ONLY_TOKENS,
            benefits=[],
            close=True,
            extra=[_migration_act(0), *extra],
        )
        state = project(tuple(cast(dict[str, Any], a) for a in acts), SchemaRegistry())
        for predecessor in PREDECESSOR_IDS:
            self.assertNotIn(predecessor, state.fact_state.fact_types)
        self.assertIn(NO_RRB_ID, state.fact_state.fact_types)
        self.assertIn(LINE21_STANDIN_ID, state.fact_state.fact_types)
        for successor in SUCCESSOR_IDS:
            self.assertIn(successor, state.fact_state.fact_types)
        report, model, refusal = execute(acts, "succession.line21-standin")
        self.assertIsNone(refusal, refusal)
        assert model is not None
        rows = line6b_rows(report)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].get("disposition"), "published")
        self.assertEqual(_published_numeric(model, "line-6b"), 0)
        self.assertEqual(_disposition(model, "line-6b"), "computed_zero")
