"""The Form 1099-B box 7 loss reason on the current core.

A statement answered yes to box 7 ("loss is not allowed") with a sale at a
loss blocks Schedule D line 16, and the lines that read it, with one
sentence per named statement. Every sale family's box 7 loss check carries
that sentence (fast). Four returns run once each through the coordinator and
the saved model (live): one loss on lines 16, 21 and 7a; two statements at
a loss in two families, named in entry order; and the two controls that
publish line 16 (box 7 yes on a gain, box 7 no on a loss).

The returns are built on the current core with the sale audit harness. The
finish never answers a statement's box 7 for it, so each answer here is the
scenario's own. Synthetic ``demo.*`` data only.
"""

from __future__ import annotations

from functools import cache
from typing import Any

import pytest

from packages.tax.loader import box7_loss_check_ids, box7_loss_reason_group
from tests import core_v1
from tools import recorded_replay as rr

P = "tax.us.2025."
LINE16 = "line-sch-d-16"
BOX7 = P + "f1099b.statement-box7-loss-not-allowed"
REPORTED = P + "f1099b.statement-box4-withholding-reported"
SLUGS = ("covered-st", "covered-lt", "covered-w-st", "covered-w-lt",
         "noncovered-st", "noncovered-lt", "code-b-st", "code-b-lt")
WORDING = (
    "You answered yes to box 7 for each named statement, and each has a sale at a loss. "
    "Box 7 marks a sale whose loss is not allowed. This app cannot yet work out Schedule D line 16 "
    "when a statement with box 7 checked has a sale at a loss, so line 16 and the lines that use it "
    "are not worked out. If no sale on a named statement has box 7 checked, change your box 7 answer "
    "for it to no."
)
Acts = list[dict[str, Any]]
# (tag, harness kind, term, proceeds, basis)
Sale = tuple[str, str, str, int, int]


def test_every_family_box7_loss_check_carries_the_wording() -> None:
    expected = {P + f"rule.f1099b.{slug}-txn.box7-loss-check" for slug in SLUGS}
    assert set(box7_loss_check_ids()) == expected
    for slug in SLUGS:
        assert core_v1.load_content(f"rule.f1099b.{slug}-txn.box7-loss-check.json")["wording"] == WORDING, slug


def _statement_answer(h: Any, acts: Acts, fact: str, tag: str, value: str) -> None:
    if fact not in h._adopted(acts):
        bundle = h.bundle_for(fact, h.CONTENT)
        assert bundle is not None
        h._add(acts, "bundle-adoption", {"bundle": bundle})
    fact_id = h.fact_id_for(fact, (("statement", f"demo.sfa.{tag}.statement"), ("tax-year", h.YEAR)))
    h._add(acts, "assertion", {"finding": h._attested(f"demo.b7w.{fact.rsplit('.', 1)[1]}.{tag}", fact_id, value)})


def _start(sales: tuple[Sale, ...], box7: dict[str, str]) -> Acts:
    h = rr._get_harness()
    acts: Acts = h.opened()
    for tag, kind, term, proceeds, basis in sales:
        acts = h.sale(acts, kind, term, tag=tag, proceeds=proceeds, basis=basis)
    answers = h.honest({sale[1] for sale in sales}, loss=any(sale[3] < sale[4] for sale in sales))
    answers.update(h.honest_exception1(acts))
    acts = h.answer(acts, **{key: value for key, value in answers.items() if value is not None})
    for tag, *_ in sales:
        _statement_answer(h, acts, BOX7, tag, box7[tag])
        _statement_answer(h, acts, REPORTED, tag, "no")
    for act in acts:
        if act["kind"] == "entity-introduced":
            entity = act["payload"]["entity"]
            for name in ("statement", "broker"):
                if entity["id"].endswith(f".{name}"):
                    entity["label"] = f"demo {name} {entity['id'].split('.')[-2].upper()}"
    return list(h.renumber(acts))


CASES: dict[str, tuple[tuple[Sale, ...], dict[str, str]]] = {
    "one_loss": ((("s", "covered", "st", 1000, 2000),), {"s": "yes"}),
    "two_statements_two_families": (
        (("a", "covered", "st", 1000, 2000), ("b", "noncovered", "lt", 1000, 1500)), {"a": "yes", "b": "yes"}),
    "yes_gain": ((("s", "covered", "st", 2000, 1000),), {"s": "yes"}),
    "no_loss": ((("s", "covered", "st", 1000, 2000),), {"s": "no"}),
}


@cache
def _saved(case: str) -> dict[str, Any]:
    saved = rr.saved_output(core_v1.PACKAGE_VERSION, _start(*CASES[case]), f"demo.b7w.{case}")
    assert saved["outcome"] == "success", saved
    return dict(saved)


def _resolved(case: str, section_id: str = LINE16) -> dict[str, Any]:
    resolved, = (s["resolved"] for s in _saved(case)["model"]["sections"] if s["id"] == section_id)
    return dict(resolved)


def _loss_reason(name: str) -> dict[str, Any]:
    group = box7_loss_reason_group(
        "tax.us.2025.package.core-calculations", core_v1.PACKAGE_VERSION, box7_loss_check_ids()[0])
    return {"sentence": WORDING, "statementLabel": {"statement": f"demo statement {name}", "taxYear": "2025"},
            "box7LossGroup": group}


@pytest.mark.live
@pytest.mark.parametrize("case,section,names", [
    ("one_loss", LINE16, ("S",)),
    ("one_loss", "line-21", ("S",)),
    ("one_loss", "line-7a", ("S",)),
    ("two_statements_two_families", LINE16, ("A", "B")),
])
def test_a_box7_loss_names_each_statement(case: str, section: str, names: tuple[str, ...]) -> None:
    resolved = _resolved(case, section)
    assert resolved["disposition"] == "blocked"
    if section == LINE16:
        assert resolved["activeCodes"] == ["DEPENDENCY_ABSENT"]
    reasons = resolved.get("reasons", [])
    assert [reason for reason in reasons if reason.get("sentence") == WORDING] == [
        _loss_reason(name) for name in names
    ]
    assert not resolved.get("questionRefs")


@pytest.mark.live
@pytest.mark.parametrize("case,value", [("yes_gain", 1000), ("no_loss", -1000)])
def test_line16_publishes_without_a_box7_loss(case: str, value: int) -> None:
    resolved = _resolved(case)
    assert (resolved["disposition"], resolved["value"]) == ("published_value", value)
    assert WORDING not in {reason.get("sentence") for reason in resolved.get("reasons", [])}
