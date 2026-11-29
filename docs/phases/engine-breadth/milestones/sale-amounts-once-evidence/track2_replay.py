"""Compare the recorded v109 corpus against the landed v109 runtime."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from tools import recorded_replay as rr

BASELINE = "1aa46de4c21ef9a34edbd9e8d7d6d17f39e94a9d"
OUTCOMES = {"success": 691, "error": 84}
ERROR_KEYS = "2767993ef1bce2c29eda8c07df82a0533d7180042ba34c387ed9636bf59d487b"


def snapshot_digest(key: str, acts: rr.Acts, core: rr.ReplayCore) -> dict[str, str]:
    snapshot = rr.snapshot_run(core, acts, f"demo.sale-track2.{key}")
    return {"outcome": snapshot["outcome"], "digest": rr.snapshot_sha256(snapshot)}


def prepare(directory: Path) -> None:
    directory.mkdir()
    archive = directory / "source.tar"
    subprocess.run(
        ["git", "archive", "-o", str(archive.resolve()), BASELINE, "packages", "tools", "tests", "docs/phases"],
        cwd=rr.REPO, check=True, timeout=90,
    )
    subprocess.run(["tar", "-xf", str(archive.resolve()), "-C", str(directory)], check=True, timeout=90)
    archive.unlink()
    relative = Path(__file__).resolve().relative_to(rr.REPO)
    target = directory / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(__file__, target)


def collect(files: list[Path]) -> dict[str, dict[str, str]]:
    results: dict[str, dict[str, str]] = {}
    for path in files:
        shard = json.loads(path.read_bytes())["results"]
        if results.keys() & shard.keys():
            raise ValueError("recorded replay shards overlap")
        results.update(shard)
    return results


def compare(before: dict[str, dict[str, str]], after: dict[str, dict[str, str]]) -> dict[str, object]:
    for side in (before, after):
        census = Counter(row["outcome"] for row in side.values())
        if census != OUTCOMES:
            raise ValueError(f"recorded outcome census changed: {dict(census)}")
        keys = sorted(key for key, row in side.items() if row["outcome"] == "error")
        if hashlib.sha256(json.dumps(keys, separators=(",", ":")).encode()).hexdigest() != ERROR_KEYS:
            raise ValueError("recorded error keys changed")
    if before.keys() != after.keys():
        raise ValueError("recorded lists differ")
    differences = [key for key, snapshot in before.items() if after[key] != snapshot]
    if differences:
        raise ValueError(f"{len(differences)} recorded full-surface snapshots changed")
    return {"lists": len(before), "outcomes": OUTCOMES, "error_keys_sha256": ERROR_KEYS, "changed": 0}


def comparison_controls(before: dict[str, dict[str, str]], after: dict[str, dict[str, str]]) -> list[str]:
    saved = next(key for key, result in after.items() if result["outcome"] == "success")
    errored = next(key for key, result in after.items() if result["outcome"] == "error")
    omitted = dict(after)
    del omitted[saved]
    controls = (
        ("removed-list", omitted, "recorded outcome census changed"),
        ("error-swapped", {**after, saved: after[errored], errored: after[saved]}, "recorded error keys changed"),
        ("changed-output", {**after, saved: {**after[saved], "digest": "changed"}}, "1 recorded full-surface snapshots changed"),
    )
    for name, mutation, expected in controls:
        try:
            compare(before, mutation)
        except ValueError as exc:
            assert expected in str(exc), (name, exc)
        else:
            raise AssertionError(f"full-surface replay accepted {name}")
    return [name for name, _, _ in controls]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", type=Path)
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--baseline-shards", nargs="+", type=Path)
    parser.add_argument("--candidate-shards", nargs="+", type=Path)
    parser.add_argument("--shard", default="0/1")
    parser.add_argument("--part", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare)
    elif args.compare:
        if not args.baseline_shards or not args.candidate_shards:
            parser.error("provide both baseline and candidate shards")
        before, after = collect(args.baseline_shards), collect(args.candidate_shards)
        print(json.dumps({**compare(before, after), "controls": comparison_controls(before, after)}, indent=2))
    else:
        index, count = map(int, args.shard.split("/"))
        if not 0 <= index < count or args.part is None:
            parser.error("provide a valid zero-based INDEX/COUNT shard and its part file")
        lists = rr.recorded_lists()
        rr.replay(lists[index::count], rr.resolve_core("v109"), snapshot_digest,
                  workers=args.workers, part=args.part)


if __name__ == "__main__":
    main()
