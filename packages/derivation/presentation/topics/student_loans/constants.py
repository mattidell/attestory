"""Fact types, symbols and sentences the student loan interest explanation reads."""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Schedule 1 line 21 (student loan interest) explanation data (Track 1a).
#
# One optional top-level block, additive to the presentation model, carrying
# exactly the data named by the milestone plan's provisional design (P1-P4):
# per-statement rows, the plain-case-supported basis on an unblocked row, and
# the published/zero line's own worked figures. Emitted only when the
# adopted package carries the statement-loan-support rule, so every model
# built from a package without it (including the v33 goldens) is unchanged.
# Every value here is read from what ``build_presentation_model`` already
# receives (``resolved_members``, ``state``, ``publications``, the already
# -built ``sections``) plus ``workspace_revision`` passed in by the caller;
# nothing is read from the workspace log after the run.
# ---------------------------------------------------------------------------

_SLI_SUPPORT_RULE_ID = "tax.us.2025.rule.sli-statement-loan-support"
_SLI_BOX1_FACT_TYPE = "tax.us.2025.f1098e.box1-student-loan-interest"
_SLI_INCLUSION_FACT_TYPE = "tax.us.2025.sli.statement-inclusion-relationship"
_SLI_FINANCING_FACT_TYPE = "tax.us.2025.sli.financing-relationship"
_SLI_LOAN_FACT_TYPE = "tax.us.2025.sli.loan-paid-only-school-costs"
_SLI_ENROLL_FACT_TYPE = "tax.us.2025.sli.enrolled-at-least-half-time"
_SLI_ANSWER_FACT_TYPES = frozenset({
    _SLI_FINANCING_FACT_TYPE, _SLI_INCLUSION_FACT_TYPE, _SLI_LOAN_FACT_TYPE, _SLI_ENROLL_FACT_TYPE,
})
_SLI_CONCLUSION_SYMBOL = "tax.us.2025.sli.statement-loan-support"
_SLI_STANDING_SYMBOL = "tax.us.2025.sli.statement-line21-standing"
_SLI_LINE21_SYMBOL = "tax.us.2025.schedule1.line21-sli-deduction"
_SLI_LINE1_SUBTOTAL_SYMBOL = "tax.us.2025.sli-worksheet.line1-total-interest-paid-subtotal"
_SLI_TOTAL_INCOME_SYMBOL = "tax.us.2025.income.total-income"
_SLI_FILING_STATUS_FACT_TYPE = "tax.us.2025.filing-status"
_SLI_SUPPORTED_VALUE = "plain-case-supported"
LINE21_EXPLANATION_VERSION = "line21-explanation.v1"


