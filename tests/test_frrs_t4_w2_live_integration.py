"""Track 4: core v1 closure and capability-gated live integration.

All bodies are synthetic.  These tests never create a real workspace or carry
an external locator: temporary directories receive only the demo analogue.
"""

from __future__ import annotations

import copy
import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import GuardIntegrityError, InstalledEnvelopeGuards, ResidencyViolation, WorkspaceCapability, bootstrap_workspace
from packages.derivation.loader import DerivationSchemas
from packages.derivation.loader import load_canon
from packages.derivation.marshal import MarshalledRunContext
from packages.derivation.package_validation import load_published_citizen_checksums, validate_package
from packages.derivation.production_resolver import PublicationSurface, Refusal, ResolvedGraph, resolve_production_package
from packages.derivation.source_authority import ClosureFindingRecord, resolve_closure_admissions
from packages.derivation.runner import InputFinding, RunContext, SourceFact, run
from packages.tax.loader import load_closure_mappings
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return
from tests.test_refund_or_amount_owed_track1 import _finish


REPO = Path(__file__).resolve().parent.parent
CONTENT = core_v1.CONTENT
T3 = REPO / "packages" / "sample_data" / "frrs_t3"
USER = "demo.user.filer-1"


def _act(name: str) -> dict[str, object]:
    if name in ("adopt-core-v2-current.json", "adopt-core-v3-current.json", "adopt-interest-v2-current.json"):
        scope = {"jurisdiction": "us", "year": "2051"} if "v2" in name and "core" in name else (
            {"jurisdiction": "us", "year": "2052"} if "v3" in name else {"jurisdiction": "us", "year": "2025"}
        )
        return {
            "schema": "act.v1",
            "act_id": f"demo.adopt.{name}",
            "kind": "package-adoption",
            "actor": USER,
            "at": "2026-07-18T00:00:01Z",
            "committed_against": 0,
            "payload": core_v1.adoption_payload(revision=1, scope=scope, note=name),
        }
    return cast(dict[str, object], json.loads((T3 / "adoptions" / name).read_text("utf-8")))


def _surface(member_dir: Path | None = None) -> PublicationSurface:
    return PublicationSurface(core_v1.RELEASE.parent, core_v1.REGISTRY, member_dir or CONTENT)


def _live_act(index: int, kind: str, payload: dict[str, object]) -> dict[str, object]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.live.act.{index:03d}",
        "kind": kind,
        "actor": USER,
        "at": f"2026-07-18T00:00:{index:02d}Z",
        "committed_against": index,
        "payload": payload,
    }


def _attested_finding(finding_id: str, fact_id: str, value: object) -> dict[str, object]:
    return {
        "schema": "finding.v1",
        "id": finding_id,
        "fact_id": fact_id,
        "value": value,
        "basis": "attested",
        "evidence_ids": [],
    }


