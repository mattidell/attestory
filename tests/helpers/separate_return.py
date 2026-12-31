"""The question every separate return is asked, answered the way that leaves the return as recorded."""

from __future__ import annotations

from typing import Any

DIVIDED = "income.divided-under-community-property-law"


def nothing_divided(r: Any, status: str) -> None:
    """On a separate return, no income is divided with the spouse under community property law."""
    if status == "married_filing_separately":
        r.answer(DIVIDED, "no")
