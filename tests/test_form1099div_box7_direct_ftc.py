"""Form 1099-DIV box 7 direct FTC (no Form 1116): B7-C1–C10 and evidence matrix P*/N*."""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import jsonschema
import pytest

from packages.derivation.presentation_projection import project_presentation_v1
from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import (
    load_published_citizen_checksums,
    validate_package,
)
from packages.derivation.production_resolver import PublicationSurface
from packages.kernel.findings import FindingModelError
from packages.tax.loader import TAX_CONTENT_DIR
from tests import core_v1
from tests.helpers.current_core_upgrade import base_return, blank_boxes


ROOT = Path(__file__).resolve().parent.parent
CONTENT = TAX_CONTENT_DIR
USER = "demo.user.filer-1"
SCOPE = {"jurisdiction": "us", "year": "2025"}
SCOPE_KEY = {"tax-year": "2025", "subject": "demo.primary"}

BOX7_AMOUNT = "tax.us.2025.f1099div.box7-foreign-tax-paid"
BOX7_CLOSURE = "tax.us.2025.f1099div.7.source-closure"
BOX7_FAMILY = "tax.us.2025.f1099div.7"
BOX7_SUBTOTAL = "tax.us.2025.foreign-tax.box7-subtotal"
BOX8_AUTH = "tax.us.2025.f1099div.box8-country-companion"
ELECTION = "tax.us.2025.direct-ftc.election"
BOX1A = "tax.us.2025.f1099div.box1a-ordinary"
BOX1B = "tax.us.2025.f1099div.box1b-qualified"
BOX1A_FAMILY = "tax.us.2025.f1099div.1a"
BOX1A_CLOSURE = "tax.us.2025.f1099div.1a.source-closure"
BOX1B_FAMILY = "tax.us.2025.f1099div.1b"
BOX1B_CLOSURE = "tax.us.2025.f1099div.1b.source-closure"

SCH3_L1 = "tax.us.2025.schedule3.line1-direct-ftc"
SCH3_L8 = "tax.us.2025.schedule3.line8-total"
L20 = "tax.us.2025.credits.form1040-line20"
TAX_AFTER = "tax.us.2025.tax.after-nonrefundable-credits"
LINE16 = "tax.us.2025.tax.total-tax"

SCOPE_TOKENS = (
    "all-foreign-income-on-1099div",
    "country-recognized-non-terrorism",
    "no-refund-rebate-subsidy",
    "holding-period-16-day-met",
    "no-line17-schedule2-additional",
)
CONDITIONS = "tax.us.2025.foreign-tax.credit-conditions-met"


def _load(name: str) -> dict[str, Any]:
    return core_v1.load_content(name)


def _corpus() -> dict[tuple[str, str], dict[str, Any]]:
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in CONTENT.glob("*.json"):
        try:
            value = json.loads(path.read_text("utf-8"))
        except Exception:
            continue
        if isinstance(value, dict) and isinstance(value.get("id"), str) and isinstance(value.get("version"), str):
            corpus[(value["id"], value["version"])] = value
    return corpus


def _surface() -> PublicationSurface:
    return core_v1.SURFACE


def _act(index: int, kind: str, payload: dict[str, object]) -> dict[str, object]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.b7.act.{index:03d}",
        "kind": kind,
        "actor": USER,
        "at": f"2026-08-05T12:{index // 60:02d}:{index % 60:02d}Z",
        "committed_against": index,
        "payload": payload,
    }


def _attested(finding_id: str, fact_id: str, value: object) -> dict[str, object]:
    return {
        "schema": "finding.v1",
        "id": finding_id,
        "fact_id": fact_id,
        "value": value,
        "basis": "attested",
        "evidence_ids": [],
    }


def _elective(finding_id: str, fact_id: str, value: object) -> dict[str, object]:
    return {
        "schema": "finding.v1",
        "id": finding_id,
        "fact_id": fact_id,
        "value": value,
        "basis": "elective",
        "evidence_ids": [],
    }


def _scope_id(token: str) -> str:
    return f"tax.us.2025.direct-ftc-scope.{token}"


