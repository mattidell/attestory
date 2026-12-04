"""Core v122 census: Schedule D line 16 refused by a Form 1099-B box 7 loss.

Evidence only for docs/phases/engine-breadth/milestones/box7-loss-reason.md
(Action 1). Nothing under packages/ is edited.

Every list runs on published core v122 through the real coordinate run
(``tools/recorded_replay.saved_output``) after the v110 sale-only migration
a workspace performs (``tools/sale_amounts_migration``). One in-process hook
watches the projection:

* ``presentation_projection._closure_question_reasons`` is wrapped. It
  returns the real result, so the saved page is the base page. When the walk
  can reach a box 7 loss check that blocked with ``DEPENDENCY_ABSENT`` and an
  empty ``missing`` (the box 7 loss), the hook walks the same row a second
  time with that check explained by a stand-in sentence, through the
  constraint-meaning lookup the walk already has. That second walk is the
  candidate design measured, not built: it says, for every line, whether a
  loss reason would show (every other cause on the walk has a declared
  sentence or question) or the line would keep its field sentence.

The statements a loss reason would name are the subjects whose per-sale
verdict published ``disallowed``, grouped by broker and statement.

Run from the worktree root, in parallel:

    python3 <this file> --build && python3 <this file> --synthetic
    python3 <this file> --shards 3 --shard 0   (and 1, 2)
    python3 <this file> --combine --shards 3

Use ``--track1`` on each command to compare the published v122 and v123
runs, storing the comparison in a separate ignored directory.

Per-list results stay under ``temp/box7-loss-reason/`` (ignored). The
committed summary holds counts, rule ids and line names only. The targeted
starts use demo.* data and their page text is committed in p0.md.
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import redirect_stdout
import copy
import json
from pathlib import Path
import sys
import tempfile
from typing import Any
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO))

from packages.derivation import presentation_projection as pp  # noqa: E402
from tools import recorded_replay as rr  # noqa: E402

CORE = "v122"
SCRATCH = REPO / "temp/box7-loss-reason"
SUCCESSOR = "v123"
P = "tax.us.2025."
B7 = HERE.parent / "f1099b-box7-loss-evidence"
LE = HERE.parent / "line-explanations-evidence" / "probe.py"
LINE16 = P + "schedule-d.line-16"
LINE16_RULE = P + "rule.schedule-d-line16"
LINE16_SECTION = "line-sch-d-16"
BOX7 = P + "f1099b.statement-box7-loss-not-allowed"
SLUGS = ("covered-st", "covered-lt", "covered-w-st", "covered-w-lt",
         "noncovered-st", "noncovered-lt", "code-b-st", "code-b-lt")
CHECK_SYMBOL = {P + f"f1099b.{slug}-txn.box7-loss-check": slug for slug in SLUGS}
CHECK_RULE = {P + f"rule.f1099b.{slug}-txn.box7-loss-check": slug for slug in SLUGS}
VERDICT_PREFIX = {P + f"f1099b.{slug}-txn.box7-verdict|": slug for slug in SLUGS}
TOKEN = "demo.box7-loss-reason.design-token"
STAND_IN = "[candidate: the box 7 loss reason, one per statement]"
WORDING = (
    "You answered yes to box 7 for this statement, and a sale on it is at a loss. "
    "Box 7 marks a sale whose loss is not allowed. This app cannot yet work out Schedule D line 16 "
    "when a statement with box 7 checked has a sale at a loss, so the line is not worked out. "
    "If no sale on this statement has box 7 checked, change your box 7 answer for it to no."
)


# ----------------------------------------------------------------------
# The projection hook


DESIGN: list[dict[str, Any]] = []
_original_walk = pp._closure_question_reasons
_FRESH = {
    "question_refs_out": list, "withholding_reasons_out": dict,
    "sale_reasons_out": dict, "answer_sentences_out": set,
}


def loss_blocked(rows: Any) -> bool:
    return any(
        r.get("disposition") == "blocked" and r.get("code") == "DEPENDENCY_ABSENT"
        and not r.get("missing") and str(r.get("artifact_id")) in CHECK_RULE
        for r in rows or ()
    )


def hooked_walk(row: Any, **kw: Any) -> list[dict[str, Any]]:
    base = _original_walk(row, **kw)
    by_symbol = kw["by_symbol"]
    losses = [symbol for symbol in CHECK_SYMBOL if loss_blocked(by_symbol.get(symbol))]
    if losses:
        patched = dict(by_symbol)
        for symbol in losses:
            patched[symbol] = [
                dict(r, missing=[TOKEN]) if loss_blocked([r]) else r for r in by_symbol[symbol]
            ]
        meanings = dict(kw.get("constraint_meanings") or {})
        meanings[TOKEN] = STAND_IN
        trial = dict(kw, by_symbol=patched, constraint_meanings=meanings)
        for name, kind in _FRESH.items():
            if trial.get(name) is not None:
                trial[name] = kind()
        design = _original_walk(dict(row), **trial)
        DESIGN.append({
            "artifact_id": row.get("artifact_id"),
            "missing": list(row.get("missing") or []),
            "base": [r.get("sentence") for r in base],
            "design": [r.get("sentence") for r in design],
            "design_questions": len(trial.get("question_refs_out") or []),
        })
    return base


# ----------------------------------------------------------------------
# Reading one saved run


def dependents(model: dict[str, Any]) -> list[str]:
    """Sections whose disposition tree reaches Schedule D line 16 (line 16 excluded)."""
    nodes = model.get("dispositionNodes") or {}
    reach: dict[str, bool] = {}

    def reaches(symbol: str, active: frozenset[str]) -> bool:
        if symbol == LINE16:
            return True
        if symbol in reach:
            return reach[symbol]
        if symbol in active:
            return False
        node = nodes.get(symbol) or {}
        found = any(reaches(child, active | {symbol}) for child in node.get("children") or [])
        reach[symbol] = found
        return found

    out = []
    for section in model.get("sections") or []:
        root = (model.get("sectionRoots") or {}).get(section["id"]) or {}
        if section["id"] == LINE16_SECTION or root.get("kind") != "disposition":
            continue
        if reaches(str(root.get("root")), frozenset()):
            out.append(section["id"])
    return out


def section_by_id(model: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in model.get("sections") or []}


def labels_of(acts: list[dict[str, Any]]) -> dict[str, str]:
    return {
        str(a["payload"]["entity"]["id"]): str(a["payload"]["entity"].get("label") or "")
        for a in acts if a.get("kind") == "entity-introduced"
    }


def key_of(fact_id: str, name: str) -> str | None:
    for part in fact_id.split("|", 1)[-1].split(","):
        k, _, v = part.partition("=")
        if k == name:
            return v
    return None


def loss_statements(saved: dict[str, Any]) -> dict[str, Any]:
    """Sales whose verdict published ``disallowed``, by family and by (broker, statement)."""
    sales: Counter[str] = Counter()
    statements: set[tuple[str, str]] = set()
    for finding in (saved.get("findings") or {}).values():
        symbol = str(finding.get("symbol") or "")
        slug = next((s for prefix, s in VERDICT_PREFIX.items() if symbol.startswith(prefix)), None)
        if slug is None or finding.get("value") != "disallowed":
            continue
        subject = symbol.split("|", 1)[1]
        sales[slug] += 1
        statements.add((key_of(subject, "broker") or "", key_of(subject, "statement") or ""))
    return {"sales": dict(sales), "statements": sorted(statements)}


def row_view(row: dict[str, Any]) -> dict[str, Any]:
    return {"rule": row.get("artifact_id"), "disposition": row.get("disposition"),
            "code": row.get("code"), "missing": list(row.get("missing") or [])}


def observe(saved: dict[str, Any], design: list[dict[str, Any]]) -> dict[str, Any]:
    if saved["outcome"] != "success":
        return {"outcome": saved["outcome"], "error": saved.get("error")}
    rows = saved["report"]["dispositions"]
    line16_rows = [r for r in rows if r.get("artifact_id") == LINE16_RULE]
    checks = [row_view(r) for r in rows if str(r.get("artifact_id")) in CHECK_RULE and r.get("disposition") == "blocked"]
    loss_checks = [c["rule"] for c in checks if c["code"] == "DEPENDENCY_ABSENT" and not c["missing"]]
    line16 = row_view(line16_rows[0]) if line16_rows else None
    by_section = section_by_id(saved["model"])
    deps = dependents(saved["model"])
    by_artifact = {}
    for item in design:
        by_artifact.setdefault((item["artifact_id"], tuple(item["missing"])), item)

    def section_view(section_id: str) -> dict[str, Any]:
        section = by_section[section_id]
        resolved = section.get("resolved") or {}
        field = section.get("field") or {}
        out: dict[str, Any] = {
            "field": field.get("id"),
            "disposition": resolved.get("disposition"),
            "codes": resolved.get("activeCodes"),
            "reasons": [{k: v for k, v in r.items() if k in ("sentence", "statementLabel", "statementPayerLabel")}
                        for r in resolved.get("reasons") or []],
            "questions": len(resolved.get("questionRefs") or []),
            "explain": ((field.get("dispositions") or {}).get("blocked") or {}).get("explain"),
        }
        records = (saved["model"].get("dispositionNodes") or {}).get(field.get("binds_symbol"), {}).get("records")
        row = records[0] if records else None
        if resolved.get("disposition") == "blocked" and row is not None:
            trial = by_artifact.get((row.get("artifact_id"), tuple(row.get("missing") or [])))
            if trial is not None:
                out["design"] = trial["design"]
                out["design_questions"] = trial["design_questions"]
        return out

    result: dict[str, Any] = {
        "outcome": "success",
        "line16": line16,
        "blocked_checks": checks,
        "loss_checks": loss_checks,
        "box7_loss": bool(line16 and line16["disposition"] == "blocked"
                          and set(line16["missing"]) & {s for s, slug in CHECK_SYMBOL.items()
                                                        if P + f"rule.f1099b.{slug}-txn.box7-loss-check" in loss_checks}),
        "losses": loss_statements(saved),
        "sections": {},
    }
    if LINE16_SECTION in by_section:
        result["sections"][LINE16_SECTION] = section_view(LINE16_SECTION)
    for section_id in deps:
        if (by_section[section_id].get("resolved") or {}).get("disposition") == "blocked":
            result["sections"][section_id] = section_view(section_id)
    return result


# ----------------------------------------------------------------------
# Rendering (targeted starts only)


def page_text(model: dict[str, Any], ids: set[str]) -> dict[str, str] | None:
    from packages.derivation.live_session import _render_page
    from packages.derivation.live_workspace import WorkspaceCapability

    probe = rr._module("b7r_line_explanations_probe", LE)
    with tempfile.TemporaryDirectory() as tmp:
        capability = WorkspaceCapability(Path(tmp))
        path = Path(tmp) / "model.json"
        path.write_text(json.dumps(model), encoding="utf-8")
        page = _render_page(REPO, capability, path)
    return probe.rendered_text(page, ids)


# ----------------------------------------------------------------------
# Per list


def migrated(acts: Any) -> Any:
    from tools.sale_amounts_migration import migrate_recorded_acts
    return migrate_recorded_acts(acts)


class ReplayOne:
    def __init__(self, *, render: bool, already_migrated: bool = False) -> None:
        self.render = render
        self.already_migrated = already_migrated

    def __call__(self, key: str, acts: Any, core: Any) -> dict[str, Any]:
        try:
            run_acts = acts if self.already_migrated else migrated(acts)
        except Exception as exc:  # noqa: BLE001 - a list that cannot adopt v110 records why
            return {"outcome": "error", "error": "migration:" + type(exc).__name__}
        DESIGN.clear()
        with patch.object(pp, "_closure_question_reasons", hooked_walk):
            saved = rr.saved_output(core, run_acts, "demo.b7r.replay", capture_publications=True)
        result = observe(saved, list(DESIGN))
        if self.render and result["outcome"] == "success":
            labels = labels_of(run_acts)
            result["labels"] = {f"{b}|{s}": labels.get(s, "") for b, s in result["losses"]["statements"]}
            result["page"] = page_text(saved["model"], set(result["sections"]))
        return result


def normalize_successor(value: Any) -> Any:
    """Fold the two scheduled version advances when comparing saved state."""
    if isinstance(value, list):
        return [normalize_successor(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: normalize_successor(item) for key, item in value.items()}
    if result.get("id") == P + "package.core-calculations" and result.get("version") == SUCCESSOR:
        result["version"] = CORE
    if isinstance(result.get("id"), str) and result["id"] in CHECK_RULE and result.get("version") == "v2":
        result["version"] = "v1"
    return result


def protected_snapshot(saved: dict[str, Any]) -> dict[str, Any]:
    """Use published symbols to identify regenerated finding and act IDs."""
    findings = saved["findings"]
    aliases = {fid: f"finding~{finding['symbol']}" for fid, finding in findings.items()}
    if len(aliases) != len(set(aliases.values())):
        raise ValueError("expected one publication per symbol")
    model, report = saved["model"], saved["report"]
    for row in report["dispositions"]:
        if row.get("act_id") and row.get("finding_id") in aliases:
            aliases[row["act_id"]] = f"act~{aliases[row['finding_id']]}"
    normalized_model = rr._canonical(model, aliases, {}, ())
    normalized_report = rr._canonical({**report, "publications": findings}, aliases, {}, ())
    snapshot = rr.snapshot(normalized_model, normalized_report)
    snapshot["records"][-2:] = rr._order_invariants(model)
    return snapshot


def compare_saved(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compare the saved page, report and every publication, prior to rendering."""
    if before["outcome"] != "success" or after["outcome"] != "success":
        return {"protected_violation": before != after}
    changed = []
    unexpected_reasons = 0
    lines_with_other_reasons = 0
    old_sections = section_by_id(before["model"])
    old_line = observe(before, [])
    allowed = {LINE16_SECTION, *dependents(before["model"])} if old_line["box7_loss"] else set()
    clean = normalize_successor(after)
    for section in clean["model"]["sections"]:
        resolved = section["resolved"]
        old = old_sections.get(section["id"], {}).get("resolved", {})
        reasons = resolved.get("reasons", [])
        loss = [item for item in reasons if item["sentence"] == WORDING]
        if not loss:
            continue
        changed.append(section["id"])
        if (section["id"] not in allowed or any(
            not item.get("statementLabel", {}).get("statement") for item in loss
        )):
            unexpected_reasons += 1
        old_reasons = old.get("reasons", [])
        remaining = [item for item in reasons if item in old_reasons]
        extra = [item for item in reasons if item not in loss and item not in old_reasons]
        lines_with_other_reasons += bool(extra)
        if remaining or "reasons" in old:
            resolved["reasons"] = remaining
        else:
            resolved.pop("reasons")
    diffs = rr.diff_snapshots(protected_snapshot(before), protected_snapshot(clean))
    return {
        "protected_violation": bool(diffs or unexpected_reasons),
        "diff_attributes": sorted({f'{diff["kind"]}:{diff["attribute"]}' for diff in diffs}),
        "changed_sections": changed,
        "lines_with_other_reasons": lines_with_other_reasons,
        "report_rows": len(before["report"]["dispositions"]),
        "publications": len(before["findings"]),
    }


