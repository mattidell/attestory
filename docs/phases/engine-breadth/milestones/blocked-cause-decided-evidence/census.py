"""Core v120 cause census. Run with python3 from the milestone worktree.

The replay uses the recorded_replay live saved-page path and process pool.
Pass --shards 3 --shard N (N starts at zero) to run independent partitions,
then --combine --shards 3. Use --synthetic for the demo.* starts and controls.
All per-case data and replay progress stay in the ignored scratch directory.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from dataclasses import dataclass
from functools import cache
from itertools import product
import json
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO))

from packages.derivation import evaluator as ev, runner  # noqa: E402
from packages.derivation.evaluation import collection as ev_collection  # noqa: E402
from packages.derivation.rule_ast import parse_expr  # noqa: E402
from tools import recorded_replay as rr  # noqa: E402

CORE = "v120"
SCRATCH = REPO / "temp/blocked-cause-decided"
PRIOR = HERE.parent / "blocked-cause-named-evidence" / "census.py"
PREFIX = "tax.us.2025."
UNKNOWN = object()
EAGER = {"add", "subtract", "multiply", "divide", "max", "compare",
         "date_compare", "not", "round", "range_lookup", "bracket_fold", "parameter"}
# The evaluator now walks parsed nodes; this census walks citizen dicts.
ONLY_TRUE_OPS = frozenset({"require_closed", "require_paired"})


def expr_children(expr: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for value in expr.values():
        if isinstance(value, dict) and isinstance(value.get("op"), str):
            found.append(value)
        elif isinstance(value, list):
            found.extend(
                item for item in value if isinstance(item, dict) and isinstance(item.get("op"), str)
            )
    return found


@dataclass(frozen=True)
class Deferred:
    """The engine can still block, but successful evaluation has this value."""

    value: Any


def settled(result: Any) -> Any:
    return result.value if isinstance(result, Deferred) else result


def walk(expr: Any):
    """Visit expression objects, including nested selection and attachment trees."""
    if isinstance(expr, dict):
        if isinstance(expr.get("op"), str):
            yield expr
        for child in expr.values():
            yield from walk(child)
    elif isinstance(expr, list):
        for child in expr:
            yield from walk(child)


def static_census(core):
    """Screen v120 expression sites without assuming any case's bindings.

    Each site is tested in its expression context. This is a candidate
    screen: a false-capable arm can be infeasible with a particular pending
    arm, and separate reads can refer to the same input.
    """
    content = core.package_path.parent
    package = json.loads(core.package_path.read_text())
    members = {
        (pin["id"], pin["version"]) for pin in package["members"]
        if pin["role"] in {"computation", "attachment-rule"}
    }
    rules = {}
    for path in content.rglob("*.json"):
        rule = json.loads(path.read_text())
        if isinstance(rule, dict):
            key = rule.get("id"), rule.get("version")
            if key in members:
                if key in rules:
                    raise ValueError("adopted rule was found twice")
                rules[key] = rule
    if set(rules) != members:
        raise ValueError("core rule inventory is incomplete")

    # A name-bearing node can add a cause. Selection, aggregation, subject,
    # and attachment expressions are inventoried even when unreachable from
    # the collecting runner sites.
    reads = {"ref", "collect", "bound_sources", "count", "require_closed",
             "require_paired", "collect_categorical_all_equal", "parameter",
             "range_lookup", "bracket_fold", "link_coverage", "link_count",
             "shared_key_count", "collect_members", "enumerate_published"}
    sites = Counter()
    ahead = Counter()
    by_shape = defaultdict(set)
    runtime_by_shape = defaultdict(set)
    ops = Counter()

    def examine(rule):
        expressions = list(walk(rule))
        by_id = {id(expr): expr for expr in expressions}

        @cache
        def domain(key):
            # Truth outcomes, followed by whether the current collector can
            # return pending or unknown. Literals have no uncertainty.
            expr = by_id[key]

            def of(child):
                if id(child) in by_id:
                    return domain(id(child))
                return {bool(child)}, False, False

            op = expr["op"]
            if op in ONLY_TRUE_OPS or op == "conditional_dependency_set":
                return {True}, True, False
            if op in {"all", "any"}:
                stops = op == "any"
                arms = [of(child) for child in expr["args"]]
                live = []
                for arm in arms:
                    live.append(arm)
                    if arm[0] == {stops}:
                        break
                possible = {stops} if any(stops in arm[0] for arm in live) else set()
                if len(live) == len(arms) and all(not stops in arm[0] for arm in live):
                    possible.add(not stops)
                return possible, True in possible and any(p or u for _, p, u in live), any(
                    u for _, _, u in live
                ) or (not stops and False in possible and any(p for _, p, _ in live))
            if op == "choose":
                condition, pending, unknown = of(expr["when"])
                branches = [of(expr["then"] if flag else expr["else"]) for flag in condition]
                return set.union(set(), *(branch[0] for branch in branches)), any(
                    p for _, p, _ in branches
                ), pending or unknown or any(u for _, _, u in branches)
            if op == "not":
                values, p, u = of(expr["value"])
                return {not value for value in values}, False, p or u
            if op == "category_literal":
                return {bool(expr["value"])}, False, False
            if op == "block":
                return set(), False, True
            return {True, False}, False, True

        def truth(expr):
            if id(expr) in by_id:
                return domain(id(expr))
            return {bool(expr)}, False, False

        @cache
        def has_cause(key):
            expr = by_id[key]
            return any(node["op"] in reads for node in walk(expr))

        def cause(expr):
            return id(expr) in by_id and has_cause(id(expr))

        runtime = (
            "when" in rule and "value" in rule
            and not rule.get("subject") and not runner._never_ordinary(rule)
            and not rule["schema"].startswith("attachment-rule.")
        )
        # Direction of a result that could unlock a later read. None means
        # that the enclosing position only consumes the value.
        def visit(expr, onward, eligible):
            if id(expr) not in by_id:
                return
            op = expr["op"]

            def record(kind, outcomes):
                sites[kind] += 1
                if outcomes & onward:
                    ahead[kind] += 1
                    by_shape[kind].add(rule["id"])
                    if eligible:
                        runtime_by_shape[kind].add(rule["id"])

            if op in {"any", "all"}:
                onward_when = op == "all"
                prior_pending = prior_unknown = False
                available = True
                for index, arm in enumerate(expr["args"]):
                    if not available:
                        break
                    values, pending, unknown = truth(arm)
                    if op == "all" and False in values:
                        if prior_pending:
                            record("all_pending_then_false", {False})
                        if prior_unknown:
                            record("all_unknown_then_false", {False})
                    later = (
                        onward_when in values
                        and any(cause(child) for child in expr["args"][index+1:])
                    )
                    visit(arm, onward | ({onward_when} if later else set()), eligible)
                    # The former arm can pass on a pending true result, or
                    # block with neither truth value known.
                    prior_pending |= pending
                    prior_unknown |= unknown
                    available = onward_when in values or unknown
                return
            if op == "choose":
                yes, no = expr["then"], expr["else"]
                values, pending, unknown = truth(expr["when"])
                if pending:
                    # Base visits a pending-true branch already. Its result
                    # is what the shadow can carry to a later gate.
                    record("choose_pending_condition", truth(yes)[0])
                if unknown:
                    record("choose_unknown_agreeing_branches", truth(yes)[0] & truth(no)[0])
                visit(expr["when"], {flag for flag, branch in [(True, yes), (False, no)]
                                     if cause(branch)} | (values if onward else set()), eligible)
                for flag, branch in [(True, yes), (False, no)]:
                    if flag in values:
                        visit(branch, onward, eligible)
                return
            if op == "conditional_dependency_set":
                visit(expr["condition"], {True} if any(map(cause, expr["members"])) else set(), eligible)
                if True in truth(expr["condition"])[0]:
                    for member in expr["members"]:
                        visit(member, set(), eligible)
                return
            children = expr_children(expr)
            if any(truth(child)[1] for child in children):
                record("not_pending_child" if op == "not" else "generic_pending_child", truth(expr)[0])
            for child in children:
                if op == "not":
                    downstream = {not flag for flag in onward}
                else:
                    downstream = {True, False} if op in EAGER and onward else set()
                visit(child, downstream, eligible)

        below_expression = {id(child) for expr in expressions for child in walk(expr) if child is not expr}
        for root in expressions:
            if id(root) in below_expression:
                continue
            is_collected = runtime and (root is rule["when"] or root is rule["value"])
            visit(root, {True} if is_collected and root is rule["when"] and cause(rule["value"]) else set(),
                  is_collected)
        ops.update(expr["op"] for expr in expressions)

    for rule in rules.values():
        examine(rule)
    kinds = ("all_pending_then_false", "all_unknown_then_false", "choose_pending_condition",
             "choose_unknown_agreeing_branches", "not_pending_child", "generic_pending_child")
    return {
        "rules": len(rules),
        "expression_nodes": ops.total(),
        "expression_ops": len(ops),
        "shape_sites": {kind: sites[kind] for kind in kinds},
        "sites_ahead_of_possible_cause": {kind: ahead[kind] for kind in kinds},
        "rules_ahead_by_shape": {kind: sorted(by_shape[kind]) for kind in kinds},
        "collector_rules_ahead_by_shape": {kind: sorted(runtime_by_shape[kind]) for kind in kinds},
    }


def shadow(expr: Any, env: ev.Environment, out: list[str] | None) -> Any:
    """Infer values of successful completions without emitting speculative reads."""
    if not isinstance(expr, dict) or "op" not in expr:
        return expr
    op = expr["op"]
    if op in {"all", "any"}:
        stop = op == "any"
        unknown = deferred = False
        for arm in expr["args"]:
            result = shadow(arm, env, None if unknown else out)
            value = settled(result)
            if value is UNKNOWN:
                unknown = True
            elif bool(value) == stop:
                if unknown or deferred or isinstance(result, Deferred):
                    return Deferred(stop)
                return stop
            elif isinstance(result, Deferred):
                deferred = True
        if unknown:
            return UNKNOWN
        return Deferred(not stop) if deferred else not stop
    if op == "choose":
        condition = shadow(expr["when"], env, out)
        decision = settled(condition)
        if decision is UNKNOWN:
            left = settled(shadow(expr["then"], env, None))
            right = settled(shadow(expr["else"], env, None))
            if left is not UNKNOWN and type(left) is type(right) and left == right:
                return Deferred(left)
            return UNKNOWN
        result = shadow(expr["then"] if decision else expr["else"], env, out)
        if isinstance(condition, Deferred) and result is not UNKNOWN:
            return Deferred(settled(result))
        return result
    if op == "conditional_dependency_set":
        condition = shadow(expr["condition"], env, out)
        decision = settled(condition)
        if decision is UNKNOWN:
            return Deferred(True)
        if not decision:
            return Deferred(True) if isinstance(condition, Deferred) else True
        members = [shadow(member, env, out) for member in expr["members"]]
        if isinstance(condition, Deferred) or any(
            value is UNKNOWN or isinstance(value, Deferred) for value in members
        ):
            return Deferred(True)
        return True

    replacements = {}
    unknown = False
    for child in expr_children(expr):
        result = shadow(child, env, out)
        if result is UNKNOWN:
            unknown = True
        elif isinstance(result, Deferred):
            replacements[id(child)] = result.value
    if unknown:
        return UNKNOWN
    read = None
    candidate_children = [
        (key, value) for key, value in expr.items()
        if isinstance(value, dict | list) and key != "op"
    ]
    if replacements:
        if op not in EAGER or any(isinstance(value, dict) for value in replacements.values()):
            return UNKNOWN
        # The evaluator reads parsed nodes. Each computed child is handed to
        # the operation as is, through the evaluator's operand reader, keyed
        # by the identity of the parent's own child node at that position.
        expr = parse_expr(expr)
        computed = {}
        for key, raw in candidate_children:
            node = getattr(expr, "otherwise" if key == "else" else key)
            pairs = zip(raw, node) if isinstance(raw, list) else ((raw, node),)
            for raw_child, node_child in pairs:
                if id(raw_child) in replacements:
                    computed[id(node_child)] = replacements[id(raw_child)]

        def read(operand, env, access):
            if id(operand) in computed:
                return computed[id(operand)]
            return ev.evaluate(operand, env, access)
    try:
        value = ev.evaluate(expr, env, ev.AccessLog(), read=read)
    except ev.EvalBlocked as exc:
        # A computed surrogate can reveal another failure, but cannot
        # authorize a new cause from that failure.
        if not replacements and out is not None and exc.category in ev_collection._COLLECTED_CATEGORIES:
            out.extend(name for name in exc.missing if isinstance(name, str))
        return Deferred(True) if op in ONLY_TRUE_OPS else UNKNOWN
    return Deferred(value) if replacements else value


def append(old, new):
    return list(dict.fromkeys([*old, *new]))


def shadow_rule(run, rule):
    old = original_rule(run, rule)
    names: list[str] = []
    env = run.env()
    guard = settled(shadow(rule["when"], env, names))
    if guard is not UNKNOWN and guard:
        shadow(rule["value"], env, names)
    return append(old, names)


def shadow_box4_collect(expr, env):
    old = ev.collect_unconditional_causes(expr, env)
    names: list[str] = []
    shadow(expr, env, names)
    return ev.CollectedCauses(old.state, old.value, tuple(append(old.names, names)))


original_rule = runner._Run._unconditional_causes


def line_reasons(model):
    return {
        section["field"]["id"]: section["resolved"].get("reasons") or []
        for section in model.get("sections", [])
        if (section.get("resolved") or {}).get("disposition") == "blocked"
    }


def sentences(reasons):
    return {reason["sentence"] for reason in reasons if "sentence" in reason}


def compare(before, after):
    counts = Counter({"lists": 1})
    counts[before["outcome"]] += 1
    counts["outcome_violations"] += before["outcome"] != after["outcome"]
    if before["outcome"] != "success" or after["outcome"] != "success":
        counts["failure_violations"] += rr.failure_snapshot(
            before["outcome"], before.get("error", ""), before.get("message", "")
        ) != rr.failure_snapshot(
            after["outcome"], after.get("error", ""), after.get("message", "")
        )
        return {"counts": dict(counts)}
    old_report, new_report = before["report"], after["report"]
    old_rows, new_rows = old_report["dispositions"], new_report["dispositions"]
    counts["rows"] += len(old_rows)
    counts["blocked_rows"] += sum(row["disposition"] == "blocked" for row in old_rows)
    counts["row_count_violations"] += len(old_rows) != len(new_rows)
    grown = []
    for old, new in zip(old_rows, new_rows):
        om, nm = old.get("missing", []), new.get("missing", [])
        counts["prefix_violations"] += nm[:len(om)] != om
        counts["first_cause_violations"] += om[:1] != nm[:1]
        counts["duplicate_violations"] += len(nm) != len(set(nm)) and nm != om
        counts["row_violations"] += (
            {k: v for k, v in old.items() if k != "missing"}
            != {k: v for k, v in new.items() if k != "missing"}
        )
        if set(nm) - set(om):
            grown.append((old["artifact_id"], nm[len(om):]))
    counts["grown_rows"] += len(grown)
    counts["added_causes"] += sum(len(names) for _, names in grown)
    counts["lists_with_grown_rows"] += bool(grown)
    counts["report_violations"] += (
        {k: v for k, v in old_report.items() if k != "dispositions"}
        != {k: v for k, v in new_report.items() if k != "dispositions"}
    )
    counts["publication_violations"] += before["findings"] != after["findings"]

    def fields(result):
        return [
            (section.get("field"), {
                k: v for k, v in (section.get("resolved") or {}).items()
                if k not in {"missing", "reasons", "questions", "questionGroups", "questionRefs"}
            })
            for section in result["model"].get("sections", [])
        ]

    counts["line_disposition_value_violations"] += fields(before) != fields(after)
    old_reasons = line_reasons(before["model"])
    new_reasons = line_reasons(after["model"])
    old_page = set().union(*(sentences(reasons) for reasons in old_reasons.values()))
    old_fields = {
        section["field"]["id"]: section["resolved"].get("missing", [])
        for section in before["model"].get("sections", [])
        if (section.get("resolved") or {}).get("disposition") == "blocked"
    }
    new_fields = {
        section["field"]["id"]: section["resolved"].get("missing", [])
        for section in after["model"].get("sections", [])
        if (section.get("resolved") or {}).get("disposition") == "blocked"
    }
    counts["blocked_lines"] += len(old_reasons)
    grown_lines = []
    new_questions = []
    for line, reasons in old_reasons.items():
        old, new = sentences(reasons), sentences(new_reasons.get(line, []))
        counts["lines_losing_sentences"] += bool(old - new)
        if set(new_fields.get(line, [])) - set(old_fields[line]):
            grown_lines.append(line)
        if new - old:
            new_questions.append(line)
        counts["lines_with_question_new_to_page"] += bool(new - old_page)
    counts["lines_with_grown_missing"] += len(grown_lines)
    counts["lines_with_added_sentences"] += len(new_questions)
    counts["lists_with_added_sentences"] += bool(new_questions)
    return {"counts": dict(counts), "grown": grown, "grown_lines": grown_lines,
            "new_questions": new_questions}


class ReplayOne:
    def __call__(self, key, acts, core):
        options = {"capture_publications": True}
        before = rr.saved_output(core, acts, "demo.bcd.replay", **options)
        with (
            patch.object(runner._Run, "_unconditional_causes", shadow_rule),
            patch.object(runner, "collect_unconditional_causes", shadow_box4_collect),
        ):
            after = rr.saved_output(core, acts, "demo.bcd.replay", **options)
        return compare(before, after)


def aggregate(results):
    counts = Counter()
    rules = Counter()
    line_missing = Counter()
    line_questions = Counter()
    for result in results.values():
        counts.update(result["counts"])
        rules.update(rule for rule, _ in result.get("grown", []))
        line_missing.update(result.get("grown_lines", []))
        line_questions.update(result.get("new_questions", []))
    return {
        **counts,
        "grown_rows_by_rule": dict(rules),
        "grown_missing_by_line": dict(line_missing),
        "added_sentences_by_line": dict(line_questions),
    }


def synthetic_starts(core):
    prior = rr._module("bcd_prior_census", PRIOR)
    prior.CORE_VERSION = CORE
    return [
        (key, prior.materialize(payload["persona"], payload["kept"]))
        for key, payload in prior.synthetic_starts(core)
    ]


def expression_controls():
    """Check names against the real evaluator on all Boolean completions."""

    def ref(name):
        return {"op": "ref", "name": "demo.bcd." + name}

    def junction(op, *args):
        return {"op": op, "args": list(args)}

    def choose(when, then, other):
        return {"op": "choose", "when": when, "then": then, "else": other}

    def members(condition, *args):
        return {"op": "conditional_dependency_set", "condition": condition, "members": list(args)}

    def family(name):
        return {"op": "require_closed", "source_set": "demo.bcd." + name}

    close, later = family("close"), ref("later")
    switch, hidden, alternate = ref("switch"), ref("hidden"), ref("alternate")
    cases = [
        (junction("any", junction("all", close, False), later), {"close", "later"}, True),
        (junction("any", {"op": "not", "value": close}, later), {"close", "later"}, True),
        (junction("all", {"op": "compare", "cmp": "eq", "left": choose(close, 1, 0),
                          "right": 1}, later), {"close", "later"}, True),
        (junction("all", choose(close, True, hidden), later), {"close", "later"}, True),
        (junction("any", junction("all", switch, hidden, False), later), {"switch", "later"}, True),
        (junction("all", choose(switch, junction("any", hidden, True),
                                junction("any", alternate, True)), later), {"switch", "later"}, True),
        (choose(switch, hidden, alternate), {"switch"}, False),
        (junction("all", members(switch, hidden), later), {"switch", "later"}, False),
        (junction("any", switch, True, hidden), {"switch"}, False),
        (junction("all", switch, hidden), {"switch"}, False),
    ]

    counts = Counter()
    env = ev.Environment({}, {}, frozenset(), {}, {})
    for expr, expected, fails_on_base in cases:
        counts["expression_controls"] += 1
        expected = {"demo.bcd." + suffix for suffix in expected}
        found: list[str] = []
        shadow(expr, env, found)
        if set(found) != expected:
            raise AssertionError("shadow cause set differs from the control")
        base = ev.collect_unconditional_causes(expr, env)
        if (set(base.names) != expected) != fails_on_base:
            raise AssertionError("base control did not show its expected difference")
        counts["expression_controls_failing_on_base"] += fails_on_base

        refs = sorted({node["name"] for node in walk(expr) if node["op"] == "ref"})
        closures = frozenset(node["source_set"] for node in walk(expr) if node["op"] == "require_closed")
        for values in product((False, True), repeat=len(refs)):
            completion = ev.Environment(dict(zip(refs, values)), {}, closures, {}, {})
            access = ev.AccessLog()
            ev.evaluate(expr, completion, access)
            counts["completed_evaluations"] += 1
            if not expected <= access.refs | access.closure_reads:
                raise AssertionError("a named cause is behind an unanswered input")

    for category in (ev.BLOCK_INVALID, ev.BLOCK_LOOKUP_MISS):
        found = []
        shadow({"op": "block", "code": category, "missing": ["demo.bcd.excluded"]}, env, found)
        if found:
            raise AssertionError("an invalid or lookup cause was named")
        counts["excluded_category_controls"] += 1
    return dict(counts)


def live_controls(results):
    """Check the two proposed live regressions using the saved-page pairs."""
    checks = [
        ("synthetic/base/scope-withheld", "rule.dependents-worksheet-line-1",
         "form1040.line-12e", {"taxpayer_over_65", "taxpayer_blind"}),
        ("synthetic/foreign-tax/empty-withheld", "rule.schedule3-line1-direct-ftc",
         "schedule3.line-1", {PREFIX + "direct-ftc.election", PREFIX + "direct-ftc-scope.no-form-4972-on-line16"}),
    ]
    for case, rule, line, names in checks:
        result = results[case]
        added = dict(result.get("grown", []))
        if not names <= set(added.get(PREFIX + rule, [])) or PREFIX + line not in result.get("new_questions", []):
            raise AssertionError("a live control did not gain its expected causes and line questions")
    base_withheld = dict(results["synthetic/base/empty-withheld"]["grown"])
    if PREFIX + "rule.schedule3-line1-direct-ftc" in base_withheld:
        raise AssertionError("the foreign tax credit scope opened without a positive subtotal")
    age_blindness = base_withheld[PREFIX + "rule.dependents-worksheet-line-1"]
    if set(age_blindness) != {"taxpayer_over_65", "taxpayer_blind"}:
        raise AssertionError("the dependents worksheet added a spouse cause")
    return {"live_controls_failing_on_base": len(checks), "live_conditional_controls": 2}


def shard_path(shards, shard):
    return SCRATCH / f"recorded-{shards}-{shard}.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--static", action="store_true")
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--combine", action="store_true")
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards:
        parser.error("shard must be between zero and shards minus one")
    SCRATCH.mkdir(parents=True, exist_ok=True)
    core = rr.resolve_core(CORE)
    if args.controls:
        print(json.dumps(expression_controls(), indent=2, sort_keys=True))
        return
    if args.static:
        print(json.dumps(static_census(core), indent=2, sort_keys=True))
        return
    if args.combine:
        lists = rr.recorded_lists()
        recorded = {}
        for shard in range(args.shards):
            with shard_path(args.shards, shard).open() as file:
                part = json.load(file)["results"]
            if set(part) != {key for key, _ in lists[shard::args.shards]}:
                raise ValueError("recorded shard is incomplete")
            recorded.update(part)
        with (SCRATCH / "synthetic-v120.json").open() as file:
            synthetic = json.load(file)["results"]
        inventory = static_census(core)
        summary = {
            "static": {key: value for key, value in inventory.items() if "rules_ahead_by_shape" not in key},
            "recorded": aggregate(recorded),
            "synthetic": aggregate(synthetic),
            "controls": {**expression_controls(), **live_controls(synthetic)},
        }
        for corpus in ("recorded", "synthetic"):
            if any(count for key, count in summary[corpus].items() if key.endswith("_violations")):
                raise AssertionError("a replay changed a protected output")
            if summary[corpus]["lines_losing_sentences"]:
                raise AssertionError("a previously visible reason disappeared")
        if len(recorded) != 775 or len(synthetic) != 40:
            raise AssertionError("a replay corpus is incomplete")
        print(json.dumps(summary, indent=2, sort_keys=True))
        return
    if args.synthetic:
        lists = synthetic_starts(core)
        path = SCRATCH / "synthetic-v120.json"
    else:
        lists = rr.recorded_lists()[args.shard::args.shards]
        path = shard_path(args.shards, args.shard)
    with path.with_suffix(".log").open("a") as log, redirect_stdout(log):
        results = rr.replay(lists, core, ReplayOne(), workers=args.workers, part=path)
    print(json.dumps(aggregate(results), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
