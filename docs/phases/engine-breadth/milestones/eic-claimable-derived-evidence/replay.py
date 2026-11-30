"""Replay the recorded corpus and targeted returns through the live coordinator."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from tools import recorded_replay as rr
from tools.sale_amounts_migration import migrate_recorded_acts

from scratch_core import BASE, CONSUMER_OUTPUT, EFFECTIVE, EIC, LINE12A, P, PROOF, scratch_loader

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "answers-record-proves-evidence"
SHARDS = 3
PUBLISHED = {"published_value", "computed_zero"}
EIC_FIELDS = {"line-27a", "line-32", "line-33", "line-34", "line-35a", "line-37"}
CHILD_COUNTS = {"counted-child-bypass": "1", "no-valid-ssn-child-bypass": "0"}
CHILD_GUARDS = ("eic.questions-required", "eic.column-count", "eic.qualifying-child-present")
BYPASSES = {
    "hoh-married-bypass", "joint-neither", "joint-combined-no", "joint-combined-yes",
    "mfs-bypass", "counted-child-bypass", "no-valid-ssn-child-bypass", "over-income-bypass",
}
QUESTION_FILE = rr.CONTENT / "input-question.eic-not-claimable-as-dependent.v1.json"
QUESTION = json.loads(QUESTION_FILE.read_bytes())["question"]

# Values in these cases are stored values, not the displayed answers to
# the reverse-polarity EIC question. Each key names a distinct act list.
CASES = {
    "single-explicit-eligible": ("single/none/7000", "yes", None),
    "single-explicit-ineligible": ("single/none/7000", "no", None),
    "single-line12-no": ("single/none/7000", None, "no"),
    "single-line12-yes": ("single/none/7000", None, "yes"),
    "single-neither": ("single/none/7000", None, None),
    "single-agree-eligible": ("single/none/7000", "yes", "no"),
    "single-agree-ineligible": ("single/none/7000", "no", "yes"),
    "single-exception": ("single/none/7000", "yes", "yes"),
    "single-disagree": ("single/none/7000", "no", "no"),
    "qss-line12-no": ("qss/none/16000", None, "no"),
    "qss-line12-yes": ("qss/none/16000", None, "yes"),
    "hoh-line12-no": ("hoh/parent/7000/yes", None, "no"),
    "hoh-line12-yes": ("hoh/parent/7000/yes", None, "yes"),
    "hoh-married-bypass": ("hoh/parent/7000/no", None, "no"),
    "joint-neither": ("mfj/none/16000", None, None),
    "joint-combined-no": ("mfj/none/16000", None, "no"),
    "joint-combined-yes": ("mfj/none/16000", None, "yes"),
    "mfs-bypass": ("mfs/none/7000", None, "no"),
    "counted-child-bypass": ("single/child/7000", None, "no"),
    "no-valid-ssn-child-bypass": ("single/child/7000", None, "no"),
    "over-income-bypass": ("single/none/50000", None, "no"),
    "line12a-corrected": ("single/none/7000", None, "yes"),
}
PROVED = {"single-line12-no", "qss-line12-no", "hoh-line12-no", "line12a-corrected"}


def prior_replay():
    return rr._module("claimable_prior_replay", PRIOR / "replay.py")


def synthetic_lists():
    eic = rr._module("claimable_eic_probe", HERE.parent / "eic-answer-questions-evidence/probe.py")
    h = eic.h
    templates = {name: eic.build(name, "-") for name in sorted({case[0] for case in CASES.values()})}
    rows = []
    for name, (template, explicit, line12a) in CASES.items():
        acts = eic.drop(deepcopy(templates[template]), [EIC, LINE12A])
        if explicit is not None:
            acts = h.say(acts, EIC, explicit, f"claimable.{name}.eic")
        if line12a is not None:
            acts = h.say(acts, LINE12A, line12a, f"claimable.{name}.line12a")
        if name == "line12a-corrected":
            fact_id = h.fact_id_for(LINE12A, (("tax-year", h.YEAR),))
            h._add(acts, "assertion", {"finding": h._attested(f"demo.claimable.{name}.current", fact_id, "no")})
            acts = h.renumber(acts)
        if name in CHILD_COUNTS:
            fact = P + "eic.child.ssn"
            found, = [a["payload"]["finding"] for a in acts
                      if a.get("payload", {}).get("finding", {}).get("fact_id", "").startswith(fact + "|")]
            found["value"] = "yes" if name == "counted-child-bypass" else "no"
        rows.append((f"synthetic/{name}", acts))
    return rows


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def snapshot(saved):
    return prior_replay().snap(saved)


def watch(saved):
    if saved["outcome"] != "success":
        return {
            "outcome": saved["outcome"], "error": saved["error"],
            "message": rr.LOCAL_PATH.sub("<path>", saved["message"]),
        }
    fields = {}
    question = []
    for section in saved["model"]["sections"]:
        resolved = section["resolved"]
        fields[section["id"]] = [resolved.get("disposition"), resolved.get("value")]
        reasons = resolved.get("reasons") or []
        if any(reason.get("sentence") == QUESTION for reason in reasons):
            question.append(section["id"])
    return {"outcome": "success", "fields": fields, "question": question}


def provenance(saved, name):
    by_symbol = {f.get("symbol"): f for f in saved.get("findings", {}).values()}
    selected = {}
    identified = {f["id"]: f.get("symbol") for f in by_symbol.values()}
    symbols = (PROOF, EFFECTIVE, CONSUMER_OUTPUT)
    if name in CHILD_COUNTS:
        symbols += tuple(P + guard for guard in CHILD_GUARDS)
    for symbol in symbols:
        if (finding := by_symbol.get(symbol)) is not None:
            selected[symbol.removeprefix(P)] = {
                "value": finding["value"],
                "inputs": [identified.get(pin["id"], pin["id"]) for pin in finding["pins"] if pin["role"] == "input"],
            }
    return selected


def run_pair(key, acts, cores):
    run_id = "demo.claimable." + digest(key)[:20]
    try:
        migrated = migrate_recorded_acts(acts)
    except Exception as exc:
        failure = {"outcome": "error", "error": "migration:" + type(exc).__name__, "message": str(exc)}
        return failure, failure
    left = rr.saved_output(cores[0], migrated, run_id)
    with scratch_loader(cores[1]):
        right = rr.saved_output(cores[1], migrated, run_id, capture_publications=key.startswith("synthetic/"))
    return left, right


def surface_deltas(diffs):
    by_surface = {}
    for diff in diffs:
        by_surface.setdefault(diff["kind"], []).append(diff)
    return {surface: {"count": len(rows), "sha256": digest(sorted(map(digest, rows)))}
            for surface, rows in sorted(by_surface.items())}


def compare(key, acts, cores):
    left, right = run_pair(key, acts, cores)
    before, after = watch(left), watch(right)
    snapshots = tuple(map(snapshot, (left, right)))
    diffs = rr.diff_snapshots(*snapshots)
    return {
        "outcomes": [before["outcome"], after["outcome"]],
        "errors": [row for row in (before, after) if row["outcome"] != "success"],
        "fields": field_moves(before, after), "questions": [before.get("question"), after.get("question")],
        "surfaces": surface_deltas(diffs), "class": "identical" if not diffs else "changed",
        "kinds": dict(Counter(diff_label(diff) for diff in diffs)),
        **({"provenance": provenance(right, key.removeprefix("synthetic/")), "samples": diffs[:8],
            "line27a": [row["fields"]["line-27a"] for row in (before, after)]}
           if key.startswith("synthetic/") and before["outcome"] == after["outcome"] == "success" else {}),
    }


def diff_label(diff):
    return "/".join((diff["kind"], diff["change"], diff["attribute"]))


def field_moves(before, after):
    left, right = before.get("fields", {}), after.get("fields", {})
    return {key: [left.get(key), right.get(key)] for key in sorted(left.keys() | right.keys())
            if left.get(key) != right.get(key)}


def cores(scratch):
    return rr.resolve_core(BASE), rr.resolve_core(scratch / "core.json")


def write(path, data):
    body = json.dumps(data, indent=2, sort_keys=True) + "\n"
    rr._check_no_local_paths(body, path.name)
    path.write_text(body)


def prepare(directory):
    directory.mkdir()
    lists = rr.recorded_lists() + synthetic_lists()
    for index in range(SHARDS):
        (directory / f"input-{index}.json").write_text(json.dumps(lists[index::SHARDS], separators=(",", ":")))
    print(len(lists), "lists")


def check_provenance(name, row):
    _, explicit, line12a = CASES[name]
    provenance = row["provenance"]
    helper = provenance[PROOF.removeprefix(P)]
    effective = provenance.get(EFFECTIVE.removeprefix(P))
    consumer = provenance.get(CONSUMER_OUTPUT.removeprefix(P))
    expected_pins = [] if line12a is None else [f"demo.sfa.answer.claimable.{name}.line12a"]
    if name == "line12a-corrected":
        expected_pins = ["demo.claimable.line12a-corrected.current"]
    assert helper["inputs"] == expected_pins, (name, helper)
    assert helper["value"] == ("1" if line12a == "no" or name == "line12a-corrected" else "0"), (name, helper)
    if explicit is not None:
        assert effective == {"value": explicit, "inputs": [f"demo.sfa.answer.claimable.{name}.eic"]}, (name, effective)
    elif line12a == "no" or name == "line12a-corrected":
        assert effective == {"value": "yes", "inputs": [PROOF]}, (name, effective)
    else:
        assert effective is None, (name, effective)
    if name in CHILD_COUNTS:
        actual = [provenance[guard]["value"] for guard in CHILD_GUARDS]
        assert actual == ["1", CHILD_COUNTS[name], "1"], (name, actual)
    if name in BYPASSES:
        assert consumer and consumer["value"] == "1" and EFFECTIVE not in consumer["inputs"], (name, consumer)
        assert not row["questions"][1], (name, row["questions"])
    elif effective:
        assert consumer and EFFECTIVE in consumer["inputs"], (name, consumer)
        assert consumer["value"] == ("1" if effective["value"] == "yes" else "0"), (name, consumer)
    else:
        assert consumer is None and "line-27a" in row["questions"][1], (name, consumer, row["questions"])


def controls(candidate, blind, two_way, output):
    cases = dict(synthetic_lists())
    results = {"mutations": {}, "answer_blind": {}, "two_way": {}}
    safe_cores = cores(candidate)
    for name in ("single-agree-eligible", "single-neither", "counted-child-bypass"):
        key = f"synthetic/{name}"
        left, right = run_pair(key, cases[key], safe_cores)
        baseline = snapshot(left)
        expected = surface_deltas(rr.diff_snapshots(baseline, snapshot(right)))
        assert surface_deltas(rr.diff_snapshots(baseline, snapshot(json.loads(json.dumps(right))))) == expected
        for mutation, entry in rr.standard_controls(right["model"], right["report"]).items():
            if not entry["available"] or entry["must"] != "reject":
                continue
            changed = {"outcome": "success", "model": entry["model"], "report": entry["report"]}
            actual = surface_deltas(rr.diff_snapshots(baseline, snapshot(changed)))
            assert actual != expected, (name, mutation)
            results["mutations"][mutation] = "rejected"

    for name in ("single-explicit-eligible", "single-exception", "single-disagree"):
        key = f"synthetic/{name}"
        good = compare(key, cases[key], safe_cores)
        bad = compare(key, cases[key], cores(blind))
        assert good["line27a"][0] == good["line27a"][1] == bad["line27a"][0], name
        assert bad["line27a"][0][0] in PUBLISHED, (name, bad["line27a"])
        if name == "single-disagree":
            assert bad["line27a"][1][0] == "published_value" and bad["line27a"][1] != bad["line27a"][0]
        else:
            assert bad["line27a"][1][0] == "blocked", (name, bad["line27a"])
            assert "line-27a" in bad["questions"][1], (name, bad["questions"])
        results["answer_blind"][name] = {"safe": good["line27a"][1], "blind": bad["line27a"][1]}

    # The same line 12a yes can belong to either of these explicit-answer
    # returns. The two-way control would resolve the unanswered case as zero.
    for name in ("single-line12-yes", "single-exception", "single-agree-ineligible"):
        key = f"synthetic/{name}"
        good = compare(key, cases[key], safe_cores)
        bad = compare(key, cases[key], cores(two_way))
        if name == "single-line12-yes":
            assert good["line27a"][1][0] == "blocked" and "line-27a" in good["questions"][1]
            assert bad["line27a"][1] == ["computed_zero", 0] and not bad["questions"][1]
        else:
            assert good["line27a"] == bad["line27a"] and good["line27a"][0][0] in PUBLISHED
        results["two_way"][name] = {"safe": good["line27a"][1], "two_way": bad["line27a"][1]}
    write(output, results)
    print(json.dumps(results, sort_keys=True))

def check_recorded_surface(key, row):
    changes = row["kinds"]
    if row["outcomes"][0] != "success":
        assert not changes, key
        return
    allowed = {
        "model/changed/version", "graph/changed/version", "page/changed/version",
        "row/changed/version", "row/changed/dispositions@order",
        "row/added/act_id", "row/added/artifact_id", "row/added/disposition",
        "row/added/finding_id", "row/added/pins@order", "row/added/id",
        "row/added/role", "row/added/version", "row/added/origin", "row/added/symbol",
    }
    assert changes.keys() <= allowed, (key, sorted(changes.keys() - allowed))
    assert changes.get("row/added/artifact_id") == 2, (key, changes)

def summarize(inputs, parts, pin, capture):
    keys = {key for index in range(SHARDS) for key, _ in json.loads((inputs / f"input-{index}.json").read_bytes())}
    results = {}
    for part in parts:
        rows = json.loads(part.read_bytes())["results"]
        assert not results.keys() & rows.keys(), "overlapping shards"
        results.update(rows)
    assert keys == results.keys(), "shards do not cover the prepared corpus"
    assert len(keys) == 775 + len(CASES), len(keys)
    for key, row in results.items():
        before, after = row["outcomes"]
        assert before == after, (key, row["outcomes"])
        if row["errors"]:
            assert row["errors"][0] == row["errors"][1], (key, row["errors"])
        name = key.removeprefix("synthetic/")
        for field, (old, new) in row["fields"].items():
            assert old and new and old[0] not in PUBLISHED, (key, field, old, new)
            assert field in EIC_FIELDS, (key, field)
        if key.startswith("synthetic/"):
            assert before == "success", (key, row["errors"])
            check_provenance(name, row)
        else:
            check_recorded_surface(key, row)
        if name in PROVED:
            assert row["line27a"][0][0] == "blocked", (key, row["line27a"])
            assert row["line27a"][1][0] == "published_value", (key, row["line27a"])
            assert row["questions"][0] and not row["questions"][1], (key, row["questions"])
        else:
            assert not row["fields"], (key, row["fields"])
            assert row["questions"][0] == row["questions"][1], (key, row["questions"])
    pins = {
        "lists": len(results),
        "recorded": sum(not key.startswith("synthetic/") for key in results),
        "outcomes": dict(Counter("/".join(row["outcomes"]) for row in results.values())),
        "classes": dict(Counter(row["class"] for row in results.values())),
        "errors": {key: row["errors"][0] for key, row in results.items() if row["errors"]},
        "page_moves": {key: {"fields": row["fields"], "questions": row["questions"]}
                       for key, row in results.items() if row["fields"]},
        "synthetic": {key: {k: row[k] for k in ("line27a", "questions", "provenance")}
                      for key, row in sorted(results.items()) if key.startswith("synthetic/")},
        "surface_deltas": {
            "case_count": len(results),
            "sha256": digest({key: row["surfaces"] for key, row in results.items()}),
            "counts": dict(sum((Counter({kind: info["count"] for kind, info in row["surfaces"].items()})
                                for row in results.values()), Counter())),
        },
    }
    if capture:
        write(pin, pins)
    elif pins != json.loads(pin.read_bytes()):
        raise ValueError("outcome, error, page, or full-surface deltas differ from the pins")
    print(json.dumps({key: pins[key] for key in ("lists", "recorded", "outcomes", "classes", "surface_deltas")}))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("directory", type=Path)
    shard = commands.add_parser("shard")
    shard.add_argument("input", type=Path)
    shard.add_argument("part", type=Path)
    shard.add_argument("scratch", type=Path)
    shard.add_argument("--workers", type=int, default=3)
    ctl = commands.add_parser("controls")
    ctl.add_argument("candidate", type=Path)
    ctl.add_argument("blind", type=Path)
    ctl.add_argument("two_way", type=Path)
    ctl.add_argument("output", type=Path)
    check = commands.add_parser("compare")
    check.add_argument("inputs", type=Path)
    check.add_argument("parts", type=Path, nargs="+")
    check.add_argument("--pin", type=Path, default=HERE / "replay-pins.json")
    check.add_argument("--capture", action="store_true")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.directory)
    elif args.command == "shard":
        rr.replay(json.loads(args.input.read_bytes()), cores(args.scratch), compare, workers=args.workers, part=args.part)
    elif args.command == "controls":
        controls(args.candidate, args.blind, args.two_way, args.output)
    else:
        summarize(args.inputs, args.parts, args.pin, args.capture)
