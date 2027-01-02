"""Source Completeness Track 4: 1099-INT box-1 content and B1 subtotal.

ADR-0015 statement-instance identity and ADR-0016 exact family meaning as
committed production content: the box-1 fact type keys on payer and
logical statement instance (never evidence), the family declaration and
adopted mapping validate as a pair, the one aggregation rule publishes
the B1 subtotal symbol only — no Form 1040 line-2b binding exists.
"""

import copy
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.reference_runner import run_reference
from packages.derivation.runner import InputFinding, RunContext, RunResult, SourceFact, run
from packages.derivation.source_authority import (
    SourceAuthorityError,
    audit_collect_authority,
)
from packages.kernel.schema_registry import SchemaRegistry, SchemaValidationError
from packages.tax import statements
from tests import core_v1
from tools.package_successor import load_corpus
from packages.tax.loader import (
    TAX_CONTENT_DIR,
    load_closure_mappings,
    load_f1099int_bundle,
    load_form_fields,
    load_source_families,
    tax_registry,
)

SCENARIOS = Path("packages/sample_data/tax/scenarios")
EXAMPLES = Path("packages/sample_data/tax/examples")

BOX1_FACT_TYPE = "tax.us.2025.f1099int.box1-interest"
CLOSURE_FACT_TYPE = "tax.us.2025.f1099int.b1.source-closure"
FAMILY_ID = "tax.us.2025.f1099int.b1"
RULE_ID = "tax.us.2025.rule.f1099int-b1-subtotal"
SUBTOTAL_SYMBOL = "tax.us.2025.interest.b1-subtotal"


