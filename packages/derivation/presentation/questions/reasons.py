"""Selection-blocked reasons, constraint meanings and the Schedule D line 9 blocker explanation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable, Sequence

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _activity_fact_type_ids,
    _blocks_unconditionally,
    _favorable_values,
    _selection_declarations,
    _sli_statement_identity,
    _statement_label,
    _value_descriptions,
)
from packages.derivation.rule_ast import expr_facts, parse_expr
from packages.kernel.currency import compute_currency
from packages.kernel.facts import facts_of
from packages.kernel.findings import FindingState


def _published_description(
    publisher: Mapping[str, Any], symbol: str, value: str, descriptions: Mapping[str, Mapping[str, str]],
) -> str | None:
    """The sentence declared for a published value, by the symbol's own type or a
    type whose value the publisher passes on."""
    passed_on = sorted(expr_facts([parse_expr(publisher["value"])]).category_literal_fact_types)
    return next((descriptions[name][value] for name in (symbol, *passed_on)
                 if value in descriptions.get(name, {})), None)


def _add_amount_reasons(
    publisher: Mapping[str, Any], symbol: str, subjects: Sequence[str], *,
    rules: Sequence[Mapping[str, Any]], current_by_type: Mapping[str, Sequence[str]],
    rows_by_symbol: Mapping[tuple[str, str], Sequence[Mapping[str, Any]]],
    publications_by_id: Mapping[str, Mapping[str, Any]], fact_map: Mapping[str, Any],
    questions: Mapping[str, str], descriptions: Mapping[str, Mapping[str, str]],
    add: Callable[[Any, Mapping[str, str], str | None], None],
) -> None:
    """Why a per-statement amount is not worked out yet, statement by statement.

    A statement says what each result the publisher collects lacks: the
    description of a value it does not expect, or the ``wording`` of a rule that
    blocked. Then it asks the question of the fact the block names, or
    of each one the publisher can block on when it names none of them.
    With neither, it says the publisher's own ``wording``."""
    collected = _nodes(publisher.get("value"), "collect_categorical_all_equal")
    for subject in subjects:
        subject_keys = set(subject.partition("|")[2].split(","))

        def on_record(name: str, key: str) -> bool:
            shared = next((part for part in subject_keys if part.startswith(f"{key}=")), None)
            return any(shared in fact_id.partition("|")[2].split(",") for fact_id in current_by_type.get(name, ()))

        askable = _settling_facts(publisher.get("value"), on_record)
        def results(rule: Mapping[str, Any], name: str) -> Sequence[Mapping[str, Any]]:
            return rows_by_symbol.get((str(rule["id"]), f"{name}|{subject}"), [])

        own = results(publisher, symbol)
        if len(own) == 1 and own[0].get("disposition") == "published":
            continue
        sentences: list[str | None] = []
        # When the amount is on record and still blocks, only the amount is wrong.
        keys = subject.partition("|")[2]
        if not any(f"{name}|{keys}" in current_by_type.get(name, ()) for name in askable):
            for node in collected:
                name = str(node["name"])
                for rule in rules:
                    for row in results(rule, name) if rule.get("publishes") == name else ():
                        if row.get("disposition") != "published":
                            sentences.append(rule.get("wording"))
                            continue
                        value = str((publications_by_id.get(str(row.get("finding_id"))) or {}).get("value"))
                        if value not in _favorable_values(publisher, name):
                            sentences.append(_published_description(rule, name, value, descriptions))
        named = {str(name) for row in own for name in row.get("missing") or []}
        sentences += [questions.get(name) for name in [n for n in askable if n in named] or askable]
        fact = fact_map.get(subject)
        for sentence in [found for found in sentences if found] or [str(publisher.get("wording") or "")]:
            add(sentence, dict(fact.keys) if fact is not None else {}, subject)


def _settling_facts(value: Any, on_record: Callable[[str, str], bool]) -> list[str]:
    """The facts a rule's ``block`` nodes name, leaving out the branches what is on record rules out.

    Only a choice on whether a fact is recorded at all is followed. ``on_record`` takes
    that fact's type and the key it shares with the subject. Any other choice keeps both branches."""
    if isinstance(value, list):
        return sorted({name for child in value for name in _settling_facts(child, on_record)})
    if not isinstance(value, Mapping):
        return []
    if value.get("op") == "block":
        return sorted({str(name) for name in value.get("missing") or []})
    when = value.get("when")
    if value.get("op") == "choose" and isinstance(when, Mapping) and when.get("op") == "compare" \
            and when.get("cmp") == "eq" and when.get("right") == 0:
        counted = when.get("left")
        if isinstance(counted, Mapping) and counted.get("op") == "shared_key_count":
            recorded = on_record(str(counted["fact_type"]), str(counted["key"]))
            return _settling_facts(value["else" if recorded else "then"], on_record)
    return _settling_facts(list(value.values()), on_record)


