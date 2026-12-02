"""P0 shadow census: causes a blocked rule could already know, on core v117.

Evidence only. Nothing under packages/ is edited. The runner is observed, not
changed: two in-process hooks watch it while the real run proceeds.

* Every blocked row the ordinary path records (``_Run.attempt``,
  ``_Run.finalize_unreached``) is shadowed at the moment it is recorded: the
  shadow re-reads the rule's ``requires``, ``when`` and ``value`` against the
  same environment, and keeps going past every blocking node, collecting every
  cause.
* A subject-scoped rule (``subject_dispatch.evaluate_subject_scoped_rule``) is
  shadowed when its ``when`` or ``value`` blocks, with the per-subject
  environment the dispatcher built.

A cause is ``unconditional`` when the engine reaches it whatever any
unanswered input turns out to be, and ``conditional`` when it sits behind an
unknown guard, an unknown ``choose`` or ``conditional_dependency_set``
condition, or a later arm of ``all`` / ``any`` after an unknown arm. A blocked
node that can only settle to true (PENDING) does not make what follows it
conditional.

The shadow is checked against the engine: on every ordinary published row it
must compute the published value with no cause, on every guard-false row it
must compute a false guard, and on every blocked row it must contain the
recorded ``missing`` and never compute a value the engine did not.

Run from the repository root:

    env -u FORCE_COLOR -u NO_COLOR python3 \\
      docs/phases/engine-breadth/milestones/blocked-cause-named-evidence/census.py

Per-list results go to ``temp/blocked-cause-named/`` (ignored). The committed
``census-summary.json`` holds counts, rule ids, symbols, fact-type and family
ids and line ids only. Synthetic cases use demo.* data.
"""

from __future__ import annotations

import argparse
import copy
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
P = "tax.us.2025."
SCRATCH = REPO / "temp/blocked-cause-named"
UNCOND = "unconditional"
COND = "conditional"


class _Unknown:
    def __init__(self, name: str) -> None:
        self.name = name

    def __repr__(self) -> str:
        return self.name


# The engine blocks here and the answer could go either way.
UNKNOWN = _Unknown("UNKNOWN")
# The engine blocks here, but once answered this can only be true: a blocked
# ``require_closed``, ``require_paired`` or ``conditional_dependency_set``, or
# an ``all`` / ``any`` that such an answer settles to true.
PENDING = _Unknown("PENDING")
ONLY_TRUE_OPS = frozenset({"require_closed", "require_paired"})


def blocked(value: Any) -> bool:
    return value is UNKNOWN or value is PENDING


# --------------------------------------------------------------------------
# The shadow evaluator
# --------------------------------------------------------------------------


def _is_expr(node: Any) -> bool:
    return isinstance(node, dict) and isinstance(node.get("op"), str)


