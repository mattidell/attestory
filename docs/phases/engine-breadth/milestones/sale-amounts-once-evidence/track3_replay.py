"""Census, migrate, and replay the recorded sale lists on v109 and v110."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from decimal import Decimal
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from packages.tax.sale_recording import SALE_FAMILIES
from tools import recorded_replay as rr
from tools.sale_amounts_migration import (
    COMPANIONS, act_finding, members, migrate_recorded_acts, migration_surface,
)
from track2_replay import ERROR_KEYS, OUTCOMES, collect
from track2_sales import legacy_companion_control

P = "tax.us.2025."
SALE_TYPES = {companion.rsplit(".", 1)[0] for companion in COMPANIONS}
CORES = (rr.resolve_core("v109"), rr.resolve_core("v110"))
HERE = Path(__file__).resolve().parent
Json = dict[str, Any]
CLASS4_TRACES = {
    **{f"v81/case/t2_stage{stage}": f"{P}f1099b.covered-st-txn.proceeds" for stage in range(1, 5)},
    **{f"v81/case/t3_stage{stage}": f"{P}f1099b.covered-w-st-txn.proceeds" for stage in range(1, 4)},
}
CLASS4_CLOSURES = {f"v84/matrix/m_absence_covered-{term}": term for term in ("lt", "st")}


def sale_column(sale_type: str, column: str, sale: Json) -> Decimal | None:
    if column != "adjustment":
        amount = sale.get(column)
    elif ".covered-w-" in sale_type:
        amount = sale.get("box_1g_wash_sale_disallowed_amount")
    else:
        amount = sale.get("wash_disallowed")
        if ".code-b-" in sale_type:
            basis, corrected = sale.get("basis"), sale.get("corrected_basis")
            if amount is None or basis is None or corrected is None:
                return None
            return Decimal(str(basis)) - Decimal(str(corrected)) + Decimal(str(amount))
    return Decimal(str(amount)) if amount is not None else None


def current_sale_findings(acts: rr.Acts) -> dict[str, Json]:
    """Fold the five act kinds in the recorded corpus for the census.

    Empty families and explicitly removed members contribute no current sale.
    The real coordinator independently validates each migrated act list.
    """
    current: dict[str, Json] = {}
    for act in acts:
        member = act["payload"].get("member", {})
        if member.get("action") == "remove":
            current.pop(member["fact_id"], None)
        finding = act_finding(act)
        fact_id = finding.get("fact_id", "")
        if fact_id.partition("|")[0] in COMPANIONS | SALE_TYPES:
            current[fact_id] = finding
    return current


def census(acts: rr.Acts) -> Json:
    current = current_sale_findings(acts)
    classes: dict[str, list[list[str | None]]] = {}
    for fact_id, finding in current.items():
        fact_type, _, keys = fact_id.partition("|")
        if fact_type in COMPANIONS:
            sale_type, column = fact_type.rsplit(".", 1)
            if f"{sale_type}|{keys}" not in current:
                classes.setdefault("orphaned", []).append([sale_type, column, None, str(finding["value"])])
            continue
        for column in ("proceeds", "basis", "adjustment"):
            companion = f"{fact_type}.{column}"
            if companion not in COMPANIONS:
                continue
            expected = sale_column(fact_type, column, finding["value"])
            if expected is None:
                continue
            row = current.get(f"{companion}|{keys}")
            if row is None:
                classes.setdefault("missing", []).append([fact_type, column, str(expected), None])
            elif row["value"] is not None and Decimal(str(row["value"])) != expected:
                classes.setdefault("disagreeing", []).append([fact_type, column, str(expected), str(row["value"])])
    return classes


def check_migration(legacy: rr.Acts, candidate: rr.Acts) -> None:
    retired = migration_surface()
    if any(
        act_finding(act).get("fact_id", "").partition("|")[0] in retired.retired_facts
        or act["payload"].get("family", {}).get("id") in retired.retired_members
        for act in candidate
    ):
        raise ValueError("migration retained a retired fact or family")
    before = {
        fact_id: finding for fact_id, finding in current_sale_findings(legacy).items()
        if fact_id.partition("|")[0] in SALE_TYPES
    }
    if before != current_sale_findings(candidate):
        raise ValueError("migration changed the current sale findings")


def check_sale_publications(saved: Json, acts: rr.Acts) -> int:
    """Check every published column amount and its pin to its exact sale."""
    current = current_sale_findings(acts)
    found = 0
    for finding in saved["findings"].values():
        symbol, _, fact_id = finding["symbol"].partition("|")
        sale_type, sep, column = symbol.rpartition(".derived-")
        if not sep or sale_type not in SALE_TYPES:
            continue
        sale = current.get(fact_id)
        if sale is None or sale_type != fact_id.partition("|")[0]:
            raise ValueError("column publication has no current sale")
        expected = sale_column(sale_type, column, sale["value"])
        if expected is None or expected != Decimal(finding["value"]):
            raise ValueError("published column differs from its sale")
        if not any(pin["id"] == sale["id"] and pin["role"] == "input" for pin in finding["pins"]):
            raise ValueError("published column does not pin its exact sale")
        found += 1
    return found


def comparable_value(value: Any) -> Any:
    if not isinstance(value, dict) or "itemizations" not in value:
        return value
    return [
        [part["part_id"], [
            [rows["row_sum"], sorted(row["value"] for row in rows["rows"])]
            for rows in part["row_sets"]
        ]]
        for part in value["itemizations"]
    ]


def rows(saved: Json) -> dict[tuple[str, str], Json]:
    old, new = members("v109"), members("v110")
    changed_ids = old.keys() ^ new.keys()
    out = {}
    for row in saved["report"]["dispositions"]:
        name = row["artifact_id"]
        if name in changed_ids:
            continue
        subject = (row.get("symbol") or "").partition("|")[2]
        key = (name, subject)
        if key in out:
            raise ValueError(f"nonunique retained disposition for {name}")
        out[key] = row
    return out


def rule_result(saved: Json, row: Json | None) -> list[Any] | None:
    if row is None:
        return None
    value = saved["findings"].get(row.get("finding_id"), {}).get("value")
    return [row["disposition"], row.get("code"), comparable_value(value)]


def page_results(saved: Json) -> Json:
    return {
        section["field"]["id"]: [section["resolved"].get(key) for key in ("disposition", "code", "value")]
        for section in saved["model"]["sections"]
    }


def changes(before: Json, after: Json) -> list[Json]:
    old, new = rows(before), rows(after)
    deltas = []
    for key in sorted(old.keys() | new.keys()):
        left, right = rule_result(before, old.get(key)), rule_result(after, new.get(key))
        if left != right:
            deltas.append({"rule": list(key), "v109": left, "v110": right})
    old_page, new_page = page_results(before), page_results(after)
    for field in sorted(old_page.keys() | new_page.keys()):
        if old_page.get(field) != new_page.get(field):
            deltas.append({"field": field, "v109": old_page.get(field), "v110": new_page.get(field)})
    return deltas


def compare_case(key: str, acts: rr.Acts, cores: tuple[Any, Any]) -> Json:
    legacy, successor = cores
    migrated = migrate_recorded_acts(acts)
    check_migration(acts, migrated)
    before = rr.saved_output(legacy, acts, "demo.track3.replay", capture_publications=True)
    after = rr.saved_output(successor, migrated, "demo.track3.replay", capture_publications=True)
    result: Json = {
        "baseline": before["outcome"], "candidate": after["outcome"], "classes": sorted(census(acts)),
    }
    for label, saved in (("baseline", before), ("candidate", after)):
        if saved["outcome"] != "success":
            fingerprint = rr.failure_snapshot(saved["outcome"], saved["error"], saved["message"])
            result[label + "_error"] = saved["error"]
            result[label + "_digest"] = rr.snapshot_sha256(fingerprint)
            result[label + "_retired"] = sorted(fact for fact in COMPANIONS if fact in saved["message"])
    if after["outcome"] == "success":
        result["sale_publications"] = check_sale_publications(after, migrated)
    if before["outcome"] == after["outcome"] == "success":
        result["changes"] = changes(before, after)
    return result


def check_keys(expected: set[str], observed: set[str]) -> None:
    if expected != observed:
        raise ValueError("recorded replay omitted or added an act list")


def sha(value: Any) -> str:
    return sha256(json.dumps(value, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def summarize(result: Json, census_rows: Json) -> Json:
    check_keys(set(census_rows["keys"]), set(result))
    legacy = dict(Counter(row["baseline"] for row in result.values()))
    if legacy != OUTCOMES or sha(sorted(key for key, row in result.items() if row["baseline"] == "error")) != ERROR_KEYS:
        raise ValueError("v109 outcome census or error keys differ from the pinned corpus")
    out = {"v109": legacy, "v110": dict(Counter(row["candidate"] for row in result.values()))}
    delta = {}
    for key, row in sorted(result.items()):
        if row["classes"] != sorted(census_rows["classes"].get(key, {})):
            raise ValueError(f"census/replay class mismatch: {key}")
        if (row["baseline"] != row["candidate"] or row.get("changes")
                or row.get("baseline_digest") != row.get("candidate_digest")):
            delta[key] = row
    return {
        "lists": len(result), "outcomes": out,
        "published_sale_columns": sum(row.get("sale_publications", 0) for row in result.values()),
        "changed": delta,
    }


def references(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from references(child)
    elif isinstance(value, list):
        for child in value:
            yield from references(child)


@cache
def dependency_edges() -> dict[str, set[str]]:
    edges = defaultdict(set)
    metadata = {"id", "notes", "title", "scope", "version", "citation", "citations", "publishes", "schema"}
    for core in CORES:
        for name, body in members(core.version).items():
            for ref in references({key: value for key, value in body.items() if key not in metadata}):
                edges[ref].add(name)
            if "publishes" in body:
                edges[name].add(body["publishes"])
    for sale, family in SALE_FAMILIES.items():
        name = family["id"]
        edges[sale].add(name)
        edges[name].update((f"{name}.member-validation.synthesized", f"{name}.member-validation"))
    return dict(edges)


@cache
def downstream(seeds: tuple[str, ...]) -> frozenset[str]:
    edges = dependency_edges()
    pending, visited = list(seeds), set(seeds)
    while pending:
        unseen = edges.get(pending.pop(), set()) - visited
        visited.update(unseen)
        pending.extend(unseen)
    return frozenset(visited)


def validate_changed_dependents(key: str, classes: Json, deltas: list[Json]) -> None:
    seeds = set()
    for columns in classes.values():
        for sale, column, *_ in columns:
            seeds.update((sale, f"{sale}.{column}", f"{SALE_FAMILIES[sale]['id']}-{column}"))
    reachable = downstream(tuple(sorted(seeds)))
    for delta in deltas:
        citizen = delta["field"] if "field" in delta else delta["rule"][0]
        if citizen not in reachable:
            raise ValueError(f"changed result has no dependency on the named sale: {key} {citizen}")


def validate_departures(summary: Json, census_rows: Json) -> None:
    departed = summary["changed"]
    outside = {key for key, row in departed.items() if not row["classes"]}
    class4 = CLASS4_TRACES.keys() | CLASS4_CLOSURES.keys()
    if outside != class4:
        raise ValueError(f"unexplained replay differences: {sorted(outside ^ class4)}")
    for key, companion in CLASS4_TRACES.items():
        row = departed[key]
        if (row["baseline"], row["candidate"], row.get("baseline_error"), row.get("baseline_retired")) != (
            "error", "success", "FindingModelError", [companion],
        ):
            raise ValueError(f"class 4 historical companion did not explain the change: {key}")
    for key, term in CLASS4_CLOSURES.items():
        row = departed[key]
        expected = [
            {
                "rule": [f"{P}rule.f1099b-covered-{term}-{column}-subtotal", ""],
                "v109": ["published", None, "0"],
                "v110": ["blocked", "SOURCE_SET_UNCLOSED", None],
            }
            for column in ("basis", "proceeds")
        ]
        if (row["baseline"], row["candidate"], row["changes"]) != ("success", "success", expected):
            raise ValueError(f"class 4 companion closures did not explain the change: {key}")
    for key, row in departed.items():
        if row["classes"]:
            validate_changed_dependents(key, census_rows["classes"][key], row.get("changes", []))
        if row["baseline"] != row["candidate"] and key not in CLASS4_TRACES:
            orphaned = census_rows["classes"].get(key, {}).get("orphaned", [])
            facts = {f"{sale_type}.{column}" for sale_type, column, *_ in orphaned}
            if ((row["baseline"], row["candidate"]) != ("error", "success")
                    or not facts.intersection(row.get("baseline_retired", []))):
                raise ValueError(f"an outcome changed without the named orphaned companion: {key}")


def outcome_pins(summary: Json, census_rows: Json) -> Json:
    return {
        **{field: summary[field] for field in ("lists", "outcomes", "published_sale_columns")},
        "census_sha256": sha(census_rows["classes"]),
        "changed": {key: sha(row) for key, row in summary["changed"].items()},
    }


def prepare(inputs: Path, shards: int) -> None:
    inputs.mkdir(parents=True, exist_ok=True)
    recorded = rr.recorded_lists()
    classes = {key: results for key, acts in recorded if (results := census(acts))}
    write(inputs / "census.json", {"keys": [key for key, _ in recorded], "classes": classes})
    for index in range(shards):
        with (inputs / f"input-{index}.json").open("w") as stream:
            json.dump(recorded[index::shards], stream, separators=(",", ":"))


def write(path: Path, value: Any) -> None:
    data = json.dumps(value, indent=2, sort_keys=True) + "\n"
    rr._check_no_local_paths(data, "Track 3 evidence")
    path.write_text(data, encoding="utf-8")


def controls() -> None:
    from track2_sales import Case, make_acts

    original = make_acts(Case("demo.track3.recorded", "no1099b", "st"))
    companion = next(act for act in original
                     if act_finding(act).get("fact_id", "").partition("|")[0]
                     == f"{P}f8949.no1099b-st-txn.proceeds")
    act_finding(companion)["value"] = 1500
    migrated = migrate_recorded_acts(original)
    check_migration(original, migrated)
    wrong_amount = deepcopy(migrated)
    sale = next(act_finding(act) for act in wrong_amount
                if act_finding(act).get("fact_id", "").partition("|")[0] in SALE_TYPES)
    sale["value"]["proceeds"] = act_finding(companion)["value"]
    checks = (
        (lambda: check_migration(original, [*migrated, companion]), "retained a retired fact"),
        (lambda: check_migration(original, wrong_amount), "changed the current sale findings"),
        (lambda: check_keys({"demo.recorded-a", "demo.recorded-b"}, {"demo.recorded-a"}), "omitted or added"),
    )
    for exercise, expected in checks:
        try:
            exercise()
        except ValueError as error:
            assert expected in str(error)
        else:
            raise AssertionError(f"control was admitted: {expected}")
    good = rr.saved_output(CORES[1], migrated, "demo.track3.sale-wins", capture_publications=True)
    assert good["outcome"] == "success" and check_sale_publications(good, migrated) == 3
    wrong = rr.saved_output(CORES[1], wrong_amount, "demo.track3.companion-wins", capture_publications=True)
    assert wrong["outcome"] == "success"
    try:
        check_sale_publications(wrong, migrated)
    except ValueError as error:
        assert str(error) == "published column differs from its sale"
    else:
        raise AssertionError("the live replay accepted a companion amount")
    legacy_companion_control()
    print("Rejected retained-companion, companion-wins, and skipped-list controls.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    census_parser = commands.add_parser("census")
    census_parser.add_argument("directory", type=Path)
    census_parser.add_argument("--shards", type=int, default=3)
    shard_parser = commands.add_parser("replay")
    shard_parser.add_argument("input", type=Path)
    shard_parser.add_argument("part", type=Path)
    shard_parser.add_argument("--workers", type=int, default=3)
    compare_parser = commands.add_parser("compare")
    compare_parser.add_argument("census", type=Path)
    compare_parser.add_argument("summary", type=Path)
    compare_parser.add_argument("parts", nargs="+", type=Path)
    compare_parser.add_argument("--pins", type=Path, default=HERE / "track3-replay-pins.json")
    compare_parser.add_argument("--capture-pins", type=Path)
    commands.add_parser("controls")
    args = parser.parse_args()
    if args.command == "census":
        prepare(args.directory, args.shards)
    elif args.command == "replay":
        rr.replay(json.loads(args.input.read_bytes()), CORES, compare_case, workers=args.workers, part=args.part)
    elif args.command == "compare":
        census_rows = json.loads(args.census.read_bytes())
        summary = summarize(collect(args.parts), census_rows)
        write(args.summary, summary)
        validate_departures(summary, census_rows)
        pins = outcome_pins(summary, census_rows)
        if args.capture_pins:
            write(args.capture_pins, pins)
        elif pins != json.loads(args.pins.read_bytes()):
            raise ValueError("recorded migration outcome pins changed")
        print(summary["lists"], summary["outcomes"], len(summary["changed"]))
    else:
        controls()


if __name__ == "__main__":
    main()