class CompareReplay:
    def __init__(self, *, targeted: bool) -> None:
        self.targeted = targeted

    def __call__(self, key: str, acts: Any, cores: tuple[Any, Any]) -> dict[str, Any]:
        try:
            run_acts = acts if self.targeted else migrated(acts)
        except Exception as exc:  # noqa: BLE001 - both cores use this same migration
            return {"outcome": "error", "error": "migration:" + type(exc).__name__}
        before, after = [
            rr.saved_output(core, run_acts, "demo.b7r.replay", capture_publications=True)
            for core in cores
        ]
        result = observe(after, [])
        result["comparison"] = compare_saved(before, after)
        if self.targeted and after["outcome"] == "success":
            result["page"] = page_text(after["model"], set(result["sections"]))
        return result


# ----------------------------------------------------------------------
# Targeted demo.* starts


def _relabel(acts: list[dict[str, Any]], labels: dict[str, str]) -> list[dict[str, Any]]:
    for act in acts:
        if act.get("kind") == "entity-introduced":
            entity = act["payload"]["entity"]
            if entity["id"] in labels:
                entity["label"] = labels[entity["id"]]
    return acts


def targeted_starts() -> list[tuple[str, Any]]:
    from tests.helpers.current_core_returns import state_taxpayer_facts

    track0 = rr._module("b7r_track0", B7 / "track0.py")
    probe = track0.load_probe()
    h = probe.h
    core = h.Core("v84", "v82", "v82")

    def finish(acts: Any, labels: dict[str, str]) -> Any:
        acts = state_taxpayer_facts(acts, core="v88")
        return migrated(_relabel(acts, labels))

    names = {f"demo.sfa.{tag}.statement": f"demo statement {tag.upper()}" for tag in ("a", "b", "c", "s")}
    names.update({f"demo.sfa.{tag}.broker": f"demo broker {tag.upper()}" for tag in ("a", "b", "c", "s")})
    starts = []

    def two(first: tuple[str, str, str, int, int], second: tuple[str, str, str, int, int],
            answers: dict[str, str | None], *, strip: str | None = None) -> Any:
        acts = h.opened()
        kinds = set()
        for tag, kind, term, proceeds, basis in (first, second):
            kw: dict[str, Any] = {}
            if kind == "codeb":
                kw["corrected"] = basis
                basis += 500
            acts = h.sale(acts, kind, term, tag=tag, proceeds=proceeds, basis=basis, **kw)
            kinds.add(kind)
        acts = probe.prepare(acts, core, kinds, True)
        acts = probe.box7(acts, core, answers)
        if strip:
            acts = h.strip(acts, strip)
        return acts

    # One loss per family, box 7 yes.
    for slug, _kind, _term in track0.FAMILY:
        acts, _ = track0.one_sale(probe, core, slug, "loss", "yes", tag="s")
        starts.append((f"targeted/one_loss/{slug}", finish(acts, names)))
    # Controls that publish.
    acts, _ = track0.one_sale(probe, core, "covered-st", "gain", "yes", tag="s")
    starts.append(("targeted/yes_gain", finish(acts, names)))
    acts, _ = track0.one_sale(probe, core, "covered-st", "loss", "no", tag="s")
    starts.append(("targeted/no_loss", finish(acts, names)))
    # Unanswered box 7 alone.
    acts, _ = track0.one_sale(probe, core, "covered-st", "gain", None, tag="s")
    starts.append(("targeted/unanswered_gain", finish(acts, names)))
    # Two box 7 statements, both at a loss, one family.
    starts.append(("targeted/two_statements_two_losses", finish(two(
        ("a", "covered", "st", 1000, 2000), ("b", "covered", "st", 1000, 1500), {"*": "yes"}), names)))
    # Two box 7 statements at a loss in two families.
    starts.append(("targeted/two_statements_two_families", finish(two(
        ("a", "covered", "st", 1000, 2000), ("b", "noncovered", "lt", 1000, 1500), {"*": "yes"}), names)))
    # Two box 7 statements, one family: A at a loss, B a gain.
    starts.append(("targeted/loss_beside_yes_gain", finish(two(
        ("a", "covered", "st", 1000, 2000), ("b", "covered", "st", 2000, 1000), {"*": "yes"}), names)))
    # A at a loss with box 7 yes; B at a loss with box 7 no.
    starts.append(("targeted/loss_beside_no_loss", finish(two(
        ("a", "covered", "st", 1000, 2000), ("b", "covered", "st", 1000, 1500),
        {"demo.sfa.a.statement": "yes", "demo.sfa.b.statement": "no"}), names)))
    # One statement with a gain and a loss, box 7 yes.
    acts = h.opened()
    acts = h.sale(acts, "covered", "st", tag="a", proceeds=2000, basis=1000)
    acts = probe.sale_on(acts, "covered", "st", "c", statement_tag="a", proceeds=1000, basis=2000)
    acts = probe.prepare(acts, core, {"covered"}, True)
    acts = probe.box7(acts, core, {"*": "yes"})
    starts.append(("targeted/same_statement_gain_and_loss", finish(acts, names)))
    # A box 7 loss beside another line 16 cause.
    starts.append(("targeted/loss_beside_unanswered_other_family", finish(two(
        ("a", "covered", "st", 1000, 2000), ("b", "covered", "lt", 2000, 1000),
        {"demo.sfa.a.statement": "yes", "demo.sfa.b.statement": None}), names)))
    starts.append(("targeted/loss_beside_unanswered_same_family", finish(two(
        ("a", "covered", "st", 1000, 2000), ("b", "covered", "st", 2000, 1000),
        {"demo.sfa.a.statement": "yes", "demo.sfa.b.statement": None}), names)))
    acts, _ = track0.one_sale(probe, core, "covered-st", "loss", "yes", tag="s")
    acts = h.strip(acts, h.family_id("covered", "lt", None) + ".source-closure")
    starts.append(("targeted/loss_beside_count_not_ready", finish(acts, names)))
    acts = track0.wage(probe, core)
    acts = h.strip(acts, h.family_id("covered", "lt", None) + ".source-closure")
    starts.append(("targeted/count_not_ready_alone", finish(acts, names)))
    # Release the evidence loader the box 7 harness takes, as recorded_lists does.
    try:
        from tests import evidence_loader

        owner = evidence_loader.current_owner()
        if owner:
            evidence_loader.release(owner)
    except (ImportError, AttributeError):
        pass
    return starts


