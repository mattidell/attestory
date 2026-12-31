"""The four retired answers about Form 8949 sales settle the one that replaced them only for the sales they were about."""

from __future__ import annotations

import pytest

from tests.helpers.current_core_upgrade import sale_answer

ONLY_WASH, UNREPORTED, EITHER, ANY = (
    "no-other-form8949-adjustments", "noncovered-in-class", "form8949-in-class", "form8949-code-b-in-class")
WASH, BARE, OWN, WRONG = "f1099b.covered-w-st", "f1099b.noncovered-st", "f8949.no1099b-lt", "f1099b.code-b-lt"


@pytest.mark.parametrize(("said", "sold", "answer"), [
    ({ONLY_WASH: "yes"}, [WASH], "no"),
    ({UNREPORTED: "yes"}, [BARE], "no"),
    ({UNREPORTED: "yes"}, [WASH], None),
    ({UNREPORTED: "yes"}, [WASH, BARE], None),
    ({UNREPORTED: "yes"}, [WRONG], None),
    ({EITHER: "yes"}, [WASH, BARE, OWN], "no"),
    ({EITHER: "yes"}, [WRONG], None),
    ({EITHER: "yes", ANY: "no"}, [OWN], None),
    ({EITHER: "no", ANY: "yes"}, [WRONG], "no"),
    ({UNREPORTED: "yes", EITHER: "no"}, [BARE, OWN], "yes"),
    ({ONLY_WASH: "no"}, [BARE], None),
])
def test_a_retired_answer_settles_only_the_sales_it_was_about(said: dict[str, str], sold: list[str], answer: str | None) -> None:
    found = [{"fact_id": f"tax.us.2025.schedule-d-boundary.{fact}|tax-year=2025", "value": value} for fact, value in said.items()]
    found += [{"fact_id": f"tax.us.2025.{family}-txn|sale=demo.sale", "value": "demo"} for family in sold]
    assert sale_answer([{"payload": {"finding": finding}} for finding in found]) == answer
