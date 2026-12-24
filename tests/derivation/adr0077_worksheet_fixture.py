"""ADR 0077 selection closure on the current SLI worksheet.

``rule.sli-worksheet`` is a ``rule-artifact.v1`` selection: path ``combined``
is active when a Form 1098-E box 1 exists, path ``inert`` names a fact type
nothing writes, and the default publishes 0 for a closed family with no box 1.
Both paths active refuse. The worksheet bytes are the current citizen
(``tests.core_v1.load_content``); this module does not graft a top-level
``value`` tree the rule no longer has.

Synthetic publishers cover the selection's declared subject reads so the
package admits the rule. The financing-count and inclusion-support rules stay
so the shared-key-count edge still has a corpus. Every case goes through
``validate_package``, ``_resolved_run_material`` and ``marshal_run_context``.
No ``RunContext`` is built by hand.
"""

from __future__ import annotations

import copy
import functools
import json
from pathlib import Path
from typing import Any

from packages.derivation.live import _resolved_run_material
from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.marshal import marshal_run_context
from packages.derivation.package_validation import (
    PackageValidation,
    package_instance_checksum,
    validate_package,
)
from packages.derivation.reference_runner import run_reference
from packages.derivation.runner import RunContext, RunResult, run
from packages.kernel.currency import CurrencyView
from packages.kernel.facts import KernelState
from tests.support import applicability_without_history

ROOT = Path(__file__).resolve().parents[2]
CONTENT = ROOT / "packages" / "content" / "tax" / "2025"

SCOPE = {"tax_year": 2025, "jurisdiction": "US-federal", "family": "individual-income-tax"}
ADOPTION_PIN = {"role": "adoption", "id": "demo.package.adr0077-worksheet", "version": "v1"}
GOVERNANCE_PINS = [{"role": "governance", "id": "demo.governance.adr0077-worksheet", "version": "v1"}]

FAMILY = "tax.us.2025.f1098e.1"
BOX1 = "tax.us.2025.f1098e.box1-student-loan-interest"
CLOSURE_TYPE = "tax.us.2025.f1098e.1.source-closure"
LINE1_SUBTOTAL = "tax.us.2025.sli-worksheet.line1-total-interest-paid-subtotal"
LINE21 = "tax.us.2025.schedule1.line21-sli-deduction"
FILING_STATUS = "tax.us.2025.filing-status"
TOTAL_INCOME = "tax.us.2025.income.total-income"
ROUNDING = "rounding.convention"

INCL = "tax.us.2025.sli.statement-inclusion-relationship"
FIN = "tax.us.2025.sli.financing-relationship"
LOAN = "demo.tax.adr0077.loan-paid-only-school-costs"
ENROLL = "demo.tax.adr0077.enrolled-half-time-for-this-loan"

ANSWER_TAILS = (
    "no-related-person-interest",
    "no-qualified-employer-plan-interest",
    "no-non-qualified-loan-component",
    "no-employer-educational-assistance-interest",
    "no-qtp-earnings-used",
)
ANSWERS = tuple(f"tax.us.2025.f1098e.{tail}" for tail in ANSWER_TAILS)
STATUS = {answer: f"demo.tax.adr0077.status.{tail}" for answer, tail in zip(ANSWERS, ANSWER_TAILS)}
STATUS_RULE = {answer: f"demo.rule.adr0077.status.{tail}" for answer, tail in zip(ANSWERS, ANSWER_TAILS)}

SCOPE_FACTS = (
    "tax.us.2025.income-exclusions.no-form-2555",
    "tax.us.2025.income-exclusions.no-form-4563",
    "tax.us.2025.income-exclusions.no-excluded-puerto-rico-income",
    *(
        f"tax.us.2025.schedule1-adjustments-scope.no-line{n}"
        for n in (
            "11-educator", "12-business-expenses", "13-hsa", "14-moving",
            "15-deductible-se", "16-se-retirement", "17-se-health", "18-penalty",
            "19-alimony-paid", "20-ira-deduction", "23-archer-msa", "25-other-adjustments",
        )
    ),
    "tax.us.2025.sli-scope.not-claimed-as-dependent",
    "tax.us.2025.sli-scope.legally-obligated-for-interest",
)