# ----------------------------------------------------------------------
# Aggregation (counts, rule ids and line names only)


def aggregate(results: dict[str, Any]) -> dict[str, Any]:
    c: Counter[str] = Counter()
    by_rule: Counter[str] = Counter()
    line16_missing_len: Counter[int] = Counter()
    other_names: Counter[str] = Counter()
    dep_lines: Counter[str] = Counter()
    design_line: Counter[str] = Counter()
    design_dep: Counter[str] = Counter()
    sentences_line16: Counter[str] = Counter()
    statements_per_list: Counter[int] = Counter()
    changed_sections: Counter[str] = Counter()
    for result in results.values():
        c["lists"] += 1
        c["outcome_" + result["outcome"]] += 1
        if "comparison" in result:
            compare = result["comparison"]
            c["protected_violations"] += compare["protected_violation"]
            c["report_rows_compared"] += compare.get("report_rows", 0)
            c["publications_compared"] += compare.get("publications", 0)
            c["lists_gaining_reason"] += bool(compare.get("changed_sections"))
            c["lines_with_other_reasons"] += compare.get("lines_with_other_reasons", 0)
            changed_sections.update(compare.get("changed_sections", []))
        if result["outcome"] != "success":
            continue
        line16 = result.get("line16") or {}
        c["line16_" + str(line16.get("disposition"))] += 1
        if result["blocked_checks"]:
            c["lists_with_a_blocked_box7_check"] += 1
        for check in result["blocked_checks"]:
            kind = "loss" if not check["missing"] else ("unanswered" if check["missing"] == [BOX7] else "other")
            c["blocked_check_rows_" + kind] += 1
        if not result["box7_loss"]:
            continue
        c["line16_refused_by_box7_loss"] += 1
        statements_per_list[len(result["losses"]["statements"])] += 1
        for rule in result["loss_checks"]:
            by_rule[rule] += 1
        line16_missing_len[len(line16["missing"])] += 1
        c["line16_code_" + str(line16["code"])] += 1
        for name in line16["missing"]:
            if name not in CHECK_SYMBOL:
                other_names[name] += 1
        for section_id, view in result["sections"].items():
            has_reasons = bool(view["reasons"])
            shown = "reasons" if has_reasons else "field_sentence"
            design = view.get("design")
            outcome = "none" if design is None else ("loss_reason" if STAND_IN in design else "field_sentence")
            if section_id == LINE16_SECTION:
                c["line16_page_" + shown] += 1
                if not has_reasons:
                    sentences_line16["explain_is_v5_disjunction"] += view["explain"] == FIELD_EXPLAIN
                design_line[outcome] += 1
            else:
                dep_lines[view["field"]] += 1
                c["dependent_page_" + shown] += 1
                design_dep[outcome] += 1
    return {
        **dict(c),
        "loss_check_rule_counts": dict(by_rule),
        "line16_missing_length": {str(k): v for k, v in sorted(line16_missing_len.items())},
        "line16_other_missing_names": dict(other_names),
        "loss_statements_per_list": {str(k): v for k, v in sorted(statements_per_list.items())},
        "blocked_dependent_lines": dict(sorted(dep_lines.items())),
        "line16_field_sentence": dict(sentences_line16),
        "design_line16": dict(design_line),
        "design_dependents": dict(design_dep),
        **({"sections_gaining_reason": dict(sorted(changed_sections.items()))} if changed_sections else {}),
    }