def _v1_authoritative_acts(*, with_w2_member: bool = True) -> list[dict[str, object]]:
    """A complete synthetic live record on core v1: facts, horizons, closures, adoption."""
    base = [
        act for act in base_return()
        if not (isinstance((act.get("payload") or {}).get("family"), dict) and act["payload"]["family"].get("id") == "tax.us.2025.w2")
        and not (
            isinstance((act.get("payload") or {}).get("finding"), dict)
            and (str(act["payload"]["finding"].get("fact_id", "")).startswith("tax.us.2025.w2.source-closure|")
                 or "w2-slip=demo.cgd.t2.w2," in str(act["payload"]["finding"].get("fact_id", "")))
        )
    ]

    def add(kind: str, payload: dict[str, object]) -> None:
        base.append(_live_act(len(base), kind, payload))

    add("entity-introduced", {"entity": {"schema": "entity.v1", "id": "demo.live.employer", "kind": "tax.us.employer", "label": "Synthetic employer"}})
    add("entity-introduced", {"entity": {"schema": "entity.v1", "id": "demo.live.w2", "kind": "tax.us.w2-slip", "label": "Synthetic W-2 slip"}})

    scope = {"tax-year": "2025", "subject": "demo.primary"}
    w2_ver = core_v1.member_version("tax.us.2025.w2")
    add("horizon-genesis", {"family": {"id": "tax.us.2025.w2", "version": w2_ver}, "scope": scope, "horizon_id": "demo.live.w2.h0"})

    if with_w2_member:
        evidence_id = "demo.live.evidence.w2"
        contribution_id = "demo.live.contribution.w2"
        add("evidence-submitted", {"evidence": {"schema": "evidence.v1", "id": evidence_id, "kind": "demo.statement", "label": "Synthetic W-2", "content": {"box1": 100}}})
        add("contribution", {"contribution": {"schema": "contribution.v1", "id": contribution_id, "evidence_id": evidence_id, "content": {"mode": "manual-entry", "synthetic": True}}})
        add("member-transition", {
            "family": {"id": "tax.us.2025.w2", "version": w2_ver},
            "scope": scope,
            "member": {"action": "assert", "finding": {
                "schema": "finding.v1", "id": "demo.live.finding.w2", "fact_id": "tax.us.2025.w2.box1-wages|employer=demo.live.employer,w2-slip=demo.live.w2,tax-year=2025", "value": 100, "basis": "documentary", "evidence_ids": [evidence_id], "contribution_id": contribution_id,
            }},
            "successor": {"id": "demo.live.w2.h1", "predecessor": "demo.live.w2.h0"},
        })

    horizon_id = "demo.live.w2.h1" if with_w2_member else "demo.live.w2.h0"
    add("assertion", {"finding": _attested_finding("demo.live.closure.w2", f"tax.us.2025.w2.source-closure|family-horizon={horizon_id},tax-year=2025", True)})

    finished = _finish(base, note="demo.frrs.t4.v1")
    finished[-1]["payload"]["scope"] = {"jurisdiction": "us", "year": "2052"}  # type: ignore[index]
    return finished


# Compatibility alias for pre-merge importers (removed once core-b merges).
_v3_authoritative_acts = _v1_authoritative_acts


class CoreV1Publication(unittest.TestCase):
    def test_v1_resolves_cleanly(self) -> None:
        clean = resolve_production_package([_act("adopt-core-v2-current.json")], run_scope={"jurisdiction": "us", "year": "2051"}, scope_user=USER, workspace_revision=10, surface=_surface())
        self.assertIsInstance(clean, ResolvedGraph)

    def test_v1_validator_has_no_issue_allowlist(self) -> None:
        package = copy.deepcopy(core_v1.package())
        corpus = {}
        for path in CONTENT.glob("*.json"):
            body = json.loads(path.read_text())
            if isinstance(body, dict) and "id" in body and "version" in body:
                corpus[(body["id"], body["version"])] = body
        validation = validate_package(package, corpus, DerivationSchemas(), load_published_citizen_checksums(core_v1.REGISTRY))
        self.assertTrue(validation.ok)
        self.assertEqual(validation.issues, ())

    def test_v1_live_input_and_w2_closure_contracts(self) -> None:
        rounding = next(fact for fact in core_v1.load_content("core_calculations.bundle.json")["fact_types"] if fact["id"] == "rounding.convention")
        self.assertEqual(rounding["value_schema"], {"enum": ["half_up"]})
        closure = next(fact for fact in core_v1.load_content("w2.bundle.json")["fact_types"] if fact["id"] == "tax.us.2025.w2.source-closure")
        self.assertEqual(closure["identity_keys"][0]["name"], "family-horizon")
        self.assertEqual(load_closure_mappings()["tax.us.2025.closure-mapping.w2"]["version"], core_v1.member_version("tax.us.2025.closure-mapping.w2"))


