"""Track 1 full-surface replay: committed core v110 against committed core v112.

Evidence for answers-record-proves Track 1. Synthetic demo.* data only. Reuses
P0's ``replay.py`` (stripping, snapshots, field census). The expected synthetic
page moves have exact residual deltas pinned by case and surface. The Form
1098 exception requires both current findings and a line 12e contradiction
block. Run from the repository root:

    E=docs/phases/engine-breadth/milestones/answers-record-proves-evidence
    PYTHONPATH=. python3 $E/replay.py prepare <inputs dir> --shards 3
    # one per shard, in parallel
    PYTHONPATH=. python3 $E/track1_replay.py replay <inputs>/input-0.json <parts>/part-0.json --workers 3
    PYTHONPATH=. python3 $E/track1_replay.py compare <parts>/part-*.json [--capture-pins]
    PYTHONPATH=. python3 $E/track1_replay.py controls <answer-blind scratch built by scratch_core.py>

Every list runs through the real ``live_coordinate_run`` on both committed
cores; nothing scratch is read except the answer-blind control core.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
for entry in (str(REPO), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from tools import recorded_replay as rr  # noqa: E402

_spec = importlib.util.spec_from_file_location("replay", HERE / "replay.py")
assert _spec is not None and _spec.loader is not None
p0: Any = importlib.util.module_from_spec(_spec)
sys.modules["replay"] = p0
_spec.loader.exec_module(p0)

P = p0.P
BASE, SUCCESSOR = "v110", "v112"
PINS = HERE / "track1-replay-pins.json"
SUMMARY = HERE / "track1-replay-summary.json"
CONTROLS = HERE / "track1-replay-controls.json"
Json = dict[str, Any]
F1098_ANSWER = P + "f1098-scope.no-mortgage-statement"
F1098_BOX1 = P + "f1098.box1-mortgage-interest"
F1098_RULE = P + "rule.form1040-line12e"
MOVE_DELTAS = HERE / "track1-move-deltas.json"
CONTRADICTION_CASE = "synthetic/m1-stmt-contradict"

# Form 1098 reads its closed family directly. The roster repair reads marks per person.
p0.ADDED_SYMBOLS = tuple(s for s in p0.ADDED_SYMBOLS if s != P + "f1098.statement-recorded-rows")
p0.ADDED_SYMBOLS += tuple(P + f"odc.{roster}-affirmative-mark" for roster in ("child", "relative"))
for roster in ("child", "relative"):
    p0.REPLACED[P + f"rule.odc-{roster}-marked-conflict"] = ("v1", "v3")
p0.ADDED_RULES = tuple(P + "rule." + symbol[len(P):] for symbol in p0.ADDED_SYMBOLS)
EFFECTIVE_OF = dict(zip(p0.ANSWERS, p0.ADDED_SYMBOLS[:3]))
HELPER_OF = {p0.ANSWERS[0]: P + "f1099int.b8-recorded-amount", p0.ANSWERS[1]: P + "odc.other-dependent-marked-rows"}


def mortgage_contradiction(acts: rr.Acts, after: Json, core: str) -> bool:
    """Check the actual rule disposition and both current halves of the contradiction."""
    if not any(
        row.get("artifact_id") == F1098_RULE
        and row.get("disposition") == "blocked"
        and row.get("code") == "F1098_SCOPE_CONTRADICTION"
        for row in (after.get("report") or {}).get("dispositions", [])
    ):
        return False
    from packages.kernel.currency import compute_currency
    from packages.kernel.findings import companion_registry_for_package, project
    from tools.sale_amounts_migration import CORE_ID, registry

    state = project(tuple(acts), companion_registry_for_package(registry(), (CORE_ID, core)))
    current = [state.findings[fid] for fid in compute_currency(state).current_finding_ids
               if fid in state.findings]
    return (
        any(f["fact_id"].partition("|")[0] == F1098_BOX1 for f in current)
        and any(f["fact_id"].partition("|")[0] == F1098_ANSWER and f["value"] is True for f in current)
    )


def answer_status(saved: Json, answer_ids: list[str]) -> Json:
    """Per answer: ``answered`` (pins a recorded answer), ``proved`` (published, pins none) or ``asked``."""
    findings = saved.get("findings") or {}
    by_symbol = {str(f.get("symbol")): f for f in findings.values()}
    ids = set(answer_ids)
    out: Json = {}
    for answer in p0.ANSWERS:
        effective = by_symbol.get(EFFECTIVE_OF[answer])
        helper = by_symbol.get(HELPER_OF.get(answer, ""))
        if effective is None:
            how = "asked"
        elif any(str(pin.get("id")) in ids for pin in effective.get("pins", [])):
            how = "answered"
        else:
            how = "proved"
        out[answer[len(P):]] = {"how": how, "value": None if effective is None else effective.get("value"),
                                "helper": None if helper is None else helper.get("value")}
    return out


def compare_case(key: str, acts: rr.Acts, cores: tuple[Any, Any]) -> Json:
    run_id = "demo.arp." + hashlib.sha256(key.encode()).hexdigest()[:20]
    try:
        acts = p0.migrated(acts)
    except Exception as exc:  # noqa: BLE001 - a list that cannot adopt v110 records why, on both cores
        failure = {"outcome": "error", "error": "migration:" + type(exc).__name__, "message": str(exc)}
        base = successor = failure
    else:
        base = rr.saved_output(cores[0], acts, run_id)
        successor = rr.saved_output(cores[1], acts, run_id, capture_publications=True)
    return result(key, acts, cores, base, successor)


def surface_deltas(differences: list[Json]) -> Json:
    """Fingerprint exact differences by surface, independent of comparison order."""
    by_kind: dict[str, list[str]] = {}
    for diff in differences:
        by_kind.setdefault(diff["kind"], []).append(json.dumps(diff, sort_keys=True, separators=(",", ":")))
    return {
        kind: {"count": len(rows), "sha256": hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()}
        for kind, rows in sorted(by_kind.items())
    }


def expectations(key: str, base: str, successor: str, answer_ids: list[str]) -> list[rr.Expectation]:
    specs: list[rr.Expectation] = p0.expectations(base, successor, answer_ids)
    for roster in ("child", "relative"):
        specs.append(rr.version_change(P + f"odc.{roster}-marked-conflict", "v2", "v3",
                                       "conflict finding carries a per-member mark pin"))
    if key == "synthetic/ctc-child-open-agreed":
        # The guard now reads the affirmative child box while the open roster
        # still holds the line. The source therefore enters the graph.
        mark = "demo.odc.box.demo-child-odc"
        identity = "^" + re.escape(f"explanationGraph.nodes.input:{mark}={mark}") + "$"
        node: Json = {"edges": [], "id": mark, "kind": "input", "produced_by": None,
                      "symbol": None, "value": "yes", "version": "v1"}
        specs.extend(rr.Expectation(("graph",), attribute, identity, "added", after=value,
                                    note="open roster conflict guard cites the recorded mark")
                     for attribute, value in node.items())
    return specs


def result(key: str, acts: rr.Acts, cores: tuple[Any, Any], base: Json, successor: Json) -> Json:
    answer_ids = p0.answer_finding_ids(acts)
    snaps = [p0.snap(s) for s in (base, successor)]
    base_version, version = (rr.resolve_core(core).version for core in cores)
    verdict = rr.classify_full(snaps[0], snaps[1], expectations(key, base_version, version, answer_ids))
    unexpected = verdict.pop("unexpected")
    before, after = p0._result(base), p0._result(successor)
    if successor["outcome"] == "success":
        after["answers"] = answer_status(successor, answer_ids)
        after["f1098_contradiction"] = mortgage_contradiction(acts, successor, version)
    report_kinds = {"row", "report"}
    report_diffs = [diff for diff in rr.diff_snapshots(*snaps) if diff["kind"] in report_kinds]
    report_deltas = surface_deltas(report_diffs)
    delta = surface_deltas(unexpected)
    if p0._field_changes(before, after):
        # A general expectation cannot hide a report edit on a moving case.
        delta = {**{kind: value for kind, value in delta.items() if kind not in report_kinds},
                 **report_deltas}
    return {
        "results": [before, after],
        "class": verdict["class"], "differences": verdict["differences"],
        "expected_by_note": verdict["expected_by_note"],
        "unexpected_total": len(unexpected), "unexpected": unexpected[:12],
        "delta_surfaces": delta, "report_deltas": report_deltas,
    }


class Compare:
    """Picklable per-list function for ``rr.replay``."""

    def __call__(self, key: str, acts: rr.Acts, cores: tuple[Any, Any]) -> Json:
        return compare_case(key, acts, cores)


def unexplained(moves: Json, after: Json) -> str | None:
    """Check that moved fields have the proof or contradiction the plan allows."""
    answers = after.get("answers") or {}
    hows = {name: row["how"] for name, row in answers.items()}
    if moves.get("value_changed"):
        return "a published value changed"
    if moves.get("other"):
        return "a non-published field changed disposition"
    if moves.get("newly_published") and "proved" not in hows.values():
        return "a field newly published with no proved answer"
    if moves.get("newly_blocked"):
        f1098 = answers.get(F1098_ANSWER[len(P):]) or {}
        if not (f1098.get("how") == "answered" and f1098.get("value") == "true"
                and after.get("f1098_contradiction")):
            return "a field newly blocked without a Form 1098 contradiction"
    if moves.get("reasons_changed") and all(how == "answered" for how in hows.values()):
        return "a question changed on a fully answered list"
    return None


def summarize(parts: list[Path]) -> Json:
    expected = json.loads(MOVE_DELTAS.read_bytes()) if MOVE_DELTAS.exists() else {}
    results: Json = {}
    for part in parts:
        loaded = json.loads(part.read_bytes())
        rows = loaded.get("results", loaded)
        if overlap := results.keys() & rows.keys():
            raise ValueError(f"duplicate replay results: {sorted(overlap)}")
        results.update(rows)

    outcomes: Counter[str] = Counter()
    classes: Counter[str] = Counter()
    notes: Counter[str] = Counter()
    errors: Json = {}
    field_moves: Json = {}
    unexpected: Json = {}
    unexplained_moves: dict[str, str] = {}
    observed: Json = {}
    unchanged_page_reports: Json = {}
    for key, row in sorted(results.items()):
        before, after = row["results"]
        outcomes[f"{before['outcome']}/{after['outcome']}"] += 1
        for label, run in (("base", before), ("successor", after)):
            if run["outcome"] != "success":
                errors.setdefault(key, []).append([label, run.get("error"), run.get("message", "")[:120]])
        moves = p0._field_changes(before, after)
        if moves:
            field_moves[key] = {"answers": after.get("answers"), **moves}
            reason = unexplained(moves, after)
            if reason:
                unexplained_moves[key] = reason
            elif key.startswith("synthetic/"):
                observed[key] = row["delta_surfaces"]
        elif before["outcome"] == after["outcome"] == "success":
            unchanged_page_reports[key] = row["report_deltas"]
        allowed = key in expected and key in observed and expected[key] == observed[key]
        if key == CONTRADICTION_CASE and not after.get("f1098_contradiction"):
            allowed = False
        notes.update(row["expected_by_note"])
        if allowed:
            classes["expected_changes"] += 1
            notes["pinned synthetic page and associated surface changes"] += row["unexpected_total"]
        elif row["class"] == "unexpected" or key in expected:
            classes["unexpected"] += 1
            unexpected[key] = {"total": row["unexpected_total"], "samples": row["unexpected"][:4],
                               "surfaces": row["delta_surfaces"]}
        else:
            classes[row["class"]] += 1
    return {
        "lists": len(results), "outcomes": dict(sorted(outcomes.items())), "classes": dict(sorted(classes.items())),
        "errors": errors, "field_moves": field_moves, "unexpected": unexpected, "unexplained_moves": unexplained_moves,
        "expected_by_note": dict(sorted(notes.items())), "observed_move_deltas": observed,
        "unchanged_page_reports": {
            "lists": len(unchanged_page_reports),
            "sha256": hashlib.sha256(
                json.dumps(unchanged_page_reports, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        },
        "recorded_lists_with_page_moves": [key for key in field_moves if not key.startswith("synthetic/")],
    }


def pins_of(summary: Json) -> Json:
    pins: Json = p0.pins_of(summary)
    pins["unexpected"] = summary["unexpected"]
    pins["recorded_lists_with_page_moves"] = summary["recorded_lists_with_page_moves"]
    pins["unchanged_page_reports"] = summary["unchanged_page_reports"]
    return pins


def controls(blind: Path) -> Json:
    """Run the mutation and answer-blind controls against the committed cores.

    1. Each standard mutation of one v112 output must fail the classification.
    2. The census sees a newly blocked return: the answer-blind scratch core
       (effective answers ignore a recorded answer) newly blocks the answered
       base and the hold cases.
    3. A changed report row still fails the census when the page moves as expected.
    4. Dropping an effective answer's input pin fails the census on an unchanged page.
    """
    out: Json = {"mutations": {}, "answer_blind": {}}
    lists = dict(p0.synthetic_lists())
    unchanged_key = "synthetic/ctc-child-agreed"
    acts = p0.migrated(lists[unchanged_key])
    base_core, successor = rr.resolve_core(BASE), rr.resolve_core(SUCCESSOR)
    base = rr.saved_output(base_core, acts, "demo.arp.controls")
    after = rr.saved_output(successor, acts, "demo.arp.controls", capture_publications=True)
    answer_ids = p0.answer_finding_ids(acts)
    specs = expectations(unchanged_key, base_core.version, successor.version, answer_ids)
    left = p0.snap(base)
    out["unmutated_class"] = rr.classify_full(left, p0.snap(after), specs)["class"]
    assert out["unmutated_class"] != "unexpected"
    for name, entry in rr.standard_controls(after["model"], after["report"]).items():
        if not entry["available"] or entry["must"] != "reject":
            continue
        mutated = {"outcome": "success", "model": entry["model"], "report": entry["report"]}
        verdict = rr.classify_full(left, p0.snap(mutated), specs)
        out["mutations"][name] = {"class": verdict["class"], "ok": verdict["class"] == "unexpected"}
    moving_key = "synthetic/l2a-125-silent"
    moving_acts = p0.migrated(lists[moving_key])
    moving_base = rr.saved_output(base_core, moving_acts, "demo.arp.moving-control")
    moving_after = rr.saved_output(successor, moving_acts, "demo.arp.moving-control", capture_publications=True)
    unmutated = result(moving_key, moving_acts, (base_core, successor), moving_base, moving_after)
    mutated = deepcopy(moving_after)
    nominee = next(row for row in mutated["report"]["dispositions"]
                   if row.get("artifact_id") == P + "rule.interest.nominee-reduction")
    nominee["code"] = "demo.unexpected"
    changed = result(moving_key, moving_acts, (base_core, successor), moving_base, mutated)
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as directory:
        part = Path(directory) / "moving-control.json"
        p0.write(part, {"results": {moving_key: unmutated}})
        before_pins = pins_of(summarize([part]))
        p0.write(part, {"results": {moving_key: changed}})
        after_pins = pins_of(summarize([part]))
    out["moving_report_mutation"] = {
        "ok": bool(moving_key in before_pins["field_moves"] and not before_pins["unexpected"]
                   and before_pins["field_moves"] == after_pins["field_moves"]
                   and moving_key in after_pins["unexpected"]),
        "surface": "row", "rule": P + "rule.interest.nominee-reduction", "attribute": "code",
    }

    effective_rule = P + "rule.ctc.other-dependent-effective"
    mutated = deepcopy(after)
    effective = next(row for row in mutated["report"]["dispositions"]
                     if row.get("artifact_id") == effective_rule and row.get("disposition") == "published")
    input_pins = [pin for pin in effective["pins"] if pin["role"] == "input" and pin["id"] in answer_ids]
    assert len(input_pins) == 1
    effective["pins"].remove(input_pins[0])
    with TemporaryDirectory() as directory:
        part = Path(directory) / "unchanged-control.json"
        p0.write(part, {"results": {unchanged_key: result(unchanged_key, acts, (base_core, successor), base, after)}})
        before_pins = pins_of(summarize([part]))
        p0.write(part, {"results": {unchanged_key: result(unchanged_key, acts, (base_core, successor), base, mutated)}})
        after_pins = pins_of(summarize([part]))
    before_reports = before_pins.pop("unchanged_page_reports")
    after_reports = after_pins.pop("unchanged_page_reports")
    out["unchanged_page_answer_pin"] = {
        "ok": not before_pins["field_moves"] and before_pins == after_pins and before_reports != after_reports,
        "case": unchanged_key, "rule": effective_rule, "attribute": "pins",
    }

    scratch_core = importlib.import_module("scratch_core")
    blind_core = rr.resolve_core(blind / "core.json")
    for key in ("synthetic/base", "synthetic/l2a-none-open-answered", "synthetic/ctc-none-open-answered",
                "synthetic/m1-stmt-agreed"):
        with scratch_core.scratch_loader(blind_core.version):
            moves = p0._field_changes(*compare_case(key, lists[key], (base_core, blind_core))["results"])
        real = p0._field_changes(*compare_case(key, lists[key], (base_core, successor))["results"])
        out["answer_blind"][key] = {
            "newly_blocked": len(moves.get("newly_blocked", [])),
            "successor_newly_blocked": len(real.get("newly_blocked", [])),
            "ok": bool(moves.get("newly_blocked")) and not real.get("newly_blocked"),
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    shard = commands.add_parser("replay")
    shard.add_argument("input", type=Path)
    shard.add_argument("part", type=Path)
    shard.add_argument("--workers", type=int, default=3)
    ctl = commands.add_parser("controls")
    ctl.add_argument("blind", type=Path, help="a scratch directory scratch_core.py built with design answer-blind")
    comp = commands.add_parser("compare")
    comp.add_argument("parts", nargs="+", type=Path)
    comp.add_argument("--capture-pins", action="store_true")
    args = parser.parse_args()
    if args.command == "replay":
        cores = (rr.resolve_core(BASE), rr.resolve_core(SUCCESSOR))
        rr.replay(json.loads(args.input.read_bytes()), cores, Compare(), workers=args.workers, part=args.part)
    elif args.command == "controls":
        result = controls(args.blind)
        p0.write(CONTROLS, result)
        bad = [k for part in ("mutations", "answer_blind") for k, v in result[part].items() if not v["ok"]]
        print(json.dumps(result, indent=1))
        bad.extend(name for name in ("moving_report_mutation", "unchanged_page_answer_pin") if not result[name]["ok"])
        if bad:
            raise SystemExit(f"controls failed: {bad}")
    else:
        summary = summarize(args.parts)
        pins = pins_of(summary)
        if summary["recorded_lists_with_page_moves"] or summary["unexplained_moves"] or summary["unexpected"]:
            raise SystemExit("replay contains unexpected changes")
        if args.capture_pins:
            p0.write(PINS, pins)
        elif pins != json.loads(PINS.read_text(encoding="utf-8")):
            raise SystemExit("replay census differs from the committed pins")
        p0.write(SUMMARY, summary)
        print(json.dumps({k: summary[k] for k in ("lists", "outcomes", "classes")}),
              "field-moves", len(summary["field_moves"]), "unexpected", len(summary["unexpected"]),
              "unexplained", summary["unexplained_moves"], "recorded moved", summary["recorded_lists_with_page_moves"])


if __name__ == "__main__":
    main()
