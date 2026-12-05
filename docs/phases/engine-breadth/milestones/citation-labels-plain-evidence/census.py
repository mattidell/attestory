"""Count title-derived buttons using the live run and product renderer.

Run from the worktree root. Run --shards 3 --shard N for N=0,1,2 in
parallel, run --synthetic, then run --combine --shards 3. Redirect the
combined JSON to the evidence summary. Use --paired on each invocation
to compare v124 with v123. Scratch files stay in temp/.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import redirect_stdout
from functools import cache
import json
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
SCRATCH = REPO / "temp/citation-labels-plain"
CORE = "v123"
SUCCESSOR = "v124"
PACKAGE = "tax.us.2025.package.core-calculations"
FORM_8949 = "tax.us.2025.rule.attachment.f8949"
sys.path.insert(0, str(REPO))

from packages.derivation import presentation_projection as pp  # noqa: E402
from tools import recorded_replay as rr  # noqa: E402
from tools.package_successor import load_corpus  # noqa: E402
from tools.sale_amounts_migration import migrate_recorded_acts  # noqa: E402

RENDER = HERE.parent / "citation-labels-evidence/census.py"


def observe(acts: rr.Acts, core: rr.ReplayCore) -> tuple[dict[str, Any], dict[str, tuple[str, str, str]]]:
    title_labels: dict[str, tuple[str, str, str]] = {}
    lookup: tuple[str, str, str] | None = None
    original_title = pp._fact_type_title
    original_label = pp._finding_record_label

    def observe_title(type_id: str, state: Any, members: Any) -> str | None:
        nonlocal lookup
        title = original_title(type_id, state, members)
        if title is not None:
            version = state.fact_state.fact_types.get(type_id, {}).get("version", "")
            lookup = (type_id, version, title)
        return title

    def observe_label(finding_id: str, state: Any, **kwargs: Any) -> str | None:
        nonlocal lookup
        lookup = None
        label = original_label(finding_id, state, **kwargs)
        if lookup is not None and label is not None:
            title_labels[finding_id] = (*lookup[:2], label)
        return label

    with (
        patch.object(pp, "_fact_type_title", observe_title),
        patch.object(pp, "_finding_record_label", observe_label),
    ):
        saved = rr.saved_output(core, acts, "demo.citation-labels-plain.census", capture_publications=True)
    if saved["outcome"] != "success":
        return saved, {}
    labels = saved["model"]["pinLabels"]
    # Some title lookups are superseded by a later label source.
    return saved, {pin: row for pin, row in title_labels.items() if row[2] == labels.get(pin)}


def render(models: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    renderer = rr._module("citation_labels_census_renderer", RENDER)
    rendered = renderer.render(models)
    if any(page["error"] is not None for page in rendered.values()):
        raise AssertionError("the citation renderer failed")
    return rendered


def replay_one(_key: str, acts: rr.Acts, core: rr.ReplayCore) -> dict[str, Any]:
    try:
        migrated = migrate_recorded_acts(acts)
    except Exception:
        return {"migration_errors": 1}

    saved, title_labels = observe(migrated, core)
    if saved["outcome"] != "success":
        return {"runs_without_page": 1}

    rendered = render([("demo.census", saved["model"])])["demo.census"]
    counts: Counter[tuple[str, str]] = Counter()
    for button in rendered["buttons"]:
        pin = button["pinId"]
        if pin not in title_labels:
            continue
        type_id, _, label = title_labels[pin]
        if button["label"] != label:
            raise AssertionError("the renderer did not draw the saved title label")
        counts[type_id, label] += 1
    return {
        "rendered_pages": 1,
        "citation_buttons": len(rendered["buttons"]),
        "titles": [[type_id, label, count] for (type_id, label), count in sorted(counts.items())],
    }


@cache
def declared_names(core: rr.ReplayCore) -> dict[tuple[str, str], str]:
    package = json.loads(core.package_path.read_bytes())
    corpus, _ = load_corpus(core.content)
    names = {}
    for member in package["members"]:
        if member["role"] == "citation-name":
            citizen = corpus[member["id"], member["version"]]
            pin = citizen["fact_type"]
            names[pin["id"], pin["version"]] = citizen["name"]
    return names


def sale_rows(model: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        row for group in model["citationGroups"] if group["id"] == FORM_8949
        for part in group["parts"] for row in part.get("saleRows", [])
    ]


def normalize_package(value: Any) -> Any:
    if isinstance(value, list):
        return [normalize_package(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: normalize_package(item) for key, item in value.items()}
    if result.get("id") == PACKAGE and result.get("version") == SUCCESSOR:
        result["version"] = CORE
    return result


def compare_saved(
    before: dict[str, Any], after: dict[str, Any],
    before_titles: dict[str, tuple[str, str, str]], after_titles: dict[str, tuple[str, str, str]],
    names: dict[tuple[str, str], str],
) -> dict[str, int]:
    assert before["outcome"] == after["outcome"] == "success", "paired run did not save a page"
    base_model, next_model = before["model"], after["model"]
    base_rows, next_rows = sale_rows(base_model), sale_rows(next_model)
    assert json.dumps(base_rows) == json.dumps(next_rows), "saved Form 8949 rows differ"

    titles = 0
    named = 0
    pages = render([("demo.base", base_model), ("demo.next", next_model)])
    base_buttons, next_buttons = (pages[key]["buttons"] for key in ("demo.base", "demo.next"))
    for old, new in zip(base_buttons, next_buttons, strict=True):
        pin = old["pinId"]
        if pin in before_titles:
            fact_type, version, title_label = before_titles[pin]
            assert old["label"] == title_label, "base title button disagrees with its saved label"
            expected = names.get((fact_type, version), title_label)
            assert after_titles.get(pin) == (fact_type, version, expected), "title label source changed"
            titles += 1
            named += (fact_type, version) in names
        else:
            expected = old["label"]
        assert new == {**old, "label": expected}, "rendered citation button differs"

    # Compare all saved keys after replacing only the approved label differences.
    assert before_titles.keys() == after_titles.keys(), "title-drawn pins differ"
    restored = dict(next_model["pinLabels"])
    for pin, (fact_type, version, title_label) in before_titles.items():
        assert restored[pin] == names.get((fact_type, version), title_label)
        restored[pin] = title_label
    successor = normalize_package({**after, "model": {**next_model, "pinLabels": restored}})
    replay = rr._module("citation_names_protected_replay", HERE.parent / "box7-loss-reason-evidence/census.py")
    diffs = rr.diff_snapshots(replay.protected_snapshot(before), replay.protected_snapshot(successor))
    assert not diffs, f"protected saved surface differs in {sorted({diff['kind'] for diff in diffs})}"
    return {
        "rendered_pages": 1,
        "citation_buttons": len(base_buttons),
        "title_buttons": titles,
        "named_buttons": named,
        "form8949_pages": bool(base_rows),
        "form8949_rows": len(base_rows),
        "report_rows": len(before["report"]["dispositions"]),
        "publications": len(before["findings"]),
    }


def replay_pair(_key: str, acts: rr.Acts, cores: tuple[rr.ReplayCore, rr.ReplayCore]) -> dict[str, Any]:
    try:
        migrated = migrate_recorded_acts(acts)
    except Exception:
        # The same migration runs before either core is executed.
        return {"migration_errors": 1}
    base, successor = cores
    before, before_titles = observe(migrated, base)
    after, after_titles = observe(migrated, successor)
    try:
        return compare_saved(before, after, before_titles, after_titles, declared_names(successor))
    except AssertionError as exc:
        print(f"Paired comparison failed: {exc}", flush=True)
        return {"comparison_errors": 1}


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


def shard_path(scratch: Path, shards: int, shard: int) -> Path:
    return scratch / f"recorded-{shards}-{shard}.json"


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


def pair_totals(results: dict[str, Any]) -> dict[str, int]:
    totals: Counter[str] = Counter(lists=len(results))
    for result in results.values():
        totals.update(result)
    if totals["comparison_errors"]:
        raise ValueError(f"{totals['comparison_errors']} paired comparisons failed")
    return dict(totals)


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
    parser.add_argument("--paired", action="store_true")
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards or args.workers < 1:
        parser.error("select a valid shard and at least one worker")

    scratch = SCRATCH / "paired" if args.paired else SCRATCH
    scratch.mkdir(parents=True, exist_ok=True)
    core = rr.resolve_core(CORE)
    demo_path = scratch / "synthetic.json"
    if args.combine:
        lists = rr.recorded_lists()
        if len(lists) != 775:
            raise ValueError("the recorded corpus is incomplete")
        recorded = {}
        for shard in range(args.shards):
            recorded.update(read_part(shard_path(scratch, args.shards, shard), lists[shard::args.shards]))
        if args.paired:
            print(json.dumps({
                "recorded": pair_totals(recorded),
                "demo": pair_totals(read_part(demo_path, demo_lists())),
            }, indent=2, sort_keys=True))
            return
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
        path = shard_path(scratch, args.shards, args.shard)
    with path.with_suffix(".log").open("a") as log, redirect_stdout(log):
        if args.paired:
            results = rr.replay(lists, (core, rr.resolve_core(SUCCESSOR)), replay_pair, workers=args.workers, part=path)
        else:
            results = rr.replay(lists, core, replay_one, workers=args.workers, part=path)
    print(json.dumps(pair_totals(results) if args.paired else summarize(results)[0], sort_keys=True))


if __name__ == "__main__":
    main()
