"""Census core v118 Form 8949 through the published release and saved page model.

Run from the repository root with Python 3. The default partitions the recorded
corpus into four shards and runs each through the recorded replay worker pool.
Use --synthetic-only to run the demo controls and save their rendered HTML in
ignored scratch. Standard output is an aggregate with no recorded identifiers.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from decimal import Decimal
from functools import cache
import json
from os import devnull
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from traceback import extract_tb
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
SCRATCH = REPO / "temp/f8949-row-codes"
sys.path.insert(0, str(REPO))

from packages.derivation.live_session import _render_page  # noqa: E402
from tools import recorded_replay as rr  # noqa: E402
from tools.sale_amounts_migration import act_finding, members, migrate_recorded_acts  # noqa: E402

Json = dict[str, Any]
CORE = "v118"
P = "tax.us.2025."
ATTACHMENT = P + "rule.attachment.f8949"
ADJUSTMENT = ".derived-adjustment"
COLUMNS = ("proceeds", "basis", "adjustment")
CODE_FIELDS = {"code", "codes", "columnF", "column_f", "adjustmentCode", "adjustment_code"}


class CensusError(ValueError):
    """Structural check with a fixed, locator-free message."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CensusError(message)


@cache
def part_specs() -> dict[str, Json]:
    return {
        part["part_id"]: part
        for part in members(CORE)[ATTACHMENT]["itemizations"]
    }


def source_rows(acts: rr.Acts) -> dict[str, Json]:
    # Published input pins select the exact source finding, even in a log with
    # corrections. No independent current-finding selection is needed.
    return {f["id"]: f for act in acts if (f := act_finding(act))}


def read_codes(value: Json, fact_type: str, adjustment: Decimal) -> str:
    if ".code-b-" in fact_type:
        delta = Decimal(str(value["basis"])) - Decimal(str(value["corrected_basis"]))
        wash = Decimal(str(value["wash_disallowed"]))
        require(delta != 0 and wash >= 0 and delta + wash == adjustment,
                "Code B row disagrees with its published adjustment")
        return "BW" if wash else "B"
    amount = "box_1g_wash_sale_disallowed_amount" if ".covered-w-" in fact_type else "wash_disallowed"
    wash = Decimal(str(value[amount]))
    require(wash == adjustment and wash >= 0, "Wash-sale row disagrees with its published adjustment")
    return "W" if wash else ""


