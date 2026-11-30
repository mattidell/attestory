"""Full-surface replay of every recorded and synthetic list: core v110 against the scratch successor.

Evidence for answers-record-proves P0. Synthetic demo.* data only. Run from
the repository root (the scratch directory is one ``scratch_core.py`` built,
outside the repository):

    E=docs/phases/engine-breadth/milestones/answers-record-proves-evidence
    PYTHONPATH=. python3 $E/replay.py prepare <inputs dir> --shards 3
    # one per shard, in parallel
    PYTHONPATH=. python3 $E/replay.py replay <inputs dir>/input-0.json <parts dir>/part-0.json <scratch> --workers 3
    PYTHONPATH=. python3 $E/replay.py compare <parts dir>/part-*.json            # checks the committed pins
    PYTHONPATH=. python3 $E/replay.py compare <parts>... --capture-pins           # rewrites them
    PYTHONPATH=. python3 $E/replay.py controls <scratch> <answer-blind scratch>

Each list runs through the real ``live_coordinate_run`` on both cores. Per
list and core the census keeps the outcome, the error class and its message
prefix, and each page field's disposition and value. The full-surface
snapshots (``tools/recorded_replay``) are compared with the declared
expectations below; any difference no expectation names fails the list.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
for entry in (str(REPO), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from tools import recorded_replay as rr  # noqa: E402

P = "tax.us.2025."
PINS = HERE / "replay-pins.json"
SUMMARY = HERE / "replay-summary.json"
Json = dict[str, Any]

# The successor members (scratch_core.CONSUMERS) and the citizens it adds.
REPLACED = {
    P + "rule.form1040-line2a": ("v4", "v5"),
    P + "rule.form1040-line12e": ("v4", "v5"),
    P + "rule.ctc-sch8812-line-6": ("v2", "v3"),
    P + "rule.odc-dependent-present": ("v1", "v2"),
    P + "rule.odc-child-marked-conflict": ("v1", "v2"),
    P + "rule.odc-relative-marked-conflict": ("v1", "v2"),
}
ANSWERS = (P + "line2a-scope.no-f1099int-tax-exempt", P + "ctc.no-other-dependent", P + "f1098-scope.no-mortgage-statement")
ADDED_SYMBOLS = (
    P + "line2a-scope.f1099int-tax-exempt-effective", P + "ctc.other-dependent-effective",
    P + "f1098-scope.mortgage-statement-effective", P + "f1099int.b8-recorded-amount",
    P + "odc.other-dependent-marked-rows", P + "f1098.statement-recorded-rows",
)
CONSUMER_SYMBOLS = (
    P + "deductions.line-12e", P + "tax-exempt-interest.line2a-total", P + "ctc.sch8812.line-6",
    P + "odc.dependent-present", P + "odc.child-marked-conflict", P + "odc.relative-marked-conflict",
)
ADDED_RULES = tuple(P + "rule." + symbol[len(P):] for symbol in ADDED_SYMBOLS)


# A derived alias is ``finding~<symbol>~<10 hex>``; a per-subject symbol
# carries ``|`` and its keys, and never ``~``.
HASH = re.compile(r"(finding~[^~\s\"]+)~[0-9a-f]{10}(?![0-9a-f])")


SITE = re.compile(r"(citationSites\[)([^\]]+-src-\d+)(\])")


def stripped(snap: Json) -> Json:
    """The snapshot with two positional artifacts of the snapshot tool removed.

    ``recorded_replay`` aliases a derived finding by its symbol and a hash of
    its inputs' shape, so a consumer that reads a new derived input re-aliases
    every finding downstream of it although none of their values, versions or
    pins by role changed. The hash is removed. A page citation site is named
    by its position (``line-X-src-N``), so one added site renames every later
    one; a site is named by the pin it cites instead. Every attribute is
    kept; records left with one name are numbered in record order.
    """
    pin_of: dict[str, str] = {}
    for _kind, ident, attribute, value in snap["records"]:
        found = SITE.search(ident)
        if found and attribute == "pinId" and found.group(0) == ident[found.start():found.end()]:
            pin_of.setdefault(found.group(2), str(value))

    def site(text: str) -> str:
        return SITE.sub(lambda m: m.group(1) + "site:" + pin_of.get(m.group(2), m.group(2)) + m.group(3), text)

    out: list[list[Any]] = []
    seen: Counter[tuple[str, str, str]] = Counter()
    for kind, ident, attribute, value in snap["records"]:
        key = (kind, HASH.sub(r"\1", site(ident)), HASH.sub(r"\1", attribute))
        seen[key] += 1
        ident2 = key[1] if seen[key] == 1 else f"{key[1]}#dup{seen[key]}"
        text = json.dumps(value)
        out.append([kind, ident2, key[2], json.loads(HASH.sub(r"\1", text))])
    return {**snap, "records": out}


def snap(saved: Json) -> Json:
    """The stripped snapshot of one saved output, with section roots resolved.

    ``sectionRoots[*].root`` is a position in ``explanationGraph.roots``;
    added roots shift it. The root is replaced by the graph node it names, so
    a section that points at another node still differs.
    """
    if saved["outcome"] != "success":
        return rr.failure_snapshot(saved["outcome"], saved["error"], saved["message"])
    model = json.loads(json.dumps(saved["model"]))
    roots = (model.get("explanationGraph") or {}).get("roots") or []
    for entry in (model.get("sectionRoots") or {}).values():
        index = entry.get("root") if isinstance(entry, dict) else None
        if isinstance(index, int) and not isinstance(index, bool) and 0 <= index < len(roots):
            entry["root"] = roots[index].get("target")
    return stripped(rr.snapshot(model, saved["report"]))


def answer_finding_ids(acts: rr.Acts) -> list[str]:
    """Ids of every recorded finding of the three answers, for the pin expectation."""
    ids = []
    for act in acts:
        payload = act.get("payload") if isinstance(act, dict) else None
        finding = payload.get("finding") if isinstance(payload, dict) else None
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).split("|")[0] in ANSWERS:
            ids.append(str(finding["id"]))
    return ids


def expectations(base: str, successor: str, answer_ids: list[str] = ()) -> list[rr.Expectation]:
    """Every difference the design predicts on a list both cores run. Nothing broader."""
    out = [rr.version_change(P + "package.core-calculations", base, successor, "adoption version")]
    out += [rr.version_change(rule, old, new, f"consumer version {rule[len(P):]}") for rule, (old, new) in REPLACED.items()]
    added = "|".join(map(re.escape, ADDED_SYMBOLS + ADDED_RULES))
    # The effective answers and presence helpers are new derived nodes, edges and rows.
    out.append(rr.Expectation(("graph", "row", "model", "page"), r".*", rf"(?:{added})", "added",
                              note="effective answer or presence helper added"))
    # A consumer's edge or pin to the person's answer now goes to its effective answer.
    out.append(rr.Expectation(("model",), rf"dispositionNodes\.(?:{added})\..*", "", "added",
                              note="effective answer or presence helper added"))
    consumers = "|".join(map(re.escape, CONSUMER_SYMBOLS))
    out.append(rr.Expectation(("model",), rf"dispositionNodes\.(?:{consumers})\.children", "", "changed",
                              note="consumer requires the effective answer"))
    if answer_ids:
        ids = "|".join(map(re.escape, answer_ids))
        out.append(rr.Expectation(("graph", "row", "model", "page"), r".*", rf"(?:{ids})", "removed",
                                  note="consumer no longer pins the answer directly"))
        out.append(rr.Expectation(("graph",), r".*", rf"explanationGraph\.nodes\.input:(?:{ids})", "added",
                                  note="answer read by its effective answer where no consumer read it"))
        out.append(rr.Expectation(("page",), r".*", rf"citationSites\[site:(?:{ids})\]", "added",
                                  note="line 12e cites the Form 1098 answer again on the statement path"))
    consumer_rules = "|".join(map(re.escape, REPLACED))
    out.append(rr.Expectation(("row", "model"), r"missing", rf"(?:{consumer_rules})\]", "changed",
                              note="a blocked consumer names the effective answer it waits on"))
    # A consumer blocked on its effective answer stops at requires, before the
    # reads v110 made on the way to the same block, so its row pins less.
    out.append(rr.Expectation(("row", "model"), r"(?:id|role|version|origin)", rf"(?:{consumer_rules})\]/pins\[", "removed",
                              note="a consumer blocked on its effective answer pins only what it read"))
    out.append(rr.Expectation(("row", "model"), r"pins(?:@order)?", rf"(?:{consumer_rules})\]$", None,
                              note="a consumer blocked on its effective answer pins only what it read"))
    # A citation site's id is its position; an added site renumbers the later ones.
    out.append(rr.Expectation(("page",), r"siteId", r"citationSites\[site:", "changed",
                              note="citation site renumbered after an added site"))

    out.append(rr.Expectation(("graph", "row", "model", "page"), r".*", rf"(?:{added})", "removed",
                              note="effective answer replaced in a re-numbered list"))
    # Lists that gained the added items, or lost an answer pin, record a new order.
    out.append(rr.Expectation(("graph", "row", "model", "page", "attachment"), r"(?:.*\.)?(?:[A-Za-z]+@order|@order)", "",
                              "changed", note="list order with added or removed items"))
    return out


def _sections(saved: Json) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {}
    for section in saved["model"].get("sections") or []:
        resolved = section.get("resolved") or {}
        value = resolved.get("value")
        reasons = [str(r.get("sentence")) for r in resolved.get("reasons") or [] if isinstance(r, dict)]
        out[str(section.get("id"))] = [resolved.get("disposition"), None if value is None else str(value), reasons]
    return out


EFFECTIVE_OF = dict(zip(ANSWERS, ADDED_SYMBOLS[:3]))
HELPER_OF = dict(zip(ANSWERS, ADDED_SYMBOLS[3:]))


def answer_status(saved: Json) -> Json:
    """Per answer, how the successor's effective answer resolved, from the run's own publications.

    ``answered`` (it pins an assertion), ``proved`` (it pins the helper), or
    ``asked`` (no publication); with the effective value and the helper value.
    """
    findings = saved.get("findings") or {}
    by_symbol = {str(f.get("symbol")): f for f in findings.values()}
    out: Json = {}
    for answer in ANSWERS:
        effective = by_symbol.get(EFFECTIVE_OF[answer])
        helper = by_symbol.get(HELPER_OF[answer])
        if effective is None:
            how = "asked"
        elif any(str(pin.get("id")) == (helper or {}).get("id") for pin in effective.get("pins", [])):
            how = "proved"
        else:
            how = "answered"
        out[answer[len(P):]] = {"how": how, "value": None if effective is None else effective.get("value"),
                                "helper": None if helper is None else helper.get("value")}
    return out


def _result(saved: Json) -> Json:
    if saved["outcome"] != "success":
        message = rr.LOCAL_PATH.sub("<path>", str(saved.get("message", "")))
        return {"outcome": saved["outcome"], "error": saved.get("error"), "message": message[:200]}
    return {"outcome": "success", "fields": _sections(saved)}


def _with_status(saved: Json) -> Json:
    out = _result(saved)
    if saved["outcome"] == "success":
        out["answers"] = answer_status(saved)
    return out


def migrated(acts: rr.Acts) -> rr.Acts:
    """The list as a workspace that adopted v110 holds it (sale-amounts-once Track 3)."""
    from tools.sale_amounts_migration import migrate_recorded_acts
    return migrate_recorded_acts(acts)


def compare_case(key: str, acts: rr.Acts, cores: tuple[Any, Any], expected: list[Any] | None = None) -> Json:
    import scratch_core
    run_id = "demo.arp." + hashlib.sha256(key.encode()).hexdigest()[:20]
    try:
        acts = migrated(acts)
    except Exception as exc:  # noqa: BLE001 - a list that cannot adopt v110 records why, on both cores
        failure = {"outcome": "error", "error": "migration:" + type(exc).__name__, "message": str(exc)}
        base = successor = failure
    else:
        base = rr.saved_output(cores[0], acts, run_id)
        with scratch_core.scratch_loader(rr.resolve_core(cores[1]).version):
            successor = rr.saved_output(cores[1], acts, run_id, capture_publications=True)
    snaps = [snap(s) for s in (base, successor)]
    specs = expected if expected is not None else expectations(
        rr.resolve_core(cores[0]).version, rr.resolve_core(cores[1]).version, answer_finding_ids(acts))
    verdict = rr.classify_full(snaps[0], snaps[1], specs)
    unexpected = verdict.pop("unexpected")
    return {
        "results": [_result(base), _with_status(successor)],
        "class": verdict["class"], "differences": verdict["differences"],
        "expected_by_note": verdict["expected_by_note"],
        "unexpected_total": len(unexpected), "unexpected": unexpected[:12],
        "sha256": [rr.snapshot_sha256(s) for s in snaps],
    }


class Compare:
    """Picklable per-list function for ``rr.replay``."""

    def __call__(self, key: str, acts: rr.Acts, cores: tuple[Any, Any]) -> Json:
        return compare_case(key, acts, cores)


def synthetic_lists() -> list[tuple[str, rr.Acts]]:
    import probe
    out = []
    for case_id, _question, builder in probe.case_table():
        try:
            out.append((f"synthetic/{case_id}", probe.complete(builder())))
        except Exception:  # noqa: BLE001 - a pair admission refuses while the list is built
            continue
    return out


def prepare(directory: Path, shards: int) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    lists = rr.recorded_lists() + synthetic_lists()
    for index in range(shards):
        with (directory / f"input-{index}.json").open("w") as stream:
            json.dump(lists[index::shards], stream, separators=(",", ":"))
    print(len(lists), "lists")


# A field that shows a number: a published value, or a computed zero.
PUBLISHED = ("published_value", "computed_zero")


def _field_changes(before: Json, after: Json) -> Json:
    """Page fields whose disposition or value moved, by kind of move."""
    a, b = before.get("fields", {}), after.get("fields", {})
    moves: dict[str, list[Any]] = {"newly_blocked": [], "newly_published": [], "value_changed": [],
                                   "reasons_changed": [], "other": []}
    for field in sorted(set(a) | set(b)):
        x, y = a.get(field), b.get(field)
        if x == y:
            continue
        published_before = x is not None and x[0] in PUBLISHED
        published_after = y is not None and y[0] in PUBLISHED
        if x is not None and y is not None and x[:2] == y[:2]:
            moves["reasons_changed"].append([field, x[2] if len(x) > 2 else None, y[2] if len(y) > 2 else None])
        elif published_before and published_after:
            moves["value_changed"].append([field, x[1], y[1]])
        elif published_before:
            moves["newly_blocked"].append([field, x[0] if x else None, y[0] if y else None])
        elif published_after:
            moves["newly_published"].append([field, y[1]])
        else:
            moves["other"].append([field, x, y])
    return {k: v for k, v in moves.items() if v}


def unexplained(moves: Json, answers: Json) -> str | None:
    """Why a list's page moves are not what the design allows, or None.

    A field may newly publish only where some answer was proved by the record.
    A field may newly block only where a recorded answer contradicts its
    record: a Form 1098 answer "no statement" beside a recorded statement.
    A blocked field's sentences may change only where some answer was not
    given. No published value may change.
    """
    hows = {name: row["how"] for name, row in answers.items()}
    if moves.get("value_changed"):
        return "a published value changed"
    if moves.get("other"):
        return "a non-published field changed disposition"
    if moves.get("newly_published") and "proved" not in hows.values():
        return "a field newly published with no proved answer"
    if moves.get("newly_blocked"):
        f1098 = answers.get("f1098-scope.no-mortgage-statement") or {}
        if not (f1098.get("how") == "answered" and f1098.get("value") == "true" and str(f1098.get("helper")) not in ("0", "None")):
            return "a field newly blocked without a Form 1098 contradiction"
    if moves.get("reasons_changed") and all(how == "answered" for how in hows.values()):
        return "a question changed on a fully answered list"
    return None


def summarize(parts: list[Path]) -> Json:
    results: Json = {}
    for part in parts:
        loaded = json.loads(part.read_text(encoding="utf-8"))
        results.update(loaded.get("results", loaded))
    outcomes: Counter[str] = Counter()
    errors: dict[str, list[Any]] = {}
    census: Json = {}
    classes: Counter[str] = Counter()
    unexpected: dict[str, Any] = {}
    unexplained_moves: dict[str, str] = {}
    for key in sorted(results):
        row = results[key]
        before, after = row["results"]
        outcomes[f"{before['outcome']}/{after['outcome']}"] += 1
        classes[row["class"]] += 1
        for label, result in (("base", before), ("successor", after)):
            if result["outcome"] != "success":
                errors.setdefault(key, []).append([label, result.get("error"), result.get("message", "")[:120]])
        moves = _field_changes(before, after)
        if moves:
            census[key] = {"answers": after.get("answers"), **moves}
            reason = unexplained(moves, after.get("answers") or {})
            if reason:
                unexplained_moves[key] = reason
        elif row["class"] == "unexpected":
            # No page field moved, so every difference must be a declared one.
            unexpected[key] = {"total": row["unexpected_total"], "samples": row["unexpected"][:4]}
    return {
        "lists": len(results), "outcomes": dict(sorted(outcomes.items())), "classes": dict(sorted(classes.items())),
        "errors": errors, "field_moves": census, "unexpected": unexpected, "unexplained_moves": unexplained_moves,
        "expected_by_note": dict(sorted(sum((Counter(r["expected_by_note"]) for r in results.values()), Counter()).items())),
    }


def pins_of(summary: Json) -> Json:
    """The pinned census: outcomes, error set, and every list whose page fields moved."""
    return {"lists": summary["lists"], "outcomes": summary["outcomes"], "classes": summary["classes"],
            "errors": summary["errors"], "field_moves": summary["field_moves"],
            "unexpected": sorted(summary["unexpected"]), "unexplained_moves": summary["unexplained_moves"]}


CONTROLS = HERE / "replay-controls.json"


def controls(scratch: Path, blind: Path) -> Json:
    """The comparison rejects what it must, and the census sees a newly blocked return.

    1. Each standard mutation of one successor output (``rr.standard_controls``)
       is classified with this replay's own stripping and expectations; each
       must fail.
    2. The synthetic lists replay against the ``answer-blind`` core, whose
       effective answers ignore a recorded answer. The census must report the
       answered base return's fields as newly blocked, which the real
       successor does not.
    """
    import scratch_core
    out: Json = {"mutations": {}, "answer_blind": {}}
    lists = dict(synthetic_lists())
    acts = migrated(lists["synthetic/ctc-child-agreed"])
    base_core, successor = rr.resolve_core("v110"), rr.resolve_core(scratch / "core.json")
    base = rr.saved_output(base_core, acts, "demo.arp.controls")
    with scratch_core.scratch_loader(successor.version):
        after = rr.saved_output(successor, acts, "demo.arp.controls")
    specs = expectations(base_core.version, successor.version, answer_finding_ids(acts))
    left = snap(base)
    assert rr.classify_full(left, snap(after), specs)["class"] != "unexpected"
    for name, entry in rr.standard_controls(after["model"], after["report"]).items():
        if not entry["available"] or entry["must"] != "reject":
            continue
        mutated = {"outcome": "success", "model": entry["model"], "report": entry["report"]}
        verdict = rr.classify_full(left, snap(mutated), specs)
        out["mutations"][name] = {"class": verdict["class"], "ok": verdict["class"] == "unexpected"}
    blind_core = rr.resolve_core(blind / "core.json")
    for key in ("synthetic/base", "synthetic/l2a-none-open-answered", "synthetic/ctc-none-open-answered",
                "synthetic/m1-stmt-agreed"):
        row = compare_case(key, lists[key], (base_core, blind_core))
        moves = _field_changes(*row["results"])
        real = _field_changes(*compare_case(key, lists[key], (base_core, successor))["results"])
        out["answer_blind"][key] = {
            "newly_blocked": len(moves.get("newly_blocked", [])),
            "successor_newly_blocked": len(real.get("newly_blocked", [])),
            "ok": bool(moves.get("newly_blocked")) and not real.get("newly_blocked"),
        }
    return out


def write(path: Path, value: Any) -> None:
    text = json.dumps(value, indent=1, sort_keys=True) + "\n"
    rr._check_no_local_paths(text, path.name)
    path.write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("directory", type=Path)
    prep.add_argument("--shards", type=int, default=3)
    shard = commands.add_parser("replay")
    shard.add_argument("input", type=Path)
    shard.add_argument("part", type=Path)
    shard.add_argument("scratch", type=Path)
    shard.add_argument("--workers", type=int, default=3)
    ctl = commands.add_parser("controls")
    ctl.add_argument("scratch", type=Path)
    ctl.add_argument("blind", type=Path, help="a scratch directory built with design answer-blind")
    comp = commands.add_parser("compare")
    comp.add_argument("parts", nargs="+", type=Path)
    comp.add_argument("--capture-pins", action="store_true")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.directory, args.shards)
    elif args.command == "controls":
        result = controls(args.scratch, args.blind)
        write(CONTROLS, result)
        bad = [k for part in result.values() for k, v in part.items() if not v["ok"]]
        print(json.dumps(result, indent=1))
        if bad:
            raise SystemExit(f"controls failed: {bad}")
    elif args.command == "replay":
        cores = (rr.resolve_core("v110"), rr.resolve_core(args.scratch / "core.json"))
        rr.replay(json.loads(args.input.read_bytes()), cores, Compare(), workers=args.workers, part=args.part)
    else:
        summary = summarize(args.parts)
        write(SUMMARY, summary)
        pins = pins_of(summary)
        if args.capture_pins:
            write(PINS, pins)
        elif pins != json.loads(PINS.read_text(encoding="utf-8")):
            raise SystemExit("replay census differs from the committed pins")
        print(json.dumps({k: summary[k] for k in ("lists", "outcomes", "classes")}),
              "field-moves", len(summary["field_moves"]), "unexpected", len(summary["unexpected"]))


if __name__ == "__main__":
    main()