COUNT = "demo.tax.adr0077.financing-count"
SUPPORT = "demo.tax.adr0077.inclusion-support"
CONCLUSION = "demo.tax.adr0077.statement-conclusion"
COUNT_RULE = "demo.rule.adr0077.financing-count"
SUPPORT_RULE = "demo.rule.adr0077.inclusion-support"
STATEMENT_RULE = "demo.rule.adr0077.statement-conclusion"
WORKSHEET = "demo.rule.adr0077.worksheet"
COVERAGE_PARAM = "demo.param.adr0077.coverage-empty"

INERT_FACT = "tax.us.2025.sli.inert-path-unwritten"
COMBINED_STANDING = "tax.us.2025.sli.worksheet-standing"
APPLICABILITY_FACT = "tax.us.2025.sli.statement-inclusion-applicability-unestablished"
APPLICABILITY_SYMBOL = "tax.us.2025.sli.applicability-marker-refusal"
QUALIFICATION_SYMBOLS = ("tax.us.2025.sli.statement-qualification",)
# One publisher per declared read. Combined standing is read by the path and the default.
WORKSHEET_READS = (
    (COMBINED_STANDING, BOX1),
    *((symbol, BOX1) for symbol in QUALIFICATION_SYMBOLS),
    (APPLICABILITY_SYMBOL, APPLICABILITY_FACT),
)
REFUSAL_TOKEN = "sli-worksheet-inert-path-conflict"

PLAIN = "plain-case-supported"
NOT = "not-supported"
BOTH_TOKEN = "old-and-new-sli-inputs-both-present"

BOX_KEYS = ("lender", "statement", "tax-year")
INCL_KEYS = ("lender", "statement", "tax-year", "borrowing")
FIN_KEYS = ("borrowing", "period", "institution", "programme")
LOAN_KEYS = ("borrowing",)
YEAR_KEYS = ("tax-year",)

FILING_STATUSES = [
    "single", "married_filing_jointly", "married_filing_separately",
    "head_of_household", "qualifying_surviving_spouse",
]

BASIS = {
    "said": [
        "The loan-cost answer is yes for the named borrowing.",
        "The enrollment answer is yes for the named borrowing.",
        "The person affirmed that the borrowing financed the schooling.",
        "The person affirmed that the statement includes interest on the borrowing.",
    ],
    "derived": ["The inclusion count is 1.", "The financing count is 1."],
    "assumed": ["Box 1 holds no loan the person did not record."],
    "left_with_person": ["The institution is an eligible educational institution."],
}


# ---------------------------------------------------------------------------
# Citizens
# ---------------------------------------------------------------------------


def _load(name: str) -> dict[str, Any]:
    # Versioned citizens kept their newest file; an unversioned name resolves to it.
    from tests.core_v1 import content_path
    loaded: dict[str, Any] = json.loads(content_path(name).read_text("utf-8"))
    return loaded


def fact_type(fact_id: str, key_names: tuple[str, ...], values: list[str] | None = None,
              *, value_schema: dict[str, Any] | None = None) -> dict[str, Any]:
    schema: dict[str, Any]
    if value_schema is not None:
        schema = value_schema
    elif values is None:
        schema = {"type": "string", "minLength": 1}
    else:
        schema = {"type": "string", "enum": values}
    return {
        "schema": "fact-type.v1",
        "id": fact_id,
        "version": "v1",
        "title": fact_id,
        "nature": "determinable",
        "identity_keys": [{"name": name, "kind": "literal", "values": ["placeholder"]} for name in key_names],
        "value_schema": schema,
        "supersession": {"policy": "free"},
    }


def rule(rule_id: str, *, publishes: str, value: Any, subject: str | None = None,
         joined: str | None = None, direction: str | None = None,
         requires: list[str] | None = None, when: Any = True) -> dict[str, Any]:
    citizen: dict[str, Any] = {
        "schema": "rule-artifact.v1",
        "id": rule_id,
        "version": "v1",
        "scope": dict(SCOPE),
        "role": "computation",
        "requires": list(requires or []),
        "pins": [],
        "when": when,
        "value": value,
        "publishes": publishes,
        "blocked": {"code": "DEPENDENCY_INVALID", "missing": []},
    }
    if subject is not None:
        citizen["subject"] = {"id": subject, "version": "v1"}
    if joined is not None:
        citizen["joined"] = {"id": joined, "version": "v1"}
    if direction is not None:
        citizen["direction"] = direction
    return citizen