def inspect_saved(saved: Json, acts: rr.Acts, *, demo: bool = False) -> Json:
    if saved["outcome"] != "success":
        return {"outcome": saved["outcome"]}

    findings = saved["findings"]
    ledger = saved["report"]["dispositions"]
    attachment, = (row for row in ledger if row["artifact_id"] == ATTACHMENT)
    groups = [group for group in saved["model"]["citationGroups"] if group["id"] == ATTACHMENT]
    specs = part_specs()
    sources = source_rows(acts)
    snapshots: dict[str, Json] = {}

    for row in ledger:
        if row["disposition"] != "published" or not row["artifact_id"].endswith(ADJUSTMENT):
            continue
        finding = findings[row["finding_id"]]
        symbol, subject = finding["symbol"].split("|", 1)
        fact_type = symbol.removesuffix(ADJUSTMENT)
        if fact_type not in {part["row_sets"][0]["rows"]["subject"]["id"] for part in specs.values()}:
            continue
        source, = (
            sources[pin["id"]] for pin in finding["pins"]
            if pin["role"] == "input" and pin.get("origin") == "assertion"
            and pin["id"] in sources and sources[pin["id"]]["fact_id"] == subject
        )
        part, = (part for part in specs.values()
                 if part["row_sets"][0]["rows"]["symbol"] == symbol)
        amount = Decimal(str(finding["value"]))
        require(not (CODE_FIELDS & finding.keys()) and not (CODE_FIELDS & source["value"].keys()),
                "Unexpected code field on an adjustment finding or sale")
        result = {
            "box": part["part_id"].split("-")[1].upper(),
            "codes": read_codes(source["value"], fact_type, amount),
            "rule": row["artifact_id"],
            "fact_type": fact_type,
            "zero_g": amount == 0,
        }
        if demo:
            # The harness embeds each demo tag in the sale or transaction id.
            tag, = (coordinate.split("=", 1)[1].rsplit(".", 1)[0]
                    for coordinate in subject.split("|", 1)[1].split(",")
                    if coordinate.startswith(("sale=", "transaction=")))
            require(tag.startswith("demo."), "Synthetic row has a non-demo id")
            result["sale"] = tag.replace("demo.sfa.rowcodes.", "demo.rowcodes.", 1)
        snapshots[subject] = {"result": result, "source": source["id"],
                              "release_columns": set(), "saved_page_columns": set()}

    published = attachment["disposition"] == "published"
    require(len(groups) == int(published), "Saved page attachment disagrees with the ledger")
    if published:
        value = findings[attachment["finding_id"]]["value"]
        require(not value.get("omitted_parts"), "Unexpected omitted attachment parts")
        released_parts = {part["part_id"]: part for part in value["itemizations"]}
        page_parts = {part["heading"]: part for part in groups[0]["parts"]}
        require(released_parts.keys() == specs.keys(), "Release has unexpected attachment parts")
        require(page_parts.keys() == {part["label"] for part in specs.values()},
                "Saved page has unexpected attachment parts")

        for part_id, part in released_parts.items():
            column = part_id.rsplit("-", 1)[1]
            require(column in COLUMNS and not part["adjustment_rows"], "Unexpected release column")
            page_part = page_parts[specs[part_id]["label"]]
            require(page_part.keys() == {"heading", "citationSites", "tieOutText"},
                    "Unexpected saved page part fields")
            page_pins = {site["pinId"] for site in page_part["citationSites"]}
            release_pins = set()
            row_set, = part["row_sets"]
            for item in row_set["rows"]:
                require(item.keys() == {"finding_id", "value"}, "Unexpected released sale row fields")
                symbol = findings[item["finding_id"]]["symbol"]
                require(symbol.startswith(specs[part_id]["row_sets"][0]["rows"]["symbol"] + "|"),
                        "Released row disagrees with its part")
                snap = snapshots[symbol.split("|", 1)[1]]
                require(column not in snap["release_columns"], "Duplicate released column for sale")
                snap["release_columns"].add(column)
                release_pins.add(snap["source"])
                if snap["source"] in page_pins:
                    snap["saved_page_columns"].add(column)
            require(page_pins == release_pins, "Saved page citations disagree with released rows")

    for snap in snapshots.values():
        result = snap["result"]
        visible = (
            "omitted" if not published else
            "code B part heading" if ".code-b-" in result["fact_type"] else
            "wash-sale part heading" if "adjustment" in snap["saved_page_columns"] else
            "no adjustment citation"
        )
        if published:
            expected = {"proceeds", "basis"}
            if result["codes"] or ".covered-w-" in result["fact_type"]:
                expected.add("adjustment")
            require(snap["release_columns"] == expected, "Unexpected set of columns for sale")
        result.update({
            "release_f": "no field" if published else "attachment absent",
            "saved_page_f": "no cell" if published else "attachment absent",
            "saved_page_context": visible,
        })
    return {"outcome": "success", "attachment": attachment["disposition"],
            "rows": [snap["result"] for snap in snapshots.values()]}


def recorded_mode(core: Any, acts: rr.Acts) -> Json:
    saved = rr.saved_output(core, acts, "demo.rowcodes.replay", capture_publications=True)
    return inspect_saved(saved, acts)


class Recorded:
    def __call__(self, _key: str, acts: rr.Acts, cores: tuple[rr.ReplayCore]) -> Json:
        core, = cores
        try:
            original = recorded_mode(core, acts)
            try:
                migrated = migrate_recorded_acts(acts)
            except Exception:
                candidate = {"outcome": "migration error"}
            else:
                candidate = recorded_mode(core, migrated)
            return {"as_recorded": original, "after_sale_migration": candidate}
        except CensusError:
            raise
        except Exception as exc:
            frame = extract_tb(exc.__traceback__)[-1]
            raise CensusError(f"Recorded census failed at {frame.name}:{frame.lineno} ({type(exc).__name__})") from None


def aggregate(results: list[Json]) -> Json:
    outcomes = Counter(result["outcome"] for result in results)
    attachments = Counter(result["attachment"] for result in results if "attachment" in result)
    adjusted = [row for result in results for row in result.get("rows", []) if row["codes"]]
    keys = ("box", "codes", "rule", "fact_type",
            "release_f", "saved_page_f", "saved_page_context")
    counts = Counter(tuple(row[key] for key in keys) for row in adjusted)
    return {
        "lists": len(results),
        "outcomes": dict(outcomes),
        "attachments": dict(attachments),
        "lists_with_computed_adjusted_rows": sum(any(row["codes"] for row in r.get("rows", [])) for r in results),
        "adjusted_rows": sum(counts.values()),
        "code_counts": dict(Counter(row["codes"] for row in adjusted)),
        "adjusted_rows_with_published_attachment": sum(row["release_f"] == "no field" for row in adjusted),
        "rows_by_box_code_and_surface": [
            {**dict(zip(keys, values, strict=True)), "count": count}
            for values, count in sorted(counts.items())
        ],
    }


