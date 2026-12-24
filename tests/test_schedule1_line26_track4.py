"""Track 4: Schedule 1 line-26 composition and attachment tie-out on core v1.

Exercises ``tax.us.2025.rule.schedule1-line26`` (v2, publishing
``tax.us.2025.schedule1.line26-total-adjustments``),
``tax.us.2025.rule.sli-worksheet`` (v7),
``tax.us.2025.rule.sli-worksheet-line1-subtotal`` (v2),
``tax.us.2025.rule.f1099g-1-subtotal`` (v3), and
``tax.us.2025.rule.attachment.schedule-1`` (v6) directly through the
saturation runner's ``RunContext``/``run`` entry point.

Covers:
- Schedule 1 line 26 composition and dependency-absent block propagation when
  line 21 blocks (MFS ineligible or universal component violation).
- Unsupported-adjustment guard (a "no" on any of the twelve Schedule 1 Part II
  absences makes line 26 guard_inapplicable rather than silently publishing 0).
- Raw, uncapped Form 1098-E box-1 interest subtotal tie-out against the
  Schedule 1 attachment (at the $2,500 cap and over-cap at $3,000).
"""

from __future__ import annotations

import unittest
from typing import Any, cast

from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.runner import InputFinding, RunContext, SourceFact, run
from packages.derivation.source_authority import ClosureFindingRecord
from tests.core_v1 import load_content

# -- Form 1098-E (SLI) fixtures on core v1 --------------------------------
SLI_RULE_FILE = "rule.sli-worksheet.v7.json"
SLI_SUBTOTAL_RULE_FILE = "rule.sli-worksheet-line1-subtotal.v2.json"
F1098E_FAMILY_FILE = "family.f1098e-1.json"
F1098E_FAMILY = "tax.us.2025.f1098e.1"
F1098E_BOX1 = "tax.us.2025.f1098e.box1-student-loan-interest"
F1098E_CLOSURE_TYPE = "tax.us.2025.f1098e.1.source-closure"
LINE21 = "tax.us.2025.schedule1.line21-sli-deduction"
LINE1_SUBTOTAL = "tax.us.2025.sli-worksheet.line1-total-interest-paid-subtotal"

EFFECTIVE_RULE_FILES = (
    "rule.income-exclusions.no-form-2555-effective.v1.json",
    "rule.income-exclusions.no-form-4563-effective.v1.json",
    "rule.income-exclusions.no-excluded-puerto-rico-income-effective.v1.json",
    "rule.sli-scope.not-claimed-as-dependent-effective.v1.json",
    "rule.standard-deduction.can-be-claimed-as-dependent-current-yes.v1.json",
    "rule.sli-scope.legally-obligated-for-interest-effective.v1.json",
)

QUALIFICATION_RULE_FILES = ("rule.sli-statement-qualification.json",)

UNIVERSAL_FILER = [
    "tax.us.2025.income-exclusions.no-form-2555",
    "tax.us.2025.income-exclusions.no-form-4563",
    "tax.us.2025.income-exclusions.no-excluded-puerto-rico-income",
]
UNIVERSAL_STATEMENT = [
    "tax.us.2025.f1098e.no-related-person-interest",
    "tax.us.2025.f1098e.no-qualified-employer-plan-interest",
    "tax.us.2025.f1098e.no-employer-educational-assistance-interest",
    "tax.us.2025.f1098e.no-qtp-earnings-used",
]
COMBINED_STANDING = "tax.us.2025.sli.worksheet-standing"
SCHED1_ABSENCE_TOKENS = [
    "11-educator", "12-business-expenses", "13-hsa", "14-moving",
    "15-deductible-se", "16-se-retirement", "17-se-health", "18-penalty",
    "19-alimony-paid", "20-ira-deduction", "23-archer-msa", "25-other-adjustments",
]
SCHED1_ABSENCES = [
    f"tax.us.2025.schedule1-adjustments-scope.no-line{tok}-effective" for tok in SCHED1_ABSENCE_TOKENS
]
LEGAL_ZERO = [
    "tax.us.2025.sli-scope.not-claimed-as-dependent",
    "tax.us.2025.sli-scope.legally-obligated-for-interest",
]
ALL_FILER_INPUTS = UNIVERSAL_FILER + SCHED1_ABSENCES + LEGAL_ZERO

