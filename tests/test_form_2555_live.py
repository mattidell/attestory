"""Income earned abroad and left out on Form 2555, for 2025. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

NOT_FILED, NO_AMOUNT = "income-exclusions.no-form-2555", "ctc.sch8812.no-form-2555-line45-or-line50-amount"
ASKS = "Were both Form 2555 amounts absent"
TOLD = "You said Form 2555 leaves out income you or your spouse earned abroad."
INCOME = ("schedule1.line-9", "form1040.line-8", "form1040.line-9", "form1040.line-11a", "form1040.line-16",
          "form1040.line-24", "form1040.line-27a")


def _run(answers: dict[str, Any]) -> dict[str, dict[str, Any]]:
    r = Return()
    _wages(r, 60000, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}


@pytest.mark.parametrize(("answers", "said"), [
    ({NOT_FILED: "no"}, ASKS),
    ({NOT_FILED: "no", NO_AMOUNT: "no"}, TOLD),
    ({NO_AMOUNT: "no"}, TOLD),
], ids=["filed", "filed-with-an-amount", "only-the-amount"])
def test_income_and_everything_after_it_waits(answers: dict[str, str], said: str) -> None:
    lines = _run(answers)
    for line in INCOME:
        assert lines[line]["disposition"] == "blocked" and said in str(lines[line]), line
    assert lines["form1040.line-1z"]["value"] == 60000


@pytest.mark.parametrize("answers", [{NOT_FILED: "yes"}, {NOT_FILED: "no", NO_AMOUNT: "yes"}, {NO_AMOUNT: "yes"}],
                         ids=["not-filed", "filed-with-no-amount", "no-amount"])
def test_nothing_left_out_changes_nothing(answers: dict[str, str]) -> None:
    lines, plain = _run(answers), _run({})
    assert [lines[line].get("value") for line in INCOME] == [plain[line].get("value") for line in INCOME]


def test_answers_that_disagree_say_so() -> None:
    line = _run({NOT_FILED: "yes", NO_AMOUNT: "no"})["form1040.line-9"]
    assert line["disposition"] == "blocked" and "can't all be right" in str(line)