class W2Closure(unittest.TestCase):
    def setUp(self) -> None:
        self.family = core_v1.load_content("family.w2.json")
        self.mapping = core_v1.load_content("closure-mapping.w2.json")

    def _admission(self, records: list[ClosureFindingRecord]) -> bool:
        return self.family["id"] in resolve_closure_admissions([self.mapping], [self.family], records, {self.family["id"]: "demo.w2.h0"})

    def test_literal_true_single_current_closure_is_the_only_empty_set_authority(self) -> None:
        self.assertTrue(self._admission([ClosureFindingRecord("demo.w2.closed", "tax.us.2025.w2.source-closure", "demo.w2.h0", True)]))
        for records in (
            [],
            [ClosureFindingRecord("demo.w2.false", "tax.us.2025.w2.source-closure", "demo.w2.h0", False)],
            [ClosureFindingRecord("demo.w2.displaced", "tax.us.2025.w2.source-closure", "demo.w2.old", True)],
            [ClosureFindingRecord("demo.w2.truthy", "tax.us.2025.w2.source-closure", "demo.w2.h0", "true")],
            [ClosureFindingRecord("demo.w2.a", "tax.us.2025.w2.source-closure", "demo.w2.h0", True), ClosureFindingRecord("demo.w2.b", "tax.us.2025.w2.source-closure", "demo.w2.h0", True)],
        ):
            with self.subTest(records=records):
                self.assertFalse(self._admission(list(records)))

    def test_present_wages_aggregate_without_closure_and_empty_true_closure_zeros(self) -> None:
        rule = core_v1.load_content("rule.wages-line1a.json")
        schemas = DerivationSchemas()
        def context(sources: list[SourceFact], findings: list[ClosureFindingRecord] | None = None) -> RunContext:
            return RunContext(
                run_id="demo.w2.closure", rules=[rule], parameters={}, canon=load_canon(schemas),
                inputs=[InputFinding("rounding.convention", "half_up", "demo.round", "input"),
                        InputFinding("tax.us.2025.w2.boxes-on-forms", 1, "demo.boxes-on-forms", "input"),
                        InputFinding("tax.us.2025.w2.spouse-form-not-joint", 0, "demo.spouse-form-not-joint", "input")], sources=sources,
                adoption_pin={"role": "adoption", "id": "tax.us.2025.package.core-calculations", "version": "v1"},
                governance_pins=[], family_declarations=[self.family], closure_mappings=[self.mapping],
                closure_findings=list(findings or []), current_horizons={self.family["id"]: "demo.w2.h0"},
            )
        present = run(context([SourceFact("tax.us.2025.w2.box1-wages", "12.5", "demo.w2.present")]), schemas)
        self.assertEqual(present.symbols["tax.us.2025.wages.total-w2-box1"], 13)
        zero = run(context([], [ClosureFindingRecord("demo.w2.closed", "tax.us.2025.w2.source-closure", "demo.w2.h0", True)]), schemas)
        self.assertEqual(zero.symbols["tax.us.2025.wages.total-w2-box1"], 0)

    def test_w2_and_taxable_interest_have_distinct_declared_quantities(self) -> None:
        w2 = next(fact for fact in core_v1.load_content("w2.bundle.json")["fact_types"] if fact["id"] == "tax.us.2025.w2.box1-wages")
        interest = next(fact for fact in core_v1.load_content("f1099int.bundle.json")["fact_types"] if fact["id"] == "tax.us.2025.f1099int.box1-interest")
        self.assertEqual(w2["quantity"], {"id": "tax.us.2025.quantity.wages", "version": "v1"})
        self.assertNotEqual(w2["quantity"], interest["quantity"])


