"""The Schedule 1 adjustments a person records: amounts and one yes/no answer."""

from __future__ import annotations

P = "tax.us.2025."
AMOUNTS = tuple(P + "schedule1-adjustments." + name for name in (
    "educator-expenses", "reservist-artist-official-expenses", "hsa-deduction", "armed-forces-moving-expenses",
    "archer-msa-deduction", "other-adjustments",
)) + (P + "ira.taxpayer-contributions", P + "ira.spouse-contributions")
# Read only when an IRA deduction depends on them.
IRA_ANSWERS = (P + "ira.taxpayer-covered-at-work", P + "ira.spouse-covered-at-work")
IRA_BY_HAND = P + "ira.deduction-with-benefits"
ABSENCES = tuple(P + "schedule1-adjustments-scope." + name for name in ("no-line19-alimony-paid",))
# What each one records when the person has no adjustments.
NONE: dict[str, int | str] = {**dict.fromkeys(AMOUNTS, 0), **dict.fromkeys(ABSENCES, "yes")}
# Everything but the student loan interest deduction, as line 26 and both worksheets read it.
TOTAL = P + "schedule1.adjustments-except-student-loan-interest"
