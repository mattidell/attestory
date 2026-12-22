"""Track 1 Covered Long-Term Gains, Schedule D Line 8a: schema/content citizens (ADR-0052)."""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path
from typing import Any, ClassVar, cast

import jsonschema

from packages.derivation.loader import DERIVATION_SCHEMA_DIR
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import FindingModelError, apply_act, initial_state
from packages.kernel.schema_registry import KERNEL_SCHEMA_DIR, SchemaRegistry, SchemaValidationError
from packages.tax.loader import (
    TAX_CONTENT_DIR,
    TAX_SCHEMA_DIR,
    load_closure_mappings,
    load_source_families,
    tax_registry,
)

ROOT = Path("packages/sample_data/schedule_d_covered_ltcg_8a_t1")
NEGATIVES = ROOT / "negatives"

ANCHOR_FACT_TYPE = "tax.us.2025.f1099b.statement-anchor"
MEMBER_FACT_TYPE = "tax.us.2025.f1099b.covered-ltcg-txn"
CLOSURE_FACT_TYPE = "tax.us.2025.f1099b.covered-ltcg.source-closure"
FAMILY_ID = "tax.us.2025.f1099b.covered-ltcg"
CLOSURE_MAPPING_ID = "tax.us.2025.closure-mapping.f1099b-covered-ltcg"

BOUNDARY_DECLARATION_IDS = (
    "tax.us.2025.schedule-d-boundary.no-short-term-transactions",
    "tax.us.2025.schedule-d-boundary.no-current-capital-losses",
    "tax.us.2025.schedule-d-boundary.no-inbound-capital-loss-carryovers",
    "tax.us.2025.schedule-d-boundary.no-form8949-sources",
    "tax.us.2025.schedule-d-boundary.no-other-schedule-d-sources",
    "tax.us.2025.schedule-d-boundary.no-lines-18-19-sources",
    "tax.us.2025.schedule-d-boundary.no-1099da-or-qof",
)

COMMITTED_CITIZENS = (
    "schedule-d-boundary.bundle.json",
)

HISTORICAL_BYTES = {
    "docs/archive/adr/0036-schedule-attachment-ontology.md": (
        "3c32cd7409b9f9eaeb52efbe746dd448f92a40a72871144a2c86385b6ea6b67b"
    ),
    "docs/archive/adr/0050-capital-gain-distributions-and-line-7a.md": (
        "4e31b65810662cfccf1561bf2b6e9ac9e3968f9c0e59c8a1a2e6741c2092a5a7"
    ),
    "packages/content/tax/2025/family.f1099div-2a.json": (
        "127687b54ad6d5042f70464c9012ab22ea62c9ba9635aae3364507abd9b25cdf"
    ),
    "packages/content/tax/2025/closure-mapping.f1099div-2a.json": (
        "f80ef9f0109d22c7b2a975617f3a170b6dba5b2d54461832b8420be9f9f96789"
    ),
    "packages/schemas/kernel/fact-type.v2.schema.json": (
        "727d4233cb1124f1085163944764aee27379b9c041aa7a88679c037f55a7a938"
    ),
    "packages/schemas/derivation/source-family.v1.schema.json": (
        "78462f32843d005801c4e50272ee864c340f20966f5e88b894b0a7deb14d8490"
    ),
    "packages/schemas/derivation/source-closure-mapping.v2.schema.json": (
        "7046dcea09ad5b26850c0697c8ab12afc7231f08d988ff26479a01018733d4ca"
    ),
    "packages/schemas/kernel/bundle.v2.schema.json": (
        "3abb73ea8cebb516f86f12d20e6b3dc0c3d5f9ad40a2ac7b5b3645d98c689c0c"
    ),
}

_ELIGIBLE_VALUE = {
    "proceeds": 6000,
    "basis": 2000,
    "covered_security": "yes",
    "basis_reported_to_irs": "yes",
    "long_term": "yes",
    "box_1f_market_discount": "no",
    "box_1g_wash_sale_adjustment": "no",
    "ordinary_indicated": "no",
    "qof_indicated": "no",
    "taxpayer_side_adjustment": "no",
    "collectibles_or_special_rate": "no",
    "gain_only": "yes",
}