def _eq(left: Any, right: Any) -> dict[str, Any]:
    return {"op": "compare", "cmp": "eq", "left": left, "right": right}


def _answer_yes(name: str) -> dict[str, Any]:
    return {
        "op": "categorical_compare",
        "cmp": "eq",
        "left": {"op": "ref", "name": name},
        "right": {"op": "category_literal", "fact_type": {"id": name, "version": "v1"}, "value": "yes"},
    }


def read_publisher_id(symbol: str) -> str:
    return "demo.rule.adr0077.read." + symbol.removeprefix("tax.us.2025.")


def _status_rule(answer: str) -> dict[str, Any]:
    """Track 1a-4's per-statement answer status: the answer, or a block."""
    value = {
        "op": "choose",
        "when": _eq({"op": "link_count", "links": answer}, 0),
        "then": {"op": "block", "code": "DEPENDENCY_INVALID"},
        "else": {"op": "ref", "name": answer},
    }
    return rule(STATUS_RULE[answer], publishes=STATUS[answer], value=value, subject=BOX1,
                joined=answer, direction="joined_contains_subject", requires=[answer])


def _support_value() -> dict[str, Any]:
    count = {"op": "shared_key_count", "fact_type": FIN, "key": "borrowing"}
    return {
        "op": "choose",
        "when": {"op": "all", "args": [_eq(count, 1), _answer_yes(LOAN), _answer_yes(ENROLL)]},
        "then": 1,
        "else": 0,
    }


def _statement_value() -> dict[str, Any]:
    coverage = {
        "op": "link_coverage",
        "links": INCL,
        "reductions": SUPPORT,
        "empty": {"parameter": {"id": COVERAGE_PARAM, "version": "v1"}},
    }
    return {
        "op": "choose",
        "when": {"op": "all", "args": [_eq({"op": "link_count", "links": INCL}, 1), _eq(coverage, 1)]},
        "then": PLAIN,
        "else": NOT,
    }


def worksheet() -> dict[str, Any]:
    """The current worksheet selection, re-id'd so tests can find one citizen."""
    loaded = _load("rule.sli-worksheet.json")
    loaded["id"] = WORKSHEET
    return loaded


def _selection_support() -> list[tuple[dict[str, Any], str]]:
    """Fact types and one publisher per subject read the current worksheet declares."""
    support: list[tuple[dict[str, Any], str]] = [
        (fact_type(INERT_FACT, YEAR_KEYS, ["present"]), "fact-type"),
        (fact_type(COMBINED_STANDING, BOX_KEYS, ["none", "plain-case-supported", "not-supported"]), "fact-type"),
        (fact_type(APPLICABILITY_FACT, YEAR_KEYS, ["yes", "no"]), "fact-type"),
    ]
    for symbol in QUALIFICATION_SYMBOLS:
        support.append((fact_type(symbol, BOX_KEYS, ["yes", "no"]), "fact-type"))
    seen: set[str] = set()
    for symbol, subject in WORKSHEET_READS:
        if symbol in seen:
            continue
        seen.add(symbol)
        support.append((
            rule(read_publisher_id(symbol), subject=subject, publishes=symbol, value=0),
            "computation",
        ))
    return support


