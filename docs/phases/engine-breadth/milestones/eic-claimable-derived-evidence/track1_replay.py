"""Track 1 full-surface replay: committed core v112 against committed core v113.

Evidence for the milestone plan's Track 1. Synthetic demo.* data only. Reuses
the design replay's cases, snapshots and provenance checks. The successor is
the committed core. Run from the repository root, with a system temporary
directory for inputs and parts:

    E=docs/phases/engine-breadth/milestones/eic-claimable-derived-evidence
    PYTHONPATH=. python3 $E/replay.py prepare <inputs>
    PYTHONPATH=. python3 $E/track1_replay.py shard <inputs>/input-N.json <part-N.json> --workers 3
    PYTHONPATH=. python3 $E/track1_replay.py compare <inputs> <part-0.json> ... [--capture]
    PYTHONPATH=. python3 $E/track1_replay.py controls

Migration failures are shared preparation failures: both sides record the same
error and neither core runs. A recorded list whose page moves fails the compare.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, cast

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
for entry in (str(REPO), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from tools import recorded_replay as rr  # noqa: E402
from tools.sale_amounts_migration import migrate_recorded_acts  # noqa: E402

_spec = importlib.util.spec_from_file_location("eic_claimable_p0_replay", HERE / "replay.py")
assert _spec is not None and _spec.loader is not None
p0: Any = importlib.util.module_from_spec(_spec)
sys.modules["eic_claimable_p0_replay"] = p0
_spec.loader.exec_module(p0)

# Snapshot loads another milestone directory that also names a scratch_core module.
_scratch_spec = importlib.util.spec_from_file_location("eic_claimable_scratch_core", HERE / "scratch_core.py")
assert _scratch_spec is not None and _scratch_spec.loader is not None
scratch_core = importlib.util.module_from_spec(_scratch_spec)
sys.modules["eic_claimable_scratch_core"] = scratch_core
_scratch_spec.loader.exec_module(scratch_core)

BASE, SUCCESSOR = "v112", "v113"
PINS = HERE / "track1-replay-pins.json"
CONTROLS = HERE / "track1-replay-controls.json"
UNCHANGED_CASE = "synthetic/single-explicit-eligible"
EFFECTIVE_RULE = p0.P + "rule.eic.not-claimable-as-dependent-effective"
PUBLISHED_RULES = (
    "rule.eic.line12a-proves-not-claimable.v1.json",
    "rule.eic.not-claimable-as-dependent-effective.v1.json",
    "rule.eic-answer.not-claimable-as-dependent.v5.json",
)
Json = dict[str, Any]


def committed_pair(key: str, acts: rr.Acts, cores: tuple[Any, Any]) -> tuple[Json, Json]:
    """Both committed cores. A migration error is recorded before either runs."""
    run_id = "demo.claimable." + p0.digest(key)[:20]
    try:
        migrated = migrate_recorded_acts(acts)
    except Exception as exc:  # noqa: BLE001 - the shared preparation failure is the result
        failure = {"outcome": "error", "error": "migration:" + type(exc).__name__, "message": str(exc)}
        return failure, failure
    left = rr.saved_output(cores[0], migrated, run_id)
    right = rr.saved_output(
        cores[1], migrated, run_id, capture_publications=key.startswith("synthetic/"),
    )
    return left, right


p0.run_pair = committed_pair


def compare(key: str, acts: rr.Acts, cores: tuple[Any, Any]) -> Json:
    return cast(Json, p0.compare(key, acts, cores))


def _results(parts: list[Path]) -> dict[str, Json]:
    results: dict[str, Json] = {}
    for part in parts:
        loaded = json.loads(part.read_bytes())
        rows = loaded.get("results", loaded)
        overlap = results.keys() & rows.keys()
        if overlap:
            raise ValueError(f"overlapping shards: {sorted(overlap)}")
        results.update(rows)
    return results


def unchanged_pages(results: dict[str, Json]) -> Json:
    """Report dispositions and provenance for pages that did not move."""
    reports: dict[str, Json] = {}
    provenance: dict[str, Json] = {}
    for key, row in sorted(results.items()):
        if row["fields"] or row["outcomes"] != ["success", "success"]:
            continue
        reports[key] = {name: info for name, info in row["surfaces"].items()
                        if name.startswith("row/") or name.startswith("report/")}
        if "provenance" in row:
            provenance[key] = row["provenance"]
    return {
        "lists": len(reports),
        "report_sha256": p0.digest(reports),
        "provenance_sha256": p0.digest(provenance),
    }


def summarize(inputs: Path, parts: list[Path], *, capture: bool) -> Json:
    results = _results(parts)
    pins = {
        "lists": len(results),
        "recorded": sum(not key.startswith("synthetic/") for key in results),
        "outcomes": dict(p0.Counter("/".join(row["outcomes"]) for row in results.values())),
        "classes": dict(p0.Counter(row["class"] for row in results.values())),
        "errors": {key: row["errors"][0] for key, row in sorted(results.items()) if row["errors"]},
        "page_moves": {key: {"fields": row["fields"], "questions": row["questions"]}
                       for key, row in sorted(results.items()) if row["fields"]},
        "synthetic": {key: {name: row[name] for name in ("line27a", "questions", "provenance")}
                      for key, row in sorted(results.items()) if key.startswith("synthetic/")},
        "surface_deltas": {
            "case_count": len(results),
            "sha256": p0.digest({key: row["surfaces"] for key, row in results.items()}),
            "counts": dict(sum((p0.Counter({kind: info["count"] for kind, info in row["surfaces"].items()})
                                for row in results.values()), p0.Counter())),
        },
        "unchanged_pages": unchanged_pages(results),
    }
    # The design replay's checks: shared errors, no recorded page move, the four
    # proved returns, and exact synthetic provenance.
    keys = {key for index in range(p0.SHARDS) for key, _acts in json.loads((inputs / f"input-{index}.json").read_bytes())}
    assert keys == results.keys()
    for key, row in results.items():
        before, after = row["outcomes"]
        assert before == after, (key, row["outcomes"])
        if row["errors"]:
            assert row["errors"][0] == row["errors"][1], (key, row["errors"])
        name = key.removeprefix("synthetic/")
        for field, (old, new) in row["fields"].items():
            assert old and new and old[0] not in p0.PUBLISHED, (key, field, old, new)
            assert field in p0.EIC_FIELDS, (key, field)
        if key.startswith("synthetic/"):
            assert before == "success", (key, row["errors"])
            p0.check_provenance(name, row)
        else:
            p0.check_recorded_surface(key, row)
        if name in p0.PROVED:
            assert row["line27a"][0][0] == "blocked" and row["line27a"][1][0] == "published_value", (key, row["line27a"])
            assert row["questions"][0] and not row["questions"][1], (key, row["questions"])
        else:
            assert not row["fields"], (key, row["fields"])
            assert row["questions"][0] == row["questions"][1], (key, row["questions"])
    if capture:
        p0.write(PINS, pins)
    elif pins != json.loads(PINS.read_bytes()):
        raise SystemExit("replay census differs from the committed pins")
    print(json.dumps({key: pins[key] for key in ("lists", "recorded", "outcomes", "classes", "unchanged_pages")}))
    return pins


def _strip_published(copytree: Any, src: Path, dst: Path, **kwargs: Any) -> Any:
    """Copy a tree, then drop the committed successor so a control core can be built."""
    copytree(src, dst, **kwargs)
    root = Path(dst)
    for name in PUBLISHED_RULES:
        path = root / name
        if path.is_file():
            path.unlink()


def _control_core(directory: Path, design: str) -> Any:
    directory.mkdir()
    original = shutil.copytree

    def patched(src: Path, dst: Path, **kwargs: Any) -> Any:
        return _strip_published(original, src, dst, **kwargs)

    shutil.copytree = patched  # type: ignore[assignment]
    try:
        scratch_core.build(directory, design)
    finally:
        shutil.copytree = original
    return rr.resolve_core(directory / "core.json")


def _drop_answer_pin(saved: Json, pin_id: str) -> Json:
    mutated = deepcopy(saved)
    found: list[tuple[Json, Json]] = []
    for row in mutated["report"]["dispositions"]:
        for pin in row.get("pins") or []:
            if pin.get("role") == "input" and pin.get("id") == pin_id:
                found.append((row, pin))
    if len(found) != 1:
        raise AssertionError(f"expected one answer pin, found {len(found)}")
    row, pin = found[0]
    row["pins"].remove(pin)
    return mutated


def controls() -> Json:
    """P0's mutation, answer-blind and two-way controls, plus an answer-pin drop."""
    cases = dict(p0.synthetic_lists())
    committed = (rr.resolve_core(BASE), rr.resolve_core(SUCCESSOR))
    out: Json = {"mutations": {}, "answer_blind": {}, "two_way": {}}
    for name in ("single-agree-eligible", "single-neither", "counted-child-bypass"):
        key = f"synthetic/{name}"
        left, right = committed_pair(key, cases[key], committed)
        baseline = p0.snapshot(left)
        expected = p0.surface_deltas(rr.diff_snapshots(baseline, p0.snapshot(right)))
        for mutation, entry in rr.standard_controls(right["model"], right["report"]).items():
            if not entry["available"] or entry["must"] != "reject":
                continue
            changed = {"outcome": "success", "model": entry["model"], "report": entry["report"]}
            actual = p0.surface_deltas(rr.diff_snapshots(baseline, p0.snapshot(changed)))
            assert actual != expected, (name, mutation)
            out["mutations"][mutation] = "rejected"

    with tempfile.TemporaryDirectory() as tmp:
        # package_successor refuses a destination whose parent path contains a symlink.
        root = Path(tmp).resolve()
        blind = _control_core(root / "blind", "answer-blind")
        two_way = _control_core(root / "two-way", "two-way")
        for name in ("single-explicit-eligible", "single-exception", "single-disagree"):
            key = f"synthetic/{name}"
            good = compare(key, cases[key], committed)
            with blind_loader(blind):
                bad = compare(key, cases[key], (committed[0], blind))
            assert good["line27a"][0] == good["line27a"][1] == bad["line27a"][0], name
            assert bad["line27a"][0][0] in p0.PUBLISHED, (name, bad["line27a"])
            if name == "single-disagree":
                assert bad["line27a"][1][0] == "published_value" and bad["line27a"][1] != bad["line27a"][0]
            else:
                assert bad["line27a"][1][0] == "blocked" and "line-27a" in bad["questions"][1], name
            out["answer_blind"][name] = {"safe": good["line27a"][1], "blind": bad["line27a"][1]}
        for name in ("single-line12-yes", "single-exception", "single-agree-ineligible"):
            key = f"synthetic/{name}"
            good = compare(key, cases[key], committed)
            with blind_loader(two_way):
                bad = compare(key, cases[key], (committed[0], two_way))
            if name == "single-line12-yes":
                assert good["line27a"][1][0] == "blocked" and "line-27a" in good["questions"][1]
                assert bad["line27a"][1] == ["computed_zero", 0] and not bad["questions"][1]
            else:
                assert good["line27a"] == bad["line27a"] and good["line27a"][0][0] in p0.PUBLISHED
            out["two_way"][name] = {"safe": good["line27a"][1], "two_way": bad["line27a"][1]}

    key = UNCHANGED_CASE
    left, right = committed_pair(key, cases[key], committed)
    assert p0.field_moves(p0.watch(left), p0.watch(right)) == {}
    pin_id = "demo.sfa.answer.claimable.single-explicit-eligible.eic"
    mutated = _drop_answer_pin(right, pin_id)
    before = p0.surface_deltas(rr.diff_snapshots(p0.snapshot(left), p0.snapshot(right)))
    after = p0.surface_deltas(rr.diff_snapshots(p0.snapshot(left), p0.snapshot(mutated)))
    assert p0.field_moves(p0.watch(left), p0.watch(mutated)) == {}
    assert before != after
    out["unchanged_page_answer_pin"] = {
        "case": key, "rule": EFFECTIVE_RULE, "attribute": "pins", "pin": pin_id, "rejected": True,
    }
    return out


def blind_loader(core: Any) -> Any:
    return scratch_core.scratch_loader(core)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    shard = commands.add_parser("shard")
    shard.add_argument("input", type=Path)
    shard.add_argument("part", type=Path)
    shard.add_argument("--workers", type=int, default=3)
    check = commands.add_parser("compare")
    check.add_argument("inputs", type=Path)
    check.add_argument("parts", type=Path, nargs="+")
    check.add_argument("--capture", action="store_true")
    commands.add_parser("controls")
    args = parser.parse_args()
    if args.command == "shard":
        cores = (rr.resolve_core(BASE), rr.resolve_core(SUCCESSOR))
        rr.replay(json.loads(args.input.read_bytes()), cores, compare, workers=args.workers, part=args.part)
    elif args.command == "controls":
        result = controls()
        p0.write(CONTROLS, result)
        print(json.dumps(result, sort_keys=True))
    else:
        summarize(args.inputs, args.parts, capture=args.capture)


if __name__ == "__main__":
    main()
