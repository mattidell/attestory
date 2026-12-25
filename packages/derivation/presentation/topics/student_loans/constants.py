"""Fact types, symbols and sentences the student loan interest explanation reads."""

from __future__ import annotations


_SLI_SUPPORT_RULE_ID = "tax.us.2025.rule.sli-statement-loan-support"
_SLI_QUALIFICATION_RULE_ID = "tax.us.2025.rule.sli-loan-qualifies"
_SLI_BOX1_FACT_TYPE = "tax.us.2025.f1098e.box1-student-loan-interest"
_SLI_AMOUNT_FACT_TYPE = "tax.us.2025.f1098e.interest-that-qualifies"
_SLI_QUALIFIED_INTEREST_SYMBOL = "tax.us.2025.sli.statement-qualified-interest"
_SLI_INCLUSION_FACT_TYPE = "tax.us.2025.sli.statement-inclusion-relationship"
_SLI_LOAN_FACT_TYPE = "tax.us.2025.sli.loan-paid-only-school-costs"
_SLI_ENROLL_FACT_TYPE = "tax.us.2025.sli.enrolled-at-least-half-time"
_SLI_CONCLUSION_SYMBOL = "tax.us.2025.sli.statement-loan-support"
_SLI_QUALIFICATION_SYMBOL = "tax.us.2025.sli.statement-qualification"
_SLI_WORKSHEET_STANDING_SYMBOL = "tax.us.2025.sli.worksheet-standing"
_SLI_OLDER_SYMBOL = "tax.us.2025.sli.older-answer"
_SLI_LINE21_SYMBOL = "tax.us.2025.schedule1.line21-sli-deduction"
_SLI_LINE1_SUBTOTAL_SYMBOL = "tax.us.2025.sli-worksheet.line1-total-interest-paid-subtotal"
_SLI_TOTAL_INCOME_SYMBOL = "tax.us.2025.income.total-income"
_SLI_FILING_STATUS_FACT_TYPE = "tax.us.2025.filing-status"
LINE21_EXPLANATION_VERSION = "line21-explanation.v1"

_SLI_QUALIFIED_BY = frozenset({"entered-amount", "loan-qualification", "loan-record", "older-answer", "statement-answers"})
_SLI_BORROWING_ANSWER_TYPES = frozenset({_SLI_LOAN_FACT_TYPE, _SLI_ENROLL_FACT_TYPE})
_SLI_FINANCING_FACT_TYPE = "tax.us.2025.sli.financing-relationship"
_SLI_STATEMENT_LINK_TYPES = {
    _SLI_INCLUSION_FACT_TYPE: "included",
    "tax.us.2025.sli.statement-inclusion-unresolved": "unresolved",
    "tax.us.2025.sli.statement-inclusion-denied": "denied",
    "tax.us.2025.sli.statement-inclusion-withdrawn": "withdrawn",
    "tax.us.2025.sli.statement-inclusion-scope-unresolved": "unresolved",
}
_SLI_INCLUSION_STATES = frozenset({*_SLI_STATEMENT_LINK_TYPES.values(), "not-current"})
_SLI_DECLARED_PROPOSITION = {
    _SLI_LOAN_FACT_TYPE: "The borrowing paid only for school costs.",
    _SLI_ENROLL_FACT_TYPE: "The student was enrolled at least half-time.",
}