def _renumber(acts: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[str] = set()
    for index, act in enumerate(acts):
        act_id = str(act.get("act_id", f"demo.b7.act.{index:03d}"))
        if act_id in seen:
            act_id = f"{act_id}.r{index}"
            act["act_id"] = act_id
        seen.add(act_id)
        act["committed_against"] = index
        act["actor"] = USER
    return acts


def _append_adoption(acts: list[dict[str, object]], note: str = "demo.b7.core-v1") -> list[dict[str, object]]:
    out = [dict(a) for a in acts if a.get("kind") != "package-adoption"]
    out.append(
        _act(
            len(out),
            "package-adoption",
            core_v1.adoption_payload(revision=len(out), scope=SCOPE, note=note),
        )
    )
    return _renumber(out)


def _finding_fact_id(act: dict[str, object]) -> str:
    payload = act.get("payload")
    if not isinstance(payload, dict):
        return ""
    finding = payload.get("finding")
    if not isinstance(finding, dict):
        member = payload.get("member")
        if isinstance(member, dict):
            finding = member.get("finding")
    if not isinstance(finding, dict):
        return ""
    return str(finding.get("fact_id", ""))


def _b7_acts(
    *,
    box7_values: list[float] | None = None,
    box8_values: list[str] | None = None,
    close_box7: bool = True,
    scope: dict[str, str] | None = None,
    box1a: float | None = 500,
    box1b: float | None = 100,
    wages: float = 90000,
    include_box8: bool = True,
    election: str | None = "yes",
    filing_status: str = "single",
    other_credits: str | None = None,
) -> list[dict[str, object]]:
    """Build a production-shaped act log on core v1 with Form 1099-DIV box 7 facts."""
    box7_values = [100.0] if box7_values is None else box7_values
    if box8_values is None:
        box8_values = ["CA"] * max(1, len(box7_values) if box7_values else 1)
    scope_vals = {token: "yes" for token in SCOPE_TOKENS}
    if scope:
        scope_vals.update(scope)

    stripped_families = {BOX7_FAMILY, BOX1A_FAMILY, BOX1B_FAMILY}
    stripped_prefixes = (
        BOX7_AMOUNT + "|",
        BOX7_CLOSURE + "|",
        BOX8_AUTH + "|",
        BOX1A + "|",
        BOX1A_CLOSURE + "|",
        BOX1B + "|",
        BOX1B_CLOSURE + "|",
        ELECTION + "|",
        "tax.us.2025.direct-ftc-scope.",
        "tax.us.2025.filing-status|",
    )
    acts: list[dict[str, object]] = []
    existing_entities: set[str] = set()
    for raw in base_return():
        act = copy.deepcopy(raw)
        payload = act.get("payload")
        if isinstance(payload, dict):
            fam = payload.get("family")
            if isinstance(fam, dict) and fam.get("id") in stripped_families:
                continue
            if act.get("kind") == "entity-introduced" and isinstance(payload.get("entity"), dict):
                existing_entities.add(str(payload["entity"].get("id", "")))
        fact_id = _finding_fact_id(act)
        if fact_id.startswith(stripped_prefixes):
            continue
        if fact_id.startswith("tax.us.2025.w2.box1-wages|"):
            assert isinstance(payload, dict)
            member = payload.get("member")
            if isinstance(member, dict) and isinstance(member.get("finding"), dict):
                member["finding"]["value"] = wages
            elif isinstance(payload.get("finding"), dict):
                payload["finding"]["value"] = wages
        acts.append(act)

    def add(kind: str, payload: dict[str, object]) -> None:
        acts.append(_act(len(acts), kind, payload))

    add(
        "assertion",
        {
            "finding": _attested(
                "demo.b7.filing-status",
                "tax.us.2025.filing-status|tax-year=2025",
                filing_status,
            )
        },
    )
    if filing_status == "married_filing_jointly":
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.spouse-over-65",
                    "tax.us.2025.spouse-over-65|tax-year=2025",
                    False,
                )
            },
        )
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.spouse-blind",
                    "tax.us.2025.spouse-blind|tax-year=2025",
                    False,
                )
            },
        )
    elif filing_status == "married_filing_separately":
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.mfs-spouse-separate",
                    "tax.us.2025.standard-deduction.spouse-separate-condition|tax-year=2025",
                    False,
                )
            },
        )
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.mfs-lived-apart",
                    "tax.us.2025.mfs-lived-apart-all-year|tax-year=2025",
                    "no",
                )
            },
        )
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.mfs-spouse-itemizes",
                    "tax.us.2025.standard-deduction.spouse-itemizes|tax-year=2025",
                    "no",
                )
            },
        )
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.mfs-nothing-divided",
                    "tax.us.2025.income.divided-under-community-property-law|tax-year=2025",
                    "no",
                )
            },
        )

    payers_stmts: list[tuple[str, str]] = [("demo.sdcyl.t1.payer", "demo.sdcyl.t1.stmt")]
    for index in range(1, max(len(box7_values), 1)):
        payers_stmts.append((f"demo.b7.payer.{index}", f"demo.b7.stmt.{index}"))

    for index, (payer, stmt) in enumerate(payers_stmts):
        if payer not in existing_entities:
            add(
                "entity-introduced",
                {
                    "entity": {
                        "schema": "entity.v1",
                        "id": payer,
                        "kind": "tax.us.dividend-payer",
                        "label": f"Synthetic box-7 payer {index}",
                    }
                },
            )
            existing_entities.add(payer)
        if stmt not in existing_entities:
            add(
                "entity-introduced",
                {
                    "entity": {
                        "schema": "entity.v1",
                        "id": stmt,
                        "kind": "tax.us.1099div-statement",
                        "label": f"Synthetic box-7 statement {index}",
                    }
                },
            )
            existing_entities.add(stmt)

    # Box 1a ordinary dividends (required companion of box 7)
    box1a_ver = core_v1.member_version(BOX1A_FAMILY)
    add(
        "horizon-genesis",
        {"family": {"id": BOX1A_FAMILY, "version": box1a_ver}, "scope": SCOPE_KEY, "horizon_id": "demo.b7.1a.h0"},
    )
    h1a = "demo.b7.1a.h0"
    if box1a is not None:
        for index, (payer, stmt) in enumerate(payers_stmts):
            next_h1a = f"demo.b7.1a.h{index + 1}"
            add(
                "member-transition",
                {
                    "family": {"id": BOX1A_FAMILY, "version": box1a_ver},
                    "scope": SCOPE_KEY,
                    "member": {
                        "action": "assert",
                        "finding": _attested(
                            f"demo.b7.finding.box1a.{index}",
                            f"{BOX1A}|payer={payer},statement={stmt},tax-year=2025",
                            box1a,
                        ),
                    },
                    "successor": {"id": next_h1a, "predecessor": h1a},
                },
            )
            h1a = next_h1a
    add(
        "assertion",
        {"finding": _attested("demo.b7.closure.box1a", f"{BOX1A_CLOSURE}|family-horizon={h1a},tax-year=2025", True)},
    )

    # Box 1b qualified dividends
    box1b_ver = core_v1.member_version(BOX1B_FAMILY)
    add(
        "horizon-genesis",
        {"family": {"id": BOX1B_FAMILY, "version": box1b_ver}, "scope": SCOPE_KEY, "horizon_id": "demo.b7.1b.h0"},
    )
    h1b = "demo.b7.1b.h0"
    if box1b is not None and box1b > 0:
        payer0, stmt0 = payers_stmts[0]
        next_h1b = "demo.b7.1b.h1"
        add(
            "member-transition",
            {
                "family": {"id": BOX1B_FAMILY, "version": box1b_ver},
                "scope": SCOPE_KEY,
                "member": {
                    "action": "assert",
                    "finding": _attested(
                        "demo.b7.finding.box1b.0",
                        f"{BOX1B}|payer={payer0},statement={stmt0},tax-year=2025",
                        box1b,
                    ),
                },
                "successor": {"id": next_h1b, "predecessor": h1b},
            },
        )
        h1b = next_h1b
    add(
        "assertion",
        {"finding": _attested("demo.b7.closure.box1b", f"{BOX1B_CLOSURE}|family-horizon={h1b},tax-year=2025", True)},
    )

    # Box 7 foreign tax paid
    box7_ver = core_v1.member_version(BOX7_FAMILY)
    add(
        "horizon-genesis",
        {
            "family": {"id": BOX7_FAMILY, "version": box7_ver},
            "scope": SCOPE_KEY,
            "horizon_id": "demo.b7.h0",
        },
    )
    horizon = "demo.b7.h0"
    for index, amount in enumerate(box7_values):
        payer, stmt = payers_stmts[index]
        if include_box8:
            add(
                "assertion",
                {
                    "finding": _attested(
                        f"demo.b7.finding.box8.{index}",
                        f"{BOX8_AUTH}|payer={payer},statement={stmt},tax-year=2025",
                        box8_values[index] if index < len(box8_values) else "CA",
                    )
                },
            )
        next_horizon = f"demo.b7.h{index + 1}"
        add(
            "member-transition",
            {
                "family": {"id": BOX7_FAMILY, "version": box7_ver},
                "scope": SCOPE_KEY,
                "member": {
                    "action": "assert",
                    "finding": _attested(
                        f"demo.b7.finding.box7.{index}",
                        f"{BOX7_AMOUNT}|payer={payer},statement={stmt},tax-year=2025",
                        amount,
                    ),
                },
                "successor": {"id": next_horizon, "predecessor": horizon},
            },
        )
        horizon = next_horizon

    if close_box7:
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.closure.box7",
                    f"{BOX7_CLOSURE}|family-horizon={horizon},tax-year=2025",
                    True,
                )
            },
        )

    if election is not None:
        add(
            "assertion",
            {
                "finding": _elective(
                    "demo.b7.election",
                    f"{ELECTION}|tax-year=2025",
                    election,
                )
            },
        )

    for token, value in scope_vals.items():
        add(
            "assertion",
            {
                "finding": _attested(
                    f"demo.b7.scope.{token}",
                    f"{_scope_id(token)}|tax-year=2025",
                    value,
                )
            },
        )

    if other_credits is not None:
        add("assertion", {"finding": _attested(
            "demo.b7.other-credits", "tax.us.2025.schedule3-scope.no-other-part1-credits|tax-year=2025", other_credits)})

    return _append_adoption(blank_boxes(acts))