FIELD_EXPLAIN = json.loads(
    (REPO / "packages/content/tax/2025/schedule-d.line-16.form-field.v5.json").read_text(encoding="utf-8")
)["dispositions"]["blocked"]["explain"]


def targeted_table(results: dict[str, Any]) -> dict[str, Any]:
    table = {}
    for key, result in sorted(results.items()):
        if result["outcome"] != "success":
            table[key] = {"outcome": result["outcome"]}
            continue
        line = result["sections"].get(LINE16_SECTION) or {}
        table[key.removeprefix("targeted/")] = {
            "line16": result["line16"]["disposition"] if result["line16"] else None,
            "line16_code": (result["line16"] or {}).get("code"),
            "line16_missing": [n.removeprefix(P) for n in (result["line16"] or {}).get("missing", [])],
            "loss_checks": [r.removeprefix(P) for r in result["loss_checks"]],
            "other_blocked_checks": [
                {"rule": c["rule"].removeprefix(P), "missing": [n.removeprefix(P) for n in c["missing"]]}
                for c in result["blocked_checks"] if c["missing"]
            ],
            "loss_sales": result["losses"]["sales"],
            "loss_statements": len(result["losses"]["statements"]),
            "line16_reasons": len(line.get("reasons") or []),
            "line16_questions": line.get("questions", 0),
            "blocked_dependents": sorted(v["field"].removeprefix(P) for k, v in result["sections"].items()
                                         if k != LINE16_SECTION),
            "dependents_with_reasons": sorted(v["field"].removeprefix(P) for k, v in result["sections"].items()
                                              if k != LINE16_SECTION and v["reasons"]),
            "design_line16": None if line.get("design") is None else (
                "loss_reason" if STAND_IN in line["design"] else "field_sentence"),
            "design_line16_other_sentences": [s for s in line.get("design") or [] if s != STAND_IN],
            "design_dependents": dict(Counter(
                "none" if v.get("design") is None else ("loss_reason" if STAND_IN in v["design"] else "field_sentence")
                for k, v in result["sections"].items() if k != LINE16_SECTION)),
        }
    return table


