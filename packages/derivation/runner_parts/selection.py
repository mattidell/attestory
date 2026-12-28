"""Declared line 2b and subject-reading selection paths."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Sequence

from packages.derivation.evaluator import (
    BLOCK_ABSENT,
    BLOCK_INVALID,
    AccessLog,
    Environment,
    EvalBlocked,
    SubjectResults,
    collect_decided_causes,
    evaluate,
)
from packages.derivation.derived_enumeration import (
    derived_activity_present,
    enumerate_published_findings,
)
from packages.derivation.source_authority import mapping_family_rows
from packages.derivation.runner_parts.records import Publication
from packages.derivation.runner_parts.pins import closure_resolution
from packages.derivation.runner_parts.helpers import (
    _value_str,
    SELECTION_PATH_PIN_CONTRACT_INVALID,
    _selection_contract_failure,
    _selection_pins_truthful,
    _declared_reads,
    _inert_selection_path,
    _activity_members,
    _content_id,
    derived_finding_id,
    _sorted_pins,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def _attempt_declared_line2b_selection(state: _Run, rule: dict[str, Any]) -> str:
    """Evaluate exactly the selected v9 path expression."""
    from packages.tax.nominee_consequences import (
        DECLARATIVE_TOP_LEVEL_INVALID,
        SELECTION_PATH_ID_DUPLICATE,
        declared_line2b_selection_plan,
        declared_path_pin_contract_is_truthful,
        declarative_top_level_is_neutral,
        declared_selection_activity_pins,
        selection_path_ids_are_unique,
    )

    def contract_block(missing: str) -> str:
        state.record_named_block(
            rule_id=rule["id"],
            code=BLOCK_INVALID,
            missing=[missing],
            pins=_sorted_pins([
                {
                    "role": rule.get("role", "computation"),
                    "id": rule["id"],
                    "version": rule["version"],
                },
                state.ctx.adoption_pin,
                *state.ctx.governance_pins,
            ]),
            symbol=rule.get("publishes"),
        )
        state.resolved.add(rule["id"])
        return "blocked"

    if not declarative_top_level_is_neutral(rule):
        return contract_block(DECLARATIVE_TOP_LEVEL_INVALID)
    if not selection_path_ids_are_unique(rule):
        return contract_block(SELECTION_PATH_ID_DUPLICATE)

    selection = rule.get("selection", {})
    plan, declaration = declared_line2b_selection_plan(state, rule)
    if plan == "conflict":
        refusal = selection.get("refusal", {}) if isinstance(selection, dict) else {}
        code = refusal.get("code", "DEPENDENCY_INVALID")
        missing = list(refusal.get("missing", [
            "legacy-and-derived-nominee-both-present"
        ]))
        pins = [
            {
                "role": rule.get("role", "computation"),
                "id": rule["id"],
                "version": rule["version"],
            },
            state.ctx.adoption_pin,
            *state.ctx.governance_pins,
            *declared_selection_activity_pins(state, rule),
        ]
        state.record_named_block(
            rule_id=rule["id"],
            code=code,
            missing=missing,
            pins=_sorted_pins(pins),
            symbol=rule.get("publishes"),
        )
        state.resolved.add(rule["id"])
        return "blocked"

    if not isinstance(declaration, dict) or not declared_path_pin_contract_is_truthful(declaration):
        return contract_block("selection-path-pin-contract-invalid")

    required = list(rule.get("requires", [])) + list(
        declaration.get("requires", [])
    )
    missing = [req for req in required if req not in state.symbols]
    if missing:
        pins = [
            {
                "role": rule.get("role", "computation"),
                "id": rule["id"],
                "version": rule["version"],
            },
            state.ctx.adoption_pin,
            *state.ctx.governance_pins,
        ]
        state.record_named_block(
            rule_id=rule["id"],
            code="DEPENDENCY_ABSENT",
            missing=missing,
            pins=_sorted_pins(pins),
            symbol=rule.get("publishes"),
        )
        state.resolved.add(rule["id"])
        return "blocked"

    symbol = rule["publishes"]
    if symbol in state.symbols:
        winner = state.symbol_publisher.get(symbol)
        row: dict[str, Any] = {
            "artifact_id": rule["id"],
            "disposition": "inapplicable",
            "pins": [],
        }
        if winner:
            row["superseded_by"] = {
                "role": "package",
                "id": winner["id"],
                "version": winner["version"],
            }
        state.dispositions.append(row)
        state.resolved.add(rule["id"])
        return "inapplicable"

    access = AccessLog()
    try:
        guard = evaluate(state.parsed.expr(declaration["when"]), state.env(), access)
    except EvalBlocked as exc:
        state._record_blocked(rule, access, exc.category, exc.missing)
        return "blocked"
    if not guard:
        state.dispositions.append({
            "artifact_id": rule["id"],
            "disposition": "inapplicable",
            "guard_result": False,
            "pins": state.ledger_pins_for(rule, access),
        })
        state.resolved.add(rule["id"])
        return "inapplicable"

    try:
        value = evaluate(state.parsed.expr(declaration["value"]), state.env(), access)
    except EvalBlocked as exc:
        state._record_blocked(rule, access, exc.category, exc.missing)
        return "blocked"

    pins = state.pins_for(rule, access)
    body = {"symbol": symbol, "value": _value_str(value), "pins": pins}
    finding = {
        "schema": "derived-finding.v1",
        "symbol": symbol,
        "value": body["value"],
        "version": "v1",
        "pins": pins,
    }
    if (resolution := closure_resolution(state, pins)) is not None:
        finding["resolution"] = resolution
    finding["id"] = derived_finding_id(finding)
    act = {"run_id": state.ctx.run_id, "finding": finding}
    state.schemas.validate_declared(finding)
    state.publications.append(Publication(act=act, finding=finding))
    state.symbol_publisher[symbol] = rule
    state.dispositions.append({
        "artifact_id": rule["id"],
        "disposition": "published",
        "pins": state.ledger_pins_for(rule, access),
        "finding_id": finding["id"],
        "act_id": _content_id("act:publication:", act),
        "symbol": symbol,
    })
    state.symbols[symbol] = value
    if access.result_fact_type is not None:
        state.symbol_result_fact_types[symbol] = access.result_fact_type
    state.symbol_pin[symbol] = (finding["id"], "v1", "input", "assertion")
    state.resolved.add(rule["id"])
    return "published"

# ------------------------------------------------------------------
# ADR 0077 Parts 3 and 4: v13 presence selection with same-run reads.
# ------------------------------------------------------------------


def _derived_activity_publishers(state: _Run, fact_type_id: str) -> tuple[str, ...]:
    return state.producers_by_symbol.get(fact_type_id, ())


def _selection_activity_decided(state: _Run, rule: dict[str, Any]) -> bool:
    """A derived activity is decided only once its publishers resolved."""
    selection = rule.get("selection") or {}
    for path in selection.get("paths") or []:
        kind, members = _activity_members(path.get("activity") if isinstance(path, dict) else None)
        if kind != "derived_activity":
            continue
        for member in members:
            if not all(pid in state.resolved for pid in _derived_activity_publishers(state, member)):
                return False
    return True


def _selection_path_active(state: _Run, path: dict[str, Any]) -> bool:
    kind, members = _activity_members(path.get("activity"))
    if kind == "source_nonempty":
        return any(state.current_source_fids.get(member) for member in members)
    if kind == "derived_activity":
        return any(
            derived_activity_present(
                publications=state.publications,
                dispositions=state.dispositions,
                fact_type_id=member,
            )
            for member in members
        )
    return False


def _selection_active_paths(state: _Run, rule: dict[str, Any]) -> list[dict[str, Any]]:
    selection = rule.get("selection") or {}
    return [
        path for path in selection.get("paths") or []
        if isinstance(path, dict) and _selection_path_active(state, path)
    ]


def _selection_plan(state: _Run, rule: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """``conflict``, ``path`` or ``default``, decided from activity alone."""
    selection = rule.get("selection") or {}
    active = _selection_active_paths(state, rule)
    if len(active) > 1:
        refusal = selection.get("refusal")
        return "conflict", refusal if isinstance(refusal, dict) else {}
    if active:
        return "path", active[0]
    default = selection.get("default")
    return "default", default if isinstance(default, dict) else {}


def _selection_unfinished_families(state: _Run, rule: dict[str, Any]) -> list[str]:
    """Lists a path chooses by, with an entry that was started and not finished.

    Such a list neither has nor lacks the entry, so no path or default is decided.
    """
    if not state.ctx.unfinished_families:
        return []
    chosen_by = {
        member
        for path in (rule.get("selection") or {}).get("paths") or []
        for kind, members in [_activity_members(path.get("activity"))] if kind == "source_nonempty"
        for member in members
    }
    return sorted(
        str(family["id"]) for family in state.ctx.family_declarations
        if family["id"] in state.ctx.unfinished_families and family["member_predicate"]["fact_type"] in chosen_by
    )


def _selection_activity_pins(state: _Run, rule: dict[str, Any]) -> list[dict[str, Any]]:
    """The current source findings that made each active path true."""
    pins: list[dict[str, Any]] = []
    for path in _selection_active_paths(state, rule):
        kind, members = _activity_members(path.get("activity"))
        if kind == "source_nonempty":
            for member in members:
                for finding_id in state.current_source_fids.get(member, []):
                    pins.append({"role": "input", "id": finding_id, "version": state.source_finding_version(finding_id), "origin": "assertion"})
        elif kind == "derived_activity":
            for member in members:
                for finding in enumerate_published_findings(state.publications, member):
                    if isinstance(finding.get("id"), str):
                        pins.append({
                            "role": "input", "id": finding["id"],
                            "version": str(finding.get("version", "v1")), "origin": "assertion",
                        })
    return pins


def _nothing_recorded_pins(state: _Run, rule: dict[str, Any]) -> set[tuple[str, str, str, str]]:
    """What is assumed in place of the records whose absence chose the default."""
    found = (
        state.default_pin(member)
        for path in (rule.get("selection") or {}).get("paths") or []
        for kind, members in [_activity_members(path.get("activity"))]
        if kind == "source_nonempty" and not path["activity"].get("assumes_nothing_when_empty")
        for member in members
    )
    return {pin for pin in found if pin is not None}


def selection_read_publishers(state: _Run, declaration: dict[str, Any]) -> list[dict[str, Any]]:
    """Every rule publishing a symbol the declaration reads."""
    symbols = {read["symbol"] for read in _declared_reads(declaration)}
    if not symbols:
        return []
    if len(symbols) == 1:
        symbol = next(iter(symbols))
        return list(state.producer_rules_by_symbol.get(symbol, ()))
    matched = [
        rule
        for symbol in symbols
        for rule in state.producer_rules_by_symbol.get(symbol, ())
    ]
    matched.sort(key=lambda rule: state._rule_order[rule["id"]])
    return matched

def _selection_requires(rule: dict[str, Any], plan: str, declaration: dict[str, Any]) -> list[str]:
    validation = rule.get("validation_requires", ())
    if plan == "default" and rule.get("validation_on_default") is False:
        validation = ()
    return [*validation, *(declaration.get("requires") or [])]


def _selection_eligible(state: _Run, rule: dict[str, Any]) -> bool:
    """Part 3 "Runtime": wait only for the selected declaration.

    A contract failure or a conflict is eligible at once and waits for
    nothing. A selected path or the default waits until each ordinary
    ``requires`` name is a symbol and each publisher of a symbol it
    declares in ``reads_subject_results`` has resolved. A blocked
    publisher is resolved. The other path's publishers are not a wait.
    """
    if _selection_contract_failure(rule) is not None:
        return True
    if not _selection_activity_decided(state, rule):
        return False
    if _selection_unfinished_families(state, rule):
        return True
    plan, declaration = _selection_plan(state, rule)
    if plan == "conflict":
        return True
    if not all(req in state.symbols for req in _selection_requires(rule, plan, declaration)):
        return False
    return all(
        publisher["id"] in state.resolved
        for publisher in selection_read_publishers(state, declaration)
    )


def _subject_results(state: _Run, read: dict[str, Any]) -> SubjectResults:
    """The entries one declared symbol exposes, one per current subject.

    An entry is the keyed publication ``symbol|subject fact id`` or the
    block that per-subject rule recorded for that subject. A block is a
    result. A subject with neither, or with more than one, is uncovered.
    """
    symbol = read["symbol"]
    subject_type = read["subject"]["id"]
    publisher_ids = set(state.producers_by_symbol.get(symbol, ()))
    subjects = sorted({
        source.fact_id or source.finding_id
        for source in state.live_sources
        if source.name == subject_type
    })
    published: dict[str, list[tuple[str, str, str]]] = {}
    for publication in state.publications:
        keyed = publication.finding.get("symbol")
        if not isinstance(keyed, str) or not keyed.startswith(symbol + "|"):
            continue
        published.setdefault(keyed[len(symbol) + 1:], []).append((
            str(publication.finding["id"]),
            str(publication.finding.get("version", "v1")),
            _value_str(publication.finding.get("value")),
        ))
    blocked_count: dict[str, int] = {}
    for row in state.blocked:
        subject_fact_id = row.get("subject_fact_id")
        if row.get("artifact_id") in publisher_ids and isinstance(subject_fact_id, str):
            blocked_count[subject_fact_id] = blocked_count.get(subject_fact_id, 0) + 1
    uncovered: list[str] = []
    blocked: list[str] = []
    values: list[tuple[str, str, str]] = []
    for subject in subjects:
        found = published.get(subject, [])
        blocks = blocked_count.get(subject, 0)
        if len(found) + blocks != 1:
            uncovered.append(subject)
        elif blocks:
            blocked.append(subject)
        else:
            values.append(found[0])
    return SubjectResults(uncovered=tuple(uncovered), blocked=tuple(blocked), published=tuple(values))


def _selection_block(state: _Run, rule: dict[str, Any], *, code: str, missing: list[str],
                     extra_pins: list[dict[str, Any]] | None = None,
                     explanation_causes: Sequence[str] = ()) -> str:
    state.record_named_block(
        rule_id=rule["id"],
        code=code,
        missing=missing,
        pins=_sorted_pins([
            {"role": rule.get("role", "computation"), "id": rule["id"], "version": rule["version"]},
            state.ctx.adoption_pin,
            *state.ctx.governance_pins,
            *(extra_pins or []),
        ]),
        symbol=rule.get("publishes"),
        explanation_causes=explanation_causes,
    )
    state.resolved.add(rule["id"])
    return "blocked"


def _selection_env(state: _Run, rule: dict[str, Any], declaration: dict[str, Any]) -> Environment:
    from dataclasses import replace

    env = state.recorded_column_env(rule)
    return replace(
        env,
        subject_results={read["symbol"]: _subject_results(state, read) for read in _declared_reads(declaration)},
    )


def _selection_declaration_causes(state: _Run, rule: dict[str, Any], declaration: dict[str, Any]) -> list[str]:
    """Causes one declaration reaches: its ``when``, and its ``value`` once the guard settles true."""
    env = _selection_env(state, rule, declaration)
    guard = collect_decided_causes(state.parsed.expr(declaration.get("when", True)), env)
    names = list(guard.names)
    if guard.state == "value" and guard.value:
        names.extend(collect_decided_causes(state.parsed.expr(declaration["value"]), env).names)
    return names


def _selection_closure_causes(state: _Run, rule: dict[str, Any], declaration: dict[str, Any]) -> list[str]:
    # An unanswered binding of a selector's own fact type can add a
    # source, and derived activity can change even after its publisher
    # has resolved in the current run.
    unanswered_types = {
        fact_type for symbol, (fact_type, _) in state.declared_input_types.items()
        if symbol not in state.symbols
    }
    activities = [_activity_members(path.get("activity")) for path in rule["selection"]["paths"]]
    if any(kind != "source_nonempty" or unanswered_types.intersection(members)
           for kind, members in activities):
        return []
    names = _selection_declaration_causes(state, rule, declaration)
    if declaration is rule["selection"].get("default"):
        # An answer can record a path's member source (a scope answer,
        # or a closure answered by adding a member), moving the rule
        # off its default. The runner cannot tell which sources an
        # answer can create, so a default names only what every path
        # also reaches. The one exception is an inert path, which
        # only refuses: it is never a route that makes a cause moot.
        for path in rule["selection"]["paths"]:
            if isinstance(path, dict) and _inert_selection_path(path, state.parsed.expr(path.get("value"))):
                continue
            reached = set(_selection_declaration_causes(state, rule, path))
            names = [name for name in names if name in reached]
    # Only mapped closure questions can safely extend a question walk.
    # A derived marker without a mapped question can end the whole walk.
    question_families = {
        row["family"]["id"]
        for mapping in state.ctx.closure_mappings if mapping.get("closure_question")
        for row in mapping_family_rows(mapping)
    }
    return [name for name in dict.fromkeys(names) if name in question_families]


def _attempt_v13_selection(state: _Run, rule: dict[str, Any]) -> str:
    """ADR 0077 Part 4 "Runtime": evaluate exactly the selected declaration."""
    failure = _selection_contract_failure(rule)
    if failure is not None:
        return state._selection_block(rule, code=BLOCK_INVALID, missing=[failure])

    unfinished = _selection_unfinished_families(state, rule)
    if unfinished:
        return state._selection_block(rule, code="SOURCE_SET_UNCLOSED", missing=unfinished)

    plan, declaration = _selection_plan(state, rule)
    if plan == "conflict":
        # No path value is evaluated and no path's publishers are read.
        return state._selection_block(
            rule,
            code=str(declaration.get("code") or BLOCK_INVALID),
            missing=[str(item) for item in declaration.get("missing") or []],
            extra_pins=_selection_activity_pins(state, rule),
        )
    if not _selection_pins_truthful(declaration):
        return state._selection_block(rule, code=BLOCK_INVALID, missing=[SELECTION_PATH_PIN_CONTRACT_INVALID])

    missing = [req for req in _selection_requires(rule, plan, declaration) if req not in state.symbols]
    if missing:
        causes = _selection_closure_causes(state, rule, declaration)
        return state._selection_block(rule, code=BLOCK_ABSENT, missing=missing, explanation_causes=causes)

    symbol = rule["publishes"]
    if symbol in state.symbols:
        winner = state.symbol_publisher.get(symbol)
        row: dict[str, Any] = {"artifact_id": rule["id"], "disposition": "inapplicable", "pins": []}
        if winner:
            row["superseded_by"] = {"role": "package", "id": winner["id"], "version": winner["version"]}
        state.dispositions.append(row)
        state.resolved.add(rule["id"])
        return "inapplicable"

    env = _selection_env(state, rule, declaration)
    access = AccessLog()
    if plan == "default":
        access.default_pins.update(_nothing_recorded_pins(state, rule))
    try:
        guard = evaluate(state.parsed.expr(declaration.get("when", True)), env, access)
        if not guard:
            state.dispositions.append({
                "artifact_id": rule["id"],
                "disposition": "inapplicable",
                "guard_result": False,
                "pins": state.ledger_pins_for(rule, access),
            })
            state.resolved.add(rule["id"])
            return "inapplicable"
        value = evaluate(state.parsed.expr(declaration["value"]), env, access)
    except EvalBlocked as exc:
        state._record_blocked(rule, access, exc.category, [str(item) for item in exc.missing])
        return "blocked"

    pins = state.pins_for(rule, access)
    carries_derived = any(pin.get("origin") == "derived" for pin in pins)
    schema_ver = "v1"
    body = {"symbol": symbol, "value": _value_str(value), "pins": pins}
    finding = {
        "schema": f"derived-finding.{schema_ver}",
        "symbol": symbol,
        "value": body["value"],
        "version": schema_ver,
        "pins": pins,
    }
    if (resolution := closure_resolution(state, pins)) is not None:
        finding["resolution"] = resolution
    finding["id"] = derived_finding_id(finding)
    act = {"run_id": state.ctx.run_id, "finding": finding}
    state.schemas.validate_declared(finding)
    state.publications.append(Publication(act=act, finding=finding))
    state.symbol_publisher[symbol] = rule
    state.dispositions.append({
        "artifact_id": rule["id"],
        "disposition": "published",
        "pins": state.ledger_pins_for(rule, access),
        "finding_id": finding["id"],
        "act_id": _content_id("act:publication:", act),
        "symbol": symbol,
    })
    state.symbols[symbol] = value
    if access.result_fact_type is not None:
        state.symbol_result_fact_types[symbol] = access.result_fact_type
    # A downstream ref keeps the pin an ordinary derived symbol has; it
    # does not itself carry the derived entry pin.
    state.symbol_pin[symbol] = (finding["id"], schema_ver, "input", "assertion")
    state.resolved.add(rule["id"])
    return "published"
