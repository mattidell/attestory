"""Compare every existing publication on v119 and v120 after sale migration."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import json
from os import devnull
from typing import Any

from census import presence
from packages.tax.f1099k_box4 import CLOSURE, FAMILY
from packages.tax.loader import TAX_CONTENT_DIR
from tests.test_refund_or_amount_owed_track1 import _act, _attested
from tools import recorded_replay as rr
from tools.sale_amounts_migration import migrate_recorded_acts

NEW_SYMBOLS = {
    "tax.us.2025.f1099k.box4-amounts-ready",
    "tax.us.2025.f1099k.b4-withholding-subtotal",
}


def confirm_empty(acts: rr.Acts) -> rr.Acts:
    """Supply a synthetic closed-empty answer only after the census proves absence."""
    if any(presence(acts)):
        raise ValueError("Form 1099-K history present")
    horizon = "demo.f1099k-box4.replay.empty"
    bundle = json.loads((TAX_CONTENT_DIR / "f1099k-box4.bundle.json").read_text())
    additions = [
        _act(0, "bundle-adoption", {"bundle": bundle}),
        _act(1, "horizon-genesis", {
            "family": {"id": FAMILY, "version": "v1"},
            "scope": {"tax-year": "2025", "subject": "demo.primary"},
            "horizon_id": horizon,
        }),
        _act(2, "assertion", {"finding": _attested(
            "demo.f1099k-box4.replay.closure", f"{CLOSURE}|family-horizon={horizon},tax-year=2025", True,
        )}),
    ]
    for index, act in enumerate(additions):
        act["act_id"] = f"demo.f1099k-box4.replay.{index}"
    return [*acts, *additions]


def compare_values(before: dict[str, Any], after: dict[str, Any]) -> tuple[int, int]:
    """Compare existing symbols and displayed values, allowing only the two new publications."""
    def by_symbol(saved: dict[str, Any]) -> dict[str, Any]:
        result = {row["symbol"]: row for row in saved["findings"].values()}
        if len(result) != len(saved["findings"]):
            raise ValueError("ambiguous publication symbols")
        return result

    old, new = by_symbol(before), by_symbol(after)
    if new.keys() - NEW_SYMBOLS != old.keys() or not NEW_SYMBOLS <= new.keys():
        raise ValueError("publication coverage changed")
    ids = {row["id"]: new[symbol]["id"] for symbol, row in old.items()}

    def translate(value: Any) -> Any:
        if isinstance(value, str):
            return ids.get(value, value)
        if isinstance(value, list):
            return [translate(item) for item in value]
        if isinstance(value, dict):
            return {ids.get(key, key): translate(item) for key, item in value.items()}
        return value

    if any(translate(row["value"]) != new[symbol]["value"] for symbol, row in old.items()):
        raise ValueError("publication value changed")

    def displayed(saved: dict[str, Any]) -> dict[str, Any]:
        return {section["id"]: section["resolved"].get("value") for section in saved["model"]["sections"]}

    old_display, new_display = displayed(before), displayed(after)
    if translate(old_display) != new_display:
        raise ValueError("displayed value changed")
    return len(old), sum(value is not None for value in old_display.values())


class Compare:
    def __call__(self, _key: str, acts: rr.Acts, cores: tuple[rr.ReplayCore, ...]) -> tuple[str, int, int]:
        if any(presence(acts)):
            return "with 1099-K", 0, 0
        try:
            migrated = migrate_recorded_acts(acts)
        except Exception:
            return "migration error", 0, 0
        try:
            before = rr.saved_output(cores[0], migrated, "demo.f1099k-box4.replay", capture_publications=True)
            after = rr.saved_output(cores[1], confirm_empty(migrated), "demo.f1099k-box4.replay",
                                    capture_publications=True)
            if before["outcome"] != "success" or after["outcome"] != "success":
                return f"coordinator {before['outcome']}/{after['outcome']}", 0, 0
            publications, displayed = compare_values(before, after)
            return "equal", publications, displayed
        except ValueError as exc:
            return str(exc) if str(exc) in {
                "ambiguous publication symbols", "publication coverage changed",
                "publication value changed", "displayed value changed",
            } else "comparison error", 0, 0
        except Exception:
            return "comparison error", 0, 0


def main() -> None:
    cores = tuple(rr.resolve_core(version) for version in ("v119", "v120"))
    with open(devnull, "w") as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
        try:
            lists = [(str(index), acts) for index, (_, acts) in enumerate(rr.recorded_lists())]
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(rr.replay, lists[shard::4], cores, Compare(), workers=2)
                           for shard in range(4)]
                results = {key: row for future in futures for key, row in future.result().items()}
        except Exception:
            raise RuntimeError("Could not collect replay counts") from None
    rows = list(results.values())
    failures = [key for key, row in results.items() if row[0] not in {"equal", "migration error"}]
    print(json.dumps({
        "cores": ["v119", "v120"],
        "lists": len(rows),
        "outcomes": dict(Counter(row[0] for row in rows)),
        "publication_values": sum(row[1] for row in rows),
        "displayed_values": sum(row[2] for row in rows),
        "uncompared_ids": sorted(failures, key=int),
    }, indent=2, sort_keys=True))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
