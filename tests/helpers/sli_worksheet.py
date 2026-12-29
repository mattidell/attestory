"""The production worksheet and its exact dependencies for slice tests."""

from __future__ import annotations

import json
from functools import cache
from typing import Any

from packages.derivation.authorization_closure import rule_scoped_closure
from packages.derivation.runner import RunResult
from packages.kernel.facts import fact_id_for
from tests import core_v1
from tests.helpers.rule_slice import Corpus, RuleSlice, SliceRun, SliceSpec, prepare_slice, run_slice, subject_publications
from tests.helpers.sli_recording import Return
from tests.helpers.view_model import build_view_model

LINE21 = "tax.us.2025.schedule1.line21-sli-deduction"
WORKSHEET = "tax.us.2025.rule.sli-worksheet"
STANDING = "tax.us.2025.sli.statement-line21-standing"
STANDING_RULE = "tax.us.2025.rule.sli-statement-line21-standing"
QUALIFICATION = "tax.us.2025.sli.statement-qualification"
QUALIFICATION_RULE = "tax.us.2025.rule.sli-statement-qualification"
WORKSHEET_FILE = "rule.sli-worksheet.json"
QUALIFIED_INTEREST = "tax.us.2025.sli.statement-qualified-interest"
COMBINED_STANDING = "tax.us.2025.sli.statement-combined-standing"
COMBINED_STANDING_FILE = "rule.sli-statement-combined-standing.json"
MARKER_REFUSAL = "rule.sli-applicability-marker-refusal.json"


_TAX = "tax.us.2025."
_INCOME = _TAX + "income.total-income"
_WAGES = _TAX + "wages.total-w2-box1"

# The production total-income producer pulls in the other income routes. This
# case declares their supporting vocabularies, Schedule D row authority and
# questions that validation needs in addition to the expression dependencies.
_INCOME_SUPPORT = (
    "exception1.vocabulary",
    "f1099b.covered-admission.vocabulary",
    "f1099b.covered-w-lt",
    "f1099b.covered-w-st",
    "rule.attachment.f8949",
    "schedule-d-boundary.form8949-w.vocabulary",
    "schedule-d-boundary.vocabulary",
    "schedule1-part1-scope.vocabulary",
    *(f"input-question.{name}-sale-amount" for name in (
        "f1099b-covered-w-st", "f1099b-covered-w-lt", "f1099b-noncovered-st", "f1099b-noncovered-lt",
        "f8949-no1099b-st", "f8949-no1099b-lt", "f1099b-code-b-st", "f1099b-code-b-lt",
    )),
)


@cache
def current_corpus() -> Corpus:
    corpus: Corpus = {}
    for path in core_v1.CONTENT.glob("*.json"):
        citizen = json.loads(path.read_text("utf-8"))
        if isinstance(citizen, dict) and isinstance(citizen.get("id"), str) and isinstance(citizen.get("version"), str):
            corpus[citizen["id"], citizen["version"]] = citizen
    return corpus


@cache
def worksheet_spec(*, neighbors: bool = False, downstream: bool = False) -> tuple[SliceSpec, Corpus]:
    """The worksheet package declaration and the corpus it is validated against.

    ``downstream`` adds Form 1040 lines 11a and 11b and the Schedule 1 attachment.
    Those lines are how the AGI paths read the deduction. The wider return-line
    slice stays available for the wages and line 10 checks that do not need them.
    Callers copy the corpus before adding to it.
    """
    if downstream:
        neighbors = True
    core = core_v1.package()
    corpus = current_corpus()
    member_roles = {(pin["id"], pin["version"]): pin["role"] for pin in core["members"]}
    corpus = {pin: corpus[pin] for pin in member_roles}
    roots = {citizen_id for citizen_id, _ in member_roles if citizen_id.startswith((
        _TAX + "rule.sli-", _TAX + "sli-", _TAX + "f1098e.", _TAX + "input-question.sli-",
        _TAX + "citation-name.f1098e.", _TAX + "input-question.f1098e-",
    ))}
    roots.add(_TAX + "schedule1.line-21")
    # Schedule 1 line 18 waits until the forms that can show a penalty are confirmed.
    roots.update(_TAX + name for name in (
        "f1099int.b1", "closure-mapping.f1099int-b1", "f1099oid.b1", "closure-mapping.f1099oid-b1",
    ))
    if downstream:
        roots.update(_TAX + name for name in (
            "form1040.line-11a", "form1040.line-11b", "rule.attachment.schedule-1", "rule.f1099k-box1a-subtotal",
        ))
    if neighbors:
        roots.update(_TAX + name for name in (
            "form1040.line-1a", "form1040.line-10", "rule.interest-positive-total",
            "schedule1-adjustments-scope.succession", "schedule1-adjustments-scope.vocabulary",
            *_INCOME_SUPPORT,
        ))
    else:
        # Admit the exact scope facts for these rules. The full migration
        # package also requires the Social Security worksheet.
        [scope_pin] = [pin for pin in corpus if pin[0] == _TAX + "schedule1-adjustments-scope.vocabulary"]
        scope_bundle = corpus.pop(scope_pin)
        del member_roles[scope_pin]
        for fact in scope_bundle["fact_types"]:
            pin = (fact["id"], fact["version"])
            corpus[pin] = fact
            member_roles[pin] = "fact-type"
            roots.add(fact["id"])

        # This fixture has wages as its only income and no money in an IRA, whose
        # deduction reads all of income. Publish those two on this run, so both the
        # worksheet and the explanation can pin the income.
        for symbol, fixture_id, requires, value in (
            (_INCOME, "demo.rule.sli-wages-only-income", [_WAGES], {"op": "ref", "name": _WAGES}),
            (_TAX + "schedule1.line20-ira-deduction", "demo.rule.sli-no-ira-deduction", [], 0),
        ):
            [replaced] = [pin for pin, citizen in corpus.items() if citizen.get("publishes") == symbol]
            del corpus[replaced]
            del member_roles[replaced]
            corpus[fixture_id, "v1"] = {
                "schema": "rule-artifact.v1", "id": fixture_id, "version": "v1",
                "scope": core["scope"], "role": "computation", "publishes": symbol,
                "requires": requires, "when": True, "value": value,
                "pins": [{"id": name, "origin": "assertion", "role": "input", "version": "v1"} for name in requires],
                "blocked": {"code": "DEPENDENCY_ABSENT", "missing": requires},
            }
            member_roles[fixture_id, "v1"] = "computation"
    closure = rule_scoped_closure(roots, corpus, package=core)
    pins = tuple((citizen_id, version, role) for (citizen_id, version), role in member_roles.items()
                 if (citizen_id, version) in closure)
    symbols = {corpus[pin].get("publishes") for pin in closure}
    # Only filing status and rounding are aliases in the bounded worksheet.
    # The income graph can additionally reach aliases in its calculation paths.
    facts = {(fact["id"], fact["version"]) for pin in closure for fact in corpus[pin].get("fact_types", [])}
    spec = SliceSpec(
        package_id=("demo.package.sli-worksheet-agi" if downstream
                    else "demo.package.sli-worksheet-and-return-lines" if neighbors
                    else "demo.package.sli-worksheet"),
        scope=core["scope"], members=pins,
        roots=tuple((citizen_id, version) for citizen_id, version, _ in pins),
        input_bindings=tuple(binding for binding in core["input_bindings"]
                             if (binding["fact_type"]["id"], binding["fact_type"]["version"]) in facts
                             and (neighbors or binding["symbol"] in {"filing_status", "rounding.convention"})),
        composition_obligations=tuple(symbol for symbol in core["composition_obligations"] if symbol in symbols),
    )
    return spec, corpus