def parts(*, statement_rule: dict[str, Any] | None = None,
          worksheet_rule: dict[str, Any] | None = None) -> list[tuple[dict[str, Any], str]]:
    statement = statement_rule or rule(
        STATEMENT_RULE, subject=BOX1, joined=INCL, direction="joined_contains_subject",
        publishes=CONCLUSION, value=_statement_value(),
    )
    statement.setdefault("basis", copy.deepcopy(BASIS))
    yes_no = ["yes", "no"]
    citizens: list[tuple[dict[str, Any], str]] = [
        (fact_type(BOX1, BOX_KEYS), "fact-type"),
        (fact_type(CLOSURE_TYPE, ("family-horizon",), value_schema={"type": "boolean"}), "fact-type"),
        (fact_type(INCL, INCL_KEYS, ["sli.statement-inclusion.affirmed"]), "fact-type"),
        (fact_type(FIN, FIN_KEYS, ["sli.financing.affirmed", "sli.financing.cannot-tell"]), "fact-type"),
        (fact_type(LOAN, LOAN_KEYS, ["yes", "no", "cannot-tell"]), "fact-type"),
        (fact_type(ENROLL, LOAN_KEYS, ["yes", "no", "cannot-tell"]), "fact-type"),
        (fact_type(CONCLUSION, BOX_KEYS, [PLAIN, NOT]), "fact-type"),
        (fact_type(FILING_STATUS, YEAR_KEYS, FILING_STATUSES), "fact-type"),
        (fact_type(TOTAL_INCOME, YEAR_KEYS), "fact-type"),
    ]
    for answer in ANSWERS:
        citizens.append((fact_type(answer, BOX_KEYS, yes_no), "fact-type"))
        citizens.append((fact_type(STATUS[answer], BOX_KEYS, yes_no), "fact-type"))
    for scope_fact in SCOPE_FACTS:
        citizens.append((fact_type(scope_fact, YEAR_KEYS, yes_no), "fact-type"))
    citizens.extend([
        (_load("family.f1098e-1.json"), "source-family"),
        (_load("closure-mapping.f1098e.1.json"), "source-closure-mapping"),
        (_load("parameter.sli-interest-cap.json"), "parameter"),
        (_load("parameter.sli-magi-threshold.json"), "parameter"),
        (_load("parameter.sli-magi-phase-range.json"), "parameter"),
        (_load("citation.form1040.sli-worksheet.json"), "citation"),
        (_load("citation.schedule1.line-21.json"), "citation"),
        ({"schema": "parameter-declaration.v1", "id": COVERAGE_PARAM, "version": "v1",
          "scope": dict(SCOPE), "values": "0"}, "parameter"),
        (_load("rule.sli-worksheet-line1-subtotal.json"), "computation"),
        (rule(COUNT_RULE, subject=INCL, publishes=COUNT,
              value={"op": "shared_key_count", "fact_type": FIN, "key": "borrowing"}), "computation"),
        (rule(SUPPORT_RULE, subject=INCL, joined=LOAN, direction="subject_contains_joined",
              requires=[LOAN, ENROLL], publishes=SUPPORT, value=_support_value()), "computation"),
        (statement, "computation"),
    ])
    for answer in ANSWERS:
        citizens.append((_status_rule(answer), "computation"))
    citizens.extend(_selection_support())
    citizens.append((worksheet_rule or worksheet(), "computation"))
    return citizens


def package_for(citizens: list[tuple[dict[str, Any], str]], *,
                entrypoints: list[str] | None = None) -> dict[str, Any]:
    package: dict[str, Any] = {
        "schema": "artifact-package.v1",
        "id": "demo.package.adr0077-worksheet",
        "version": "v1",
        "scope": dict(SCOPE),
        "admitted_schemas": sorted({citizen["schema"] for citizen, _role in citizens}),
        "members": [
            {"role": role, "schema": citizen["schema"], "id": citizen["id"], "version": citizen["version"]}
            for citizen, role in citizens
        ],
        "input_bindings": [
            {"symbol": "filing_status", "fact_type": {"id": FILING_STATUS, "version": "v1"}, "mode": "required"},
            *(
                {"symbol": fact + "-effective", "fact_type": {"id": fact, "version": "v1"}, "mode": "required"}
                for fact in SCOPE_FACTS
                if fact.startswith("tax.us.2025.schedule1-adjustments-scope.")
            ),
        ] if any(citizen["id"] == FILING_STATUS for citizen, _role in citizens) else [],
        "entrypoints": [
            {"id": citizen["id"], "version": citizen["version"]}
            for citizen, _role in citizens
            if entrypoints is None or citizen["id"] in entrypoints
        ],
        "composition_obligations": [],
    }
    package["package_checksum"] = package_instance_checksum(package)
    return package


@functools.cache
def _schemas() -> DerivationSchemas:
    return DerivationSchemas()


@functools.cache
def default_material() -> tuple[Any, dict[str, Any]]:
    """Validate and resolve the default worksheet package once per worker."""
    package, validation = validate(parts())
    if not validation.ok:
        raise AssertionError(validation.issues)
    material = _resolved_run_material(_Graph(list(validation.resolved_members), package))
    return material, load_canon(_schemas())


