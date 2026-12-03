"""Core v121 census: Schedule 1 line 10 blocked on a Part I absence answer.

Evidence only. Nothing under packages/ is edited. Two in-process hooks
watch the real run.

* ``_Run._selection_block`` is observed whenever a ``rule-artifact.v13``/``v14``
  selection rule blocks because a ``requires`` name of its selected
  declaration is not yet a symbol. That branch records the missing names and
  stops; it never evaluates the declaration's ``when`` or ``value``.
* For Schedule 1 line 10 the hook also builds the environment the runner
  would hand the declaration and evaluates every completion of the missing
  absence answers (each admitted enum value) with the ordinary evaluator
  and with the core v121 collector (``collect_decided_causes``, guard then
  value, as ``_Run._unconditional_causes`` does). A Form 1099-K cause the
  collector names in every completion is needed whatever the absence answer
  is; one named in only some completions waits correctly.

Each start runs twice: once observed only (the base), once with the
candidate design applied: the v121 collector's names on the actual
environment appended after the recorded ``missing`` of a selection rule
blocked on its ``requires``. The comparison reuses the blocked-cause-decided
census ``compare``.

Run from the worktree root, in parallel:

    python3 <this file> --shards 3 --shard 0   (and 1, 2)
    python3 <this file> --synthetic
    python3 <this file> --combine --shards 3

The same runs with ``--line10-only`` measure the narrow route, which
appends on Schedule 1 line 10 alone; ``--combine`` reads both.

``--track1`` runs the built v122 and checks each saved line against v121.
On v122 it also compares the report and presentation with the switch off.

``--trace`` prints the line 10 shape alone. Per-start results stay under
``temp/line10-both-questions/`` (ignored). The committed summary holds
counts, rule ids and line names only. Synthetic starts use demo.* data.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
import copy
from dataclasses import replace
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
from packages.tax import loader  # noqa: E402
from tools import recorded_replay as rr  # noqa: E402

CORE = "v121"
SCRATCH = REPO / "temp/line10-both-questions"
P = "tax.us.2025."
BCD = HERE.parent / "blocked-cause-decided-evidence" / "census.py"
BCN = HERE.parent / "blocked-cause-named-evidence" / "census.py"
LINE10 = P + "rule.schedule1-line10"
SECTION = "line-sch1-10"
FAMILY = P + "f1099k"
UNRESOLVED = P + "f1099k.unresolved"
NOT_ABSENCE = {P + "schedule1.line7-unemployment", P + "schedule1.line8b-gambling"}
ONE = P + "schedule1-part1-scope.no-sch1-line3-business"


def is_k(name: str) -> bool:
    return name == FAMILY or name.startswith(FAMILY + ".")


# ----------------------------------------------------------------------
# Static shape


def line10_rule(core: Any) -> dict[str, Any]:
    package = json.loads(core.package_path.read_text())
    pin, = (m for m in package["members"] if m["id"] == LINE10)
    for path in core.package_path.parent.glob("rule.schedule1-line10*.json"):
        rule = json.loads(path.read_text())
        if rule.get("version") == pin["version"]:
            return rule
    raise ValueError("line 10 rule not found")


def trace(core: Any) -> dict[str, Any]:
    rule = line10_rule(core)
    selection = rule["selection"]
    out: dict[str, Any] = {"rule": LINE10, "version": rule["version"], "schema": rule["schema"]}
    for decl in [*selection["paths"], selection["default"]]:
        when = decl.get("when")
        arms = when.get("args", []) if isinstance(when, dict) else []
        shape = []
        for arm in arms:
            if arm["op"] == "require_closed":
                shape.append("require_closed " + arm["source_set"])
            else:
                shape.append(arm["op"] + " " + arm["left"]["name"] + " eq yes")
        value = decl.get("value")
        out[decl["id"]] = {
            "requires": len(decl.get("requires") or []),
            "absence_requires": len([n for n in decl.get("requires") or [] if n not in NOT_ABSENCE]),
            "when_op": when.get("op") if isinstance(when, dict) else when,
            "when_arms": shape,
            "value_op": value.get("op") if isinstance(value, dict) else value,
            "reads_subject_results": [r["symbol"] for r in decl.get("reads_subject_results") or []],
        }
        if isinstance(value, dict) and value.get("op") == "choose":
            out[decl["id"]]["value_shape"] = {
                "when": value["when"]["op"], "then": value["then"]["op"], "else": value["else"]["op"],
                "else_members": [m.get("name") for m in value["else"].get("members", [])],
            }
    return out


# ----------------------------------------------------------------------
# Hooks

RECORDS: list[dict[str, Any]] = []
APPLY = [False]
# Narrow route: append only on Schedule 1 line 10.
ONLY_LINE10 = [False]
original_block = runner._Run._selection_block


def declaration_env(run: Any, rule: dict[str, Any], declaration: dict[str, Any]) -> Any:
    """The environment ``_attempt_v13_selection`` would evaluate with."""
    env = run.env()
    family = rule.get("recorded_column_family")
    if isinstance(family, str) and family in run.recorded_column_admissions:
        env = replace(env, closed_sets=env.closed_sets | {family})
    return replace(env, subject_results={
        read["symbol"]: run._subject_results(read) for read in runner._declared_reads(declaration)
    })


def collected(declaration: dict[str, Any], env: Any) -> list[str]:
    """``_Run._unconditional_causes`` on a declaration, with the v121 collector."""
    guard = ev.collect_decided_causes(declaration.get("when", True), env)
    names = list(guard.names)
    if guard.value:
        names += [n for n in ev.collect_decided_causes(declaration["value"], env).names if n not in names]
    return names


def ordinary(declaration: dict[str, Any], env: Any) -> list[Any]:
    try:
        if not ev.evaluate(declaration.get("when", True), env, ev.AccessLog()):
            return ["inapplicable"]
        ev.evaluate(declaration["value"], env, ev.AccessLog())
        return ["published"]
    except ev.EvalBlocked as exc:
        return ["blocked", exc.category, [n for n in exc.missing if isinstance(n, str)]]


def completions(declaration: dict[str, Any], env: Any, absent: list[str]) -> list[dict[str, Any]]:
    domains = [env.categorical_domains.get(name) or ["yes", "no"] for name in absent]
    out = []
    for values in product(*domains):
        bound = dict(zip(absent, values))
        env2 = replace(
            env,
            symbols={**env.symbols, **bound},
            symbol_fact_types={**env.symbol_fact_types, **{name: name for name in absent}},
        )
        out.append({
            "all_yes": all(value == "yes" for value in values),
            "ordinary": ordinary(declaration, env2),
            "named": collected(declaration, env2),
        })
    return out


def hooked_block(self: Any, rule: dict[str, Any], *, code: str, missing: list[str],
                 extra_pins: list[dict[str, Any]] | None = None,
                 explanation_causes: tuple[str, ...] = ()) -> str:
    missing = list(missing)
    plan, declaration = self._selection_plan(rule)
    requires = self._selection_requires(rule, plan, declaration) if plan in {"path", "default"} else []
    if code == ev.BLOCK_ABSENT and missing and set(missing) <= set(requires):
        env = declaration_env(self, rule, declaration)
        names = collected(declaration, env)
        added = [n for n in names if n not in missing]
        record: dict[str, Any] = {
            "rule": rule["id"], "path": declaration.get("id"), "missing": list(missing), "added": added,
        }
        if rule["id"] == LINE10:
            absent = [n for n in missing if n not in NOT_ABSENCE]
            record.update({
                "absent": absent,
                "family_closed": FAMILY in env.closed_sets,
                "g1_closed": P + "f1099g.1" in env.closed_sets,
                "unresolved_symbol": UNRESOLVED in env.symbols,
                "completions": completions(declaration, env, absent) if absent and len(absent) <= 12 else [],
            })
        RECORDS.append(record)
        if APPLY[0] and (rule["id"] == LINE10 or not ONLY_LINE10[0]):
            missing = missing + added
    return original_block(
        self, rule, code=code, missing=missing, extra_pins=extra_pins,
        explanation_causes=explanation_causes,
    )


# ----------------------------------------------------------------------
# Per start


def _bcd() -> Any:
    return rr._module("l10_bcd_census", BCD)


def sentences(model: dict[str, Any], section: str) -> list[str]:
    for s in model.get("sections", []):
        if s["id"] == section:
            return [r["sentence"] for r in (s.get("resolved") or {}).get("reasons") or [] if "sentence" in r]
    return []


def page_sentences(model: dict[str, Any]) -> set[str]:
    return {
        r["sentence"] for s in model.get("sections", [])
        for r in (s.get("resolved") or {}).get("reasons") or [] if "sentence" in r
    }


def line10_row(report: dict[str, Any]) -> dict[str, Any] | None:
    rows = [r for r in report["dispositions"] if r["artifact_id"] == LINE10]
    return rows[0] if rows else None


class ReplayOne:
    def __init__(self, only_line10: bool = False) -> None:
        self.only_line10 = only_line10

    def __call__(self, key: str, acts: Any, core: Any) -> dict[str, Any]:
        bcd = _bcd()
        ONLY_LINE10[0] = self.only_line10
        runs = []
        records = []
        with patch.object(runner._Run, "_selection_block", hooked_block):
            for apply in (False, True):
                RECORDS.clear()
                APPLY[0] = apply
                runs.append(rr.saved_output(core, acts, "demo.l10bq.replay", capture_publications=True))
                records.append(list(RECORDS))
        before, after = runs
        result = bcd.compare(before, after)
        result["records"] = records[0]
        result["records_match"] = [
            {k: v for k, v in r.items() if k != "completions"} for r in records[0]
        ] == [{k: v for k, v in r.items() if k != "completions"} for r in records[1]]
        if before["outcome"] == "success":
            result["line10"] = {
                "before_row": line10_row(before["report"]),
                "after_row": line10_row(after["report"]),
                "before": sentences(before["model"], SECTION),
                "after": sentences(after["model"], SECTION),
                "unresolved_section": sentences(before["model"], "line-f1099k-unresolved"),
                "page": sorted(page_sentences(before["model"])),
                "page_after": sorted(page_sentences(after["model"])),
            }
        return result


def question_sets(model: dict[str, Any]) -> dict[str, set[tuple[str, str]]]:
    """All question targets and their linked scopes on each line."""
    groups = {group["id"]: group for group in model["questionGroups"]}
    return {
        section["id"]: {
            (json.dumps(groups[ref["groupId"]]["answerTarget"], sort_keys=True),
             json.dumps(scope, sort_keys=True))
            for ref in (section.get("resolved") or {}).get("questionRefs", ())
            for scope in ref["scopes"]
        }
        for section in model["sections"]
    }


def line_codes(model: dict[str, Any]) -> dict[str, list[str]]:
    return {
        section["id"]: (section.get("resolved") or {}).get("activeCodes", [])
        for section in model["sections"]
    }


def block_codes(rows: list[dict[str, Any]]) -> list[tuple[str, str | None, list[str]]]:
    return [(row["artifact_id"], row.get("code"), (row.get("missing") or [])[:1]) for row in rows]


def without_embedded_missing(model: dict[str, Any]) -> dict[str, Any]:
    page = copy.deepcopy(model)
    for node in page.get("dispositionNodes", {}).values():
        for row in node["records"]:
            row.pop("missing", None)
    return page


class ReplayTrack1:
    def __init__(self, *, recorded: bool) -> None:
        self.recorded = recorded

    def __call__(self, key: str, acts: Any, cores: tuple[Any, Any]) -> dict[str, Any]:
        old, new = cores
        run_id = "demo.l10bq.replay"
        before = rr.saved_output(old, acts, run_id, capture_publications=True)
        after = rr.saved_output(new, acts, run_id, capture_publications=True)
        if before["outcome"] != "success" or after["outcome"] != "success":
            result = _bcd().compare(before, after)
        else:
            before_model, after_model = before["model"], after["model"]
            old_questions, new_questions = question_sets(before_model), question_sets(after_model)
            assert old_questions.keys() == new_questions.keys(), "saved line identities changed"
            assert all(q <= new_questions[line] for line, q in old_questions.items()), "a line lost a question"
            assert line_codes(before_model) == line_codes(after_model), "a line changed code"
            old_rows, new_rows = (saved["report"]["dispositions"] for saved in (before, after))
            assert block_codes(old_rows) == block_codes(new_rows), "a report code or first cause changed"
            prefix_violations = sum(
                (new_row.get("missing") or [])[:len(old_row.get("missing") or [])] != (old_row.get("missing") or [])
                for old_row, new_row in zip(old_rows, new_rows, strict=True)
            )
            grown_question_lines = sum(new_questions[line] > q for line, q in old_questions.items())

            with patch.object(loader, "selection_causes_named", return_value=False):
                baseline = rr.saved_output(new, acts, run_id, capture_publications=True)
            result = _bcd().compare(baseline, after)
            counts = result["counts"]
            counts["lines_checked"] = len(old_questions)
            counts["rows_checked"] = len(old_rows)
            counts["missing_prefix_rows_checked"] = len(old_rows)
            counts["missing_prefix_violations"] = prefix_violations
            counts["lines_question_set_grew"] = grown_question_lines
            counts["new_page_sentences"] = len(page_sentences(after_model) - page_sentences(baseline["model"]))
            counts["page_model_changes"] = int(baseline["model"] != after_model)
            if self.recorded:
                assert without_embedded_missing(baseline["model"]) == without_embedded_missing(after_model), (
                    "recorded page changed outside the embedded missing lists"
                )
        assert not any(
            count for name, count in result["counts"].items()
            if name.endswith("_violations") or name == "lines_losing_sentences"
        ), "a protected output changed"
        # Per-list artifacts are ignored. Keep only counts for publication.
        return {"counts": result["counts"]}


# ----------------------------------------------------------------------
# Synthetic demo.* starts


def ft(act: dict[str, Any]) -> str:
    finding = (act.get("payload") or {}).get("finding") or {}
    return str(finding.get("fact_id", "")).split("|", 1)[0]


K_STATES = {
    # name: (statements, closed); a statement is (box 4, circumstance withheld)
    "resolved": ("supported", True),
    "unresolved": ("unsupported", True),
    "open": ("supported", False),
    "unresolved-open": ("unsupported", False),
    "none": (None, True),
    "none-open": (None, False),
}
A_STATES = ("answered", "one-withheld", "all-withheld", "one-no")


def targeted_starts(core: Any) -> list[tuple[str, Any]]:
    from tests.helpers.current_core_returns import state_taxpayer_facts
    from tests.test_f1099k_personal_item_sale_track1 import Q5
    from tests.test_form_1099_k_income import _splice_many
    from tools.sale_amounts_migration import migrate_recorded_acts

    h = rr._get_harness()
    base = h.answer(h.opened(), **h.honest(set()))
    base = h.say(base, P + "f1099b.no-sale-box4-present", "no", "demo.l10bq.no-b")
    base = state_taxpayer_facts(base, core="v88")
    absence = [n for n in line10_rule(core)["selection"]["default"]["requires"] if n not in NOT_ABSENCE]
    starts = []
    for k_name, (stmt, closed) in K_STATES.items():
        statements = [] if stmt is None else [(0.0, Q5 if stmt == "unsupported" else None)]
        for a_name in A_STATES:
            acts = copy.deepcopy(base)
            if a_name == "one-withheld":
                acts = [a for a in acts if ft(a) != ONE]
            elif a_name == "all-withheld":
                acts = [a for a in acts if ft(a) not in absence]
            elif a_name == "one-no":
                for act in acts:
                    if ft(act) == ONE:
                        act["payload"]["finding"]["value"] = "no"
            acts = migrate_recorded_acts(_splice_many(acts, statements=statements, closed=closed))
            starts.append((f"targeted/{k_name}/{a_name}", acts))
    return starts


def prior_starts(core: Any) -> list[tuple[str, Any]]:
    prior = rr._module("l10_bcn_census", BCN)
    prior.CORE_VERSION = CORE
    return [
        (key, prior.materialize(payload["persona"], payload["kept"]))
        for key, payload in prior.synthetic_starts(core)
    ]


# ----------------------------------------------------------------------
# Aggregation


def occurrence(result: dict[str, Any]) -> dict[str, Any] | None:
    """The line 10 record when its row waits on an absence answer."""
    for record in result.get("records", []):
        if record["rule"] == LINE10 and record.get("absent"):
            return record
    return None


def classify(result: dict[str, Any]) -> dict[str, Any] | None:
    record = occurrence(result)
    if record is None:
        return None
    comps = record["completions"]
    named = [set(filter(is_k, c["named"])) for c in comps]
    every = set.intersection(*named) if named else set()
    some = set.union(*named) if named else set()
    first = [c["ordinary"] for c in comps]
    line = result.get("line10") or {}
    before = line.get("before", [])
    after = line.get("after", [])
    k_before = [s for s in before if "1099-K" in s or s in line.get("unresolved_section", [])]
    return {
        "path": record["path"],
        "absent": len(record["absent"]),
        "family_closed": record["family_closed"],
        "unresolved_symbol": record["unresolved_symbol"],
        "k_open": bool(some) or not record["family_closed"],
        "k_every": sorted(every),
        "k_some_only": sorted(some - every),
        "completions": len(comps),
        "completion_outcomes": Counter(
            o[0] if o[0] != "blocked" else "blocked " + o[1] + " " + ",".join(o[2]) for o in first
        ),
        "added": record["added"],
        "line_before": len(before),
        "line_after": len(after),
        "k_sentences_before": len(k_before),
        "k_sentences_after": len([s for s in after if "1099-K" in s or s in line.get("unresolved_section", [])]),
        "new_on_line": sorted(set(after) - set(before)),
        "new_to_page": sorted(set(after) - set(line.get("page", []))),
    }


def aggregate(results: dict[str, Any]) -> dict[str, Any]:
    bcd = _bcd()
    counts = Counter(bcd.aggregate(results))
    by_rule: Counter[str] = Counter()
    grown_rule: Counter[str] = Counter()
    added_names: Counter[str] = Counter()
    occ: Counter[str] = Counter()
    for key, result in results.items():
        counts["records_mismatch"] += not result.get("records_match", True)
        for record in result.get("records", []):
            by_rule[record["rule"]] += 1
            grown_rule[record["rule"]] += bool(record["added"])
            added_names.update(record["added"])
        c = classify(result)
        if c is None:
            continue
        occ["line10_absence_blocked"] += 1
        occ["with_k_question_open"] += c["k_open"]
        occ["k_cause_every_completion"] += bool(c["k_every"])
        occ["k_cause_some_completions_only"] += bool(c["k_some_only"])
        occ["k_sentence_on_line_base"] += bool(c["k_sentences_before"])
        occ["k_sentence_added_by_design"] += c["k_sentences_after"] > c["k_sentences_before"]
        occ["k_closure_question_new_to_page"] += any("1099-K" in s for s in c["new_to_page"])
    return {
        **{k: v for k, v in counts.items() if not isinstance(v, dict)},
        **{k: v for k, v in bcd.aggregate(results).items() if isinstance(v, dict)},
        "selection_requires_blocks_by_rule": dict(by_rule),
        "selection_rows_with_candidates_by_rule": {k: v for k, v in grown_rule.items() if v},
        "selection_candidate_names": dict(added_names),
        "line10": dict(occ),
    }


def synthetic_table(results: dict[str, Any]) -> dict[str, Any]:
    table = {}
    for key, result in sorted(results.items()):
        if not key.startswith("targeted/"):
            continue
        c = classify(result)
        line = result.get("line10") or {}
        row = line.get("before_row") or {}
        entry: dict[str, Any] = {
            "outcome": result["counts"].get("success") and "success" or "other",
            "line10": row.get("disposition"),
            "code": row.get("code"),
            "missing_absence": len([n for n in row.get("missing") or [] if not is_k(n)]),
            "missing_k": sorted(n for n in row.get("missing") or [] if is_k(n)),
            "line_sentences": len(line.get("before", [])),
            "k_sentences": len([s for s in line.get("before", []) if "1099-K" in s
                                or s in line.get("unresolved_section", [])]),
        }
        if c is not None:
            entry.update({
                "path": c["path"], "completions": c["completions"],
                "completion_outcomes": dict(c["completion_outcomes"]),
                "k_every": c["k_every"], "k_some_only": c["k_some_only"],
                "design_adds": c["added"],
                "design_line_sentences": c["line_after"],
                "design_k_sentences": c["k_sentences_after"],
                "design_questions_new_to_page": len(c["new_to_page"]),
            })
        table[key.removeprefix("targeted/")] = entry
    return table


def shard_path(shards: int, shard: int, suffix: str = "") -> Path:
    return SCRATCH / f"recorded{suffix}-{shards}-{shard}.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--combine", action="store_true")
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--line10-only", action="store_true",
                        help="apply the candidate on Schedule 1 line 10 alone (the narrow route)")
    parser.add_argument("--track1", action="store_true", help="replay the built successor against v121")
    args = parser.parse_args()
    if args.track1 and (args.trace or args.combine or args.line10_only):
        parser.error("--track1 runs the shipped generic route on a shard or on the demo starts")
    SCRATCH.mkdir(parents=True, exist_ok=True)
    core = rr.resolve_core(CORE)
    if args.trace:
        print(json.dumps(trace(core), indent=2))
        return
    if args.combine:
        lists = rr.recorded_lists()
        expected = len(K_STATES) * len(A_STATES)

        def load(suffix: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
            recorded: dict[str, Any] = {}
            for shard in range(args.shards):
                part = json.loads(shard_path(args.shards, shard, suffix).read_text())["results"]
                if set(part) != {key for key, _ in lists[shard::args.shards]}:
                    raise ValueError("recorded shard is incomplete")
                recorded.update(part)
            synthetic = json.loads((SCRATCH / f"synthetic{suffix}.json").read_text())["results"]
            prior = {k: v for k, v in synthetic.items() if not k.startswith("targeted/")}
            targeted = {k: v for k, v in synthetic.items() if k.startswith("targeted/")}
            if len(recorded) != 775 or len(prior) != 40 or len(targeted) != expected:
                raise AssertionError("a replay corpus is incomplete")
            return recorded, prior, targeted

        summary: dict[str, Any] = {"core": CORE, "trace": trace(core)}
        for route, suffix in (("generic", ""), ("line10_only", "-line10")):
            recorded, prior, targeted = load(suffix)
            summary[route] = {
                "recorded": aggregate(recorded),
                "prior_demo": aggregate(prior),
                "targeted_demo": aggregate(targeted),
                "targeted_table": synthetic_table(targeted),
            }
        print(json.dumps(summary, indent=2, sort_keys=True, default=dict))
        return
    suffix = "-track1" if args.track1 else "-line10" if args.line10_only else ""
    if args.synthetic:
        lists = targeted_starts(core) + prior_starts(core)
        path = SCRATCH / f"synthetic{suffix}.json"
    else:
        lists = rr.recorded_lists()[args.shard::args.shards]
        path = shard_path(args.shards, args.shard, suffix)
    with path.with_suffix(".log").open("a") as log, redirect_stdout(log):
        if args.track1:
            results = rr.replay(
                lists, (core, rr.resolve_core("v122")), ReplayTrack1(recorded=not args.synthetic),
                workers=args.workers, part=path,
            )
        else:
            results = rr.replay(lists, core, ReplayOne(args.line10_only), workers=args.workers, part=path)
    if args.track1:
        if args.synthetic:
            groups = {
                "prior_demo": {k: v for k, v in results.items() if k.startswith("synthetic/")},
                "targeted_demo": {k: v for k, v in results.items() if k.startswith("targeted/")},
            }
        else:
            groups = {"recorded": results}
        print(json.dumps({group: _bcd().aggregate(rows) for group, rows in groups.items()}, indent=2, sort_keys=True))
        return
    print(json.dumps(aggregate(results), indent=2, sort_keys=True, default=dict))


if __name__ == "__main__":
    main()