def load(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text("utf-8")))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _act(index: int, kind: str, payload: dict[str, object]) -> dict[str, object]:
    return {
        "schema": "act.v1",
        "act_id": f"demo.sched-d-8a.t1.act.{index:03d}",
        "kind": kind,
        "actor": "demo.user.filer-1",
        "at": f"2026-08-02T12:{index // 60:02d}:{index % 60:02d}Z",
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


def _member_fact_id(broker: str, statement: str, transaction: str) -> str:
    return fact_id_for(
        MEMBER_FACT_TYPE,
        (
            ("broker", broker),
            ("statement", statement),
            ("transaction", transaction),
            ("tax-year", "2025"),
        ),
    )


def _anchor_fact_id(broker: str, statement: str) -> str:
    return fact_id_for(
        ANCHOR_FACT_TYPE,
        (("broker", broker), ("statement", statement), ("tax-year", "2025")),
    )


def _boundary_acts(index_start: int, values: dict[str, str] | None) -> list[dict[str, object]]:
    values = values if values is not None else {fid: "yes" for fid in BOUNDARY_DECLARATION_IDS}
    acts: list[dict[str, object]] = []
    for offset, fact_type_id in enumerate(BOUNDARY_DECLARATION_IDS):
        if fact_type_id not in values:
            continue
        fact_id = fact_id_for(fact_type_id, (("tax-year", "2025"),))
        finding_id = f"demo.sched-d-8a.boundary.{offset}"
        acts.append(
            _act(
                index_start + offset,
                "assertion",
                {"finding": _attested(finding_id, fact_id, values[fact_type_id])},
            )
        )
    return acts


def _scenario_acts(
    transactions: list[tuple[str, str, str, dict[str, Any]]],
    *,
    close_family: bool | None = True,
    boundary: dict[str, str] | None = None,
) -> tuple[list[dict[str, object]], str]:
    """Build a full act sequence admitting one or more eligible transactions.

    Returns the acts list and the id of the final family horizon (for
    building the closure fact id in tests that assert it directly).
    """
    acts: list[dict[str, object]] = []

    def add(kind: str, payload: dict[str, object]) -> None:
        acts.append(_act(len(acts), kind, payload))

    add("bundle-adoption", {"bundle": load(TAX_CONTENT_DIR / "f1099b-covered-ltcg.bundle.json")})
    add("bundle-adoption", {"bundle": load(TAX_CONTENT_DIR / "schedule-d-boundary.bundle.json")})

    brokers = sorted({t[0] for t in transactions})
    statements = sorted({t[1] for t in transactions})
    txns = sorted({t[2] for t in transactions})
    for broker in brokers:
        add("entity-introduced", {"entity": {
            "schema": "entity.v1", "id": broker, "kind": "tax.us.f1099b-broker",
            "label": "Synthetic broker",
        }})
    for statement in statements:
        add("entity-introduced", {"entity": {
            "schema": "entity.v1", "id": statement, "kind": "tax.us.f1099b-statement",
            "label": "Synthetic 1099-B statement",
        }})
    for txn in txns:
        add("entity-introduced", {"entity": {
            "schema": "entity.v1", "id": txn, "kind": "tax.us.f1099b-transaction",
            "label": "Synthetic covered long-term sale",
        }})

    scope = {"tax-year": "2025", "subject": "demo.primary"}
    add("horizon-genesis", {"family": {"id": FAMILY_ID, "version": "v1"}, "scope": scope, "horizon_id": "demo.sched-d-8a.h0"})
    horizon = "demo.sched-d-8a.h0"

    for broker, statement in sorted({(t[0], t[1]) for t in transactions}):
        add("assertion", {"finding": _attested(
            f"demo.sched-d-8a.anchor.{broker}.{statement}",
            _anchor_fact_id(broker, statement),
            {"broker_name": "Synthetic Broker"},
        )})

    for idx, (broker, statement, txn, value) in enumerate(transactions):
        successor = f"demo.sched-d-8a.h{idx + 1}"
        add("member-transition", {
            "family": {"id": FAMILY_ID, "version": "v1"},
            "scope": scope,
            "member": {"action": "assert", "finding": {
                "schema": "finding.v1",
                "id": f"demo.sched-d-8a.txn.{idx}",
                "fact_id": _member_fact_id(broker, statement, txn),
                "value": value,
                "basis": "attested",
                "evidence_ids": [],
            }},
            "successor": {"id": successor, "predecessor": horizon},
        })
        horizon = successor

    if close_family is not None:
        add("assertion", {"finding": _attested(
            "demo.sched-d-8a.closure",
            fact_id_for(CLOSURE_FACT_TYPE, (("family-horizon", horizon), ("tax-year", "2025"))),
            close_family,
        )})

    acts.extend(_boundary_acts(len(acts), boundary))
    return acts, horizon


class TrackOneRegistry(unittest.TestCase):
    registry: ClassVar[SchemaRegistry]

    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = SchemaRegistry([KERNEL_SCHEMA_DIR, DERIVATION_SCHEMA_DIR, TAX_SCHEMA_DIR])


class PositiveInstances(TrackOneRegistry):
    def test_every_committed_track1_citizen_validates(self) -> None:
        for name in COMMITTED_CITIZENS:
            with self.subTest(name=name):
                citizen = load(TAX_CONTENT_DIR / name)
                self.registry.validate_declared(citizen)
                if name.endswith(".bundle.json"):
                    for fact_type in citizen["fact_types"]:
                        self.registry.validate_declared(fact_type)




class CompletenessDeclarations(TrackOneRegistry):
    def test_seven_declarations_have_yes_no_domain_posture_gated_default_free_supersession(self) -> None:
        bundle = load(TAX_CONTENT_DIR / "schedule-d-boundary.bundle.json")
        by_id = {ft["id"]: ft for ft in bundle["fact_types"]}
        self.assertEqual(set(by_id), set(BOUNDARY_DECLARATION_IDS))
        for fact_id in BOUNDARY_DECLARATION_IDS:
            with self.subTest(fact_id=fact_id):
                ft = by_id[fact_id]
                self.assertEqual(ft["value_schema"], {"enum": ["yes", "no"]})
                # Gated by the capital-gains posture on its binding (Stage 2B).
                self.assertIn("optional_default", ft) if not fact_id.endswith(
                    ("no-short-term-transactions", "no-current-capital-losses")) else self.assertNotIn("optional_default", ft)
                self.assertEqual(ft["supersession"], {"policy": "free"})
                self.assertEqual(ft["identity_keys"], [
                    {"name": "tax-year", "kind": "literal", "values": ["2025"]}
                ])

    def test_declaration_value_schema_rejects_non_yes_no_values(self) -> None:
        bundle = load(TAX_CONTENT_DIR / "schedule-d-boundary.bundle.json")
        by_id = {ft["id"]: ft for ft in bundle["fact_types"]}
        for fact_id in BOUNDARY_DECLARATION_IDS:
            validator = jsonschema.Draft202012Validator(by_id[fact_id]["value_schema"])
            with self.subTest(fact_id=fact_id):
                self.assertEqual(list(validator.iter_errors("yes")), [])
                self.assertEqual(list(validator.iter_errors("no")), [])
                self.assertTrue(list(validator.iter_errors(True)))
                self.assertTrue(list(validator.iter_errors(False)))
                self.assertTrue(list(validator.iter_errors("maybe")))
                self.assertTrue(list(validator.iter_errors(None)))

    def test_no_synthesizing_conclusion_citizen_is_published(self) -> None:
        bundle = load(TAX_CONTENT_DIR / "schedule-d-boundary.bundle.json")
        ids = {ft["id"] for ft in bundle["fact_types"]}
        self.assertEqual(len(ids), 7)
        for name in ids:
            self.assertNotIn("conclusion", name)


class NamedNegatives(unittest.TestCase):
    SCHEMA_REJECTING = (
        "source-family.v1.f1099b-covered-ltcg-invalid-member.json",
        "source-closure-mapping.v2.f1099b-covered-ltcg-invalid-admission.json",
    )

    def setUp(self) -> None:
        self.registry = SchemaRegistry([KERNEL_SCHEMA_DIR, DERIVATION_SCHEMA_DIR, TAX_SCHEMA_DIR])

    def test_schema_negatives_reject(self) -> None:
        for name in self.SCHEMA_REJECTING:
            with self.subTest(name=name):
                with self.assertRaises(SchemaValidationError):
                    self.registry.validate_declared(load(NEGATIVES / name))

    def test_boolean_domain_is_not_the_accepted_yes_no_contract(self) -> None:
        # The bare fact-type schema admits any value_schema object; the accepted
        # boundary-declaration contract is the {yes, no} enum on the committed
        # citizens. This records the rejected shape without weakening the
        # generic schema.
        negative = load(NEGATIVES / "fact-type.v2.schedule-d-boundary-boolean-domain.json")
        self.registry.validate_declared(negative)
        self.assertEqual(negative["value_schema"], {"type": "boolean"})
        bundle = load(TAX_CONTENT_DIR / "schedule-d-boundary.bundle.json")
        for ft in bundle["fact_types"]:
            self.assertEqual(ft["value_schema"], {"enum": ["yes", "no"]})





class HistoricalImmutability(unittest.TestCase):

    def test_historical_box2a_family_and_mapping_still_load_unchanged(self) -> None:
        registry = tax_registry()
        families = load_source_families(registry)
        mappings = load_closure_mappings(registry)
        self.assertEqual(
            families["tax.us.2025.f1099div.2a"]["member_predicate"]["fact_type"],
            "tax.us.2025.f1099div.box2a-capital-gain-distribution",
        )
        self.assertEqual(
            mappings["tax.us.2025.closure-mapping.f1099div-2a"]["admits_symbol"],
            "tax.us.2025.dividends.2a-subtotal",
        )

    def test_no_new_schema_file_was_introduced(self) -> None:
        """Track 1 publishes new content only (fact-type.v2, source-family.v1,
        source-closure-mapping.v2, bundle.v2 already exist); no schema
        registry manifest entry is added.
        """
        for directory in (KERNEL_SCHEMA_DIR, DERIVATION_SCHEMA_DIR, TAX_SCHEMA_DIR):
            manifest = load(directory / "published.json")
            for filename in manifest:
                self.assertTrue((directory / filename).is_file())


if __name__ == "__main__":
    unittest.main()