def validate(citizens: list[tuple[dict[str, Any], str]], **kwargs: Any) -> tuple[dict[str, Any], PackageValidation]:
    package = package_for(citizens, **kwargs)
    corpus = {(citizen["id"], citizen["version"]): citizen for citizen, _role in citizens}
    return package, validate_package(package, corpus, _schemas())


# ---------------------------------------------------------------------------
# Kernel state
# ---------------------------------------------------------------------------


class _HorizonState:
    def __init__(self, current_by_chain: dict[tuple[str, str, str], str]) -> None:
        self.current_by_chain = current_by_chain


class _State:
    def __init__(self, findings: dict[str, dict[str, Any]], lattice: dict[str, dict[str, Any]],
                 current_by_chain: dict[tuple[str, str, str], str]) -> None:
        self.findings = findings
        self.horizon_state = _HorizonState(current_by_chain)
        self.fact_state = KernelState(fact_types=lattice)


def row(fid: str, type_id: str, keys: tuple[tuple[str, str], ...], value: Any, *,
        basis: str = "attested", current: bool = True) -> dict[str, Any]:
    return {"id": fid, "type": type_id, "keys": keys, "value": value, "basis": basis, "current": current}


def world(rows: list[dict[str, Any]], *, closed: bool = True) -> tuple[_State, list[str]]:
    findings: dict[str, dict[str, Any]] = {}
    names: dict[str, list[str]] = {}
    values: dict[str, dict[str, set[str]]] = {}
    all_rows = list(rows)
    if closed:
        all_rows.append(row("demo.finding.f1098e-closure", CLOSURE_TYPE, (("family-horizon", "demo-h0"),), True))
    for item in all_rows:
        rendered = ",".join(f"{name}={value}" for name, value in item["keys"])
        findings[item["id"]] = {
            "id": item["id"], "fact_id": f"{item['type']}|{rendered}",
            "value": item["value"], "basis": item["basis"],
        }
        order = names.setdefault(item["type"], [])
        bucket = values.setdefault(item["type"], {})
        for name, value in item["keys"]:
            if name not in order:
                order.append(name)
            bucket.setdefault(name, set()).add(value)
    lattice = {
        type_id: {
            "id": type_id,
            "nature": "record",
            "identity_keys": [
                {"name": name, "kind": "literal", "values": sorted(values[type_id][name])}
                for name in order
            ],
        }
        for type_id, order in names.items()
        if order
    }
    chains = {(FAMILY, "v1", "demo-scope"): "demo-h0"}
    return _State(findings, lattice, chains), [item["id"] for item in all_rows if item["current"]]


class _Graph:
    def __init__(self, resolved_members: Any, package: dict[str, Any]) -> None:
        self.resolved_members = resolved_members
        self.package = package


def marshal(citizens: list[tuple[dict[str, Any], str]] | None, rows: list[dict[str, Any]], *,
            closed: bool = True, run_id: str = "demo.run.adr0077-worksheet") -> RunContext:
    if citizens is None:
        material, canon = default_material()
    else:
        package, validation = validate(citizens)
        if not validation.ok:
            raise AssertionError(validation.issues)
        material = _resolved_run_material(_Graph(list(validation.resolved_members), package))
        canon = load_canon(_schemas())
    state, current = world(rows, closed=closed)
    rules, parameters, families, mappings, fact_types, bindings, collect_names = material
    return marshal_run_context(
        run_id=run_id,
        state=state,  # type: ignore[arg-type]
        currency=CurrencyView(
            current_finding_ids=frozenset(current),
            displaced_finding_ids=frozenset(),
            current_evidence_ids=frozenset(),
            displaced_evidence_ids=frozenset(),
        ),
        rules=rules,
        parameters=parameters,
        canon=canon,
        adoption_pin=ADOPTION_PIN,
        governance_pins=GOVERNANCE_PINS,
        family_declarations=families,
        closure_mappings=mappings,
        fact_types=fact_types,
        input_bindings=bindings,
        collect_source_names=collect_names,
        emission_only_source_names=list(material.emission_only_names),
        parameter_index=material.parameter_index,
        claim_applicability=applicability_without_history(rows, inclusion_type=INCL, statement_type=BOX1),
    )


