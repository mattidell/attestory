"""Tests for posture-gated declared defaults (Stage 2B-2f, decision 9)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import validate_package
from packages.derivation.presentation.model import build_presentation_model
from packages.derivation.presentation.topics.f1099k import _f1099k_statement_explanation
from packages.derivation.presentation.validate import validate_presentation_model
from packages.derivation.production_resolver import PublicationSurface
from packages.derivation.projection import workspace_currency
from packages.derivation.runner import _content_id
from packages.derivation.runner_parts.records import Publication
from packages.kernel.act_log import ActLog
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import FindingState
from packages.tax.loader import tax_registry
from packages.tax.posture_recording import ORDINARY_DEFAULTS, set_posture
from tests.helpers.rule_slice import RuleSlice, SliceRun, SliceSpec, prepare_slice, run_slice

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "packages/content/tax/2025"
RELEASE_DIR = (
    REPO / "packages/sample_data/student_loan_worksheet_integration/publication_surface/releases"
)
SCOPE = {"family": "individual-income-tax", "jurisdiction": "US-federal", "tax_year": 2025}
LIVE_SCOPE = {"jurisdiction": "us", "year": "2025"}
AT = "2026-01-01T00:00:00Z"
USER = "demo.user"


def _load_posture_citizens() -> tuple[dict[str, Any], dict[str, Any]]:
    bundle = json.loads((CONTENT / "workspace-posture.bundle.json").read_bytes())
    param = json.loads((CONTENT / "parameter.posture-on.json").read_bytes())
    return bundle, param


def _param(param_id: str, value: Any) -> dict[str, Any]:
    return {
        "schema": "parameter-declaration.v1",
        "id": param_id,
        "version": "v1",
        "scope": {**SCOPE, "effective_from": "2025-01-01"},
        "values": value,
    }


def _fact(
    fact_id: str,
    value_schema: dict[str, Any],
    *,
    param_id: str | None = None,
    nature: str = "determinable",
    identity_keys: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "schema": "fact-type.v1",
        "id": fact_id,
        "version": "v1",
        "title": f"Demo {fact_id}",
        "nature": nature,
        "identity_keys": identity_keys or [{"name": "tax-year", "kind": "literal", "values": ["2025"]}],
        "value_schema": value_schema,
        "supersession": {"policy": "free"},
    }
    if param_id is not None:
        body["optional_default"] = {"parameter": {"id": param_id, "version": "v1"}}
    return body


def _rule(
    rule_id: str,
    publishes: str,
    *,
    requires: list[str],
    value: Any,
    subject: dict[str, str] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "schema": "rule-artifact.v1",
        "id": rule_id,
        "version": "v1",
        "role": "computation",
        "scope": dict(SCOPE),
        "publishes": publishes,
        "requires": requires,
        "when": True,
        "value": value,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": list(requires)},
        "pins": [],
        "citations": [],
    }
    if subject is not None:
        body["subject"] = subject
    return body


def _build_gated_slice() -> RuleSlice:
    """Slice with one gated default per scope: itemized-deductions, f1099k-statement, f1098-statement."""
    posture_bundle, posture_param = _load_posture_citizens()
    p_zero = _param("demo.param.zero", 0)
    p_one = _param("demo.param.one", 1)
    p_no = _param("demo.param.no", "no")

    stmt_keys: list[dict[str, Any]] = [
        {"name": "statement", "kind": "entity", "entity_kind": "demo.statement"},
        {"name": "tax-year", "kind": "literal", "values": ["2025"]},
    ]
    f_itemized = _fact(
        "tax.us.2025.schedule1-adjustments.educator-expenses",
        {"type": "number", "minimum": 0},
        param_id="demo.param.zero",
    )
    f_k_stmt = _fact(
        "demo.k.statement",
        {"type": "number", "minimum": 0},
        identity_keys=stmt_keys,
    )
    f_k_flag = _fact(
        "demo.k.flag",
        {"type": "string", "enum": ["yes", "no"]},
        param_id="demo.param.no",
        identity_keys=stmt_keys,
    )
    f_1098_props = _fact(
        "tax.us.2025.f1098.box9-number-of-properties",
        {"type": "integer", "minimum": 1},
        param_id="demo.param.one",
    )

    demo_bundle = {
        "schema": "bundle.v1",
        "id": "demo.gated.bundle",
        "version": "v1",
        "label": "Demo gated defaults",
        "fact_types": [f_itemized, f_k_stmt, f_k_flag, f_1098_props],
    }

    r_itemized = _rule(
        "demo.rule.itemized",
        "demo.out.itemized",
        requires=["tax.us.2025.schedule1-adjustments.educator-expenses"],
        value={"op": "ref", "name": "tax.us.2025.schedule1-adjustments.educator-expenses"},
    )
    r_k = _rule(
        "demo.rule.k",
        "demo.out.k",
        requires=["demo.k.statement", "demo.k.flag"],
        value={"op": "ref", "name": "demo.k.flag"},
        subject={"id": "demo.k.statement", "version": "v1"},
    )
    r_1098 = _rule(
        "demo.rule.1098",
        "demo.out.1098",
        requires=["tax.us.2025.f1098.box9-number-of-properties"],
        value={"op": "ref", "name": "tax.us.2025.f1098.box9-number-of-properties"},
    )

    members = [
        (posture_bundle, "fact-type-bundle"),
        (posture_param, "parameter"),
        (demo_bundle, "fact-type-bundle"),
        (p_zero, "parameter"),
        (p_one, "parameter"),
        (p_no, "parameter"),
        (r_itemized, "computation"),
        (r_k, "computation"),
        (r_1098, "computation"),
    ]
    spec = SliceSpec(
        package_id="demo.package.gated-defaults",
        scope=SCOPE,
        members=tuple((m["id"], m["version"], role) for m, role in members),
        roots=(("demo.rule.itemized", "v1"), ("demo.rule.k", "v1"), ("demo.rule.1098", "v1")),
        input_bindings=(
            {
                "symbol": ORDINARY_DEFAULTS,
                "fact_type": {"id": ORDINARY_DEFAULTS, "version": "v1"},
                "mode": "optional_default",
            },
            {
                "symbol": "tax.us.2025.schedule1-adjustments.educator-expenses",
                "fact_type": {"id": "tax.us.2025.schedule1-adjustments.educator-expenses", "version": "v1"},
                "mode": "optional_default",
                "posture_scope": "itemized-deductions",
            },
            {
                "symbol": "demo.k.flag",
                "fact_type": {"id": "demo.k.flag", "version": "v1"},
                "mode": "optional_default",
                "posture_scope": "f1099k-statement",
            },
            {
                "symbol": "tax.us.2025.f1098.box9-number-of-properties",
                "fact_type": {"id": "tax.us.2025.f1098.box9-number-of-properties", "version": "v1"},
                "mode": "optional_default",
                "posture_scope": "f1098-statement",
            },
        ),
    )
    return prepare_slice(spec, {(m["id"], m["version"]): m for m, _ in members})


def _run_both(
    prepared: RuleSlice,
    *,
    posture_value: dict[str, Any] | None = None,
    extra_facts: list[dict[str, Any]] | None = None,
) -> SliceRun:
    findings: list[dict[str, Any]] = [
        {
            "schema": "finding.v1",
            "id": "demo.finding.k.stmt",
            "fact_id": fact_id_for("demo.k.statement", (("statement", "demo-s1"), ("tax-year", "2025"))),
            "value": 100,
            "basis": "attested",
            "evidence_ids": [],
        }
    ]
    if posture_value is not None:
        findings.append({
            "schema": "finding.v1",
            "id": "demo.finding.posture",
            "fact_id": fact_id_for(ORDINARY_DEFAULTS, (("tax-year", "2025"),)),
            "value": posture_value,
            "basis": "attested",
            "evidence_ids": [],
        })
    if extra_facts:
        findings.extend(extra_facts)

    acts: list[dict[str, Any]] = []
    for member in prepared.members:
        if member.get("schema") == "bundle.v1":
            acts.append({
                "schema": "act.v1",
                "act_id": f"demo.act.bundle.{len(acts)}",
                "kind": "bundle-adoption",
                "actor": USER,
                "at": AT,
                "committed_against": len(acts),
                "payload": {"bundle": member},
            })
    acts.append({
        "schema": "act.v1",
        "act_id": f"demo.act.entity.{len(acts)}",
        "kind": "entity-introduced",
        "actor": USER,
        "at": AT,
        "committed_against": len(acts),
        "payload": {"entity": {"schema": "entity.v1", "id": "demo-s1", "kind": "demo.statement", "label": "Demo Statement 1"}},
    })
    for finding in findings:
        acts.append({
            "schema": "act.v1",
            "act_id": f"demo.act.assert.{len(acts)}",
            "kind": "assertion",
            "actor": USER,
            "at": AT,
            "committed_against": len(acts),
            "payload": {"finding": finding},
        })
    return run_slice(prepared, tuple(acts), "demo.run.gated")


# ---------------------------------------------------------------------------
# Validation tests (passes_bindings.py)
# ---------------------------------------------------------------------------


def test_binding_posture_scope_validation() -> None:
    posture_bundle, posture_param = _load_posture_citizens()
    p_zero = _param("demo.param.zero", 0)
    p_no = _param("demo.param.no", "no")
    p_not_asked = _param("demo.param.not-asked", "not-asked")
    f_numeric = _fact("demo.numeric.fact", {"type": "number", "minimum": 0}, param_id="demo.param.zero")
    f_elective = _fact(
        "demo.elective.fact",
        {"type": "string", "enum": ["yes", "no"]},
        param_id="demo.param.no",
        nature="elective",
    )
    f_not_asked = _fact(
        "demo.not-asked.fact",
        {"oneOf": [{"type": "number", "minimum": 0}, {"type": "string", "enum": ["cannot-tell", "not-asked"]}]},
        param_id="demo.param.not-asked",
    )
    f_elective_numeric = _fact(
        "tax.us.2025.f1099k.platform-fees",
        {"oneOf": [{"type": "number", "minimum": 0}, {"type": "string", "enum": ["cannot-tell", "not-asked"]}]},
        param_id="demo.param.not-asked",
        nature="elective",
    )
    f_exempt_not_asked = _fact(
        "tax.us.2025.f1099k.agreed-item-price",
        {"oneOf": [{"type": "number", "minimum": 0}, {"type": "string", "enum": ["cannot-tell", "not-asked"]}]},
        param_id="demo.param.not-asked",
    )
    f_exempt_1 = _fact("tax.us.2025.schedule1-adjustments.educator-expenses", {"type": "number", "minimum": 0}, param_id="demo.param.zero")
    f_exempt_2 = _fact(
        "tax.us.2025.f1099k.box4-federal-withholding",
        {"type": "number", "minimum": 0},
        param_id="demo.param.zero",
    )
    f_exempt_3 = _fact(
        "tax.us.2025.f1098.box9-number-of-properties",
        {"type": "integer", "minimum": 1},
        param_id="demo.param.zero",
    )
    bundle = {
        "schema": "bundle.v1",
        "id": "demo.val.bundle",
        "version": "v1",
        "label": "Demo validation",
        "fact_types": [
            f_numeric, f_elective, f_not_asked, f_elective_numeric,
            f_exempt_not_asked, f_exempt_1, f_exempt_2, f_exempt_3,
        ],
    }
    rule = _rule("demo.rule.v", "demo.out.v", requires=["demo.numeric.fact"], value={"op": "ref", "name": "demo.numeric.fact"})

    def check(bindings: list[dict[str, Any]], *, include_posture: bool = True) -> set[str]:
        members: list[tuple[dict[str, Any], str]] = [
            (bundle, "fact-type-bundle"),
            (p_zero, "parameter"),
            (p_no, "parameter"),
            (p_not_asked, "parameter"),
            (rule, "computation"),
        ]
        if include_posture:
            members.extend([(posture_bundle, "fact-type-bundle"), (posture_param, "parameter")])
        pkg = {
            "schema": "artifact-package.v1",
            "id": "demo.pkg.val",
            "version": "v1",
            "scope": dict(SCOPE),
            "admitted_schemas": ["bundle.v1", "parameter-declaration.v1", "rule-artifact.v1"],
            "members": [{"id": m["id"], "version": m["version"], "role": role, "schema": m["schema"]} for m, role in members],
            "input_bindings": bindings,
            "entrypoints": [{"id": "demo.rule.v", "version": "v1"}],
            "composition_obligations": [],
            "package_checksum": "0" * 64,
        }
        corpus = {(m["id"], m["version"]): m for m, _ in members}
        res = validate_package(pkg, corpus, DerivationSchemas())
        return {issue.code for issue in res.issues if issue.code != "MEMBER_UNREACHABLE"}

    assert "BINDING_POSTURE_SCOPE_INVALID_MODE" in check([
        {"symbol": "demo.numeric.fact", "fact_type": {"id": "demo.numeric.fact", "version": "v1"},
         "mode": "required", "posture_scope": "itemized-deductions"},
    ])
    assert "BINDING_POSTURE_ABSENT" in check([
        {"symbol": "tax.us.2025.schedule1-adjustments.educator-expenses",
         "fact_type": {"id": "tax.us.2025.schedule1-adjustments.educator-expenses", "version": "v1"},
         "mode": "optional_default", "posture_scope": "itemized-deductions"},
    ], include_posture=False)
    assert "BINDING_POSTURE_SCOPE_UNKNOWN" in check([
        {"symbol": "tax.us.2025.schedule1-adjustments.educator-expenses",
         "fact_type": {"id": "tax.us.2025.schedule1-adjustments.educator-expenses", "version": "v1"},
         "mode": "optional_default", "posture_scope": "not-a-scope"},
    ])
    assert "BINDING_STANDING_DEFAULT_REFUSED" in check([
        {"symbol": "demo.numeric.fact", "fact_type": {"id": "demo.numeric.fact", "version": "v1"},
         "mode": "optional_default", "posture_scope": "itemized-deductions"},
    ])
    assert "BINDING_STANDING_DEFAULT_REFUSED" in check([
        {"symbol": "demo.elective.fact", "fact_type": {"id": "demo.elective.fact", "version": "v1"},
         "mode": "optional_default", "posture_scope": "itemized-deductions"},
    ])
    # New non-exempt numeric fact is refused even with a "not-asked" sentinel default.
    assert "BINDING_STANDING_DEFAULT_REFUSED" in check([
        {"symbol": "demo.not-asked.fact", "fact_type": {"id": "demo.not-asked.fact", "version": "v1"},
         "mode": "optional_default", "posture_scope": "f1099k-statement"},
    ])
    # Exempt numeric id still runs the remaining tier-guard checks (e.g. elective).
    assert "BINDING_STANDING_DEFAULT_REFUSED" in check([
        {"symbol": "tax.us.2025.f1099k.platform-fees",
         "fact_type": {"id": "tax.us.2025.f1099k.platform-fees", "version": "v1"},
         "mode": "optional_default", "posture_scope": "f1099k-statement"},
    ])
    assert check([
        {"symbol": "tax.us.2025.schedule1-adjustments.educator-expenses",
         "fact_type": {"id": "tax.us.2025.schedule1-adjustments.educator-expenses", "version": "v1"},
         "mode": "optional_default", "posture_scope": "itemized-deductions"},
        {"symbol": "tax.us.2025.f1099k.box4-federal-withholding",
         "fact_type": {"id": "tax.us.2025.f1099k.box4-federal-withholding", "version": "v1"},
         "mode": "optional_default", "posture_scope": "f1099k-statement"},
        {"symbol": "tax.us.2025.f1098.box9-number-of-properties",
         "fact_type": {"id": "tax.us.2025.f1098.box9-number-of-properties", "version": "v1"},
         "mode": "optional_default", "posture_scope": "f1098-statement"},
        {"symbol": "tax.us.2025.f1099k.agreed-item-price",
         "fact_type": {"id": "tax.us.2025.f1099k.agreed-item-price", "version": "v1"},
         "mode": "optional_default", "posture_scope": "f1099k-statement"},
    ]) == set()


# ---------------------------------------------------------------------------
# Rule-slice grid on both runners
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("posture_value", "expected_published"),
    [
        (None, {"demo.out.itemized", "demo.out.k", "demo.out.1098"}),
        ({"default": "off", "overrides": []}, set()),
        ({"default": "off", "overrides": [{"scope": "itemized-deductions", "value": "on"}]}, {"demo.out.itemized"}),
        ({"default": "off", "overrides": [{"scope": "f1099k-statement", "value": "on"}]}, {"demo.out.k"}),
        ({"default": "off", "overrides": [{"scope": "f1098-statement", "value": "on"}]}, {"demo.out.1098"}),
        (
            {"default": "on", "overrides": [{"scope": "f1099k-statement", "value": "off"}]},
            {"demo.out.itemized", "demo.out.1098"},
        ),
        (
            {"default": "on", "overrides": []},
            {"demo.out.itemized", "demo.out.k", "demo.out.1098"},
        ),
    ],
)
def test_gated_declared_defaults_slice_grid_both_runners(
    posture_value: dict[str, Any] | None,
    expected_published: set[str],
) -> None:
    prepared = _build_gated_slice()
    ran = _run_both(prepared, posture_value=posture_value)
    result = ran.forward
    dispositions = {
        row["artifact_id"]: row["disposition"]
        for row in result.dispositions
    }
    for rule_id, sym in (
        ("demo.rule.itemized", "demo.out.itemized"),
        ("demo.rule.k", "demo.out.k"),
        ("demo.rule.1098", "demo.out.1098"),
    ):
        assert dispositions[rule_id] == ("published" if sym in expected_published else "blocked")

    pubs = {p.finding["symbol"]: p.finding for p in result.publications}
    if "demo.out.itemized" in expected_published:
        # A posture the person never set is the package's own default, a finding of this run.
        posture_id = "demo.finding.posture" if posture_value is not None else pubs[ORDINARY_DEFAULTS]["id"]
        origin = "assertion" if posture_value is not None else "declared_default"
        default_pub = pubs["tax.us.2025.schedule1-adjustments.educator-expenses"]
        assert default_pub["resolved_input"] == {
            "fact_id": "tax.us.2025.schedule1-adjustments.educator-expenses",
            "origin": "declared_default",
        }
        assert default_pub["resolution"]["level"] == "standing_default"
        assert default_pub["resolution"]["posture"] == {
            "posture": ORDINARY_DEFAULTS,
            "scope": "itemized-deductions",
            "finding_id": posture_id,
        }
        assert {
            "role": "input", "id": posture_id, "version": "v1", "origin": origin
        } in default_pub["pins"]

        model = build_presentation_model(
            run_id="demo.run.gated",
            resolved_members=prepared.members,
            state=ran.state,
            publications=result.publications,
            dispositions=result.dispositions,
        )
        validate_presentation_model(model)
        tree = model["assumptionTree"]
        node = tree["nodes"][default_pub["id"]]
        assert node["level"] == "standing_default"
        assert node["defaultParameter"] == {"id": "demo.param.zero", "version": "v1"}
        assert node["assumed"][0]["posture"] == {
            "posture": ORDINARY_DEFAULTS,
            "scope": "itemized-deductions",
            "findingId": posture_id,
        }


def test_explicit_answer_succeeds_with_scope_off_both_runners() -> None:
    prepared = _build_gated_slice()
    explicit: list[dict[str, Any]] = [
        {
            "schema": "finding.v1",
            "id": "demo.finding.itemized.explicit",
            "fact_id": fact_id_for("tax.us.2025.schedule1-adjustments.educator-expenses", (("tax-year", "2025"),)),
            "value": 25000,
            "basis": "attested",
            "evidence_ids": [],
        },
        {
            "schema": "finding.v1",
            "id": "demo.finding.k.flag.explicit",
            "fact_id": fact_id_for("demo.k.flag", (("statement", "demo-s1"), ("tax-year", "2025"))),
            "value": "yes",
            "basis": "attested",
            "evidence_ids": [],
        },
    ]
    ran = _run_both(prepared, posture_value={"default": "off", "overrides": []}, extra_facts=explicit)
    pubs = {p.finding["symbol"].partition("|")[0]: p.finding for p in ran.forward.publications}
    assert pubs["demo.out.itemized"]["value"] == "25000"
    assert pubs["demo.out.k"]["value"] == "yes"
    assert "demo.out.1098" not in pubs


def test_f1099k_statement_explanation_carries_posture_on_gated_default() -> None:
    default_pub: dict[str, Any] = {
        "schema": "derived-finding.v1",
        "id": "demo.finding.k.default",
        "version": "v1",
        "symbol": "tax.us.2025.f1099k.box4-federal-withholding",
        "value": "0",
        "resolved_input": {"fact_id": "tax.us.2025.f1099k.box4-federal-withholding", "origin": "declared_default"},
        "pins": [
            {"role": "parameter", "id": "tax.us.2025.parameter.zero", "version": "v1"},
            {"role": "input", "id": "demo.finding.posture", "version": "v1", "origin": "assertion"},
        ],
        "resolution": {
            "node": "tax.us.2025.f1099k.box4-federal-withholding",
            "level": "standing_default",
            "items": [{"source": "tax.us.2025.f1099k.box4-federal-withholding", "provenance": "assumed"}],
            "posture": {
                "posture": ORDINARY_DEFAULTS,
                "scope": "f1099k-statement",
                "finding_id": "demo.finding.posture",
            },
        },
    }
    reason_pub: dict[str, Any] = {
        "schema": "derived-finding.v1",
        "id": "demo.finding.k.reason",
        "version": "v1",
        "symbol": "tax.us.2025.f1099k.statement-loss-reason|tax.us.2025.f1099k.box1a-gross-amount|payer=demo-p,statement=demo-s1,tax-year=2025",
        "value": "supported-loss",
        "pins": [
            {"role": "input", "id": "demo.finding.k.default", "version": "v1", "origin": "declared_default"},
        ],
    }
    expl = _f1099k_statement_explanation(
        resolved_members=[],
        state=FindingState(),
        publications=[Publication(act={}, finding=default_pub), Publication(act={}, finding=reason_pub)],
        publications_by_id={default_pub["id"]: default_pub, reason_pub["id"]: reason_pub},
    )
    assert expl is not None
    assert expl["demo-s1"]["assumptions"] == [{
        "factId": "tax.us.2025.f1099k.box4-federal-withholding",
        "declaredDefault": 0.0,
        "posture": {
            "posture": ORDINARY_DEFAULTS,
            "scope": "f1099k-statement",
            "findingId": "demo.finding.posture",
        },
    }]


# ---------------------------------------------------------------------------
# Live witness on core v1 (W-2 return + itemized-deductions toggle + currency)
# ---------------------------------------------------------------------------


@pytest.mark.live
def test_w2_return_schedule1_posture_gate_and_currency(tmp_path: Path) -> None:
    from tests.helpers.current_core_returns import base_return, finished_acts
    from tools import reference_outputs as ro

    surface = PublicationSurface(
        RELEASE_DIR,
        CONTENT / "published-packages.v1.json",
        CONTENT,
    )
    log = ActLog(tmp_path / "workspace", tax_registry())

    # Start from a clean W-2 return with NO ordinary-defaults posture act.
    raw_acts = finished_acts(base_return(core="v1"), "Demo 2B-2f live witness")
    base_acts: list[dict[str, Any]] = []
    for item in raw_acts:
        payload = item.get("payload")
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if (
            item.get("act_id") == "demo.reference.posture.ordinary-defaults"
            or (
                item.get("kind") == "assertion"
                and isinstance(finding, dict)
                and (
                    str(finding.get("fact_id", "")).startswith("tax.us.2025.w2.box2-withholding|")
                    or str(finding.get("fact_id", "")).startswith("tax.us.2025.schedule1-adjustments.educator-expenses|")
                    or str(finding.get("fact_id", "")).startswith("tax.us.2025.posture.ordinary-defaults|")
                )
            )
        ):
            continue
        copied = json.loads(json.dumps(item))
        copied["committed_against"] = len(base_acts)
        if copied["kind"] == "package-adoption":
            copied["payload"]["revision"] = len(base_acts)
        base_acts.append(copied)
    rev = log.append_batch(base_acts, expected_revision=0)

    def run_live(run_id: str) -> Any:
        contents = log.read()
        outcome = live_coordinate_run(
            WorkspaceCapability(tmp_path / run_id),
            repo_root=REPO,
            authoritative_acts=contents.acts,
            workspace_revision=contents.revision,
            run_scope=ro.RUN_SCOPE,
            scope_user=ro.SCOPE_USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=surface,
            output_name="out.json",
        )
        assert outcome.refusal is None, outcome.refusal
        return outcome

    # 1. Posture off -> Schedule 1, line 11 blocks on tax.us.2025.schedule1-adjustments.educator-expenses.
    rev = set_posture(
        log, posture=ORDINARY_DEFAULTS, default="off", overrides={}, submission_id="demo.posture.first-off",
        actor=ro.SCOPE_USER, at=AT, expected_revision=rev,
    )
    out_off = run_live("demo.run.off")
    report_off = json.loads(out_off.output_path.read_bytes())
    line11_off = [
        r for r in report_off["dispositions"]
        if r.get("symbol") == "tax.us.2025.schedule1.line11-educator-expenses"
        or r.get("artifact_id") == "tax.us.2025.rule.schedule1-line11"
    ]
    assert line11_off and line11_off[0]["disposition"] == "blocked"
    assert "tax.us.2025.schedule1-adjustments.educator-expenses" in line11_off[0]["missing"]
    model_off = json.loads(out_off.presentation_path.read_bytes())
    sec11_off = next(s for s in model_off["sections"] if (s.get("field") or {}).get("id") == "tax.us.2025.schedule1.line-11")
    assert sec11_off["resolved"]["disposition"] == "blocked"
    assert sec11_off["resolved"]["activeCodes"] == ["DEPENDENCY_ABSENT"]
    sec11_root = model_off["sectionRoots"][sec11_off["id"]]
    assert sec11_root["kind"] == "disposition"
    disp_node = model_off["dispositionNodes"][sec11_root["root"]]
    assert "tax.us.2025.schedule1-adjustments.educator-expenses" in disp_node["records"][0]["missing"]

    # 2. Turn schedule1 ON -> Schedule 1, line 11 computes via standing default, pinning the posture.
    rev = set_posture(
        log,
        posture=ORDINARY_DEFAULTS,
        default="off",
        overrides={"schedule1": "on"},
        submission_id="demo.posture.on",
        actor=ro.SCOPE_USER,
        at=AT,
        expected_revision=rev,
    )
    out_on = run_live("demo.run.on")
    pubs_on = {p.finding["symbol"]: p.finding for p in out_on.publications}
    educator_default = pubs_on["tax.us.2025.schedule1-adjustments.educator-expenses"]
    line11_pub = pubs_on["tax.us.2025.schedule1.line11-educator-expenses"]
    assert educator_default["resolved_input"]["origin"] == "declared_default"
    assert educator_default["resolution"]["level"] == "standing_default"
    assert educator_default["resolution"]["posture"]["scope"] == "schedule1"
    assert float(line11_pub["value"]) == 0

    for pub in out_on.publications:
        if pub.finding["id"] in {educator_default["id"], line11_pub["id"]}:
            envelope = {
                "schema": "act.v1",
                "act_id": _content_id("act:publication:", pub.act),
                "kind": "derived-publication",
                "actor": ro.SCOPE_USER,
                "at": AT,
                "committed_against": rev,
                "payload": pub.act,
            }
            rev = log.append(envelope, expected_revision=rev)
    assert {educator_default["id"], line11_pub["id"]} <= workspace_currency(
        log.read().acts, log.registry
    )[1].current_derived_ids

    rev = set_posture(
        log,
        posture=ORDINARY_DEFAULTS,
        default="off",
        overrides={},
        submission_id="demo.posture.off",
        actor=ro.SCOPE_USER,
        at=AT,
        expected_revision=rev,
    )
    _, currency = workspace_currency(log.read().acts, log.registry)
    assert educator_default["id"] in currency.displaced_derived_ids
    assert line11_pub["id"] in currency.displaced_derived_ids

    # 3. Answer the educator expenses explicitly while posture is off -> Schedule 1, line 11 computes!
    rev = log.append(
        {
            "schema": "act.v1",
            "act_id": "demo.educator.explicit",
            "kind": "assertion",
            "actor": ro.SCOPE_USER,
            "at": AT,
            "committed_against": rev,
            "payload": {
                "finding": {
                    "schema": "finding.v1",
                    "id": "demo.finding.educator.explicit",
                    "fact_id": fact_id_for("tax.us.2025.schedule1-adjustments.educator-expenses", (("tax-year", "2025"),)),
                    "value": 250,
                    "basis": "attested",
                    "evidence_ids": [],
                }
            },
        },
        expected_revision=rev,
    )
    out_explicit = run_live("demo.run.explicit")
    pubs_explicit = {p.finding["symbol"]: p.finding for p in out_explicit.publications}
    assert pubs_explicit["tax.us.2025.schedule1.line11-educator-expenses"]["value"] == "250"