# -- Form 1099-G (unemployment) and sibling Schedule 1 families -----------
UG_SUBTOTAL_RULE_FILE = "rule.f1099g-1-subtotal.v3.json"
F1099G_FAMILY_FILE = "family.f1099g-1.json"
F1099G_FAMILY = "tax.us.2025.f1099g.1"
F1099G_BOX1 = "tax.us.2025.f1099g.box1-unemployment"
F1099G_CLOSURE_TYPE = "tax.us.2025.f1099g.1.source-closure"
UG_SUBTOTAL = "tax.us.2025.unemployment.box1-subtotal"

W2G_FAMILY_FILE = "family.w2g-b1.json"
W2G_FAMILY = "tax.us.2025.w2g.b1"
W2G_BOX1 = "tax.us.2025.w2g.box1-winnings"
W2G_CLOSURE_TYPE = "tax.us.2025.w2g.b1.source-closure"
W2G_SUBTOTAL = "tax.us.2025.gambling.b1-winnings-subtotal"

F1099K_FAMILY_FILE = "family.f1099k.v2.json"
F1099K_FAMILY = "tax.us.2025.f1099k"
F1099K_BOX1A = "tax.us.2025.f1099k.box1a-gross-amount"
F1099K_CLOSURE_TYPE = "tax.us.2025.f1099k.source-closure"
F1099K_SUBTOTAL = "tax.us.2025.f1099k.box1a-subtotal"
SCH1_TOP_ENTRY = "tax.us.2025.schedule1.top-entry"

SCOPE_IDS = [
    "tax.us.2025.schedule1-part1-scope.no-sch1-line1-taxable-refunds-effective",
    "tax.us.2025.schedule1-part1-scope.no-sch1-line2a-alimony-effective",
    "tax.us.2025.schedule1-part1-scope.no-sch1-line3-business-effective",
    "tax.us.2025.schedule1-part1-scope.no-sch1-line4-other-gains-effective",
    "tax.us.2025.schedule1-part1-scope.no-sch1-line5-rental-effective",
    "tax.us.2025.schedule1-part1-scope.no-sch1-line6-farm-effective",
    "tax.us.2025.w2g-scope.no-sch1-other-income-except-w2g-resolved",
    "tax.us.2025.schedule1-part1-scope.no-unemployment-repayment-effective",
    "tax.us.2025.schedule1-part1-scope.no-f1099g-box2-state-refund-effective",
    "tax.us.2025.schedule1-part1-scope.no-f1099g-other-payment-classes-effective",
]

# -- Line 26 / attachment citizens on core v1 -----------------------------
LINE26_RULE_FILE = "rule.schedule1-line26.v2.json"
LINE26 = "tax.us.2025.schedule1.line26-total-adjustments"
ATTACHMENT_V6_FILE = "rule.attachment.schedule-1.v6.json"
ATTACHMENT_ID = "tax.us.2025.rule.attachment.schedule-1"

ADOPTION_PIN = {"role": "adoption", "id": "demo.package.schedule1-line26.2025", "version": "v1"}
GOV_PINS = [{"role": "governance", "id": "governance.constitution", "version": "v1"}]


def _family_closure(
    family_file: str,
    mapping_id: str,
    member_fact_type: str,
    closure_type: str,
    horizon: str,
    *,
    closed: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[ClosureFindingRecord], dict[str, str]]:
    family = load_content(family_file)
    mapping = {
        "schema": "source-closure-mapping.v1",
        "id": mapping_id,
        "version": "v1",
        "family": {"id": family["id"], "version": family["version"]},
        "member_fact_type": member_fact_type,
        "closure_fact_type": closure_type,
        "closure_horizon_key": "family-horizon",
        "admits_symbol": family["authorizes_subtotal"],
        "admission": {"condition": "current-literal-true"},
    }
    findings = [ClosureFindingRecord(f"f.sch1.closure.{horizon}", closure_type, horizon, True)] if closed else []
    return [family], [mapping], findings, {str(family["id"]): horizon}


def _merge_closures(
    *parts: tuple[list[dict[str, Any]], list[dict[str, Any]], list[ClosureFindingRecord], dict[str, str]],
) -> dict[str, Any]:
    families: list[dict[str, Any]] = []
    mappings: list[dict[str, Any]] = []
    findings: list[ClosureFindingRecord] = []
    horizons: dict[str, str] = {}
    for fams, maps, finds, hors in parts:
        families.extend(fams)
        mappings.extend(maps)
        findings.extend(finds)
        horizons.update(hors)
    return {
        "family_declarations": families,
        "closure_mappings": mappings,
        "closure_findings": findings,
        "current_horizons": horizons,
    }


