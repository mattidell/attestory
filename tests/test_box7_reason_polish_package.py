"""The box 7 loss checks share one group key: the declared check ids, joined.

Core v1 stamps that key for every check. A rule that is not one of those
checks gets none. Version and package no longer gate the key: the squash
left one core, and ``box7_loss_reason_group`` keys off the check id alone.
"""

from packages.tax.loader import (
    box7_loss_check_ids,
    box7_loss_reason_group,
)


CORE = "tax.us.2025.package.core-calculations"
SLUGS = (
    "covered-st", "covered-lt", "covered-w-st", "covered-w-lt",
    "noncovered-st", "noncovered-lt", "code-b-st", "code-b-lt",
)


def test_group_key_is_the_declared_checks() -> None:
    checks = box7_loss_check_ids()
    assert checks == tuple(f"tax.us.2025.rule.f1099b.{slug}-txn.box7-loss-check" for slug in SLUGS)
    key = "|".join(checks)
    for check in checks:
        assert box7_loss_reason_group(CORE, "v1", check) == key
    assert box7_loss_reason_group(CORE, "v1", "tax.us.2025.rule.schedule-d-line16") is None
