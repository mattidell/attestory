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
    COMPANIONS, act_finding, current_retired, members, migrate_recorded_acts, migration_surface,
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
    """Fold the recorded act kinds and the migration's removals for the census.

    Empty families, explicitly removed members and retracted findings
    contribute no current sale.
    The real coordinator independently validates each migrated act list.
    """
    current: dict[str, Json] = {}
    for act in acts:
        member = act["payload"].get("member", {})
        if member.get("action") == "remove":
            current.pop(member["fact_id"], None)
        if act["kind"] == "finding-retracted":
            retracted = act["payload"]["finding_id"]
            current = {fact_id: row for fact_id, row in current.items() if row["id"] != retracted}
        finding = act_finding(act)
        fact_id = finding.get("fact_id", "")
        if fact_id.partition("|")[0] in COMPANIONS | SALE_TYPES:
            current[fact_id] = finding
    return current


@cache
def zero_omitted_columns() -> frozenset[tuple[str, str]]:
    """Sale columns that v110 leaves off Form 8949 when zero, as v109 recorded no row for them."""
    return frozenset(
        tuple(row_set["rows"]["symbol"].rsplit(".derived-", 1))
        for part in members("v110")[f"{P}rule.attachment.f8949"]["itemizations"]
        for row_set in part["row_sets"] if row_set["rows"].get("omit_zero_rows")
    )


def census(acts: rr.Acts) -> Json:
    """Classes 1-3. A zero column v110 leaves off the page with no companion is no class:
    v109 recorded no adjustment row for it, and v110 itemizes none."""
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
            if row is None and expected == 0 and (fact_type, column) in zero_omitted_columns():
                continue
            if row is None:
                classes.setdefault("missing", []).append([fact_type, column, str(expected), None])
            elif row["value"] is not None and Decimal(str(row["value"])) != expected:
                classes.setdefault("disagreeing", []).append([fact_type, column, str(expected), str(row["value"])])
    return classes


def check_migration(legacy: rr.Acts, candidate: rr.Acts) -> None:
    """The product migration appends to the list, retires every companion and keeps the sale."""
    retired = migration_surface()
    if candidate[:len(legacy)] != legacy:
        raise ValueError("migration rewrote the recorded history")
    if current_retired(candidate):
        raise ValueError("migration retained a retired fact")
    adopted: dict[str, Json] = {}
    for act in candidate:
        if act["kind"] == "bundle-adoption":
            adopted[act["payload"]["bundle"]["id"]] = act["payload"]["bundle"]
    if any(name in retired.successor_bundles and body != retired.successor_bundles[name]
           for name, body in adopted.items()):
        raise ValueError("migration left a bundle on its v109 declaration")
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


def compare_case(key: str, acts: rr.Acts, cores: tuple[Any, Any], *, migrate=migrate_recorded_acts) -> Json:
    legacy, successor = cores
    try:
        migrated = migrate(acts)
    except Exception as exc:  # a list that cannot be folded cannot adopt v110; its error is the result
        migrated = None
        after = {"outcome": "error", "error": type(exc).__name__, "message": str(exc)}
    else:
        check_migration(acts, migrated)
        after = rr.saved_output(successor, migrated, "demo.track3.replay", capture_publications=True)
    before = rr.saved_output(legacy, acts, "demo.track3.replay", capture_publications=True)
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
        assert migrated is not None
        result["sale_publications"] = check_sale_publications(after, migrated)
    if before["outcome"] == after["outcome"] == "success":
        result["changes"] = changes(before, after)
    return result


def check_keys(expected: set[str], observed: set[str]) -> None:
    if expected != observed:
        raise ValueError("recorded replay omitted or added an act list")