def _yes_inputs(
    components: list[str], *, offset: int = 0, answers: dict[str, str] | None = None
) -> list[InputFinding]:
    answers = answers or {}
    return [
        InputFinding(component, answers.get(component, "yes"), f"f.sch1.component.{offset + i}", "input")
        for i, component in enumerate(components)
    ]


EFFECTIVE_EXPLICIT = frozenset({
    "tax.us.2025.schedule1-adjustments-scope.no-line15-deductible-se",
    "tax.us.2025.income-exclusions.no-form-2555",
    "tax.us.2025.income-exclusions.no-form-4563",
    "tax.us.2025.income-exclusions.no-excluded-puerto-rico-income",
    "tax.us.2025.sli-scope.not-claimed-as-dependent",
    "tax.us.2025.sli-scope.legally-obligated-for-interest",
})


def _effective_presence_sources(inputs: list[InputFinding]) -> list[SourceFact]:
    """Mirror explicit scope answers into ``sources`` so v1's ``-effective`` rules activate."""
    return [
        SourceFact(
            name=finding.symbol,
            value=finding.value,
            finding_id=finding.finding_id,
            fact_id=f"{finding.symbol}|subject=demo.primary,tax-year=2025",
        )
        for finding in inputs
        if finding.symbol in EFFECTIVE_EXPLICIT
    ]


def _combined_standing_fixture_rule(standing: str = "none") -> dict[str, Any]:
    """Minimal per-subject fixture rule supplying combined standing per Form 1098-E box 1."""
    return {
        "schema": "rule-artifact.v1",
        "id": "demo.rule.sli-statement-combined-standing",
        "version": "v1",
        "scope": {"tax_year": 2025, "jurisdiction": "US-federal", "family": "individual-income-tax"},
        "role": "computation",
        "subject": {"id": F1098E_BOX1, "version": "v1"},
        "requires": [],
        "pins": [],
        "when": True,
        "value": {
            "op": "category_literal",
            "fact_type": {"id": COMBINED_STANDING, "version": "v1"},
            "value": standing,
        },
        "publishes": COMBINED_STANDING,
        "blocked": {"code": "DEPENDENCY_INVALID", "missing": []},
        "citations": [],
    }


def _sli_statement_witnesses(
    *,
    index: int = 0,
    overrides: dict[str, str] | None = None,
) -> list[SourceFact]:
    """Per-statement Form 1098-E answers joined by the statement qualification rule."""
    answers = overrides or {}
    keys = (("lender", f"demo.sch1.lender.{index}"), ("statement", f"demo.sch1.stmt.{index}"), ("tax-year", "2025"))
    key = f"lender=demo.sch1.lender.{index},statement=demo.sch1.stmt.{index},tax-year=2025"
    return [
        SourceFact(
            name=fact_type,
            value=answers.get(fact_type, "yes"),
            finding_id=f"f.sch1.witness.{index}.{i}",
            fact_id=f"{fact_type}|{key}",
            keys=keys,
        )
        for i, fact_type in enumerate(UNIVERSAL_STATEMENT)
    ]


