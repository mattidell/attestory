"""P0 census: codes that reach the RECORD_CODES collapse on core v117.

Run from the repository root:

    env -u FORCE_COLOR -u NO_COLOR python3 \\
      docs/phases/engine-breadth/milestones/block-code-kept-evidence/census.py

Writes the JSON files this directory cites. Synthetic demo.* only.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools import recorded_replay as rr  # noqa: E402

CONTENT = REPO / "packages/content/tax/2025"
CORE_VERSION = "v117"
CORE_ID = "tax.us.2025.package.core-calculations"
PATH_RE = re.compile(r"(/Users/|/private/|/tmp/|/var/)[^\s'\"\\]*")
P = "tax.us.2025."


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return PATH_RE.sub("<path>", value)[:240]
    if isinstance(value, list):
        return [_scrub(item) for item in value[:12]]
    return value


def _walk_block_codes(node: Any, found: set[str]) -> None:
    if isinstance(node, dict):
        if node.get("op") == "block" and isinstance(node.get("code"), str):
            found.add(node["code"])
        blocked = node.get("blocked")
        if isinstance(blocked, dict) and isinstance(blocked.get("code"), str):
            found.add(blocked["code"])
        if isinstance(node.get("block_code"), str):
            found.add(node["block_code"])
        for child in node.values():
            _walk_block_codes(child, found)
    elif isinstance(node, list):
        for child in node:
            _walk_block_codes(child, found)


def _v117_members() -> list[dict[str, Any]]:
    package = json.loads((CONTENT / f"package.core-calculations.{CORE_VERSION}.json").read_text(encoding="utf-8"))
    wanted = {(str(row["id"]), str(row["version"])) for row in package["members"]}
    members: list[dict[str, Any]] = []
    for path in sorted(CONTENT.glob("*.json")):
        name = path.name
        if name.startswith("package.") or name.startswith("published-"):
            continue
        body = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(body, dict):
            continue
        key = (str(body.get("id") or ""), str(body.get("version") or ""))
        if key in wanted:
            members.append(body)
    return members


def field_map(members: list[dict[str, Any]]) -> dict[str, list[str]]:
    """binds_symbol / publishes -> form-field ids in v117."""
    by_symbol: dict[str, list[str]] = defaultdict(list)
    for member in members:
        schema = str(member.get("schema") or "")
        if schema.startswith("form-field.") and isinstance(member.get("binds_symbol"), str):
            by_symbol[str(member["binds_symbol"])].append(str(member["id"]))
        if schema.startswith("attachment-rule."):
            by_symbol[str(member["id"])].append(str(member["id"]))
    return {key: sorted(set(value)) for key, value in by_symbol.items()}


def rule_publishes(members: list[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for member in members:
        schema = str(member.get("schema") or "")
        publishes = member.get("publishes")
        if schema.startswith("rule-artifact.") and isinstance(publishes, str):
            out[str(member["id"])] = publishes
    return out


def static_inventory() -> dict[str, Any]:
    from packages.derivation.evaluator import (
        BLOCK_ABSENT,
        BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
        BLOCK_CLOSURE,
        BLOCK_INVALID,
        BLOCK_LOOKUP_MISS,
    )
    from packages.derivation.runner import (
        COMPLETENESS_VALUE_VIOLATION,
        EXCLUSIVE_PRESENCE_CONFLICT,
        ITEMIZATION_TIE_OUT_VIOLATION,
        RECORD_CODES,
    )
    from packages.tax.loader import COVERED_FLAG_REFUSAL_CODE

    members = _v117_members()
    content_codes: dict[str, list[str]] = defaultdict(list)
    for member in members:
        found: set[str] = set()
        _walk_block_codes(member, found)
        for code in sorted(found):
            content_codes[code].append(str(member["id"]))
    engine_codes = {
        "LOOKUP_MISS": "packages/derivation/evaluator.py BLOCK_LOOKUP_MISS",
        "FAMILY_VALIDATION_BLOCKED": "packages/derivation/runner.py _evaluate_family_validation",
        COVERED_FLAG_REFUSAL_CODE: "packages/tax/loader.py COVERED_FLAG_REFUSAL_CODE",
        EXCLUSIVE_PRESENCE_CONFLICT: "packages/derivation/runner.py attempt_attachment",
        "CONSTRAINT_EVALUATION_FAILED": "family-validation missing token (code stays FAMILY_VALIDATION_BLOCKED)",
        "IDENTITY_EXCLUSIVITY_COLLISION": "family-validation missing token (code stays FAMILY_VALIDATION_BLOCKED)",
        "IDENTITY_COMPONENT_MISSING": "family-validation missing token (code stays FAMILY_VALIDATION_BLOCKED)",
        "FAMILY_DECLARATION_ABSENT": "family-validation missing token (code stays FAMILY_VALIDATION_BLOCKED)",
        "MEMBER_SOURCE_INDEX_SKEW": "family-validation missing token (code stays FAMILY_VALIDATION_BLOCKED)",
        "IDENTITY_EXCLUSIVITY_FAMILY_ABSENT": "family-validation missing token (code stays FAMILY_VALIDATION_BLOCKED)",
    }
    kept = {
        BLOCK_ABSENT,
        BLOCK_INVALID,
        BLOCK_CLOSURE,
        BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
        COMPLETENESS_VALUE_VIOLATION,
        ITEMIZATION_TIE_OUT_VIOLATION,
        *RECORD_CODES,
    }
    collapsing_from_content = sorted(code for code in content_codes if code not in RECORD_CODES)
    collapsing_from_engine = sorted(code for code in engine_codes if code not in RECORD_CODES)
    return {
        "core": CORE_VERSION,
        "member_count": len(members),
        "record_codes": sorted(RECORD_CODES),
        "content_block_codes": {
            code: {"in_record_codes": code in RECORD_CODES, "rules": ids}
            for code, ids in sorted(content_codes.items())
        },
        "engine_emitted_codes": engine_codes,
        "collapsing_content_codes": collapsing_from_content,
        "collapsing_engine_codes": collapsing_from_engine,
        "evaluator_kept": sorted(kept & {
            BLOCK_ABSENT, BLOCK_INVALID, BLOCK_CLOSURE, BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
        }),
        "field_map": field_map(members),
        "rule_publishes": rule_publishes(members),
    }


def _patch_execute() -> Any:
    from packages.derivation import live as live_mod

    captured: dict[str, Any] = {}
    original = getattr(live_mod, "execute_and_record_marshaled")

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        captured["result"] = result
        return result

    setattr(live_mod, "execute_and_record_marshaled", wrapped)
    captured["restore"] = lambda: setattr(live_mod, "execute_and_record_marshaled", original)
    return captured


def _collapses_from_result(
    result: Any,
    model: dict[str, Any] | None,
    publishes: dict[str, str],
    fields: dict[str, list[str]],
) -> list[dict[str, Any]]:
    from packages.derivation.runner import RECORD_CODES

    actual_by_rule: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in result.blocked:
        actual_by_rule[str(row["artifact_id"])].append(row)

    blocked_fields: dict[str, list[str]] = defaultdict(list)
    blocked_attachments: dict[str, list[str]] = defaultdict(list)
    if isinstance(model, dict):
        for section in model.get("sections") or []:
            field = section.get("field") or {}
            resolved = section.get("resolved") or {}
            if resolved.get("disposition") != "blocked":
                continue
            symbol = field.get("binds_symbol")
            fid = str(field.get("id") or "")
            if isinstance(symbol, str) and fid:
                blocked_fields[symbol].append(fid)
        for attachment in model.get("attachments") or []:
            resolved = attachment.get("resolved") or {}
            if resolved.get("disposition") != "blocked":
                continue
            aid = str(attachment.get("id") or "")
            if aid:
                blocked_attachments[aid].append(aid)

    collapses: list[dict[str, Any]] = []
    for rec in result.dispositions:
        if rec.get("disposition") != "blocked":
            continue
        rule_id = str(rec.get("artifact_id") or "")
        actuals = actual_by_rule.get(rule_id) or []
        actual = actuals.pop(0) if actuals else {}
        actual_code = str(actual.get("code") or "")
        recorded_code = str(rec.get("code") or "")
        if not actual_code or actual_code in RECORD_CODES:
            continue
        symbol = publishes.get(rule_id, "")
        lines = sorted(set(blocked_fields.get(symbol, []) or fields.get(symbol, [])))
        attachments = sorted(set(blocked_attachments.get(rule_id, []) or fields.get(rule_id, [])))
        collapses.append({
            "rule_id": rule_id,
            "actual_code": actual_code,
            "recorded_code": recorded_code,
            "missing": _scrub(list(actual.get("missing") or rec.get("missing") or [])),
            "symbol": symbol,
            "lines": lines,
            "attachments": attachments,
        })
    return collapses


def census_list(key: str, acts: rr.Acts, core: Any) -> dict[str, Any]:
    from packages.derivation.runner import RECORD_CODES

    captured = _patch_execute()
    run_id = "demo.bck.p0." + hashlib.sha256(key.encode()).hexdigest()[:16]
    try:
        saved = rr.saved_output(core, acts, run_id)
    except Exception as exc:  # the class name is the census outcome
        captured["restore"]()
        return {
            "outcome": "error",
            "error": type(exc).__name__,
            "message": _scrub(str(exc)),
            "collapses": [],
            "actual_codes": {},
            "recorded_codes": {},
        }
    captured["restore"]()
    result = captured.get("result")
    if saved.get("outcome") != "success":
        return {
            "outcome": str(saved.get("outcome") or "error"),
            "error": _scrub(saved.get("error")),
            "message": _scrub(str(saved.get("message") or ""))[:160],
            "collapses": [],
            "actual_codes": {},
            "recorded_codes": {},
        }
    if result is None:
        return {
            "outcome": "error",
            "error": "missing-run-result",
            "message": "execute_and_record_marshaled was not entered",
            "collapses": [],
            "actual_codes": {},
            "recorded_codes": {},
        }
    inventory = getattr(census_list, "_inventory", None)
    if inventory is None:
        raise RuntimeError("census_list inventory was not installed")
    model = saved.get("model") if isinstance(saved.get("model"), dict) else None
    collapses = _collapses_from_result(
        result, model, inventory["rule_publishes"], inventory["field_map"],
    )

    actual_codes = Counter(str(row.get("code")) for row in result.blocked)
    recorded_codes = Counter(
        str(row.get("code"))
        for row in result.dispositions
        if row.get("disposition") == "blocked" and row.get("code") in RECORD_CODES
    )
    return {
        "outcome": "success",
        "collapses": collapses,
        "actual_codes": dict(actual_codes),
        "recorded_codes": dict(recorded_codes),
        "blocked_rows": len(result.blocked),
    }


class CensusOne:
    """Picklable per-list callable for tools.recorded_replay.replay."""

    def __init__(self, publishes: dict[str, str], fields: dict[str, list[str]]) -> None:
        self.publishes = publishes
        self.fields = fields

    def __call__(self, key: str, acts: rr.Acts, cores: Any) -> dict[str, Any]:
        census_list._inventory = {  # type: ignore[attr-defined]
            "rule_publishes": self.publishes,
            "field_map": self.fields,
        }
        core = cores[0] if isinstance(cores, (list, tuple)) else cores
        return census_list(key, acts, core)


def aggregate(results: dict[str, Any]) -> dict[str, Any]:
    outcomes: Counter[str] = Counter()
    by_code: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, str]] = []
    refusals: Counter[str] = Counter()
    for key, row in results.items():
        outcomes[str(row.get("outcome") or "unknown")] += 1
        if row.get("outcome") == "refused":
            refusals[str(row.get("message") or row.get("error") or "refused")] += 1
            continue
        if row.get("outcome") != "success":
            errors.append({"key": key, "error": str(row.get("error") or ""), "message": str(row.get("message") or "")})
            continue
        seen_codes_this_list: set[str] = set()
        for collapse in row.get("collapses") or []:
            code = str(collapse["actual_code"])
            bucket = by_code.setdefault(code, {
                "code": code,
                "rows": 0,
                "lists": 0,
                "rules": Counter(),
                "lines": Counter(),
                "attachments": Counter(),
                "recorded_as": Counter(),
            })
            bucket["rows"] += 1
            bucket["rules"][collapse["rule_id"]] += 1
            bucket["recorded_as"][collapse["recorded_code"]] += 1
            for line in collapse.get("lines") or []:
                bucket["lines"][line] += 1
            for attachment in collapse.get("attachments") or []:
                bucket["attachments"][attachment] += 1
            seen_codes_this_list.add(code)
        for code in seen_codes_this_list:
            by_code[code]["lists"] += 1
    codes = []
    for code, bucket in sorted(by_code.items()):
        codes.append({
            "code": code,
            "rows": bucket["rows"],
            "lists": bucket["lists"],
            "rules": dict(bucket["rules"]),
            "lines": dict(bucket["lines"]),
            "attachments": dict(bucket["attachments"]),
            "recorded_as": dict(bucket["recorded_as"]),
        })
    return {
        "lists": len(results),
        "outcomes": dict(outcomes),
        "refusals": dict(refusals),
        "error_count": len(errors),
        "errors": errors[:20],
        "collapsed_codes": codes,
    }


def _v117_ready(acts: rr.Acts) -> rr.Acts:
    """Age and blindness facts the v88+ standard deduction reads."""
    from tests.helpers import current_core_returns as ccr

    return ccr.state_taxpayer_facts(acts, core="v88")


def _load_py(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _sale_case(core: Any, kind: str, term: str, variant: str) -> rr.Acts:
    from tests.helpers import current_core_returns as ccr

    harness = _load_py(
        "bck_p0_audit_harness",
        REPO / "docs/phases/engine-breadth/milestones/sale-family-audit-evidence/audit_harness.py",
    )
    probe = _load_py(
        "bck_p0_inventory_probe",
        REPO / "docs/phases/engine-breadth/milestones/sale-block-explanations-evidence/inventory_probe.py",
    )
    no_rows = {"proceeds": None, "basis": None, "adjustment": None}
    acts = harness.opened()
    if variant == "CODE_W_ON_GAIN":
        acts = harness.sale(
            acts, kind, term, proceeds=3000, basis=2000, wash=500,
            tag="demo.bck.wgain", rows=no_rows,
        )
        loss = False
    elif variant == "valid_loss":
        acts = harness.sale(
            acts, kind, term, proceeds=2000, basis=3000, wash=500,
            tag="demo.bck.wloss", rows=no_rows,
        )
        loss = True
    else:
        raise ValueError(variant)
    acts = harness.answer(acts, **harness.honest({kind}, loss=loss, new_questions=False))
    return list(probe.add_standard_answers(acts, core, harness, ccr, has_1099b=True, tag="bck"))


def synthetic_cases(core: Any) -> dict[str, Any]:
    from tests import test_w2g_gambling as w2g
    from tests.helpers import current_core_returns as ccr

    cases: list[tuple[str, rr.Acts]] = []
    cases.append(("synthetic/base-return", _v117_ready(list(ccr.base_return()))))
    cases.append((
        "synthetic/itemized-total-with-gambling-losses",
        _v117_ready(ccr.add_itemized_assertion(
            ccr.add_gambling_losses(w2g._w2g_return([(6000.0, 1440.0)]), [2000.0]),
            20000.0,
        )),
    ))
    cases.append((
        "synthetic/gambling-losses-no-itemized-assertion",
        _v117_ready(ccr.add_gambling_losses(w2g._w2g_return([(6000.0, 1440.0)]), [2000.0])),
    ))
    cases.append((
        "synthetic/itemized-assertion-no-losses",
        _v117_ready(ccr.add_itemized_assertion(w2g._w2g_return([(6000.0, 1440.0)]), 20000.0)),
    ))
    cases.append((
        "synthetic/family-validation-code-w-on-gain",
        _sale_case(core, "w", "st", "CODE_W_ON_GAIN"),
    ))
    cases.append((
        "synthetic/family-validation-valid-loss-control",
        _sale_case(core, "w", "st", "valid_loss"),
    ))
    results = {key: census_list(key, acts, core) for key, acts in cases}
    return {"results": results, "summary": aggregate(results)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=int, default=0, help="Replay only the first N recorded lists")
    parser.add_argument("--skip-recorded", action="store_true")
    parser.add_argument("--skip-synthetic", action="store_true")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = parser.parse_args()

    static = static_inventory()
    static_path = HERE / "census-static.json"
    # field_map and rule_publishes are large; keep a slim committed static file.
    slim = {
        key: value for key, value in static.items()
        if key not in {"field_map", "rule_publishes"}
    }
    slim["field_count"] = len(static["field_map"])
    slim["rule_publish_count"] = len(static["rule_publishes"])
    static_path.write_text(json.dumps(slim, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {static_path.name} members={slim['member_count']}", flush=True)

    core = rr.resolve_core(CORE_VERSION)
    assert core.version == CORE_VERSION
    census_list._inventory = {  # type: ignore[attr-defined]
        "rule_publishes": static["rule_publishes"],
        "field_map": static["field_map"],
    }
    worker = CensusOne(static["rule_publishes"], static["field_map"])

    recorded_summary: dict[str, Any] | None = None
    if not args.skip_recorded:
        lists = rr.recorded_lists()
        if args.sample:
            lists = lists[: args.sample]
        print(f"replaying {len(lists)} lists on {CORE_VERSION} workers={args.workers}", flush=True)
        part = HERE / "census-recorded-part.json"
        results = rr.replay(lists, (core,), worker, workers=args.workers, part=part)
        recorded_summary = aggregate(results)
        recorded_summary["core"] = CORE_VERSION
        recorded_summary["core_id"] = CORE_ID
        out = HERE / "census-recorded.json"
        out.write_text(json.dumps(recorded_summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {out.name} {recorded_summary['outcomes']}", flush=True)

    synthetic_summary: dict[str, Any] | None = None
    if not args.skip_synthetic:
        synthetic_summary = synthetic_cases(core)
        out = HERE / "census-synthetic.json"
        out.write_text(json.dumps(synthetic_summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {out.name} {synthetic_summary['summary']['outcomes']}", flush=True)

    combined = {
        "core": CORE_VERSION,
        "static": {
            "collapsing_content_codes": slim["collapsing_content_codes"],
            "collapsing_engine_codes": slim["collapsing_engine_codes"],
        },
        "recorded": recorded_summary,
        "synthetic": None if synthetic_summary is None else synthetic_summary["summary"],
    }
    (HERE / "census-summary.json").write_text(
        json.dumps(combined, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
