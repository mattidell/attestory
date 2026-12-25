"""Schedule 1 Part II absence succession — T0-1 predecessor and successor ids.

The predecessor ids are what remains of the milestone's thirteen. The other
nine asked whether an adjustment is absent, and the person now enters its
amount instead. The successor ids are the Schedule-1-native replacements. This
module is the shared table for package admission, content generation, and
tests. It is not a lattice mechanism and not an individuation map.
"""

from __future__ import annotations

PREDECESSOR_PREFIX = "tax.us.2025.ss-benefits-scope."
SUCCESSOR_PREFIX = "tax.us.2025.schedule1-adjustments-scope."

# T0-1 table, in the charter's numbered order.
PREDECESSOR_TOKENS: tuple[str, ...] = (
    "no-sch1-line15-deductible-se",
    "no-sch1-line16-se-retirement",
    "no-sch1-line17-se-health",
    "no-sch1-line19-alimony-paid",
)

SUCCESSOR_TOKENS: tuple[str, ...] = (
    "no-line15-deductible-se",
    "no-line16-se-retirement",
    "no-line17-se-health",
    "no-line19-alimony-paid",
)

SUCCESSOR_TITLES: tuple[str, ...] = (
    "Schedule 1 line 15 deductible part of self-employment tax is not present for tax year 2025. Contributed categorical assertion, domain {yes, no}, no default. yes asserts the named class is absent; no asserts it is present.",
    "Schedule 1 line 16 self-employed SEP, SIMPLE, and qualified plans is not present for tax year 2025. Contributed categorical assertion, domain {yes, no}, no default. yes asserts the named class is absent; no asserts it is present.",
    "Schedule 1 line 17 self-employed health insurance deduction is not present for tax year 2025. Contributed categorical assertion, domain {yes, no}, no default. yes asserts the named class is absent; no asserts it is present.",
    "Schedule 1 line 19 alimony paid is not present for tax year 2025. Contributed categorical assertion, domain {yes, no}, no default. yes asserts the named class is absent; no asserts it is present.",
)

PREDECESSOR_IDS: tuple[str, ...] = tuple(PREDECESSOR_PREFIX + token for token in PREDECESSOR_TOKENS)
SUCCESSOR_IDS: tuple[str, ...] = tuple(SUCCESSOR_PREFIX + token for token in SUCCESSOR_TOKENS)
PAIRS: tuple[tuple[str, str], ...] = tuple(zip(PREDECESSOR_IDS, SUCCESSOR_IDS, strict=True))

MIGRATION_ID = "tax.us.2025.schedule1-adjustments-scope.succession"
MIGRATION_VERSION = "v1"
SUCCESSOR_BUNDLE_ID = "tax.us.2025.schedule1-adjustments-scope.vocabulary"
SUCCESSOR_BUNDLE_VERSION = "v1"

NO_RRB_ID = "tax.us.2025.ss-benefits-scope.no-rrb-or-foreign-social-benefit"

# The other ss-benefits-scope members that are not this migration's
# predecessors (T0-1 / T0-2). Including any of them in a predecessor list
# is rejected by package admission for this succession.
NON_SCHEDULE1_SCOPE_IDS: tuple[str, ...] = (
    "tax.us.2025.ss-benefits-scope.no-unsupported-line1-entries",
    "tax.us.2025.ss-benefits-scope.no-pension-annuity-line5b",
    "tax.us.2025.ss-benefits-scope.no-traditional-ira-deduction",
    "tax.us.2025.ss-benefits-scope.no-form-8815",
    "tax.us.2025.ss-benefits-scope.no-excluded-adoption-benefits",
    "tax.us.2025.ss-benefits-scope.no-lump-sum-election",
    NO_RRB_ID,
)

LINE21_STANDIN_ID = "tax.us.2025.schedule1-adjustments-scope.line21-student-loan-interest-standin"