class Fixture(unittest.TestCase):
    schemas: DerivationSchemas
    canon: dict[str, dict[str, Any]]
    sli_rule: dict[str, Any]
    sli_subtotal_rule: dict[str, Any]
    ug_subtotal_rule: dict[str, Any]
    line26_rule: dict[str, Any]
    attachment_rule: dict[str, Any]
    effective_rules: list[dict[str, Any]]
    qualification_rules: list[dict[str, Any]]
    combined_standing_rule: dict[str, Any]
    f1098e_fact_types: list[Any]
    parameters: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        # Loaded and validated once per class: the first validation of these
        # rules is cold, and pytest times setUpClass as setup, not as a test.
        cls.schemas = DerivationSchemas()
        cls.canon = load_canon(cls.schemas)
        cls.sli_rule = load_content(SLI_RULE_FILE)
        cls.sli_subtotal_rule = load_content(SLI_SUBTOTAL_RULE_FILE)
        cls.ug_subtotal_rule = load_content(UG_SUBTOTAL_RULE_FILE)
        cls.line26_rule = load_content(LINE26_RULE_FILE)
        cls.attachment_rule = load_content(ATTACHMENT_V6_FILE)
        cls.effective_rules = [load_content(name) for name in EFFECTIVE_RULE_FILES]
        cls.qualification_rules = [load_content(name) for name in QUALIFICATION_RULE_FILES]
        cls.combined_standing_rule = _combined_standing_fixture_rule("none")
        cls.f1098e_fact_types = [fact for bundle in ("f1098e", "sli-worksheet-inputs", "sli-scope", "income-exclusions")
                                  for fact in load_content(f"{bundle}.bundle.json")["fact_types"]]
        for rule in (
            cls.sli_rule,
            cls.sli_subtotal_rule,
            cls.ug_subtotal_rule,
            cls.line26_rule,
            cls.attachment_rule,
            *cls.effective_rules,
            *cls.qualification_rules,
            cls.combined_standing_rule,
        ):
            cls.schemas.validate_declared(rule)
        cls.parameters = {
            p["id"]: p
            for p in [
                load_content("parameter.sli-interest-cap.json"),
                load_content("parameter.sli-magi-threshold.json"),
                load_content("parameter.sli-magi-phase-range.json"),
                load_content("parameter.default-zero.json"),
            ]
        }

    def base_inputs(
        self, *, filing_status: str = "single", total_income: str = "50000"
    ) -> list[InputFinding]:
        return [
            InputFinding("rounding.convention", "half_up", "f.sch1.rounding", "input"),
            InputFinding("filing_status", filing_status, "f.sch1.filing", "choice"),
            InputFinding("tax.us.2025.income.total-income", total_income, "f.sch1.income", "input"),
            # No credit answer withholds the default of a shared excluded-income fact.
            *(InputFinding(f"tax.us.2025.ctc.{name}-current-no", "0", f"f.sch1.{name}", "input")
              for name in ("sch8812.no-form-2555-line45-or-line50-amount", "no-puerto-rico-or-4563-exclusion")),
        ]

    def input_bindings(self) -> list[dict[str, Any]]:
        bindings = [
            {
                "symbol": "filing_status",
                "fact_type": {"id": "tax.us.2025.filing-status", "version": "v1"},
                "mode": "required",
            }
        ]
        for symbol in (*SCHED1_ABSENCES, *SCOPE_IDS):
            if symbol.endswith("-effective"):
                bindings.append({
                    "symbol": symbol,
                    "fact_type": {"id": symbol[: -len("-effective")], "version": "v1"},
                    "mode": "required",
                })
        return bindings

    def sli_box1_source(self, amount: str, *, index: int = 0) -> SourceFact:
        keys = (("lender", f"demo.sch1.lender.{index}"), ("statement", f"demo.sch1.stmt.{index}"), ("tax-year", "2025"))
        fact_id = f"{F1098E_BOX1}|lender=demo.sch1.lender.{index},statement=demo.sch1.stmt.{index},tax-year=2025"
        return SourceFact(name=F1098E_BOX1, value=amount, finding_id=f"f.sch1.box1.{index}", fact_id=fact_id, keys=keys)

    def ug_box1_source(self, amount: str, *, index: int = 0) -> SourceFact:
        fact_id = f"{F1099G_BOX1}|payer=demo.sch1.payer.{index},statement=demo.sch1.ug-stmt.{index},tax-year=2025"
        return SourceFact(name=F1099G_BOX1, value=amount, finding_id=f"f.sch1.ug.box1.{index}", fact_id=fact_id)

    def published(self, result: Any, symbol: str) -> str | None:
        for pub in result.publications:
            if pub.finding["symbol"] == symbol:
                return cast(str, pub.finding["value"])
        return None

    def blocked_entry(self, result: Any, artifact_id: str) -> dict[str, Any] | None:
        for entry in result.blocked:
            if entry["artifact_id"] == artifact_id:
                return cast(dict[str, Any], entry)
        return None

    def disposition_entry(self, result: Any, artifact_id: str) -> dict[str, Any] | None:
        for entry in result.dispositions:
            if entry["artifact_id"] == artifact_id:
                return cast(dict[str, Any], entry)
        return None


