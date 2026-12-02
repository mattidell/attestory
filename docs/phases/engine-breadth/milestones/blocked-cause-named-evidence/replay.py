"""Track 1 replay: the recorded lists on core v117 and core v118.

Each recorded list runs on both cores through the saved page. The replay
counts blocked rows whose ``missing`` grew and blocked lines whose reasons
changed, and checks that nothing else moved: row order, disposition, code,
pin count and the recorded prefix of ``missing``. It also writes the v117
snapshot digest of every list, so the same script run on the base commit
shows v117 output is byte-identical.

Run from the repository root:

    env -u FORCE_COLOR -u NO_COLOR python3 \\
      docs/phases/engine-breadth/milestones/blocked-cause-named-evidence/replay.py [--v117-only]

Per-list results go to ``temp/blocked-cause-named/`` (ignored). The printed
summary holds counts, rule ids and line ids only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import recorded_replay as rr  # noqa: E402

SCRATCH = REPO / "temp/blocked-cause-named"
CORE = "tax.us.2025.package.core-calculations"


def _reasons(model: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for section in model.get("sections") or []:
        field_id = (section.get("field") or {}).get("id")
        resolved = section.get("resolved") or {}
        if isinstance(field_id, str) and resolved.get("disposition") == "blocked":
            out[field_id] = sorted(str(r.get("sentence")) for r in resolved.get("reasons") or [])
    return out


class V117Only:
    def __call__(self, key: str, acts: rr.Acts, cores: Any) -> dict[str, Any]:
        return {"v117": rr.snapshot_sha256(rr.snapshot_run("v117", acts, "demo.bcn.track1.replay"))}


class Both:
    def __call__(self, key: str, acts: rr.Acts, cores: Any) -> dict[str, Any]:
        saved = {v: rr.saved_output(v, acts, "demo.bcn.track1.replay") for v in ("v117", "v118")}
        out: dict[str, Any] = {"outcome": [saved[v]["outcome"] for v in ("v117", "v118")]}
        if saved["v117"]["outcome"] == "success":
            out["v117"] = rr.snapshot_sha256(rr.snapshot(saved["v117"]["model"], saved["v117"]["report"]))
        else:
            out["v117"] = rr.snapshot_sha256(rr.failure_snapshot(
                saved["v117"]["outcome"], saved["v117"].get("error", ""), saved["v117"].get("message", "")))
        if out["outcome"] != ["success", "success"]:
            return out
        before = saved["v117"]["report"]["dispositions"]
        after = saved["v118"]["report"]["dispositions"]
        violations: list[str] = []
        grown: list[dict[str, Any]] = []
        if len(before) != len(after):
            violations.append("row-count")
        for old, new in zip(before, after):
            rule = str(old.get("artifact_id"))
            for attr in ("artifact_id", "disposition", "code"):
                if old.get(attr) != new.get(attr):
                    violations.append(f"{attr}:{rule}")
            if len(old.get("pins") or []) != len(new.get("pins") or []):
                violations.append(f"pins:{rule}")
            om, nm = list(old.get("missing") or []), list(new.get("missing") or [])
            if nm[: len(om)] != om:
                violations.append(f"prefix:{rule}")
            if len(set(nm)) != len(nm):
                violations.append(f"duplicate:{rule}")
            if nm != om:
                if new.get("pins") != [] or old.get("code") != "DEPENDENCY_ABSENT":
                    violations.append(f"not-requires-branch:{rule}")
                grown.append({"rule": rule, "added": len(nm) - len(om)})
        r117, r118 = _reasons(saved["v117"]["model"]), _reasons(saved["v118"]["model"])
        if set(r117) != set(r118):
            violations.append("blocked-lines-differ")
        changed = [line for line in r117 if r118.get(line) != r117[line]]
        dropped = [line for line in changed if not set(r117[line]) <= set(r118.get(line, []))]
        silenced = [line for line in changed if r117[line] and not r118.get(line)]
        out.update({"grown": grown, "lines_changed": changed, "lines_dropped_reason": dropped,
                    "lines_silenced": silenced, "violations": violations})
        return out


def _synthetic_starts() -> list[tuple[str, rr.Acts]]:
    """The P0 census's synthetic starts, materialized for round one."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("bcn_track1_census", HERE / "census.py")
    assert spec is not None and spec.loader is not None
    census = importlib.util.module_from_spec(spec)
    sys.modules["bcn_track1_census"] = census
    spec.loader.exec_module(census)
    starts = census.synthetic_starts(rr.resolve_core("v117"))
    return [(key, census.materialize(payload["persona"], payload["kept"])) for key, payload in starts]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--v117-only", action="store_true")
    parser.add_argument("--synthetic", action="store_true",
                        help="Round one of the 40 synthetic demo.* starts of census.py instead")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = parser.parse_args()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    if args.synthetic:
        lists = _synthetic_starts()
        name = "synthetic-v117-only" if args.v117_only else "synthetic-both"
    else:
        lists = rr.recorded_lists()
        name = "replay-v117-only" if args.v117_only else "replay-both"
    worker: Any = V117Only() if args.v117_only else Both()
    results = rr.replay(lists, (), worker, workers=args.workers, part=SCRATCH / f"{name}-part.json")
    (SCRATCH / f"{name}-digests.json").write_text(
        json.dumps({key: value.get("v117") for key, value in results.items()}, indent=1, sort_keys=True) + "\n",
        encoding="utf-8")
    if args.v117_only:
        print(json.dumps({"lists": len(results)}))
        return 0
    outcomes = Counter("/".join(v["outcome"]) for v in results.values())
    ran = [v for v in results.values() if "grown" in v]
    rules: Counter[str] = Counter()
    lines: Counter[str] = Counter()
    for v in ran:
        for row in v["grown"]:
            rules[row["rule"]] += 1
        for line in v["lines_changed"]:
            lines[line] += 1
    summary = {
        "lists": len(results),
        "outcomes": dict(outcomes),
        "lists_run": len(ran),
        "lists_with_grown_rows": sum(1 for v in ran if v["grown"]),
        "grown_rows": sum(len(v["grown"]) for v in ran),
        "names_added": sum(row["added"] for v in ran for row in v["grown"]),
        "grown_rows_by_rule": dict(sorted(rules.items())),
        "lists_with_changed_lines": sum(1 for v in ran if v["lines_changed"]),
        "line_occurrences_changed": sum(len(v["lines_changed"]) for v in ran),
        "changed_lines": dict(sorted(lines.items())),
        "line_occurrences_dropping_a_reason": sum(len(v["lines_dropped_reason"]) for v in ran),
        "line_occurrences_silenced": sum(len(v["lines_silenced"]) for v in ran),
        "violations": sum(len(v["violations"]) for v in ran),
    }
    text = json.dumps(summary, indent=1, sort_keys=True)
    for needle in ("/Users/", "/private/", "/tmp/", "/var/"):
        if needle in text:
            raise ValueError("summary contains a local path")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
