"""Stage 2B-3c: mortgage effective answers and Form 1098 scope on layered rules.

Runs the case grid through ``tests/helpers/mortgage_slice.py``, which executes
both the forward and reference runners and asserts byte-identical publications.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import core_v1
from tests.helpers.mortgage_slice import run_mortgage_slice
from tests.helpers.return_act_builders import (
    SCOPE_KEY,
    _add,
    _assert,
    _close,
    _introduce,
    _transition,
)

USER = "demo.user.filer-1"
AT = "2026-01-01T00:00:00Z"
LENDER = "demo.f1098.lender.a"
STATEMENT = "demo.f1098.stmt.a"
BORROWING = "demo.mortgage.borrowing.a"
STMT_KEYS = (("payer", LENDER), ("statement", STATEMENT))
BORROWING_KEYS = (("borrowing", BORROWING),)
INCLUSION_KEYS = (("borrowing", BORROWING), ("payer", LENDER), ("statement", STATEMENT))

POSTURE_ORDINARY = "tax.us.2025.posture.ordinary-defaults"
POSTURE_SOURCE = "tax.us.2025.posture.source-completeness"
NO_MORTGAGE_STATEMENT = "tax.us.2025.f1098-scope.no-mortgage-statement"
MORTGAGE_SCOPE_SYMBOL = "tax.us.2025.f1098-scope.mortgage-statement-effective"
MORTGAGE_SCOPE_RULE = "tax.us.2025.rule.f1098-scope.mortgage-statement-effective"

# (rule_id, published_symbol, shared_fact, local_fact, default_value, alt_value)
EFFECTIVE_SPECS: tuple[tuple[str, str, str, str, str | None, str], ...] = (
    (
        "tax.us.2025.rule.owes-the-loan-effective-answer",
        "tax.us.2025.f1098.effective-owes-the-loan",
        "tax.us.2025.mortgage.shared-owes-the-loan",
        "tax.us.2025.f1098.owes-the-loan",
        "yes",
        "no",
    ),
    (
        "tax.us.2025.rule.no-one-else-owes-it-effective-answer",
        "tax.us.2025.f1098.effective-no-one-else-owes-it",
        "tax.us.2025.mortgage.shared-no-one-else-owes-it",
        "tax.us.2025.f1098.no-one-else-owes-it",
        "yes",
        "no",
    ),
    (
        "tax.us.2025.rule.this-is-the-original-loan-effective-answer",
        "tax.us.2025.f1098.effective-original-loan",
        "tax.us.2025.mortgage.shared-original-loan",
        "tax.us.2025.f1098.this-is-the-original-loan",
        "yes",
        "no",
    ),
    (
        "tax.us.2025.rule.mortgage-credit-certificate-received-effective-answer",
        "tax.us.2025.f1098.effective-credit-certificate",
        "tax.us.2025.mortgage.shared-credit-certificate",
        "tax.us.2025.f1098.mortgage-credit-certificate-received",
        "not-received",
        "received",
    ),
    (
        "tax.us.2025.rule.what-the-money-paid-for-effective-answer",
        "tax.us.2025.f1098.effective-proceeds-use",
        "tax.us.2025.mortgage.shared-proceeds-use",
        "tax.us.2025.f1098.what-the-money-paid-for",
        None,
        "other",
    ),
)


def _linked_borrowing_acts(
    *,
    local: dict[str, str] | None = None,
    shared: dict[str, str] | None = None,
    ordinary_posture: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    acts: list[dict[str, Any]] = []
    for name in (
        "core_calculations.bundle.v4.json",
        "f1098.bundle.json",
        "f1098-circumstances.bundle.v2.json",
        "mortgage-borrowing.bundle.json",
        "workspace-posture.bundle.json",
    ):
        _add(acts, "bundle-adoption", {"bundle": core_v1.load_content(name)})
    _assert(acts, "demo.filing-status", "tax.us.2025.filing-status", (), "single")
    family = "tax.us.2025.f1098"
    version = core_v1.member_version(family)
    horizon = "demo.f1098.h0"
    _add(acts, "horizon-genesis", {
        "family": {"id": family, "version": version},
        "scope": dict(SCOPE_KEY),
        "horizon_id": horizon,
    })
    _introduce(acts, LENDER, "tax.us.mortgage-lender")
    _introduce(acts, STATEMENT, "tax.us.1098-statement")
    _introduce(acts, BORROWING, "tax.us.mortgage-borrowing-reference")
    horizon = _transition(
        acts, (family, version), horizon, "demo.f1098.h1",
        "demo.f1098.box1.a", f"{family}.box1-mortgage-interest", STMT_KEYS, 18000.0,
    )
    _close(acts, f"{family}.source-closure", horizon, "demo.f1098.closure")
    _assert(acts, "demo.borrowing.cont", "tax.us.2025.mortgage.continuing-borrowing", BORROWING_KEYS, "yes")
    _add(acts, "assertion", {"finding": {
        "schema": "finding.v1",
        "id": "demo.borrowing.inc",
        "fact_id": (
            f"tax.us.2025.f1098.borrowing-inclusion"
            f"|payer={LENDER},statement={STATEMENT},tax-year=2025,borrowing={BORROWING}"
        ),
        "value": "affirmed",
        "basis": "attested",
        "evidence_ids": [],
    }})
    for index, (fact_type, value) in enumerate((local or {}).items()):
        _assert(acts, f"demo.local.{index}", fact_type, STMT_KEYS, value)
    for index, (fact_type, value) in enumerate((shared or {}).items()):
        _assert(acts, f"demo.shared.{index}", fact_type, BORROWING_KEYS, value)
    if ordinary_posture is not None:
        _assert(acts, "demo.posture.ordinary", POSTURE_ORDINARY, (), ordinary_posture)
    return acts


def _scope_acts(
    *,
    with_statement: bool = False,
    closed: bool = True,
    scope_answer: bool | None = None,
    ordinary_posture: dict[str, Any] | None = None,
    source_posture: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    acts: list[dict[str, Any]] = []
    for name in (
        "core_calculations.bundle.v4.json",
        "f1098.bundle.json",
        "f1098-scope.bundle.json",
        "workspace-posture.bundle.json",
    ):
        _add(acts, "bundle-adoption", {"bundle": core_v1.load_content(name)})
    _assert(acts, "demo.filing-status", "tax.us.2025.filing-status", (), "single")
    family = "tax.us.2025.f1098"
    version = core_v1.member_version(family)
    horizon = "demo.f1098.h0"
    _add(acts, "horizon-genesis", {
        "family": {"id": family, "version": version},
        "scope": dict(SCOPE_KEY),
        "horizon_id": horizon,
    })
    if with_statement:
        _introduce(acts, LENDER, "tax.us.mortgage-lender")
        _introduce(acts, STATEMENT, "tax.us.1098-statement")
        horizon = _transition(
            acts, (family, version), horizon, "demo.f1098.h1",
            "demo.f1098.box1.a", f"{family}.box1-mortgage-interest", STMT_KEYS, 18000.0,
        )
    if closed:
        _close(acts, f"{family}.source-closure", horizon, "demo.f1098.closure")
    if scope_answer is not None:
        _assert(acts, "demo.scope.answer", NO_MORTGAGE_STATEMENT, (), scope_answer)
    if ordinary_posture is not None:
        _assert(acts, "demo.posture.ordinary", POSTURE_ORDINARY, (), ordinary_posture)
    if source_posture is not None:
        _assert(acts, "demo.posture.source", POSTURE_SOURCE, (), source_posture)
    return acts


def _published_by_prefix(result: Any, symbol_prefix: str) -> dict[str, Any] | None:
    for pub in result.forward.publications:
        sym = str(pub.finding["symbol"])
        if sym == symbol_prefix or sym.startswith(symbol_prefix + "|"):
            return dict(pub.finding)
    return None


def _disposition_for(result: Any, rule_id: str) -> dict[str, Any]:
    rows = [row for row in result.forward.dispositions if row.get("artifact_id") == rule_id]
    assert len(rows) == 1, f"expected one disposition for {rule_id}, got {rows}"
    return dict(rows[0])


@pytest.mark.parametrize(
    ("rule_id", "symbol", "shared_fact", "local_fact", "default_value", "alt_value"),
    EFFECTIVE_SPECS,
    ids=[spec[0].rsplit(".", 1)[-1] for spec in EFFECTIVE_SPECS],
)
def test_five_effective_answers_agreement_disagreement_shortcut_child_and_posture(
    rule_id: str,
    symbol: str,
    shared_fact: str,
    local_fact: str,
    default_value: str | None,
    alt_value: str,
) -> None:
    qualifying = default_value or "bought-the-home"

    # 1. Local only (child only): level granular, provenance said, no posture pin.
    local_only = run_mortgage_slice(_linked_borrowing_acts(local={local_fact: alt_value}), "demo.local")
    finding = _published_by_prefix(local_only, symbol)
    assert finding is not None and finding["value"] == alt_value
    assert finding["resolution"]["level"] == "granular"
    assert "posture" not in finding["resolution"]

    # 2. Shared only (shortcut only): level shortcut, provenance said, no posture pin.
    shared_only = run_mortgage_slice(_linked_borrowing_acts(shared={shared_fact: alt_value}), "demo.shared")
    finding = _published_by_prefix(shared_only, symbol)
    assert finding is not None and finding["value"] == alt_value
    assert finding["resolution"]["level"] == "shortcut"
    assert "posture" not in finding["resolution"]

    # 3. Local and shared agree: publishes agreed value, level shortcut, both said.
    agree = run_mortgage_slice(
        _linked_borrowing_acts(local={local_fact: qualifying}, shared={shared_fact: qualifying}),
        "demo.agree",
    )
    finding = _published_by_prefix(agree, symbol)
    assert finding is not None and finding["value"] == qualifying
    assert finding["resolution"]["level"] == "shortcut"
    provenance = {item["source"]: item["provenance"] for item in finding["resolution"]["items"]}
    assert provenance == {shared_fact: "said", local_fact: "said"}

    # 4. Local and shared disagree: blocks LAYER_CONFLICT naming both sides.
    conflict = run_mortgage_slice(
        _linked_borrowing_acts(local={local_fact: qualifying}, shared={shared_fact: alt_value}),
        "demo.conflict",
    )
    assert _published_by_prefix(conflict, symbol) is None
    disp = _disposition_for(conflict, rule_id)
    assert disp["disposition"] == "blocked"
    assert disp["code"] == "LAYER_CONFLICT"
    assert disp["resolution"]["conflict"]["shortcut"]["source"] == shared_fact
    assert [c["source"] for c in disp["resolution"]["conflict"]["children"]] == [local_fact]

    # 5. Neither answered, posture off: blocks DEPENDENCY_ABSENT.
    posture_off = run_mortgage_slice(
        _linked_borrowing_acts(ordinary_posture={"default": "off", "overrides": []}),
        "demo.off",
    )
    assert _published_by_prefix(posture_off, symbol) is None
    disp = _disposition_for(posture_off, rule_id)
    assert disp["disposition"] == "blocked"
    assert disp["code"] == "DEPENDENCY_ABSENT"

    # 6. Neither answered, posture on for mortgage-interest:
    #    4 rules take standing_default; what-the-money-paid-for stays DEPENDENCY_ABSENT.
    posture_on = run_mortgage_slice(
        _linked_borrowing_acts(
            ordinary_posture={"default": "off", "overrides": [{"scope": "mortgage-interest", "value": "on"}]},
        ),
        "demo.on",
    )
    finding = _published_by_prefix(posture_on, symbol)
    if default_value is not None:
        assert finding is not None and finding["value"] == default_value
        assert finding["resolution"]["level"] == "standing_default"
        assert finding["resolution"]["posture"]["scope"] == "mortgage-interest"
        provenance = {item["source"]: item["provenance"] for item in finding["resolution"]["items"]}
        assert provenance[local_fact] == "assumed"
        assert any(pin["role"] == "input" and pin["id"] == "demo.posture.ordinary" for pin in finding["pins"])
    else:
        assert finding is None
        disp = _disposition_for(posture_on, rule_id)
        assert disp["disposition"] == "blocked"
        assert disp["code"] == "DEPENDENCY_ABSENT"

    # 7. Workspace on with mortgage-interest override off: blocks DEPENDENCY_ABSENT.
    override_off = run_mortgage_slice(
        _linked_borrowing_acts(
            ordinary_posture={"default": "on", "overrides": [{"scope": "mortgage-interest", "value": "off"}]},
        ),
        "demo.override-off",
    )
    assert _published_by_prefix(override_off, symbol) is None
    assert _disposition_for(override_off, rule_id)["code"] == "DEPENDENCY_ABSENT"


def test_cannot_tell_publishes_and_conflicts_against_decided_answer() -> None:
    local_ct = run_mortgage_slice(
        _linked_borrowing_acts(local={"tax.us.2025.f1098.owes-the-loan": "cannot-tell"}),
        "demo.ct.local",
    )
    finding = _published_by_prefix(local_ct, "tax.us.2025.f1098.effective-owes-the-loan")
    assert finding is not None and finding["value"] == "cannot-tell"

    disagree = run_mortgage_slice(
        _linked_borrowing_acts(
            local={"tax.us.2025.f1098.owes-the-loan": "cannot-tell"},
            shared={"tax.us.2025.mortgage.shared-owes-the-loan": "yes"},
        ),
        "demo.ct.conflict",
    )
    disp = _disposition_for(disagree, "tax.us.2025.rule.owes-the-loan-effective-answer")
    assert disp["disposition"] == "blocked"
    assert disp["code"] == "LAYER_CONFLICT"


def test_posture_on_with_proceeds_use_answers_effective_support_count() -> None:
    """With mortgage-interest posture on, supplying proceeds-use alone completes all five."""
    run = run_mortgage_slice(
        _linked_borrowing_acts(
            shared={"tax.us.2025.mortgage.shared-proceeds-use": "bought-the-home"},
            ordinary_posture={"default": "on", "overrides": []},
        ),
        "demo.support-count",
    )
    count = _published_by_prefix(run, "tax.us.2025.mortgage.effective-proceeds-support-count")
    assert count is not None and count["value"] == "1"


def test_mortgage_statement_effective_layered_paths() -> None:
    # 1. Closed empty, unanswered, posture off -> DEPENDENCY_ABSENT naming the node and the absent child.
    off = run_mortgage_slice(
        _scope_acts(with_statement=False, closed=True, ordinary_posture={"default": "off", "overrides": []}), "demo.scope.off")
    disp = _disposition_for(off, MORTGAGE_SCOPE_RULE)
    assert disp["disposition"] == "blocked"
    assert disp["code"] == "DEPENDENCY_ABSENT"
    assert disp["missing"] == [NO_MORTGAGE_STATEMENT, "tax.us.2025.f1098-scope.statement-recorded"]

    # 2. Closed empty, unanswered, posture on -> standing_default true, pins posture.
    on = run_mortgage_slice(
        _scope_acts(
            with_statement=False,
            closed=True,
            ordinary_posture={"default": "off", "overrides": [{"scope": "mortgage-interest", "value": "on"}]},
        ),
        "demo.scope.on",
    )
    finding = _published_by_prefix(on, MORTGAGE_SCOPE_SYMBOL)
    assert finding is not None and finding["value"] == "true"
    assert finding["resolution"]["level"] == "standing_default"
    assert finding["resolution"]["posture"]["scope"] == "mortgage-interest"
    assert any(pin["role"] == "input" and pin["id"] == "demo.posture.ordinary" for pin in finding["pins"])

    # 3. Closed with statement, unanswered, posture on -> granular false (proved, not assumed).
    proved = run_mortgage_slice(
        _scope_acts(
            with_statement=True,
            closed=True,
            ordinary_posture={"default": "on", "overrides": []},
        ),
        "demo.scope.proved",
    )
    finding = _published_by_prefix(proved, MORTGAGE_SCOPE_SYMBOL)
    assert finding is not None and finding["value"] == "false"
    assert finding["resolution"]["level"] == "granular"
    assert "posture" not in finding["resolution"]

    # 4. Closed with statement, explicit true -> LAYER_CONFLICT (Decision 5 regression).
    conflict = run_mortgage_slice(
        _scope_acts(with_statement=True, closed=True, scope_answer=True),
        "demo.scope.conflict",
    )
    disp = _disposition_for(conflict, MORTGAGE_SCOPE_RULE)
    assert disp["disposition"] == "blocked"
    assert disp["code"] == "LAYER_CONFLICT"
    assert disp["resolution"]["conflict"]["shortcut"]["source"] == NO_MORTGAGE_STATEMENT
    assert [c["source"] for c in disp["resolution"]["conflict"]["children"]] == [
        "tax.us.2025.f1098-scope.statement-recorded"
    ]

    # 5. Closed with statement, explicit false -> shortcut false, child recorded as derived.
    agreed = run_mortgage_slice(
        _scope_acts(with_statement=True, closed=True, scope_answer=False),
        "demo.scope.agreed",
    )
    finding = _published_by_prefix(agreed, MORTGAGE_SCOPE_SYMBOL)
    assert finding is not None and finding["value"] == "false"
    assert finding["resolution"]["level"] == "shortcut"

    # 6. Open family, unanswered -> SOURCE_SET_UNCLOSED.
    unclosed = run_mortgage_slice(
        _scope_acts(with_statement=False, closed=False, source_posture={"default": "off", "overrides": []}), "demo.scope.open")
    disp = _disposition_for(unclosed, MORTGAGE_SCOPE_RULE)
    assert disp["disposition"] == "blocked"
    assert disp["code"] == "SOURCE_SET_UNCLOSED"

    # 7. Both postures on, open empty family -> source-completeness closes family for
    #    statement-recorded and ordinary-defaults supplies true, pinning ordinary-defaults.
    both_on = run_mortgage_slice(
        _scope_acts(
            with_statement=False,
            closed=False,
            ordinary_posture={"default": "on", "overrides": []},
            source_posture={"default": "on", "overrides": []},
        ),
        "demo.scope.both-on",
    )
    finding = _published_by_prefix(both_on, MORTGAGE_SCOPE_SYMBOL)
    assert finding is not None and finding["value"] == "true"
    assert finding["resolution"]["level"] == "standing_default"
    assert any(pin["role"] == "input" and pin["id"] == "demo.posture.ordinary" for pin in finding["pins"])
    recorded_disp = _disposition_for(both_on, "tax.us.2025.rule.f1098-scope.statement-recorded")
    assert recorded_disp["disposition"] == "inapplicable"
    assert any(pin["role"] == "input" and pin["id"] == "demo.posture.source" for pin in recorded_disp["pins"])
