"""Small Form 1098 workspaces for durable recorder and review tests."""

from __future__ import annotations

from packages.kernel.act_log import ActLog
from tests import core_v1
from tests.helpers.return_act_builders import (
    SCOPE_KEY, _add, _assert, _close, _introduce, _transition,
)


def append_minimal_f1098_seed(
    log: ActLog, *, filing_status: str = "single", second_interest: float | None = None,
) -> None:
    """Leave answer and borrowing bundle adoption to the production recorders."""
    acts: list[dict[str, object]] = []
    for name in ("core_calculations.bundle.v4.json", "f1098.bundle.json"):
        _add(acts, "bundle-adoption", {"bundle": core_v1.load_content(name)})
    _assert(acts, "demo.mortgage.status", "tax.us.2025.filing-status", (), filing_status)

    family = "tax.us.2025.f1098"
    version = core_v1.member_version(family)
    horizon = "demo.f1098.h0"
    _add(acts, "horizon-genesis", {
        "family": {"id": family, "version": version},
        "scope": dict(SCOPE_KEY), "horizon_id": horizon,
    })
    for index, (suffix, interest) in enumerate((("a", 20000.0), ("b", second_interest))):
        if interest is None:
            continue
        payer = f"demo.f1098.lender.{suffix}"
        statement = f"demo.f1098.stmt.{suffix}"
        _introduce(acts, payer, "tax.us.mortgage-lender")
        _introduce(acts, statement, "tax.us.1098-statement")
        keys = (("payer", payer), ("statement", statement))
        horizon = _transition(
            acts, (family, version), horizon, f"demo.f1098.h{index + 1}",
            f"demo.f1098.box1.{index}", f"{family}.box1-mortgage-interest", keys, interest,
        )
        for box, value in (
            ("box2-outstanding-principal", 200000.0),
            ("box3-origination-date", "2020-06-01"),
            ("box4-overpaid-refund", 0.0),
            ("box5-mortgage-insurance", 0.0),
            ("box6-points", 0.0),
            ("box9-number-of-properties", 1.0),
            ("box11-other", 0.0),
        ):
            _assert(acts, f"demo.f1098.{box}.{index}", f"{family}.{box}", keys, value)
    _close(acts, f"{family}.source-closure", horizon, "demo.f1098.closure")
    log.append_batch(acts, expected_revision=0)