# The matrix includes both holding terms, all six boxes, a net-zero BW row,
# and a no-adjustment sale next to an adjusted sale in the same family.
DEMO_ROWS = (
    ("a.b", "codeb", "st", 0, 2200, "B"),
    ("a.w", "w", "st", 100, None, "W"),
    ("a.bw", "codeb", "st", 50, 2200, "BW"),
    ("a.bw-zero-net", "codeb", "st", 100, 2100, "BW"),
    ("b.w", "noncovered", "st", 100, None, "W"),
    ("b.none", "noncovered", "st", 0, None, ""),
    ("c.w", "no1099b", "st", 100, None, "W"),
    ("d.b", "codeb", "lt", 0, 2200, "B"),
    ("d.w", "w", "lt", 100, None, "W"),
    ("d.bw", "codeb", "lt", 50, 2200, "BW"),
    ("e.w", "noncovered", "lt", 100, None, "W"),
    ("f.w", "no1099b", "lt", 100, None, "W"),
)


def synthetic_run(version: str, *, distinguish_box_b: bool = False) -> tuple[Json, rr.Acts, bytes, bytes]:
    h = rr._get_harness()
    core = rr.resolve_core(version)
    acts = h.opened()
    for tag, kind, term, wash, corrected, _ in DEMO_ROWS:
        proceeds = 1200 if distinguish_box_b and tag == "b.w" else 1000
        acts = h.sale(acts, kind, term, tag=f"rowcodes.{tag}", proceeds=proceeds, basis=2000,
                      wash=wash, corrected=corrected)
    acts = h.answer(acts, **h.honest({row[1] for row in DEMO_ROWS}, loss=True))
    # Since Stage 2A the harness finish runs the list on the one current core
    # and leaves out the retired scalar companions; the sale objects carry the
    # amounts (ADR 0092). No separate sale-only migration applies.
    run_id = "demo.rowcodes.mixed"
    with h.loader_entries(core), TemporaryDirectory() as tmp:
        surface = core.surface()
        finished = h._finish(
            acts, package_path=core.package_path, package_version=core.version,
            release_path=core.release_path, release_version=core.release_version, note=run_id,
        )
        finished = h._handover(finished, surface=surface, reconfirm=True)
        workspace = h.WorkspaceCapability(Path(tmp) / "L")
        result = h.live_coordinate_run(
            workspace, repo_root=REPO, authoritative_acts=finished, workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": h.YEAR}, scope_user=h.ccr.USER,
            request={"schema": "run-request.v1"}, run_id=run_id, governance_pins=[],
            surface=surface, output_name="out.json",
        )
        require(result.refusal is None and result.publications is not None, "Demo coordinate run refused")
        model_bytes = result.presentation_path.read_bytes()
        saved = {
            "outcome": "success",
            "findings": {p.finding["id"]: p.finding for p in result.publications},
            "report": json.loads(result.output_path.read_bytes()),
            "model": json.loads(model_bytes),
        }
        page_bytes = _render_page(REPO, workspace, result.presentation_path)
    return saved, finished, model_bytes, page_bytes


def synthetic() -> Json:
    saved, finished, _, page = synthetic_run(CORE)
    (SCRATCH / "demo.rowcodes.mixed.html").write_bytes(page)
    evidence = inspect_saved(saved, finished, demo=True)
    expected = {f"demo.rowcodes.{tag}": (tag[0].upper(), code) for tag, _, _, _, _, code in DEMO_ROWS}
    actual = {row["sale"]: (row["box"], row["codes"]) for row in evidence["rows"]}
    require(actual == expected, "Demo row census disagrees with the control matrix")
    require(evidence["attachment"] == "published", "Demo Form 8949 attachment did not publish")
    evidence["rows"].sort(key=lambda row: row["sale"])
    return evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--shards", type=int, default=4)
    parser.add_argument("--synthetic-only", action="store_true")
    args = parser.parse_args()
    if not 2 <= args.shards <= args.workers:
        parser.error("--shards must be at least 2 and no greater than --workers")
    SCRATCH.mkdir(parents=True, exist_ok=True)
    summary: Json = {"core": CORE, "synthetic": synthetic()}
    if not args.synthetic_only:
        with open(devnull, "w") as quiet, redirect_stdout(quiet):
            try:
                lists = [(str(index), acts) for index, (_, acts) in enumerate(rr.recorded_lists())]
            except Exception:
                raise ValueError("Could not load the recorded replay corpus") from None
            per_shard, remainder = divmod(args.workers, args.shards)
            with ThreadPoolExecutor(max_workers=args.shards) as pool:
                futures = [
                    pool.submit(rr.replay, lists[shard::args.shards], (rr.resolve_core(CORE),),
                                Recorded(), workers=per_shard + int(shard < remainder))
                    for shard in range(args.shards)
                ]
                results = [result for future in futures for result in future.result().values()]
        summary["recorded"] = {
            mode: aggregate([result[mode] for result in results])
            for mode in ("as_recorded", "after_sale_migration")
        }
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