class Line26CompositionCases(Fixture):
    """Line 26 sums correctly, propagates line 21 blocks, and guards unsupported adjustments."""

    def _context(
        self,
        *,
        sources: list[SourceFact],
        inputs: list[InputFinding],
        closures: dict[str, Any],
    ) -> RunContext:
        return RunContext(
            run_id="demo.run.sch1.line26",
            rules=[
                self.sli_rule,
                self.sli_subtotal_rule,
                self.line26_rule,
                *self.effective_rules,
                *self.qualification_rules,
                self.combined_standing_rule,
            ],
            parameters=self.parameters,
            canon=self.canon,
            inputs=inputs,
            sources=sources + _effective_presence_sources(inputs),
            adoption_pin=ADOPTION_PIN,
            governance_pins=GOV_PINS,
            input_bindings=self.input_bindings(),
            fact_types=self.f1098e_fact_types,
            **closures,
        )

    def test_line26_sums_to_line21_when_all_twelve_absences_yes(self) -> None:
        ctx = self._context(
            sources=[self.sli_box1_source("1000")] + _sli_statement_witnesses(),
            inputs=self.base_inputs(total_income="50000") + _yes_inputs(ALL_FILER_INPUTS),
            closures=_merge_closures(
                _family_closure(F1098E_FAMILY_FILE, "tax.us.2025.mapping.f1098e.1", F1098E_BOX1, F1098E_CLOSURE_TYPE, "h1098e", closed=True),
            ),
        )
        result = run(ctx, self.schemas)
        self.assertIsNone(self.blocked_entry(result, self.sli_rule["id"]))
        self.assertEqual(self.published(result, LINE21), "1000")
        self.assertIsNone(self.blocked_entry(result, self.line26_rule["id"]))
        self.assertEqual(self.published(result, LINE26), "1000")

    def test_line26_sums_to_line21_in_phaseout_band(self) -> None:
        # box1=2000, income=90000, single -> phaseout fraction (90000-85000)/15000 = 0.333 -> 2000 - 666 = 1334.
        ctx = self._context(
            sources=[self.sli_box1_source("2000")] + _sli_statement_witnesses(),
            inputs=self.base_inputs(total_income="90000") + _yes_inputs(ALL_FILER_INPUTS),
            closures=_merge_closures(
                _family_closure(F1098E_FAMILY_FILE, "tax.us.2025.mapping.f1098e.1", F1098E_BOX1, F1098E_CLOSURE_TYPE, "h1098e", closed=True),
            ),
        )
        result = run(ctx, self.schemas)
        self.assertEqual(self.published(result, LINE21), "1334")
        self.assertEqual(self.published(result, LINE26), "1334")

    def test_line26_zero_when_no_f1098e_activity(self) -> None:
        ctx = self._context(
            sources=[],
            inputs=self.base_inputs(total_income="50000") + _yes_inputs(SCHED1_ABSENCES),
            closures=_merge_closures(
                _family_closure(F1098E_FAMILY_FILE, "tax.us.2025.mapping.f1098e.1", F1098E_BOX1, F1098E_CLOSURE_TYPE, "h1098e", closed=True),
            ),
        )
        result = run(ctx, self.schemas)
        self.assertEqual(self.published(result, LINE21), "0")
        self.assertEqual(self.published(result, LINE26), "0")

    def test_line26_blocks_when_line21_blocks_mfs(self) -> None:
        ctx = self._context(
            sources=[self.sli_box1_source("1000")] + _sli_statement_witnesses(),
            inputs=self.base_inputs(filing_status="married_filing_separately", total_income="50000")
            + _yes_inputs(ALL_FILER_INPUTS),
            closures=_merge_closures(
                _family_closure(F1098E_FAMILY_FILE, "tax.us.2025.mapping.f1098e.1", F1098E_BOX1, F1098E_CLOSURE_TYPE, "h1098e", closed=True),
            ),
        )
        result = run(ctx, self.schemas)
        blocked21 = self.blocked_entry(result, self.sli_rule["id"])
        assert blocked21 is not None
        self.assertEqual(blocked21["code"], "SLI_MFS_INELIGIBLE")
        self.assertIsNone(self.published(result, LINE21))
        blocked26 = self.blocked_entry(result, self.line26_rule["id"])
        assert blocked26 is not None
        self.assertEqual(blocked26["code"], "DEPENDENCY_ABSENT")
        self.assertIn(LINE21, blocked26["missing"])
        self.assertIsNone(self.published(result, LINE26))

    def test_line26_blocks_when_line21_blocks_universal_component(self) -> None:
        overrides = {"tax.us.2025.f1098e.no-related-person-interest": "no"}
        ctx = self._context(
            sources=[self.sli_box1_source("1000")] + _sli_statement_witnesses(overrides=overrides),
            inputs=self.base_inputs(total_income="50000") + _yes_inputs(ALL_FILER_INPUTS),
            closures=_merge_closures(
                _family_closure(F1098E_FAMILY_FILE, "tax.us.2025.mapping.f1098e.1", F1098E_BOX1, F1098E_CLOSURE_TYPE, "h1098e", closed=True),
            ),
        )
        result = run(ctx, self.schemas)
        blocked21 = self.blocked_entry(result, self.sli_rule["id"])
        assert blocked21 is not None
        self.assertEqual(blocked21["code"], "SLI_UNIVERSAL_COMPONENT_VIOLATION")
        blocked26 = self.blocked_entry(result, self.line26_rule["id"])
        assert blocked26 is not None
        self.assertEqual(blocked26["code"], "DEPENDENCY_ABSENT")
        self.assertIn(LINE21, blocked26["missing"])
        self.assertIsNone(self.published(result, LINE26))

    def test_line26_inapplicable_when_a_schedule1_absence_is_no(self) -> None:
        # Unsupported-adjustment guard: a "no" on any of the twelve Part II
        # absences makes line 26 guard_inapplicable, never silently publishing 0.
        answers = {"tax.us.2025.schedule1-adjustments-scope.no-line13-hsa-effective": "no"}
        ctx = self._context(
            sources=[],
            inputs=self.base_inputs(total_income="50000") + _yes_inputs(SCHED1_ABSENCES, answers=answers),
            closures=_merge_closures(
                _family_closure(F1098E_FAMILY_FILE, "tax.us.2025.mapping.f1098e.1", F1098E_BOX1, F1098E_CLOSURE_TYPE, "h1098e", closed=True),
            ),
        )
        result = run(ctx, self.schemas)
        self.assertEqual(self.published(result, LINE21), "0")
        self.assertIsNone(self.published(result, LINE26))
        self.assertIsNone(self.blocked_entry(result, self.line26_rule["id"]))
        disp = self.disposition_entry(result, self.line26_rule["id"])
        assert disp is not None
        self.assertEqual(disp.get("guard_result"), False)


