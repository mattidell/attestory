"""Core v124 census: box 7 loss reasons on lines 16, 21, 7a and dependents.

Evidence only for docs/phases/engine-breadth/milestones/box7-reason-polish.md
(Action 1). Nothing under packages/ is edited.

Reuses the box7-loss-reason targeted demo.* starts and the 775 recorded
lists of ``tools/recorded_replay.recorded_lists``. Every list runs on
published core v124 through the real coordinate run after the v110
sale-only migration. Per-list results stay under ``temp/box7-reason-polish/``
(ignored). The committed summary holds counts, rule ids, line names and
the synthetic table.

The three parked gaps:

* **line-identity** — a reason whose wording says "the line is not worked
  out" on a section other than Schedule D line 16.
* **repeat-wording** — two or more reasons on one section copy that
  wording in full, one per statement.
* **box7-question** — the unanswered box 7 question appears as a reason
  without a statement label, or without a question link, beside a labelled
  loss reason.

Run from the worktree root, in parallel:

    python3 <this file> --build && python3 <this file> --synthetic
    python3 <this file> --shards 3 --shard 0   (and 1, 2)
    python3 <this file> --combine --shards 3
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO))

from tools import recorded_replay as rr  # noqa: E402

CORE = "v124"
SCRATCH = REPO / "temp/box7-reason-polish"
PRIOR = HERE.parent / "box7-loss-reason-evidence" / "census.py"
P = "tax.us.2025."
LINE16 = P + "schedule-d.line-16"
LINE16_RULE = P + "rule.schedule-d-line16"
LINE16_SECTION = "line-sch-d-16"
LINE21_SECTION = "line-21"
LINE7A_SECTION = "line-7a"
FOCUS = (LINE16_SECTION, LINE21_SECTION, LINE7A_SECTION)
BOX7 = P + "f1099b.statement-box7-loss-not-allowed"
SLUGS = ("covered-st", "covered-lt", "covered-w-st", "covered-w-lt",
         "noncovered-st", "noncovered-lt", "code-b-st", "code-b-lt")
CHECK_RULE = {P + f"rule.f1099b.{slug}-txn.box7-loss-check": slug for slug in SLUGS}
CHECK_SYMBOL = {P + f"f1099b.{slug}-txn.box7-loss-check": slug for slug in SLUGS}
REASON_KEYS = (
    "sentence", "statementLabel", "statementPayerLabel",
    "memberLabel", "memberOrdinal", "saleLabel",
)
WORDING = (
    "You answered yes to box 7 for this statement, and a sale on it is at a loss. "
    "Box 7 marks a sale whose loss is not allowed. This app cannot yet work out Schedule D line 16 "
    "when a statement with box 7 checked has a sale at a loss, so the line is not worked out. "
    "If no sale on this statement has box 7 checked, change your box 7 answer for it to no."
)
BOX7_QUESTION = (
    "For each Form 1099-B or substitute statement you recorded a sale from, is box 7 "
    '("If checked, loss is not allowed based on amount in 1d") checked for any sale on it?'
)
LINE_IDENTITY_PHRASE = "the line is not worked out"


def prior() -> Any:
    return rr._module("b7p_prior_census", PRIOR)


def reason_view(reason: dict[str, Any]) -> dict[str, Any]:
    return {key: reason[key] for key in REASON_KEYS if key in reason}


def rendered_reason(reason: dict[str, Any]) -> str:
    """The list-item text the citation-walk page draws for one reason."""
    label = reason.get("statementLabel") or {}
    ordinal = reason.get("memberOrdinal")
    which = ""
    if isinstance(ordinal, int) and ordinal > 0:
        words = ("first", "second", "third", "fourth", "fifth", "sixth",
                 "seventh", "eighth", "ninth", "tenth")
        which = f" (the {words[ordinal - 1] if ordinal <= 10 else 'number ' + str(ordinal)} one you added with this name)"
    if isinstance(reason.get("memberLabel"), str) and reason["memberLabel"]:
        name = reason["memberLabel"] + which
    else:
        name = ", ".join(
            part for part in (
                label.get("statement"),
                reason.get("statementPayerLabel") or label.get("lender"),
            )
            if isinstance(part, str) and part
        )
    sentence = str(reason.get("sentence") or "")
    if reason.get("saleLabel"):
        return f"{reason['saleLabel']}: {sentence}"
    return f"{name}: {sentence}" if name else sentence


def classify_reasons(
    reasons: list[dict[str, Any]], linked: set[int], *, section_id: str,
) -> dict[str, Any]:
    wording_indices = [i for i, r in enumerate(reasons) if r.get("sentence") == WORDING]
    box7_indices = [i for i, r in enumerate(reasons) if r.get("sentence") == BOX7_QUESTION]
    labelled_wording = [
        i for i in wording_indices
        if isinstance((reasons[i].get("statementLabel") or {}).get("statement"), str)
    ]
    unlabelled_box7 = [i for i in box7_indices if "statementLabel" not in reasons[i]]
    labelled_box7 = [i for i in box7_indices if "statementLabel" in reasons[i]]
    unlinked_box7 = [i for i in box7_indices if i not in linked]
    linked_box7 = [i for i in box7_indices if i in linked]
    return {
        "wording_reasons": len(wording_indices),
        "wording_labelled": len(labelled_wording),
        "box7_question_reasons": len(box7_indices),
        "box7_unlabelled": len(unlabelled_box7),
        "box7_labelled": len(labelled_box7),
        "box7_unlinked": len(unlinked_box7),
        "box7_linked": len(linked_box7),
        "gap_line_identity": bool(wording_indices) and section_id != LINE16_SECTION,
        "gap_repeat_wording": len(wording_indices) >= 2,
        "gap_box7_unlabelled": bool(unlabelled_box7),
        "gap_box7_unlinked": bool(unlinked_box7),
        "gap_box7_beside_labelled_reason": bool(box7_indices) and bool(labelled_wording),
    }


def observe(saved: dict[str, Any]) -> dict[str, Any]:
    census = prior()
    if saved["outcome"] != "success":
        return {"outcome": saved["outcome"], "error": saved.get("error")}
    rows = saved["report"]["dispositions"]
    line16_rows = [r for r in rows if r.get("artifact_id") == LINE16_RULE]
    checks = [census.row_view(r) for r in rows if str(r.get("artifact_id")) in CHECK_RULE and r.get("disposition") == "blocked"]
    loss_checks = [c["rule"] for c in checks if c["code"] == "DEPENDENCY_ABSENT" and not c["missing"]]
    line16 = census.row_view(line16_rows[0]) if line16_rows else None
    by_section = census.section_by_id(saved["model"])
    deps = census.dependents(saved["model"])
    groups = {g["id"]: g for g in saved["model"].get("questionGroups") or []}

    def section_view(section_id: str) -> dict[str, Any]:
        section = by_section[section_id]
        resolved = section.get("resolved") or {}
        field = section.get("field") or {}
        reasons = [reason_view(r) for r in resolved.get("reasons") or []]
        linked: set[int] = set()
        question_refs = []
        for ref in resolved.get("questionRefs") or []:
            indices = [int(i) for i in ref.get("reasonIndices") or []]
            linked.update(indices)
            group = groups.get(ref.get("groupId"), {})
            target = group.get("answerTarget") or {}
            question_refs.append({
                "question": group.get("question"),
                "factTypeId": target.get("factTypeId"),
                "reasonIndices": indices,
            })
        gaps = classify_reasons(reasons, linked, section_id=section_id)
        return {
            "field": field.get("id"),
            "disposition": resolved.get("disposition"),
            "codes": resolved.get("activeCodes"),
            "reasons": reasons,
            "rendered_reasons": [rendered_reason(r) for r in reasons],
            "questions": question_refs,
            "explain": ((field.get("dispositions") or {}).get("blocked") or {}).get("explain"),
            **gaps,
        }

    result: dict[str, Any] = {
        "outcome": "success",
        "line16": line16,
        "blocked_checks": checks,
        "loss_checks": loss_checks,
        "box7_loss": bool(line16 and line16["disposition"] == "blocked"
                          and set(line16["missing"]) & {s for s, slug in CHECK_SYMBOL.items()
                                                        if P + f"rule.f1099b.{slug}-txn.box7-loss-check" in loss_checks}),
        "losses": census.loss_statements(saved),
        "sections": {},
    }
    wanted = {LINE16_SECTION, *deps}
    for section_id in wanted:
        if section_id not in by_section:
            continue
        resolved = by_section[section_id].get("resolved") or {}
        if section_id == LINE16_SECTION or resolved.get("disposition") == "blocked":
            result["sections"][section_id] = section_view(section_id)
    return result


def page_text(model: dict[str, Any], ids: set[str]) -> dict[str, str] | None:
    return prior().page_text(model, ids)


class ReplayOne:
    def __init__(self, *, render: bool, already_migrated: bool = False) -> None:
        self.render = render
        self.already_migrated = already_migrated

    def __call__(self, key: str, acts: Any, core: Any) -> dict[str, Any]:
        try:
            run_acts = acts if self.already_migrated else prior().migrated(acts)
        except Exception as exc:  # noqa: BLE001 - a list that cannot adopt v110 records why
            return {"outcome": "error", "error": "migration:" + type(exc).__name__}
        saved = rr.saved_output(core, run_acts, "demo.b7p.replay", capture_publications=True)
        result = observe(saved)
        if self.render and result["outcome"] == "success":
            labels = prior().labels_of(run_acts)
            result["labels"] = {f"{b}|{s}": labels.get(s, "") for b, s in result["losses"]["statements"]}
            result["page"] = page_text(saved["model"], set(result["sections"]))
        return result


def aggregate(results: dict[str, Any]) -> dict[str, Any]:
    c: Counter[str] = Counter()
    by_rule: Counter[str] = Counter()
    dep_lines: Counter[str] = Counter()
    statements_per_list: Counter[int] = Counter()
    gap_sections: Counter[str] = Counter()
    for result in results.values():
        c["lists"] += 1
        c["outcome_" + result["outcome"]] += 1
        if result["outcome"] != "success":
            continue
        line16 = result.get("line16") or {}
        c["line16_" + str(line16.get("disposition"))] += 1
        if result["blocked_checks"]:
            c["lists_with_a_blocked_box7_check"] += 1
        for check in result["blocked_checks"]:
            kind = "loss" if not check["missing"] else ("unanswered" if check["missing"] == [BOX7] else "other")
            c["blocked_check_rows_" + kind] += 1
        has_loss_reason = False
        list_gaps = Counter()
        for section_id, view in result["sections"].items():
            if view["wording_reasons"]:
                has_loss_reason = True
                if section_id == LINE16_SECTION:
                    c["line16_with_loss_reason"] += 1
                else:
                    c["dependent_with_loss_reason"] += 1
                    dep_lines[view["field"]] += 1
            for gap in (
                "gap_line_identity", "gap_repeat_wording",
                "gap_box7_unlabelled", "gap_box7_unlinked",
                "gap_box7_beside_labelled_reason",
            ):
                if view[gap]:
                    list_gaps[gap] += 1
                    gap_sections[f"{gap}:{section_id}"] += 1
            c["box7_question_reasons"] += view["box7_question_reasons"]
            c["box7_unlabelled"] += view["box7_unlabelled"]
            c["box7_labelled"] += view["box7_labelled"]
            c["box7_unlinked"] += view["box7_unlinked"]
            c["box7_linked"] += view["box7_linked"]
            c["wording_reasons"] += view["wording_reasons"]
        if has_loss_reason:
            c["lists_showing_a_box7_loss_reason"] += 1
            statements_per_list[len(result["losses"]["statements"])] += 1
            for rule in result["loss_checks"]:
                by_rule[rule] += 1
        if result["box7_loss"]:
            c["line16_refused_by_box7_loss"] += 1
        for gap, n in list_gaps.items():
            c["lists_" + gap] += 1
            c["section_occurrences_" + gap] += n
    return {
        **dict(c),
        "loss_check_rule_counts": dict(by_rule),
        "loss_statements_per_list": {str(k): v for k, v in sorted(statements_per_list.items())},
        "blocked_dependent_lines_with_loss_reason": dict(sorted(dep_lines.items())),
        "gap_section_counts": dict(sorted(gap_sections.items())),
    }


def targeted_table(results: dict[str, Any]) -> dict[str, Any]:
    table = {}
    for key, result in sorted(results.items()):
        name = key.removeprefix("targeted/")
        if result["outcome"] != "success":
            table[name] = {"outcome": result["outcome"]}
            continue
        focus = {}
        for section_id in FOCUS:
            view = result["sections"].get(section_id)
            if view is None:
                continue
            focus[section_id] = {
                "disposition": view["disposition"],
                "reasons": view["reasons"],
                "rendered_reasons": view["rendered_reasons"],
                "questions": view["questions"],
                "explain": view["explain"],
                "gap_line_identity": view["gap_line_identity"],
                "gap_repeat_wording": view["gap_repeat_wording"],
                "gap_box7_unlabelled": view["gap_box7_unlabelled"],
                "gap_box7_unlinked": view["gap_box7_unlinked"],
                "gap_box7_beside_labelled_reason": view["gap_box7_beside_labelled_reason"],
            }
        page = result.get("page") or {}
        table[name] = {
            "line16": result["line16"]["disposition"] if result["line16"] else None,
            "line16_code": (result["line16"] or {}).get("code"),
            "line16_missing": [n.removeprefix(P) for n in (result["line16"] or {}).get("missing", [])],
            "loss_checks": [r.removeprefix(P) for r in result["loss_checks"]],
            "loss_sales": result["losses"]["sales"],
            "loss_statements": len(result["losses"]["statements"]),
            "box7_loss": result["box7_loss"],
            "focus": focus,
            "page_focus": {sid: page[sid] for sid in FOCUS if sid in page},
            "other_blocked_dependents": sorted(
                v["field"].removeprefix(P) for k, v in result["sections"].items() if k not in FOCUS
            ),
            "dependent_gap_counts": dict(Counter(
                gap for k, v in result["sections"].items() if k not in FOCUS
                for gap, flag in (
                    ("line_identity", v["gap_line_identity"]),
                    ("repeat_wording", v["gap_repeat_wording"]),
                    ("box7_unlabelled", v["gap_box7_unlabelled"]),
                    ("box7_unlinked", v["gap_box7_unlinked"]),
                    ("box7_beside_labelled_reason", v["gap_box7_beside_labelled_reason"]),
                ) if flag
            )),
        }
    return table


def shard_path(shards: int, shard: int) -> Path:
    return SCRATCH / f"recorded-{shards}-{shard}.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="build the targeted starts into temp/")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--combine", action="store_true")
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    core = rr.resolve_core(CORE)
    if args.combine:
        lists = rr.recorded_lists()
        recorded: dict[str, Any] = {}
        for shard in range(args.shards):
            part = json.loads(shard_path(args.shards, shard).read_text())["results"]
            if set(part) != {key for key, _ in lists[shard::args.shards]}:
                raise ValueError("recorded shard is incomplete")
            recorded.update(part)
        synthetic = json.loads((SCRATCH / "synthetic.json").read_text())["results"]
        if len(recorded) != 775:
            raise AssertionError("the recorded corpus is incomplete")
        summary = {
            "core": CORE,
            "recorded": aggregate(recorded),
            "targeted_demo": aggregate(synthetic),
            "targeted_table": targeted_table(synthetic),
        }
        (SCRATCH / "census-summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8",
        )
        print(json.dumps(summary, indent=2, sort_keys=True))
        return
    if args.build:
        (SCRATCH / "targeted.json").write_text(json.dumps(prior().targeted_starts()), encoding="utf-8")
        return
    if args.synthetic:
        lists = [tuple(item) for item in json.loads((SCRATCH / "targeted.json").read_text(encoding="utf-8"))]
        path = SCRATCH / "synthetic.json"
        per_list = ReplayOne(render=True, already_migrated=True)
    else:
        lists = rr.recorded_lists()[args.shard::args.shards]
        path = shard_path(args.shards, args.shard)
        per_list = ReplayOne(render=False)
    with path.with_suffix(".log").open("a") as log, redirect_stdout(log):
        results = rr.replay(lists, core, per_list, workers=args.workers, part=path)
    print(json.dumps(aggregate(results), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
