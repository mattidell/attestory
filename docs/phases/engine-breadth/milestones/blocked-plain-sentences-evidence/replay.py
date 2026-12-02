"""Strict full-surface replay of core v116 against core v117.

Run from the repository root:

    python3 docs/phases/engine-breadth/milestones/blocked-plain-sentences-evidence/replay.py

Every recorded list is compared. A difference is expected only when it is the
blocked explain of one replaced form field, the version of that field, or the
core package version. Anything else fails the list.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import recorded_replay as rr  # noqa: E402

CORE = "tax.us.2025.package.core-calculations"


def expectations() -> list[rr.Expectation]:
    rows = json.loads((HERE / "wording.json").read_text(encoding="utf-8"))["replacements"]
    specs = [
        rr.text_change(row["id"], "dispositions.blocked.explain", row["old"], row["new"])
        for row in rows
    ]
    specs += [
        rr.version_change(row["id"], row["old_version"], row["new_version"])
        for row in rows
    ]
    specs.append(rr.version_change(CORE, "v116", "v117"))
    return specs


def main() -> int:
    summary = rr.run_full("v116", "v117", expectations(), out=Path("/tmp/bps-v117-full-summary.json"), part=Path("/tmp/bps-v117-full-part.json"))
    print(json.dumps({
        "lists": summary["lists"],
        "classes": summary["classes"],
        "passing": summary["passing"],
        "failing": summary["failing"],
        "unexpected_differences": summary["unexpected_differences"],
        "expectations_declared": summary["expectations_declared"],
        "expectations_used": summary["expectations_used"],
        "unused_expectations": len(summary["unused_expectations"]),
        "outcomes": summary["outcomes"],
    }, indent=2))
    return 0 if summary["failing"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