class AttachmentTriggerCases(Fixture):
    """Schedule 1 attachment v6 triggers and raw interest subtotal tie-out."""

    def _context(
        self,
        *,
        sli_sources: list[SourceFact],
        ug_sources: list[SourceFact],
        sli_answers: list[InputFinding],
        scope_answers: list[InputFinding],
        total_income: str,
        f1098e_closed: bool,
        f1099g_closed: bool,
    ) -> RunContext:
        closures = _merge_closures(
            _family_closure(F1098E_FAMILY_FILE, "tax.us.2025.mapping.f1098e.1", F1098E_BOX1, F1098E_CLOSURE_TYPE, "h1098e", closed=f1098e_closed),
            _family_closure(F1099G_FAMILY_FILE, "tax.us.2025.mapping.f1099g.1", F1099G_BOX1, F1099G_CLOSURE_TYPE, "h1099g", closed=f1099g_closed),
            _family_closure(W2G_FAMILY_FILE, "tax.us.2025.mapping.w2g.b1", W2G_BOX1, W2G_CLOSURE_TYPE, "hw2g", closed=True),
            _family_closure(F1099K_FAMILY_FILE, "tax.us.2025.mapping.f1099k", F1099K_BOX1A, F1099K_CLOSURE_TYPE, "h1099k", closed=True),
        )
        sibling_zeros = [
            InputFinding(W2G_SUBTOTAL, "0", "f.sch1.w2g.zero", "input"),
            InputFinding(SCH1_TOP_ENTRY, "0", "f.sch1.top.zero", "input"),
            InputFinding(F1099K_SUBTOTAL, "0", "f.sch1.1099k.zero", "input"),
        ]
        all_inputs = self.base_inputs(total_income=total_income) + sli_answers + scope_answers + sibling_zeros
        return RunContext(
            run_id="demo.run.sch1.attachment",
            rules=[
                self.sli_rule,
                self.sli_subtotal_rule,
                self.ug_subtotal_rule,
                self.attachment_rule,
                *self.effective_rules,
                *self.qualification_rules,
                self.combined_standing_rule,
            ],
            parameters=self.parameters,
            canon=self.canon,
            inputs=all_inputs,
            sources=sli_sources + ug_sources + _effective_presence_sources(all_inputs),
            adoption_pin=ADOPTION_PIN,
            governance_pins=GOV_PINS,
            input_bindings=self.input_bindings(),
            fact_types=self.f1098e_fact_types,
            **closures,
        )

    def test_a_part1_unemployment_only_still_triggers(self) -> None:
        ctx = self._context(
            sli_sources=[],
            ug_sources=[self.ug_box1_source("500")],
            sli_answers=[],
            scope_answers=_yes_inputs(SCOPE_IDS, offset=100),
            total_income="50000",
            f1098e_closed=True,
            f1099g_closed=True,
        )
        result = run(ctx, self.schemas)
        self.assertEqual(self.published(result, UG_SUBTOTAL), "500")
        self.assertEqual(self.published(result, LINE21), "0")
        disp = self.disposition_entry(result, ATTACHMENT_ID)
        assert disp is not None
        self.assertEqual(disp["disposition"], "published")

    def test_b_part2_sli_only_now_triggers(self) -> None:
        ctx = self._context(
            sli_sources=[self.sli_box1_source("1000")] + _sli_statement_witnesses(),
            ug_sources=[],
            sli_answers=_yes_inputs(ALL_FILER_INPUTS),
            scope_answers=_yes_inputs(SCOPE_IDS, offset=100),
            total_income="50000",
            f1098e_closed=True,
            f1099g_closed=True,
        )
        result = run(ctx, self.schemas)
        self.assertEqual(self.published(result, UG_SUBTOTAL), "0")
        self.assertEqual(self.published(result, LINE21), "1000")
        disp = self.disposition_entry(result, ATTACHMENT_ID)
        assert disp is not None
        self.assertEqual(disp["disposition"], "published")

    def test_c_neither_triggers_nothing(self) -> None:
        ctx = self._context(
            sli_sources=[],
            ug_sources=[],
            sli_answers=[],
            scope_answers=[],
            total_income="50000",
            f1098e_closed=True,
            f1099g_closed=True,
        )
        result = run(ctx, self.schemas)
        self.assertEqual(self.published(result, UG_SUBTOTAL), "0")
        self.assertEqual(self.published(result, LINE21), "0")
        disp = self.disposition_entry(result, ATTACHMENT_ID)
        assert disp is not None
        self.assertEqual(disp["disposition"], "inapplicable")
        self.assertEqual(disp.get("guard_result"), False)

    def test_itemization_ties_out_at_the_cap_boundary(self) -> None:
        ctx = self._context(
            sli_sources=[self.sli_box1_source("2500")] + _sli_statement_witnesses(),
            ug_sources=[],
            sli_answers=_yes_inputs(ALL_FILER_INPUTS),
            scope_answers=_yes_inputs(SCOPE_IDS, offset=100),
            total_income="50000",
            f1098e_closed=True,
            f1099g_closed=True,
        )
        result = run(ctx, self.schemas)
        self.assertEqual(self.published(result, LINE1_SUBTOTAL), "2500")
        disp = self.disposition_entry(result, ATTACHMENT_ID)
        assert disp is not None
        self.assertEqual(disp["disposition"], "published")

    def test_over_cap_filer_itemization_no_longer_false_blocks(self) -> None:
        # Raw uncapped interest subtotal ($3,000) ties out to raw Form 1098-E box-1
        # rows while line 21 remains capped at $2,500; Schedule 1 attachment publishes.
        ctx = self._context(
            sli_sources=[self.sli_box1_source("3000")] + _sli_statement_witnesses(),
            ug_sources=[],
            sli_answers=_yes_inputs(ALL_FILER_INPUTS),
            scope_answers=_yes_inputs(SCOPE_IDS, offset=100),
            total_income="50000",
            f1098e_closed=True,
            f1099g_closed=True,
        )
        result = run(ctx, self.schemas)
        self.assertEqual(self.published(result, LINE1_SUBTOTAL), "3000")
        self.assertEqual(self.published(result, LINE21), "2500")
        self.assertIsNone(self.blocked_entry(result, ATTACHMENT_ID))
        disp = self.disposition_entry(result, ATTACHMENT_ID)
        assert disp is not None
        self.assertEqual(disp["disposition"], "published")


if __name__ == "__main__":
    unittest.main()