def _load(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(path.read_text("utf-8"))
    return loaded


class VocabularyContract(unittest.TestCase):
    """ADR-0015: statement-keyed identity; ADR-0017: horizon-keyed closure."""

    registry: SchemaRegistry
    fact_types: dict[str, dict[str, Any]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = tax_registry()
        cls.fact_types = {
            ft["id"]: ft for ft in load_f1099int_bundle(cls.registry)["fact_types"]
        }

    def test_bundle_carries_exactly_the_two_fact_types(self) -> None:
        self.assertEqual(
            sorted(self.fact_types), sorted([BOX1_FACT_TYPE, CLOSURE_FACT_TYPE])
        )

    def test_box1_identity_is_payer_statement_year_never_evidence(self) -> None:
        keys = {k["name"]: k for k in self.fact_types[BOX1_FACT_TYPE]["identity_keys"]}
        self.assertEqual(sorted(keys), ["payer", "statement", "tax-year"])
        self.assertEqual(keys["payer"]["entity_kind"], "tax.us.interest-payer")
        self.assertEqual(keys["statement"]["entity_kind"], "tax.us.1099int-statement")
        self.assertEqual(
            keys["tax-year"], {"name": "tax-year", "kind": "literal", "values": ["2025"]}
        )

    def test_closure_is_keyed_on_the_family_horizon(self) -> None:
        closure = self.fact_types[CLOSURE_FACT_TYPE]
        keys = {k["name"]: k for k in closure["identity_keys"]}
        self.assertEqual(keys["family-horizon"]["entity_kind"], "kernel.family-horizon")
        self.assertEqual(closure["nature"], "determinable")
        self.assertEqual(closure["value_schema"], {"type": "boolean"})

    def test_evidence_key_kind_has_no_schema_branch(self) -> None:
        box1 = copy.deepcopy(self.fact_types[BOX1_FACT_TYPE])
        box1["identity_keys"].append(
            {"name": "upload", "kind": "evidence", "evidence_kind": "tax.us.1099int-upload"}
        )
        with self.assertRaises(SchemaValidationError):
            self.registry.validate_declared(box1)

    def test_two_same_payer_statement_instances_are_distinct_entities(self) -> None:
        one = _load(EXAMPLES / "entity.1099int-stmt-alpha-1.json")
        two = _load(EXAMPLES / "entity.1099int-stmt-alpha-2.json")
        self.assertEqual(one["kind"], two["kind"])
        self.assertNotEqual(one["id"], two["id"])


class FamilyAndMapping(unittest.TestCase):
    """ADR-0014/0016 as committed, pair-validated adopted content."""

    def test_family_and_mapping_load_as_a_valid_pair(self) -> None:
        families = load_source_families()
        mappings = load_closure_mappings()
        self.assertIn(FAMILY_ID, families)
        mapping = next(
            m for m in mappings.values()
            if isinstance(m.get("family"), dict) and m["family"]["id"] == FAMILY_ID
        )
        m_type = mapping["member_fact_type"]
        member_id = m_type["id"] if isinstance(m_type, dict) else m_type
        c_type = mapping["closure_fact_type"]
        closure_id = c_type["id"] if isinstance(c_type, dict) else c_type
        self.assertEqual(member_id, BOX1_FACT_TYPE)
        self.assertEqual(closure_id, CLOSURE_FACT_TYPE)
        self.assertEqual(mapping["admits_symbol"], SUBTOTAL_SYMBOL)

    def test_the_exact_claim_says_box1_only(self) -> None:
        family = load_source_families()[FAMILY_ID]
        self.assertIn("box 1 only", family["closure_claim"])
        self.assertIn("line 2b", family["closure_claim"])
        self.assertEqual(family["authorizes_subtotal"], SUBTOTAL_SYMBOL)

    def test_rule_collects_the_family_and_publishes_its_subtotal(self) -> None:
        rule = core_v1.load_content("rule.f1099int-b1-subtotal.json")
        families = load_source_families()
        mappings = list(load_closure_mappings().values())
        audit_collect_authority([rule], mappings, list(families.values()))
        self.assertEqual(rule["publishes"], SUBTOTAL_SYMBOL)
        self.assertEqual(rule["role"], "computation")

    def test_a_broadened_rule_fails_the_authority_audit(self) -> None:
        rule = core_v1.load_content("rule.f1099int-b1-subtotal.json")
        rule["publishes"] = "tax.us.2025.interest.total-taxable"
        with self.assertRaisesRegex(SourceAuthorityError, "authorizes only"):
            audit_collect_authority(
                [rule],
                list(load_closure_mappings().values()),
                list(load_source_families().values()),
            )

    def test_no_form_field_binds_the_b1_subtotal(self) -> None:
        # ADR-0016 decision 5 / milestone non-goal: no line-2b citizen.
        for field in load_form_fields().values():
            self.assertNotEqual(field["binds_symbol"], SUBTOTAL_SYMBOL)


class StatementMechanics(unittest.TestCase):
    """ADR-0015 decision 5: deterministic sameness without evidence keys."""

    def key(self, ref: str) -> statements.StatementKey:
        return statements.statement_key("demo-payer-bank-alpha", "2025", ref)

    def test_two_same_payer_returns_are_distinct_new_originals(self) -> None:
        recorded = frozenset({self.key("a")})
        self.assertEqual(
            statements.classify_assertion(self.key("b"), recorded, corrected=False),
            statements.NEW_ORIGINAL,
        )

    def test_replayed_same_return_is_a_rejected_duplicate(self) -> None:
        recorded = frozenset({self.key("a")})
        self.assertEqual(
            statements.classify_assertion(self.key("a"), recorded, corrected=False),
            statements.DUPLICATE,
        )

    def test_corrected_copy_of_recorded_return_is_a_correction(self) -> None:
        recorded = frozenset({self.key("a")})
        self.assertEqual(
            statements.classify_assertion(self.key("a"), recorded, corrected=True),
            statements.CORRECTION,
        )

    def test_correction_without_a_target_is_rejected(self) -> None:
        with self.assertRaisesRegex(statements.StatementIdentityError, "must correct"):
            statements.classify_assertion(self.key("a"), frozenset(), corrected=True)

    def test_evidence_flavored_reference_is_rejected(self) -> None:
        for ref in ("upload-3", "scan.2025.pdf", "document-7", "evidence:9"):
            with self.subTest(ref=ref):
                with self.assertRaises(statements.StatementIdentityError):
                    self.key(ref)

    def test_payer_account_keying_would_collide_the_two_slip_case(self) -> None:
        # The ADR-0015 rejected alternative, reproduced: keying on payer
        # (or payer+account) alone merges two same-account returns that
        # the statement key keeps distinct.
        first, second = self.key("a"), self.key("b")
        self.assertNotEqual(first, second)
        payer_account_key = (first.payer_id, first.tax_year)
        self.assertEqual(payer_account_key, (second.payer_id, second.tax_year))

    def test_statement_entity_ids_are_deterministic(self) -> None:
        self.assertEqual(
            statements.statement_entity_id(self.key("a")),
            "stmt.demo-payer-bank-alpha.2025.a",
        )
        example = _load(EXAMPLES / "entity.1099int-stmt-alpha-1.json")
        self.assertEqual(example["id"], statements.statement_entity_id(self.key("a")))


class PackageClosure(unittest.TestCase):
    def test_the_core_package_owns_the_b1_subtotal_through_its_rule(self) -> None:
        # The interest-slice package is gone; the core package pins the rule.
        # Validating the whole core takes tens of seconds and every live run
        # does it, so this checks the ownership claim: exactly one member
        # publishes the B1 subtotal, and it is the rule.
        corpus, _ = load_corpus(core_v1.CONTENT)
        owners = [
            member["id"] for member in core_v1.package()["members"]
            if corpus[(member["id"], member["version"])].get("publishes") == SUBTOTAL_SYMBOL
        ]
        self.assertEqual(owners, [RULE_ID])


class ScenarioRuns(unittest.TestCase):
    NAMES = ("single_1099int", "two_1099int_same_payer", "present_zero_1099int")

    def setUp(self) -> None:
        self.schemas = DerivationSchemas()
        self.canon = load_canon(self.schemas)

    def _context(self, name: str) -> RunContext:
        scenario = _load(SCENARIOS / name / "scenario.json")
        return RunContext(
            run_id=scenario["run_id"],
            rules=scenario["rules"],
            parameters={p["id"]: p for p in scenario["parameters"]},
            canon=self.canon,
            inputs=[InputFinding(**i) for i in scenario["inputs"]],
            sources=[SourceFact(**s) for s in scenario["sources"]],
            adoption_pin=scenario["adoption_pin"],
            governance_pins=scenario["governance_pins"],
        )

    def _blob(self, result: RunResult) -> str:
        findings = sorted((p.finding for p in result.publications), key=lambda f: f["symbol"])
        return json.dumps(findings, sort_keys=True, separators=(",", ":"))

    def test_values_and_two_runner_parity(self) -> None:
        expected = {
            "single_1099int": "120",
            "two_1099int_same_payer": "155",
            "present_zero_1099int": "0",
        }
        for name, value in expected.items():
            with self.subTest(scenario=name):
                ctx = self._context(name)
                primary = run(ctx, self.schemas)
                published = {p.finding["symbol"]: p.finding["value"] for p in primary.publications}
                self.assertEqual(published[SUBTOTAL_SYMBOL], value)
                self.assertEqual(self._blob(primary), self._blob(run_reference(ctx, self.schemas)))

    def test_present_computed_zero_pins_its_source_never_closure(self) -> None:
        result = run(self._context("present_zero_1099int"), self.schemas)
        self.assertEqual(result.blocked, [])
        finding = result.publications[0].finding
        pinned = {p["id"] for p in finding["pins"]}
        self.assertIn("demo-finding-1099int-alpha-a-box1", pinned)
        for pin_id in pinned:
            self.assertNotIn("closure", pin_id)
            self.assertNotIn(FAMILY_ID, {pin_id})

    def test_cli_goldens_are_stable(self) -> None:
        for name in self.NAMES:
            with self.subTest(scenario=name):
                expected_text = (SCENARIOS / name / "expected" / "report.txt").read_text("utf-8")
                completed = subprocess.run(
                    [sys.executable, "-m", "packages.derivation.runners.derive",
                     "--scenario", str(SCENARIOS / name / "scenario.json"), "--legacy-tree"],
                    capture_output=True, text=True, check=True,
                )
                self.assertEqual(completed.stdout, expected_text)


class DataSafety(unittest.TestCase):
    # Track 2 review finding 3 repair: the digit-run exemption is scoped to
    # this one statutory-constant parameter citizen (the $750,000/$375,000
    # Form 1098 mortgage acquisition-debt limits), never to the whole
    # parameter-declaration.v1 class. Every other parameter file - including
    # any future one - stays subject to the ordinary digit-run gate.
    _EXEMPT_PARAMETER_IDS = frozenset({
        "tax.us.2025.f1098.mortgage-interest-limit",
        # Student Loan Interest Deduction Worksheet MAGI phaseout threshold
        # (i1040gi.pdf p.99, T0-4): a statutory constant ($170,000 MFJ),
        # never taxpayer/account data.
        "tax.us.2025.parameter.sli-magi-threshold",
        # 2025 rate schedule, 15% preferential ceiling and Tax Table ceiling
        # (Rev. Proc. 2024-40 sections 2.01 and 3.03; i1040gi.pdf Tax Table):
        # statutory constants, never taxpayer/account data.
        "tax.us.2025.parameter.ordinary-rate-schedule",
        "tax.us.2025.parameter.preferential-fifteen-ceiling",
        "tax.us.2025.parameter.tax-table-ceiling",
        # Enhanced deduction for seniors MAGI threshold (f1040s1a-2025 line 32;
        # i1040gi-2025 p.109; Pub. L. 119-21 Sec. 70103, 26 USC
        # 151(d)(5)(C)(iii)): a statutory constant ($150,000 MFJ, $75,000
        # otherwise), never taxpayer/account data.
        "tax.us.2025.parameter.senior-deduction-magi-threshold",
        # Child tax credit phase-out thresholds (Schedule 8812 line 9: $200,000
        # and $400,000; 2025 instructions). Statutory constants, never
        # taxpayer/account data; the other amounts in this parameter are
        # below six digits.
        "tax.us.2025.parameter.ctc-2025",
        # Income above which the limit on state and local taxes falls (Schedule A line 5e, 2025: $500,000).
        "tax.us.2025.parameter.schedule-a-tax-limit-income-2025",
        # Additional Medicare Tax and net investment income tax thresholds
        # (Schedule 2 lines 11 and 12, 2025 instructions; $250,000 on a joint
        # return), and the wages above which an employer withholds the first.
        "tax.us.2025.parameter.additional-medicare-threshold-2025",
        "tax.us.2025.parameter.niit-threshold-2025",
        "tax.us.2025.parameter.medicare-rates-2025",
        # Wages the 2025 Social Security tax stops at ($176,100).
        "tax.us.2025.parameter.social-security-wage-base-2025",
        # Schedule 1-A income thresholds for tips and overtime ($150,000,
        # $300,000 MFJ) and car loan interest ($100,000, $200,000 MFJ).
        "tax.us.2025.parameter.schedule1a-tips-overtime-threshold-2025",
        "tax.us.2025.parameter.schedule1a-vehicle-loan-interest-threshold-2025",
        # The income limit for the education credits (Form 8863 lines 2 and 13;
        # $180,000 on a joint return).
        "tax.us.2025.parameter.form8863-income-limit-2025",
        # The alternative minimum tax on Form 6251: the exemption ($137,000 on a
        # joint return), the income it falls above, the end of the 26% rate, and
        # the income a separate return adds to.
        "tax.us.2025.parameter.amt-exemption-2025",
        "tax.us.2025.parameter.amt-exemption-reduced-above-2025",
        "tax.us.2025.parameter.amt-26-percent-up-to-2025",
        "tax.us.2025.parameter.amt-separate-addition-2025",
        # Where the IRA deduction starts to fall with income (Publication 590-A).
        "tax.us.2025.parameter.ira-phaseout-start-2025",
        "tax.us.2025.parameter.ira-phaseout-start-spouse-covered-2025",
        # The most one person can give from an IRA untaxed (26 USC 408(d)(8)(A) and (G)).
        "tax.us.2025.parameter.qualified-charitable-distribution-2025",
    })

    def test_no_private_markers_or_account_identifiers(self) -> None:
        # Interest fixtures are a natural leak surface for real-looking
        # account numbers: forbid long digit runs alongside path markers.
        # Hex lookarounds exempt content-addressed hash ids, whose digit
        # runs sit inside longer hexadecimal strings. The one parameter
        # citizen named in _EXEMPT_PARAMETER_IDS is exempt from the
        # digit-run check only: it holds a statutory constant (the mortgage
        # acquisition-debt limit), never taxpayer/account data, and needs a
        # 6+ digit dollar amount. The path-marker check still applies to
        # every file, this one included.
        forbidden = ("/Users/", "/private/", "local-data/", "uploads/")
        digit_run = re.compile(r"(?<![0-9a-f])\d{6,}(?![0-9a-f])")
        roots = [TAX_CONTENT_DIR, EXAMPLES, SCENARIOS]
        for root in roots:
            for path in Path(root).rglob("*"):
                if not path.is_file():
                    continue
                text = path.read_text("utf-8")
                with self.subTest(path=str(path)):
                    self.assertFalse(any(marker in text for marker in forbidden))
                    is_exempt_parameter = False
                    if path.suffix == ".json":
                        try:
                            parsed = json.loads(text)
                        except json.JSONDecodeError:
                            parsed = None
                        if isinstance(parsed, dict) and parsed.get("schema") == "parameter-declaration.v1":
                            is_exempt_parameter = parsed.get("id") in self._EXEMPT_PARAMETER_IDS
                    if not is_exempt_parameter:
                        self.assertIsNone(digit_run.search(text.replace("2025", "")))


if __name__ == "__main__":
    unittest.main()
