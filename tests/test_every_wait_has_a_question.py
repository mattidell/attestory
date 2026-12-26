"""Every fact a rule can wait for has a question, a closure question, a default, or a reason here not to.

A line that waits for a fact nothing asks for stops the return and says nothing. This finds
those facts from the content. It can't tell whether a question reaches the line that waits:
for one unanswered Form 1099-K, or a Form 1098 with no loan linked to it, the card asks and
the lines still say nothing.
"""

from __future__ import annotations

import json
from typing import Any

from tests import core_v1

P = "tax.us.2025."
Json = dict[str, Any]

# Part of recording a form or a list: entering one enters it, so there is nothing to ask first.
ENTERED_WITH_ITS_FORM = {
    "f1098.box2-outstanding-principal", "f1098.box3-origination-date", "f1099r.ira-box2a-taxable-amount",
    "ssa1099.box3-benefits-paid", "ssa1099.box4-repayment", "tax.us.nominee-allocation.amount",
    "tax.us.obligation-acquisition-circumstance",
}
# Asked on the card for one Form 1098, or worked out from its answers. The line's own question covers the statement.
ASKED_ON_THE_STATEMENT_CARD = {
    "f1098.filing-unit-owns-home", "f1098.home-is-collateral", "f1098.paid-the-interest", "f1098.shared-main-home",
    "f1098.what-the-money-paid-for", "f1098.owes-the-loan", "f1098.no-one-else-owes-it", "f1098.this-is-the-original-loan",
    "f1098.mortgage-credit-certificate-received", "mortgage.shared-owes-the-loan", "mortgage.shared-no-one-else-owes-it",
    "mortgage.shared-original-loan", "mortgage.shared-credit-certificate", "mortgage.shared-proceeds-use",
    "f1098e.no-related-person-interest", "f1098e.no-qualified-employer-plan-interest", "f1098e.no-qtp-earnings-used",
    "f1098e.no-employer-educational-assistance-interest", "f1098e.no-non-qualified-loan-component",
    "sli.enrolled-at-least-half-time", "sli.loan-paid-only-school-costs", "sli.schooling-situation",
}
# A link between two recorded things, or what became of one. The app writes it when the person confirms a card.
LINKS = {
    "f1098.borrowing-inclusion", "f1098.borrowing-denied", "f1098.borrowing-unresolved", "f1098.borrowing-withdrawn",
    "sli.financing-relationship", "sli.financing-denied", "sli.financing-unresolved", "sli.financing-withdrawn",
    "sli.statement-inclusion-relationship", "sli.statement-inclusion-denied", "sli.statement-inclusion-unresolved",
    "sli.statement-inclusion-withdrawn", "sli.statement-inclusion-scope-unresolved",
    "sli.statement-inclusion-applicability-unestablished", "mortgage.payment-comparison-support-marker",
}
# Written by the app, never by a person.
INTERNAL = {
    "f1099b.box7-sale-verdict", "f1099k.box4-amount-needed", "f1099k.box4-statement-unmatched",
    "interest.current-year-adjustment.pairing-scoped",
}
# Known gaps, each planned in docs/plans/logic-paper-test.md. Remove one here when it gets a question.
PLANNED = {
    f"schedule-a-boundary.no-{name}-declared" for name in (
        "medical", "salt", "other-interest", "investment-interest", "charitable", "casualty-theft", "other-line16")
} | {  # Asked on the card for a home loan, but the lines that wait for them give no reason.
    "mortgage.continuing-borrowing", "mortgage.other-secured-home-debt", "f1098.borrowing-year-ceiling",
}

# Assumed, with no question to fall back on when assumptions are off: the card for the statement asks. Planned, as above.
DEFAULT_ONLY = {
    "f1098.box9-number-of-properties", "f1098.loan-timing-relative-to-purchase",
    "f1098.loan-timing-relative-to-building-or-improving",
} | {f"f1099k.{name}" for name in (
    "acquired-by-purchase", "agreed-item-price", "buyer-paid-shipping", "cost-basis-known", "covers-only-single-item",
    "digital-asset-involvement", "exclusive-personal-use", "lasting-improvements-or-adjustments", "platform-fees",
    "primary-purpose-at-acquisition", "purchase-cost", "refund-amount", "sales-tax-collected-by-platform",
    "seller-paid-shipping", "shipping-arrangement")}


def _package() -> tuple[Json, list[Json]]:
    package = core_v1.package()
    members = {(m["id"], m["version"]) for m in package["members"]}
    bodies = (json.loads(path.read_text(encoding="utf-8")) for path in core_v1.CONTENT.glob("*.json"))
    return package, [body for body in bodies if isinstance(body, dict) and (body.get("id"), body.get("version")) in members]


def _names(value: object) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(_names(item) for key, item in value.items() if key != "notes"))
    if isinstance(value, list):
        return set().union(*(_names(item) for item in value))
    return {value} if isinstance(value, str) else set()


def test_every_fact_a_rule_can_wait_for_is_asked_or_explained() -> None:
    package, bodies = _package()
    facts = {fact["id"]: fact for body in bodies for fact in body.get("fact_types", ())}
    rules = [body for body in bodies if body["schema"] in {"rule-artifact.v1", "attachment-rule.v1"}]
    covered = {body["fact_type"]["id"] for body in bodies if body["schema"] == "input-question.v1"}
    covered |= {body["closure_fact_type"]["id"] for body in bodies if body["schema"] == "source-closure-mapping.v1"}
    # A family's own amount: the family's closure question asks whether every one is recorded.
    covered |= {body["member_predicate"]["fact_type"] for body in bodies if body["schema"] == "source-family.v1"}
    covered |= {rule["publishes"] for rule in rules}
    assumed = {binding["fact_type"]["id"] for binding in package["input_bindings"] if binding["mode"] == "optional_default"}
    read = _names(rules) & facts.keys()
    # The two settings that say what may be assumed are not themselves asked.
    assert {name.removeprefix(P) for name in (read & assumed) - covered if ".posture." not in name} == DEFAULT_ONLY
    covered |= assumed
    unasked = {
        name.removeprefix(P) for name in read - covered
        if facts[name].get("value_schema") != {"not": {}} and not name.endswith("inert-path-unwritten")
    }
    assert unasked == ENTERED_WITH_ITS_FORM | ASKED_ON_THE_STATEMENT_CARD | LINKS | INTERNAL | PLANNED
