"""Count core v123 title-derived buttons using the live run and product renderer.

Run from the worktree root. Run --shards 3 --shard N for N=0,1,2 in
parallel, run --synthetic, then run --combine --shards 3. Redirect the
combined JSON to the evidence summary. Scratch files stay in temp/.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
SCRATCH = REPO / "temp/citation-labels-plain"
CORE = "v123"
sys.path.insert(0, str(REPO))

from packages.derivation import presentation_projection as pp  # noqa: E402
from tools import recorded_replay as rr  # noqa: E402
from tools.package_successor import load_corpus  # noqa: E402
from tools.sale_amounts_migration import migrate_recorded_acts  # noqa: E402

RENDER = HERE.parent / "citation-labels-evidence/census.py"


def replay_one(_key: str, acts: rr.Acts, core: rr.ReplayCore) -> dict[str, Any]:
    type_titles: dict[str, tuple[str, str]] = {}
    lookup: tuple[str, str] | None = None
    original_title = pp._fact_type_title
    original_label = pp._finding_record_label

    def observe_title(type_id: str, state: Any, members: Any) -> str | None:
        nonlocal lookup
        title = original_title(type_id, state, members)
        if title is not None:
            lookup = (type_id, title)
        return title

    def observe_label(finding_id: str, state: Any, **kwargs: Any) -> str | None:
        nonlocal lookup
        lookup = None
        label = original_label(finding_id, state, **kwargs)
        if lookup is not None and label is not None:
            if label != pp._plain_title_clause(lookup[1]):
                raise AssertionError("the observed label is not the title clause")
            type_titles[finding_id] = (lookup[0], label)
        return label

    try:
        migrated = migrate_recorded_acts(acts)
    except Exception:
        return {"migration_errors": 1}

    with (
        patch.object(pp, "_fact_type_title", observe_title),
        patch.object(pp, "_finding_record_label", observe_label),
    ):
        saved = rr.saved_output(core, migrated, "demo.citation-labels-plain.census")
    if saved["outcome"] != "success":
        return {"runs_without_page": 1}

    model = saved["model"]
    renderer = rr._module("citation_labels_census_renderer", RENDER)
    rendered = renderer.render([("demo.census", model)])["demo.census"]
    if rendered["error"] is not None:
        raise AssertionError("the citation renderer failed")

    counts: Counter[tuple[str, str]] = Counter()
    labels = model.get("pinLabels", {})
    for button in rendered["buttons"]:
        pin = button["pinId"]
        if pin not in type_titles:
            continue
        type_id, label = type_titles[pin]
        if label != labels.get(pin):
            # A later projection step replaced the observed title label.
            continue
        if button["label"] != label:
            raise AssertionError("the renderer did not draw the saved title label")
        counts[type_id, label] += 1
    return {
        "rendered_pages": 1,
        "citation_buttons": len(rendered["buttons"]),
        "titles": [[type_id, label, count] for (type_id, label), count in sorted(counts.items())],
    }


def demo_lists() -> list[tuple[str, rr.Acts]]:
    from tests import evidence_loader
    from tests.helpers import current_core_returns as ccr

    wages = ccr.base_return()
    tax_exempt = ccr.add_tax_exempt_interest_1099int(ccr.base_return(), [100])
    tax_exempt = ccr.add_exempt_interest_dividends_1099div(tax_exempt, [200])
    demos = [
        ("demo.wages", wages),
        ("demo.tax-exempt-interest", tax_exempt),
        ("demo.foreign-tax", ccr.add_foreign_tax_1099div(ccr.base_return(), [25])),
        ("demo.student-loan-interest", ccr.add_student_loan_interest_1098e(ccr.base_return(), [100])),
        ("demo.children", ccr.part_ii_b_return(box4=930, box6=217.50)),
    ]
    owner = evidence_loader.current_owner()
    if owner:
        evidence_loader.release(owner)
    return demos


def shard_path(shards: int, shard: int) -> Path:
    return SCRATCH / f"recorded-{shards}-{shard}.json"


def read_part(path: Path, expected: list[tuple[str, rr.Acts]]) -> dict[str, Any]:
    part = json.loads(path.read_text())["results"]
    if part.keys() != {key for key, _ in expected}:
        raise ValueError("replay part is incomplete")
    return part


def summarize(results: dict[str, Any]) -> tuple[dict[str, int], Counter[tuple[str, str]]]:
    totals: Counter[str] = Counter(lists=len(results))
    titles: Counter[tuple[str, str]] = Counter()
    for result in results.values():
        totals.update({key: count for key, count in result.items() if key != "titles"})
        for type_id, label, count in result.get("titles", []):
            titles[type_id, label] += count
    totals["title_buttons"] = sum(titles.values())
    totals["fact_types"] = len({type_id for type_id, _ in titles})
    return dict(totals), titles


def content_labels(core: rr.ReplayCore) -> dict[tuple[str, str], str]:
    """Supply button text from content, including earlier adopted bundles."""
    corpus, _ = load_corpus(core.content)
    labels = {}
    for citizen in corpus.values():
        for fact_type in citizen.get("fact_types", []):
            label = pp._plain_title_clause(fact_type["title"])
            if label is not None:
                labels[fact_type["id"], label] = label
    return labels


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--synthetic", action="store_true")
    mode.add_argument("--combine", action="store_true")
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards or args.workers < 1:
        parser.error("select a valid shard and at least one worker")

    SCRATCH.mkdir(parents=True, exist_ok=True)
    core = rr.resolve_core(CORE)
    demo_path = SCRATCH / "synthetic.json"
    if args.combine:
        lists = rr.recorded_lists()
        if len(lists) != 775:
            raise ValueError("the recorded corpus is incomplete")
        recorded = {}
        for shard in range(args.shards):
            recorded.update(read_part(shard_path(args.shards, shard), lists[shard::args.shards]))
        recorded_totals, recorded_titles = summarize(recorded)
        demo_totals, demo_titles = summarize(read_part(demo_path, demo_lists()))
        keys = sorted(recorded_titles.keys() | demo_titles.keys())
        labels = content_labels(core)
        if any(key not in labels for key in keys):
            raise ValueError("a rendered title label has no corresponding content title")
        (SCRATCH / "titles.json").write_text(json.dumps([
            [type_id, labels[type_id, label], recorded_titles[type_id, label], demo_titles[type_id, label]]
            for type_id, label in keys
        ], indent=2) + "\n")
        fact_types: dict[str, dict[str, int]] = {}
        for type_id, label in keys:
            counts = fact_types.setdefault(type_id, {"recorded": 0, "demo": 0})
            counts["recorded"] += recorded_titles[type_id, label]
            counts["demo"] += demo_titles[type_id, label]
        print(json.dumps({
            "recorded": recorded_totals,
            "demo": demo_totals,
            "fact_types": fact_types,
        }, indent=2, sort_keys=True))
        return

    if args.synthetic:
        lists, path = demo_lists(), demo_path
    else:
        lists = rr.recorded_lists()[args.shard::args.shards]
        path = shard_path(args.shards, args.shard)
    with path.with_suffix(".log").open("a") as log, redirect_stdout(log):
        results = rr.replay(lists, core, replay_one, workers=args.workers, part=path)
    print(json.dumps(summarize(results)[0], sort_keys=True))


if __name__ == "__main__":
    main()