def sha(value: Any) -> str:
    return sha256(json.dumps(value, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def check_error_signatures(result: Json) -> int:
    """An error on both cores must keep its class and path-masked message."""
    kept = 0
    for key, row in sorted(result.items()):
        if row["baseline"] == row["candidate"] == "error":
            if (row["baseline_error"], row["baseline_digest"]) != (row["candidate_error"], row["candidate_digest"]):
                raise ValueError(f"error signature changed on both-error list: {key}")
            kept += 1
    return kept


def summarize(result: Json, census_rows: Json) -> Json:
    check_keys(set(census_rows["keys"]), set(result))
    kept_errors = check_error_signatures(result)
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
        "lists": len(result), "outcomes": out, "kept_error_signatures": kept_errors,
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


def column_seeds(sale: str, column: str) -> set[str]:
    """The v110 derived column and the v109 companion and family for one sale column."""
    return {f"{sale}.derived-{column}", f"{sale}.{column}", f"{SALE_FAMILIES[sale]['id']}-{column}"}


def column_deltas(classes: Json) -> dict[tuple[str, str], Decimal]:
    """Each named sale column's contribution: the sale amount less the companion amount."""
    deltas: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for columns in classes.values():
        for sale, column, sale_amount, companion in columns:
            deltas[sale, column] += Decimal(sale_amount or 0) - Decimal(companion or 0)
    return dict(deltas)


def collected_columns(body: Any) -> list[tuple[str, str]]:
    names = {
        node["name"] if node.get("op") == "collect" else node.get("symbol")
        for node in nodes(body) if node.get("op") in {"collect", "collect_subject_results"}
    }
    return sorted(tuple(name.rsplit(".derived-", 1)) for name in names if name and ".derived-" in name)


def nodes(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child)


@cache
def line_columns() -> dict[str, tuple[str, ...]]:
    """Schedule D gain lines and totals, with the sale types each one sums."""
    h = rr._get_harness()
    lines: dict[str, list[str]] = defaultdict(list)
    terms = {"st": "7", "lt": "15"}
    for kind, names in {"covered": ("1a-gain", "8a-gain"), "w": ("1b", "8b"), "codeb": ("1b", "8b"),
                        "noncovered": ("2", "9"), "no1099b": ("3", "10")}.items():
        for term, line in zip(("st", "lt"), names, strict=True):
            sale = h.member_fact(kind, term)
            for name in (line, terms[term], "16"):
                lines[f"{P}rule.schedule-d-line{name}"].append(sale)
            if kind == "codeb":
                lines[f"{P}rule.f1099b-code-b-{term}-gain"].append(sale)
    return {name: tuple(sales) for name, sales in lines.items()}


@cache
def publishers() -> dict[str, str]:
    """The v110 rule that publishes each page field's symbol."""
    return {body["publishes"]: name for name, body in members("v110").items() if "publishes" in body}


@cache
def subtotal_columns() -> dict[str, list[tuple[str, str]]]:
    return {
        name: columns for name, body in members("v110").items()
        if name.endswith("-subtotal") and (columns := collected_columns(body))
    }


@cache
def part_columns() -> dict[tuple[str, str], tuple[str, str]]:
    found = {}
    for name in (f"{P}rule.attachment.f8949", f"{P}rule.attachment.schedule-d"):
        for part in members("v110")[name].get("itemizations", ()):
            columns = collected_columns(part)
            if len(columns) == 1:
                found[name, part["part_id"]] = columns[0]
    return found


@cache
def zero_omitted_parts() -> frozenset[tuple[str, str]]:
    """Parts whose derived rows leave a zero result off the page (``omit_zero_rows``)."""
    return frozenset(
        (name, part["part_id"])
        for name in (f"{P}rule.attachment.f8949", f"{P}rule.attachment.schedule-d")
        for part in members("v110")[name].get("itemizations", ())
        if any(row_set["rows"].get("omit_zero_rows") for row_set in part["row_sets"])
    )


NUMERIC = {"published", "published_value", "computed_zero", "closure_backed_zero"}


def number(result: list[Any] | None) -> Decimal | None:
    if not result or result[0] not in NUMERIC or isinstance(result[2], (list, dict)):
        return None
    if result[2] is None:
        return Decimal(0) if result[0] != "published" else None
    try:
        return Decimal(str(result[2]))
    except ArithmeticError:
        return None


def linear(expression: Any) -> dict[str, Decimal] | None:
    """Coefficients of an add/subtract tree of refs and constants, else None."""
    if isinstance(expression, (int, float)) and not isinstance(expression, bool):
        return {}
    if not isinstance(expression, dict):
        return None
    if expression.get("op") == "ref" and "field" not in expression:
        return {expression["name"]: Decimal(1)}
    terms = ([(1, arg) for arg in expression.get("args", ())] if expression.get("op") == "add"
             else [(1, expression.get("left")), (-1, expression.get("right"))] if expression.get("op") == "subtract"
             else None)
    if terms is None:
        return None
    out: dict[str, Decimal] = defaultdict(Decimal)
    for sign, term in terms:
        part = linear(term)
        if part is None:
            return None
        for name, coefficient in part.items():
            out[name] += sign * coefficient
    return dict(out)


@cache
def linear_rules() -> dict[str, dict[str, Decimal]]:
    """Rules whose value is the same linear combination of refs on both cores."""
    old, new = members("v109"), members("v110")
    found = {}
    for name in old.keys() & new.keys():
        if "value" in old[name] and "selection" not in new[name] and "selection" not in old[name]:
            form = linear(new[name]["value"])
            if form and form == linear(old[name]["value"]):
                found[name] = form
    return found


def expected_rows(name: str, before: list[Any], classes: Json) -> list[Any] | None:
    """Replace each named companion row by its sale amount, part by part.

    A part that omits zero rows itemizes a zero sale amount as no row, as v109
    itemized no row where the filer recorded no adjustment.
    """
    replaced = []
    for part_id, row_sets in before:
        column = part_columns().get((name, part_id))
        omits_zero = (name, part_id) in zero_omitted_parts()
        out = []
        for row_sum, values in row_sets:
            amounts = [Decimal(str(value)) for value in values]
            for rows in classes.values():
                for sale, sale_column, sale_amount, companion in rows:
                    if (sale, sale_column) != column:
                        continue
                    if companion is not None:
                        if Decimal(companion) not in amounts:
                            return None
                        amounts.remove(Decimal(companion))
                    if sale_amount is not None and not (omits_zero and Decimal(sale_amount) == 0):
                        amounts.append(Decimal(sale_amount))
            delta = sum(amounts, Decimal(0)) - sum((Decimal(str(value)) for value in values), Decimal(0))
            out.append([Decimal(str(row_sum)) + delta, sorted(amounts)])
        replaced.append([part_id, out])
    return replaced


def numeric_rows(value: list[Any]) -> list[Any]:
    return [[part_id, [[Decimal(str(row_sum)), sorted(Decimal(str(v)) for v in values)]
                       for row_sum, values in row_sets]] for part_id, row_sets in value]


def explain_changes(key: str, classes: Json, deltas: list[Json]) -> list[Json]:
    """Explain every change on a classed list by its named sale columns alone.

    Each changed result must depend on a named sale column (its v110 derived
    column, or the v109 companion and its family). A published subtotal,
    Schedule D gain line or total must move by exactly the named columns'
    sale amounts less their companion amounts. An itemization must replace
    exactly the named companion rows by the sale amounts. A rule that is the
    same sum of refs on both cores must move by its inputs' moves. A subtotal
    or line may change from blocked to published only when one of its sales
    has a missing or disagreeing companion, which blocked it on v109. Other
    changed results are dependents.
    """
    seeds = set()
    for columns in classes.values():
        for sale, column, *_ in columns:
            seeds |= column_seeds(sale, column)
    reachable = downstream(tuple(sorted(seeds)))
    contribution = column_deltas(classes)
    gain = {sale: contribution.get((sale, "proceeds"), Decimal(0)) - contribution.get((sale, "basis"), Decimal(0))
            + contribution.get((sale, "adjustment"), Decimal(0)) for sale in SALE_TYPES}
    unblocking = {sale for name in ("missing", "disagreeing") for sale, *_ in classes.get(name, ())}
    moved: dict[str, Decimal | None] = {}
    for delta in deltas:
        if "rule" in delta:
            old, new = number(delta["v109"]), number(delta["v110"])
            symbol = members("v110").get(delta["rule"][0], {}).get("publishes", delta["rule"][0])
            moved[symbol] = None if old is None or new is None else new - old
    table = []
    for delta in deltas:
        citizen = delta["field"] if "field" in delta else delta["rule"][0]
        if citizen not in reachable:
            raise ValueError(f"changed result has no dependency on a named sale column: {key} {citizen}")
        rule = publishers().get(citizen, citizen)
        before, after = delta["v109"], delta["v110"]
        old, new = number(before), number(after)
        expected: Decimal | None = None
        sales: tuple[str, ...] = ()
        check = "dependent"
        if rule in subtotal_columns():
            expected = sum((contribution.get(column, Decimal(0)) for column in subtotal_columns()[rule]), Decimal(0))
            sales, check = tuple(sale for sale, _ in subtotal_columns()[rule]), "subtotal"
        elif rule in line_columns():
            expected = sum((gain[sale] for sale in line_columns()[rule]), Decimal(0))
            sales, check = line_columns()[rule], "line"
        elif rule in linear_rules() and all(moved.get(ref, 0) is not None for ref in linear_rules()[rule]):
            expected = sum((coefficient * (moved.get(ref) or 0) for ref, coefficient in linear_rules()[rule].items()),
                           Decimal(0))
            check = "sum"
        elif before and after and before[0] == after[0] == "published" and isinstance(before[2], list):
            want = expected_rows(citizen, before[2], classes)
            if want != numeric_rows(after[2]):
                raise ValueError(f"itemized rows did not change by the named sale amounts: {key} {citizen}")
            check = "rows"
        if check in {"subtotal", "line", "sum"}:
            if old is not None and new is not None:
                if new - old != expected:
                    raise ValueError(f"{check} moved by {new - old}, not the sale amounts' {expected}: {key} {citizen}")
            elif check != "sum":
                if not (old is None and new is not None and unblocking & set(sales)):
                    raise ValueError(f"{check} changed disposition without a missing or disagreeing companion: {key} {citizen}")
                check += " unblocked"
            else:
                check = "dependent"
        table.append({"citizen": citizen, "page": "field" in delta, "check": check, "v109": before, "v110": after,
                      "expected_delta": None if expected is None or check.endswith(("unblocked", "dependent"))
                      else str(expected)})
    return table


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
            explain_changes(key, census_rows["classes"][key], row.get("changes", []))
        if row["baseline"] != row["candidate"] and key not in CLASS4_TRACES:
            orphaned = census_rows["classes"].get(key, {}).get("orphaned", [])
            facts = {f"{sale_type}.{column}" for sale_type, column, *_ in orphaned}
            if ((row["baseline"], row["candidate"]) != ("error", "success")
                    or not facts.intersection(row.get("baseline_retired", []))):
                raise ValueError(f"an outcome changed without the named orphaned companion: {key}")


def short(name: str) -> str:
    return name.removeprefix(P)


def shown(result: list[Any] | None, other: list[Any] | None) -> str:
    if result is None:
        return "absent"
    disposition, code, value = result
    if isinstance(value, list):
        compared = other is not None and isinstance(other[2], list)
        before = dict((part, rows) for part, rows in (other[2] if compared else []))
        parts = [
            part + " " + " ".join(f"{row_sum} [{', '.join(map(str, values))}]" for row_sum, values in rows)
            for part, rows in value
            if (before.get(part) != rows if compared else any(values for _, values in rows))
        ]
        value = "; ".join(parts) or "no itemized rows"
    return " ".join(str(item) for item in (disposition, code, value) if item is not None)


def change_table(summary: Json, census_rows: Json) -> str:
    """A readable table of every changed list: its named columns and each changed result."""
    lines = [
        "# Track 3 — changed recorded lists",
        "",
        "Generated by `track3_replay.py compare`; the compare step checks it.",
        "Amounts are the committed synthetic recorded corpus. Check names:",
        "`subtotal` and `line` move by the named sale amounts less their",
        "companion amounts; `sum` moves by its inputs' moves; `rows` replaces",
        "the named companion rows by the sale amounts; `unblocked` publishes",
        "where a missing or disagreeing companion blocked v109; `dependent`",
        "follows a checked result. `page` marks a saved-page field.",
        "",
    ]
    for key, row in sorted(summary["changed"].items()):
        classes = census_rows["classes"].get(key, {})
        lines += [f"## `{key}`", ""]
        if row["baseline"] != row["candidate"] or row.get("baseline_error"):
            lines += [f"Outcome: v109 {row['baseline']} ({row.get('baseline_error', '')}), "
                      f"v110 {row['candidate']}.", ""]
        if classes:
            lines += ["| Class | Sale | Column | Sale amount | Companion amount |", "| --- | --- | --- | --- | --- |"]
            lines += [f"| {name} | `{short(sale)}` | {column} | {amount} | {companion} |"
                      for name, columns in sorted(classes.items())
                      for sale, column, amount, companion in columns]
            lines.append("")
        explained = (explain_changes(key, classes, row.get("changes", [])) if classes else [
            {"citizen": delta.get("field") or delta["rule"][0], "page": "field" in delta, "check": "class 4",
             "v109": delta["v109"], "v110": delta["v110"], "expected_delta": None}
            for delta in row.get("changes", [])
        ])
        if explained:
            lines += ["| Result | Check | v109 | v110 | Expected change |", "| --- | --- | --- | --- | --- |"]
            lines += [
                f"| `{short(item['citizen'])}`{' (page)' if item['page'] else ''} | {item['check']} | "
                f"{shown(item['v109'], item['v110'])} | {shown(item['v110'], item['v109'])} | "
                f"{item['expected_delta'] or ''} |"
                for item in explained
            ]
            lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def explanation_controls(summary: Json, census_rows: Json) -> int:
    """Perturb real replay rows: a wrong amount, an unrelated result and a new error must fail."""
    rejected = 0
    for key, row in sorted(summary["changed"].items()):
        classes = census_rows["classes"].get(key)
        if not classes:
            continue
        for index, item in enumerate(explain_changes(key, classes, row.get("changes", []))):
            if item["check"] not in {"line", "subtotal"} or item["page"]:
                continue
            changes = deepcopy(row["changes"])
            changes[index]["v110"][2] = str(Decimal(changes[index]["v110"][2]) + 1)
            unrelated = deepcopy(row["changes"])
            seeds = {seed for columns in classes.values() for sale, column, *_ in columns
                     for seed in column_seeds(sale, column)}
            reachable = downstream(tuple(sorted(seeds)))
            unrelated[index]["rule"][0] = next(name for name in sorted(members("v110"))
                                               if name.startswith(P + "rule.") and name not in reachable)
            for mutant in (changes, unrelated):
                try:
                    explain_changes(key, classes, mutant)
                except ValueError:
                    rejected += 1
                else:
                    raise AssertionError(f"an unexplained change was admitted: {key}")
            break
        if rejected:
            break
    errors = {key: row for key, row in summary["changed"].items() if row["baseline"] == "error"}
    key, row = next(iter(sorted(errors.items())))
    try:
        check_error_signatures({key: {**row, "candidate": "error", "candidate_error": row["baseline_error"],
                                      "candidate_digest": "0" * 64}})
    except ValueError:
        rejected += 1
    else:
        raise AssertionError("a changed error signature was admitted")
    return rejected


def outcome_pins(summary: Json, census_rows: Json) -> Json:
    return {
        **{field: summary[field] for field in ("lists", "outcomes", "published_sale_columns", "kept_error_signatures")},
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


def skipped_return_controls() -> list[str]:
    """Run the real migration over real recorded lists, leaving one unmigrated.

    A classed and an unclassed list each left unmigrated, an unclassed list
    migrated but left on its v109 vocabularies, and a list dropped from the
    replay must each fail.
    """
    recorded = rr.recorded_lists()
    census_rows = json.loads((HERE / "track3-census.json").read_bytes())
    source, successor = members("v109"), migration_surface().successor_bundles
    changed = {name for name in source.keys() & successor.keys() if source[name] != successor[name]}
    classed = next(key for key, _ in recorded if "disagreeing" in census_rows.get(key, {}))
    unclassed = next(
        key for key, acts in recorded if key not in census_rows
        and any(act["payload"].get("bundle", {}).get("id") in changed for act in acts)
    )
    inputs = dict(recorded)
    refused = []
    unmigrated = ("retained a retired fact", "left a bundle on its v109")
    for skipped in (classed, unclassed):
        def migrate(acts: rr.Acts, skipped: str = skipped) -> rr.Acts:
            return deepcopy(acts) if acts is inputs[skipped] else migrate_recorded_acts(acts)
        for key in (classed, unclassed):
            if key == skipped:
                try:
                    compare_case(key, inputs[key], CORES, migrate=migrate)
                except ValueError as error:
                    assert str(error).removeprefix("migration ").startswith(unmigrated), error
                    refused.append(key)
                else:
                    raise AssertionError(f"an unmigrated recorded return was admitted: {key}")
            else:
                check_migration(inputs[key], migrate(inputs[key]))
    stale = migrate_recorded_acts(inputs[unclassed])
    for act in stale:
        if (bundle := act["payload"].get("bundle")) and bundle["id"] in changed:
            act["payload"]["bundle"] = source[bundle["id"]]
    try:
        check_migration(inputs[unclassed], stale)
    except ValueError as error:
        assert "left a bundle on its v109" in str(error)
        refused.append(unclassed)
    else:
        raise AssertionError("a recorded return left on its v109 vocabularies was admitted")
    keys = {key for key, _ in recorded}
    try:
        check_keys(keys, keys - {classed})
    except ValueError as error:
        assert "omitted or added" in str(error)
        refused.append(classed)
    else:
        raise AssertionError("a recorded return dropped from the replay was admitted")
    return refused


def skip_removal(original: rr.Acts, migrated: rr.Acts, fact_type: str) -> rr.Acts:
    """The migrated list without the appended act that retires ``fact_type``."""
    def retires(act: Json) -> bool:
        member = act["payload"].get("member", {})
        return member.get("action") == "remove" and member["fact_id"].partition("|")[0] == fact_type
    kept = [act for act in migrated[len(original):] if not retires(act)]
    if len(kept) != len(migrated) - len(original) - 1:
        raise AssertionError(f"the migration did not remove exactly one {fact_type}")
    return [*deepcopy(original), *deepcopy(kept)]


def companion_wins(migrated: rr.Acts, field: str, amount: Any) -> rr.Acts:
    """Append a correction that puts the companion's amount on the sale."""
    current = current_sale_findings(migrated)
    fact_id, sale = next((fact_id, row) for fact_id, row in sorted(current.items())
                         if fact_id.partition("|")[0] in SALE_TYPES)
    correction = {
        "schema": "act.v1", "act_id": "demo.track3.companion-wins", "kind": "assertion",
        "actor": migrated[-1]["actor"], "at": migrated[-1]["at"], "committed_against": len(migrated),
        "payload": {"finding": {**deepcopy(sale), "id": "demo.track3.companion-wins.sale",
                                "fact_id": fact_id, "value": {**sale["value"], field: amount}}},
    }
    return [*deepcopy(migrated), correction]


def controls() -> None:
    from track2_sales import Case, make_acts

    original = make_acts(Case("demo.track3.recorded", "no1099b", "st"))
    companion = next(act for act in original
                     if act_finding(act).get("fact_id", "").partition("|")[0]
                     == f"{P}f8949.no1099b-st-txn.proceeds")
    act_finding(companion)["value"] = 1500
    migrated = migrate_recorded_acts(original)
    check_migration(original, migrated)
    wrong_amount = companion_wins(migrated, "proceeds", act_finding(companion)["value"])
    rewritten = deepcopy(migrated)
    act_finding(next(act for act in rewritten if act_finding(act).get("fact_id", "").partition("|")[0]
                     in SALE_TYPES))["value"]["proceeds"] = 1500
    checks = (
        (lambda: check_migration(original, skip_removal(original, migrated, f"{P}f8949.no1099b-st-txn.proceeds")),
         "retained a retired fact"),
        (lambda: check_migration(original, wrong_amount), "changed the current sale findings"),
        (lambda: check_migration(original, rewritten), "rewrote the recorded history"),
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
    skipped = skipped_return_controls()
    print(f"Rejected retained-companion, companion-wins, and skipped-return controls ({len(skipped)} real lists).")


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
        assert explanation_controls(summary, census_rows) == 3
        pins = outcome_pins(summary, census_rows)
        table = change_table(summary, census_rows)
        rr._check_no_local_paths(table, "Track 3 change table")
        if args.capture_pins:
            write(args.capture_pins, pins)
            (HERE / "track3-changes.md").write_text(table, encoding="utf-8")
        elif pins != json.loads(args.pins.read_bytes()):
            raise ValueError("recorded migration outcome pins changed")
        elif table != (HERE / "track3-changes.md").read_text(encoding="utf-8"):
            raise ValueError("recorded migration change table changed")
        print(summary["lists"], summary["outcomes"], len(summary["changed"]))
    else:
        controls()


if __name__ == "__main__":
    main()
