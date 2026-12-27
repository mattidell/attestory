"""Which answers an attachment's branches ask for: only those of branches that apply, in any order.

Demo symbols only.
"""

from __future__ import annotations

from itertools import permutations
from types import SimpleNamespace
from typing import Any, cast

import pytest

from packages.derivation.runner_parts.attachment_steps import attachment_completeness

Json = dict[str, Any]


def _answer(symbol: str) -> Json:
    return {"symbol": symbol, "check": "presence", "fact_type": {"id": symbol, "version": "v1"}}


def _branch(symbol: str, equals: str, *adds: str, names: str | None = None) -> Json:
    branch: Json = {"when_answer": {"symbol": symbol, "equals": equals}, "adds_required": [_answer(add) for add in adds]}
    return branch | ({"names_obligations": [{"code": names, "label": "Demo duty"}]} if names else {})


def _complete(branches: list[Json], answers: dict[str, str], *required: str) -> tuple[set[str], list[str], list[str]]:
    """The answers used, the ones missing, and the duties named."""
    missing: list[str] = []
    state = SimpleNamespace(
        symbols=answers, _symbol_pin_entry=lambda symbol: {"id": symbol},
        _attachment_block=lambda rule_id, code, names, pins: missing.extend(names),
    )
    rule = {"id": "demo.rule.attachment", "completeness": {
        "required_answers": [_answer(symbol) for symbol in required], "branch_requirements": branches}}
    used, _, named, _ = attachment_completeness(cast(Any, state), rule, [])
    return set(used), missing, [duty["code"] for duty in named]


CHAIN = [_branch("demo.account", "yes", "demo.report"), _branch("demo.report", "yes", "demo.country", names="REPORT"),
         _branch("demo.country", "other", "demo.name")]


@pytest.mark.parametrize("branches", [list(order) for order in permutations(CHAIN)])
@pytest.mark.parametrize(("answers", "expected"), [
    ({"demo.account": "no"}, ({"demo.account"}, [], [])),
    ({"demo.account": "no", "demo.report": "yes", "demo.country": "other"}, ({"demo.account"}, [], [])),
    ({"demo.account": "yes"}, (set(), ["demo.report"], [])),
    ({"demo.account": "yes", "demo.report": "no", "demo.country": "ca"}, ({"demo.account", "demo.report"}, [], [])),
    ({"demo.account": "yes", "demo.report": "yes"}, (set(), ["demo.country"], [])),
    ({"demo.account": "yes", "demo.report": "yes", "demo.country": "other", "demo.name": "Demoland"},
     ({"demo.account", "demo.report", "demo.country", "demo.name"}, [], ["REPORT"])),
])
def test_a_chain_of_branches_opens_one_after_another_in_any_order(
    branches: list[Json], answers: dict[str, str], expected: tuple[set[str], list[str], list[str]],
) -> None:
    assert _complete(branches, answers, "demo.account") == expected


def test_an_answer_required_outright_opens_its_branches_even_if_one_adds_it() -> None:
    branches = [_branch("demo.form", "yes", "demo.form"), _branch("demo.form", "no", "demo.adjustments")]
    assert _complete(branches, {"demo.form": "no"}, "demo.form") == (set(), ["demo.adjustments"], [])


def test_an_answer_nothing_asks_for_still_opens_its_branch() -> None:
    assert _complete([_branch("demo.extra", "yes", "demo.more")], {"demo.form": "yes", "demo.extra": "yes"}, "demo.form")[1] == [
        "demo.more"]