_SLI_OLDER_SYMBOL = "tax.us.2025.sli.older-answer"
_SLI_COMBINED_SYMBOL = "tax.us.2025.sli.statement-combined-standing"
_SLI_COMBINED_RULE_ID = "tax.us.2025.rule.sli-statement-combined-standing"
_SLI_OLDER_SOURCE = "tax.us.2025.f1098e.no-non-qualified-loan-component"
_SLI_BOX2_FACT_TYPE = "tax.us.2025.f1098e.box2-checked-authority"
_SLI_SOURCE_CLOSURE = "tax.us.2025.f1098e.1.source-closure"
_SLI_DENIED = "tax.us.2025.sli.statement-inclusion-denied"
_SLI_WITHDRAWN = "tax.us.2025.sli.statement-inclusion-withdrawn"
_SLI_INCLUSION_UNRESOLVED = "tax.us.2025.sli.statement-inclusion-unresolved"
_SLI_SCOPE_UNRESOLVED = "tax.us.2025.sli.statement-inclusion-scope-unresolved"
_SLI_FINANCING_UNRESOLVED = "tax.us.2025.sli.financing-unresolved"
_SLI_FINANCING_DENIED = "tax.us.2025.sli.financing-denied"
_SLI_FINANCING_WITHDRAWN = "tax.us.2025.sli.financing-withdrawn"
_SLI_DENIAL_PROPOSITION = "This form does not include that borrowing."
_SLI_OLDER_PROPOSITION = "No non-qualified loan component is in this form's box 1."
_SLI_SUPPORT_BOX_ASSUMPTION = "Box 1 holds no loan the person did not record"
_SLI_NOT_USED = "Recorded, not used."
_SLI_METHOD_SENTENCE = (
    "The older yes is the method for this form. No current loan link was recorded."
)
_SLI_OLDER_VALUES = frozenset({"yes", "no", "absent", "unreadable"})
_SLI_USED_KINDS = frozenset({"plain-case", "older-yes-cover", "older-method", "nothing"})
_SLI_WITNESS_FACT_TYPES = frozenset({_SLI_BOX1_FACT_TYPE, _SLI_BOX2_FACT_TYPE})
_SLI_ELIGIBILITY_FACT_TYPES = frozenset({
    "tax.us.2025.f1098e.no-related-person-interest",
    "tax.us.2025.f1098e.no-qualified-employer-plan-interest",
    "tax.us.2025.f1098e.no-employer-educational-assistance-interest",
    "tax.us.2025.f1098e.no-qtp-earnings-used",
})
_SLI_STATEMENT_LINK_TYPES = frozenset({
    _SLI_INCLUSION_FACT_TYPE,
    _SLI_INCLUSION_UNRESOLVED,
    _SLI_DENIED,
    _SLI_WITHDRAWN,
    _SLI_SCOPE_UNRESOLVED,
})
_SLI_BORROWING_LINK_TYPES = frozenset({
    _SLI_FINANCING_FACT_TYPE,
    _SLI_FINANCING_UNRESOLVED,
    _SLI_FINANCING_DENIED,
    _SLI_FINANCING_WITHDRAWN,
    _SLI_LOAN_FACT_TYPE,
    _SLI_ENROLL_FACT_TYPE,
})
_SLI_LINK_TYPES = _SLI_STATEMENT_LINK_TYPES | _SLI_BORROWING_LINK_TYPES
_SLI_STANDS_IN_FOR = {
    "loan-cost-answer-missing": "The older yes stands in for the missing loan-cost answer.",
    "enrollment-answer-missing": "The older yes stands in for the missing enrollment answer.",
    "inclusion-withdrawn": "The older yes stands in for the withdrawn inclusion.",
    "financing-withdrawn": "The older yes stands in for the withdrawn financing.",
    "no-schooling-link": "The older yes stands in for the missing schooling link.",
    "more-than-one-loan": "The older yes stands in for more than one loan on this form.",
    "more-than-one-schooling": "The older yes stands in for more than one schooling.",
}
_SLI_DENIAL_STANDS = (
    "The older yes stands in for the denial that this form does not include that borrowing."
)
_SLI_DECLARED_PROPOSITION = {
    _SLI_WITHDRAWN: "The inclusion of that borrowing on this form was withdrawn.",
    _SLI_INCLUSION_UNRESOLVED: "You cannot tell whether this form includes that borrowing.",
    _SLI_SCOPE_UNRESOLVED: "You cannot tell which loan this form covers.",
    _SLI_INCLUSION_FACT_TYPE: "This form includes that borrowing.",
    _SLI_FINANCING_FACT_TYPE: "The borrowing financed that schooling.",
    _SLI_FINANCING_WITHDRAWN: "The financing of that schooling was withdrawn.",
    _SLI_FINANCING_UNRESOLVED: "You cannot tell whether the borrowing financed that schooling.",
    _SLI_FINANCING_DENIED: "The borrowing did not finance that schooling.",
    _SLI_LOAN_FACT_TYPE: "The borrowing paid only for school costs.",
    _SLI_ENROLL_FACT_TYPE: "The student was enrolled at least half-time.",
    "tax.us.2025.f1098e.no-related-person-interest": "No related-person interest is in this form's box 1.",
    "tax.us.2025.f1098e.no-qualified-employer-plan-interest": (
        "No qualified-employer-plan interest is in this form's box 1."
    ),
    "tax.us.2025.f1098e.no-employer-educational-assistance-interest": (
        "No employer educational-assistance interest is in this form's box 1."
    ),
    "tax.us.2025.f1098e.no-qtp-earnings-used": "No qualified-tuition-program earnings paid this form's interest.",
}
_SLI_RECORDED_NAME = {
    _SLI_INCLUSION_FACT_TYPE: "The inclusion answer",
    _SLI_INCLUSION_UNRESOLVED: "The inclusion answer",
    _SLI_DENIED: "The denial",
    _SLI_WITHDRAWN: "The withdrawal",
    _SLI_SCOPE_UNRESOLVED: "The inclusion answer",
    _SLI_FINANCING_FACT_TYPE: "The financing answer",
    _SLI_FINANCING_UNRESOLVED: "The financing answer",
    _SLI_FINANCING_DENIED: "The financing answer",
    _SLI_FINANCING_WITHDRAWN: "The financing answer",
    _SLI_LOAN_FACT_TYPE: "The loan-cost answer",
    _SLI_ENROLL_FACT_TYPE: "The enrollment answer",
}
_SLI_PLAIN_RESPONSE = {
    "yes": "yes",
    "no": "no",
    "cannot-tell": "cannot tell",
    "sli.financing.affirmed": "affirmed",
    "sli.financing.denied": "denied",
    "sli.financing.withdrawn": "withdrawn",
    "sli.financing.unresolved": "unresolved",
    "sli.statement-inclusion.affirmed": "affirmed",
    "sli.statement-inclusion.denied": "denied",
    "sli.statement-inclusion.withdrawn": "withdrawn",
    "sli.statement-inclusion.unresolved": "unresolved",
    "sli.statement-inclusion.scope-unresolved": "unresolved about which loan",
}