class LiveCoordinator(unittest.TestCase):
    def test_refusal_writes_no_run_record(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = live_coordinate_run(WorkspaceCapability(root / "L"), repo_root=REPO, authoritative_acts=[], workspace_revision=10, run_scope={"jurisdiction": "us", "year": "2051"}, scope_user=USER, request={"schema": "run-request.v1"}, run_id="demo.t4.refusal", governance_pins=[], surface=_surface(), output_name="refusal.json")
            self.assertIsInstance(result.refusal, Refusal)
            self.assertFalse((root / "L" / "records").exists())
            self.assertFalse((root / "L" / "outputs").exists())

    def test_resolved_run_writes_only_paired_records_and_declared_output_below_l(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = live_coordinate_run(WorkspaceCapability(root / "L"), repo_root=REPO, authoritative_acts=[_act("adopt-core-v2-current.json")], workspace_revision=10, run_scope={"jurisdiction": "us", "year": "2051"}, scope_user=USER, request={"schema": "run-request.v1"}, run_id="demo.t4.synthetic", governance_pins=[], surface=_surface(), output_name="demo.json")
            self.assertIsNone(result.refusal)
            assert result.output_path is not None
            self.assertTrue(result.output_path.is_file())
            records = (root / "L" / "records" / "derivation_records.jsonl").read_text().splitlines()
            self.assertEqual(len(records), 2)
            self.assertEqual({json.loads(line)["phase"] for line in records}, {"started", "completed"})
            self.assertEqual(
                sorted(path.relative_to(root / "L").as_posix() for path in (root / "L").rglob("*") if path.is_file()),
                [
                    ".residency-envelope-gates/commit.gate",
                    ".residency-envelope-gates/manifest.json",
                    ".residency-envelope-gates/push.gate",
                    "outputs/demo.json",
                    "outputs/demo.presentation.json",
                    "records/derivation_records.jsonl",
                ],
            )

    def test_v1_live_path_publishes_all_covered_lines_from_recorded_facts(self) -> None:
        acts = _v1_authoritative_acts()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = live_coordinate_run(WorkspaceCapability(root / "L"), repo_root=REPO, authoritative_acts=acts, workspace_revision=len(acts), run_scope={"jurisdiction": "us", "year": "2052"}, scope_user=USER, request={"schema": "run-request.v1"}, run_id="demo.t4c.v1", governance_pins=[], surface=_surface(), output_name="v1.json")
            self.assertIsNone(result.refusal)
            assert result.output_path is not None
            report = json.loads(result.output_path.read_text())
            published = {row["symbol"] for row in report["dispositions"] if row["disposition"] == "published"}
            graph = resolve_production_package(acts, run_scope={"jurisdiction": "us", "year": "2052"}, scope_user=USER, workspace_revision=len(acts), surface=_surface())
            self.assertIsInstance(graph, ResolvedGraph)
            assert isinstance(graph, ResolvedGraph)
            fields = {
                member["id"]: member["binds_symbol"]
                for member in graph.resolved_members
                if member.get("schema") == "form-field.v1"
            }
            for field_id in (
                "tax.us.2025.form1040.line-1a",
                "tax.us.2025.form1040.line-2b",
                "tax.us.2025.form1040.line-9",
                "tax.us.2025.form1040.line-11a",
                "tax.us.2025.form1040.line-12e",
                "tax.us.2025.form1040.line-15",
                "tax.us.2025.form1040.line-16",
            ):
                self.assertIn(fields[field_id], published)
            records = (root / "L" / "records" / "derivation_records.jsonl").read_text().splitlines()
            self.assertEqual([json.loads(line)["phase"] for line in records], ["started", "completed"])

    def test_v1_without_rounding_preserves_the_named_dependency_block(self) -> None:
        acts = [
            act for act in _v1_authoritative_acts()
            if not (
                act["kind"] == "assertion"
                and act["payload"]["finding"]["fact_id"] == "rounding.convention|tax-year=2025"  # type: ignore[index]
            )
        ]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = live_coordinate_run(WorkspaceCapability(root / "L"), repo_root=REPO, authoritative_acts=acts, workspace_revision=len(acts), run_scope={"jurisdiction": "us", "year": "2052"}, scope_user=USER, request={"schema": "run-request.v1"}, run_id="demo.t4c.no-rounding", governance_pins=[], surface=_surface(), output_name="no-rounding.json")
            self.assertIsNone(result.refusal)
            assert result.output_path is not None
            report = json.loads(result.output_path.read_text())
            wage_disposition = next(row for row in report["dispositions"] if row["artifact_id"] == "tax.us.2025.rule.w2-box1-to-line1a")
            self.assertEqual(wage_disposition["disposition"], "blocked")
            self.assertEqual(wage_disposition["code"], "DEPENDENCY_ABSENT")
            self.assertEqual(wage_disposition["missing"], ["rounding.convention"])

    def test_v1_empty_w2_family_publishes_through_its_recorded_closure(self) -> None:
        acts = _v1_authoritative_acts(with_w2_member=False)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = live_coordinate_run(WorkspaceCapability(root / "L"), repo_root=REPO, authoritative_acts=acts, workspace_revision=len(acts), run_scope={"jurisdiction": "us", "year": "2052"}, scope_user=USER, request={"schema": "run-request.v1"}, run_id="demo.t4c.empty-w2", governance_pins=[], surface=_surface(), output_name="empty-w2.json")
            self.assertIsNone(result.refusal)
            assert result.output_path is not None
            report = json.loads(result.output_path.read_text())
            wage_disposition = next(row for row in report["dispositions"] if row["artifact_id"] == "tax.us.2025.rule.w2-box1-to-line1a")
            self.assertEqual(wage_disposition["disposition"], "published")

    def test_marshaled_token_and_uninstalled_transport_cannot_be_forged(self) -> None:
        with self.assertRaises(TypeError):
            MarshalledRunContext(None, object())  # type: ignore[arg-type]
        with TemporaryDirectory() as tmp:
            workspace = bootstrap_workspace(WorkspaceCapability(Path(tmp) / "L"), repo_root=REPO)
            with self.assertRaises(GuardIntegrityError):
                workspace.guarded_push(object(), [])  # type: ignore[arg-type]
            with self.assertRaises(TypeError):
                InstalledEnvelopeGuards(Path(tmp) / "L", "fabricated", object())
            guard = workspace.install_envelope_guards()
            workspace.guarded_commit(guard, [])
            workspace.guarded_push(guard, [])
            with self.assertRaises(GuardIntegrityError):
                workspace.guarded_commit(guard, [], no_verify=True)
            with self.assertRaises(GuardIntegrityError):
                workspace.guarded_push(guard, [], raw_transport=True)
            gate = workspace.location / ".residency-envelope-gates" / "push.gate"
            gate.write_text("tampered\n")
            manifest = workspace.location / ".residency-envelope-gates" / "manifest.json"
            body = json.loads(manifest.read_text())
            body["digests"]["push"] = "0" * 64
            manifest.write_text(json.dumps(body))
            with self.assertRaises(GuardIntegrityError):
                workspace.guarded_push(guard, [])
        with TemporaryDirectory() as tmp:
            workspace = bootstrap_workspace(WorkspaceCapability(Path(tmp) / "L"), repo_root=REPO)
            guard = workspace.install_envelope_guards()
            (workspace.location / ".residency-envelope-gates" / "commit.gate").unlink()
            with self.assertRaises(GuardIntegrityError):
                workspace.guarded_commit(guard, [])

    def test_both_gates_scan_the_complete_declared_envelope(self) -> None:
        with TemporaryDirectory() as tmp:
            workspace = bootstrap_workspace(WorkspaceCapability(Path(tmp) / "L"), repo_root=REPO)
            guard = workspace.install_envelope_guards()
            envelope: list[dict[str, Any]] = [
                {"name": "public", "kind": "public-origin code", "public_origin_proof": "published"},
                {"name": "private", "kind": "public-origin code", "public_origin_proof": "published", "describes_personal": True},
            ]
            for crossing in (workspace.guarded_commit, workspace.guarded_push):
                with self.subTest(crossing=crossing.__name__), self.assertRaises(ResidencyViolation):
                    crossing(guard, envelope)

    def test_escaping_output_creates_neither_records_nor_output(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ResidencyViolation):
                live_coordinate_run(WorkspaceCapability(root / "L"), repo_root=REPO, authoritative_acts=[_act("adopt-core-v2-current.json")], workspace_revision=10, run_scope={"jurisdiction": "us", "year": "2051"}, scope_user=USER, request={"schema": "run-request.v1"}, run_id="demo.t4.escape", governance_pins=[], surface=_surface(), output_name="../../escape.json")
            self.assertFalse((root / "L" / "records").exists())
            self.assertFalse((root / "L" / "outputs").exists())
            self.assertFalse((root / "escape.json").exists())


class ResolverCounterProbes(unittest.TestCase):
    def test_member_substitution_has_exact_refusal_and_layout_is_inert(self) -> None:
        with TemporaryDirectory() as tmp:
            content = Path(tmp) / "content"
            shutil.copytree(CONTENT, content)
            rule = content / core_v1.content_path("rule.form1040-line2b.json").name
            assert rule.is_file(), f"named target file missing: {rule}"
            body = json.loads(rule.read_text())
            body["_tamper"] = True
            rule.write_text(json.dumps(body, sort_keys=True) + "\n")
            refusal = resolve_production_package([_act("adopt-interest-v2-current.json")], run_scope={"jurisdiction": "us", "year": "2025"}, scope_user=USER, workspace_revision=10, surface=_surface(content))
            self.assertIsInstance(refusal, Refusal)
            assert isinstance(refusal, Refusal)
            self.assertEqual(refusal.reason, "MEMBER_ABSENT_OR_MISMATCH")
