"""Compare core v118 and v119 on the recorded census after sale migration."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from decimal import Decimal
import json
from os import devnull
from traceback import extract_tb
from typing import Any

from census import ATTACHMENT, CensusError, Json, part_specs, read_codes, require, source_rows
from tools import recorded_replay as rr
from tools.sale_amounts_migration import migrate_recorded_acts


def _replace_finding_ids(value: Any, ids: dict[str, str]) -> Any:
    if isinstance(value, str):
        return ids.get(value, value)
    if isinstance(value, list):
        return [_replace_finding_ids(item, ids) for item in value]
    if isinstance(value, dict):
        return {ids.get(key, key): _replace_finding_ids(item, ids) for key, item in value.items()}
    return value


def compare_publications(before: Json, after: Json) -> int:
    old_findings, new_findings = before["findings"], after["findings"]
    def by_identity(findings: Json) -> dict[tuple[str, str, str], str]:
        keyed = {(row["symbol"], row["schema"], row["version"]): fid for fid, row in findings.items()}
        require(len(keyed) == len(findings), "Publication identity is ambiguous")
        return keyed

    old_keys, new_keys = by_identity(old_findings), by_identity(new_findings)
    require(old_keys.keys() == new_keys.keys(), "Publication coverage changed")
    ids = {old_id: new_keys[key] for key, old_id in old_keys.items()}

    old_rows = before["report"]["dispositions"]
    new_rows = after["report"]["dispositions"]
    require(len(old_rows) == len(new_rows), "Disposition row count changed")
    for old, new in zip(old_rows, new_rows, strict=True):
        keys = ("symbol", "artifact_id", "disposition", "code", "missing")
        require(all(old.get(k) == new.get(k) for k in keys), "Disposition changed")
        if old["disposition"] == "published":
            require(ids.get(old["finding_id"]) == new["finding_id"], "Disposition publication changed")

    for old_id, new_id in ids.items():
        require(_replace_finding_ids(old_findings[old_id]["value"], ids) == new_findings[new_id]["value"],
                "Publication value changed")

    def section_values(saved: Json) -> dict[str, Any]:
        return {section["id"]: section["resolved"].get("value") for section in saved["model"]["sections"]}

    require(section_values(before) == section_values(after), "Displayed line value changed")
    return len(ids)


def compare_rows(before: Json, after: Json, acts: rr.Acts) -> Counter[str]:
    def attachment_group(saved: Json) -> Json:
        return next((group for group in saved["model"]["citationGroups"] if group["id"] == ATTACHMENT), {})

    old_group, new_group = attachment_group(before), attachment_group(after)
    require(bool(old_group) == bool(new_group), "Saved Form 8949 attachment presence changed")
    if not old_group:
        return Counter()

    old_parts, new_parts = old_group["parts"], new_group["parts"]
    require(old_parts == [{k: v for k, v in p.items() if k != "saleRows"} for p in new_parts],
            "Form 8949 citations or subtotals changed")
    by_heading = {part["heading"]: part for part in new_parts}
    specs = part_specs()
    findings = before["findings"]
    sources = source_rows(acts)
    disposition, = (row for row in before["report"]["dispositions"] if row["artifact_id"] == ATTACHMENT)
    attachment = findings[disposition["finding_id"]]
    sale_columns = {finding["symbol"]: finding for finding in findings.values()
                    if any(f".derived-{col}|" in finding["symbol"] for col in ("basis", "adjustment"))}
    counts: Counter[str] = Counter()
    for part in attachment["value"]["itemizations"]:
        part_id = part["part_id"]
        actual = by_heading[specs[part_id]["label"]].get("saleRows", [])
        if not part_id.endswith("-proceeds"):
            require(not actual, "Sale rows appeared outside a proceeds part")
            continue
        row_set, = part["row_sets"]
        require(len(actual) == len(row_set["rows"]), "Column (f) coverage disagrees with proceeds")
        for row, item in zip(actual, row_set["rows"], strict=True):
            symbol, subject = findings[item["finding_id"]]["symbol"].split("|", 1)
            fact_type = symbol.removesuffix(".derived-proceeds")
            adjustment = sale_columns[f"{fact_type}.derived-adjustment|{subject}"]
            source, = (sources[pin["id"]] for pin in adjustment["pins"]
                       if pin.get("role") == "input" and pin.get("origin") == "assertion"
                       and pin["id"] in sources and sources[pin["id"]]["fact_id"] == subject)
            code = read_codes(source["value"], fact_type, Decimal(str(adjustment["value"])))
            box = part_id.split("-")[1].upper()
            require((row["subject"], row["box"], row["columnF"], row["citation"]["pinId"])
                    == (subject, box, code, source["id"]), "Column (f) disagrees with the pinned sale")
            basis = sale_columns[f"{fact_type}.derived-basis|{subject}"]
            expected_g = Decimal(str(adjustment["value"])) if code else None
            displayed_g = Decimal(row["columnG"]) if row["columnG"] is not None else None
            label = before["model"]["pinLabels"].get(source["id"], "Supporting record")
            require(
                Decimal(row["columnD"]) == Decimal(str(item["value"]))
                and Decimal(row["columnE"]) == Decimal(str(basis["value"]))
                and displayed_g == expected_g and row["description"] == label,
                "Displayed description or amounts disagree with the published sale",
            )
            counts[f"{box}/{code or 'empty'}"] += 1
    return counts


class Compare:
    def __call__(self, _key: str, acts: rr.Acts, cores: tuple[rr.ReplayCore, ...]) -> Json:
        try:
            migrated = migrate_recorded_acts(acts)
        except Exception:
            return {"outcome": "migration error"}
        try:
            before, after = (rr.saved_output(core, migrated, "demo.rowcodes.track1.replay",
                                             capture_publications=True) for core in cores)
            require(before["outcome"] == after["outcome"] == "success", "An eligible replay did not save")
            return {
                "outcome": "success",
                "values": compare_publications(before, after),
                "rows": compare_rows(before, after, migrated),
                "attachment": any(group["id"] == ATTACHMENT for group in after["model"]["citationGroups"]),
            }
        except CensusError:
            raise
        except Exception as exc:
            frame = extract_tb(exc.__traceback__)[-1]
            raise CensusError(f"Recorded comparison failed at {frame.name}:{frame.lineno} ({type(exc).__name__})") from None


def main() -> None:
    with open(devnull, "w") as quiet, redirect_stdout(quiet):
        try:
            lists = [(str(index), acts) for index, (_, acts) in enumerate(rr.recorded_lists())]
        except Exception:
            raise ValueError("Could not load the recorded replay corpus") from None
        cores = tuple(rr.resolve_core(version) for version in ("v118", "v119"))
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(rr.replay, lists[shard::4], cores, Compare(), workers=2)
                       for shard in range(4)]
            results = [result for future in futures for result in future.result().values()]
    counts: Counter[str] = Counter()
    for result in results:
        counts.update(result.get("rows", {}))
    print(json.dumps({
        "lists": len(results),
        "outcomes": Counter(result["outcome"] for result in results),
        "published_attachments": sum(result.get("attachment", False) for result in results),
        "compared_publication_values": sum(result.get("values", 0) for result in results),
        "rows_by_box_code": counts,
        "rows_gaining_f": counts.total(),
        "rows_with_letters": sum(count for key, count in counts.items() if not key.endswith("/empty")),
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