def _nodes(value: Any, op: str) -> list[Mapping[str, Any]]:
    """Every ``op`` node in an expression."""
    children = value if isinstance(value, list) else list(value.values()) if isinstance(value, Mapping) else []
    found = [node for child in children for node in _nodes(child, op)]
    return [value, *found] if isinstance(value, Mapping) and value.get("op") == op else found


def _selection_blocked_reasons(
    row: Mapping[str, Any],
    rule: Mapping[str, Any],
    *,
    resolved_members: Sequence[Mapping[str, Any]],
    rules_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Why a blocked ADR 0077 Part 4 selection line is blocked, statement by statement.

    Every sentence is declared content, never composed here: a value's
    ``description`` in its fact type's value schema (``oneOf``), or a rule's
    ``wording``. Which declaration applies is decided from the record:

    - Both paths active (the row carries the refusal's ``missing``): each
      statement holding an activity finding gets the description the read
      symbols' vocabulary declares for the refusal token.
    - The selected path, or the default: for each declared read and each
      current subject, a published value other than the one the declaration
      expects gives that value's description, or the one declared by the type
      the publisher passed it on from; a block, or no single result,
      gives the publishing rule's ``wording``.
    - A declared read of an amount: see ``_add_amount_reasons``.
    - A declared read whose publisher can only block (no expected value,
      a bare ``block``): each block row recorded for it gives the
      publisher's ``wording``, labelled by the one input the row pins. Its
      subjects may exist only in the run, so they are not looked up in the
      record. A published row for such a read refuses.
    - When the workspace has not adopted every fact type the selected path's
      activity names, it cannot record what that path decides on; each
      statement that has a reason gets the selection rule's ``wording``
      instead.

    The selected path is recomputed from the projected current findings the
    same way the runner decides activity; a row that disagrees fails closed.
    """
    from packages.kernel.currency import compute_currency
    from packages.kernel.facts import facts_of

    selection = rule.get("selection")
    if not isinstance(selection, Mapping):
        return []
    fact_map = facts_of(state.fact_state)
    current = compute_currency(state).current_finding_ids
    current_by_type: dict[str, list[str]] = {}
    current_findings_by_type: dict[str, list[str]] = {}
    for finding_id, finding in state.findings.items():
        fact = fact_map.get(str(finding.get("fact_id"))) if finding_id in current else None
        if fact is None:
            continue
        current_by_type.setdefault(fact.fact_type_id, []).append(str(finding["fact_id"]))
        current_findings_by_type.setdefault(fact.fact_type_id, []).append(finding_id)
    descriptions = _value_descriptions(resolved_members)
    questions = {
        str(member["fact_type"]["id"]): str(member["question"]) for member in resolved_members
        if member.get("schema") == "input-question.v1"
    }
    paths = [path for path in selection.get("paths") or [] if isinstance(path, Mapping)]
    active = [path for path in paths
              if any(current_by_type.get(member) for member in _activity_fact_type_ids(path))]
    declared_refusal = selection.get("refusal")
    refusal: Mapping[str, Any] = declared_refusal if isinstance(declared_refusal, Mapping) else {}
    refused = list(row.get("missing") or []) == list(refusal.get("missing") or [None])
    if refused != (len(active) > 1):
        raise PresentationModelError(f"blocked {rule.get('id')!r} row disagrees with its recomputed selection")

    reasons: list[dict[str, Any]] = []
    seen: set[tuple[str, Any]] = set()

    def add(sentence: Any, keys: Mapping[str, str], fact_id: str | None) -> None:
        if not isinstance(sentence, str) or not sentence:
            return
        entry: dict[str, Any] = {"sentence": sentence}
        if fact_id is not None:
            entry["factId"] = fact_id
        label = _statement_label(keys, state)
        if label:
            entry["statementLabel"] = label
        # One line per statement per sentence: the same declared sentence
        # reached through two reads (a statement's standing, keyed by its
        # box 1 fact, and its replay marker, keyed by its inclusion fact)
        # says one thing to the person, so the first one stands. Identity is
        # the statement's (lender, statement, tax-year) keys, falling back to
        # the fact id; never its display label, since two distinct statements
        # may carry the same recorded label.
        key = (sentence, _sli_statement_identity(keys) or fact_id)
        if key not in seen:
            seen.add(key)
            reasons.append(entry)

    if refused:
        read_symbols = [read.get("symbol") for declaration in _selection_declarations(rule)
                        for read in declaration.get("reads_subject_results") or [] if isinstance(read, Mapping)]
        sentences = [descriptions.get(str(symbol), {}).get(str(token))
                     for token in refusal.get("missing") or [] for symbol in read_symbols]
        refusal_sentence = next((item for item in sentences if item), None)
        # Keep the statement's own fact id beside its keys: with both paths
        # active, the row's pins span every statement that made either path
        # active, and a reason with no fact id cannot be matched back to its
        # row. The identity tuple (never the display label) decides which
        # pins name the same statement; the first pin found for an identity
        # supplies the fact id, since any fact carrying that identity reads
        # back to the same statement.
        statements: dict[tuple[str, str, str], tuple[dict[str, str], str]] = {}
        for pin in row.get("pins") or []:
            pinned = state.findings.get(str(pin.get("id"))) if pin.get("role") == "input" else None
            pinned_fact = fact_map.get(str(pinned.get("fact_id"))) if pinned else None
            if pinned_fact is None:
                continue
            pinned_keys = dict(pinned_fact.keys)
            identity = _sli_statement_identity(pinned_keys)
            if identity is not None:
                statements.setdefault(identity, (pinned_keys, pinned_fact.fact_id))
        for identity, (statement_keys, fact_id) in sorted(statements.items()):
            add(refusal_sentence, statement_keys, fact_id)
        return reasons

    declaration: Mapping[str, Any] = active[0] if active else selection.get("default") or {}
    cannot_record = bool(active) and any(
        member not in state.fact_state.fact_types for member in _activity_fact_type_ids(active[0])
    )
    rows_by_symbol: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for item in dispositions:
        if isinstance(item.get("symbol"), str) and isinstance(item.get("artifact_id"), str):
            rows_by_symbol.setdefault((item["artifact_id"], item["symbol"]), []).append(item)
    for read in declaration.get("reads_subject_results") or []:
        symbol = str(read.get("symbol"))
        subject_type = str((read.get("subject") or {}).get("id"))
        publishers = [r for r in rules_by_id.values()
                      if r.get("publishes") == symbol and (r.get("subject") or {}).get("id") == subject_type]
        if len(publishers) != 1:
            raise PresentationModelError(f"declared read {symbol!r} has no single publisher")
        publisher = publishers[0]
        favorable = _favorable_values(declaration, symbol)
        if not favorable and _blocks_unconditionally(publisher):
            # A blocked-only read: its publisher never publishes, so every
            # result is a block, and its subjects may be run material that is
            # not in the record (the Part 5 replay marker). Each block row
            # recorded for this symbol is explained by the publisher's
            # declared wording; the statement is the one its pinned input
            # names. A published row here cannot be interpreted and refuses.
            for result in [
                    item for (artifact_id, keyed), items in sorted(rows_by_symbol.items())
                    if artifact_id == publisher["id"] and (keyed == symbol or keyed.startswith(symbol + "|"))
                    for item in items]:
                if result.get("disposition") != "blocked":
                    raise PresentationModelError(f"blocked-only read {symbol!r} has a published result")
                pinned_facts = [
                    fact_map[str(finding.get("fact_id"))]
                    for pin in result.get("pins") or []
                    if isinstance(pin, Mapping) and pin.get("role") == "input"
                    for finding in [state.findings.get(str(pin.get("id")))]
                    if finding is not None and str(finding.get("fact_id")) in fact_map
                ]
                if len(pinned_facts) != 1:
                    raise PresentationModelError(f"blocked-only read {symbol!r} result names no single input")
                wording = publisher.get("wording")
                if wording and cannot_record:
                    wording = rule.get("wording")
                add(wording, dict(pinned_facts[0].keys), pinned_facts[0].fact_id)
            continue
        if not favorable:
            _add_amount_reasons(
                publisher, symbol, sorted(set(current_by_type.get(subject_type, []))), rules=list(rules_by_id.values()),
                current_by_type=current_by_type,
                rows_by_symbol=rows_by_symbol, publications_by_id=publications_by_id, fact_map=fact_map,
                questions=questions, descriptions=descriptions, add=add,
            )
            continue
        for subject in sorted(set(current_by_type.get(subject_type, []))):
            fact = fact_map.get(subject)
            keys = dict(fact.keys) if fact is not None else {}
            results = rows_by_symbol.get((str(publisher["id"]), f"{symbol}|{subject}"), [])
            sentence: Any = None
            if len(results) == 1 and results[0].get("disposition") == "published":
                published = publications_by_id.get(str(results[0].get("finding_id")))
                value = published.get("value") if published else None
                if value in favorable:
                    continue
                sentence = _published_description(publisher, symbol, str(value), descriptions)
            else:
                sentence = publisher.get("wording")
            if sentence and cannot_record:
                sentence = rule.get("wording")
            add(sentence, keys, subject)
    return reasons


def _constraint_meanings(resolved_members: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """block_code -> meaning declared on the resolved source families."""
    found: dict[str, str] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            code = node.get("block_code")
            meaning = node.get("meaning")
            if isinstance(code, str) and isinstance(meaning, str) and meaning.strip() and code not in found:
                found[code] = meaning
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for member in resolved_members:
        if str(member.get("schema", "")).startswith("source-family."):
            walk(member.get("member_constraints"))
    return found


def _missing_mentions(
    row: Mapping[str, Any],
    by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
    token: str,
) -> bool:
    """Whether ``token`` appears in this blocked row or a blocked row it reaches."""
    seen: set[str] = set()

    def hit(current: Mapping[str, Any]) -> bool:
        missing = current.get("missing")
        if not isinstance(missing, list):
            return False
        for item in missing:
            key = str(item)
            if key == token:
                return True
            if key in seen:
                continue
            seen.add(key)
            for child in by_symbol.get(key, []):
                if child.get("disposition") == "blocked" and hit(child):
                    return True
        return False

    return hit(row)


_SCHEDULE_D_LINE9_SYMBOL = "tax.us.2025.schedule-d.line-9"
_SCHEDULE_D_LINE9_RULE = "tax.us.2025.rule.schedule-d-line9"
_CORE_CALCULATIONS_PACKAGE = "tax.us.2025.package.core-calculations"
_NONCOVERED_LT_FAMILY = "tax.us.2025.f1099b.noncovered-lt"
_NONCOVERED_LT_MEMBER_VALIDATION = _NONCOVERED_LT_FAMILY + ".member-validation"
_NONCOVERED_LT_AMOUNT_CHECK = "tax.us.2025.f1099b.noncovered-lt-txn.amounts-check"
_NONCOVERED_LT_TRANSACTION_FACT_TYPE = "tax.us.2025.f1099b.noncovered-lt-txn"
_NONCOVERED_LT_SUBTOTALS = (
    "tax.us.2025.f1099b.noncovered-lt-proceeds-subtotal",
    "tax.us.2025.f1099b.noncovered-lt-basis-subtotal",
    "tax.us.2025.f1099b.noncovered-lt-adjustment-subtotal",
)


def _line9_mixed_blocker_explanation(
    field: Mapping[str, Any],
    row: Mapping[str, Any],
    by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
    adopted_package: tuple[str, str] | None,
) -> tuple[str, str] | None:
    """Return the field's existing explanation for the exact mixed line-9 trace.

    The stale noncovered long-term closure question is kept beside this text
    when Schedule D line 9 also reaches the blocked current-transaction amount
    check. Other lines and other invalid dependencies keep the existing
    all-roots-must-be-explained behavior. The returned fact key is the exact unresolved transaction leaf.
    """
    if adopted_package is None or adopted_package[0] != _CORE_CALCULATIONS_PACKAGE:
        return None
    if (field.get("binds_symbol") != _SCHEDULE_D_LINE9_SYMBOL
            or row.get("disposition") != "blocked"
            or row.get("code") != "DEPENDENCY_ABSENT"
            or row.get("artifact_id") != _SCHEDULE_D_LINE9_RULE):
        return None
    missing = row.get("missing")
    if not isinstance(missing, list) or not all(isinstance(item, str) for item in missing):
        return None
    required = {*_NONCOVERED_LT_SUBTOTALS, _NONCOVERED_LT_AMOUNT_CHECK}
    if len(missing) != len(required) or set(missing) != required:
        return None

    unresolved_transaction_facts: set[str] = set()
    for check in by_symbol.get(_NONCOVERED_LT_AMOUNT_CHECK, ()):
        check_missing = check.get("missing")
        if (
            check.get("disposition") == "blocked"
            and check.get("code") == "DEPENDENCY_INVALID"
            and isinstance(check_missing, list)
            and any(
                isinstance(item, str) and item.startswith(_NONCOVERED_LT_TRANSACTION_FACT_TYPE + "|")
                for item in check_missing
            )
        ):
            unresolved_transaction_facts.update(
                item for item in check_missing
                if isinstance(item, str) and item.startswith(_NONCOVERED_LT_TRANSACTION_FACT_TYPE + "|")
            )
    if len(unresolved_transaction_facts) != 1:
        return None

    def blocked_missing(record: Mapping[str, Any], symbol: str) -> bool:
        record_missing = record.get("missing")
        return record.get("disposition") == "blocked" and isinstance(record_missing, list) and symbol in record_missing

    subtotal_paths_reach_family = all(
        any(
            blocked_missing(subtotal_row, _NONCOVERED_LT_MEMBER_VALIDATION)
            for subtotal_row in by_symbol.get(subtotal, ())
        )
        for subtotal in _NONCOVERED_LT_SUBTOTALS
    )
    family_is_unclosed = any(
        validation.get("code") == "SOURCE_SET_UNCLOSED"
        and blocked_missing(validation, _NONCOVERED_LT_FAMILY)
        for validation in by_symbol.get(_NONCOVERED_LT_MEMBER_VALIDATION, ())
    )
    if not subtotal_paths_reach_family or not family_is_unclosed:
        return None

    dispositions = field.get("dispositions")
    blocked = dispositions.get("blocked") if isinstance(dispositions, Mapping) else None
    explanation = blocked.get("explain") if isinstance(blocked, Mapping) else None
    if not isinstance(explanation, str) or not explanation:
        return None
    return explanation, next(iter(unresolved_transaction_facts))


def _answer_explanation_sentences(
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    *,
    current_finding_ids: frozenset[str] | None,
) -> dict[str, str]:
    """Declared sentences for current answers (ADR 0091, answer-explanation.v1).

    Keys are exact fact ids, plus a fact type id when exactly one fact of that
    type has a current answer with a declared sentence. A fact with more than
    one current finding, or whose type version is not the pinned one, gets
    none. Nothing is composed: the sentence is the citizen's ``explanation``.
    """
    declared: dict[tuple[str, str, str], str] = {}
    for member in resolved_members:
        if member.get("schema") != "answer-explanation.v1":
            continue
        pin = member.get("fact_type")
        if (isinstance(pin, Mapping) and isinstance(pin.get("id"), str) and isinstance(pin.get("version"), str)
                and isinstance(member.get("value"), str) and isinstance(member.get("explanation"), str)):
            declared[(pin["id"], pin["version"], member["value"])] = member["explanation"]
    if not declared:
        return {}
    current_ids = current_finding_ids
    if current_ids is None:
        from packages.kernel.currency import compute_currency

        current_ids = compute_currency(state).current_finding_ids
    fact_map = facts_of(state.fact_state)
    values: dict[str, list[Any]] = {}
    for finding_id in current_ids:
        finding = state.findings.get(finding_id)
        if not isinstance(finding, Mapping):
            continue
        fact_id = finding.get("fact_id")
        if isinstance(fact_id, str) and fact_id in fact_map:
            values.setdefault(fact_id, []).append(finding.get("value"))
    found: dict[str, str] = {}
    by_type: dict[str, list[str]] = {}
    for fact_id, answers in values.items():
        if len(answers) != 1:
            continue
        value = answers[0]
        fact = fact_map[fact_id]
        body = state.fact_state.fact_types.get(fact.fact_type_id)
        version = body.get("version") if isinstance(body, Mapping) else None
        sentence = declared.get((fact.fact_type_id, str(version), value)) if isinstance(value, str) else None
        if sentence:
            found[fact_id] = sentence
            by_type.setdefault(fact.fact_type_id, []).append(fact_id)
    for fact_type_id, fact_ids in by_type.items():
        if len(fact_ids) == 1:
            found[fact_type_id] = found[fact_ids[0]]
    return found
