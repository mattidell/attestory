"""Current Form 1099-K box 4 coverage on the withholding surface."""

from collections import Counter
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from packages.kernel.facts import Fact
from packages.tax import core

BOX1A = "tax.us.2025.f1099k.box1a-gross-amount"
LEGACY_BOX4 = "tax.us.2025.f1099k.box4-federal-withholding"
BOX4 = "tax.us.2025.f1099k.box4-withholding"
FAMILY = "tax.us.2025.f1099k.b4"
CLOSURE = FAMILY + ".source-closure"
READINESS = "tax.us.2025.f1099k.box4-amounts-ready"
AMOUNT_NEEDED = "tax.us.2025.f1099k.box4-amount-needed"
STATEMENT_UNMATCHED = "tax.us.2025.f1099k.box4-statement-unmatched"
# The rules that ask about box 4, one statement at a time. The second waits only for a blank one it can't assume.
KNOWN = "tax.us.2025.f1099k.box4-known"
BOX4_RULES = frozenset({"tax.us.2025.rule.f1099k-box4-amounts-ready", "tax.us.2025.rule.f1099k.box4-known"})
QUESTION_MARKERS = {BOX4: AMOUNT_NEEDED, BOX1A: STATEMENT_UNMATCHED}

CORE = core.CORE
CORES = frozenset({CORE})


def valid_amount(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0:
        return False
    exponent = amount.as_tuple().exponent
    assert isinstance(exponent, int)  # finite Decimal
    return exponent >= -2 or not any(amount.as_tuple().digits[exponent + 2:])


def display_amount(value: int | float) -> str:
    """Display cents, preserving any extra precision on a legacy finding."""
    amount = Decimal(str(value))
    return f"${amount:,.2f}" if valid_amount(value) else f"${amount:,f}"


def coverage_issues(
    current_findings: Iterable[Mapping[str, Any]],
    facts: Mapping[str, Fact],
    *, blanks: bool = True,
) -> list[tuple[str, str, tuple[tuple[str, str], ...]]]:
    """Return the question marker, source finding and full identity of each gap.

    A statement with nothing recorded for box 4 is a gap. Without ``blanks`` it is one only
    when two payers share the statement, because a rule pairs box 4 by the statement alone.
    """
    rows: dict[str, dict[tuple[tuple[str, str], ...], str]] = {
        fact_type: {} for fact_type in (BOX1A, LEGACY_BOX4, BOX4)
    }
    readable: set[tuple[tuple[str, str], ...]] = set()
    for finding in current_findings:
        fact = facts.get(finding.get("fact_id", ""))
        if fact is not None and fact.fact_type_id in rows:
            rows[fact.fact_type_id][fact.keys] = finding["id"]
            if fact.fact_type_id == BOX4 and valid_amount(finding.get("value")):
                readable.add(fact.keys)
    statements, legacy, answers = rows[BOX1A], rows[LEGACY_BOX4], rows[BOX4]
    payers = Counter(dict(keys).get("statement") for keys in statements)
    gaps = [
        (AMOUNT_NEEDED, finding_id, keys)
        for keys, finding_id in statements.items()
        if (keys not in readable or keys in legacy) and (
            blanks or keys in legacy or keys in answers or payers[dict(keys).get("statement")] > 1)
    ]
    for keys, finding_id in (legacy | answers).items():
        if keys not in statements:
            gaps.append((STATEMENT_UNMATCHED, finding_id, keys))
    return sorted(gaps)