def shard_path(shards: int, shard: int) -> Path:
    return SCRATCH / f"recorded-{shards}-{shard}.json"


def main() -> None:
    global SCRATCH
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="build the targeted starts into temp/")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--combine", action="store_true")
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--track1", action="store_true")
    args = parser.parse_args()
    if args.track1:
        SCRATCH = REPO / "temp/box7-loss-track1"
    SCRATCH.mkdir(parents=True, exist_ok=True)
    core = (rr.resolve_core(CORE), rr.resolve_core(SUCCESSOR)) if args.track1 else rr.resolve_core(CORE)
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
            "core": SUCCESSOR if args.track1 else CORE,
            "recorded": aggregate(recorded),
            "targeted_demo": aggregate(synthetic),
            "targeted_table": targeted_table(synthetic),
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
        return
    if args.build:
        # Built in its own process: the box 7 harness installs the evidence
        # loader, which a spawned replay worker cannot start under.
        (SCRATCH / "targeted.json").write_text(json.dumps(targeted_starts()), encoding="utf-8")
        return
    if args.synthetic:
        lists = [tuple(item) for item in json.loads((SCRATCH / "targeted.json").read_text(encoding="utf-8"))]
        path = SCRATCH / "synthetic.json"
        per_list = ReplayOne(render=True, already_migrated=True)
    else:
        lists = rr.recorded_lists()[args.shard::args.shards]
        path = shard_path(args.shards, args.shard)
        per_list = ReplayOne(render=False)
    if args.track1:
        per_list = CompareReplay(targeted=args.synthetic)
    with path.with_suffix(".log").open("a") as log, redirect_stdout(log):
        results = rr.replay(lists, core, per_list, workers=args.workers, part=path)
    print(json.dumps(aggregate(results), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