def _children(expr: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for value in expr.values():
        if _is_expr(value):
            found.append(value)
        elif isinstance(value, list):
            found.extend(item for item in value if _is_expr(item))
    return found


def scan(expr: Any, env: Any, tier: str, out: list[dict[str, Any]]) -> Any:
    """Evaluate like the engine, but record every blocking node and keep going.

    Returns the value where the engine would compute one, and UNKNOWN or
    PENDING wherever the engine would raise. Leaves are evaluated by the real
    evaluator, so a value the shadow computes is the engine's value. ``tier``
    is UNCOND while the engine reaches this node whatever the unanswered
    inputs turn out to be.
    """
    from packages.derivation.evaluator import AccessLog, EvalBlocked, evaluate

    if not _is_expr(expr):
        return expr
    op = expr["op"]
    if op == "all":
        uncertain = pending = False
        for arm in expr["args"]:
            value = scan(arm, env, COND if uncertain else tier, out)
            if value is UNKNOWN:
                uncertain = True
            elif value is PENDING:
                pending = True
            elif not value:
                return UNKNOWN if (uncertain or pending) else False
        if uncertain:
            return UNKNOWN
        return PENDING if pending else True
    if op == "any":
        uncertain = pending = False
        for arm in expr["args"]:
            value = scan(arm, env, COND if (uncertain or pending) else tier, out)
            if value is UNKNOWN:
                uncertain = True
            elif value is PENDING:
                pending = True
            elif value:
                return PENDING if (uncertain or pending) else True
        if uncertain:
            return UNKNOWN
        return PENDING if pending else False
    if op == "choose":
        condition = scan(expr["when"], env, tier, out)
        if condition is UNKNOWN:
            scan(expr["then"], env, COND, out)
            scan(expr["else"], env, COND, out)
            return UNKNOWN
        if condition is PENDING:
            scan(expr["then"], env, tier, out)
            return UNKNOWN
        return scan(expr["then"] if condition else expr["else"], env, tier, out)
    if op == "conditional_dependency_set":
        condition = scan(expr["condition"], env, tier, out)
        if condition is UNKNOWN:
            for member in expr["members"]:
                scan(member, env, COND, out)
            return PENDING
        if condition is not PENDING and not condition:
            return True
        values = [scan(member, env, tier, out) for member in expr["members"]]
        return PENDING if (condition is PENDING or any(blocked(value) for value in values)) else True
    unknown = False
    for child in _children(expr):
        if blocked(scan(child, env, tier, out)):
            unknown = True
    if unknown:
        return UNKNOWN
    try:
        return evaluate(expr, env, AccessLog())
    except EvalBlocked as exc:
        out.append({
            "category": exc.category,
            "names": [str(name) for name in exc.missing],
            "tier": tier,
            "declaring": bool(exc.from_declaring_block),
        })
        return PENDING if op in ONLY_TRUE_OPS else UNKNOWN


def shadow_rule(rule: dict[str, Any], env: Any, requires_missing: list[str]) -> dict[str, Any]:
    """Every cause the rule could know now, in requires, when, value order."""
    causes: list[dict[str, Any]] = []
    if requires_missing:
        causes.append({
            "category": "DEPENDENCY_ABSENT", "names": list(requires_missing),
            "tier": UNCOND, "declaring": False,
        })
    guard = scan(rule.get("when", True), env, UNCOND, causes)
    value: Any = UNKNOWN
    if guard is UNKNOWN:
        scan(rule.get("value"), env, COND, causes)
        guard_state = "unknown"
    elif guard is PENDING:
        # The guard blocks now but can only settle to true: value is reached.
        scan(rule.get("value"), env, UNCOND, causes)
        guard_state = "pending-true"
    elif guard:
        value = scan(rule.get("value"), env, UNCOND, causes)
        guard_state = "true"
    else:
        guard_state = "false"
    return {"causes": causes, "guard": guard_state, "value": value}


def ordered_names(causes: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """(name, tier, category) once per name, unconditional preferred."""
    seen: dict[str, tuple[str, str, str]] = {}
    order: list[str] = []
    for cause in causes:
        for name in cause["names"]:
            if name not in seen:
                seen[name] = (name, cause["tier"], cause["category"])
                order.append(name)
            elif cause["tier"] == UNCOND and seen[name][1] == COND:
                seen[name] = (name, UNCOND, cause["category"])
    return [seen[name] for name in order]


# --------------------------------------------------------------------------
# Hooks (installed once per process)
# --------------------------------------------------------------------------

_STATE: dict[str, Any] = {"runs": [], "subject_shadow": {}, "installed": False}


def _value_str(value: Any) -> str:
    from packages.derivation.runner import _value_str as engine_value_str

    return str(engine_value_str(value))


class _Hooked(list):  # type: ignore[type-arg]
    def __init__(self, run: Any, kind: str) -> None:
        super().__init__()
        self.run = run
        self.kind = kind

    def append(self, row: Any) -> None:
        try:
            if self.kind == "blocked":
                _on_blocked(self.run, row)
            else:
                _on_disposition(self.run, row)
        except Exception as exc:  # the census must never break the run
            self.run._shadow["hook_errors"].append(f"{type(exc).__name__}: {str(exc)[:160]}")
        super().append(row)


def _rule_from(frame: Any) -> dict[str, Any] | None:
    rule = frame.f_locals.get("rule")
    return rule if isinstance(rule, dict) else None


def _on_blocked(run: Any, row: dict[str, Any]) -> None:
    caller = sys._getframe(2)  # _on_blocked <- append <- caller
    name = caller.f_code.co_name
    path = name
    rule: dict[str, Any] | None = None
    if name == "_record_blocked":
        outer = caller.f_back
        path = f"_record_blocked<-{outer.f_code.co_name if outer else '?'}"
        if outer is not None and outer.f_code.co_name in ("attempt", "finalize_unreached"):
            rule = _rule_from(caller)
    elif name == "finalize_unreached":
        rule = _rule_from(caller)
        path = "finalize_unreached(requires)"
    entry: dict[str, Any] = {
        "rule_id": str(row.get("artifact_id")),
        "code": str(row.get("code")),
        "recorded": [str(item) for item in row.get("missing") or []],
        "path": path,
        "subject": row.get("subject_fact_id"),
    }
    if rule is not None and "when" in rule and "value" in rule:
        requires_missing = [req for req in rule.get("requires", []) if req not in run.symbols]
        shadow = shadow_rule(rule, run.env(), requires_missing)
        entry["shadow"] = ordered_names(shadow["causes"])
        entry["guard"] = shadow["guard"]
        entry["requires_missing"] = bool(requires_missing)
        entry["value_known"] = not blocked(shadow["value"])
        merged = entry["recorded"] + [n for n, _, _ in entry["shadow"] if n not in entry["recorded"]]
        remapped, _ = run._apply_covered_flag_block(entry["code"], merged)
        entry["code_after"] = str(remapped)
    elif isinstance(row.get("subject_fact_id"), str):
        key = (entry["rule_id"], row["subject_fact_id"])
        found = _STATE["subject_shadow"].pop(key, None)
        if found is not None:
            entry["shadow"] = found["names"]
            entry["guard"] = found["guard"]
            entry["requires_missing"] = False
            entry["value_known"] = found["value_known"]
            entry["code_after"] = entry["code"]
            entry["path"] = "subject(" + found["stage"] + ")"
        else:
            entry["path"] = "subject(requires)"
    run._shadow["blocked"].append(entry)


def _on_disposition(run: Any, row: dict[str, Any]) -> None:
    disposition = row.get("disposition")
    if disposition not in ("published", "inapplicable"):
        return
    caller = sys._getframe(2)
    if caller.f_code.co_name not in ("attempt", "finalize_unreached"):
        return
    rule = _rule_from(caller)
    if rule is None or "when" not in rule or "value" not in rule:
        return
    checks = run._shadow["checks"]
    if disposition == "published":
        shadow = shadow_rule(rule, run.env(), [])
        finding_value = run.publications[-1].finding.get("value")
        ok = (
            shadow["guard"] == "true"
            and not shadow["causes"]
            and not blocked(shadow["value"])
            and _value_str(shadow["value"]) == finding_value
        )
        checks["published_ok" if ok else "published_mismatch"] += 1
        if not ok:
            run._shadow["mismatch"].append(str(rule.get("id")))
    elif row.get("guard_result") is False:
        causes: list[dict[str, Any]] = []
        guard = scan(rule.get("when"), run.env(), UNCOND, causes)
        ok = not blocked(guard) and not guard
        checks["guard_false_ok" if ok else "guard_false_mismatch"] += 1
        if not ok:
            run._shadow["mismatch"].append(str(rule.get("id")))


def install_hooks() -> None:
    if _STATE["installed"]:
        return
    from packages.derivation import runner, subject_dispatch
    from packages.derivation.evaluator import EvalBlocked

    original_init = runner._Run.__init__

    def init(self: Any, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        self._shadow = {
            "blocked": [], "checks": Counter(), "mismatch": [], "hook_errors": [],
        }
        hooked_blocked = _Hooked(self, "blocked")
        hooked_blocked.extend(self.blocked)
        self.blocked = hooked_blocked
        hooked_dispositions = _Hooked(self, "dispositions")
        hooked_dispositions.extend(self.dispositions)
        self.dispositions = hooked_dispositions
        _STATE["runs"].append(self)

    runner._Run.__init__ = init  # type: ignore[method-assign]

    original_evaluate = getattr(subject_dispatch, "evaluate")

    def subject_evaluate(expr: Any, env: Any, access: Any) -> Any:
        frame = sys._getframe(1)
        rule = frame.f_locals.get("rule")
        subject = frame.f_locals.get("subject_fact_id")
        stage = None
        if isinstance(rule, dict) and isinstance(subject, str):
            if expr is rule.get("when"):
                stage = "when"
            elif expr is rule.get("value"):
                stage = "value"
        try:
            result = original_evaluate(expr, env, access)
        except EvalBlocked:
            if stage is not None and isinstance(rule, dict):
                causes: list[dict[str, Any]] = []
                if stage == "when":
                    shadow = shadow_rule(rule, env, [])
                else:
                    value = scan(rule["value"], env, UNCOND, causes)
                    shadow = {"causes": causes, "guard": "true", "value": value}
                _STATE["subject_shadow"][(str(rule["id"]), subject)] = {
                    "names": ordered_names(shadow["causes"]),
                    "guard": shadow["guard"],
                    "value_known": not blocked(shadow["value"]),
                    "stage": stage,
                }
            raise
        if stage == "value" and isinstance(rule, dict):
            causes = []
            value = scan(rule["value"], env, UNCOND, causes)
            ok = not blocked(value) and not causes and _value_str(value) == _value_str(result)
            _STATE.setdefault("subject_checks", Counter())["subject_value_ok" if ok else "subject_value_mismatch"] += 1
        return result

    setattr(subject_dispatch, "evaluate", subject_evaluate)
    _STATE["installed"] = True


# --------------------------------------------------------------------------
# Catalog: which causes a filer can be asked about
# --------------------------------------------------------------------------

_CATALOG: dict[str, Any] = {}


def catalog() -> dict[str, Any]:
    if _CATALOG:
        return _CATALOG
    package = json.loads((CONTENT / f"package.core-calculations.{CORE_VERSION}.json").read_text(encoding="utf-8"))
    wanted = {(str(row["id"]), str(row["version"])) for row in package["members"]}
    members: list[dict[str, Any]] = []
    for path in sorted(CONTENT.glob("*.json")):
        if path.name.startswith(("package.", "published-")):
            continue
        body = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(body, dict) and (str(body.get("id")), str(body.get("version"))) in wanted:
            members.append(body)
    fact_sentence: dict[str, str] = {}
    family_sentence: dict[str, str] = {}
    publishes: dict[str, str] = {}
    fields: dict[str, list[str]] = defaultdict(list)
    fact_types: set[str] = set()
    for member in members:
        schema = str(member.get("schema") or "")
        if schema.startswith("input-question.") and isinstance(member.get("question"), str):
            fact_sentence[str(member["fact_type"]["id"])] = str(member["question"])
        if schema.startswith("source-closure-mapping.") and isinstance(member.get("closure_question"), str):
            question = str(member["closure_question"])
            if isinstance(member.get("family"), dict):
                family_sentence[str(member["family"]["id"])] = question
            for row in member.get("families") or []:
                if isinstance(row, dict) and isinstance(row.get("family"), dict):
                    family_sentence[str(row["family"]["id"])] = question
        if isinstance(member.get("publishes"), str):
            publishes[str(member["id"])] = str(member["publishes"])
        if schema.startswith("form-field.") and isinstance(member.get("binds_symbol"), str):
            fields[str(member["binds_symbol"])].append(str(member["id"]))
        for fact_type in member.get("fact_types") or []:
            if isinstance(fact_type, dict) and isinstance(fact_type.get("id"), str):
                fact_types.add(str(fact_type["id"]))
    symbol_fact = {
        str(binding["symbol"]): str(binding["fact_type"]["id"])
        for binding in package.get("input_bindings") or []
    }
    _CATALOG.update({
        "fact_sentence": fact_sentence,
        "family_sentence": family_sentence,
        "symbol_fact": symbol_fact,
        "publishes": publishes,
        "published_symbols": set(publishes.values()),
        "fields": {key: sorted(value) for key, value in fields.items()},
        "fact_types": fact_types,
        "rule_ids": set(publishes),
    })
    return _CATALOG


ID_RE = re.compile(r"^(tax\.us\.2025\.[A-Za-z0-9._\-]+|[a-z][a-z0-9_]*|[A-Z][A-Z0-9_]*)$")


def token(name: str) -> str:
    """A committed-safe form of a missing entry: ids kept, anything else masked."""
    base, _, subject = name.partition("|")
    if subject:
        return f"{token(base)}|<subject>"
    if name.startswith("finding:"):
        return "<finding-id>"
    if ID_RE.match(name):
        return name
    return "<value-bearing-token>"


def classify(name: str, run: Any) -> dict[str, Any]:
    """What kind of cause this is, and the question a filer would be shown."""
    cat = catalog()
    base = name.split("|", 1)[0]
    if base in cat["family_sentence"]:
        return {"kind": "family", "question": cat["family_sentence"][base]}
    fact_type = cat["symbol_fact"].get(base) or (run.symbol_fact_types.get(base) if run else None) or base
    if fact_type in cat["fact_sentence"]:
        return {"kind": "input", "question": cat["fact_sentence"][fact_type], "fact_type": fact_type}
    if base in cat["published_symbols"]:
        return {"kind": "derived", "question": None}
    if fact_type in cat["fact_types"] or base in cat["symbol_fact"]:
        return {"kind": "input-no-question", "question": None, "fact_type": fact_type}
    if run is not None and base in run.ctx.parameters:
        return {"kind": "parameter", "question": None}
    return {"kind": "token", "question": None}


# --------------------------------------------------------------------------
# One list
# --------------------------------------------------------------------------


def _page_sentences(model: Any) -> set[str]:
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            reasons = node.get("reasons")
            if isinstance(reasons, list):
                for reason in reasons:
                    if isinstance(reason, dict) and isinstance(reason.get("sentence"), str):
                        found.add(reason["sentence"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(model)
    return found


def _roots(start: list[str], by_symbol: dict[str, list[dict[str, Any]]], use_shadow: str | None) -> set[str]:
    """Walk missing names through blocked rows to the names no row explains."""
    roots: set[str] = set()
    seen_rows: set[int] = set()
    stack = list(start)
    seen_names: set[str] = set()
    while stack:
        name = stack.pop()
        if name in seen_names:
            continue
        seen_names.add(name)
        rows = by_symbol.get(name) or []
        if not rows:
            roots.add(name)
            continue
        for row in rows:
            if id(row) in seen_rows:
                continue
            seen_rows.add(id(row))
            stack.extend(_row_names(row, use_shadow))
    return roots


def _row_names(row: dict[str, Any], use_shadow: str | None) -> list[str]:
    names = list(row["recorded"])
    if use_shadow and "shadow" in row:
        for name, tier, _ in row["shadow"]:
            if use_shadow == COND or tier == UNCOND:
                if name not in names:
                    names.append(name)
    return names


def analyse_run(run: Any, model: dict[str, Any] | None) -> dict[str, Any]:
    cat = catalog()
    shadow = run._shadow
    rows = shadow["blocked"]
    page = _page_sentences(model) if model else set()

    # Rows: recorded vs shadow.
    row_cases: list[dict[str, Any]] = []
    paths: Counter[str] = Counter()
    checks: Counter[str] = Counter(shadow["checks"])
    for row in rows:
        paths[row["path"]] += 1
        if "shadow" not in row:
            continue
        shadow_names = [name for name, _, _ in row["shadow"]]
        contained = all(name in shadow_names for name in row["recorded"])
        checks["blocked_contains_recorded" if contained else "blocked_recorded_not_in_shadow"] += 1
        if row["value_known"] and not row["requires_missing"]:
            checks["blocked_but_shadow_computed_value"] += 1
        elif row["value_known"]:
            checks["blocked_by_requires_only"] += 1
        if row["guard"] == "false" and not row["requires_missing"]:
            checks["blocked_but_shadow_guard_false"] += 1
        checks["code_unchanged" if row["code_after"] == row["code"] else "code_changed"] += 1
        hidden = [(name, tier, category) for name, tier, category in row["shadow"] if name not in row["recorded"]]
        if not hidden:
            continue
        row_cases.append({
            "rule_id": row["rule_id"],
            "path": row["path"],
            "code": row["code"],
            "recorded": [token(name) for name in row["recorded"]],
            "hidden": [
                {"name": token(name), "tier": tier, "category": category, **{
                    key: value for key, value in classify(name, run).items() if key != "question"
                }}
                for name, tier, category in hidden
            ],
        })

    # Lines: walk each blocked line's missing to its roots.
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        symbol = cat["publishes"].get(row["rule_id"])
        if symbol:
            by_symbol[symbol].append(row)
            if isinstance(row.get("subject"), str):
                by_symbol[f"{symbol}|{row['subject']}"].append(row)
    line_cases: list[dict[str, Any]] = []
    blocked_lines = 0
    hidden_q_uncond: set[str] = set()
    hidden_q_cond: set[str] = set()
    for section in (model or {}).get("sections") or []:
        resolved = section.get("resolved") or {}
        if resolved.get("disposition") != "blocked":
            continue
        field = section.get("field") or {}
        symbol = field.get("binds_symbol")
        if not isinstance(symbol, str):
            continue
        blocked_lines += 1
        start = [symbol]
        recorded = _roots(start, by_symbol, None)
        uncond = _roots(start, by_symbol, UNCOND)
        every = _roots(start, by_symbol, COND)
        if every == recorded:
            continue
        shows_reasons = bool(resolved.get("reasons"))
        line_hidden: list[dict[str, Any]] = []
        for name in sorted(every - recorded):
            info = classify(name, run)
            question = info.get("question")
            line_hidden.append({
                "name": token(name),
                "tier": UNCOND if name in uncond else COND,
                "kind": info["kind"],
                "fact_type": info.get("fact_type"),
                "has_question": question is not None,
                "question_on_page": bool(question and question in page),
            })
        for name in every - recorded:
            question = classify(name, run).get("question")
            if question and question not in page:
                (hidden_q_uncond if name in uncond else hidden_q_cond).add(question)
        uncond_hidden = [item for item in line_hidden if item["tier"] == UNCOND]
        line_cases.append({
            "line": str(field.get("id")),
            "shows_reasons": shows_reasons,
            "recorded_roots": sorted(token(name) for name in recorded),
            "hidden": line_hidden,
            "new_filer_question": sorted({
                item["name"] for item in uncond_hidden
                if item["has_question"] and not item["question_on_page"]
            }),
            "would_go_silent": shows_reasons and any(not item["has_question"] for item in uncond_hidden),
        })
    return {
        "blocked_rows": len(rows),
        "shadowed_rows": sum(1 for row in rows if "shadow" in row),
        "paths": dict(paths),
        "checks": dict(checks),
        "mismatch_rules": sorted(set(shadow["mismatch"])),
        "hook_errors": shadow["hook_errors"][:5],
        "blocked_lines": blocked_lines,
        "row_cases": row_cases,
        "line_cases": line_cases,
        "_page_questions": sorted(page),
        "_hidden_q_uncond": sorted(hidden_q_uncond),
        "_hidden_q_cond": sorted(hidden_q_cond - hidden_q_uncond),
    }


def _patch_execute() -> dict[str, Any]:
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


def census_list(key: str, acts: rr.Acts, core: Any) -> dict[str, Any]:
    install_hooks()
    _STATE["runs"].clear()
    _STATE["subject_shadow"].clear()
    _STATE["subject_checks"] = Counter()
    captured = _patch_execute()
    run_id = "demo.bcn.p0." + hashlib.sha256(key.encode()).hexdigest()[:16]
    try:
        saved = rr.saved_output(core, acts, run_id)
    finally:
        captured["restore"]()
    if saved.get("outcome") != "success":
        return {"outcome": str(saved.get("outcome") or "error"), "error": str(saved.get("error") or "")}
    result = captured.get("result")
    run = next((item for item in _STATE["runs"] if result is not None and item.dispositions is result.dispositions), None)
    if run is None:
        return {"outcome": "error", "error": "run-not-captured"}
    out = analyse_run(run, saved.get("model"))
    for name, count in _STATE["subject_checks"].items():
        out["checks"][name] = out["checks"].get(name, 0) + count
    out["outcome"] = "success"
    out["report_sha256"] = rr.json_sha256(saved.get("report"))
    return out


class CensusOne:
    """Picklable per-list callable for tools.recorded_replay.replay."""

    def __call__(self, key: str, acts: rr.Acts, cores: Any) -> dict[str, Any]:
        core = cores[0] if isinstance(cores, (list, tuple)) else cores
        return census_list(key, acts, core)


# --------------------------------------------------------------------------
# Synthetic cases (demo.* only)
# --------------------------------------------------------------------------


def _load_py(name: str, path: Path) -> Any:
    module = sys.modules.get(name)
    if module is not None:
        return module
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _finding_types(act: dict[str, Any]) -> set[str]:
    payload = act.get("payload") or {}
    found: set[str] = set()
    for finding in (payload.get("finding"), (payload.get("member") or {}).get("finding")):
        if isinstance(finding, dict):
            found.add(str(finding.get("fact_id", "")).split("|", 1)[0])
    return found


_QUESTIONS: dict[str, Any] = {}


def questions() -> dict[str, Any]:
    """v117 question fact types: scope, amount, closure; and sentence -> fact types."""
    if _QUESTIONS:
        return _QUESTIONS
    package = json.loads((CONTENT / f"package.core-calculations.{CORE_VERSION}.json").read_text(encoding="utf-8"))
    wanted = {(str(row["id"]), str(row["version"])) for row in package["members"]}
    number: dict[str, bool] = {}
    targets: dict[str, set[str]] = defaultdict(set)
    closure: set[str] = set()
    asked: dict[str, str] = {}
    for path in sorted(CONTENT.glob("*.json")):
        if path.name.startswith(("package.", "published-")):
            continue
        body = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(body, dict) or (str(body.get("id")), str(body.get("version"))) not in wanted:
            continue
        for fact_type in body.get("fact_types") or []:
            if isinstance(fact_type, dict) and isinstance(fact_type.get("id"), str):
                number[str(fact_type["id"])] = (fact_type.get("value_schema") or {}).get("type") == "number"
        schema = str(body.get("schema") or "")
        if schema.startswith("source-closure-mapping.") and isinstance(body.get("closure_question"), str):
            closure.add(str(body["closure_fact_type"]["id"]))
            targets[str(body["closure_question"])].add(str(body["closure_fact_type"]["id"]))
        if schema.startswith("input-question.") and isinstance(body.get("question"), str):
            asked[str(body["fact_type"]["id"])] = str(body["question"])
            targets[str(body["question"])].add(str(body["fact_type"]["id"]))
    _QUESTIONS.update({
        "scope": {fact for fact in asked if not number.get(fact)},
        "number": {fact for fact in asked if number.get(fact)},
        "closure": closure,
        "targets": dict(targets),
    })
    return _QUESTIONS


MODES = ("scope", "amounts", "closures", "empty")


def withhold(persona: rr.Acts, mode: str) -> list[int]:
    """Indexes of persona acts kept at the start (the all-questions-at-once starts)."""
    q = questions()
    dropped = {
        "scope": q["scope"],
        "amounts": q["number"] | q["closure"],
        "closures": q["closure"],
        "empty": q["scope"] | q["number"] | q["closure"],
    }[mode]
    return [index for index, act in enumerate(persona) if not (_finding_types(act) & dropped)]


def materialize(persona: rr.Acts, kept: list[int]) -> rr.Acts:
    from tests.helpers import current_core_returns as ccr

    return list(ccr._renumbered([copy.deepcopy(persona[index]) for index in sorted(kept)]))


def personas(core: Any) -> dict[str, rr.Acts]:
    """Synthetic demo.* returns made complete for v117 the way the sale harness does."""
    from tests import test_w2g_gambling as w2g
    from tests.helpers import current_core_returns as ccr

    h = _load_py(
        "bcn_p0_audit_harness",
        REPO / "docs/phases/engine-breadth/milestones/sale-family-audit-evidence/audit_harness.py",
    )
    probe = _load_py(
        "bcn_p0_inventory_probe",
        REPO / "docs/phases/engine-breadth/milestones/sale-block-explanations-evidence/inventory_probe.py",
    )

    def complete(acts: rr.Acts, *, sale: bool = False) -> rr.Acts:
        acts = copy.deepcopy(acts)
        if not sale:
            for name in h.OPEN_BUNDLES:
                h.adopt(acts, name)
            for kind in ("noncovered", "no1099b", "codeb"):
                for term in h.TERMS:
                    for scalar in (None, *h.SALE_KINDS[kind]["kinds"]):
                        fam = h.family_id(kind, term, scalar)
                        h._add(acts, "horizon-genesis", {
                            "family": {"id": fam, "version": h.SALE_KINDS[kind]["version"]},
                            "scope": {"tax-year": h.YEAR, "subject": "demo.primary"},
                            "horizon_id": f"demo.bcn.{fam.removeprefix(P)}.h0",
                        })
            acts = h.answer(h.renumber(acts), **h.honest(set()))
        return list(probe.add_standard_answers(acts, core, h, ccr, has_1099b=sale, tag="bcn"))

    base = ccr.base_return()
    sale = h.opened()
    sale = h.sale(sale, "w", "st", proceeds=2000, basis=3000, wash=500, tag="demo.bcn.wloss",
                  rows={"proceeds": None, "basis": None, "adjustment": None})
    sale = h.answer(sale, **h.honest({"w"}, loss=True, new_questions=False))
    out = {
        "base": complete(base),
        "mortgage": complete(ccr.add_mortgage_itemizer(copy.deepcopy(base), 8400.0)),
        "dependent": complete(ccr.part_ii_b_return(box4=300.0, box6=200.0)),
        "foreign-tax": complete(ccr.add_foreign_tax_1099div(copy.deepcopy(base), [30.0])),
        "tax-exempt-interest": complete(ccr.add_tax_exempt_interest_1099int(copy.deepcopy(base), [120.0])),
        "student-loan": complete(ccr.add_student_loan_interest_1098e(copy.deepcopy(base), [600.0])),
        "gambling": complete(ccr.add_gambling_losses(w2g._w2g_return([(6000.0, 1440.0)]), [2000.0])),
        "sale-w-st": complete(sale, sale=True),
    }
    _release_evidence_owner()
    return out


MAX_ROUNDS = 8


class RoundsOne:
    """One synthetic start: census round 1, then answer shown questions round by round.

    Answering a shown sentence restores the persona acts of the fact types that
    sentence asks for. The loop stops when no new sentence appears, when a shown
    sentence restores nothing, or after MAX_ROUNDS.
    """

    def __call__(self, key: str, payload: Any, cores: Any) -> dict[str, Any]:
        core = cores[0] if isinstance(cores, (list, tuple)) else cores
        persona = payload["persona"]
        kept = set(payload["kept"])
        targets = questions()["targets"]
        first_seen: dict[str, int] = {}
        rounds: list[dict[str, Any]] = []
        census: dict[str, Any] | None = None
        predicted_u: set[str] = set()
        predicted_c: set[str] = set()
        for number in range(1, MAX_ROUNDS + 1):
            out = census_list(f"{key}/r{number}", materialize(persona, sorted(kept)), core)
            if out.get("outcome") != "success":
                rounds.append({"round": number, "outcome": out.get("outcome"), "error": out.get("error")})
                if census is None:
                    census = out
                break
            if census is None:
                census = out
            shown = set(out["_page_questions"])
            new = shown - set(first_seen)
            for sentence in new:
                first_seen[sentence] = number
            predicted_u |= set(out["_hidden_q_uncond"])
            predicted_c |= set(out["_hidden_q_cond"])
            restored = 0
            for index, act in enumerate(persona):
                if index in kept:
                    continue
                if any(_finding_types(act) & targets.get(sentence, set()) for sentence in shown):
                    kept.add(index)
                    restored += 1
            rounds.append({
                "round": number, "outcome": "success", "shown": len(shown), "new": len(new),
                "restored": restored, "blocked_lines": out["blocked_lines"],
            })
            if not new or not restored:
                break
        assert census is not None
        round1_u = set((census or {}).get("_hidden_q_uncond") or [])
        round1_c = set((census or {}).get("_hidden_q_cond") or [])
        late = {sentence for sentence, number in first_seen.items() if number >= 2}
        census = dict(census)
        census["rounds"] = {
            "rounds": rounds,
            "question_rounds": sum(1 for r in rounds if r.get("new")),
            "late_questions": len(late),
            "late_named_unconditional_round1": len(late & round1_u),
            "late_named_conditional_round1": len(late & round1_c),
            "late_not_named_round1": len(late - round1_u - round1_c),
            "round1_unconditional_named": len(round1_u),
            "round1_unconditional_named_never_shown": len(round1_u - set(first_seen)),
            "_late": sorted(late),
            "_late_not_named": sorted(late - round1_u - round1_c),
            "_round1_u": sorted(round1_u),
        }
        return census


def synthetic_starts(core: Any) -> list[tuple[str, Any]]:
    starts: list[tuple[str, Any]] = []
    for name, persona in personas(core).items():
        starts.append((f"synthetic/{name}/complete", {"persona": persona, "kept": list(range(len(persona)))}))
        for mode in MODES:
            starts.append((f"synthetic/{name}/{mode}-withheld", {"persona": persona, "kept": withhold(persona, mode)}))
    return starts


def _release_evidence_owner() -> None:
    """As recorded_lists does: hand sys.modules back before the pool spawns."""
    try:
        from tests import evidence_loader

        owner = evidence_loader.current_owner()
        if owner:
            evidence_loader.release(owner)
    except (ImportError, AttributeError):
        pass


# --------------------------------------------------------------------------
# Aggregation
# --------------------------------------------------------------------------


# Projection readers that match a blocked row's ``missing`` exactly
# (presentation_projection: the line 25b statement withholding reason and the
# Schedule D sale pairing reason). A grown list stops matching them.
EXACT_MATCH_READERS = frozenset({
    P + "rule.form1040-line25b",
    P + "rule.schedule-d-line3",
    P + "rule.schedule-d-line10",
})


def aggregate(results: dict[str, Any]) -> dict[str, Any]:
    outcomes: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    checks: Counter[str] = Counter()
    paths: Counter[str] = Counter()
    mismatch: Counter[str] = Counter()
    hook_errors: Counter[str] = Counter()
    blocked_rows = shadowed_rows = blocked_lines = 0
    lists_rows_grow = lists_lines_grow = lists_new_question = 0
    row_case: dict[str, dict[str, Any]] = {}
    conditional_rules: dict[str, Counter[str]] = defaultdict(Counter)
    line_case: dict[str, dict[str, Any]] = {}
    totals: Counter[str] = Counter()
    for _key, out in sorted(results.items()):
        outcomes[out.get("outcome", "unknown")] += 1
        if out.get("outcome") != "success":
            errors[str(out.get("error") or "")] += 1
            continue
        blocked_rows += out["blocked_rows"]
        shadowed_rows += out["shadowed_rows"]
        blocked_lines += out["blocked_lines"]
        checks.update(out["checks"])
        paths.update(out["paths"])
        mismatch.update(out["mismatch_rules"])
        hook_errors.update(out["hook_errors"])
        if out["row_cases"]:
            lists_rows_grow += 1
        if out["line_cases"]:
            lists_lines_grow += 1
        if any(case["new_filer_question"] for case in out["line_cases"]):
            lists_new_question += 1
        seen_cases: set[str] = set()
        for case in out["row_cases"]:
            totals["rows_grow"] += 1
            hidden_u = [item for item in case["hidden"] if item["tier"] == UNCOND]
            if not hidden_u:
                totals[f"rows_grow_conditional_only_path:{case['path']}"] += 1
                bucket_c = conditional_rules[case["rule_id"]]
                bucket_c["rows"] += 1
                for item in case["hidden"]:
                    bucket_c[f"hidden:{item['kind']}"] += 1
                continue
            totals["rows_grow_unconditional"] += 1
            totals[f"rows_grow_unconditional_path:{case['path']}"] += 1
            if case["rule_id"] in EXACT_MATCH_READERS:
                totals["rows_grow_unconditional_exact_match_reader_rule"] += 1
                if len(case["recorded"]) == 1:
                    totals["rows_grow_unconditional_exact_match_reader_single_name"] += 1
            ident = json.dumps([case["rule_id"], case["code"], hidden_u], sort_keys=True)
            bucket = row_case.setdefault(ident, {
                "rule_id": case["rule_id"], "code": case["code"], "path": case["path"],
                "hidden_unconditional": hidden_u, "recorded_shortest": case["recorded"],
                "rows": 0, "lists": 0,
            })
            bucket["rows"] += 1
            if len(case["recorded"]) < len(bucket["recorded_shortest"]):
                bucket["recorded_shortest"] = case["recorded"]
            if ident not in seen_cases:
                seen_cases.add(ident)
                bucket["lists"] += 1
        for case in out["line_cases"]:
            line = line_case.setdefault(case["line"], {
                "grows": 0, "grows_unconditional": 0, "new_filer_question": Counter(),
                "would_go_silent": 0, "would_go_silent_if_conditional_kept": 0,
            })
            line["grows"] += 1
            totals["lines_grow"] += 1
            if any(item["tier"] == UNCOND for item in case["hidden"]):
                line["grows_unconditional"] += 1
                totals["lines_grow_unconditional"] += 1
            if case["new_filer_question"]:
                totals["lines_new_filer_question"] += 1
                line["new_filer_question"].update(case["new_filer_question"])
            if case["would_go_silent"]:
                totals["lines_would_go_silent"] += 1
                line["would_go_silent"] += 1
            if case["shows_reasons"] and any(not item["has_question"] for item in case["hidden"]):
                totals["lines_would_go_silent_if_conditional_kept"] += 1
                line["would_go_silent_if_conditional_kept"] += 1
    return {
        "lists": len(results),
        "outcomes": dict(outcomes),
        "errors": dict(errors),
        "blocked_rows": blocked_rows,
        "shadowed_rows": shadowed_rows,
        "blocked_lines": blocked_lines,
        "paths": dict(sorted(paths.items())),
        "checks": dict(sorted(checks.items())),
        "mismatch_rules": dict(mismatch),
        "hook_errors": dict(hook_errors),
        "totals": dict(totals),
        "lists_rows_grow": lists_rows_grow,
        "lists_lines_grow": lists_lines_grow,
        "lists_new_filer_question": lists_new_question,
        "unconditional_row_cases": sorted(row_case.values(), key=lambda c: (-c["rows"], c["rule_id"])),
        "conditional_only_rows_by_rule": {rule: dict(sorted(c.items())) for rule, c in sorted(conditional_rules.items())},
        "lines": {
            line: {**value, "new_filer_question": dict(sorted(value["new_filer_question"].items()))}
            for line, value in sorted(line_case.items())
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=int, default=0, help="Replay only the first N recorded lists")
    parser.add_argument("--skip-recorded", action="store_true")
    parser.add_argument("--skip-synthetic", action="store_true")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = parser.parse_args()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    core = rr.resolve_core(CORE_VERSION)
    worker = CensusOne()
    summary: dict[str, Any] = {"core": CORE_VERSION}

    if not args.skip_recorded:
        lists = rr.recorded_lists()
        if args.sample:
            lists = lists[: args.sample]
        print(f"recorded: {len(lists)} lists, workers={args.workers}", flush=True)
        results = rr.replay(lists, (core,), worker, workers=args.workers, part=SCRATCH / "recorded-part.json")
        summary["recorded"] = aggregate(results)

    if not args.skip_synthetic:
        starts = synthetic_starts(core)
        print(f"synthetic: {len(starts)} starts", flush=True)
        results = rr.replay(starts, (core,), RoundsOne(), workers=args.workers, part=SCRATCH / "synthetic-part.json")
        summary["synthetic"] = aggregate(results)
        cases: dict[str, Any] = {}
        round_totals: Counter[str] = Counter()
        for key, out in sorted(results.items()):
            rounds = {k: v for k, v in (out.get("rounds") or {}).items() if not k.startswith("_")}
            cases[key] = {
                "outcome": out.get("outcome"),
                "error": out.get("error"),
                "blocked_rows": out.get("blocked_rows"),
                "blocked_lines": out.get("blocked_lines"),
                "rows_grow": len(out.get("row_cases") or []),
                "rows_grow_unconditional": sum(
                    1 for c in out.get("row_cases") or [] if any(i["tier"] == UNCOND for i in c["hidden"])
                ),
                "lines_grow": len(out.get("line_cases") or []),
                "lines_grow_unconditional": sum(
                    1 for c in out.get("line_cases") or [] if any(i["tier"] == UNCOND for i in c["hidden"])
                ),
                "lines_new_filer_question": sum(1 for c in out.get("line_cases") or [] if c["new_filer_question"]),
                "lines_would_go_silent": sum(1 for c in out.get("line_cases") or [] if c["would_go_silent"]),
                "rounds": rounds,
            }
            for name, value in rounds.items():
                if isinstance(value, int):
                    round_totals[name] += value
        summary["synthetic_cases"] = cases
        summary["synthetic_round_totals"] = dict(sorted(round_totals.items()))

    text = json.dumps(summary, indent=1, sort_keys=True) + "\n"
    for needle in ("/Users/", "/private/", "/tmp/", "/var/"):
        if needle in text:
            raise ValueError(f"summary contains a local path ({needle})")
    (HERE / "census-summary.json").write_text(text, encoding="utf-8")
    print("wrote census-summary.json", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
