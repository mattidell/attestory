"""Symbols, fact types and versions the mortgage explanations read."""

from __future__ import annotations


_MORTGAGE_BOX1_FACT_TYPE = "tax.us.2025.f1098.box1-mortgage-interest"
_MORTGAGE_ENTERED_FACT_TYPE = "tax.us.2025.f1098.interest-that-qualifies"
_MORTGAGE_BOX_NUMBERS = {
    _MORTGAGE_BOX1_FACT_TYPE: 1,
    "tax.us.2025.f1098.box2-outstanding-principal": 2,
    "tax.us.2025.f1098.box3-origination-date": 3,
}
_MORTGAGE_BOX_FACT_TYPES = frozenset(_MORTGAGE_BOX_NUMBERS)
_MORTGAGE_REASON_SYMBOL = "tax.us.2025.f1098.residence-interest-reason"
_MORTGAGE_REASON_RULE_ID = "tax.us.2025.rule.f1098-residence-interest-reason"
_MORTGAGE_AMOUNT_SYMBOL = "tax.us.2025.schedule-a.line8a"
_MORTGAGE_AMOUNT_RULE_ID = "tax.us.2025.rule.f1098-line8a"
_MORTGAGE_COMPLETED_ZERO_REASONS = frozenset({
    "not-collateral", "not-paid", "use-unrelated-personal-expense",
})
_MORTGAGE_ANSWER_PREFIX = "tax.us.2025.f1098."
MORTGAGE_EXPLANATION_VERSION = "mortgage-interest-explanation.v2"

_MORTGAGE_BORROWING_EXPLANATION_VERSION = "mortgage-borrowing-explanation.v5"
_MORTGAGE_REPORT_LINK_TYPES = {
    "tax.us.2025.f1098.borrowing-inclusion": "affirmed",
    "tax.us.2025.f1098.borrowing-denied": "denied",
    "tax.us.2025.f1098.borrowing-unresolved": "cannot-tell",
    "tax.us.2025.f1098.borrowing-withdrawn": "withdrawn",
}
_MORTGAGE_LOCAL_FACT_TYPES = frozenset({
    "tax.us.2025.f1098.filing-unit-owns-home",
    "tax.us.2025.f1098.shared-main-home",
    "tax.us.2025.f1098.home-is-collateral",
    "tax.us.2025.f1098.paid-the-interest",
    "tax.us.2025.f1098.owes-the-loan",
    "tax.us.2025.f1098.no-one-else-owes-it",
    "tax.us.2025.f1098.what-the-money-paid-for",
    "tax.us.2025.f1098.this-is-the-original-loan",
    "tax.us.2025.f1098.mortgage-credit-certificate-received",
})