def both_runners(ctx: RunContext) -> tuple[RunResult, RunResult]:
    schemas = _schemas()
    return run(ctx, schemas), run_reference(ctx, schemas)


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


def box_keys(statement: str) -> tuple[tuple[str, str], ...]:
    return (("lender", "demo-lender"), ("statement", statement), ("tax-year", "2025"))


def box_fact_id(statement: str) -> str:
    return f"{BOX1}|" + ",".join(f"{name}={value}" for name, value in box_keys(statement))


def box(statement: str = "demo-stmt", amount: str = "3000") -> dict[str, Any]:
    return row(f"demo.finding.box.{statement}", BOX1, box_keys(statement), amount)


def answers(statement: str = "demo-stmt", value: str = "yes") -> list[dict[str, Any]]:
    return [
        row(f"demo.finding.answer.{tail}.{statement}", answer, box_keys(statement), value)
        for answer, tail in zip(ANSWERS, ANSWER_TAILS)
    ]


def links(statement: str = "demo-stmt", loan: str = "demo-loan", *,
          loan_answer: str | None = "yes") -> list[dict[str, Any]]:
    rows = [
        row(f"demo.finding.inclusion.{statement}.{loan}", INCL, box_keys(statement) + (("borrowing", loan),),
            "sli.statement-inclusion.affirmed"),
        row(f"demo.finding.financing.{loan}", FIN,
            (("borrowing", loan), ("period", "demo-2022"), ("institution", "demo-college"),
             ("programme", "demo-programme")),
            "sli.financing.affirmed"),
        row(f"demo.finding.enroll-answer.{loan}", ENROLL, (("borrowing", loan),), "yes"),
    ]
    if loan_answer is not None:
        rows.append(row(f"demo.finding.loan-answer.{loan}", LOAN, (("borrowing", loan),), loan_answer))
    return rows


def return_inputs(total_income: str = "50000", filing_status: str = "single") -> list[dict[str, Any]]:
    year = (("tax-year", "2025"),)
    rows = [
        row("demo.finding.filing-status", FILING_STATUS, year, filing_status, basis="elective"),
        row("demo.finding.total-income", TOTAL_INCOME, year, total_income),
        row("demo.finding.rounding", ROUNDING, (), "half_up"),
    ]
    rows.extend(
        row(
            f"demo.finding.scope.{fact.rsplit('.', 1)[-1]}",
            fact + "-effective" if fact.startswith("tax.us.2025.schedule1-adjustments-scope.") else fact,
            year, "yes",
        )
        for fact in SCOPE_FACTS
    )
    return rows


def case_rows(name: str) -> list[dict[str, Any]]:
    base = return_inputs()
    if name == "old-only":
        return [*base, box(), *answers()]
    if name == "new-only":
        return [*base, box(), *links()]
    if name == "both":
        return [*base, box(), *links(), *answers()]
    if name == "closed-empty":
        return base
    if name == "nonempty-neither":
        return [*base, box()]
    raise KeyError(name)


# ---------------------------------------------------------------------------
# Reading results
# ---------------------------------------------------------------------------


def line21(result: RunResult) -> dict[str, Any]:
    """The worksheet's one outcome: a publication or a block."""
    for publication in result.publications:
        if publication.finding["symbol"] == LINE21:
            return {"value": publication.finding["value"], "finding": publication.finding}
    rows = [item for item in result.dispositions if item.get("artifact_id") == WORKSHEET]
    if len(rows) != 1:
        raise AssertionError(rows)
    return {"disposition": rows[0]["disposition"], "code": rows[0].get("code"),
            "missing": rows[0].get("missing"), "pins": rows[0]["pins"]}


def signature(result: RunResult) -> str:
    """Values, pins and blocked rows, without publication order."""
    published = sorted(
        (pub.finding["symbol"], pub.finding["value"], json.dumps(pub.finding["pins"], sort_keys=True))
        for pub in result.publications
    )
    blocked = sorted(json.dumps(item, sort_keys=True) for item in result.blocked)
    dispositions = sorted(json.dumps(item, sort_keys=True) for item in result.dispositions)
    return json.dumps([published, blocked, dispositions])
