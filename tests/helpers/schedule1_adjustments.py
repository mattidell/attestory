"""The Schedule 1 adjustments a person records: eight amounts and four yes/no answers."""

from __future__ import annotations

P = "tax.us.2025."
AMOUNTS = tuple(P + "schedule1-adjustments." + name for name in (
    "educator-expenses", "reservist-artist-official-expenses", "hsa-deduction", "armed-forces-moving-expenses",
    "early-withdrawal-penalty", "ira-deduction", "archer-msa-deduction", "other-adjustments",
))
ABSENCES = tuple(P + "schedule1-adjustments-scope." + name for name in (
    "no-line15-deductible-se", "no-line16-se-retirement", "no-line17-se-health", "no-line19-alimony-paid",
))
# What each one records when the person has no adjustments.
NONE: dict[str, int | str] = {**dict.fromkeys(AMOUNTS, 0), **dict.fromkeys(ABSENCES, "yes")}
# Everything but the student loan interest deduction, as line 26 and both worksheets read it.
TOTAL = P + "schedule1.adjustments-except-student-loan-interest"