@cache
def worksheet_slice(*, neighbors: bool = False, downstream: bool = False) -> RuleSlice:
    """The validated worksheet package. See ``worksheet_spec``."""
    spec, corpus = worksheet_spec(neighbors=neighbors, downstream=downstream)
    core = core_v1.package()
    return prepare_slice(spec, corpus, registry_package=(core["id"], core["version"]))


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


def run_worksheet(
    acts: tuple[dict[str, Any], ...], run_id: str, *, subject_id: str,
    neighbors: bool = False, downstream: bool = False,
) -> Outcome:
    result = run_slice(
        worksheet_slice(neighbors=neighbors, downstream=downstream), acts, run_id,
        subject_id=subject_id, statement_claims=True,
    )
    return Outcome(result.forward, result.reference, build_view_model(result))


def line21_text(outcome: Outcome) -> list[str]:
    """Why line 21 waits, one line per reason: the statement, then its sentence.

    The question that follows each statement's reasons is left out. ``LineReasons`` checks it."""
    lines: list[str] = []
    for reason in outcome.line21.get("reasons", []):
        if reason["sentence"] == amount_question():
            continue
        label = reason.get("statementLabel", {})
        name = " / ".join(part for part in (label.get("statement"), label.get("lender")) if part)
        lines.append(f"{name}: {reason['sentence']}" if name else reason["sentence"])
    return lines


def published(result: RunResult, symbol: str) -> dict[str, str]:
    return {subject: str(row["value"]) for subject, row in subject_publications(result, symbol).items()}


def marker_fact_id(ws: Return, statement: str, borrowing: str) -> str:
    """The run-only marker subject replay puts in place of one unresolved inclusion."""
    from packages.tax.sli_relationship_recording import INCLUSION_APPLICABILITY_UNESTABLISHED

    keys = (*ws.statement_keys[statement], ("borrowing", ws.borrowing[borrowing]))
    return fact_id_for(INCLUSION_APPLICABILITY_UNESTABLISHED, keys)




def value_description(bundle: str, fact_type: str, value: str) -> str:
    """Look up the declared display reason for the expected categorical result."""
    [declaration] = [fact for fact in core_v1.load_content(bundle)["fact_types"] if fact["id"] == fact_type]
    [description] = [entry["description"] for entry in declaration["value_schema"]["oneOf"]
                     if entry["const"] == value]
    return str(description)


def statement_reason(
    ws: Return, statement: str, sentence: str, *, fact_id: str | None = None,
) -> dict[str, Any]:
    keys = dict(ws.statement_keys[statement])
    labels = {entity_id: label for entity_id, label, _ in ws.ENTITIES}
    return {
        "factId": fact_id if fact_id is not None else ws.statement[statement],
        "statementLabel": {"statement": labels[keys["statement"]], "lender": labels[keys["lender"]],
                           "taxYear": keys["tax-year"]},
        "sentence": sentence,
    }


def amount_question() -> str:
    """What the page asks when not all of a statement's interest is known to qualify."""
    return str(core_v1.load_content("input-question.f1098e-interest-that-qualifies.v1.json")["question"])