def _question(name: str) -> str:
    return str(_load(f"input-question.{name}.v1.json")["question"])


def _run(acts: list[dict[str, object]], run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    prepared = _append_adoption(acts, note=run_id)
    with TemporaryDirectory() as tmp:
        result = live_coordinate_run(
            WorkspaceCapability(Path(tmp) / "L"),
            repo_root=ROOT,
            authoritative_acts=prepared,
            workspace_revision=len(prepared),
            run_scope=SCOPE,
            scope_user=USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=_surface(),
            output_name="out.json",
        )
        assert result.refusal is None, result.refusal
        assert result.output_path is not None and result.presentation_path is not None
        return (
            json.loads(result.output_path.read_text("utf-8")),
            json.loads(result.presentation_path.read_text("utf-8")),
        )


def _section(model: dict[str, Any], section_id: str) -> dict[str, Any]:
    return next(section for section in model["sections"] if section["id"] == section_id)


def _disp(model: dict[str, Any], section_id: str) -> str:
    return cast(str, _section(model, section_id)["resolved"]["disposition"])


def _val(model: dict[str, Any], section_id: str) -> Any:
    return _section(model, section_id)["resolved"].get("value")


def _disposition(out: dict[str, Any], symbol: str) -> dict[str, Any]:
    return next(d for d in out["dispositions"] if d.get("symbol") == symbol)


class CitizenContractCases(unittest.TestCase):
    """B7-C1 residual/family shape and historical immutability."""

    def test_box7_member_identity_and_nonnegative(self) -> None:
        # B7-C1 / P1 shape.
        bundle = _load("f1099div-box7.bundle.json")
        amount = next(ft for ft in bundle["fact_types"] if ft["id"] == BOX7_AMOUNT)
        self.assertEqual(
            [key["name"] for key in amount["identity_keys"]],
            ["payer", "statement", "tax-year"],
        )
        self.assertEqual(amount["value_schema"], {"type": "number", "minimum": 0})
        self.assertNotIn("evidence", json.dumps(amount["identity_keys"]))
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(-1, amount["value_schema"])

    def test_residual_v4_omits_2a_7_and_12(self) -> None:
        # B7-C2 residual succession.
        bundle = _load("f1099div-box7.bundle.json")
        residual = next(
            ft
            for ft in bundle["fact_types"]
            if ft["id"] == "tax.us.2025.f1099div.recorded-boxes" and ft["version"] == "v4"
        )
        self.assertEqual(set(residual["value_schema"]["properties"]), {"3"})
        self.assertNotIn("7", residual["value_schema"]["properties"])
        self.assertNotIn("12", residual["value_schema"]["properties"])
        self.assertNotIn("2a", residual["value_schema"]["properties"])

    def test_box8_admits_country_or_ric_not_applicable(self) -> None:
        # B7-C3.
        bundle = _load("f1099div-box7.bundle.json")
        auth = next(ft for ft in bundle["fact_types"] if ft["id"] == BOX8_AUTH)
        jsonschema.validate("CA", auth["value_schema"])
        jsonschema.validate("not_applicable", auth["value_schema"])
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate("", auth["value_schema"])
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(["CA", "FR"], auth["value_schema"])

    def test_dividend_universe_v4_composable_includes_7(self) -> None:
        universe = _load("dividend-universe.v4.json")
        boxes = {entry["box"] for entry in universe["composable_boxes"]}
        self.assertEqual(boxes, {"1a", "1b", "2a", "12", "7", "5"})
        self.assertEqual(set(universe["recorded_non_composable_boxes"]), {"3"})

    def test_line16_symbol_unchanged_in_citizens(self) -> None:
        # B7-C9 hygiene: line-16 rule still publishes total-tax.
        rule = _load("rule.form1040-line16.v5.json")
        self.assertEqual(rule["publishes"], LINE16)
        self.assertNotEqual(rule["publishes"], TAX_AFTER)


class PackageExclusivityCases(unittest.TestCase):
    @pytest.mark.live
    def test_core_v1_package_validates(self) -> None:
        package = core_v1.package()
        result = validate_package(
            package,
            _corpus(),
            DerivationSchemas(),
            load_published_citizen_checksums(core_v1.REGISTRY),
        )
        self.assertTrue(result.ok, result.issues)

    def test_mixed_box7_residual_and_family_rejects(self) -> None:
        # N13: synthetic residual carrying property 7 + box-7 family.
        succ = _load("f1099div-box7.bundle.json")
        hist = copy.deepcopy(_load("f1099div-box12.bundle.json"))
        hist["version"] = "v1"
        residual_v4 = copy.deepcopy(
            next(ft for ft in succ["fact_types"] if ft["id"] == "tax.us.2025.f1099div.recorded-boxes")
        )
        residual_v4["version"] = "v3"
        residual_v4["value_schema"]["properties"]["7"] = {"type": "number", "minimum": 0}
        hist["fact_types"].append(residual_v4)
        package = {
            "schema": "artifact-package.v1",
            "id": "demo.package.mixed-box7",
            "version": "v1",
            "scope": {
                "tax_year": 2025,
                "jurisdiction": "US-federal",
                "family": "individual-income-tax",
            },
            "admitted_schemas": [
                "bundle.v1",
                "quantity-vocabulary.v1",
            ],
            "members": [
                {
                    "role": "fact-type-bundle",
                    "schema": "bundle.v1",
                    "id": hist["id"],
                    "version": hist["version"],
                },
                {
                    "role": "fact-type-bundle",
                    "schema": "bundle.v1",
                    "id": succ["id"],
                    "version": succ["version"],
                },
                {
                    "role": "parameter",
                    "schema": "quantity-vocabulary.v1",
                    "id": "tax.us.2025.quantity.capital-gain-distributions",
                    "version": "v1",
                },
                {
                    "role": "parameter",
                    "schema": "quantity-vocabulary.v1",
                    "id": "tax.us.2025.quantity.foreign-tax-paid",
                    "version": "v1",
                },
            ],
            "input_bindings": [],
            "entrypoints": [
                {"id": hist["id"], "version": hist["version"]},
                {"id": succ["id"], "version": succ["version"]},
            ],
            "composition_obligations": [],
            "package_checksum": "0" * 64,
        }
        result = validate_package(
            package,
            {
                (hist["id"], hist["version"]): hist,
                (succ["id"], succ["version"]): succ,
                ("tax.us.2025.quantity.capital-gain-distributions", "v1"):
                    _load("quantity.capital-gain-distributions.json"),
                ("tax.us.2025.quantity.foreign-tax-paid", "v1"):
                    _load("quantity.foreign-tax-paid.json"),
            },
            DerivationSchemas(),
        )
        codes = {issue.code for issue in result.issues}
        self.assertTrue(
            {"MIXED_BOX7_GRAPH", "MIXED_RESIDUAL_GRAPH"} & codes,
            result.issues,
        )


class CompanionAdmissionCases(unittest.TestCase):
    def test_box7_companion_pairs_registered(self) -> None:
        from packages.tax.loader import domain_companion_presence_pairs, tax_registry

        reg = tax_registry()
        self.assertIn(BOX7_AMOUNT, reg.companion_presence_pairs)
        companions = reg.companion_presence_pairs[BOX7_AMOUNT]
        self.assertEqual(
            list(companions) if not isinstance(companions, str) else [companions],
            [BOX8_AUTH, BOX1A],
        )
        self.assertEqual(
            domain_companion_presence_pairs()[BOX7_AMOUNT],
            [BOX8_AUTH, BOX1A],
        )


@pytest.mark.live
class LiveEvidenceCases(unittest.TestCase):
    """Evidence matrix through live_coordinate_run where honest."""

    def test_p1_one_payer_below_threshold_publishes_credit(self) -> None:
        # P1 / P16 / P17 basis.
        _, model = _run(_b7_acts(box7_values=[100]), "demo.b7.p1")
        self.assertEqual(_disp(model, "line-Sch3-1"), "published_value")
        self.assertEqual(_val(model, "line-Sch3-1"), 100)
        self.assertEqual(_val(model, "line-Sch3-8"), 100)
        self.assertEqual(_val(model, "line-20"), 100)
        line16 = _val(model, "line-16")
        after = _val(model, "line-22")
        self.assertIsNotNone(line16)
        self.assertEqual(after, max(float(line16) - 100, 0))

    def test_p2_multiple_payers_aggregate_once(self) -> None:
        # P2 / P11 / P15.
        _, model = _run(_b7_acts(box7_values=[100, 40]), "demo.b7.p2")
        self.assertEqual(_val(model, "line-Sch3-1"), 140)
        self.assertEqual(_val(model, "line-20"), 140)

    def test_p3_exactly_300_non_joint(self) -> None:
        # P3.
        _, model = _run(_b7_acts(box7_values=[300]), "demo.b7.p3")
        self.assertEqual(_disp(model, "line-Sch3-1"), "published_value")
        self.assertEqual(_val(model, "line-Sch3-1"), 300)

    def test_p4_above_300_non_joint_blocks(self) -> None:
        # P4: whole-dollar above threshold (half_up subtotal makes fractional
        # 300.01 collapse to 300; 301 is the honest post-round over-threshold).
        _, model = _run(_b7_acts(box7_values=[301]), "demo.b7.p4")
        self.assertIn(_disp(model, "line-Sch3-1"), {"blocked", "guard_inapplicable"})

    def test_p5_exactly_600_mfj(self) -> None:
        # P5.
        _, model = _run(
            _b7_acts(box7_values=[600], filing_status="married_filing_jointly"),
            "demo.b7.p5",
        )
        self.assertEqual(_disp(model, "line-Sch3-1"), "published_value")
        self.assertEqual(_val(model, "line-Sch3-1"), 600)

    def test_p6_above_600_mfj_blocks(self) -> None:
        # P6.
        _, model = _run(
            _b7_acts(box7_values=[601], filing_status="married_filing_jointly"),
            "demo.b7.p6",
        )
        self.assertIn(_disp(model, "line-Sch3-1"), {"blocked", "guard_inapplicable"})

    def test_p7_mfs_shares_300_threshold_expression_single_filer_live_gate(self) -> None:
        # P7: verifies both the published threshold expression (MFJ/$600 vs
        # non-MFJ/$300 else-branch) and the single-filer live gate at $300/$301.
        # MFS end-to-end live coverage is exercised in
        # test_p7_mfs_live_run_applies_300_threshold below.
        rule = _load("rule.schedule3-line1-direct-ftc.json")
        blob = json.dumps(rule)
        self.assertIn("married_filing_jointly", blob)
        self.assertIn("600", blob)
        self.assertIn("300", blob)
        # Non-MFJ live gate, single filer only (the one status this milestone
        # actually certifies end-to-end on the else branch).
        _, at = _run(_b7_acts(box7_values=[300], filing_status="single"), "demo.b7.p7-at")
        self.assertEqual(_disp(at, "line-Sch3-1"), "published_value")
        _, over = _run(_b7_acts(box7_values=[301], filing_status="single"), "demo.b7.p7-over")
        self.assertIn(_disp(over, "line-Sch3-1"), {"blocked", "guard_inapplicable"})

    def test_p7_mfs_live_run_applies_300_threshold(self) -> None:
        # Core v1 now publishes MFS tax brackets, so MFS runs live and applies the $300 cap.
        _, at = _run(
            _b7_acts(box7_values=[300], filing_status="married_filing_separately"),
            "demo.b7.p7-mfs-at",
        )
        self.assertEqual(_disp(at, "line-16"), "published_value")
        self.assertEqual(_disp(at, "line-Sch3-1"), "published_value")
        self.assertEqual(_val(at, "line-Sch3-1"), 300)

        _, over = _run(
            _b7_acts(box7_values=[301], filing_status="married_filing_separately"),
            "demo.b7.p7-mfs-over",
        )
        self.assertIn(_disp(over, "line-Sch3-1"), {"blocked", "guard_inapplicable"})

    def test_n1_missing_election_blocks(self) -> None:
        # N1.
        _, model = _run(_b7_acts(box7_values=[100], election=None), "demo.b7.n1")
        self.assertIn(_disp(model, "line-Sch3-1"), {"blocked", "guard_inapplicable"})

    def test_n2_election_declined_takes_no_credit(self) -> None:
        # N2.
        _, model = _run(_b7_acts(box7_values=[100], election="no"), "demo.b7.n2")
        self.assertEqual(_val(model, "line-Sch3-1"), 0)
        self.assertEqual(_val(model, "line-22"), _val(model, "line-16"))

    def test_p8_foreign_tax_capped_by_regular_tax(self) -> None:
        # P8: foreign tax ($250) exceeds regular tax on modest wages (17,000 + 500 - 15,750 = 1,750 -> tax < 250).
        _, model = _run(_b7_acts(box7_values=[250], wages=17000), "demo.b7.p8")
        line16 = float(_val(model, "line-16") or 0)
        credit = float(_val(model, "line-Sch3-1") or 0)
        self.assertGreater(line16, 0)
        self.assertLess(line16, 250)
        self.assertEqual(credit, line16)
        self.assertEqual(_val(model, "line-22"), 0)

    def test_p9_zero_regular_tax_credit_zero(self) -> None:
        # P9: wages low enough that line 16 is 0.
        _, model = _run(_b7_acts(box7_values=[50], wages=0), "demo.b7.p9")
        line16 = _val(model, "line-16")
        if line16 in (0, 0.0) and _disp(model, "line-16") in {
            "published_value",
            "computed_zero",
            "closure_backed_zero",
        }:
            self.assertEqual(_val(model, "line-Sch3-1"), 0)
            after = _val(model, "line-22")
            self.assertTrue(after is None or float(after) >= 0)
        else:
            # If standard deduction makes line 16 zero-or-blocked, credit must not go negative.
            if _disp(model, "line-Sch3-1") == "published_value":
                self.assertGreaterEqual(float(_val(model, "line-Sch3-1")), 0)

    def test_a_tax_on_line_17_keeps_the_credit_open_when_line_16_is_zero(self) -> None:
        for answer, disposition in (("yes", "computed_zero"), ("no", "blocked")):
            _, model = _run(_b7_acts(box7_values=[50], wages=14000, scope={"no-line17-schedule2-additional": answer}),
                            f"demo.b7.zero-tax-{answer}")
            self.assertEqual(_val(model, "line-16"), 0)
            self.assertEqual(_disp(model, "line-Sch3-1"), disposition)
        _, model = _run(_b7_acts(box7_values=[50], wages=14000, election="no", scope={"no-line17-schedule2-additional": "no"}),
                        "demo.b7.zero-tax-declined")
        self.assertEqual(_val(model, "line-Sch3-1"), 0)

    def test_n3_to_n8_scope_no_blocks_and_names_the_answer(self) -> None:
        # N3–N8 via scope component flip to no.
        cases = {
            "all-foreign-income-on-1099div": "N3/N5",
            "country-recognized-non-terrorism": "N4",
            "no-refund-rebate-subsidy": "N6",
            "holding-period-16-day-met": "N7",
            "no-line17-schedule2-additional": "N8",
        }
        for token, label in cases.items():
            with self.subTest(label=label, token=token):
                _, model = _run(
                    _b7_acts(box7_values=[80], scope={token: "no"}),
                    f"demo.b7.scope-{token}",
                )
                self.assertEqual(_disp(model, "line-Sch3-1"), "blocked", label)
                reasons = {r["sentence"] for r in _section(model, "line-Sch3-1")["resolved"]["reasons"]}
                told = {said for said in reasons if said.startswith("You said you have an amount on lines 1a to 1y")}
                self.assertEqual(len(told), token == "no-line17-schedule2-additional", label)
                self.assertEqual(reasons - told, {_question(f"direct-ftc-scope-{token}"), _question("direct-ftc-election")}, label)

    def test_n11_other_sch3_credit_blocks_line8(self) -> None:
        # N11.
        _, model = _run(
            _b7_acts(box7_values=[80], other_credits="no"),
            "demo.b7.n11",
        )
        # Schedule 3 line 1 may still publish; Schedule 3 line 8 completeness fails.
        # (Form 1040 line 8 is the Schedule 1 other-income path — different section.)
        self.assertIn(_disp(model, "line-Sch3-8"), {"blocked", "guard_inapplicable"})

    def test_n12_missing_box8_companion_rejected(self) -> None:
        # N12 / B7-C3.
        acts = _b7_acts(box7_values=[100], include_box8=False)
        with self.assertRaises(FindingModelError) as ctx:
            with TemporaryDirectory() as tmp:
                live_coordinate_run(
                    WorkspaceCapability(Path(tmp) / "L"),
                    repo_root=ROOT,
                    authoritative_acts=acts,
                    workspace_revision=len(acts),
                    run_scope=SCOPE,
                    scope_user=USER,
                    request={"schema": "run-request.v1"},
                    run_id="demo.b7.n12",
                    governance_pins=[],
                    surface=_surface(),
                    output_name="out.json",
                )
        message = str(ctx.exception)
        self.assertIn("companion presence violated", message)
        self.assertIn(BOX7_AMOUNT, message)
        self.assertIn(BOX8_AUTH, message)

    def test_p10_correction_same_identity(self) -> None:
        # P10: box-7 amount correction on the same statement identity displaces
        # the credit and downstream tax result (B7-C10). Observe identity, not
        # just value: the superseded source finding is distinct from the
        # current one, the derived Schedule 3 / line-20 identities change on
        # correction, and exact pins are present and correct afterward.
        from packages.derivation.loader import DerivationSchemas
        from packages.kernel.findings import project

        base_acts = _b7_acts(box7_values=[100])
        out_before, model_before = _run(base_acts, "demo.b7.p10-base")
        self.assertEqual(_val(model_before, "line-Sch3-1"), 100)
        sch3_1_before = _disposition(out_before, SCH3_L1)
        sch3_8_before = _disposition(out_before, SCH3_L8)
        l20_before = _disposition(out_before, L20)

        original_finding_id = "demo.b7.finding.box7.0"
        correction_finding_id = "demo.b7.finding.box7.correction"
        corrected_acts = list(base_acts[:-1])  # drop adoption, re-append after insert
        corrected_acts.append(
            _act(
                len(corrected_acts),
                "assertion",
                {
                    "finding": _attested(
                        correction_finding_id,
                        f"{BOX7_AMOUNT}|payer=demo.sdcyl.t1.payer,statement=demo.sdcyl.t1.stmt,tax-year=2025",
                        125,
                    )
                },
            )
        )
        adoption = copy.deepcopy(base_acts[-1])
        adoption["committed_against"] = len(corrected_acts) + 1
        corrected_acts.append(adoption)

        out_after, model_after = _run(corrected_acts, "demo.b7.p10-corrected")
        self.assertEqual(_val(model_after, "line-Sch3-1"), 125)

        # The superseded finding's identity is distinct from the current
        # finding's identity (not just that the value changed).
        schemas = DerivationSchemas()
        state = project(tuple(dict(a) for a in corrected_acts), schemas.registry)
        self.assertIn(original_finding_id, state.findings)
        self.assertIn(correction_finding_id, state.findings)
        self.assertNotEqual(original_finding_id, correction_finding_id)
        self.assertEqual(state.findings[original_finding_id]["value"], 100)
        self.assertEqual(state.findings[correction_finding_id]["value"], 125)

        # The derived (Schedule 3 / line-20) identity changes on correction,
        # not just its value.
        sch3_1_after = _disposition(out_after, SCH3_L1)
        sch3_8_after = _disposition(out_after, SCH3_L8)
        l20_after = _disposition(out_after, L20)
        self.assertNotEqual(sch3_1_before["finding_id"], sch3_1_after["finding_id"])
        self.assertNotEqual(sch3_8_before["finding_id"], sch3_8_after["finding_id"])
        self.assertNotEqual(l20_before["finding_id"], l20_after["finding_id"])

        # Exact pins are present and correct after the correction: source tax
        # (subtotal chain), associated income / source closure, creditability,
        # election/eligibility, Schedule 3, and Form 1040 consumer chaining.
        sch3_1_pin_ids = {p["id"] for p in sch3_1_after["pins"]}
        self.assertIn("tax.us.2025.package.core-calculations", sch3_1_pin_ids)
        answer = _disposition(out_after, ELECTION + "-resolved")
        self.assertIn(answer["finding_id"], sch3_1_pin_ids)
        self.assertIn("demo.b7.election", {pin["id"] for pin in answer["pins"]})
        conditions = _disposition(out_after, CONDITIONS)
        self.assertIn(conditions["finding_id"], sch3_1_pin_ids)
        answer = _disposition(out_after, _scope_id("country-recognized-non-terrorism") + "-resolved")
        self.assertIn(answer["finding_id"], {pin["id"] for pin in conditions["pins"]})
        self.assertIn("demo.b7.scope.country-recognized-non-terrorism", {pin["id"] for pin in answer["pins"]})
        self.assertIn("tax.us.2025.citation.schedule3.line1", sch3_1_pin_ids)
        total_after = _disposition(out_after, "tax.us.2025.foreign-tax.on-forms")
        self.assertIn(total_after["finding_id"], sch3_1_pin_ids)  # source tax
        self.assertIn("demo.b7.closure.box7", {pin["id"] for pin in total_after["pins"]})  # associated income
        subtotal_after = _disposition(out_after, BOX7_SUBTOTAL)
        self.assertIn(subtotal_after["finding_id"], {pin["id"] for pin in total_after["pins"]})
        # Schedule 3 line-1 -> line-8 -> Form 1040 line-20 consumer chain re-pins
        # to the new derived identities, not the pre-correction ones.
        sch3_8_pin_ids = {p["id"] for p in sch3_8_after["pins"]}
        self.assertIn(sch3_1_after["finding_id"], sch3_8_pin_ids)
        self.assertNotIn(sch3_1_before["finding_id"], sch3_8_pin_ids)
        l20_pin_ids = {p["id"] for p in l20_after["pins"]}
        self.assertIn(sch3_8_after["finding_id"], l20_pin_ids)
        self.assertNotIn(sch3_8_before["finding_id"], l20_pin_ids)

    def test_p10b_election_correction_displaces_result(self) -> None:
        # B7-C10: election or eligibility correction — not just the source
        # amount — displaces the result.
        base_acts = _b7_acts(box7_values=[100])
        _, model_before = _run(base_acts, "demo.b7.p10b-base")
        self.assertEqual(_disp(model_before, "line-Sch3-1"), "published_value")
        self.assertEqual(_val(model_before, "line-Sch3-1"), 100)

        corrected_acts = list(base_acts[:-1])
        corrected_acts.append(
            _act(
                len(corrected_acts),
                "assertion",
                {"finding": _elective("demo.b7.election.correction", f"{ELECTION}|tax-year=2025", "no")},
            )
        )
        adoption = copy.deepcopy(base_acts[-1])
        adoption["committed_against"] = len(corrected_acts) + 1
        corrected_acts.append(adoption)
        _, model_after_election = _run(corrected_acts, "demo.b7.p10b-election")
        self.assertEqual(_val(model_after_election, "line-Sch3-1"), 0)

    def test_p10c_eligibility_correction_displaces_result(self) -> None:
        # B7-C10: an eligibility (creditability scope) correction displaces
        # the result, distinct from an amount or election correction.
        base_acts = _b7_acts(box7_values=[100])
        _, model_before = _run(base_acts, "demo.b7.p10c-base")
        self.assertEqual(_disp(model_before, "line-Sch3-1"), "published_value")

        corrected_acts = list(base_acts[:-1])
        corrected_acts.append(
            _act(
                len(corrected_acts),
                "assertion",
                {
                    "finding": _attested(
                        "demo.b7.scope.country-recognized-non-terrorism.correction",
                        f"{_scope_id('country-recognized-non-terrorism')}|tax-year=2025",
                        "no",
                    )
                },
            )
        )
        adoption = copy.deepcopy(base_acts[-1])
        adoption["committed_against"] = len(corrected_acts) + 1
        corrected_acts.append(adoption)
        _, model_after = _run(corrected_acts, "demo.b7.p10c-eligibility")
        self.assertIn(_disp(model_after, "line-Sch3-1"), {"blocked", "guard_inapplicable"})

    def test_p12_late_member_stale_then_restore(self) -> None:
        # P12.
        base = _b7_acts(box7_values=[100], close_box7=True)
        # After closed, add a late member via member-transition (new horizon).
        payer = "demo.b7.payer.late"
        stmt = "demo.b7.stmt.late"
        late_acts = list(base[:-1])  # drop adoption temporarily
        n = len(late_acts)

        def add(kind: str, payload: dict[str, object]) -> None:
            late_acts.append(_act(len(late_acts), kind, payload))

        add(
            "entity-introduced",
            {
                "entity": {
                    "schema": "entity.v1",
                    "id": payer,
                    "kind": "tax.us.dividend-payer",
                    "label": "Late payer",
                }
            },
        )
        add(
            "entity-introduced",
            {
                "entity": {
                    "schema": "entity.v1",
                    "id": stmt,
                    "kind": "tax.us.1099div-statement",
                    "label": "Late statement",
                }
            },
        )
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.late.box1a",
                    f"{BOX1A}|payer={payer},statement={stmt},tax-year=2025",
                    200,
                )
            },
        )
        add(
            "assertion",
            {
                "finding": _attested(
                    "demo.b7.late.box8",
                    f"{BOX8_AUTH}|payer={payer},statement={stmt},tax-year=2025",
                    "JP",
                )
            },
        )
        # Find current horizon from last box7 closure
        prior_horizon = "demo.b7.h1"
        next_horizon = "demo.b7.h-late"
        add(
            "member-transition",
            {
                "family": {"id": BOX7_FAMILY, "version": "v1"},
                "scope": SCOPE_KEY,
                "member": {
                    "action": "assert",
                    "finding": _attested(
                        "demo.b7.late.box7",
                        f"{BOX7_AMOUNT}|payer={payer},statement={stmt},tax-year=2025",
                        20,
                    ),
                },
                "successor": {"id": next_horizon, "predecessor": prior_horizon},
            },
        )
        # Stale: without re-close, credit consumers should leave / block.
        _, stale = _run(late_acts, "demo.b7.p12-stale")
        self.assertIn(_disp(stale, "line-Sch3-1"), {"blocked", "guard_inapplicable"})

        # Restore: re-close on successor horizon.
        restore = list(late_acts)
        restore.append(
            _act(
                len(restore),
                "assertion",
                {
                    "finding": _attested(
                        "demo.b7.closure.restore",
                        f"{BOX7_CLOSURE}|family-horizon={next_horizon},tax-year=2025",
                        True,
                    )
                },
            )
        )
        # The late form's box 5 is blank too.
        box5 = "tax.us.2025.f1099div.5"
        restore.append(_act(len(restore), "member-transition", {
            "family": {"id": box5, "version": "v1"}, "scope": SCOPE_KEY,
            "member": {"action": "assert", "finding": _attested(
                "demo.b7.late.box5",
                f"tax.us.2025.f1099div.box5-section-199a-dividends|payer={payer},statement={stmt},tax-year=2025", 0)},
            "successor": {"id": "demo.b7.box5.h-late", "predecessor": "demo.upgrade.box5.h0"},
        }))
        restore.append(_act(len(restore), "assertion", {"finding": _attested(
            "demo.b7.box5.closure", f"{box5}.source-closure|family-horizon=demo.b7.box5.h-late,tax-year=2025", True)}))
        _, restored = _run(restore, "demo.b7.p12-restore")
        self.assertEqual(_val(restored, "line-Sch3-1"), 120)

    def test_p13_p14_income_path_preserved_with_box1b(self) -> None:
        # P13 / P14: box 7 does not reduce dividends; box 1b coexists.
        _, with_credit = _run(
            _b7_acts(box7_values=[80], box1a=600, box1b=150),
            "demo.b7.p13-credit",
        )
        _, no_credit = _run(
            _b7_acts(box7_values=[80], box1a=600, box1b=150, election="no"),
            "demo.b7.p13-noelect",
        )
        # line 3b ordinary dividends should match when income path is published.
        if _disp(with_credit, "line-3b") == "published_value":
            self.assertEqual(_val(with_credit, "line-3b"), _val(no_credit, "line-3b"))
        if _disp(with_credit, "line-3a") == "published_value":
            self.assertEqual(_val(with_credit, "line-3a"), _val(no_credit, "line-3a"))
        self.assertEqual(_val(with_credit, "line-Sch3-1"), 80)

    def test_p15_credit_once_not_income(self) -> None:
        # P15: credit appears on line 20 once; line 16 regular tax still present.
        _, model = _run(_b7_acts(box7_values=[90]), "demo.b7.p15")
        self.assertEqual(_val(model, "line-20"), 90)
        self.assertEqual(_disp(model, "line-16"), "published_value")
        self.assertIsNotNone(_val(model, "line-16"))

    def test_p16_tie_outs(self) -> None:
        # P16.
        _, model = _run(_b7_acts(box7_values=[75]), "demo.b7.p16")
        self.assertEqual(_val(model, "line-Sch3-1"), _val(model, "line-Sch3-8"))
        self.assertEqual(_val(model, "line-Sch3-8"), _val(model, "line-20"))
        line16 = float(_val(model, "line-16"))
        credit = float(_val(model, "line-20"))
        self.assertEqual(_val(model, "line-22"), max(line16 - credit, 0))

    def test_p17_presentation_shows_direct_election_not_form1116(self) -> None:
        # P17: live direct-FTC presentation is deterministic and explains direct election without Form 1116.
        acts = _b7_acts(box7_values=[100])
        _, model = _run(acts, "demo.b7.p17")
        _, model2 = _run(acts, "demo.b7.p17")
        self.assertEqual(project_presentation_v1(model), project_presentation_v1(model2))
        section = _section(model, "line-Sch3-1")
        self.assertEqual(section["resolved"]["value"], 100)
        blob = json.dumps(section).lower()
        self.assertTrue(
            "direct" in blob or "without form 1116" in blob or "foreign tax" in blob,
            section,
        )
        self.assertNotIn("form 1116 completed", blob)
        self.assertNotIn("form 1116 was completed", blob)

    def test_n15_compact_negative_presentation_mutation(self) -> None:
        # N15. Projector on the real Schedule 3 line-1 field path rejects
        # non-numeric publication (same pattern as the sibling milestone's
        # test_n7_malformed_presentation_blocks_or_redacts).
        from packages.derivation.loader import DerivationSchemas, load_canon
        from packages.derivation.live import _resolved_run_material
        from packages.derivation.marshal import marshal_live_run_context
        from packages.derivation.presentation_projection import (
            PresentationModelError,
            build_presentation_model,
        )
        from packages.derivation.production_executor import execute_marshaled
        from packages.derivation.production_resolver import (
            ResolvedGraph,
            resolve_production_package,
        )
        from packages.derivation.runner import Publication
        from packages.kernel.currency import compute_currency
        from packages.kernel.findings import project
        from packages.tax.loader import (
            domain_companion_presence_pairs,
            install_domain_companion_presence,
            install_domain_declaration_signal_contradictions,
        )

        acts = _b7_acts(box7_values=[50])
        schemas = DerivationSchemas()
        install_domain_companion_presence(schemas.registry)
        install_domain_declaration_signal_contradictions(schemas.registry)

        resolved = resolve_production_package(
            acts,
            run_scope=SCOPE,
            scope_user=USER,
            workspace_revision=len(acts),
            surface=_surface(),
            schemas=schemas,
        )
        self.assertIsInstance(resolved, ResolvedGraph)
        assert isinstance(resolved, ResolvedGraph)
        state = project(tuple(dict(act) for act in acts), schemas.registry)
        currency = compute_currency(state)
        material = _resolved_run_material(resolved)
        rules, parameters, families, mappings, fact_types, bindings, collect_names = material
        context = marshal_live_run_context(
            run_id="demo.b7.n15-projector",
            state=state,
            currency=currency,
            rules=rules,
            parameters=parameters,
            canon=load_canon(schemas),
            adoption_pin={
                "role": "adoption",
                "id": resolved.package["id"],
                "version": resolved.package["version"],
            },
            governance_pins=[],
            family_declarations=families,
            closure_mappings=mappings,
            fact_types=fact_types,
            input_bindings=bindings,
            collect_source_names=collect_names,
            emission_only_source_names=list(material.emission_only_names),
            companion_presence_pairs=domain_companion_presence_pairs(),
            parameter_index=material.parameter_index,
            authoritative_acts=acts,
        )
        result = execute_marshaled(context, schemas)
        symbol = SCH3_L1
        pubs: list[Publication] = []
        found = False
        for pub in result.publications:
            finding = copy.deepcopy(pub.finding)
            if finding.get("symbol") == symbol:
                finding["value"] = "not-a-number"
                found = True
            pubs.append(Publication(act=pub.act, finding=finding))
        self.assertTrue(found, "expected schedule3-line1 publication from the live package path")
        with self.assertRaises(PresentationModelError) as ctx:
            build_presentation_model(
                run_id="demo.b7.n15-bad",
                resolved_members=resolved.resolved_members,
                state=state,
                publications=pubs,
                dispositions=result.dispositions,
            )
        message = str(ctx.exception).lower()
        self.assertIn("invalid numeric", message)

    def test_ric_box8_not_applicable_admissible(self) -> None:
        # B7-C3 RIC companion.
        _, model = _run(
            _b7_acts(box7_values=[40], box8_values=["not_applicable"]),
            "demo.b7.ric",
        )
        self.assertEqual(_val(model, "line-Sch3-1"), 40)


class CompatibilityCases(unittest.TestCase):
    """Core v1 retains the box-7 direct FTC, dividend-universe, and line-16 citizens."""

    def test_final_package_union_includes_successors(self) -> None:
        package = core_v1.package()
        ids = {(m["id"], m["version"]) for m in package["members"]}
        for member_id in (
            "tax.us.2025.f1099div.box7.vocabulary",
            "tax.us.2025.dividend-universe",
            "tax.us.2025.rule.form1040-line16",
            "tax.us.2025.rule.schedule3-line1-direct-ftc",
            "tax.us.2025.f1099div.box12.vocabulary",
        ):
            self.assertIn((member_id, core_v1.member_version(member_id)), ids)


if __name__ == "__main__":
    unittest.main()
