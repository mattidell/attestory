"""Internal presentation projector (Presentation L2 Integration Grounding, Track 1).

Builds the citation-walk renderer's input model from exactly the four things
already available inside a successful ``live_coordinate_run``: the resolved
exclusive graph, the projected record state, ``RunResult.publications``, and
``RunResult.dispositions``. The projector remains an internal zero-authority
implementation (ADR-0046 is unchanged). Historical presentation-model.v1
was an internal shape; the v2 saved serialization has a published schema and
strict runtime validation, including its shared explanation graph.

The model's ``unsupportedSourceFindings`` list is the same two inputs this
projector already holds (``state`` and ``resolved_members``) run through
``packages.tax.coverage.untranslated_source_findings`` (T9, milestone exit
criterion 9): every current source-amount finding whose fact type the
workspace recognizes but the adopted package's own content never genuinely
consumes. This makes the unsupported boundary recoverable from the durable
run's own presentation output, not only from a caller invoking the coverage
helper directly against a separately reconstructed state.

The projector performs no tax arithmetic and invents no display value,
citation, attachment state, diagnostic, or label: every string that reaches
the model is either a value the coordinator itself published/recorded, or
content already declared on a resolved citizen (a form-field's own label/
description/citation, an attachment's own title/itemization label, a raw
finding's own evidence label, or the declaration named by a fact type's
own title). Joins are by declared symbol and exact pin;
any missing or ambiguous join, unknown disposition, or invalid numeric
publication raises :class:`PresentationModelError` (fail closed, ADR-0046
zero-authority) rather than guessing or rendering a fabricated value.
"""

from __future__ import annotations

import hashlib
import json
import re
import inspect
import math
from collections import Counter
from collections.abc import Iterable, Mapping
from decimal import Decimal, InvalidOperation
from functools import cache, cached_property
from typing import Any, Callable, Sequence, cast

from packages.derivation.derived_enumeration import derived_activity_present, fact_type_matches_symbol
from packages.derivation.explanation_graph import GraphBuilder, validate_graph, validate_output_schema
from packages.derivation.schema_capabilities import (
    ATTACHMENT_ADJUSTMENT_ROWS_PROJECTION_SCHEMAS,
    ATTACHMENT_DERIVED_POSITIVE_ROW_SCHEMAS,
    ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS,
    ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS,
    ATTACHMENT_PROJECTION_ROW_SETS_SCHEMAS,
    ATTACHMENT_PROJECTION_SCHEMAS,
    RULE_REQUIRE_PAIRED_SCHEMAS,
    RULE_V13_SELECTION_SCHEMAS,
)
from packages.kernel.currency import compute_currency
from packages.kernel.facts import Fact, fact_id_for, facts_of
from packages.kernel.findings import FindingState
from packages.presentation.labels import has_sale_label_text, sale_label_key
from packages.tax.coverage import untranslated_source_findings
from packages.tax.loader import (
    STATEMENT_BROKER_ANCHOR,
    STATEMENT_BROKER_ENTITIES,
    STATEMENT_BROKER_PAIRINGS,
    STATEMENT_BROKER_SALE_ENTITIES,
    STATEMENT_BROKER_SALES,
    STATEMENT_PAYER_INCOME,
)

PRESENTATION_MODEL_VERSION = "presentation-model.v3"
V2_PRESENTATION_MODEL_VERSION = "presentation-model.v2"
LEGACY_PRESENTATION_MODEL_VERSION = "presentation-model.v1"

# form-field.v2 and .v3 share an identical renderer-facing shape (schema,
# id, version, form, line, label, description, binds_symbol, citation,
# dispositions); v3 only reconciles the blocked-code enum
# (SOURCE_SET_UNCLOSED, the code the runner actually emits) and is not a
# distinct presentation contract. Both are recognized field citizens.
FIELD_SCHEMAS = frozenset({"form-field.v2", "form-field.v3"})
ATTACHMENT_SCHEMAS = ATTACHMENT_PROJECTION_SCHEMAS

_NUMERIC_DISPOSITIONS = frozenset({"published_value", "computed_zero", "closure_backed_zero"})
# A field may declare one fixed, non-numeric publication instruction.  This is
# deliberately a presentation disposition rather than a value kind: the
# renderer receives only the field's declared instruction and never the
# categorical value which made the rule publish.
_CATEGORICAL_DISPOSITIONS = frozenset({"published_categorical"})
_KNOWN_DISPOSITIONS = _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS | {"blocked", "guard_inapplicable"}
_DEPENDENCY_ROLES = frozenset({"input", "choice"})
_CLOSURE_FACT_MARKER = ".source-closure"

# Defense-in-depth against the __FIXTURE_JSON__ literal-text splice
# (tools/presentation_harness/lib/server.mjs): the model is spliced into a
# <script> block as raw bytes, never through JSON.parse, so any string
# containing a script-closing or comment-opening sequence could break out of
# that context. No content this projector forwards should ever legitimately
# contain one; a match is a rejection, not a repair.
_UNSAFE_STRING_PATTERN = re.compile(r"</script|<!--", re.IGNORECASE)


class PresentationModelError(Exception):
    """The presentation model cannot be constructed or fails strict validation."""


def _presentation_bound_family(schema: str) -> str | None:
    """Return the presentation-bound family name, or None if not bound.

    Family membership is the explicit ``form-field.`` / ``attachment-rule.``
    prefix required by ADR-0066 Decision 7. Support itself is the closed
    ``FIELD_SCHEMAS`` / ``ATTACHMENT_SCHEMAS`` sets, not numeric version parsing.
    """
    if schema.startswith("form-field."):
        return "form-field"
    if schema.startswith("attachment-rule."):
        return "attachment-rule"
    return None


def _reject_unsupported_presentation_schemas(resolved_members: Sequence[Mapping[str, Any]]) -> None:
    """Fail closed on unknown form-field or attachment-rule successors."""
    for member in resolved_members:
        schema = member.get("schema")
        if not isinstance(schema, str):
            continue
        family = _presentation_bound_family(schema)
        if family is None:
            continue
        supported = FIELD_SCHEMAS if family == "form-field" else ATTACHMENT_SCHEMAS
        if schema not in supported:
            raise PresentationModelError(
                f"unsupported {family} schema {schema!r} on {member.get('id')!r}"
            )


def _rules_by_id(members: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {member["id"]: member for member in members if "publishes" in member}


def _dispositions_by_symbol(
    dispositions: Sequence[Mapping[str, Any]], rules_by_id: Mapping[str, Mapping[str, Any]]
) -> dict[str, list[Mapping[str, Any]]]:
    by_symbol: dict[str, list[Mapping[str, Any]]] = {}
    for row in dispositions:
        symbol = row.get("symbol")
        if symbol is None:
            rule = rules_by_id.get(row["artifact_id"])
            if rule is None:
                raise PresentationModelError(f"disposition cites unknown rule {row['artifact_id']!r}")
            symbol = rule["publishes"]
        by_symbol.setdefault(symbol, []).append(row)
    return by_symbol


def _one_row(rows: Sequence[Mapping[str, Any]], *, symbol: str) -> Mapping[str, Any]:
    if len(rows) != 1:
        raise PresentationModelError(
            f"missing or ambiguous disposition join for symbol {symbol!r}: {len(rows)} row(s)"
        )
    return rows[0]


def _selection_declarations(rule: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    selection = rule.get("selection")
    if not isinstance(selection, Mapping):
        return []
    paths = [path for path in selection.get("paths") or [] if isinstance(path, Mapping)]
    default = selection.get("default")
    return [*paths, default] if isinstance(default, Mapping) else paths


def _activity_fact_type_ids(path: Mapping[str, Any]) -> list[str]:
    activity = path.get("activity")
    if not isinstance(activity, Mapping) or activity.get("kind") != "source_nonempty":
        raise PresentationModelError("selection path activity is not a declared source_nonempty activity")
    listed = activity.get("member_fact_types")
    pins = listed if isinstance(listed, list) else [activity.get("member_fact_type")]
    ids = [pin.get("id") for pin in pins if isinstance(pin, Mapping)]
    if not ids or not all(isinstance(item, str) for item in ids):
        raise PresentationModelError("selection path activity names no fact type")
    return [str(item) for item in ids]


def _favorable_values(declaration: Mapping[str, Any], symbol: str) -> set[str]:
    """The literal a declaration's ``collect_categorical_all_equal`` over ``symbol`` expects."""
    found: set[str] = set()

    def visit(node: Any) -> None:
        if isinstance(node, Mapping):
            if node.get("op") == "collect_categorical_all_equal" and node.get("name") == symbol:
                literal = node.get("value")
                if isinstance(literal, Mapping) and isinstance(literal.get("value"), str):
                    found.add(literal["value"])
            for child in node.values():
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    visit(declaration.get("when"))
    visit(declaration.get("value"))
    return found


def _blocks_unconditionally(rule: Mapping[str, Any]) -> bool:
    """True when ``rule`` can only block: its value is a bare ``block``."""
    value = rule.get("value")
    return rule.get("when") is True and isinstance(value, Mapping) and value.get("op") == "block"


def _value_descriptions(resolved_members: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, str]]:
    """Fact type id -> value -> the description its value schema declares for that value."""
    fact_types: list[Mapping[str, Any]] = []
    for member in resolved_members:
        if str(member.get("schema", "")).startswith("fact-type."):
            fact_types.append(member)
        elif str(member.get("schema", "")).startswith("bundle."):
            fact_types.extend(ft for ft in member.get("fact_types") or [] if isinstance(ft, Mapping))
    out: dict[str, dict[str, str]] = {}
    for fact_type in fact_types:
        value_schema = fact_type.get("value_schema")
        entries = value_schema.get("oneOf") if isinstance(value_schema, Mapping) else None
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, Mapping) and isinstance(entry.get("const"), str) and isinstance(entry.get("description"), str):
                known = out.setdefault(str(fact_type.get("id")), {})
                if known.get(entry["const"], entry["description"]) != entry["description"]:
                    raise PresentationModelError(f"conflicting descriptions for {fact_type.get('id')!r} value {entry['const']!r}")
                known[entry["const"]] = entry["description"]
    return out


def _statement_label(keys: Mapping[str, str], state: FindingState) -> dict[str, str]:
    label: dict[str, str] = {}
    for key_name, source_key in (("lender", "payer" if "payer" in keys else "lender"), ("statement", "statement")):
        entity_id = keys.get(source_key)
        lifecycle = state.fact_state.entities.get(entity_id) if entity_id else None
        if lifecycle is not None and lifecycle.status == "current":
            recorded = lifecycle.entity.get("label")
            if isinstance(recorded, str) and recorded:
                label[key_name] = recorded
    if "tax-year" in keys:
        label["taxYear"] = str(keys["tax-year"])
    return label


def _recorded_entity_label(entity_id: str, state: FindingState) -> str:
    lifecycle = state.fact_state.entities.get(entity_id)
    label = lifecycle.entity.get("label") if lifecycle is not None else None
    return label if isinstance(label, str) and label else entity_id


def _mortgage_answer_description(fact_type_id: str, value: Any, state: FindingState) -> tuple[str, str | None]:
    declaration = state.fact_state.fact_types.get(fact_type_id, {})
    title = declaration.get("title") if isinstance(declaration, Mapping) else None
    schema = declaration.get("value_schema") if isinstance(declaration, Mapping) else None
    labels = schema.get("oneOf") if isinstance(schema, Mapping) else None
    value_label = next((row.get("description") for row in labels or []
                        if isinstance(row, Mapping) and row.get("const") == value
                        and isinstance(row.get("description"), str)), None)
    return (title if isinstance(title, str) and title else fact_type_id, value_label)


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
      expects gives that value's description; a block, or no single result,
      gives the publishing rule's ``wording``.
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
            raise PresentationModelError(f"declared read {symbol!r} has no expected values")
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
                sentence = descriptions.get(symbol, {}).get(str(value))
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
_SCHEDULE_D_MIXED_REASON_FROM = 91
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
    only for core v91 onward, when Schedule D line 9 also reaches the blocked
    current-transaction amount check. Other lines, earlier saved cores, and
    other invalid dependencies keep the existing all-roots-must-be-explained
    behavior. The returned fact key is the exact unresolved transaction leaf.
    """
    if adopted_package is None or adopted_package[0] != _CORE_CALCULATIONS_PACKAGE:
        return None
    version = adopted_package[1]
    if not version.startswith("v") or not version[1:].isdigit():
        return None
    if int(version[1:]) < _SCHEDULE_D_MIXED_REASON_FROM:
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
class _RosterMembers:
    """What the question walk needs to follow a blocked roster member (ADR 0087).

    A roster count that blocks names a member's subject key, for example
    ``<member fact type>|child=<entity>,tax-year=2025``. The member's own rows
    are recorded under ``<symbol>|<subject fact id>`` for each subject result
    the count reads (``subject_dispatch``). This reads the count's declared
    ``reads_subject_results``, the per-subject publisher of a name a member row
    is missing, the declared identity keys of a fact type, and the member's
    recorded entity label. It adds nothing to the record.
    """

    def __init__(self, rules_by_id: Mapping[str, Mapping[str, Any]], state: FindingState) -> None:
        self._rules = rules_by_id
        self._state = state
        self._subjects_by_symbol: dict[str, list[str]] = {}
        for rule in rules_by_id.values():
            subject = rule.get("subject")
            if isinstance(subject, Mapping) and isinstance(subject.get("id"), str):
                self._subjects_by_symbol.setdefault(str(rule.get("publishes")), []).append(subject["id"])

    def reads(self, artifact_id: Any, subject_type: str) -> list[str]:
        """The subject-result symbols the blocked row's rule reads for members of ``subject_type``."""
        rule = self._rules.get(str(artifact_id))
        if rule is None:
            return []
        declared: list[Any] = list(rule.get("reads_subject_results") or [])
        selection = rule.get("selection")
        if isinstance(selection, Mapping):
            for path in [*(selection.get("paths") or []), selection.get("default")]:
                if isinstance(path, Mapping):
                    declared.extend(path.get("reads_subject_results") or [])
        found: list[str] = []
        for read in declared:
            subject = read.get("subject") if isinstance(read, Mapping) else None
            symbol = read.get("symbol") if isinstance(read, Mapping) else None
            if (isinstance(subject, Mapping) and subject.get("id") == subject_type
                    and isinstance(symbol, str) and symbol not in found):
                found.append(symbol)
        return found

    def subjects(self, symbol: str) -> list[str]:
        """The subject fact types of the per-subject rules that publish ``symbol``."""
        return list(self._subjects_by_symbol.get(symbol, ()))

    def _member(self, keys: str) -> tuple[str, Mapping[str, Any]] | None:
        """The one current, labelled entity named in a subject's keys, with its id."""
        found: list[tuple[str, Mapping[str, Any]]] = []
        for part in keys.split(","):
            _, sep, value = part.partition("=")
            lifecycle = self._state.fact_state.entities.get(value) if sep else None
            if lifecycle is not None and lifecycle.status == "current":
                recorded = lifecycle.entity.get("label")
                if isinstance(recorded, str) and recorded:
                    found.append((value, lifecycle.entity))
        return found[0] if len(found) == 1 else None

    def label(self, keys: str) -> str | None:
        """The recorded label of the one current entity named in a subject's keys."""
        member = self._member(keys)
        return str(member[1]["label"]) if member is not None else None

    def reason_label(self, keys: str) -> tuple[str, str, int] | None:
        """The label, kind, and place among current same-kind peers with that label.

        Entry order is the order the workspace introduced the entities; a
        member replaced by a successor entity is introduced again, at the end.
        A unique label within a kind has no displayed ordinal and sorts as zero.
        """
        member = self._member(keys)
        if member is None:
            return None
        entity_id, entity = member
        peers = [eid for eid, lifecycle in self._state.fact_state.entities.items()
                 if lifecycle.status == "current"
                 and lifecycle.entity.get("label") == entity.get("label")
                 and lifecycle.entity.get("kind") == entity.get("kind")]
        ordinal = peers.index(entity_id) + 1 if len(peers) > 1 else 0
        return str(entity["label"]), str(entity["kind"]), ordinal

    def keyed_on_member(self, fact_type: str, keys: str) -> bool:
        """Whether ``fact_type`` is individuated on an entity named in the member's keys."""
        declaration = self._state.fact_state.fact_types.get(fact_type)
        identity = declaration.get("identity_keys") if isinstance(declaration, Mapping) else None
        names = {part.partition("=")[0] for part in keys.split(",")}
        entity_keys = [key.get("name") for key in identity or []
                       if isinstance(key, Mapping) and key.get("kind") == "entity"]
        return bool(entity_keys) and all(name in names for name in entity_keys)


class _StatementQuestions:
    """Which statements a per-statement question asks about (ADR 0089).

    An eligible question reaches a blocked line through a
    ``require_paired`` block that names only the bare fact type.
    The statements it asks about are recovered by running the evaluator's
    own pairing test (``evaluator.paired_coverage``) over the rows that
    block read, which it pins as inputs. A declared need narrows a gated
    pairing (``STATEMENT_QUESTION_NEEDS``). Every method answers ``None``
    when it cannot say, and the caller then keeps the unlabelled sentence.
    It adds nothing to the record.
    """

    def __init__(
        self,
        *,
        rules_by_id: Mapping[str, Mapping[str, Any]],
        state: FindingState,
        resolved_members: Sequence[Mapping[str, Any]],
        publications_by_id: Mapping[str, Mapping[str, Any]],
        by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
        entity_kinds: frozenset[str],
        needs: Mapping[str, frozenset[str]],
        withholding_entities: Mapping[str, Mapping[str, str]] | None = None,
        current_finding_ids: frozenset[str] | None = None,
        adopted_package: tuple[str, str] | None = None,
    ) -> None:
        self._rules = rules_by_id
        self._state = state
        self._publications = publications_by_id
        self._by_symbol = by_symbol
        self._needs = needs
        self._withholding_entities = withholding_entities or {}
        self._current_finding_ids = current_finding_ids
        self._adopted_package = adopted_package
        self._f1099k_coverage: list[tuple[str, str, tuple[tuple[str, str], ...]]] | None = None
        self._fact_map: dict[str, Fact] | None = None
        self._identity: dict[str, list[str]] = {}
        self._withholding_years: dict[str, frozenset[str]] = {}
        self._broker_years: dict[str, frozenset[str]] = {}
        self._party_sources: dict[str, dict[str, Fact]] | None = None
        self._unresolved_source_types: set[str] = set()
        self._cohorts: dict[str, dict[tuple[str, str], dict[str, tuple[str, str]]]] = {}
        pinned_identities = set(self._withholding_entities)
        source_entities = {
            source: self._withholding_entities[answer]
            for answer, sources in STATEMENT_PAYER_INCOME.items() if answer in self._withholding_entities
            for source in sources
        }
        if self._withholding_entities:  # The second amendment has the same core v109 floor.
            pinned_identities.update(STATEMENT_BROKER_PAIRINGS)
            source_entities[STATEMENT_BROKER_ANCHOR] = STATEMENT_BROKER_ENTITIES
            source_entities.update(dict.fromkeys(STATEMENT_BROKER_SALES, STATEMENT_BROKER_SALE_ENTITIES))
        declared: dict[str, Mapping[str, Any]] = {}
        pinned_declarations: dict[tuple[str, str], Mapping[str, Any] | None] = {}
        question_versions: dict[str, set[str | None]] = {}
        for member in resolved_members:
            schema = str(member.get("schema", ""))
            if schema.startswith("bundle."):
                for fact_type in member.get("fact_types") or []:
                    if isinstance(fact_type, Mapping) and isinstance(fact_type.get("id"), str):
                        fact_type_id = fact_type["id"]
                        declared.setdefault(fact_type_id, fact_type)
                        version = fact_type.get("version")
                        if (fact_type_id in pinned_identities or fact_type_id in source_entities) and isinstance(version, str):
                            key = (fact_type_id, version)
                            previous = pinned_declarations.setdefault(key, fact_type)
                            if previous != fact_type:
                                pinned_declarations[key] = None
            if schema.startswith("input-question."):
                pin = member.get("fact_type")
                question = member.get("question")
                if isinstance(pin, Mapping) and isinstance(question, str) and question.strip():
                    fact_type_id = str(pin.get("id"))
                    if fact_type_id in pinned_identities:
                        version = pin.get("version")
                        question_versions.setdefault(fact_type_id, set()).add(
                            version if isinstance(version, str) else None,
                        )
        self._source_years = {
            source: self._declared_source_years(source, entities, pinned_declarations)
            for source, entities in source_entities.items()
        }
        for fact_type_id, declaration in {**declared, **state.fact_state.fact_types}.items():
            withholding_keys = self._withholding_entities.get(fact_type_id)
            if fact_type_id in pinned_identities:
                versions = question_versions.get(fact_type_id, set())
                version = next(iter(versions)) if len(versions) == 1 else None
                pinned = pinned_declarations.get((fact_type_id, version)) if version is not None else None
                expected_keys = withholding_keys if withholding_keys is not None else {
                    "statement": STATEMENT_BROKER_ENTITIES["statement"],
                }
                years = self._identity_years(pinned, expected_keys)
                if withholding_keys is not None:
                    if years and pinned is not None:
                        self._identity[fact_type_id] = [key["name"] for key in pinned["identity_keys"]]
                        self._withholding_years[fact_type_id] = years
                    continue
                if years:
                    self._broker_years[fact_type_id] = years
            identity = declaration.get("identity_keys") if isinstance(declaration, Mapping) else None
            if not isinstance(identity, list) or not all(isinstance(key, Mapping) for key in identity):
                continue
            entity = [key for key in identity if key.get("kind") == "entity"]
            if (len(entity) == 1 and entity[0].get("name") == "statement"
                    and entity[0].get("entity_kind") in entity_kinds
                    and all(key.get("kind") in {"entity", "literal"} for key in identity)):
                self._identity[fact_type_id] = [str(key.get("name")) for key in identity]

    @staticmethod
    def _identity_years(declaration: Mapping[str, Any] | None, entities: Mapping[str, str]) -> frozenset[str]:
        identity = declaration.get("identity_keys") if declaration is not None else None
        if not isinstance(identity, list) or not all(isinstance(key, Mapping) for key in identity):
            return frozenset()
        expected = [*((name, "entity", kind) for name, kind in entities.items()), ("tax-year", "literal", None)]
        if len(identity) != len(expected) or not all(
            (key.get("name"), key.get("kind"), key.get("entity_kind")) in expected for key in identity
        ) or len({key["name"] for key in identity}) != len(expected):
            return frozenset()
        years = next(key.get("values") for key in identity if key["name"] == "tax-year")
        return frozenset(years) if isinstance(years, list) and all(isinstance(year, str) for year in years) else frozenset()

    def _declared_source_years(
        self, source: str, entities: Mapping[str, str],
        declarations: Mapping[tuple[str, str], Mapping[str, Any] | None],
    ) -> frozenset[str]:
        adopted = {version: body for (type_id, version), body in declarations.items() if type_id == source}
        if not adopted:
            return frozenset()
        years = frozenset.intersection(*(self._identity_years(body, entities) for body in adopted.values()))
        workspace = self._state.fact_state.fact_types.get(source)
        if workspace is None:
            return years  # The package can declare sources absent from this workspace.
        version = workspace.get("version")
        if not isinstance(version, str) or version not in adopted:
            return frozenset()
        return years & self._identity_years(workspace, entities)

    def applies(self, fact_type: str) -> bool:
        """Whether ``fact_type`` is a per-statement fact this decision labels."""
        from packages.tax.f1099k_box4 import CORES, QUESTION_MARKERS

        return fact_type in self._identity or (self._adopted_package in CORES and fact_type in QUESTION_MARKERS)

    def polishes_box7_loss_page(self) -> bool:
        """Core v125 orders box 7 loss reasons by entry and labels the question."""
        from packages.tax.loader import polishes_box7_loss_reasons

        return self._adopted_package is not None and polishes_box7_loss_reasons(*self._adopted_package)

    def is_line25b_withholding(self, fact_type: str) -> bool:
        return fact_type in self._withholding_entities

    def _facts(self) -> dict[str, Fact]:
        if self._fact_map is None:
            self._fact_map = facts_of(self._state.fact_state)
        return self._fact_map

    def _current_ids(self) -> frozenset[str]:
        if self._current_finding_ids is None:
            from packages.kernel.currency import compute_currency

            self._current_finding_ids = compute_currency(self._state).current_finding_ids
        return self._current_finding_ids

    def _valid_withholding_identity(self, fact_type: str, keys: Mapping[str, str]) -> bool:
        if keys["tax-year"] not in self._withholding_years[fact_type]:
            return False
        for name, kind in self._withholding_entities[fact_type].items():
            entity = self._state.fact_state.entities.get(keys[name])
            if entity is None or entity.status != "current" or entity.entity.get("kind") != kind:
                return False
        return True

    @staticmethod
    def _paired_nodes(node: Any, withholding: str) -> list[Mapping[str, Any]]:
        found: list[Mapping[str, Any]] = []
        if isinstance(node, Mapping):
            if node.get("op") == "require_paired" and node.get("withholding") == withholding:
                found.append(node)
            for value in node.values():
                found.extend(_StatementQuestions._paired_nodes(value, withholding))
        elif isinstance(node, list):
            for item in node:
                found.extend(_StatementQuestions._paired_nodes(item, withholding))
        return found

    @staticmethod
    def _mentions_outside_pair(node: Any, pairing: Mapping[str, Any], fact_type: str) -> bool:
        """Look for another route that could put this fact type in missing."""
        if node is pairing:
            return False
        match node:
            case {"op": "any", "args": [
                {"op": "all", "args": [{"op": "require_closed", "source_set": str(source_set)}, check]},
                {"op": "ref", "name": name},
            ]} if check is pairing and name == fact_type and source_set != fact_type:
                # Both first-arm checks return true or block. The second arm
                # therefore cannot be the source of this DEPENDENCY_ABSENT.
                return False
            case Mapping():
                return any(_StatementQuestions._mentions_outside_pair(value, pairing, fact_type)
                           for value in node.values())
            case list():
                return any(_StatementQuestions._mentions_outside_pair(value, pairing, fact_type)
                           for value in node)
            case _:
                return isinstance(node, str) and node == fact_type

    def _needed(self, need_symbols: frozenset[str]) -> set[str]:
        """Statement entity ids of every sale whose published need is above zero."""
        needed: set[str] = set()
        facts = self._facts()
        for symbol, rows in self._by_symbol.items():
            base, sep, subject = symbol.partition("|")
            if not sep or base not in need_symbols:
                continue
            for row in rows:
                if row.get("disposition") != "published":
                    continue
                finding = self._publications.get(str(row.get("finding_id")))
                value = finding.get("value") if isinstance(finding, Mapping) else None
                if isinstance(value, bool):
                    continue
                try:
                    amount = Decimal(str(value))
                    if not amount.is_finite() or amount <= 0:
                        continue
                except (InvalidOperation, ValueError):
                    continue
                fact = facts.get(subject)
                statement = dict(fact.keys).get("statement") if fact is not None else None
                if statement:
                    needed.add(statement)
        return needed

    def f1099k_targets(self, row: Mapping[str, Any], fact_type: str) -> list[tuple[str, dict[str, str]]] | None:
        from packages.tax.f1099k_box4 import CORES, QUESTION_MARKERS, coverage_issues

        if (self._adopted_package not in CORES or fact_type not in QUESTION_MARKERS
                or row.get("artifact_id") != "tax.us.2025.rule.f1099k-box4-amounts-ready"):
            return None
        if self._f1099k_coverage is None:
            findings = (self._state.findings[fid] for fid in self._current_ids() if fid in self._state.findings)
            self._f1099k_coverage = coverage_issues(findings, self._facts())
        return [
            (fact_id_for(fact_type, keys), dict(keys))
            for marker, _, keys in self._f1099k_coverage
            if marker == QUESTION_MARKERS[fact_type]
        ]

    def targets(self, row: Mapping[str, Any], fact_type: str) -> list[tuple[str, dict[str, str]]] | None:
        """``(fact id, identity keys)`` of each answer the blocked row waits on, or None when it cannot say."""
        from packages.derivation.evaluator import PairedSourceRow, paired_coverage

        coverage_targets = self.f1099k_targets(row, fact_type)
        if coverage_targets is not None:
            return coverage_targets

        names = self._identity.get(fact_type)
        rule = self._rules.get(str(row.get("artifact_id")))
        if row.get("code") != "DEPENDENCY_ABSENT" or names is None or rule is None:
            return None
        nodes = self._paired_nodes(rule, fact_type)
        if len(nodes) != 1:
            return None
        node = nodes[0]
        if node.get("key") != "statement":
            return None
        withholding = self.is_line25b_withholding(fact_type)
        if withholding and (
            row.get("artifact_id") != "tax.us.2025.rule.form1040-line25b"
            or row.get("missing") != [fact_type]
            or self._mentions_outside_pair(rule, node, fact_type)
        ):
            return None
        facts = self._facts()
        # The rows the block read: its input pins, as the evaluator saw them.
        rows_by_name: dict[str, list[PairedSourceRow]] = {}
        paired_types = {fact_type, *node["income"]}
        for pin in row.get("pins") or []:
            if not isinstance(pin, Mapping) or pin.get("role") != "input":
                continue
            pin_id = str(pin.get("id"))
            finding = self._state.findings.get(pin_id)
            fact_id = finding.get("fact_id") if isinstance(finding, Mapping) else None
            fact = facts.get(fact_id) if isinstance(fact_id, str) else None
            if fact is None:
                # A resolved derived publication cannot be a source row in the pairing.
                if withholding and not (pin.get("origin") == "derived" and pin_id in self._publications):
                    return None
                continue
            if withholding and fact.fact_type_id in paired_types and pin_id not in self._current_ids():
                return None
            rows_by_name.setdefault(fact.fact_type_id, []).append(
                PairedSourceRow(finding_id=pin_id, keys=tuple(fact.keys)))
        coverage = paired_coverage(node, rows_by_name)
        if coverage.bad:
            return None
        uncovered = set(coverage.uncovered)
        need = self._needs.get(fact_type)
        if need is not None and uncovered:
            uncovered &= self._needed(need)
        if not uncovered:
            return None
        identities: dict[str, set[tuple[tuple[str, str], ...]]] = {value: set() for value in uncovered}
        for name in node["income"]:
            for source in rows_by_name.get(name, ()):
                keys = dict(source.keys or ())
                statement = keys.get("statement", "")
                if statement not in identities:
                    continue
                if not all(keys.get(key) for key in names):
                    return None
                if withholding and not self._valid_withholding_identity(fact_type, keys):
                    return None
                identities[statement].add(tuple((key, keys[key]) for key in names))
        if any(len(matches) != 1 for matches in identities.values()):
            return None
        return [(fact_id_for(fact_type, identity), dict(identity))
                for matches in identities.values() for identity in matches]

    def label(self, identity: Mapping[str, str]) -> dict[str, str]:
        return _statement_label(identity, self._state)

    def empty_selection_block(
        self, row: Mapping[str, Any],
    ) -> dict[tuple[str, str, str, str], dict[str, Any]]:
        """Name the statements whose current subject results explain an empty block."""
        from packages.tax.loader import box7_loss_reason_group

        group_key = (
            box7_loss_reason_group(*self._adopted_package, str(row.get("artifact_id")))
            if self._adopted_package is not None else None
        )
        if (row.get("disposition") != "blocked" or row.get("code") != "DEPENDENCY_ABSENT"
                or row.get("missing") != []):
            return {}
        rule = self._rules.get(str(row.get("artifact_id")))
        if rule is None or rule.get("schema") not in RULE_V13_SELECTION_SCHEMAS:
            return {}
        wording = rule.get("wording")
        selection = rule.get("selection")
        if not isinstance(wording, str) or not wording.strip() or not isinstance(selection, Mapping):
            return {}
        sources = self._current_sources_by_type()
        active = []
        for path in selection.get("paths") or ():
            try:
                activity = _activity_fact_type_ids(path)
            except PresentationModelError:
                return {}
            if self._unresolved_source_types.intersection(activity):
                return {}
            if any(sources.get(fact_type) for fact_type in activity):
                active.append(path)
        if len(active) > 1:
            return {}
        declaration = active[0] if active else selection.get("default") or {}
        reasons: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for read in declaration.get("reads_subject_results") or ():
            symbol = read["symbol"]
            subject_type = read["subject"]["id"]
            favorable = _favorable_values(declaration, symbol)
            if len(favorable) != 1 or subject_type in self._unresolved_source_types:
                return {}
            for subject in sources.get(subject_type, {}).values():
                results = self._by_symbol.get(f"{symbol}|{subject.fact_id}", ())
                publication = (
                    self._publications.get(str(results[0].get("finding_id")))
                    if len(results) == 1 and results[0].get("disposition") == "published" else None
                )
                value = publication.get("value") if publication is not None else None
                if not isinstance(value, str):
                    return {}
                if value in favorable:
                    continue
                keys = dict(subject.keys)
                broker, statement, year = (keys.get(key, "") for key in ("broker", "statement", "tax-year"))
                if not broker or not statement or year not in self._source_years.get(subject_type, ()):
                    return {}
                label = self._current_label(statement, STATEMENT_BROKER_ENTITIES["statement"])
                if label is None:
                    return {}
                reason: dict[str, Any] = {
                    "sentence": wording, "statementLabel": {"statement": label, "taxYear": year},
                }
                party = self._cohort_party(
                    STATEMENT_BROKER_ENTITIES, "broker", year, label, statement,
                    STATEMENT_BROKER_SALES | {STATEMENT_BROKER_ANCHOR},
                )
                if party is not None and party[0] == broker:
                    reason["statementPayerLabel"] = party[1]
                if group_key is not None:
                    reason["box7LossGroup"] = group_key
                reasons[wording, broker, statement, year] = reason
        return reasons

    def _current_label(self, entity_id: str, kind: str) -> str | None:
        entity = self._state.fact_state.entities.get(entity_id)
        if entity is None or entity.status != "current" or entity.entity.get("kind") != kind:
            return None
        label = entity.entity.get("label")
        return label if isinstance(label, str) and label.strip() and not _UNSAFE_STRING_PATTERN.search(label) else None

    def _current_sources_by_type(self) -> dict[str, dict[str, Fact]]:
        if self._party_sources is None:
            self._party_sources = {}
            facts = self._facts()
            for finding_id in self._current_ids():
                finding = self._state.findings.get(finding_id)
                fact_id = finding.get("fact_id") if finding else None
                if not isinstance(fact_id, str):
                    continue
                fact = facts.get(fact_id)
                if fact is not None:
                    self._party_sources.setdefault(fact.fact_type_id, {})[finding_id] = fact
                else:
                    self._unresolved_source_types.add(fact_id.partition("|")[0])
        return self._party_sources

    def _party_cohorts(
        self, entities: Mapping[str, str], party_key: str, source_types: frozenset[str],
    ) -> dict[tuple[str, str], dict[str, tuple[str, str]]]:
        groups: dict[tuple[str, str], dict[str, set[str]]] = {}
        uncertain_labels: set[str] = set()
        sources = self._current_sources_by_type()
        if source_types & self._unresolved_source_types:
            return {}
        for source_type in source_types:
            for fact in sources.get(source_type, {}).values():
                keys = dict(fact.keys)
                statement = keys.get("statement", "")
                if not statement:
                    return {}
                label = self._current_label(statement, entities["statement"])
                if label is None:
                    continue
                year = keys.get("tax-year")
                if not year:
                    uncertain_labels.add(label)
                    continue
                groups.setdefault((year, label), {}).setdefault(statement, set()).add(keys.get(party_key, ""))
        return {
            key: self._distinct_party_names(peers, entities[party_key])
            for key, peers in groups.items() if len(peers) > 1 and key[1] not in uncertain_labels
        }

    def _distinct_party_names(self, peers: Mapping[str, set[str]], kind: str) -> dict[str, tuple[str, str]]:
        names: dict[str, tuple[str, str]] = {}
        normalized: set[str] = set()
        for statement, parties in peers.items():
            if len(parties) != 1:
                return {}
            party, = parties
            name = self._current_label(party, kind)
            if name is None:
                return {}
            folded = " ".join(name.split()).casefold()
            if folded in normalized:
                return {}
            normalized.add(folded)
            names[statement] = (party, name)
        return names

    def _cohort_party(
        self, entities: Mapping[str, str], party_key: str, year: str, label: str,
        statement: str, sources: frozenset[str],
    ) -> tuple[str, str] | None:
        if any(year not in self._source_years.get(source, ()) for source in sources):
            return None
        kind = entities["statement"]
        if kind not in self._cohorts:
            self._cohorts[kind] = self._party_cohorts(entities, party_key, sources)
        return self._cohorts[kind].get((year, label), {}).get(statement)

    def _party_inputs(self, row: Mapping[str, Any], fact_type: str) -> list[Fact] | None:
        """Establish the pairing's current, versioned source inputs before naming a party."""
        rule_id = row.get("artifact_id")
        if not isinstance(rule_id, str) or row.get("code") != "DEPENDENCY_ABSENT" or row.get("missing") != [fact_type]:
            return None
        rule = self._rules.get(rule_id)
        if rule is None:
            return None
        nodes = self._paired_nodes(rule, fact_type)
        if len(nodes) != 1:
            return None
        node = nodes[0]
        if node.get("key") != "statement" or self._mentions_outside_pair(rule, node, fact_type):
            return None
        pairings = STATEMENT_BROKER_PAIRINGS.get(fact_type)
        income = pairings.get(rule_id) if pairings is not None else STATEMENT_PAYER_INCOME.get(fact_type)
        source_types = node.get("income")
        if not income or not isinstance(source_types, list) or len(source_types) != len(income) or not all(
            isinstance(source, str) for source in source_types
        ) or set(source_types) != income:
            return None
        pins = row.get("pins")
        if self._adopted_package is None or not isinstance(pins, list) or [
            (pin.get("id"), pin.get("version"))
            for pin in pins if isinstance(pin, Mapping) and pin.get("role") == "adoption"
        ] != [self._adopted_package]:
            return None
        expected = {fid: fact for source in source_types for fid, fact in
                    self._current_sources_by_type().get(source, {}).items()}
        covered = self._current_sources_by_type().get(fact_type, {})
        paired_types = {*source_types, fact_type}
        if paired_types & self._unresolved_source_types:
            return None
        seen: set[str] = set()
        for pin in pins:
            if not isinstance(pin, Mapping):
                return None
            if pin.get("role") != "input":
                continue
            fid = pin.get("id")
            version = pin.get("version")
            if not isinstance(fid, str) or not isinstance(version, str) or not version:
                return None
            finding = self._state.findings.get(fid)
            if finding is None:
                publication = self._publications.get(fid)
                if publication is None or version != publication.get("version"):
                    return None
                continue
            fact_id = finding.get("fact_id")
            fact = self._facts().get(fact_id) if isinstance(fact_id, str) else None
            if fact is None:
                return None
            if fact.fact_type_id in paired_types:
                # The ordinary marshal records these sources as SourceFact v1,
                # independently of the asserted finding's schema version.
                if (fid not in expected and fid not in covered) or version != "v1" or pin.get("origin") != "assertion":
                    return None
                seen.add(fid)
        if seen != expected.keys() | covered.keys():
            return None
        return list(expected.values())

    def party_label(
        self, fact_type: str, identity: Mapping[str, str], rows: Sequence[Mapping[str, Any]],
    ) -> str | None:
        """Find a distinguishing recorded name within a same-form, same-year cohort."""
        broker = fact_type in STATEMENT_BROKER_PAIRINGS
        if broker:
            sources = STATEMENT_BROKER_SALES | {STATEMENT_BROKER_ANCHOR}
            entities = STATEMENT_BROKER_ENTITIES
            party_key = "broker"
            years = self._broker_years.get(fact_type, frozenset())
        else:
            sources = STATEMENT_PAYER_INCOME.get(fact_type, frozenset())
            entities = self._withholding_entities.get(fact_type, {})
            party_key = "payer"
            years = self._withholding_years.get(fact_type, frozenset())
        statement, year = identity.get("statement", ""), identity.get("tax-year", "")
        expected_keys = ({"statement"} if broker else set(entities)) | {"tax-year"}
        if not sources or set(identity) != expected_keys or year not in years or not rows:
            return None
        label = self._current_label(statement, entities["statement"])
        if label is None:
            return None
        party = self._cohort_party(entities, party_key, year, label, statement, sources)
        if party is None:
            return None
        party_id, name = party
        if not broker and identity.get(party_key) != party_id:
            return None
        for row in rows:
            inputs = self._party_inputs(row, fact_type)
            if inputs is None:
                return None
            matches = [keys for fact in inputs if (keys := dict(fact.keys)).get("statement") == statement]
            if not matches or any(keys.get("tax-year") != year or keys.get(party_key) != party_id for keys in matches):
                return None
        return name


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


_SALE_FAMILY_PREFIX = "tax.us.2025.f8949.no1099b-"
_SALE_SCHEDULE_D_LINES = {f"{_SALE_FAMILY_PREFIX}st-txn": "3", f"{_SALE_FAMILY_PREFIX}lt-txn": "10"}
# Canonical JSON digests of the adopted Schedule D rules, excluding their
# schema/version and prose metadata. The guard and every other semantic field
# must agree before a later adopted rule can use the same attribution.
_SALE_PAIRING_SIGNATURES = {
    "3": "350f6b2567770f637083e86a935c38ecbd82eb793ae42bc3460b7887bb233e4f",
    "10": "28492acfb2aa2ea132c941b6034746d24d0b3c01d0272ee11415bc2d55f126f7",
}
_SALE_RULE_METADATA = frozenset({"schema", "version", "notes", "description"})
_SALE_ANSWER_SOURCES = {
    f"{source}.{kind}": source for source in _SALE_SCHEDULE_D_LINES
    for kind in ("basis", "proceeds", "adjustment")
}
_SALE_ENTITY_KIND = "tax.us.f8949-sale"
_SALE_IDENTITY = [
    {"name": "sale", "kind": "entity", "entity_kind": _SALE_ENTITY_KIND},
    {"name": "tax-year", "kind": "literal", "values": ["2025"]},
]
_SALE_FIX_CODES = frozenset({"CODE_W_ON_GAIN", "ADJUSTMENT_EXCEEDS_LOSS"})
# The recorded row code was collapsed to DEPENDENCY_INVALID before v11.
# A kept family-validation block is the same row; the constraint code
# still has to be one of the names in missing.
_SALE_FIX_ROW_CODES = frozenset({"DEPENDENCY_INVALID", "FAMILY_VALIDATION_BLOCKED"})
_SALE_MEMBER_VALIDATION = ".member-validation.synthesized"
_SaleQuestionTrace = tuple[str, Mapping[str, Any] | None, str, Mapping[str, Any] | None]


class _SaleQuestions:
    """Name the sales behind already reached Box C/F question leaves (ADR 0089)."""

    def __init__(
        self,
        adopted_package: tuple[str, str] | None,
        state: FindingState,
        current_ids: frozenset[str] | None,
        members: Sequence[Mapping[str, Any]],
        publications: Mapping[str, Mapping[str, Any]],
        publication_act_findings: Mapping[str, Mapping[str, Any]],
    ) -> None:
        self.adopted_package = adopted_package
        self.enabled = (
            adopted_package is not None and adopted_package[0] == "tax.us.2025.package.core-calculations"
            and re.fullmatch(r"v[1-9][0-9]*", adopted_package[1]) is not None
            and int(adopted_package[1][1:]) >= 109 and current_ids is not None
        )
        self.state = state
        self.current_ids = current_ids
        self.members = members
        self.publications = publications
        self.publication_act_findings = publication_act_findings
        self._identities: dict[str, bool] = {}

    def applies(self, fact_type: str) -> bool:
        return self.enabled and fact_type in _SALE_ANSWER_SOURCES

    @cached_property
    def facts(self) -> Mapping[str, Fact]:
        return facts_of(self.state.fact_state)

    def fact(self, fact_id: str, fact_type: str) -> Fact | None:
        fact = self.facts.get(fact_id)
        if fact is None or fact.fact_id != fact_id or fact.fact_type_id != fact_type:
            return None
        keys = dict(fact.keys)
        if (len(fact.keys) != 2 or set(keys) != {"sale", "tax-year"} or not keys["sale"]
                or keys["tax-year"] != "2025"
                or fact_id != fact_id_for(fact_type, (("sale", keys["sale"]), ("tax-year", "2025")))
                or self.sale_entity(keys["sale"]) is None):
            return None
        return fact

    def sale_entity(self, sale: str) -> Mapping[str, Any] | None:
        entity = self.state.fact_state.entities.get(sale)
        if (entity is None or entity.status != "current" or entity.entity.get("id") != sale
                or entity.entity.get("kind") != _SALE_ENTITY_KIND):
            return None
        return entity.entity

    @cached_property
    def current(self) -> dict[str, dict[str, str]] | None:
        """Index complete, unambiguous current identities, including answered peers."""
        if self.current_ids is None or any(
            not self.identity_contract(fact_type)
            for fact_type in _SALE_SCHEDULE_D_LINES.keys() | _SALE_ANSWER_SOURCES.keys()
            if fact_type in self.state.fact_state.fact_types
        ):
            return None
        if self.current_ids != compute_currency(self.state).current_finding_ids:
            return None
        rows: dict[str, dict[str, str]] = {}
        for fid in self.current_ids:
            finding = self.state.findings.get(fid)
            fact_id = finding.get("fact_id") if finding is not None else None
            if not isinstance(fact_id, str) or finding is None or finding.get("id") != fid:
                return None
            fact_type = fact_id.partition("|")[0]
            if fact_type not in _SALE_SCHEDULE_D_LINES and fact_type not in _SALE_ANSWER_SOURCES:
                continue
            records = rows.setdefault(fact_type, {})
            if self.fact(fact_id, fact_type) is None or fact_id in records:
                return None
            records[fact_id] = fid
        return rows

    def identity_contract(self, fact_type: str) -> bool:
        if fact_type not in self._identities:
            declarations = [
                item for member in self.members for item in member.get("fact_types", ())
                if item.get("id") == fact_type
            ]
            effective = self.state.fact_state.fact_types.get(fact_type)
            self._identities[fact_type] = bool(declarations) and effective is not None and all(
                d.get("version") == "v1" and d.get("identity_keys") == _SALE_IDENTITY
                for d in [*declarations, effective]
            )
        return self._identities[fact_type]

    def member(self, member_id: str) -> Mapping[str, Any] | None:
        matches = [member for member in self.members if member.get("id") == member_id]
        return matches[0] if len(matches) == 1 else None

    def family(self, family: str, fact_type: str) -> Mapping[str, Any] | None:
        member = self.member(family)
        if (member is None or member.get("schema") != "source-family.v2" or member.get("version") != "v1"
                or member.get("member_predicate") != {"fact_type": fact_type}):
            return None
        return member

    def pins(self, record: Mapping[str, Any]) -> list[Mapping[str, Any]] | None:
        pins = record.get("pins")
        if self.adopted_package is None or not isinstance(pins, list) or not all(
            isinstance(pin, Mapping) and isinstance(pin.get("role"), str)
            and isinstance(pin.get("id"), str) and isinstance(pin.get("version"), str)
            for pin in pins
        ):
            return None
        adoptions = [pin for pin in pins if pin["role"] == "adoption"]
        package_id, version = self.adopted_package
        if adoptions != [{"role": "adoption", "id": package_id, "version": version}]:
            return None
        return pins

    def pairing(
        self, row: Mapping[str, Any], answer: str, source: str, pins: Sequence[Mapping[str, Any]],
    ) -> set[str] | None:
        from packages.derivation.evaluator import PairedSourceRow, paired_coverage

        line = _SALE_SCHEDULE_D_LINES[source]
        artifact = f"tax.us.2025.rule.schedule-d-line{line}"
        if (row.get("artifact_id") != artifact or row.get("code") != "DEPENDENCY_ABSENT"
                or row.get("missing") != [answer] or answer not in (f"{source}.basis", f"{source}.proceeds")):
            return None
        rule = self.member(artifact)
        if (rule is None or rule.get("schema") not in RULE_REQUIRE_PAIRED_SCHEMAS
                or not isinstance(rule.get("version"), str)
                or re.fullmatch(r"v[1-9][0-9]*", rule["version"]) is None):
            return None
        semantics = {key: value for key, value in rule.items() if key not in _SALE_RULE_METADATA}
        encoded = json.dumps(semantics, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if hashlib.sha256(encoded).hexdigest() != _SALE_PAIRING_SIGNATURES[line]:
            return None
        family = source.removesuffix("-txn")
        source_sets = {
            family: source,
            **{f"{family}-{kind}": f"{source}.{kind}" for kind in ("proceeds", "basis", "adjustment")},
        }
        for source_set, fact_type in source_sets.items():
            if self.family(source_set, fact_type) is None or [
                pin["version"] for pin in pins if pin["role"] == "package" and pin["id"] == source_set
            ] != ["v1"]:
                return None
        pairings = [
            {"op": "require_paired", "key": "sale", "income": [source], "withholding": f"{source}.{kind}"}
            for kind in ("proceeds", "basis")
        ]
        # The guard evaluates these checks directly in order. A matching node
        # inside a conditional arm would not prove that it blocked the row.
        if rule.get("when") != {"op": "all", "args": [
            *({"op": "require_closed", "source_set": name} for name in source_sets), *pairings,
        ]}:
            return None
        nodes = _StatementQuestions._paired_nodes(rule, answer)
        if len(nodes) != 1 or _StatementQuestions._mentions_outside_pair(rule, nodes[0], answer):
            return None

        current = self.current
        current_ids = self.current_ids
        if current is None or current_ids is None:
            return None
        expected = {
            fid: fact_id for ft in (source, answer) for fact_id, fid in current.get(ft, {}).items()
        }
        seen: set[str] = set()
        rows: dict[str, list[PairedSourceRow]] = {source: [], answer: []}
        for pin in pins:
            if pin["role"] != "input":
                continue
            fid = pin["id"]
            finding = self.state.findings.get(fid)
            if finding is None:
                result = self.publications.get(fid)
                if (result is None or result.get("id") != fid or pin.get("origin") != "derived"
                        or pin["version"] != result.get("version") or self.pins(result) is None):
                    return None
                continue
            fact_id = finding.get("fact_id")
            if (fid not in current_ids or finding.get("id") != fid or not isinstance(fact_id, str)
                    or fact_id not in self.facts or pin.get("origin") != "assertion" or pin["version"] != "v1"):
                return None
            if fid in expected:
                fact = self.facts[expected[fid]]
                if fid in seen:
                    return None
                seen.add(fid)
                rows[fact.fact_type_id].append(PairedSourceRow(finding_id=fid, keys=fact.keys))
        if seen != expected.keys():
            return None
        coverage = paired_coverage(nodes[0], rows)
        if coverage.bad:
            return None
        return {
            fact_id for fact_id in current.get(source, {})
            if dict(self.facts[fact_id].keys)["sale"] in coverage.uncovered
        }

    def fixes(
        self, row: Mapping[str, Any], answer: str, source: str, code: str, declared: Mapping[str, Any],
    ) -> set[str] | None:
        from packages.derivation.runner import _content_id

        family_id = source.removesuffix("-txn")
        artifact = family_id + _SALE_MEMBER_VALIDATION
        missing = row.get("missing")
        if (answer != source + ".adjustment" or row.get("artifact_id") != artifact
                or row.get("code") not in _SALE_FIX_ROW_CODES or code not in _SALE_FIX_CODES
                or not isinstance(missing, list) or not all(isinstance(c, str) for c in missing)
                or code not in missing or declared.get("fact_type") != {"id": answer, "version": "v1"}
                or declared.get("schema") != "family-block-explanation.v1"
                or declared.get("family_id") != family_id
                or declared.get("block_code") != code):
            return None
        family = self.family(family_id, source)
        current = self.current
        if family is None or current is None:
            return None
        constraints = {
            c["id"]: c["block_code"] for c in family.get("member_constraints", ())
            if isinstance(c, Mapping) and isinstance(c.get("id"), str) and isinstance(c.get("block_code"), str)
        }
        if not set(missing).issubset(constraints.values()):
            return None
        source_ids = current.get(source, {})
        seen: set[str] = set()
        observed_codes: set[str] = set()
        targets: set[str] = set()
        prefix = artifact + "."
        for fid, result in self.publications.items():
            symbol = result.get("symbol")
            if not isinstance(symbol, str) or not symbol.startswith(prefix):
                continue
            fact_id = symbol.removeprefix(prefix)
            value = result.get("value")
            pins = self.pins(result)
            if (fact_id in seen or fact_id not in source_ids or result.get("id") != fid
                    or self.publication_act_findings.get(fid) != result
                    or result.get("schema") != "derived-finding.v2" or result.get("version") != "v2"
                    or not isinstance(value, Mapping) or value.get("member_fact_id") != fact_id or pins is None
                    or [pin for pin in pins if pin["role"] == "package"]
                    != [{"role": "package", "id": family_id, "version": "v1"}]):
                return None
            source_id = source_ids[fact_id]
            if [pin for pin in pins if pin["role"] == "input"] != [
                {"role": "input", "id": source_id, "version": "v1", "origin": "assertion"},
            ]:
                return None
            violations = value.get("violations")
            if not isinstance(violations, list) or not all(
                isinstance(v, Mapping) and isinstance(v.get("constraint_id"), str)
                and isinstance(v.get("block_code"), str) and constraints.get(v["constraint_id"]) == v["block_code"]
                for v in violations
            ):
                return None
            # The witness id commits to the violation payload as well as the
            # member identity, source pin and family declaration.
            if fid != _content_id("derived-finding.v2:", {
                "member_fact_id": fact_id,
                "member_value_pin": {"id": source_id, "version": "v1"},
                "declaration": {"id": family_id, "version": "v1"},
                "violations": violations,
            }):
                return None
            seen.add(fact_id)
            codes = {v["block_code"] for v in violations}
            observed_codes.update(codes)
            if code in codes:
                targets.add(fact_id)
        if seen != source_ids.keys() or observed_codes != set(missing):
            return None
        return targets

    def targets(self, trace: _SaleQuestionTrace, sentence: str) -> set[str] | None:
        answer, row, leaf, declared = trace
        if row is None or row.get("disposition") != "blocked":
            return None
        question = [
            member for member in self.members
            if str(member.get("schema", "")).startswith("input-question.")
            and isinstance(member.get("fact_type"), Mapping) and member["fact_type"].get("id") == answer
        ]
        source = _SALE_ANSWER_SOURCES[answer]
        if (len(question) != 1 or question[0].get("schema") != "input-question.v1"
                or question[0]["fact_type"] != {"id": answer, "version": "v1"}
                or question[0].get("question") != sentence
                or not self.identity_contract(answer) or not self.identity_contract(source)):
            return None
        pins = self.pins(row)
        if pins is None:
            return None
        if declared is not None:
            return self.fixes(row, answer, source, leaf, declared)
        if leaf == answer:
            return self.pairing(row, answer, source, pins)
        return None

    @cached_property
    def labels(self) -> dict[str, str | None]:
        if self.current is None:
            return {}
        labels: dict[str, str | None] = {}
        for source in _SALE_SCHEDULE_D_LINES:
            facts = self.current.get(source, {})
            if facts and not self.identity_contract(source):
                return {}
            for fact_id in facts:
                keys = dict(self.facts[fact_id].keys)
                sale = keys["sale"]
                entity = self.sale_entity(sale)
                if sale in labels or entity is None:
                    return {}
                label = entity.get("label")
                # Even a label unusable for display can collide with a peer.
                labels[sale] = label if isinstance(label, str) and has_sale_label_text(label) else None
        return labels

    def reasons(
        self, traces: Iterable[_SaleQuestionTrace], questions: Mapping[str, str], other_sentences: set[str],
    ) -> dict[str, list[dict[str, Any]]]:
        if not self.enabled:
            return {}
        labels = self.labels
        if len(labels) < 2:
            return {}
        normalized = Counter(sale_label_key(label) for label in labels.values() if label is not None)
        matched: dict[str, set[str]] = {}
        unresolved = set(other_sentences)
        for trace in traces:
            sentence = questions.get(trace[0])
            if not sentence or sentence in unresolved:
                continue
            targets = self.targets(trace, sentence)
            if targets:
                matched.setdefault(sentence, set()).update(targets)
            else:
                unresolved.add(sentence)
        out: dict[str, list[dict[str, Any]]] = {}
        for sentence, targets in matched.items():
            if sentence in unresolved:
                continue
            names = []
            for target in targets:
                sale = dict(self.facts[target].keys)["sale"]
                label = labels.get(sale)
                if (label is None or label == sale or _UNSAFE_STRING_PATTERN.search(label)
                        or normalized[sale_label_key(label)] != 1):
                    break
                names.append((label, target))
            else:
                out[sentence] = [{"sentence": sentence, "saleLabel": label} for label, _ in sorted(names)]
        return out


def _closure_question_reasons(
    row: Mapping[str, Any],
    *,
    resolved_members: Sequence[Mapping[str, Any]],
    by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
    question_refs_out: list[dict[str, Any]] | None = None,
    question_refs_by_family: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    question_refs_by_fact_type: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    symbol_fact_types: Mapping[str, str] | None = None,
    later_any_arm_refs: bool = False,
    refusal_sentence: str | None = None,
    refusal_token: str | None = None,
    constraint_meanings: Mapping[str, str] | None = None,
    partial_family: str | None = None,
    partial_leaf: str | None = None,
    partial_explanation: str | None = None,
    roster_members: _RosterMembers | None = None,
    member_violation_targets: Mapping[tuple[str, str], set[str]] | None = None,
    collision_sentence: str | None = None,
    collision_category_labels: Mapping[str, str] | None = None,
    statement_questions: _StatementQuestions | None = None,
    answer_explanations: Mapping[str, str] | None = None,
    answer_sentences_out: set[str] | None = None,
    withholding_reasons_out: dict[str, list[dict[str, Any]]] | None = None,
    sale_questions: _SaleQuestions | None = None,
    sale_reasons_out: dict[str, list[dict[str, Any]]] | None = None,
    labels_selection_blocks: bool = False,
) -> list[dict[str, Any]]:
    """The declared question for every cause a blocked line waits on and a filer can answer.

    Walks the line's ``missing`` symbols through blocked rows to the roots. A
    ``SOURCE_SET_UNCLOSED`` root's ``missing`` entries are family ids, and each
    family's closure mapping declares its ``closure_question``. A
    ``DEPENDENCY_ABSENT`` root whose missing symbol has no blocked row of its
    own is a fact the filer has not supplied, and an ``input-question`` member
    pinning that fact type declares what to enter. Every sentence is copied
    verbatim, never composed here and never replaced by a family title, claim,
    fact title or id. Nothing is attached unless every root the line reaches is
    one of those with a declared question. By default, a mixed walk stays
    silent because a reason hides the generic blocked text. One narrowly
    scoped mixed trace may name its declared closure question beside the
    field's existing blocked explanation when the only unexplained leaf is
    the exact unresolved fact leaf. The distinct sentences are returned sorted as
    strings for a fully explained walk.

    ``symbol_fact_types`` maps a package input-binding symbol (for example
    ``filing_status``) to the fact type it binds, so a missing binding symbol
    reaches the question declared for that fact type. A symbol it does not
    name is looked up as given.

    ``later_any_arm_refs``, from core v76, lets one blocked row name a family
    id and a later-arm ref together. A count that blocks inside ``any`` keeps
    the row's ``SOURCE_SET_UNCLOSED`` code and appends that ref. A ref that is
    itself an input question is asked beside the closure. A ref that has no
    question does not hide the closure. Off, the walk is the one this
    function had.

    ``refusal_sentence`` and ``constraint_meanings`` are passed only when
    the adopted package names the covered-flag refusal. The refusal token
    then shows that sentence, and a constraint code that would otherwise
    leave the page blank shows the meaning its family declared. Both stay
    unset for every earlier package.

    ``roster_members`` (ADR 0087) lets the walk follow a roster member's
    subject key that a count names. The walk continues to that member's own
    blocked rows and walks their missing names. A name the member has no row
    for, published by a per-subject rule, is that rule's subject fact, which
    the member has not supplied. A fact individuated on the member is asked
    with the member's recorded label as ``memberLabel``, one reason per
    member and question; a label shared within the member's kind adds
    ``memberOrdinal``, its place in entry order (ADR 0090). A member key
    with no blocked rows, or no single recorded label, leaves the line
    without a sentence, as before.

    ``statement_questions`` (ADR 0089) names the statements a per-statement
    Form 1099-B question asks about. Each blocked row that named the
    question's fact type bare is kept; the one sentence becomes one reason
    per statement with ``statementLabel``. If any such row cannot say which
    statements, or a statement has no recorded label, the sentence stays
    unlabelled, as before.
    """
    questions: dict[str, str] = {}
    input_questions: dict[str, str] = {}
    from packages.tax.sale_recording import is_sale_flag_producer, sale_flag_question

    family_block_explanations: dict[tuple[str, str], Mapping[str, Any]] = {}
    for member in resolved_members:
        schema = str(member.get("schema", ""))
        question = member.get("closure_question")
        family = member.get("family")
        if (schema == "source-closure-mapping.v4"
                and isinstance(question, str) and question.strip()):
            for family_row in member.get("families") or []:
                listed = family_row.get("family") if isinstance(family_row, Mapping) else None
                if isinstance(listed, Mapping) and listed.get("id"):
                    questions[str(listed.get("id"))] = question
            continue
        if (schema.startswith("source-closure-mapping.")
                and isinstance(question, str) and question.strip() and isinstance(family, Mapping)):
            questions[str(family.get("id"))] = question
        asked = member.get("question")
        fact_type = member.get("fact_type")
        if (schema.startswith("input-question.")
                and isinstance(asked, str) and asked.strip() and isinstance(fact_type, Mapping)):
            target_type = str(fact_type.get("id"))
            producer = {key: member.get(key) for key in ("schema", "id", "version")}
            lookup = str(member["id"]) if is_sale_flag_producer(target_type, producer) else target_type
            input_questions[lookup] = asked
        if (schema.startswith("family-block-explanation.")
                and isinstance(member.get("family_id"), str)
                and isinstance(member.get("block_code"), str)
                and isinstance(member.get("explanation"), str)):
            family_block_explanations[(member["family_id"], member["block_code"])] = member

    families: set[str] = set()
    facts: set[str] = set()
    fact_targets: set[tuple[str, str]] = set()
    unbound_fact_types: set[str] = set()
    extras: set[str] = set()
    unexplained_leaves: set[str] = set()
    unexplained_shapes: set[str] = set()
    # (missing fact type, member subject keys): one entry per member, not per label.
    member_facts: set[tuple[str, str]] = set()
    meanings = constraint_meanings or {}

    # Resolved members by id, with each member's own constraint meanings
    # computed at most once, so ``meaning_for`` does not rescan every member.
    members_by_id: dict[str, list[Mapping[str, Any]]] = {}
    derived_row_reads: dict[tuple[str, str], str] = {}
    for member in resolved_members:
        members_by_id.setdefault(str(member.get("id")), []).append(member)
        if member.get("schema") in ATTACHMENT_DERIVED_POSITIVE_ROW_SCHEMAS:
            for item in member["itemizations"]:
                for row_set in item["row_sets"]:
                    spec = row_set["rows"]
                    if spec["op"] == "collect_subject_results":
                        derived_row_reads[(row_set["subtotal_symbol"], spec["subject"]["id"])] = spec["symbol"]
    owned_meanings: dict[int, Mapping[str, str]] = {}

    def derived_subject_blocks(current: Mapping[str, Any], key: str) -> list[Mapping[str, Any]] | None:
        """A subtotal names a subject whose publisher was blocked, absent or ambiguous."""
        subject, separator, _identity = key.partition("|")
        if not derived_row_reads or not separator:
            return None
        for member in members_by_id.get(str(current.get("artifact_id")), ()):
            subtotal = member.get("publishes")
            if not isinstance(subtotal, str):
                continue
            symbol = derived_row_reads.get((subtotal, subject))
            if symbol is not None:
                return [item for item in by_symbol.get(f"{symbol}|{key}", ())
                        if item.get("disposition") == "blocked"]
        return None

    question_target_ids = {
        fact_type: {
            str(reference.get("targetFactId"))
            for reference in references
            if isinstance(reference.get("targetFactId"), str)
        }
        for fact_type, references in (question_refs_by_fact_type or {}).items()
    }

    # Blocked rows by id that named a per-statement fact type bare (ADR 0089).
    paired_rows: dict[int, Mapping[str, Any]] = {}

    def add_answer_explanation(key: str, fact_type: str) -> None:
        if not answer_explanations:
            return
        if not key.startswith(fact_type + "|"):
            # A bare type can refer to another fact, including an unanswered
            # statement selected by ADR 0089. Use only a single known target
            # of an ordinary type-level question.
            if (statement_questions is not None and statement_questions.applies(fact_type)
                    and not statement_questions.is_line25b_withholding(fact_type)):
                return
            targets = question_target_ids.get(fact_type, set())
            if len(targets) != 1 or fact_type not in answer_explanations:
                return
            key = next(iter(targets))
        sentence = answer_explanations.get(key)
        if sentence:
            frames[-1].answer_sentences.add(sentence)

    def record_input_fact(
        key: str, bound: str, current: Mapping[str, Any] | None = None, *, fixing: bool = False,
    ) -> bool:
        """Record a declared question while retaining any exact answer target."""
        if bound in input_questions:
            add_answer_explanation(key, bound)
            frames[-1].facts.add(bound)
            if sale_questions is not None and sale_questions.applies(bound) and not fixing:
                frames[-1].sale_traces[bound, id(current), key] = (bound, current, key, None)
            if statement_questions is not None and statement_questions.applies(bound):
                if current is not None and key == bound:
                    paired_rows[id(current)] = current
                    frames[-1].paired.add((bound, id(current)))
                    for target, _ in statement_questions.f1099k_targets(current, bound) or ():
                        if target in question_target_ids.get(bound, set()):
                            frames[-1].fact_targets.add((bound, target))
                else:
                    frames[-1].unattributed.add(bound)
            if key in question_target_ids.get(bound, set()):
                frames[-1].fact_targets.add((bound, key))
            elif key == bound or not key.startswith(bound + "|"):
                # A package binding symbol names only a type. It is safe to
                # attach a group later only if that type has one target.
                frames[-1].unbound_fact_types.add(bound)
            return True
        # Some rules record the canonical fact id directly in `missing`
        # instead of a package binding symbol. Recover its type only from the
        # exact known type prefix, then keep the complete fact id for linking.
        for fact_type in sorted(input_questions, key=len, reverse=True):
            if key.startswith(fact_type + "|"):
                add_answer_explanation(key, fact_type)
                frames[-1].facts.add(fact_type)
                if sale_questions is not None and sale_questions.applies(fact_type):
                    frames[-1].sale_traces[fact_type, id(None), key] = (fact_type, None, key, None)
                if statement_questions is not None and statement_questions.applies(fact_type):
                    frames[-1].unattributed.add(fact_type)
                if key in question_target_ids.get(fact_type, set()):
                    frames[-1].fact_targets.add((fact_type, key))
                return True
        return False

    def owned_by(member: Mapping[str, Any]) -> Mapping[str, str]:
        found = owned_meanings.get(id(member))
        if found is None:
            found = _constraint_meanings([member])
            owned_meanings[id(member)] = found
        return found

    def meaning_for(current: Mapping[str, Any], key: str) -> str | None:
        """The blocking family's own wording when this row is its validation.

        The same block code is declared on more than one family. The global
        map keeps the first meaning it saw, which can be a covered sale's
        long sentence. A noncovered sale's validation row names its family,
        and that family's meaning is the one the page shows.
        """
        artifact = str(current.get("artifact_id") or "")
        marker = ".member-validation.synthesized"
        if artifact.endswith(marker):
            family_id = artifact[: -len(marker)]
            for member in members_by_id.get(family_id, ()):
                owned = owned_by(member)
                if key in owned:
                    return owned[key]
        return meanings.get(key)

    # The walk memo. A walk of one blocked row is a function of the row and of
    # ``seen`` only through the keys it examines: a key in ``seen`` is skipped,
    # any other is explored. Every walk records, in a frame, what it adds to
    # the three result sets, which keys it examined, and which of those it
    # skipped as already seen. A walk that returned True and skipped nothing
    # it was handed (no hit in its incoming ``seen``) gives the same answer
    # and the same additions under any other ``seen`` that holds none of the
    # keys it examined, so shared rows are walked once. A False walk ends the
    # whole closure, so it is never reused. The memo lives only for this call.
    root = _WalkFrame(
        families, facts, extras, fact_targets, unbound_fact_types,
        member_facts=member_facts,
    )
    frames: list[_WalkFrame] = [root]
    memo: dict[tuple[str, int], _WalkFrame] = {}

    def memoized(name: str, walk: Callable[[Mapping[str, Any], frozenset[str]], bool]) -> Callable[[Mapping[str, Any], frozenset[str]], bool]:
        def run(current: Mapping[str, Any], seen: frozenset[str]) -> bool:
            slot = (name, id(current))
            known = memo.get(slot)
            if known is not None and seen.isdisjoint(known.examined):
                frames[-1].absorb(known)
                return True
            frame = _WalkFrame()
            frames.append(frame)
            try:
                if labels_selection_blocks and statement_questions is not None:
                    frame.selection_reasons.update(statement_questions.empty_selection_block(current))
                result = bool(frame.selection_reasons) or walk(current, seen)
            finally:
                frames.pop()
            frames[-1].absorb(frame)
            if result and frame.hits.isdisjoint(seen):
                memo[slot] = frame
            return result
        return run

    def exclusivity_pair_sentence(family_id: str, excl_id: str) -> str | None:
        """Return a plain pair-specific collision sentence when both families carry labels."""
        if not collision_category_labels or family_id not in collision_category_labels:
            return None
        for member in members_by_id.get(family_id, ()):
            for excl in member.get("identity_exclusivity") or ():
                if isinstance(excl, Mapping) and excl.get("id") == excl_id:
                    incomp = excl.get("incompatible_family")
                    counterpart_id = str(incomp.get("id")) if isinstance(incomp, Mapping) else ""
                    if counterpart_id in collision_category_labels:
                        first, second = sorted((
                            collision_category_labels[family_id],
                            collision_category_labels[counterpart_id],
                        ))
                        return (
                            f"The same sale was entered as both {first} and {second}; "
                            "keep this sale in only one category and remove the duplicate entry."
                        )
        return None

    def explain_exclusivity(current: Mapping[str, Any], family_id: str, key: str) -> bool:
        """Explain collision tokens only when IDENTITY_EXCLUSIVITY_COLLISION is present."""
        missing_tokens = current.get("missing") or ()
        if not collision_sentence or "IDENTITY_EXCLUSIVITY_COLLISION" not in missing_tokens:
            return False
        if key == "IDENTITY_EXCLUSIVITY_COLLISION":
            excl_keys = [
                str(item).removeprefix("identity_exclusivity:")
                for item in missing_tokens
                if str(item).startswith("identity_exclusivity:")
            ]
            if not excl_keys or any(
                exclusivity_pair_sentence(family_id, eid) is None for eid in excl_keys
            ):
                frames[-1].extras.add(collision_sentence)
            return True
        if key.startswith("identity_exclusivity:"):
            pair_sentence = exclusivity_pair_sentence(
                family_id, key.removeprefix("identity_exclusivity:")
            )
            frames[-1].extras.add(pair_sentence if pair_sentence is not None else collision_sentence)
            return True
        return False

    def explain(current: Mapping[str, Any], key: str) -> bool:
        artifact = str(current.get("artifact_id") or "")
        marker = ".member-validation.synthesized"
        if artifact.endswith(marker):
            family_id = artifact[: -len(marker)]
            if explain_exclusivity(current, family_id, key):
                return True
            declared = family_block_explanations.get((family_id, key))
            if declared is not None:
                frames[-1].extras.add(str(declared["explanation"]))
                fix_ft = declared.get("fact_type")
                if isinstance(fix_ft, Mapping) and isinstance(fix_ft.get("id"), str):
                    fix_ft_id = str(fix_ft["id"])
                    flag_question = sale_flag_question(fix_ft_id) if key == "BOX_1G_AMOUNT_WITHOUT_FLAG" else None
                    lookup = flag_question if flag_question in input_questions else fix_ft_id
                    if sale_questions is not None and sale_questions.applies(fix_ft_id):
                        frames[-1].sale_traces[fix_ft_id, id(current), key] = (fix_ft_id, current, key, declared)
                    matched_target = False
                    for member_fact_id in sorted((member_violation_targets or {}).get((family_id, key), ())):
                        if "|" in member_fact_id:
                            candidate_id = f"{fix_ft_id}|{member_fact_id.partition('|')[2]}"
                            if candidate_id in question_target_ids.get(lookup, set()):
                                record_input_fact(candidate_id, lookup, fixing=True)
                                matched_target = True
                    if not matched_target:
                        record_input_fact(lookup, lookup, fixing=True)
                return True
        sentence = meaning_for(current, key)
        if sentence:
            frames[-1].extras.add(sentence)
            return True
        if refusal_sentence and refusal_token and key == refusal_token:
            frames[-1].extras.add(refusal_sentence)
            return True
        return False

    def reach_mixed(current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        missing = current.get("missing")
        if not isinstance(missing, list) or not missing:
            if partial_family is not None:
                unexplained_shapes.add("missing-list-unavailable")
            return False
        frame = frames[-1]
        all_explained = True
        for entry in missing:
            key = str(entry)
            frame.examined.add(key)
            if key in seen:
                frame.hits.add(key)
                if partial_family is not None:
                    unexplained_shapes.add("dependency-cycle")
                    all_explained = False
                continue
            if key in questions:
                frame.families.add(key)
                continue
            if explain(current, key):
                continue
            subject_blocks = derived_subject_blocks(current, key)
            blocked = (
                subject_blocks if subject_blocks is not None
                else [r for r in by_symbol.get(key, []) if r.get("disposition") == "blocked"]
            )
            if blocked:
                for blocked_row in blocked:
                    if not walk_mixed(blocked_row, seen | {key}):
                        if partial_family is None:
                            return False
                        all_explained = False
                continue
            bound = (symbol_fact_types or {}).get(key, key)
            if subject_blocks is None and record_input_fact(key, bound, current):
                continue
            if current.get("code") != "SOURCE_SET_UNCLOSED" and follow_member(current, key, seen):
                continue
            # The later arm of a blocked count is recorded on this same
            # SOURCE_SET_UNCLOSED row. When that ref is not itself a question,
            # the family question is still the filer's answer.
            if current.get("code") == "SOURCE_SET_UNCLOSED":
                continue
            if partial_family is None:
                return False
            unexplained_leaves.add(key)
            all_explained = False
        return all_explained

    def reach_plain(current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        frame = frames[-1]
        if current.get("code") == "SOURCE_SET_UNCLOSED":
            missing = current.get("missing")
            if not isinstance(missing, list) or not missing:
                return False
            frame.families.update(str(family) for family in missing)
            return True
        missing = current.get("missing")
        if not isinstance(missing, list) or not missing:
            return False
        for symbol in missing:
            key = str(symbol)
            frame.examined.add(key)
            if key in seen:
                frame.hits.add(key)
                continue
            if explain(current, key):
                continue
            subject_blocks = derived_subject_blocks(current, key)
            blocked = (
                subject_blocks if subject_blocks is not None
                else [r for r in by_symbol.get(key, []) if r.get("disposition") == "blocked"]
            )
            if not blocked:
                bound = (symbol_fact_types or {}).get(key, key)
                if (subject_blocks is None and current.get("code") == "DEPENDENCY_ABSENT"
                        and record_input_fact(key, bound, current)):
                    continue
                if current.get("code") != "SOURCE_SET_UNCLOSED" and follow_member(current, key, seen):
                    continue
                return False
            if not all(walk_plain(r, seen | {key}) for r in blocked):
                return False
        return True

    def follow_member(current: Mapping[str, Any], key: str, seen: frozenset[str]) -> bool:
        """ADR 0087: walk a named roster member's own blocked rows; False when there are none."""
        if roster_members is None or "|" not in key:
            return False
        subject_type, _, keys = key.partition("|")
        if "|" in keys or roster_members.label(keys) is None:
            return False
        rows = [r for symbol in roster_members.reads(current.get("artifact_id"), subject_type)
                for r in by_symbol.get(f"{symbol}|{key}", []) if r.get("disposition") == "blocked"]
        return bool(rows) and all(walk_member(r, seen | {key}) for r in rows)

    def reach_member(current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        """One of a member's own blocked rows, recorded under ``<symbol>|<subject fact id>``."""
        assert roster_members is not None
        missing = current.get("missing")
        keys = str(current.get("symbol") or "").rpartition("|")[2]
        label = roster_members.label(keys) if "=" in keys else None
        if not isinstance(missing, list) or not missing or label is None:
            return False
        frame = frames[-1]
        for entry in missing:
            key = str(entry)
            frame.examined.add(key)
            if key in seen:
                frame.hits.add(key)
                continue
            if explain(current, key):
                continue
            subjects = roster_members.subjects(key)
            if subjects:
                own = [r for subject in subjects for r in by_symbol.get(f"{key}|{subject}|{keys}", [])]
                blocked = [r for r in own if r.get("disposition") == "blocked"]
                if blocked:
                    if not all(walk_member(r, seen | {key}) for r in blocked):
                        return False
                    continue
                # No row of the member's own: the one subject fact it needs is absent.
                if (own or len(subjects) != 1 or current.get("code") != "DEPENDENCY_ABSENT"
                        or subjects[0] not in input_questions
                        or not roster_members.keyed_on_member(subjects[0], keys)):
                    return False
                frame.member_facts.add((subjects[0], keys))
                continue
            blocked = [r for r in by_symbol.get(key, []) if r.get("disposition") == "blocked"]
            if blocked:
                if not all(reach(r, seen | {key}) for r in blocked):
                    return False
                continue
            if current.get("code") != "DEPENDENCY_ABSENT" or key not in input_questions:
                return False
            if roster_members.keyed_on_member(key, keys):
                frame.member_facts.add((key, keys))
            else:
                frame.facts.add(key)
                if sale_questions is not None and sale_questions.applies(key):
                    frame.sale_traces[key, id(None), key] = (key, None, key, None)
                if statement_questions is not None and statement_questions.applies(key):
                    frame.unattributed.add(key)
        return True

    walk_mixed = memoized("mixed", reach_mixed)
    walk_plain = memoized("plain", reach_plain)
    walk_member = memoized("member", reach_member)

    def reach(current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        if later_any_arm_refs:
            return walk_mixed(current, seen)
        return walk_plain(current, seen)

    all_roots_explained = reach(row, frozenset())
    valid_questions = not any(family not in questions for family in families)
    if all_roots_explained and (families or facts or extras or member_facts) and valid_questions:
        sentences = (
            {questions[family] for family in families}
            | {input_questions[fact] for fact in facts}
            | extras
        )
        labelled = _statement_reasons(
            root, paired_rows, statement_questions, input_questions,
            other_sentences={questions[family] for family in families} | extras,
            withholding_reasons_out=withholding_reasons_out,
        )
        if sale_questions is not None and root.sale_traces and sale_reasons_out is not None:
            traced_types = {trace[0] for trace in root.sale_traces.values()}
            other_sentences = (
                {questions[family] for family in families} | extras | set(labelled) | set(withholding_reasons_out or ())
                | {input_questions[fact] for fact in facts - traced_types}
                | {input_questions[fact] for fact, _ in member_facts}
            )
            sale_reasons_out.update(
                sale_questions.reasons(root.sale_traces.values(), input_questions, other_sentences),
            )
        reasons = []
        for text in sorted(sentences):
            reasons.extend(labelled.get(text) or [{"sentence": text}])
        # One reason per member and question (ADR 0087), keyed by the member's
        # subject keys, never by its label: two members may carry the same
        # recorded label, and each is missing its own answer. A shared label
        # within the member's kind carries the member's place in entry order
        # (ADR 0090). Kind separates equal ordinals. When the line has no
        # ordinals, retain the original label, sentence, and subject-key order.
        member_reasons: set[tuple[str, str, int, str, str]] = set()
        for fact, keys in member_facts:
            if roster_members is None:
                continue
            label = roster_members.reason_label(keys)
            if label is not None:
                member_reasons.add((*label, input_questions[fact], keys))
        if any(ordinal for _, _, ordinal, _, _ in member_reasons):
            ordered_members = sorted(member_reasons)
        else:
            ordered_members = sorted(member_reasons, key=lambda reason: (reason[0], reason[3], reason[4]))
        for member_label, _kind, ordinal, member_sentence, _keys in ordered_members:
            member_reason: dict[str, Any] = {"sentence": member_sentence, "memberLabel": member_label}
            if ordinal:
                member_reason["memberOrdinal"] = ordinal
            reasons.append(member_reason)
    elif (
        partial_family is not None
        and partial_family in questions
        and families == {partial_family}
        and not facts
        and not extras
        and not member_facts
        and partial_leaf is not None
        and unexplained_leaves == {partial_leaf}
        and not unexplained_shapes
        and isinstance(partial_explanation, str)
        and partial_explanation
    ):
        question = questions[partial_family]
        reasons = [{"sentence": question}]
        if partial_explanation != question:
            reasons.append({"sentence": partial_explanation})
    else:
        reasons = []
    if (
        refusal_sentence
        and refusal_token
        and _missing_mentions(row, by_symbol, refusal_token)
        and not any(reason.get("sentence") == refusal_sentence and "memberLabel" not in reason
                    for reason in reasons)
    ):
        reasons = [{"sentence": refusal_sentence}, *reasons]
    adds_selection_reasons = all_roots_explained and valid_questions and bool(root.selection_reasons)
    # The newly explained empty block previously stopped this walk. Other
    # question sentences can now be read as reasons, with their existing
    # question groups and line links preserved.
    if question_refs_out is not None and reasons and not adds_selection_reasons:
        reason_indices: dict[str, list[int]] = {}
        for index, reason in enumerate(reasons):
            sentence = reason.get("sentence")
            # A member's question (ADR 0087) is explanation only; it links no group.
            if isinstance(sentence, str) and "memberLabel" not in reason:
                reason_indices.setdefault(sentence, []).append(index)
        for family in sorted(families):
            question = questions.get(family)
            if question is None or question not in reason_indices:
                continue
            references = (question_refs_by_family or {}).get(family, ())
            target_ids = {
                str(reference.get("targetFactId"))
                for reference in references
                if isinstance(reference.get("targetFactId"), str)
            }
            # The family id does not identify a closure fact when several
            # horizon targets are present. Do not link every scope from a
            # type-level family trace unless its answer target is unique.
            if len(target_ids) != 1:
                continue
            for reference in references:
                if reference.get("question") == question:
                    question_refs_out.append({
                        "groupId": reference["groupId"],
                        "question": question,
                        "reasonIndices": reason_indices[question],
                        "scope": reference["scope"],
                    })
        for fact_type in sorted(facts):
            question = input_questions.get(fact_type)
            if question is None or question not in reason_indices:
                continue
            references = (question_refs_by_fact_type or {}).get(fact_type, ())
            exact_targets = {
                target_id for target_type, target_id in fact_targets
                if target_type == fact_type
            }
            if fact_type in unbound_fact_types:
                available_targets = {
                    str(reference.get("targetFactId"))
                    for reference in references
                    if isinstance(reference.get("targetFactId"), str)
                }
                if len(available_targets) == 1:
                    exact_targets |= available_targets
            for reference in references:
                if reference.get("targetFactId") not in exact_targets:
                    continue
                if reference.get("question") == question:
                    question_refs_out.append({
                        "groupId": reference["groupId"],
                        "question": question,
                        "reasonIndices": reason_indices[question],
                        "scope": reference["scope"],
                    })
    if answer_sentences_out is not None and all_roots_explained and valid_questions:
        answer_sentences_out.update(root.answer_sentences)
    if adds_selection_reasons:
        reasons.extend(reason for _, reason in sorted(
            root.selection_reasons.items(),
            key=_selection_reason_order(statement_questions),
        ))
    return reasons


def _selection_reason_order(
    statement_questions: _StatementQuestions | None,
) -> Callable[[tuple[tuple[str, str, str, str], dict[str, Any]]], tuple[Any, ...]]:
    """Label order through v124. From v125, workspace entry order of the statement."""
    if statement_questions is None or not statement_questions.polishes_box7_loss_page():
        return lambda item: (item[1]["statementLabel"]["statement"], item[0][1:], item[0][0])
    entities = statement_questions._state.fact_state.entities
    order = {entity_id: index for index, entity_id in enumerate(entities)}
    missing = len(order)

    def by_entry(item: tuple[tuple[str, str, str, str], dict[str, Any]]) -> tuple[Any, ...]:
        wording, broker, statement, year = item[0]
        return (order.get(statement, missing), statement, broker, year, wording)

    return by_entry


_BOX7_LOSS_QUESTION = "tax.us.2025.f1099b.statement-box7-loss-not-allowed"


def _statement_reasons(
    root: "_WalkFrame",
    paired_rows: Mapping[int, Mapping[str, Any]],
    statement_questions: _StatementQuestions | None,
    input_questions: Mapping[str, str],
    *,
    other_sentences: set[str],
    withholding_reasons_out: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """ADR 0089: one reason per statement for each per-statement question the walk reached.

    A question is labelled only when every blocked row that named it bare
    says which statements it waits on, it was reached no other way, its
    sentence is not also another cause's, and every statement has a current
    recorded label. Identity is the fact id; two statements with one label
    give two reasons. Sorted by label, then fact id.

    From core v125, for the box 7 loss question only, a paired row that
    cannot name statements is skipped when another row of that fact type
    can. If none can, the sentence stays unlabelled.
    """
    out: dict[str, list[dict[str, Any]]] = {}
    if statement_questions is None:
        return out
    rows_by_type: dict[str, list[Mapping[str, Any]]] = {}
    for fact_type, row_id in sorted(root.paired):
        rows_by_type.setdefault(fact_type, []).append(paired_rows[row_id])
    for fact_type, rows in sorted(rows_by_type.items()):
        withholding = statement_questions.is_line25b_withholding(fact_type)
        if withholding and withholding_reasons_out is None:
            continue
        sentence = input_questions.get(fact_type)
        if (sentence is None or fact_type in root.unattributed or fact_type not in root.facts
                or sentence in other_sentences
                or sum(1 for other, text in input_questions.items()
                       if text == sentence and other in root.facts) != 1):
            continue
        targets: dict[str, dict[str, str]] = {}
        origins: dict[str, list[Mapping[str, Any]]] = {}
        skip_unnamed_box7 = (
            fact_type == _BOX7_LOSS_QUESTION and statement_questions.polishes_box7_loss_page()
        )
        for row in rows:
            found = statement_questions.targets(row, fact_type)
            if not found:
                if skip_unnamed_box7:
                    continue
                targets = {}
                break
            targets.update(found)
            for fact_id, _ in found:
                origins.setdefault(fact_id, []).append(row)
        if withholding and len({identity["statement"] for identity in targets.values()}) != len(targets):
            continue
        entries: list[tuple[str, str, dict[str, Any]]] = []
        for fact_id, identity in targets.items():
            statement_label = statement_questions.label(identity)
            if withholding:
                statement_label.pop("lender", None)
            label = statement_label.get("statement")
            if label is None or (withholding and not label.strip()):
                entries = []
                break
            entry: dict[str, Any] = {"sentence": sentence, "statementLabel": statement_label}
            if name := statement_questions.party_label(fact_type, identity, origins[fact_id]):
                entry["statementPayerLabel"] = name
            entries.append((label, fact_id, entry))
        if entries:
            reasons = [entry for _label, _fact_id, entry in sorted(entries, key=lambda item: (item[0], item[1]))]
            if withholding and withholding_reasons_out is not None:
                withholding_reasons_out[sentence] = reasons
            else:
                out[sentence] = reasons
    return out


def _question_group_id(
    fact_type_id: str, fact_type_version: str, keys: Sequence[Mapping[str, str]],
    field_question: str | None = None,
) -> str:
    identity = {
        "factTypeId": fact_type_id,
        "factTypeVersion": fact_type_version,
        "identityKeys": [{"name": item["name"], "value": item["value"]} for item in keys],
    }
    if field_question is not None:
        identity["fieldQuestion"] = field_question
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "question-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _question_group_catalog(
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    *,
    current_finding_ids: frozenset[str] | None,
    authoritative_acts: Sequence[Mapping[str, Any]] | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    """Build typed question groups from declared producers and current fact identities."""
    fact_map = facts_of(state.fact_state)
    current_ids = current_finding_ids
    if current_ids is None:
        from packages.kernel.currency import compute_currency

        current_ids = compute_currency(state).current_finding_ids
    current_findings: dict[str, list[Mapping[str, Any]]] = {}
    historical_findings: dict[str, list[Mapping[str, Any]]] = {}
    for finding_id, finding in state.findings.items():
        fact_id = finding.get("fact_id")
        if not isinstance(fact_id, str):
            continue
        historical_findings.setdefault(fact_id, []).append(finding)
        if finding_id in current_ids:
            current_findings.setdefault(fact_id, []).append(finding)

    def answer_status(fact_id: str) -> str:
        if current_findings.get(fact_id):
            return "current"
        if historical_findings.get(fact_id):
            return "stale"
        return "unanswered"

    fact_types = state.fact_state.fact_types
    facts_by_type: dict[str, list[Any]] = {}
    for fact in fact_map.values():
        facts_by_type.setdefault(fact.fact_type_id, []).append(fact)

    groups: dict[str, dict[str, Any]] = {}
    by_family: dict[str, list[dict[str, Any]]] = {}
    by_fact_type: dict[str, list[dict[str, Any]]] = {}

    def add_target(
        *,
        fact: Any,
        fact_type_version: str,
        question: str,
        producer: Mapping[str, Any],
        scope: Mapping[str, str],
        family_id: str | None = None,
        fact_type_id: str | None = None,
        field_question: str | None = None,
    ) -> None:
        identity_keys = [{"name": name, "value": value} for name, value in fact.keys]
        expected_fact_id = fact_id_for(fact.fact_type_id, tuple((key["name"], key["value"]) for key in identity_keys))
        if fact.fact_id != expected_fact_id:
            raise PresentationModelError("question target has a noncanonical fact identity")
        group_id = _question_group_id(fact.fact_type_id, fact_type_version, identity_keys, field_question)
        answer_target = {
            "factTypeId": fact.fact_type_id,
            "factTypeVersion": fact_type_version,
            "factId": fact.fact_id,
            "identityKeys": identity_keys,
        }
        statement_label = _statement_label(dict(fact.keys), state)
        if "statement" in statement_label or "lender" in statement_label:
            answer_target["statementLabel"] = statement_label
        group = groups.get(group_id)
        if group is None:
            group = {
                "id": group_id,
                "question": question,
                "answerTarget": answer_target,
                "producers": [],
            }
            groups[group_id] = group
        elif group["question"] != question or group["answerTarget"] != answer_target:
            raise PresentationModelError("question producers disagree for one answer target")
        producer_ref = {
            "schema": str(producer["schema"]),
            "id": str(producer["id"]),
            "version": str(producer["version"]),
        }
        if producer_ref not in group["producers"]:
            group["producers"].append(producer_ref)
            group["producers"].sort(key=lambda item: (item["schema"], item["id"], item["version"]))
        reference = {
            "groupId": group_id,
            "question": question,
            "scope": dict(scope),
            "targetFactId": fact.fact_id,
        }
        if family_id is not None:
            by_family.setdefault(family_id, []).append(reference)
        if fact_type_id is not None:
            by_fact_type.setdefault(fact_type_id, []).append(reference)

    def type_version(fact_type_id: str, pinned_version: Any, *, owner: str) -> str | None:
        fact_type = fact_types.get(fact_type_id)
        if not isinstance(fact_type, Mapping):
            return None
        version = pinned_version if isinstance(pinned_version, str) else fact_type.get("version")
        if not isinstance(version, str) or version != fact_type.get("version"):
            raise PresentationModelError(f"{owner} answer-target version is not current")
        return version

    mappings = [member for member in resolved_members if str(member.get("schema", "")).startswith("source-closure-mapping.")]
    stale_group_families: frozenset[str] = frozenset()
    if authoritative_acts is not None and mappings:
        from packages.derivation.source_authority import stale_group_families as _stale_group_families

        stale_group_families = _stale_group_families(authoritative_acts, mappings)

    for member in resolved_members:
        schema = member.get("schema")
        question = member.get("closure_question") if isinstance(schema, str) and schema.startswith("source-closure-mapping.") else member.get("question")
        if not isinstance(question, str) or not question.strip():
            continue
        producer = {key: member.get(key) for key in ("schema", "id", "version")}
        if not all(isinstance(value, str) and value for value in producer.values()):
            raise PresentationModelError("question producer identity is incomplete")

        if isinstance(schema, str) and schema.startswith("source-closure-mapping."):
            target_ref = member.get("closure_fact_type")
            target_id = target_ref.get("id") if isinstance(target_ref, Mapping) else target_ref
            target_pin_version = target_ref.get("version") if isinstance(target_ref, Mapping) else None
            if not isinstance(target_id, str) or not target_id:
                continue
            version = type_version(target_id, target_pin_version, owner=str(member.get("id")))
            if version is None:
                continue
            candidates = facts_by_type.get(target_id, [])
            if schema == "source-closure-mapping.v4":
                family_rows = member.get("families")
                if not isinstance(family_rows, list):
                    continue
                for fact in candidates:
                    base_status = answer_status(fact.fact_id)
                    for family_row in family_rows:
                        family = family_row.get("family") if isinstance(family_row, Mapping) else None
                        if not isinstance(family, Mapping) or not isinstance(family.get("id"), str):
                            continue
                        family_id = family["id"]
                        scope = {
                            "kind": "family",
                            "id": family_id,
                            "version": str(family.get("version", "")),
                            "status": "stale" if family_id in stale_group_families and base_status == "current" else base_status,
                        }
                        horizon_ids = sorted(
                            horizon_id for chain, horizon_id in state.horizon_state.current_by_chain.items()
                            if chain[0] == family_id and chain[1] == family.get("version")
                        )
                        if len(horizon_ids) == 1:
                            scope["horizonId"] = horizon_ids[0]
                        add_target(
                            fact=fact, fact_type_version=version, question=question,
                            producer=producer, scope=scope, family_id=family_id,
                        )
            else:
                family = member.get("family")
                horizon_key = member.get("closure_horizon_key")
                if not isinstance(family, Mapping) or not isinstance(family.get("id"), str) or not isinstance(family.get("version"), str) or not isinstance(horizon_key, str):
                    continue
                family_id = family["id"]
                for chain, horizon_id in state.horizon_state.current_by_chain.items():
                    if chain[0] != family_id or chain[1] != family["version"]:
                        continue
                    current_fact = next((fact for fact in candidates if dict(fact.keys).get(horizon_key) == horizon_id), None)
                    if current_fact is None:
                        continue
                    status = answer_status(current_fact.fact_id)
                    if status != "current":
                        old_horizons = [
                            old_id for old_id, lifecycle in state.horizon_state.horizons.items()
                            if lifecycle.horizon.get("family") == dict(family)
                            and lifecycle.horizon.get("scope") == dict(chain[2])
                            and lifecycle.status != "current"
                        ]
                        current_keys = dict(current_fact.keys)
                        for old_horizon in old_horizons:
                            old_keys = dict(current_keys)
                            old_keys[horizon_key] = old_horizon
                            old_fact_id = fact_id_for(target_id, tuple((name, old_keys[name]) for name, _ in current_fact.keys))
                            if historical_findings.get(old_fact_id):
                                status = "stale"
                                break
                    scope = {
                        "kind": "family", "id": family_id,
                        "version": family["version"], "horizonId": horizon_id,
                        "status": status,
                    }
                    add_target(
                        fact=current_fact, fact_type_version=version, question=question,
                        producer=producer, scope=scope, family_id=family_id,
                    )
            continue

        fact_type = member.get("fact_type")
        target_id = fact_type.get("id") if isinstance(fact_type, Mapping) else None
        target_pin_version = fact_type.get("version") if isinstance(fact_type, Mapping) else None
        if not isinstance(target_id, str) or not target_id:
            continue
        version = type_version(target_id, target_pin_version, owner=str(member.get("id")))
        if version is None:
            continue
        from packages.tax.sale_recording import is_sale_flag_producer

        field_question = str(producer["id"]) if is_sale_flag_producer(target_id, producer) else None
        for fact in facts_by_type.get(target_id, []):
            scope = {"kind": "fact", "id": fact.fact_id, "status": answer_status(fact.fact_id)}
            add_target(
                fact=fact, fact_type_version=version, question=question,
                producer=producer, scope=scope, fact_type_id=field_question or target_id,
                field_question=field_question,
            )

    for references in (*by_family.values(), *by_fact_type.values()):
        references.sort(key=lambda item: (item["groupId"], json.dumps(item["scope"], sort_keys=True)))
    return groups, by_family, by_fact_type


def _finalize_question_references(
    references: Sequence[Mapping[str, Any]], reasons: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for reference in references:
        group_id = reference.get("groupId")
        question = reference.get("question")
        scope = reference.get("scope")
        if not isinstance(group_id, str) or not isinstance(question, str) or not isinstance(scope, Mapping):
            raise PresentationModelError("invalid question reference from projector")
        target = merged.setdefault(
            group_id,
            {"groupId": group_id, "question": question, "scopes": [], "reasonIndices": set()},
        )
        if target["question"] != question:
            raise PresentationModelError("question reference disagrees with its answer target")
        scope_copy = dict(scope)
        if scope_copy not in target["scopes"]:
            target["scopes"].append(scope_copy)
        indices = reference.get("reasonIndices")
        if isinstance(indices, Sequence) and not isinstance(indices, (str, bytes)):
            for index in indices:
                if (
                    isinstance(index, int)
                    and not isinstance(index, bool)
                    and 0 <= index < len(reasons)
                    and reasons[index].get("sentence") == question
                    # A member's question links no group (ADR 0087), even when
                    # its sentence is the linked question's.
                    and "memberLabel" not in reasons[index]
                ):
                    target["reasonIndices"].add(index)
    result: list[dict[str, Any]] = []
    for group_id, reference in sorted(merged.items()):
        indices = sorted(reference["reasonIndices"])
        if not indices:
            continue
        scopes = sorted(reference["scopes"], key=lambda scope: json.dumps(scope, sort_keys=True))
        result.append({"groupId": group_id, "reasonIndices": indices, "scopes": scopes})
    return result


def _expand_withholding_reasons(
    reasons: Sequence[dict[str, Any]],
    references: Sequence[dict[str, Any]],
    by_sentence: Mapping[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Expand generic reasons after their existing links have been resolved."""
    linked = {index for reference in references for index in reference["reasonIndices"]}
    offsets: dict[int, int] = {}
    expanded: list[dict[str, Any]] = []
    for index, reason in enumerate(reasons):
        offsets[index] = len(expanded)
        additions = by_sentence.get(reason["sentence"]) if set(reason) == {"sentence"} else None
        if not additions or index in linked:
            expanded.append(reason)
        if additions:
            expanded.extend(additions)
    for reference in references:
        reference["reasonIndices"] = [offsets[index] for index in reference["reasonIndices"]]
    return expanded


class _WalkFrame:
    """What one closure walk added, examined and skipped (see the walk memo)."""

    __slots__ = (
        "families", "facts", "fact_targets", "unbound_fact_types",
        "extras", "answer_sentences", "member_facts", "paired", "unattributed", "examined", "hits", "sale_traces",
        "selection_reasons",
    )

    def __init__(
        self,
        families: set[str] | None = None,
        facts: set[str] | None = None,
        extras: set[str] | None = None,
        fact_targets: set[tuple[str, str]] | None = None,
        unbound_fact_types: set[str] | None = None,
        member_facts: set[tuple[str, str]] | None = None,
    ) -> None:
        self.families: set[str] = set() if families is None else families
        self.facts: set[str] = set() if facts is None else facts
        self.fact_targets = set() if fact_targets is None else fact_targets
        self.unbound_fact_types = set() if unbound_fact_types is None else unbound_fact_types
        self.extras: set[str] = set() if extras is None else extras
        self.answer_sentences: set[str] = set()
        self.member_facts: set[tuple[str, str]] = set() if member_facts is None else member_facts
        # ADR 0089: (fact type, id of a blocked row that named it bare), and
        # fact types also reached some other way, which stay unlabelled.
        self.paired: set[tuple[str, int]] = set()
        self.unattributed: set[str] = set()
        self.sale_traces: dict[tuple[str, int, str], _SaleQuestionTrace] = {}
        self.selection_reasons: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        self.examined: set[str] = set()
        self.hits: set[str] = set()

    def absorb(self, other: "_WalkFrame") -> None:
        self.families |= other.families
        self.facts |= other.facts
        self.fact_targets |= other.fact_targets
        self.unbound_fact_types |= other.unbound_fact_types
        self.extras |= other.extras
        self.answer_sentences |= other.answer_sentences
        self.member_facts |= other.member_facts
        self.paired |= other.paired
        self.unattributed |= other.unattributed
        self.sale_traces.update(other.sale_traces)
        self.selection_reasons.update(other.selection_reasons)
        self.examined |= other.examined
        self.hits |= other.hits


def _reasons_beside(
    selection: Sequence[Mapping[str, Any]],
    closure: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, list[int]]]:
    """The selection reasons plus the closure questions, sorted and distinct.

    A closure sentence the selection already states is not repeated. Each
    selection reason keeps its fact id and statement label. The list is
    ordered by sentence, the same order the closure walk uses. A member's
    question (ADR 0087) is about that member, so it is never matched to
    another reason by sentence or indexed for a question link. If a member
    label carries an ordinal, keep the member order after the other reasons.
    Otherwise keep the original sentence order across the whole line.
    """
    members = [dict(reason) for reason in closure if "memberLabel" in reason]
    plain = [reason for reason in closure if "memberLabel" not in reason]
    present = {str(reason.get("sentence")) for reason in selection}
    added = [dict(reason) for reason in plain if str(reason.get("sentence")) not in present]
    combined = [dict(reason) for reason in selection] + added
    if any("memberOrdinal" in reason for reason in members):
        ordered = sorted(combined, key=lambda reason: str(reason.get("sentence"))) + members
    else:
        ordered = sorted(combined + members, key=lambda reason: str(reason.get("sentence")))
    closure_indices = {
        str(reason["sentence"]): (
            [] if str(reason.get("sentence")) in present else [
                index for index, candidate in enumerate(ordered)
                if candidate.get("sentence") == reason.get("sentence") and "memberLabel" not in candidate
            ]
        )
        for reason in plain
        if isinstance(reason.get("sentence"), str)
    }
    return ordered, closure_indices


def _is_closure_finding(finding_id: str, state: FindingState) -> bool:
    finding = state.findings.get(finding_id)
    return finding is not None and _CLOSURE_FACT_MARKER in finding.get("fact_id", "")


def _leaf_pins(
    pins: Sequence[Mapping[str, Any]],
    *,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    seen: frozenset[str],
) -> set[tuple[str, str]]:
    """Walk 'input'/'choice' pins down to non-derived leaves, as (id, version).

    A leaf whose id is itself a derived finding is recursed into; any other
    leaf is returned verbatim, carrying the exact version its own pin already
    declared (never re-derived or invented here).
    """
    # Cache only cycle-free subwalks, and reuse one only when its descendants
    # do not intersect this active path. This keeps the legacy cycle-skip
    # semantics while avoiding repeated work across diamond paths.
    memo: dict[str, tuple[set[tuple[str, str]], set[str]]] = {}

    def visit(current: Sequence[Mapping[str, Any]], path: frozenset[str]) -> tuple[set[tuple[str, str]], set[str], bool]:
        leaves: set[tuple[str, str]] = set()
        touched: set[str] = set()
        cyclic = False
        for pin in current:
            if pin["role"] not in _DEPENDENCY_ROLES:
                continue
            finding_id = str(pin["id"])
            if finding_id in path:
                cyclic = True
                continue
            derived = publications_by_id.get(finding_id)
            if derived is None:
                leaves.add((finding_id, str(pin["version"])))
                continue
            cached = memo.get(finding_id)
            if cached is not None and not (cached[1] & path):
                child_leaves, descendants = cached
                child_cycle = False
            else:
                child_leaves, descendants, child_cycle = visit(derived["pins"], path | {finding_id})
                descendants = descendants | {finding_id}
                if not child_cycle:
                    memo[finding_id] = (child_leaves, descendants)
            leaves.update(child_leaves)
            touched.update(descendants)
            cyclic = cyclic or child_cycle
        return leaves, touched, cyclic

    return visit(pins, seen)[0]


def _raw_leaves(
    pins: Sequence[Mapping[str, Any]],
    *,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    root_id: str,
) -> set[tuple[str, str]]:
    leaves = _leaf_pins(pins, publications_by_id=publications_by_id, seen=frozenset({root_id}))
    for finding_id, _version in leaves:
        if finding_id not in state.findings:
            raise PresentationModelError(f"citation lineage references unrecorded finding {finding_id!r}")
    return leaves


def _numeric_value(raw: Any, *, symbol: str) -> int | float:
    try:
        decimal_value = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise PresentationModelError(f"invalid numeric publication for symbol {symbol!r}: {raw!r}") from exc
    as_int = int(decimal_value)
    return as_int if Decimal(as_int) == decimal_value else float(decimal_value)


def _classify_numeric(
    value: int | float, leaves: set[tuple[str, str]], state: FindingState
) -> tuple[str, set[tuple[str, str]]]:
    source_leaves = {leaf for leaf in leaves if not _is_closure_finding(leaf[0], state)}
    closure_leaves = leaves - source_leaves
    if value != 0:
        return "published_value", source_leaves
    if source_leaves:
        return "computed_zero", source_leaves
    if closure_leaves:
        return "closure_backed_zero", set()
    raise PresentationModelError("zero-valued publication has neither source nor closure evidence")


def _evidence_label(finding_id: str, state: FindingState) -> str | None:
    """The finding's own current evidence label, or None (no invented text).

    A directly attested finding with no evidence reference is legitimate
    (``basis: "attested"``, no documentary backing). The renderer then uses
    ``pinLabels`` or its generic fallback, so an absent evidence label is
    not a rejection.
    """
    finding = state.findings[finding_id]
    for evidence_id in finding.get("evidence_ids") or ():
        lifecycle = state.evidence.get(evidence_id)
        if lifecycle is not None:
            return cast(str, lifecycle.evidence["label"])
    return None


def _store_pin_label(pin_labels: dict[str, str], pin_id: str, label: str | None) -> None:
    if not isinstance(label, str) or not label:
        return
    if pin_id in pin_labels and pin_labels[pin_id] != label:
        raise PresentationModelError(f"conflicting citation labels for pin {pin_id!r}")
    pin_labels[pin_id] = label


# A fact-type title is often a component tag, a citation, and then the
# sentence that names the declaration, followed by author notes. The button
# keeps that naming sentence: words the title already carries. An author note
# is cut only at a sentence boundary or at a clause introducer (a citation
# parenthetical, ": keyed by", " - value domain"), so the label never stops
# on a function word or an open parenthesis.
_AUTHOR_NOTE = re.compile(
    r"""
    (?ix)
    (?<![A-Za-z0-9]) ADR (?: - \s* | \s+ ) \d
    | \b (?: tax\.us | demo ) \. [A-Za-z0-9]
    | \b keyed \s+ (?: by | on ) \b
    | \b (?: value | categorical ) \s+ domain \b
    | \b domain \s* \{
    | \b successor \s+ (?: to | of ) \b
    | \b contributed \s+ categorical \b
    | \b presence-before-value \b
    | \b free \s+ supersession \b
    | \b never \s+ (?: a \s+ )? boolean \b
    | \b never \s+ proves \b
    | \b milestone \s+ plan \b
    | \b fact \s+ type \b
    | \b guard_inapplicable \b
    | \b conditional_dependency (?: _ [A-Za-z0-9]+ )? (?! [A-Za-z0-9] )
    """,
    re.VERBOSE,
)

# Clause introducers. Matching inside a sentence is safe: the words to the
# left are the name, and the introducer is not a function word the name needs.
_SAFE_NOTE_CUT = re.compile(
    r"""
    (?ix)
    \s* \( \s* (?: see \s+ )? ADR (?: - \s* | \s+ ) \d
    | : \s* keyed \s+ (?: by | on ) \b
    | [;,] \s* keyed \s+ (?: by | on ) \b
    | \b keyed \s+ (?: by | on ) \b
    | \b successor \s+ (?: to | of ) \b
    | \s - \s+ (?: value | categorical ) \s+ domain \b
    | (?<![A-Za-z0-9]) ADR (?: - \s* | \s+ ) \d
    | \b (?: tax\.us | demo ) \. [A-Za-z0-9]
    """,
    re.VERBOSE,
)

# "{tag} (ADR-…): {body}". The tag is a component label; the body is the
# declaration when it opens as one. Decided by this shape, not by title list.
_TAG_THEN_CITATION = re.compile(
    r"""
    (?ix)
    ^ (?P<tag> [^(]+? ) \s+ \( \s* ADR (?: - \s* | \s+ ) \d [^)]* \) \s* : \s* (?P<body> \S .* ) $
    """,
    re.VERBOSE | re.DOTALL,
)

_FUNCTION_WORD_END = re.compile(
    r"""
    (?ix)
    (?:
        \b (?:
            a | an | the | of | to | and | or | by | from | with | into | see | uses | whose | that
        )
        | \(
    ) \s* $
    """,
    re.VERBOSE,
)


def _split_sentences(text: str) -> list[str]:
    """Split on .?! only outside parentheses and quotes."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote = False
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            quote = not quote
            buf.append(char)
            index += 1
            continue
        if not quote:
            if char == "(":
                depth += 1
            elif char == ")" and depth:
                depth -= 1
        nxt = text[index + 1 :] if index + 1 < len(text) else ""
        nxt_stripped = nxt.lstrip()
        # A sentence continues through "Pub. 970" and "U.S. citizen". A new
        # sentence in these titles starts with a capital letter.
        starts_sentence = bool(nxt_stripped) and (
            nxt_stripped[0].isupper()
            or nxt_stripped[0] in "\"("
            or _AUTHOR_NOTE.match(nxt_stripped) is not None
        )
        if (
            not quote
            and depth == 0
            and char in ".!?"
            and nxt[:1].isspace()
            and starts_sentence
        ):
            buf.append(char)
            sentence = "".join(buf).strip()
            if sentence:
                parts.append(sentence)
            buf = []
            index += 1
            while index < len(text) and text[index].isspace():
                index += 1
            continue
        buf.append(char)
        index += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _first_sentence(text: str) -> str:
    parts = _split_sentences(text.strip())
    return parts[0] if parts else ""


def _note_cut_start(sentence: str) -> int | None:
    """Index where an author note begins, outside quotes.

    A citation parenthetical that itself carries a note is the start of the
    note, so the cut is the parenthesis and not a token inside it. A note
    token that is already outside parentheses is a cut only there.
    """
    depth = 0
    quote = False
    paren_at: list[int] = []
    earliest: int | None = None

    def consider(index: int) -> None:
        nonlocal earliest
        if earliest is None or index < earliest:
            earliest = index

    index = 0
    while index < len(sentence):
        char = sentence[index]
        if char == '"':
            quote = not quote
            index += 1
            continue
        if quote:
            index += 1
            continue
        if char == "(":
            if depth == 0:
                paren_at.append(index)
            depth += 1
            index += 1
            continue
        if char == ")" and depth:
            depth -= 1
            if depth == 0 and paren_at:
                start = paren_at.pop()
                if _AUTHOR_NOTE.search(sentence[start : index + 1]):
                    consider(start)
            index += 1
            continue
        if depth == 0:
            match = _SAFE_NOTE_CUT.match(sentence, index)
            if match:
                consider(match.start())
                index = match.end()
                continue
        index += 1
    return earliest


_NOTE_STEM = re.compile(r"(?i)^(?:successor|see|keyed|contributed)$")


def _without_dangling_words(text: str) -> str:
    """Drop a cut that stops on a function word, back to the last content word."""
    left = text.strip().rstrip(".;,:").strip()
    while left and _ends_mid_phrase(left):
        shorter = re.sub(r"\s+\S+\s*$", "", left).strip().rstrip(".;,:").strip()
        if shorter == left:
            return ""
        left = shorter
    if _NOTE_STEM.match(left):
        return ""
    return left


def _ends_mid_phrase(text: str) -> bool:
    """A name ends on terminal punctuation, or on a content word. A function word or an open parenthesis is a cut in the middle of the phrase."""
    stripped = text.rstrip()
    if not stripped:
        return True
    if re.search(r"[.?!][\"')\]]*$", stripped):
        return False
    if re.search(r"\([^)]*$", stripped):
        return True
    return _FUNCTION_WORD_END.search(stripped) is not None


def _citation_body_names_the_declaration(body: str) -> bool:
    """The text after '{tag} (ADR-…):' is the declaration, not the author's note."""
    first = _first_sentence(body)
    if not first or _AUTHOR_NOTE.search(first):
        return False
    if re.match(r"(?i)whether\b", first):
        return True
    if re.match(r"No\b", first) and len(first.split()) >= 5:
        return True
    if re.match(
        r"(?i)(?:contributed|successor|domain|keyed|published|true|yes|this|read|identity|decision|absence)\b",
        first,
    ):
        return False
    return bool(re.match(r"[A-Z]", first) and len(first.split()) >= 6)


def _plain_title_clause(title: str) -> str | None:
    """Copy the declaration a fact-type title already names, or nothing.

    When the title is a component tag, a citation parenthetical, and then a
    sentence, the button keeps that sentence and drops the tag, the
    parenthetical, and the notes after it. Any other author note is dropped
    only at a sentence boundary or a clause introducer. A fragment that still
    carries a note, or that stops on a function word, stores no label.
    """
    text = title.strip()
    shaped = _TAG_THEN_CITATION.match(text)
    if shaped and _citation_body_names_the_declaration(shaped.group("body")):
        text = shaped.group("body").strip()
    kept: list[str] = []
    for sentence in _split_sentences(text):
        cut_at = _note_cut_start(sentence)
        if cut_at is not None:
            left = _without_dangling_words(sentence[:cut_at])
            # The note has started, so later sentences are not a separate name.
            if left and _AUTHOR_NOTE.search(left) is None:
                kept.append(left)
            break
        if _AUTHOR_NOTE.search(sentence):
            if kept:
                break
            continue
        piece = sentence.strip()
        if piece:
            kept.append(piece)
    clause = " ".join(kept).strip()
    if not clause or _AUTHOR_NOTE.search(clause) or _ends_mid_phrase(clause):
        return None
    return clause


def _fact_type_title(
    type_id: str,
    state: FindingState,
    members: Sequence[Mapping[str, Any]] | None = None,
) -> str | None:
    declared = state.fact_state.fact_types.get(type_id)
    title = declared.get("title") if isinstance(declared, Mapping) else None
    if isinstance(title, str) and title.strip():
        return title
    for member in members or ():
        if not str(member.get("schema", "")).startswith("bundle."):
            continue
        for fact_type in member.get("fact_types") or ():
            if isinstance(fact_type, Mapping) and fact_type.get("id") == type_id:
                carried = fact_type.get("title")
                if isinstance(carried, str) and carried.strip():
                    return carried
    return None


_DTB_CLEAR_PREFIX = "tax.us.2025.dtb.child.tie-breaker-clear"
_DTB_RULE_ID = "tax.us.2025.rule.dtb-child.tie-breaker-clear"
_DTB_NOT_A_STEP = "tax.us.2025.dtb.child.another-could-claim"
_DTB_CHILD_COUNT_SYMBOL = "tax.us.2025.ctc.sch8812.line-4"
_DTB_FACT_PREFIX = "tax.us.2025.dtb.child."


def _dtb_recorded(answers: Mapping[str, str], short: str) -> str | None:
    value = answers.get(f"{_DTB_FACT_PREFIX}{short}")
    return value if isinstance(value, str) else None


def _dtb_path_key(fact_type: str, answer: str, answers: Mapping[str, str]) -> str:
    """The route on which this fact and answer selected the published 0 or 1.

    A route the adopted value expression does not terminate on is
    ``unrecognized``. The page, not this projection, owns the sentence, and
    an unrecognized route has none.
    """
    filer = _dtb_recorded(answers, "filer-is-parent")
    other = _dtb_recorded(answers, "other-is-parent")
    same_nights = _dtb_recorded(answers, "same-nights")
    will_claim = _dtb_recorded(answers, "other-will-claim")
    fact = fact_type.removeprefix(_DTB_FACT_PREFIX)
    both_parents = filer == "yes" and other == "yes"
    parent_other = filer == "no" and other == "yes"
    neither_parent = filer == "no" and other == "no"

    if fact == "other-is-parent" and answer == "no" and filer == "yes":
        return "only"
    if fact == "more-nights-with-filer" and answer == "yes" and both_parents:
        return "only"
    if fact == "filer-agi-higher" and answer == "yes" and both_parents and same_nights == "yes":
        return "both-parents-equal-nights"
    if fact == "filer-agi-higher" and parent_other and will_claim == "no":
        return "parent-will-not-claim"
    if fact == "filer-agi-higher" and answer == "yes" and neither_parent:
        return "two-nonparents"
    if fact == "other-will-claim" and answer == "yes" and parent_other:
        return "parent-will-claim"
    if fact == "other-will-claim" and answer == "no" and both_parents and same_nights == "yes":
        return "equal-nights"
    if fact == "other-will-claim" and both_parents and same_nights == "no":
        return "fewer-nights"
    if fact == "other-will-claim" and answer == "no" and neither_parent:
        return "two-nonparents"
    if fact == "same-agi" and answer == "no" and both_parents and same_nights == "yes":
        return "both-parents-equal-nights"
    if fact == "same-agi" and answer == "no" and neither_parent:
        return "two-nonparents"
    return "unrecognized"


def _dtb_child_id(symbol: str) -> str | None:
    keyed = symbol.split("|")[-1]
    for part in keyed.split(","):
        name, sep, value = part.partition("=")
        if sep and name == "child" and value:
            return value
    return None


def _dtb_condition_holds(when: Mapping[str, Any], answers: Mapping[str, str]) -> bool | None:
    if when.get("op") != "categorical_compare" or when.get("cmp") != "eq":
        return None
    left = when.get("left")
    right = when.get("right")
    if not isinstance(left, Mapping) or not isinstance(right, Mapping):
        return None
    if left.get("op") != "ref" or right.get("op") != "category_literal":
        return None
    name = left.get("name")
    expected = right.get("value")
    if not isinstance(name, str) or not isinstance(expected, str) or name not in answers:
        return None
    return answers[name] == expected


def _dtb_deciding_fact(expr: Any, answers: Mapping[str, str]) -> tuple[str, int] | None:
    """The fact type whose comparison selected the published 0 or 1, and that number.

    Walks the adopted rule's own ``value`` expression. A terminal selected by
    ``another-could-claim`` is not a tie-breaker step. A block is not a decision.
    """
    if isinstance(expr, bool) or not isinstance(expr, (int, float, Mapping)):
        return None
    if isinstance(expr, (int, float)):
        return ("", int(expr))
    if expr.get("op") == "block":
        return None
    if expr.get("op") != "choose":
        return None
    when = expr.get("when")
    if not isinstance(when, Mapping):
        return None
    holds = _dtb_condition_holds(when, answers)
    if holds is None:
        return None
    left = when.get("left")
    fact = left.get("name") if isinstance(left, Mapping) else None
    if not isinstance(fact, str):
        return None
    chosen = expr.get("then") if holds else expr.get("else")
    inner = _dtb_deciding_fact(chosen, answers)
    if inner is None:
        return None
    inner_fact, number = inner
    return (fact, number) if inner_fact == "" else (inner_fact, number)


def _tie_breaker_decisions(
    *,
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    members: Sequence[Mapping[str, Any]],
) -> list[dict[str, str]]:
    """One deciding key per child a tie-breaker step decided.

    The key is the fact type, the answer, and the route that selected the
    published 0 or 1. The page keeps the sentence for that key. The child
    name is the entity label the workspace recorded. Nothing here is a line
    value, and nothing here is copied from a fact-type title.
    """
    rule = next((member for member in members if member.get("id") == _DTB_RULE_ID), None)
    if not isinstance(rule, Mapping):
        return []
    decisions: list[dict[str, str]] = []
    for finding in publications_by_id.values():
        symbol = finding.get("symbol")
        if not isinstance(symbol, str) or not symbol.startswith(_DTB_CLEAR_PREFIX):
            continue
        answers: dict[str, str] = {}
        for pin in finding.get("pins") or ():
            if not isinstance(pin, Mapping) or pin.get("role") != "input":
                continue
            pin_id = pin.get("id")
            recorded = state.findings.get(pin_id) if isinstance(pin_id, str) else None
            fact_id = recorded.get("fact_id") if isinstance(recorded, Mapping) else None
            value = recorded.get("value") if isinstance(recorded, Mapping) else None
            if not isinstance(fact_id, str) or not isinstance(value, str):
                continue
            fact_type = fact_id.split("|", 1)[0]
            if fact_type.startswith(_DTB_FACT_PREFIX):
                answers[fact_type] = value
        decided = _dtb_deciding_fact(rule.get("value"), answers)
        if decided is None:
            raise PresentationModelError("tie-breaker result has no recorded deciding step")
        fact_type, number = decided
        if fact_type == _DTB_NOT_A_STEP:
            continue
        if number not in (0, 1):
            raise PresentationModelError("tie-breaker result is not a recorded win or loss")
        raw_value = finding.get("value")
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float, str)):
            published: int | None = None
        else:
            try:
                published = int(raw_value)
            except ValueError:
                published = None
        if published != number:
            raise PresentationModelError("tie-breaker sentence disagrees with the published result")
        answer = answers.get(fact_type)
        if not isinstance(answer, str) or not answer:
            raise PresentationModelError("tie-breaker deciding answer is not recorded")
        child_id = _dtb_child_id(symbol)
        lifecycle = state.fact_state.entities.get(child_id) if child_id else None
        label = lifecycle.entity.get("label") if lifecycle is not None else None
        if not isinstance(label, str) or not label:
            raise PresentationModelError("tie-breaker child has no recorded label")
        decisions.append({
            "childLabel": label,
            "factType": fact_type,
            "answer": answer,
            "path": _dtb_path_key(fact_type, answer, answers),
        })
    decisions.sort(key=lambda row: (row["childLabel"], row["factType"], row["answer"], row["path"]))
    return decisions


def _finding_record_label(
    finding_id: str,
    state: FindingState,
    *,
    facts: Mapping[str, Fact] | None = None,
    members: Sequence[Mapping[str, Any]] | None = None,
    citation_names: Mapping[tuple[str, str], str] | None = None,
) -> str | None:
    """Use the record label, or name a title-drawn citation from the package."""
    if finding_id not in state.findings:
        return None
    from packages.tax.f1099k_box4 import BOX4

    fact_id = state.findings[finding_id].get("fact_id")
    if not isinstance(fact_id, str) or not fact_id:
        return None
    fact = None if facts is None else facts.get(fact_id)
    type_id = fact.fact_type_id if fact is not None else fact_id.split("|", 1)[0]
    if type_id == BOX4:
        statement_fact = fact if fact is not None else facts_of(state.fact_state).get(fact_id)
        if statement_fact is not None:
            label = _statement_label(dict(statement_fact.keys), state).get("statement")
            if label is not None:
                return label
    evidence = _evidence_label(finding_id, state)
    if evidence is not None:
        return evidence
    title = _fact_type_title(type_id, state, members)
    if title is None:
        return None
    clause = _plain_title_clause(title)
    if clause is not None and citation_names:
        fact_type = state.fact_state.fact_types.get(type_id, {})
        version = fact_type.get("version")
        if isinstance(version, str):
            return citation_names.get((type_id, version), clause)
    return clause


def _label_f1099k_box4_trace(
    graph: dict[str, Any], pin_labels: dict[str, str], state: FindingState,
) -> None:
    """Mark box 4 inputs and qualify colliding statement names with the payer."""
    from packages.tax.f1099k_box4 import BOX4

    sources: dict[str, tuple[str, str]] = {}
    names: Counter[str] = Counter()
    for node in graph["nodes"].values():
        if node["kind"] != "input":
            continue
        finding_id = node["id"]
        finding = state.findings[finding_id]
        if finding["fact_id"].partition("|")[0] != BOX4:
            continue
        if finding_id not in pin_labels:
            continue
        fact = facts_of(state.fact_state).get(finding["fact_id"])
        if fact is None:
            continue
        node["symbol"] = BOX4
        label = _statement_label(dict(fact.keys), state)
        name = label.get("statement")
        if name is None:
            continue
        folded = " ".join(name.split()).casefold()
        names[folded] += 1
        if payer := label.get("lender"):
            sources[finding_id] = (folded, payer)
    for finding_id, (folded, payer) in sources.items():
        if names[folded] > 1:
            pin_labels[finding_id] = f"{pin_labels[finding_id]} ({payer})"


def _citation_site(site_id: str, finding_id: str, version: str, context: str) -> dict[str, Any]:
    return {"siteId": site_id, "pinId": finding_id, "pinVersion": version, "context": context}


def _resolve_field_row(
    row: Mapping[str, Any],
    field: Mapping[str, Any],
    *,
    section_id: str,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    run_id: str,
    pin_labels: dict[str, str],
    facts: Mapping[str, Fact] | None = None,
    members: Sequence[Mapping[str, Any]] | None = None,
    citation_names: Mapping[tuple[str, str], str] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    disposition = row["disposition"]
    if disposition == "blocked":
        codes = [row["code"]] if "code" in row else []
        return {"disposition": "blocked", "activeCodes": codes, "act": None}, []
    if disposition == "inapplicable":
        if row.get("guard_result") is False:
            return {"disposition": "guard_inapplicable", "act": None}, []
        raise PresentationModelError(f"unrecognized inapplicable disposition for field {field['id']!r}")
    if disposition != "published":
        raise PresentationModelError(f"unknown disposition {disposition!r} for field {field['id']!r}")

    finding_id = row["finding_id"]
    finding = publications_by_id.get(finding_id)
    if finding is None:
        raise PresentationModelError(f"published row cites unrecorded finding {finding_id!r}")
    instruction = field.get("dispositions", {}).get("published_value")
    if not isinstance(instruction, Mapping) or not isinstance(instruction.get("render"), str):
        raise PresentationModelError(f"published field {field['id']!r} lacks a declared render instruction")
    # Numeric fields are the established ``{value}`` form.  A fixed
    # categorical instruction is admitted only for the declared affirmative
    # checkbox form; its source value is deliberately not copied to the model.
    if instruction["render"] != "{value}":
        if not isinstance(finding.get("value"), str) or finding["value"] != instruction["render"]:
            raise PresentationModelError(f"invalid categorical publication for field {field['id']!r}")
        _raw_leaves(finding["pins"], publications_by_id=publications_by_id, state=state, root_id=finding_id)
        return {"disposition": "published_categorical", "act": {"run_id": run_id, "finding": finding}}, []

    value = _numeric_value(finding["value"], symbol=finding["symbol"])
    leaves = _raw_leaves(finding["pins"], publications_by_id=publications_by_id, state=state, root_id=finding_id)
    kind, citation_leaves = _classify_numeric(value, leaves, state)

    citation_sites: list[dict[str, Any]] = []
    for index, (leaf_id, leaf_version) in enumerate(sorted(citation_leaves)):
        # The renderer's pinLabel() looks up MODEL.pinLabels by bare pin id
        # only (never id@version) — match that lookup exactly.
        _store_pin_label(
            pin_labels,
            leaf_id,
            _finding_record_label(
                leaf_id, state, facts=facts, members=members, citation_names=citation_names,
            ),
        )
        citation_sites.append(_citation_site(f"{section_id}-src-{index}", leaf_id, leaf_version, field["label"]))

    act = {"run_id": run_id, "finding": finding}
    return {"disposition": kind, "value": value, "act": act}, citation_sites


def _calculation_view(
    *, resolved_members: Sequence[Mapping[str, Any]], state: FindingState,
    publications: Mapping[str, Mapping[str, Any]], dispositions: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Project the bounded v12 statement reader from recorded run material."""
    from packages.kernel.facts import facts_of

    rules = _rules_by_id(resolved_members)
    rule_members = [m for m in resolved_members if "publishes" in m]
    roles: dict[str, list[Mapping[str, Any]]] = {}
    for rule in rules.values():
        role = rule.get("reader_role")
        if isinstance(role, str):
            roles.setdefault(role, []).append(rule)
    amount_rules = roles.get("statement-amount", [])
    if not amount_rules:
        return None
    if len(rules) != len(rule_members):
        raise PresentationModelError("calculation view has duplicate resolved rule ids")
    if len({str(r.get("publishes")) for r in amount_rules}) != 1:
        raise PresentationModelError("calculation view requires one shared statement amount symbol")
    rows_by_rule: dict[str, list[Mapping[str, Any]]] = {}
    for row in dispositions:
        artifact_id = row.get("artifact_id")
        if isinstance(artifact_id, str):
            rows_by_rule.setdefault(artifact_id, []).append(row)
    fact_map = facts_of(state.fact_state)
    from packages.kernel.currency import compute_currency
    current_finding_ids = compute_currency(state).current_finding_ids
    diagnostic_markers = {"link-coverage-scope-unbound", "link-coverage-keys-unavailable", "link-coverage-unjoinable"}
    parameter_ids = {str(m.get("id")) for m in resolved_members if m.get("schema") == "parameter-declaration.v1"}
    declared_symbols = {str(m.get("publishes")) for m in rule_members}
    fact_type_ids = {str(m.get("id")) for m in resolved_members if str(m.get("schema", "")).startswith("fact-type.")}
    source_set_ids = {str(m.get("id")) for m in resolved_members if str(m.get("schema", "")).startswith("source-set.")}

    def named_parameter_version(rule: Mapping[str, Any], parameter_id: str) -> str | None:
        versions: set[str] = set()

        def visit(node: Any) -> None:
            if isinstance(node, Mapping):
                parameter_ref = node.get("parameter")
                if (isinstance(parameter_ref, Mapping) and parameter_ref.get("id") == parameter_id
                    and isinstance(parameter_ref.get("version"), str)):
                    versions.add(parameter_ref["version"])
                if (node.get("role") == "parameter" and node.get("id") == parameter_id
                    and isinstance(node.get("version"), str)):
                    versions.add(node["version"])
                for child in node.values():
                    visit(child)
            elif isinstance(node, (list, tuple)):
                for child in node:
                    visit(child)

        for key in ("pins", "when", "value", "blocked"):
            visit(rule.get(key))
        if len(versions) > 1:
            raise PresentationModelError(f"blocking rule {rule.get('id')!r} names ambiguous versions of parameter {parameter_id!r}")
        return next(iter(versions)) if versions else None

    def named_rule_references(rule: Mapping[str, Any], names: set[str]) -> set[str]:
        """Collect identifiers only from the contract's declared reference slots."""
        found: set[str] = set()

        def visit(node: Any) -> None:
            if isinstance(node, Mapping):
                op = node.get("op")
                if op == "ref" and "ref" in names:
                    value = node.get("name")
                    if isinstance(value, str) and value:
                        found.add(value)
                if op in {"collect", "count"} and op in names:
                    for key in ("name", "source_set"):
                        if key == "name" or key in names:
                            value = node.get(key)
                            if isinstance(value, str) and value:
                                found.add(value)
                for key in ("parameter_id", "table_id"):
                    value = node.get(key)
                    if isinstance(value, str) and value:
                        found.add(value)
                for child in node.values():
                    visit(child)
            elif isinstance(node, (list, tuple)):
                for child in node:
                    visit(child)

        for key in ("pins", "requires", "when", "value", "blocked"):
            visit(rule.get(key))
        return found

    def classify_missing(value: Any, rule: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(value, str):
            return {"kind": "text", "value": str(value)}
        if value in diagnostic_markers:
            return {"kind": "diagnostic", "value": value}
        rule_parameter_ids = named_rule_references(rule, {"parameter_id", "table_id"})
        # `link_coverage.empty.parameter.id` is a typed reference; do not
        # infer parameter identity from arbitrary prose or expression strings.
        def has_empty_parameter(node: Any) -> bool:
            if isinstance(node, Mapping):
                if node.get("op") == "link_coverage":
                    empty = node.get("empty")
                    if isinstance(empty, Mapping):
                        param = empty.get("parameter")
                        if isinstance(param, Mapping) and param.get("id") == value:
                            return True
                return any(has_empty_parameter(child) for child in node.values())
            if isinstance(node, (list, tuple)):
                return any(has_empty_parameter(child) for child in node)
            return False
        if value in parameter_ids or value in rule_parameter_ids or any(
            has_empty_parameter(rule.get(key)) for key in ("pins", "when", "value", "blocked")
        ):
            parameter: dict[str, Any] = {"kind": "parameter", "id": value}
            parameter_version = named_parameter_version(rule, value)
            if parameter_version is not None:
                parameter["version"] = parameter_version
            return parameter
        named_source_refs = named_rule_references(rule, {"ref", "collect", "count", "source_set"})
        if (value not in state.findings and value not in publications
            and (value in rule.get("requires", []) or value in declared_symbols or value in fact_type_ids
                 or value in source_set_ids or value in named_source_refs)):
            return {"kind": "symbol", "value": value}
        if value in state.findings:
            recorded = state.findings[value]
            fact_id = recorded.get("fact_id")
            if not isinstance(fact_id, str) or not fact_id:
                raise PresentationModelError(f"missing finding {value!r} has no recorded fact identity")
            return {"kind": "finding", "findingId": value, "factId": fact_id}
        publication = publications.get(value)
        if publication is not None:
            symbol = publication.get("symbol")
            if not isinstance(symbol, str) or not symbol:
                raise PresentationModelError(f"missing publication {value!r} has no recorded symbol")
            return {"kind": "finding", "findingId": value, "symbol": symbol}
        return {"kind": "text", "value": value}

    def copy_rule_text(template: str, group_label: Mapping[str, Any], finding_ids: Sequence[str]) -> str:
        def replace_slot(match: re.Match[str]) -> str:
            slot = match.group(1)
            if slot == "statement":
                value = group_label.get("statement")
                if not isinstance(value, str) or not value:
                    raise PresentationModelError("wording slot {statement} has no recorded statement label")
                return value
            for finding_id in finding_ids:
                finding = state.findings.get(finding_id)
                fact_id = finding.get("fact_id") if finding else None
                fact = fact_map.get(fact_id) if isinstance(fact_id, str) else None
                if fact is None:
                    continue
                key_values = dict(fact.keys)
                raw = key_values.get(slot)
                if raw is None:
                    continue
                entity = state.fact_state.entities.get(raw)
                fact_type = state.fact_state.fact_types.get(fact.fact_type_id, {})
                key_declaration: Mapping[str, Any] = next((k for k in fact_type.get("identity_keys", []) if k.get("name") == slot), {})
                if key_declaration.get("kind") == "entity":
                    resolved_label = entity.entity.get("label") if entity and entity.status == "current" else None
                else:
                    resolved_label = raw
                if isinstance(resolved_label, str) and resolved_label:
                    return resolved_label
            raise PresentationModelError(f"wording slot {{{slot}}} has no recorded pinned key")
        rendered = re.sub(r"\{(statement|institution|programme|period)\}", replace_slot, template)
        if re.search(r"\{[^{}]+\}", rendered):
            raise PresentationModelError("rule wording contains an unsupported unresolved slot")
        return rendered

    def result(rule: Mapping[str, Any] | None, fact_id: str) -> Mapping[str, Any] | None:
        if rule is None:
            return None
        keyed = f"{rule['publishes']}|{fact_id}"
        matches = [r for r in rows_by_rule.get(str(rule["id"]), []) if r.get("symbol") == keyed]
        if len(matches) > 1:
            raise PresentationModelError(f"ambiguous keyed disposition {keyed!r}")
        return matches[0] if matches else None

    def rule_info(row: Mapping[str, Any]) -> dict[str, Any]:
        rule = rules.get(str(row.get("artifact_id")))
        if rule is None:
            raise PresentationModelError(f"unknown calculation-view rule {row.get('artifact_id')!r}")
        out = {"ruleId": rule["id"], "ruleVersion": rule["version"], "readerRole": rule.get("reader_role"),
               "symbol": row.get("symbol"), "disposition": row.get("disposition"),
               "pins": [dict(p) for p in row.get("pins", [])]}
        if isinstance(row.get("code"), str):
            out["code"] = row["code"]
        return out

    def axis(rule: Mapping[str, Any] | None, fact_id: str, interpretation: str) -> dict[str, Any]:
        row = result(rule, fact_id) if rule is not None else None
        if row is None:
            if rule is None:
                return {"interpretation": "not-computed"}
            return {"interpretation": "not-computed", "ruleId": rule["id"],
                    "ruleVersion": rule["version"], "readerRole": rule.get("reader_role")}
        out = rule_info(row)
        out["interpretation"] = interpretation
        if row.get("disposition") == "published":
            fid = row.get("finding_id")
            finding = publications.get(str(fid))
            if finding is None:
                raise PresentationModelError(f"calculation view references absent publication {fid!r}")
            out["findingId"] = fid
            out["value"] = finding.get("value")
            out["pins"] = [dict(p) for p in finding.get("pins", [])]
        elif row.get("disposition") == "blocked":
            producer = rules.get(str(row.get("artifact_id")), {})
            out["missing"] = [classify_missing(v, producer) for v in row.get("missing", [])]
        return out

    def count_result(row: Mapping[str, Any], rule: Mapping[str, Any]) -> int:
        finding_id = row.get("finding_id")
        finding = publications.get(str(finding_id))
        if finding is None:
            raise PresentationModelError(f"count disposition lacks its publication {finding_id!r}")
        raw = _numeric_value(finding.get("value"), symbol=str(rule.get("publishes")))
        if raw < 0 or int(raw) != raw:
            raise PresentationModelError(f"count producer {rule.get('id')!r} published a non-count value")
        return int(raw)

    groups: list[dict[str, Any]] = []

    def one_role(role: str, subject: Mapping[str, Any], predicate: Any = None) -> Mapping[str, Any] | None:
        candidates = [r for r in roles.get(role, [])
                      if r.get("subject") == subject and (predicate is None or predicate(r))]
        if len(candidates) > 1:
            raise PresentationModelError(f"ambiguous {role!r} producer for subject {subject!r}")
        return candidates[0] if candidates else None

    for amount_rule in amount_rules:
        subject_type = amount_rule.get("subject", {}).get("id")
        if not isinstance(subject_type, str):
            raise PresentationModelError("statement-amount rule lacks a declared subject")
        for fact_id, fact in sorted(fact_map.items()):
            if fact.fact_type_id != subject_type:
                continue
            amount_row = result(amount_rule, fact_id)
            if amount_row is None or amount_row.get("disposition") not in {"published", "blocked"}:
                continue
            group: dict[str, Any] = {"symbol": amount_row.get("symbol"), "factId": fact_id,
                "ruleId": amount_rule["id"], "ruleVersion": amount_rule["version"],
                "disposition": amount_row.get("disposition"), "pins": [dict(p) for p in amount_row.get("pins", [])], "nodes": [],
                "responsibilities": []}
            key_values = dict(fact.keys)
            label: dict[str, Any] = {}
            for key_name, output_name in (("lender", "lender"), ("statement", "statement")):
                entity_id = key_values.get(key_name)
                lifecycle = state.fact_state.entities.get(entity_id) if entity_id else None
                if lifecycle is not None and lifecycle.status == "current":
                    recorded_label = lifecycle.entity.get("label")
                    if isinstance(recorded_label, str) and recorded_label:
                        label[output_name] = recorded_label
            if "tax-year" in key_values:
                label["taxYear"] = key_values["tax-year"]
            if label:
                group["statementLabel"] = label
            group["sourceFindings"] = []
            source_seen: set[str] = set()

            def record_source(finding_id: Any, origin: Any = None) -> None:
                if not isinstance(finding_id, str) or finding_id not in current_finding_ids or finding_id in source_seen:
                    return
                source = state.findings.get(finding_id)
                if source is None or not isinstance(source.get("fact_id"), str):
                    return
                source_fact = fact_map.get(source["fact_id"])
                fact_type = state.fact_state.fact_types.get(source_fact.fact_type_id) if source_fact is not None else None
                if source_fact is None or fact_type is None:
                    return
                entry: dict[str, Any] = {"findingId": finding_id, "factId": source["fact_id"], "value": source.get("value"),
                    "factTypeId": source_fact.fact_type_id, "factTypeVersion": fact_type.get("version"),
                    "factTypeTitle": fact_type.get("title")}
                evidence_label = _evidence_label(finding_id, state)
                if isinstance(evidence_label, str) and evidence_label:
                    entry["label"] = evidence_label
                if origin in {"assertion", "declared_default"}:
                    entry["origin"] = origin
                source_seen.add(finding_id)
                group["sourceFindings"].append(entry)
            if amount_row.get("disposition") == "published":
                fid = amount_row.get("finding_id")
                finding = publications.get(str(fid))
                if finding is None:
                    raise PresentationModelError(f"amount publication {fid!r} is absent")
                group.update({"findingId": fid, "value": finding.get("value"),
                              "pins": [dict(p) for p in finding.get("pins", [])]})
                for pin in group["pins"]:
                    if pin.get("role") == "input":
                        record_source(pin.get("id"), pin.get("origin"))
                chain: set[str] = set()
                pending = [p.get("id") for p in group["pins"] if p.get("role") in _DEPENDENCY_ROLES]
                while pending:
                    node_id = pending.pop()
                    if not isinstance(node_id, str) or node_id in chain:
                        continue
                    node = publications.get(node_id)
                    if node is None:
                        continue
                    chain.add(node_id)
                    producer_rows = [r for r in dispositions if r.get("finding_id") == node_id and r.get("disposition") == "published"]
                    if len(producer_rows) != 1:
                        raise PresentationModelError(f"intermediate finding {node_id!r} lacks one exact producer disposition")
                    node_rule = rules.get(str(producer_rows[0].get("artifact_id")))
                    node_symbol = node.get("symbol")
                    if (node_rule is None or not isinstance(node_symbol, str)
                        or not (node_symbol == node_rule.get("publishes") or node_symbol.startswith(f"{node_rule.get('publishes')}|"))
                        or producer_rows[0].get("symbol") != node_symbol):
                        raise PresentationModelError(f"intermediate finding {node_id!r} producer does not match its recorded symbol")
                    node_pins = [dict(p) for p in node.get("pins", [])]
                    projected_node = {"findingId": node_id, "ruleId": node_rule["id"],
                        "ruleVersion": node_rule["version"], "symbol": node.get("symbol"),
                        "value": node.get("value"), "pins": node_pins}
                    origins = {p.get("origin") for p in node_pins
                               if p.get("role") == "input" and p.get("origin") in {"assertion", "declared_default"}}
                    if len(origins) == 1:
                        projected_node["basisOrigin"] = origins.pop()
                    group["nodes"].append(projected_node)
                    pending.extend(p.get("id") for p in node_pins if p.get("role") in _DEPENDENCY_ROLES)
                chain.add(str(fid))
                group["_chainFindingIds"] = chain
            elif amount_row.get("disposition") == "blocked":
                if not isinstance(amount_row.get("code"), str) or not amount_row["code"]:
                    raise PresentationModelError("blocked amount lacks its recorded disposition code")
                group["code"] = amount_row["code"]
                group["missing"] = [classify_missing(value, amount_rule) for value in amount_row.get("missing", [])]

            subject_identity = amount_rule.get("subject", {})
            link_rule = one_role("link-count", subject_identity)
            disqualifier_rule = one_role("statement-scope-disqualifier-count", subject_identity)
            required_symbols = {str(r.get("publishes")) for r in (link_rule, disqualifier_rule) if r is not None}
            conclusion_rule = one_role("bare-statement-conclusion", subject_identity,
                                       lambda r: required_symbols.issubset(set(r.get("requires", []))))
            link_row = result(link_rule, fact_id) if link_rule else None
            scope_row = result(disqualifier_rule, fact_id) if disqualifier_rule else None
            conclusion_row = result(conclusion_rule, fact_id) if conclusion_rule else None
            route = "not-computed"
            if link_row is not None:
                if link_rule is None:
                    raise PresentationModelError("link-count disposition has no declared producer")
                route = "unresolved" if link_row.get("disposition") == "blocked" else "inapplicable" if link_row.get("disposition") == "inapplicable" else "bare" if count_result(link_row, link_rule) == 0 else "linked"
            scope = "not-computed"
            if scope_row is not None:
                if disqualifier_rule is None:
                    raise PresentationModelError("scope-count disposition has no declared producer")
                scope = "unresolved" if scope_row.get("disposition") == "blocked" else "inapplicable" if scope_row.get("disposition") == "inapplicable" else "no-whole-amount-disqualifier" if count_result(scope_row, disqualifier_rule) == 0 else "whole-amount-disqualifier"
            conclusion = "published" if conclusion_row and conclusion_row.get("disposition") == "published" else ("inapplicable" if conclusion_row and conclusion_row.get("disposition") == "inapplicable" else "unresolved" if conclusion_row and conclusion_row.get("disposition") == "blocked" else "not-computed")
            outcome: dict[str, Any] = {"route": axis(link_rule, fact_id, route), "statementScope": axis(disqualifier_rule, fact_id, scope),
                       "conclusion": axis(conclusion_rule, fact_id, conclusion), "responsibilityFailures": []}
            group["statementOutcome"] = outcome
            group["statementOutcome"]["route"]["interpretation"] = route
            group["statementOutcome"]["statementScope"]["interpretation"] = scope
            group["statementOutcome"]["conclusion"]["interpretation"] = conclusion
            claim_fact_type = None
            claim_subject: Mapping[str, Any] | None = None
            if disqualifier_rule is not None:
                joined = disqualifier_rule.get("joined")
                if isinstance(joined, Mapping):
                    claim_fact_type = joined.get("id")
                    claim_subject = joined
            if isinstance(claim_fact_type, str):
                statement_keys = dict(fact.keys)
                claim_rules = [r for r in roles.get("statement-scope-classifier", [])
                               if r.get("subject") == claim_subject]
                claims: list[dict[str, Any]] = []
                for claim_fact_id, claim_fact in fact_map.items():
                    claim_keys = dict(claim_fact.keys)
                    active_claim_type = state.fact_state.fact_types.get(claim_fact.fact_type_id, {})
                    if (claim_fact.fact_type_id != claim_fact_type
                        or active_claim_type.get("version") != (claim_subject or {}).get("version")
                        or any(claim_keys.get(k) != v for k, v in statement_keys.items())):
                        continue
                    if len(claim_rules) > 1:
                        raise PresentationModelError(f"ambiguous classifier for claim fact {claim_fact_id!r}")
                    classifier_rule = claim_rules[0] if claim_rules else None
                    claim_row = result(classifier_rule, claim_fact_id)
                    if claim_row is None:
                        continue
                    claim_outcome = axis(classifier_rule, claim_fact_id, "classified" if claim_row.get("disposition") == "published" else "unresolved")
                    claim_outcome["factId"] = claim_fact_id
                    claim_outcome["claimType"] = claim_fact_type
                    claim_outcome["claimTypeVersion"] = claim_subject.get("version") if claim_subject else None
                    claim_findings = [fid for fid, recorded in state.findings.items()
                                      if recorded.get("fact_id") == claim_fact_id and fid in current_finding_ids]
                    if len(claim_findings) == 1:
                        claim_outcome["suppliedFindingId"] = claim_findings[0]
                        claim_outcome["suppliedValue"] = state.findings[claim_findings[0]].get("value")
                        claim_source = [p for p in claim_outcome.get("pins", []) if p.get("id") == claim_findings[0]]
                        record_source(claim_findings[0], claim_source[0].get("origin") if claim_source else None)
                        recorded_label = _evidence_label(claim_findings[0], state)
                        if not (isinstance(recorded_label, str) and recorded_label):
                            claim_key_values = dict(claim_fact.keys)
                            claim_type = state.fact_state.fact_types.get(claim_fact.fact_type_id, {})
                            statement_key_names = set(statement_keys)
                            candidate_labels: list[str] = []
                            for key_declaration in claim_type.get("identity_keys", []):
                                key_name = key_declaration.get("name")
                                if key_name in statement_key_names:
                                    continue
                                raw_key = claim_key_values.get(key_name)
                                if key_declaration.get("kind") != "entity" or not isinstance(raw_key, str):
                                    continue
                                entity = state.fact_state.entities.get(raw_key)
                                candidate_label = entity.entity.get("label") if entity and entity.status == "current" else None
                                if isinstance(candidate_label, str) and candidate_label:
                                    candidate_labels.append(candidate_label)
                            if len(candidate_labels) == 1:
                                recorded_label = candidate_labels[0]
                        if isinstance(recorded_label, str) and recorded_label:
                            claim_outcome["label"] = recorded_label
                    claims.append(claim_outcome)
                group["statementOutcome"]["statementScope"]["claims"] = claims
            for pin in group.get("pins", []):
                if pin.get("role") == "input":
                    record_source(pin.get("id"), pin.get("origin"))
            for node in group.get("nodes", []):
                for pin in node.get("pins", []):
                    if pin.get("role") == "input":
                        record_source(pin.get("id"), pin.get("origin"))
            for axis_name in ("route", "statementScope", "conclusion"):
                for pin in group["statementOutcome"][axis_name].get("pins", []):
                    if pin.get("role") == "input":
                        record_source(pin.get("id"), pin.get("origin"))
            assumptions: list[dict[str, Any]] = []
            parameter_consumers: list[tuple[Mapping[str, Any], str | None, str | None]] = []
            for axis_name in ("route", "statementScope", "conclusion"):
                axis_row = group["statementOutcome"][axis_name]
                if isinstance(axis_row.get("pins"), list):
                    parameter_consumers.append((axis_row, axis_row.get("ruleId"), axis_row.get("findingId")))
            for node in group["nodes"]:
                parameter_consumers.append((node, node.get("ruleId"), node.get("findingId")))
            parameter_consumers.append((group, amount_rule.get("id"), group.get("findingId")))
            for consumer, consumer_rule_id, consumer_finding_id in parameter_consumers:
                for pin in consumer.get("pins", []):
                    if pin.get("role") != "parameter":
                        continue
                    parameter = next((m for m in resolved_members if m.get("schema") == "parameter-declaration.v1"
                                      and m.get("id") == pin.get("id") and m.get("version") == pin.get("version")), None)
                    if parameter is None:
                        raise PresentationModelError(f"parameter pin {pin.get('id')!r}@{pin.get('version')!r} has no exact resolved declaration")
                    assumption = {"id": pin["id"], "version": pin["version"], "value": parameter.get("values"),
                                  "consumerRuleId": consumer_rule_id, "consumerFindingId": consumer_finding_id}
                    if assumption not in assumptions:
                        assumptions.append(assumption)
            group["assumptions"] = assumptions
            conclusion_producer = rules.get(str(conclusion_row.get("artifact_id"))) if conclusion_row and conclusion_row.get("disposition") == "published" else None
            responsibility_candidates = [r for r in roles.get("responsibility", [])
                if conclusion_rule is not None and r.get("subject") == subject_identity
                and {str(amount_rule.get("publishes")), str(conclusion_rule.get("publishes"))}.issubset(set(r.get("requires", [])))]
            for responsibility_rule in responsibility_candidates:
                responsibility_row = result(responsibility_rule, fact_id)
                if responsibility_row is not None and responsibility_row.get("disposition") == "blocked":
                    outcome["responsibilityFailures"].append({
                        "ruleId": responsibility_rule["id"], "symbol": responsibility_row.get("symbol"),
                        "code": responsibility_row.get("code"),
                        "missing": [classify_missing(v, responsibility_rule) for v in responsibility_row.get("missing", [])],
                        "explainedBy": [
                            {"symbol": axis_outcome.get("symbol"), "interpretation": axis_outcome.get("interpretation")}
                            for missing_entry in [classify_missing(v, responsibility_rule) for v in responsibility_row.get("missing", [])]
                            if missing_entry.get("kind") == "symbol"
                            for axis_outcome in (outcome["route"], outcome["statementScope"], outcome["conclusion"])
                            if axis_outcome.get("symbol") == missing_entry.get("value")
                            or (isinstance(axis_outcome.get("symbol"), str) and axis_outcome["symbol"].startswith(f"{missing_entry.get('value')}|"))
                        ],
                    })
                    continue
                if not responsibility_row or responsibility_row.get("disposition") != "published":
                    continue
                fid = responsibility_row.get("finding_id")
                finding = publications.get(str(fid))
                if finding is None:
                    raise PresentationModelError(f"responsibility publication {fid!r} is absent")
                pins = [dict(p) for p in finding.get("pins", [])]
                chain_ids = group.get("_chainFindingIds", set())
                if not any(p.get("id") in chain_ids for p in pins) or not any(p.get("id") == outcome["conclusion"].get("findingId") for p in pins):
                    continue
                responsibility = {"ruleId": responsibility_rule["id"], "ruleVersion": responsibility_rule["version"],
                                  "symbol": responsibility_row.get("symbol"), "findingId": fid,
                                  "value": finding.get("value"), "pins": pins}
                if isinstance(responsibility_rule.get("wording"), str):
                    responsibility["wording"] = copy_rule_text(responsibility_rule["wording"], label, [str(fid)])
                group["responsibilities"].append(responsibility)
            if group["responsibilities"] and conclusion_producer is not None and isinstance(conclusion_producer.get("lineNote"), str):
                conclusion_fid = str(conclusion_row.get("finding_id")) if conclusion_row else ""
                if any(any(p.get("id") == conclusion_fid for p in r.get("pins", [])) for r in group["responsibilities"]):
                    group["lineNote"] = copy_rule_text(conclusion_producer["lineNote"], label, [conclusion_fid])
            group.pop("_chainFindingIds", None)
            groups.append(group)
    if not groups:
        return None
    return {"integrated": False, "amountSymbol": amount_rules[0].get("publishes"), "groups": groups}


# ---------------------------------------------------------------------------
# Schedule 1 line 21 (student loan interest) explanation data (Track 1a).
#
# One optional top-level block, additive to the presentation model, carrying
# exactly the data named by the milestone plan's provisional design (P1-P4):
# per-statement rows, the plain-case-supported basis on an unblocked row, and
# the published/zero line's own worked figures. Emitted only when the
# adopted package carries the statement-loan-support rule, so every model
# built from a package without it (including the v33 goldens) is unchanged.
# Every value here is read from what ``build_presentation_model`` already
# receives (``resolved_members``, ``state``, ``publications``, the already
# -built ``sections``) plus ``workspace_revision`` passed in by the caller;
# nothing is read from the workspace log after the run.
# ---------------------------------------------------------------------------

_SLI_SUPPORT_RULE_ID = "tax.us.2025.rule.sli-statement-loan-support"
_SLI_BOX1_FACT_TYPE = "tax.us.2025.f1098e.box1-student-loan-interest"
_SLI_INCLUSION_FACT_TYPE = "tax.us.2025.sli.statement-inclusion-relationship"
_SLI_FINANCING_FACT_TYPE = "tax.us.2025.sli.financing-relationship"
_SLI_LOAN_FACT_TYPE = "tax.us.2025.sli.loan-paid-only-school-costs"
_SLI_ENROLL_FACT_TYPE = "tax.us.2025.sli.enrolled-at-least-half-time"
_SLI_ANSWER_FACT_TYPES = frozenset({
    _SLI_FINANCING_FACT_TYPE, _SLI_INCLUSION_FACT_TYPE, _SLI_LOAN_FACT_TYPE, _SLI_ENROLL_FACT_TYPE,
})
_SLI_CONCLUSION_SYMBOL = "tax.us.2025.sli.statement-loan-support"
_SLI_STANDING_SYMBOL = "tax.us.2025.sli.statement-line21-standing"
_SLI_LINE21_SYMBOL = "tax.us.2025.schedule1.line21-sli-deduction"
_SLI_LINE1_SUBTOTAL_SYMBOL = "tax.us.2025.sli-worksheet.line1-total-interest-paid-subtotal"
_SLI_TOTAL_INCOME_SYMBOL = "tax.us.2025.income.total-income"
_SLI_FILING_STATUS_FACT_TYPE = "tax.us.2025.filing-status"
_SLI_SUPPORTED_VALUE = "plain-case-supported"
LINE21_EXPLANATION_VERSION = "line21-explanation.v1"

_MORTGAGE_BOX1_FACT_TYPE = "tax.us.2025.f1098.box1-mortgage-interest"
_MORTGAGE_BOX_NUMBERS = {
    _MORTGAGE_BOX1_FACT_TYPE: 1,
    "tax.us.2025.f1098.box2-outstanding-principal": 2,
    "tax.us.2025.f1098.box3-origination-date": 3,
}
_MORTGAGE_BOX_FACT_TYPES = frozenset(_MORTGAGE_BOX_NUMBERS)
_MORTGAGE_REASON_SYMBOL = "tax.us.2025.f1098.residence-interest-reason"
_MORTGAGE_REASON_RULE_ID = "tax.us.2025.rule.f1098-residence-interest-reason"
_MORTGAGE_AMOUNT_SYMBOL = "tax.us.2025.schedule-a.line8a"
_MORTGAGE_AMOUNT_RULE_ID = "tax.us.2025.rule.f1098-line8a"
_MORTGAGE_COMPLETED_ZERO_REASONS = frozenset({
    "not-collateral", "not-paid", "use-unrelated-personal-expense",
})
_MORTGAGE_ANSWER_PREFIX = "tax.us.2025.f1098."
MORTGAGE_EXPLANATION_VERSION = "mortgage-interest-explanation.v1"


def _sli_statement_identity(raw_keys: Any) -> tuple[str, str, str] | None:
    keys = dict(raw_keys)
    lender, statement, tax_year = keys.get("lender"), keys.get("statement"), keys.get("tax-year")
    if not isinstance(lender, str) or not isinstance(statement, str) or not isinstance(tax_year, str):
        return None
    if not lender or not statement or not tax_year:
        return None
    return (lender, statement, tax_year)


def _sli_filing_status_value(state: FindingState) -> str:
    from packages.kernel.currency import compute_currency
    from packages.kernel.facts import facts_of

    fact_map = facts_of(state.fact_state)
    current = compute_currency(state).current_finding_ids
    candidates = []
    for finding_id in current:
        finding = state.findings.get(finding_id)
        if finding is None:
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is not None and fact.fact_type_id == _SLI_FILING_STATUS_FACT_TYPE:
            candidates.append(finding["value"])
    if len(candidates) != 1:
        raise PresentationModelError("line 21 explanation requires exactly one current filing status finding")
    return str(candidates[0])


def _sli_answer_proposition(finding: Mapping[str, Any], fact_type_id: str, state: FindingState) -> str | None:
    for evidence_id in finding.get("evidence_ids") or ():
        lifecycle = state.evidence.get(evidence_id)
        if lifecycle is None:
            continue
        body = lifecycle.evidence if isinstance(lifecycle.evidence, Mapping) else None
        content = body.get("content") if body is not None else None
        context = content.get("recognition_context") if isinstance(content, Mapping) else None
        if not isinstance(context, Mapping):
            continue
        if fact_type_id in (_SLI_FINANCING_FACT_TYPE, _SLI_INCLUSION_FACT_TYPE):
            propositions = context.get("propositions")
            key = "financing" if fact_type_id == _SLI_FINANCING_FACT_TYPE else "statement_inclusion"
            value = propositions.get(key) if isinstance(propositions, Mapping) else None
        else:
            value = context.get("proposition")
        if isinstance(value, str) and value:
            return value
    return None


def _sli_statement_loans(
    identity: tuple[str, str, str], *, state: FindingState, fact_map: Mapping[str, Any], current: frozenset[str],
) -> list[str]:
    lender, statement, tax_year = identity
    labels: set[str] = set()
    for finding_id in current:
        finding = state.findings.get(finding_id)
        if finding is None:
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id != _SLI_INCLUSION_FACT_TYPE:
            continue
        keys = dict(fact.keys)
        if (keys.get("lender"), keys.get("statement"), keys.get("tax-year")) != (lender, statement, tax_year):
            continue
        borrowing_id = keys.get("borrowing")
        entity = state.fact_state.entities.get(borrowing_id) if isinstance(borrowing_id, str) else None
        if entity is not None and entity.status == "current":
            label = entity.entity.get("label")
            if isinstance(label, str) and label:
                labels.add(label)
    return sorted(labels)


def _sli_line1_amount_for(
    identity: tuple[str, str, str], *, line1_publication: Mapping[str, Any] | None,
    state: FindingState, fact_map: Mapping[str, Any],
) -> Any:
    if line1_publication is None:
        return None
    lender, statement, tax_year = identity
    for pin in line1_publication.get("pins", []) or []:
        if not isinstance(pin, Mapping) or pin.get("role") != "input":
            continue
        finding = state.findings.get(str(pin.get("id")))
        if finding is None:
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id != _SLI_BOX1_FACT_TYPE:
            continue
        keys = dict(fact.keys)
        if (keys.get("lender"), keys.get("statement"), keys.get("tax-year")) == (lender, statement, tax_year):
            return finding.get("value")
    return None


def _sli_basis_answers(
    conclusion_finding: Mapping[str, Any], *, publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState, fact_map: Mapping[str, Any],
) -> list[dict[str, Any]]:
    leaves = _leaf_pins(
        conclusion_finding["pins"], publications_by_id=publications_by_id,
        seen=frozenset({conclusion_finding["id"]}),
    )
    answers: list[dict[str, Any]] = []
    for finding_id, _version in leaves:
        finding = state.findings.get(finding_id)
        if finding is None:
            raise PresentationModelError(f"basis walk references unrecorded finding {finding_id!r}")
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id not in _SLI_ANSWER_FACT_TYPES:
            continue
        answer = {
            "findingId": finding_id,
            "factType": fact.fact_type_id,
            "response": str(finding.get("value")),
        }
        proposition = _sli_answer_proposition(finding, fact.fact_type_id, state)
        if proposition is not None:
            answer["proposition"] = proposition
        answers.append(answer)
    answers.sort(key=lambda entry: entry["findingId"])
    return answers


_SLI_OLDER_SYMBOL = "tax.us.2025.sli.older-answer"
_SLI_COMBINED_SYMBOL = "tax.us.2025.sli.statement-combined-standing"
_SLI_COMBINED_RULE_ID = "tax.us.2025.rule.sli-statement-combined-standing"
_SLI_OLDER_SOURCE = "tax.us.2025.f1098e.no-non-qualified-loan-component"
_SLI_BOX2_FACT_TYPE = "tax.us.2025.f1098e.box2-checked-authority"
_SLI_SOURCE_CLOSURE = "tax.us.2025.f1098e.1.source-closure"
_SLI_DENIED = "tax.us.2025.sli.statement-inclusion-denied"
_SLI_WITHDRAWN = "tax.us.2025.sli.statement-inclusion-withdrawn"
_SLI_INCLUSION_UNRESOLVED = "tax.us.2025.sli.statement-inclusion-unresolved"
_SLI_SCOPE_UNRESOLVED = "tax.us.2025.sli.statement-inclusion-scope-unresolved"
_SLI_FINANCING_UNRESOLVED = "tax.us.2025.sli.financing-unresolved"
_SLI_FINANCING_DENIED = "tax.us.2025.sli.financing-denied"
_SLI_FINANCING_WITHDRAWN = "tax.us.2025.sli.financing-withdrawn"
_SLI_DENIAL_PROPOSITION = "This form does not include that borrowing."
_SLI_OLDER_PROPOSITION = "No non-qualified loan component is in this form's box 1."
_SLI_SUPPORT_BOX_ASSUMPTION = "Box 1 holds no loan the person did not record"
_SLI_NOT_USED = "Recorded, not used."
_SLI_METHOD_SENTENCE = (
    "The older yes is the method for this form. No current loan link was recorded."
)
_SLI_OLDER_VALUES = frozenset({"yes", "no", "absent", "unreadable"})
_SLI_USED_KINDS = frozenset({"plain-case", "older-yes-cover", "older-method", "nothing"})
_SLI_WITNESS_FACT_TYPES = frozenset({_SLI_BOX1_FACT_TYPE, _SLI_BOX2_FACT_TYPE})
_SLI_ELIGIBILITY_FACT_TYPES = frozenset({
    "tax.us.2025.f1098e.no-related-person-interest",
    "tax.us.2025.f1098e.no-qualified-employer-plan-interest",
    "tax.us.2025.f1098e.no-employer-educational-assistance-interest",
    "tax.us.2025.f1098e.no-qtp-earnings-used",
})
_SLI_STATEMENT_LINK_TYPES = frozenset({
    _SLI_INCLUSION_FACT_TYPE,
    _SLI_INCLUSION_UNRESOLVED,
    _SLI_DENIED,
    _SLI_WITHDRAWN,
    _SLI_SCOPE_UNRESOLVED,
})
_SLI_BORROWING_LINK_TYPES = frozenset({
    _SLI_FINANCING_FACT_TYPE,
    _SLI_FINANCING_UNRESOLVED,
    _SLI_FINANCING_DENIED,
    _SLI_FINANCING_WITHDRAWN,
    _SLI_LOAN_FACT_TYPE,
    _SLI_ENROLL_FACT_TYPE,
})
_SLI_LINK_TYPES = _SLI_STATEMENT_LINK_TYPES | _SLI_BORROWING_LINK_TYPES
_SLI_STANDS_IN_FOR = {
    "loan-cost-answer-missing": "The older yes stands in for the missing loan-cost answer.",
    "enrollment-answer-missing": "The older yes stands in for the missing enrollment answer.",
    "inclusion-withdrawn": "The older yes stands in for the withdrawn inclusion.",
    "financing-withdrawn": "The older yes stands in for the withdrawn financing.",
    "no-schooling-link": "The older yes stands in for the missing schooling link.",
    "more-than-one-loan": "The older yes stands in for more than one loan on this form.",
    "more-than-one-schooling": "The older yes stands in for more than one schooling.",
}
_SLI_DENIAL_STANDS = (
    "The older yes stands in for the denial that this form does not include that borrowing."
)
_SLI_DECLARED_PROPOSITION = {
    _SLI_WITHDRAWN: "The inclusion of that borrowing on this form was withdrawn.",
    _SLI_INCLUSION_UNRESOLVED: "You cannot tell whether this form includes that borrowing.",
    _SLI_SCOPE_UNRESOLVED: "You cannot tell which loan this form covers.",
    _SLI_INCLUSION_FACT_TYPE: "This form includes that borrowing.",
    _SLI_FINANCING_FACT_TYPE: "The borrowing financed that schooling.",
    _SLI_FINANCING_WITHDRAWN: "The financing of that schooling was withdrawn.",
    _SLI_FINANCING_UNRESOLVED: "You cannot tell whether the borrowing financed that schooling.",
    _SLI_FINANCING_DENIED: "The borrowing did not finance that schooling.",
    _SLI_LOAN_FACT_TYPE: "The borrowing paid only for school costs.",
    _SLI_ENROLL_FACT_TYPE: "The student was enrolled at least half-time.",
    "tax.us.2025.f1098e.no-related-person-interest": "No related-person interest is in this form's box 1.",
    "tax.us.2025.f1098e.no-qualified-employer-plan-interest": (
        "No qualified-employer-plan interest is in this form's box 1."
    ),
    "tax.us.2025.f1098e.no-employer-educational-assistance-interest": (
        "No employer educational-assistance interest is in this form's box 1."
    ),
    "tax.us.2025.f1098e.no-qtp-earnings-used": "No qualified-tuition-program earnings paid this form's interest.",
}
_SLI_RECORDED_NAME = {
    _SLI_INCLUSION_FACT_TYPE: "The inclusion answer",
    _SLI_INCLUSION_UNRESOLVED: "The inclusion answer",
    _SLI_DENIED: "The denial",
    _SLI_WITHDRAWN: "The withdrawal",
    _SLI_SCOPE_UNRESOLVED: "The inclusion answer",
    _SLI_FINANCING_FACT_TYPE: "The financing answer",
    _SLI_FINANCING_UNRESOLVED: "The financing answer",
    _SLI_FINANCING_DENIED: "The financing answer",
    _SLI_FINANCING_WITHDRAWN: "The financing answer",
    _SLI_LOAN_FACT_TYPE: "The loan-cost answer",
    _SLI_ENROLL_FACT_TYPE: "The enrollment answer",
}
_SLI_PLAIN_RESPONSE = {
    "yes": "yes",
    "no": "no",
    "cannot-tell": "cannot tell",
    "sli.financing.affirmed": "affirmed",
    "sli.financing.denied": "denied",
    "sli.financing.withdrawn": "withdrawn",
    "sli.financing.unresolved": "unresolved",
    "sli.statement-inclusion.affirmed": "affirmed",
    "sli.statement-inclusion.denied": "denied",
    "sli.statement-inclusion.withdrawn": "withdrawn",
    "sli.statement-inclusion.unresolved": "unresolved",
    "sli.statement-inclusion.scope-unresolved": "unresolved about which loan",
}


def _exact_rule_basis(
    finding: Mapping[str, Any], *, resolved_members: Sequence[Mapping[str, Any]],
    expected_rule_id: str | None = None,
) -> tuple[Mapping[str, Any] | None, Mapping[str, Any]]:
    """Load the declared basis from the exact computation rule pinned by a result."""
    pins = [
        pin for pin in finding.get("pins", []) or []
        if isinstance(pin, Mapping) and pin.get("role") == "computation"
        and (expected_rule_id is None or pin.get("id") == expected_rule_id)
    ]
    if len(pins) != 1:
        raise PresentationModelError("result does not name exactly one producing computation rule")
    pin = pins[0]
    matches = [
        member for member in resolved_members
        if member.get("id") == pin.get("id") and member.get("version") == pin.get("version")
        and "publishes" in member
    ]
    if len(matches) != 1:
        raise PresentationModelError(
            f"computation pin {pin.get('id')!r}@{pin.get('version')!r} has no unique exact resolved rule",
        )
    basis = matches[0].get("basis")
    if basis is None:
        return None, pin
    if not isinstance(basis, Mapping) or set(basis) != {"said", "derived", "assumed", "left_with_person"}:
        raise PresentationModelError(f"{pin.get('id')}@{pin.get('version')} has a malformed declared basis")
    if any(not isinstance(basis[key], list) or not all(isinstance(item, str) and item for item in basis[key])
           for key in ("said", "derived", "assumed", "left_with_person")):
        raise PresentationModelError(f"{pin.get('id')}@{pin.get('version')} has malformed basis groups")
    return basis, pin


def _mortgage_basis_answers(
    finding: Mapping[str, Any], *, publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState, fact_map: Mapping[str, Any],
    resolved_members: Sequence[Mapping[str, Any]], reason_rule: Mapping[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    from packages.kernel.currency import compute_currency

    current = compute_currency(state).current_finding_ids
    groups: dict[str, dict[tuple[str, str], dict[str, Any]]] = {
        "sourceDocuments": {}, "personAnswers": {}, "declaredDefaults": {},
    }
    def mappings(value: Any) -> list[Mapping[str, Any]]:
        found: list[Mapping[str, Any]] = []
        if isinstance(value, Mapping):
            found.append(value)
            for nested in value.values():
                found.extend(mappings(nested))
        elif isinstance(value, list):
            for nested in value:
                found.extend(mappings(nested))
        return found

    # A reason rule can contain branches for other mortgage answers that were
    # not selected for this particular finding. Resolve reader labels only
    # for answer types actually present in this finding's saved support chain;
    # otherwise an unrelated dormant branch would make a legacy singleton
    # projection fail despite the published conclusion having no such input.
    reached_answer_types: set[str] = set()
    support_rule_members: dict[tuple[str, str], Mapping[str, Any]] = {}
    pending_support = [str(finding.get("id"))]
    visited_support: set[str] = set()
    while pending_support:
        pub_id = pending_support.pop()
        if pub_id in visited_support:
            continue
        visited_support.add(pub_id)
        publication = publications_by_id.get(pub_id)
        if publication is None:
            continue
        for pin in publication.get("pins", []) or []:
            if not isinstance(pin, Mapping):
                continue
            if pin.get("role") == "computation":
                rule_id, rule_version = pin.get("id"), pin.get("version")
                matches = [member for member in resolved_members
                           if member.get("id") == rule_id and member.get("version") == rule_version
                           and "publishes" in member]
                if (not matches and rule_id == reason_rule.get("id")
                        and rule_version == reason_rule.get("version")):
                    matches = [reason_rule]
                if len(matches) != 1:
                    raise PresentationModelError("mortgage support chain lacks one exact producing rule")
                assert isinstance(rule_id, str) and isinstance(rule_version, str)
                support_rule_members[(rule_id, rule_version)] = matches[0]
                continue
            if pin.get("role") not in _DEPENDENCY_ROLES:
                continue
            child_id = pin.get("id")
            if not isinstance(child_id, str):
                continue
            if child_id in publications_by_id:
                pending_support.append(child_id)
            elif child_id in current:
                source = state.findings.get(child_id)
                fact = fact_map.get(str(source.get("fact_id"))) if source is not None else None
                if fact is not None:
                    reached_answer_types.add(fact.fact_type_id)

    selected_versions: dict[str, str] = {}
    for support_rule in support_rule_members.values():
        refs = [node.get("fact_type") for node in mappings(support_rule.get("value"))
                if node.get("op") == "category_literal"]
        joined = support_rule.get("joined")
        if isinstance(joined, Mapping):
            refs.append(joined)
        for ref in refs:
            if not isinstance(ref, Mapping):
                continue
            fact_type_id, version = ref.get("id"), ref.get("version")
            if (not isinstance(fact_type_id, str) or fact_type_id not in reached_answer_types
                    or not fact_type_id.startswith(_MORTGAGE_ANSWER_PREFIX)
                    or fact_type_id == _MORTGAGE_REASON_SYMBOL):
                continue
            if not isinstance(version, str) or not version:
                raise PresentationModelError(f"mortgage answer type {fact_type_id!r} lacks an exact version")
            prior = selected_versions.get(fact_type_id)
            if prior is not None and prior != version:
                raise PresentationModelError(f"mortgage rule selects conflicting versions of {fact_type_id!r}")
            selected_versions[fact_type_id] = version

    exact_types: dict[str, Mapping[str, Any]] = {}

    def resolved_type_candidates(fact_type_id: str) -> list[Mapping[str, Any]]:
        candidates: list[Mapping[str, Any]] = []
        for member in resolved_members:
            if member.get("id") == fact_type_id and "value_schema" in member:
                candidates.append(member)
            if str(member.get("schema", "")).startswith("bundle."):
                candidates.extend(row for row in member.get("fact_types", [])
                                  if isinstance(row, Mapping) and row.get("id") == fact_type_id)
        # Identical repeated declarations are one exact resolved definition.
        unique: dict[tuple[str, str], Mapping[str, Any]] = {}
        for candidate in candidates:
            version = candidate.get("version")
            if isinstance(version, str):
                key = (fact_type_id, version)
                prior = unique.get(key)
                if prior is not None and prior != candidate:
                    raise PresentationModelError(
                        f"mortgage source type {fact_type_id}@{version} has conflicting resolved definitions"
                    )
                unique[key] = candidate
        return list(unique.values())

    for fact_type_id, version in selected_versions.items():
        candidates = [row for row in resolved_type_candidates(fact_type_id)
                      if row.get("version") == version]
        if len(candidates) != 1:
            raise PresentationModelError(
                f"mortgage answer type {fact_type_id}@{version} is not uniquely resolved from the selected rule"
            )
        exact_types[fact_type_id] = candidates[0]

    def response_label(fact_type_id: str, value: Any) -> str | None:
        declaration = exact_types.get(fact_type_id)
        value_schema = declaration.get("value_schema") if isinstance(declaration, Mapping) else None
        descriptions = value_schema.get("oneOf") if isinstance(value_schema, Mapping) else None
        return next((row.get("description") for row in descriptions or []
                     if isinstance(row, Mapping) and row.get("const") == value
                     and isinstance(row.get("description"), str)), None)
    pending = [str(finding.get("id"))]
    visited: set[str] = set()
    while pending:
        pub_id = pending.pop()
        if pub_id in visited:
            continue
        visited.add(pub_id)
        publication = publications_by_id.get(pub_id)
        if publication is None:
            continue
        pins = publication.get("pins", []) or []
        default_info = publication.get("resolved_input")
        is_default = isinstance(default_info, Mapping) and default_info.get("origin") == "declared_default"
        for pin in pins:
            if isinstance(pin, Mapping) and pin.get("role") in _DEPENDENCY_ROLES:
                child_id = pin.get("id")
                if isinstance(child_id, str) and child_id in publications_by_id:
                    pending.append(child_id)
                elif isinstance(child_id, str) and child_id in current:
                    source = state.findings.get(child_id)
                    fact = fact_map.get(str(source.get("fact_id"))) if source is not None else None
                    fact_type = fact.fact_type_id if fact is not None else ""
                    if not fact_type.startswith(_MORTGAGE_ANSWER_PREFIX) or fact_type == _MORTGAGE_BOX1_FACT_TYPE:
                        continue
                    fact_type_definition = exact_types.get(fact_type)
                    if fact_type_definition is None:
                        if ".box" not in fact_type:
                            raise PresentationModelError(
                                f"mortgage answer type {fact_type!r} is not pinned by a selected producing rule"
                            )
                        # Numeric/date source-field titles retain their
                        # established source-fact title path. Categorical
                        # answer titles and labels require exact adopted refs.
                        fact_type_definition = state.fact_state.fact_types.get(fact_type)
                    title = fact_type_definition.get("title") if isinstance(fact_type_definition, Mapping) else None
                    if not isinstance(title, str) or not title:
                        raise PresentationModelError(f"mortgage support {fact_type!r} has no content title")
                    value = str(source.get("value")) if source is not None else ""
                    group = "sourceDocuments" if ".box" in fact_type else "personAnswers"
                    groups[group][(fact_type, child_id)] = {
                        "findingId": child_id, "factType": fact_type, "title": title,
                        "response": value, "origin": {"kind": "recorded", "findingId": child_id},
                    }
                    label = response_label(fact_type, value) if fact_type in selected_versions else None
                    if label:
                        groups[group][(fact_type, child_id)]["responseLabel"] = label
        fact_type = str(publication.get("symbol", "")).split("|", 1)[0]
        if not fact_type.startswith(_MORTGAGE_ANSWER_PREFIX):
            continue
        if is_default:
            assert isinstance(default_info, Mapping)
            fact_id = default_info.get("fact_id")
            parameter_pins = [
                {"id": pin.get("id"), "version": pin.get("version")}
                for pin in pins if isinstance(pin, Mapping) and pin.get("role") == "parameter"
            ]
            if fact_id != fact_type or len(parameter_pins) != 1 or not all(
                isinstance(value, str) and value for value in parameter_pins[0].values()
            ):
                raise PresentationModelError("declared-default mortgage input lacks exact fact and parameter provenance")
            group = "declaredDefaults"
            finding_id = str(publication.get("id"))
            raw_value = publication.get("value")
            origin: dict[str, Any] = {"kind": "declared-default", "parameter": parameter_pins[0]}
        else:
            finding_id = str(publication.get("id"))
            if finding_id not in current:
                continue
            source = state.findings.get(finding_id)
            fact = fact_map.get(str(source.get("fact_id"))) if source is not None else None
            raw_value = source.get("value") if source is not None else publication.get("value")
            if fact is None:
                continue
            group = "sourceDocuments" if ".box" in fact_type else "personAnswers"
            origin = {"kind": "recorded", "findingId": finding_id}
        if fact_type == _MORTGAGE_BOX1_FACT_TYPE:
            continue  # rendered separately as the statement's reported box 1 amount
        fact_type_definition = exact_types.get(fact_type) or state.fact_state.fact_types.get(fact_type)
        title = fact_type_definition.get("title") if isinstance(fact_type_definition, Mapping) else None
        if not isinstance(title, str) or not title:
            raise PresentationModelError(f"mortgage support {fact_type!r} has no content title")
        value = str(raw_value)
        item: dict[str, Any] = {
            "findingId": finding_id, "factType": fact_type, "title": title,
            "response": value, "origin": origin,
        }
        label = response_label(fact_type, value)
        if label:
            item["responseLabel"] = label
        if group == "sourceDocuments":
            item["response"] = value
        groups[group][(fact_type, finding_id)] = item
    return {key: sorted(items.values(), key=lambda item: (item["factType"], item["findingId"]))
            for key, items in groups.items()}


def _sli_combined_adopted(resolved_members: Sequence[Mapping[str, Any]]) -> bool:
    return any(member.get("id") == _SLI_COMBINED_RULE_ID for member in resolved_members)


def _sli_not_used(finding_id: str, text: str) -> dict[str, str]:
    if not text.startswith(_SLI_NOT_USED) or "replaced" in text or "tax.us." in text:
        raise PresentationModelError("recorded-not-used text must be a plain sentence")
    return {"findingId": finding_id, "text": text}


def _sli_plain_response(response: str) -> str:
    plain = _SLI_PLAIN_RESPONSE.get(response)
    if plain is None:
        raise PresentationModelError(f"recorded answer {response!r} has no plain sentence")
    return plain


def _sli_recorded_line(item: Mapping[str, Any], *, denied: bool) -> dict[str, str]:
    name = _SLI_RECORDED_NAME.get(str(item["factType"]))
    if name is None:
        raise PresentationModelError("recorded answer has no plain name")
    plain = _sli_plain_response(str(item["response"]))
    if denied:
        text = f"{_SLI_NOT_USED} {name} is {plain} on a borrowing this form denied."
    else:
        text = f"{_SLI_NOT_USED} {name} is {plain}."
    return _sli_not_used(str(item["findingId"]), text)


def _sli_on_statement(keys: Mapping[str, str], identity: tuple[str, str, str]) -> bool:
    return (keys.get("lender"), keys.get("statement"), keys.get("tax-year")) == identity


def _sli_said_item(
    finding_id: str, finding: Mapping[str, Any], fact: Any, *, state: FindingState,
) -> dict[str, Any]:
    fact_type = fact.fact_type_id
    if fact_type in _SLI_WITNESS_FACT_TYPES or fact_type == _SLI_SOURCE_CLOSURE:
        raise PresentationModelError("a form witness is not something the person said")
    item: dict[str, Any] = {
        "findingId": finding_id,
        "factType": fact_type,
        "response": str(finding.get("value")),
    }
    if fact_type == _SLI_DENIED:
        item["proposition"] = _SLI_DENIAL_PROPOSITION
    else:
        proposition = _sli_answer_proposition(finding, fact_type, state)
        if proposition is None:
            proposition = _SLI_DECLARED_PROPOSITION.get(fact_type)
        if proposition is not None:
            item["proposition"] = proposition
    return item


def _sli_statement_linked_borrowings(
    identity: tuple[str, str, str], *, state: FindingState, fact_map: Mapping[str, Any],
    finding_ids: frozenset[str] | set[str],
) -> set[str]:
    """Borrowings this form's statement-link facts name, current or historical.

    A borrowing's answers belong in ``said.history`` when its link to this
    form is current or historical -- never only when the *answer itself* is
    in the same currency slice being collected. The caller unions this over
    current and displaced finding ids before filtering either slice.
    """
    borrowings: set[str] = set()
    for finding_id in finding_ids:
        finding = state.findings.get(finding_id)
        if not isinstance(finding, Mapping):
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id not in _SLI_STATEMENT_LINK_TYPES:
            continue
        keys = {str(name): str(value) for name, value in dict(fact.keys).items()}
        if not _sli_on_statement(keys, identity):
            continue
        borrowing = keys.get("borrowing")
        if isinstance(borrowing, str) and borrowing:
            borrowings.add(borrowing)
    return borrowings


def _sli_collect_said(
    identity: tuple[str, str, str], *, state: FindingState, fact_map: Mapping[str, Any],
    finding_ids: frozenset[str] | set[str], linked_borrowings: frozenset[str] | set[str],
) -> tuple[list[dict[str, Any]], list[tuple[str, Mapping[str, Any], Any]], dict[str, str]]:
    """Person's answers on this form, plus any older-source hits. Box 1 and box 2 stay out.

    ``linked_borrowings`` decides which borrowing-keyed answers belong to this
    form; it is computed by the caller from current *and* historical
    statement-link facts, so a displaced answer on a borrowing whose
    inclusion stays current is not dropped for lack of a historical link row
    of its own. The returned mapping carries each item's own borrowing key
    (from its fact's identity keys, never from a label or sentence), for the
    caller to decide denial-wording association -- it is not part of the
    serialized said item.
    """
    answers: list[dict[str, Any]] = []
    borrowing_by_finding: dict[str, str] = {}
    older_hits: list[tuple[str, Mapping[str, Any], Any]] = []
    statement_rows: list[tuple[str, Mapping[str, Any], Any]] = []
    for finding_id in finding_ids:
        finding = state.findings.get(finding_id)
        if not isinstance(finding, Mapping):
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None:
            continue
        keys = {str(name): str(value) for name, value in dict(fact.keys).items()}
        fact_type = fact.fact_type_id
        on_statement = _sli_on_statement(keys, identity)
        if not on_statement and fact_type not in _SLI_BORROWING_LINK_TYPES:
            continue
        if fact_type == _SLI_OLDER_SOURCE and on_statement:
            older_hits.append((finding_id, finding, fact))
            continue
        if fact_type in _SLI_WITNESS_FACT_TYPES or fact_type == _SLI_SOURCE_CLOSURE:
            continue
        if fact_type.startswith("tax.us.2025.f1098e.") and on_statement:
            if fact_type not in _SLI_ELIGIBILITY_FACT_TYPES:
                raise PresentationModelError(f"unclassified form fact {fact_type} on this statement")
            statement_rows.append((finding_id, finding, fact))
        elif fact_type in _SLI_STATEMENT_LINK_TYPES and on_statement:
            statement_rows.append((finding_id, finding, fact))
            borrowing = keys.get("borrowing")
            if isinstance(borrowing, str) and borrowing:
                borrowing_by_finding[finding_id] = borrowing
    for said_id, said_finding, said_fact in statement_rows:
        answers.append(_sli_said_item(said_id, said_finding, said_fact, state=state))
    for finding_id in finding_ids:
        finding = state.findings.get(finding_id)
        if not isinstance(finding, Mapping):
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id not in _SLI_BORROWING_LINK_TYPES:
            continue
        borrowing = {str(name): str(value) for name, value in dict(fact.keys).items()}.get("borrowing")
        if borrowing not in linked_borrowings:
            continue
        if isinstance(borrowing, str) and borrowing:
            borrowing_by_finding[finding_id] = borrowing
        answers.append(_sli_said_item(finding_id, finding, fact, state=state))
    answers.sort(key=lambda item: item["findingId"])
    return answers, older_hits, borrowing_by_finding


def _sli_support_basis(
    support_finding: Mapping[str, Any], *, resolved_members: Sequence[Mapping[str, Any]],
    publications_by_id: Mapping[str, Mapping[str, Any]], state: FindingState, fact_map: Mapping[str, Any],
) -> dict[str, Any]:
    basis, rule_pin = _exact_rule_basis(
        support_finding, resolved_members=resolved_members, expected_rule_id=_SLI_SUPPORT_RULE_ID,
    )
    if basis is None:
        raise PresentationModelError(f"{_SLI_SUPPORT_RULE_ID}@{rule_pin['version']} has no declared basis to show")
    return {
        "ruleId": _SLI_SUPPORT_RULE_ID,
        "ruleVersion": str(rule_pin.get("version")),
        "assumed": list(basis["assumed"]),
        "leftWithPerson": list(basis["left_with_person"]),
        "answers": _sli_basis_answers(
            support_finding, publications_by_id=publications_by_id, state=state, fact_map=fact_map,
        ),
    }


def _sli_cover_basis(
    combined_finding: Mapping[str, Any], *, resolved_members: Sequence[Mapping[str, Any]],
    stands_in_for: list[str], older_source: tuple[str, Mapping[str, Any], Any],
) -> dict[str, Any]:
    basis, rule_pin = _exact_rule_basis(
        combined_finding, resolved_members=resolved_members, expected_rule_id=_SLI_COMBINED_RULE_ID,
    )
    if basis is None:
        raise PresentationModelError(
            f"{_SLI_COMBINED_RULE_ID}@{rule_pin.get('version')} has no declared basis to show",
        )
    if any(_SLI_SUPPORT_BOX_ASSUMPTION in sentence for sentence in basis["assumed"]):
        raise PresentationModelError("cover basis reuses the support rule's box 1 assumption")
    source_id, source_finding, _source_fact = older_source
    if str(source_finding.get("value")) != "yes":
        raise PresentationModelError("a cover credit has no current older yes")
    return {
        "ruleId": _SLI_COMBINED_RULE_ID,
        "ruleVersion": str(rule_pin.get("version")),
        "standsInFor": list(stands_in_for),
        "assumed": list(basis["assumed"]),
        "leftWithPerson": list(basis["left_with_person"]),
        "answers": [{
            "findingId": source_id,
            "factType": _SLI_OLDER_SOURCE,
            "response": "yes",
            "proposition": _SLI_OLDER_PROPOSITION,
        }],
    }


def _sli_policy_account(
    *,
    identity: tuple[str, str, str],
    support_value: Any,
    standing_value: Any,
    support_finding: Mapping[str, Any] | None,
    status: Mapping[str, Any],
    state: FindingState,
    current: frozenset[str],
    displaced: set[str],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    resolved_members: Sequence[Mapping[str, Any]],
    fact_map: Mapping[str, Any],
    wide_map: Mapping[str, Any],
    older_finding: Mapping[str, Any],
    combined_finding: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    older_value = str(older_finding.get("value"))
    combined_value = str(combined_finding.get("value"))
    if older_value not in _SLI_OLDER_VALUES:
        raise PresentationModelError(f"older-answer publication value {older_value!r} is not a declared value")
    linked_borrowings = (
        _sli_statement_linked_borrowings(identity, state=state, fact_map=wide_map, finding_ids=current)
        | _sli_statement_linked_borrowings(identity, state=state, fact_map=wide_map, finding_ids=displaced)
    )
    current_answers, current_older, current_borrowing_by_finding = _sli_collect_said(
        identity, state=state, fact_map=wide_map, finding_ids=current, linked_borrowings=linked_borrowings,
    )
    history, displaced_older, _history_borrowing_by_finding = _sli_collect_said(
        identity, state=state, fact_map=wide_map, finding_ids=displaced, linked_borrowings=linked_borrowings,
    )
    if len(current_older) > 1:
        raise PresentationModelError("more than one current older answer on this form")
    older_answer: dict[str, Any] = {
        "value": older_value,
        "findingId": str(older_finding.get("id")),
    }
    if current_older:
        source_id, source_finding, _fact = current_older[0]
        if older_value != str(source_finding.get("value")):
            raise PresentationModelError("older-answer publication does not match the current source finding")
        if source_id == older_answer["findingId"]:
            raise PresentationModelError("older-answer publication is not distinct from its source finding")
        older_answer["currency"] = "current"
        older_answer["sourceFactType"] = _SLI_OLDER_SOURCE
        older_answer["sourceFindingId"] = source_id
    elif displaced_older:
        source_id, _source_finding, _fact = displaced_older[0]
        older_answer["currency"] = "history"
        older_answer["sourceFactType"] = _SLI_OLDER_SOURCE
        older_answer["sourceFindingId"] = source_id
    elif older_value == "absent":
        older_answer["currency"] = "absent"
    else:
        raise PresentationModelError("older-answer publication has no source finding")

    denial = any(item["factType"] == _SLI_DENIED for item in current_answers)
    # Which borrowing(s) a current denial names, from the denial fact's own
    # identity keys -- never from this item's label or sentence text. A
    # "recorded, not used" entry is worded as denied only for its own
    # borrowing's answers, so an affirmed borrowing's missing detail is
    # never hidden behind an unrelated borrowing's denial.
    denied_borrowings = {
        current_borrowing_by_finding[item["findingId"]]
        for item in current_answers
        if item["factType"] == _SLI_DENIED and item["findingId"] in current_borrowing_by_finding
    }
    has_other_link = any(
        item["factType"] in _SLI_LINK_TYPES and item["factType"] != _SLI_DENIED for item in current_answers
    )
    if status["kind"] == "named-by-reason" or combined_value != "none":
        kind = "nothing"
    elif support_value == _SLI_SUPPORTED_VALUE:
        kind = "plain-case"
    elif older_value != "yes":
        raise PresentationModelError(
            f"combined none row is not a plain case and the older answer is {older_value!r}",
        )
    elif denial:
        kind = "older-yes-cover"
    elif standing_value == "no-loan-link" and not has_other_link:
        kind = "older-method"
    elif standing_value in _SLI_STANDS_IN_FOR or has_other_link:
        kind = "older-yes-cover"
    else:
        raise PresentationModelError(
            f"combined none row has no cover class for standing {standing_value!r}",
        )

    stands_in_for: list[str] | None = None
    if kind == "older-method":
        stands_in_for = [_SLI_METHOD_SENTENCE]
    elif kind == "older-yes-cover":
        # The cover names the reason this form's own standing leaves open
        # (missing detail, a withdrawal, and so on) whenever the standing
        # itself names one -- a denial elsewhere on the form never displaces
        # that reason (Track 2 repair, defect 1). The denial sentence is
        # used only when the standing itself has nothing else to name
        # (the whole-form "no current affirmed inclusion" case), and only
        # when a denial is in fact what is current.
        sentence = _SLI_STANDS_IN_FOR.get(str(standing_value))
        if sentence is None:
            if not denied_borrowings:
                raise PresentationModelError(
                    f"cover row has no stands-in-for sentence for standing {standing_value!r}",
                )
            sentence = _SLI_DENIAL_STANDS
        stands_in_for = [sentence]

    recorded: list[dict[str, str]] = []
    if kind in ("plain-case", "nothing") and older_value == "yes":
        recorded.append(_sli_not_used(
            str(older_finding.get("id")), f"{_SLI_NOT_USED} Older yes on this form.",
        ))
    if kind == "nothing" and support_value == _SLI_SUPPORTED_VALUE:
        for item in current_answers:
            if item["factType"] not in _SLI_LINK_TYPES:
                continue
            recorded.append(_sli_recorded_line(item, denied=False))
    if kind == "older-yes-cover" and denied_borrowings:
        for item in current_answers:
            if item["factType"] not in (_SLI_LOAN_FACT_TYPE, _SLI_ENROLL_FACT_TYPE):
                continue
            # Scoped to the denied borrowing's own answers (Track 2 repair,
            # defect 1): an affirmed borrowing's answers on the same form
            # never carry another borrowing's denial wording.
            item_borrowing = current_borrowing_by_finding.get(item["findingId"])
            if item_borrowing not in denied_borrowings:
                continue
            recorded.append(_sli_recorded_line(item, denied=True))
    recorded.sort(key=lambda item: item["findingId"])

    basis: dict[str, Any] | None = None
    if kind == "plain-case":
        if support_finding is None:
            raise PresentationModelError("plain-case-supported row has no support publication to walk")
        basis = _sli_support_basis(
            support_finding, resolved_members=resolved_members, publications_by_id=publications_by_id,
            state=state, fact_map=fact_map,
        )
    elif kind in ("older-yes-cover", "older-method"):
        if not current_older or older_value != "yes":
            raise PresentationModelError("a cover credit has no current older yes")
        if stands_in_for is None:
            raise PresentationModelError("a cover credit has nothing it stands in for")
        basis = _sli_cover_basis(
            combined_finding, resolved_members=resolved_members, stands_in_for=stands_in_for,
            older_source=current_older[0],
        )

    account = {
        "said": {"olderAnswer": older_answer, "current": current_answers, "history": history},
        "used": {
            "kind": kind,
            "combined": combined_value,
            "combinedFindingId": str(combined_finding.get("id")),
        },
        "recordedNotUsed": recorded,
    }
    return account, basis


def _validate_said_item(item: Any, path: str) -> None:
    _require_keys(item, frozenset({"findingId", "factType", "response"}), frozenset({"proposition"}), path)
    for key in ("findingId", "factType", "response"):
        if not isinstance(item[key], str) or not item[key]:
            raise PresentationModelError(f"{path}.{key}: expected non-empty string")
    if item["factType"] in _SLI_WITNESS_FACT_TYPES:
        raise PresentationModelError(f"{path}: a form witness is not something the person said")
    if "proposition" in item and (not isinstance(item["proposition"], str) or not item["proposition"]):
        raise PresentationModelError(f"{path}.proposition: expected non-empty string")
    if item["factType"] == _SLI_DENIED and item.get("proposition") != _SLI_DENIAL_PROPOSITION:
        raise PresentationModelError(f"{path}: a denial must say this form does not include that borrowing")


def _validate_line21_account(row: Mapping[str, Any], path: str) -> None:
    if "account" not in row and "statementKeys" not in row:
        return
    keys = row.get("statementKeys")
    key_path = f"{path}.statementKeys"
    if not isinstance(keys, Mapping):
        raise PresentationModelError(f"{key_path}: expected lender, statement, and taxYear")
    _require_keys(keys, frozenset({"lender", "statement", "taxYear"}), frozenset(), key_path)
    for key in ("lender", "statement", "taxYear"):
        if not isinstance(keys[key], str) or not keys[key]:
            raise PresentationModelError(f"{key_path}.{key}: expected non-empty string")
    if "account" not in row:
        raise PresentationModelError(f"{path}: account requires statementKeys")
    account = row["account"]
    account_path = f"{path}.account"
    _require_keys(account, frozenset({"said", "used", "recordedNotUsed"}), frozenset(), account_path)
    said = account["said"]
    said_path = f"{account_path}.said"
    _require_keys(said, frozenset({"olderAnswer", "current", "history"}), frozenset(), said_path)
    older = said["olderAnswer"]
    older_path = f"{said_path}.olderAnswer"
    _require_keys(
        older, frozenset({"value", "findingId", "currency"}),
        frozenset({"sourceFactType", "sourceFindingId"}), older_path,
    )
    if older["value"] not in _SLI_OLDER_VALUES:
        raise PresentationModelError(f"{older_path}.value: expected a declared older-answer value")
    if older["currency"] not in ("current", "history", "absent"):
        raise PresentationModelError(f"{older_path}.currency: expected current, history, or absent")
    if not isinstance(older["findingId"], str) or not older["findingId"]:
        raise PresentationModelError(f"{older_path}.findingId: expected non-empty string")
    if older["currency"] == "absent":
        if "sourceFindingId" in older or "sourceFactType" in older:
            raise PresentationModelError(f"{older_path}: an absent older answer has no source finding")
    else:
        if older.get("sourceFactType") != _SLI_OLDER_SOURCE:
            raise PresentationModelError(f"{older_path}.sourceFactType: expected the older-answer source fact")
        if not isinstance(older.get("sourceFindingId"), str) or not older["sourceFindingId"]:
            raise PresentationModelError(f"{older_path}.sourceFindingId: expected non-empty string")
        if older["sourceFindingId"] == older["findingId"]:
            raise PresentationModelError(f"{older_path}: the publication is not distinct from its source finding")
    for key in ("current", "history"):
        items = said[key]
        if not isinstance(items, list):
            raise PresentationModelError(f"{said_path}.{key}: expected a list")
        for index, item in enumerate(items):
            _validate_said_item(item, f"{said_path}.{key}[{index}]")
    used = account["used"]
    used_path = f"{account_path}.used"
    _require_keys(used, frozenset({"kind", "combined", "combinedFindingId"}), frozenset(), used_path)
    if used["kind"] not in _SLI_USED_KINDS:
        raise PresentationModelError(f"{used_path}.kind: expected a declared kind")
    if not isinstance(used["combined"], str) or not used["combined"]:
        raise PresentationModelError(f"{used_path}.combined: expected non-empty string")
    if not isinstance(used["combinedFindingId"], str) or not used["combinedFindingId"]:
        raise PresentationModelError(f"{used_path}.combinedFindingId: expected non-empty string")
    recorded = account["recordedNotUsed"]
    recorded_path = f"{account_path}.recordedNotUsed"
    if not isinstance(recorded, list):
        raise PresentationModelError(f"{recorded_path}: expected a list")
    for index, item in enumerate(recorded):
        item_path = f"{recorded_path}[{index}]"
        _require_keys(item, frozenset({"findingId", "text"}), frozenset(), item_path)
        if not isinstance(item["findingId"], str) or not item["findingId"]:
            raise PresentationModelError(f"{item_path}.findingId: expected non-empty string")
        text = item["text"]
        if (
            not isinstance(text, str) or not text.startswith(_SLI_NOT_USED)
            or "replaced" in text or "tax.us." in text
        ):
            raise PresentationModelError(f"{item_path}.text: expected a plain Recorded, not used sentence")
    kind = used["kind"]
    basis = row.get("basis")
    if kind == "nothing":
        if "basis" in row:
            raise PresentationModelError(f"{path}: a blocked form shows no favorable basis")
        if row.get("support") == _SLI_SUPPORTED_VALUE and not recorded:
            raise PresentationModelError(
                f"{path}: plain-case detail on a blocked form was not marked recorded, not used",
            )
    elif kind == "plain-case":
        if not isinstance(basis, Mapping) or basis.get("ruleId") != _SLI_SUPPORT_RULE_ID or "standsInFor" in basis:
            raise PresentationModelError(f"{path}: a plain-case row must show the support rule's basis")
    elif kind in ("older-yes-cover", "older-method"):
        if not isinstance(basis, Mapping) or basis.get("ruleId") != _SLI_COMBINED_RULE_ID:
            raise PresentationModelError(f"{path}: a cover row must show the combined rule's basis")
        stands = basis.get("standsInFor")
        if not isinstance(stands, list) or not stands or not all(isinstance(item, str) and item for item in stands):
            raise PresentationModelError(f"{path}.basis.standsInFor: expected a non-empty list of sentences")
        assumed = basis.get("assumed") or []
        if any(isinstance(sentence, str) and _SLI_SUPPORT_BOX_ASSUMPTION in sentence for sentence in assumed):
            raise PresentationModelError(f"{path}: cover basis reuses the support rule's box 1 assumption")
        if kind == "older-method":
            method = any("is the method" in sentence for sentence in stands)
            stand_in = any("stands in for" in sentence for sentence in stands)
            if stand_in or not method:
                raise PresentationModelError(f"{path}: the older yes is the method, not a stand-in")
        elif not all("stands in for" in sentence for sentence in stands):
            raise PresentationModelError(f"{path}: a cover must say what the older yes stands in for")
    if older["value"] == "yes" and kind in ("plain-case", "nothing"):
        if not any(item["findingId"] == older["findingId"] for item in recorded):
            raise PresentationModelError(f"{path}: the older yes was not marked recorded, not used")


def _sli_line21_explanation(
    *,
    run_id: str,
    workspace_revision: int | None,
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    publications: Sequence[Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    sections: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    if workspace_revision is None:
        return None
    if not any(member.get("id") == _SLI_SUPPORT_RULE_ID for member in resolved_members):
        return None

    from packages.kernel.currency import compute_currency
    from packages.kernel.facts import facts_of

    line21_section = next(
        (s for s in sections if s["field"].get("binds_symbol") == _SLI_LINE21_SYMBOL), None,
    )
    if line21_section is None:
        return None
    resolved = line21_section["resolved"]
    reasons = resolved.get("reasons") or []

    fact_map = facts_of(state.fact_state)
    wide_map = facts_of(state.fact_state, include_displaced=True)
    currency = compute_currency(state)
    current = currency.current_finding_ids
    displaced = set(currency.displaced_finding_ids) - set(current)
    combined_adopted = _sli_combined_adopted(resolved_members)

    publications_by_symbol: dict[str, Mapping[str, Any]] = {}
    for publication in publications:
        finding = publication.finding
        symbol = finding.get("symbol") if isinstance(finding, Mapping) else None
        if isinstance(symbol, str):
            publications_by_symbol[symbol] = finding

    identities: dict[tuple[str, str, str], dict[str, str]] = {}
    for finding_id in current:
        finding = state.findings.get(finding_id)
        if finding is None:
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id != _SLI_BOX1_FACT_TYPE:
            continue
        identity = _sli_statement_identity(fact.keys)
        if identity is not None:
            identities.setdefault(identity, dict(fact.keys))

    reason_identities: dict[int, tuple[str, str, str] | None] = {}
    for index, reason in enumerate(reasons):
        fact_id = reason.get("factId") if isinstance(reason, Mapping) else None
        identity = None
        if isinstance(fact_id, str):
            fact = fact_map.get(fact_id)
            if fact is not None:
                identity = _sli_statement_identity(fact.keys)
                if identity is not None:
                    identities.setdefault(identity, dict(fact.keys))
        reason_identities[index] = identity

    if not identities:
        return None

    rows: list[dict[str, Any]] = []
    for identity in sorted(identities):
        keys = identities[identity]
        matching = sorted(index for index, found in reason_identities.items() if found == identity)
        if not matching and len(identities) == 1:
            matching = sorted(index for index, found in reason_identities.items() if found is None)
        status: dict[str, Any] = (
            {"kind": "named-by-reason", "reasonIndices": matching} if matching else {"kind": "no-reason"}
        )
        box1_fact_id = fact_id_for(_SLI_BOX1_FACT_TYPE, (
            ("lender", identity[0]), ("statement", identity[1]), ("tax-year", identity[2]),
        ))
        support_finding = publications_by_symbol.get(f"{_SLI_CONCLUSION_SYMBOL}|{box1_fact_id}")
        standing_finding = publications_by_symbol.get(f"{_SLI_STANDING_SYMBOL}|{box1_fact_id}")
        support_value = support_finding.get("value") if support_finding is not None else None
        standing_value = standing_finding.get("value") if standing_finding is not None else None
        line1_publication = publications_by_symbol.get(_SLI_LINE1_SUBTOTAL_SYMBOL)
        amount = _sli_line1_amount_for(
            identity, line1_publication=line1_publication, state=state, fact_map=fact_map,
        )
        row: dict[str, Any] = {
            "statementLabel": _statement_label(keys, state),
            "loans": _sli_statement_loans(identity, state=state, fact_map=fact_map, current=current),
            "status": status,
        }
        if amount is not None:
            row["amount"] = _numeric_value(amount, symbol=f"{_SLI_BOX1_FACT_TYPE}|{box1_fact_id}")
        if support_value is not None:
            row["support"] = str(support_value)
        if standing_value is not None:
            row["standing"] = str(standing_value)
        older_finding = publications_by_symbol.get(f"{_SLI_OLDER_SYMBOL}|{box1_fact_id}")
        combined_finding = publications_by_symbol.get(f"{_SLI_COMBINED_SYMBOL}|{box1_fact_id}")
        # A form the combined rule did not publish keeps today's basis. Refusing
        # the presentation there would change a line 21 result that is already settled.
        if combined_adopted and older_finding is not None and combined_finding is not None:
            row["statementKeys"] = {
                "lender": identity[0],
                "statement": identity[1],
                "taxYear": identity[2],
            }
            account, basis = _sli_policy_account(
                identity=identity,
                support_value=support_value,
                standing_value=standing_value,
                support_finding=support_finding,
                status=status,
                state=state,
                current=current,
                displaced=displaced,
                publications_by_id=publications_by_id,
                resolved_members=resolved_members,
                fact_map=fact_map,
                wide_map=wide_map,
                older_finding=older_finding,
                combined_finding=combined_finding,
            )
            row["account"] = account
            if basis is not None:
                row["basis"] = basis
        elif support_value == _SLI_SUPPORTED_VALUE and status["kind"] == "no-reason":
            if support_finding is None:
                raise PresentationModelError("plain-case-supported row has no support publication to walk")
            row["basis"] = _sli_support_basis(
                support_finding, resolved_members=resolved_members,
                publications_by_id=publications_by_id, state=state, fact_map=fact_map,
            )
        rows.append(row)

    block: dict[str, Any] = {
        "schema": LINE21_EXPLANATION_VERSION,
        "runId": run_id,
        "workspaceRevision": workspace_revision,
        "rows": rows,
    }

    if resolved.get("disposition") in ("published_value", "computed_zero"):
        line1_publication = publications_by_symbol.get(_SLI_LINE1_SUBTOTAL_SYMBOL)
        if line1_publication is None:
            raise PresentationModelError("a published or zero line 21 requires the worksheet line 1 publication")
        line21_finding = (resolved.get("act") or {}).get("finding") or {}
        parameters: list[dict[str, Any]] = []
        total_income: Any = None
        for pin in line21_finding.get("pins", []) or []:
            if not isinstance(pin, Mapping):
                continue
            if pin.get("role") == "parameter":
                parameter = next(
                    (m for m in resolved_members if m.get("schema") == "parameter-declaration.v1"
                     and m.get("id") == pin.get("id") and m.get("version") == pin.get("version")),
                    None,
                )
                if parameter is None:
                    raise PresentationModelError(
                        f"parameter pin {pin.get('id')!r}@{pin.get('version')!r} has no exact resolved declaration",
                    )
                values = parameter.get("values")
                if isinstance(values, Mapping):
                    filing_status = _sli_filing_status_value(state)
                    if filing_status not in values:
                        raise PresentationModelError(
                            f"parameter {pin.get('id')!r} has no entry for filing status {filing_status!r}",
                        )
                    value = values[filing_status]
                else:
                    value = values
                parameter_entry: dict[str, Any] = {"id": pin["id"], "version": pin["version"], "value": value}
                for key in ("label", "title"):
                    if isinstance(parameter.get(key), str) and parameter[key]:
                        parameter_entry[key] = parameter[key]
                        break
                parameters.append(parameter_entry)
            elif isinstance(pin.get("id"), str) and pin["id"].startswith("finding:derived:"):
                publication = publications_by_id.get(pin["id"])
                if publication is not None and publication.get("symbol") == _SLI_TOTAL_INCOME_SYMBOL:
                    total_income = publication.get("value")
        working: dict[str, Any] = {
            "lineOneSubtotal": _numeric_value(line1_publication["value"], symbol=_SLI_LINE1_SUBTOTAL_SYMBOL),
            "parameters": parameters,
            "value": resolved["value"],
        }
        if total_income is not None:
            working["totalIncome"] = _numeric_value(total_income, symbol=_SLI_TOTAL_INCOME_SYMBOL)
        block["working"] = working

    return block


def _validate_line21_explanation(value: Any) -> None:
    path = "$.line21Explanation"
    _require_keys(
        value, frozenset({"schema", "runId", "workspaceRevision", "rows"}), frozenset({"working"}), path,
    )
    if value["schema"] != LINE21_EXPLANATION_VERSION:
        raise PresentationModelError(f"{path}.schema: expected {LINE21_EXPLANATION_VERSION!r}")
    if not isinstance(value["runId"], str) or not value["runId"]:
        raise PresentationModelError(f"{path}.runId: expected non-empty string")
    if isinstance(value["workspaceRevision"], bool) or not isinstance(value["workspaceRevision"], int):
        raise PresentationModelError(f"{path}.workspaceRevision: expected an integer")
    rows = value["rows"]
    if not isinstance(rows, list) or not rows:
        raise PresentationModelError(f"{path}.rows: expected a non-empty list")
    for index, row in enumerate(rows):
        rp = f"{path}.rows[{index}]"
        _require_keys(
            row, frozenset({"statementLabel", "loans", "status"}),
            frozenset({"amount", "support", "standing", "basis", "statementKeys", "account"}), rp,
        )
        label = row["statementLabel"]
        if not isinstance(label, dict) or not all(isinstance(v, str) and v for v in label.values()) \
                or set(label) - {"lender", "statement", "taxYear"}:
            raise PresentationModelError(f"{rp}.statementLabel: expected lender/statement/taxYear strings")
        if not isinstance(row["loans"], list) or not all(isinstance(v, str) and v for v in row["loans"]):
            raise PresentationModelError(f"{rp}.loans: expected a list of non-empty strings")
        status = row["status"]
        if not isinstance(status, dict) or status.get("kind") not in ("no-reason", "named-by-reason"):
            raise PresentationModelError(f"{rp}.status: expected a recognized status")
        if status["kind"] == "no-reason":
            _require_keys(status, frozenset({"kind"}), frozenset(), f"{rp}.status")
        else:
            _require_keys(status, frozenset({"kind", "reasonIndices"}), frozenset(), f"{rp}.status")
            indices = status["reasonIndices"]
            if not isinstance(indices, list) or not indices or not all(
                isinstance(i, int) and not isinstance(i, bool) and i >= 0 for i in indices
            ):
                raise PresentationModelError(f"{rp}.status.reasonIndices: expected a non-empty list of indices")
        if "amount" in row and (not isinstance(row["amount"], (int, float)) or isinstance(row["amount"], bool)):
            raise PresentationModelError(f"{rp}.amount: expected a number")
        for key in ("support", "standing"):
            if key in row and (not isinstance(row[key], str) or not row[key]):
                raise PresentationModelError(f"{rp}.{key}: expected non-empty string")
        if "basis" in row:
            basis = row["basis"]
            bp = f"{rp}.basis"
            _require_keys(
                basis, frozenset({"ruleId", "ruleVersion", "assumed", "leftWithPerson", "answers"}),
                frozenset({"standsInFor"}), bp,
            )
            if "standsInFor" in basis:
                stands = basis["standsInFor"]
                if not isinstance(stands, list) or not stands or not all(
                    isinstance(item, str) and item for item in stands
                ):
                    raise PresentationModelError(f"{bp}.standsInFor: expected a non-empty list of sentences")
            for key in ("ruleId", "ruleVersion"):
                if not isinstance(basis[key], str) or not basis[key]:
                    raise PresentationModelError(f"{bp}.{key}: expected non-empty string")
            for key in ("assumed", "leftWithPerson"):
                if not isinstance(basis[key], list) or not all(isinstance(v, str) and v for v in basis[key]):
                    raise PresentationModelError(f"{bp}.{key}: expected a list of non-empty strings")
            answers = basis["answers"]
            if not isinstance(answers, list):
                raise PresentationModelError(f"{bp}.answers: expected a list")
            for ai, answer in enumerate(answers):
                ap = f"{bp}.answers[{ai}]"
                _require_keys(answer, frozenset({"findingId", "factType", "response"}), frozenset({"proposition"}), ap)
                for key in ("findingId", "factType", "response"):
                    if not isinstance(answer[key], str) or not answer[key]:
                        raise PresentationModelError(f"{ap}.{key}: expected non-empty string")
                if "proposition" in answer and (not isinstance(answer["proposition"], str) or not answer["proposition"]):
                    raise PresentationModelError(f"{ap}.proposition: expected non-empty string")
        _validate_line21_account(row, rp)
    if "working" in value:
        working = value["working"]
        wp = f"{path}.working"
        _require_keys(working, frozenset({"lineOneSubtotal", "parameters", "value"}), frozenset({"totalIncome"}), wp)
        if not isinstance(working["lineOneSubtotal"], (int, float)) or isinstance(working["lineOneSubtotal"], bool):
            raise PresentationModelError(f"{wp}.lineOneSubtotal: expected a number")
        if "totalIncome" in working and (
            not isinstance(working["totalIncome"], (int, float)) or isinstance(working["totalIncome"], bool)
        ):
            raise PresentationModelError(f"{wp}.totalIncome: expected a number")
        if not isinstance(working["value"], (int, float)) or isinstance(working["value"], bool):
            raise PresentationModelError(f"{wp}.value: expected a number")
        parameters = working["parameters"]
        if not isinstance(parameters, list):
            raise PresentationModelError(f"{wp}.parameters: expected a list")
        for pi, parameter in enumerate(parameters):
            pp = f"{wp}.parameters[{pi}]"
            _require_keys(parameter, frozenset({"id", "version", "value"}), frozenset({"label", "title"}), pp)
            for key in ("id", "version"):
                if not isinstance(parameter[key], str) or not parameter[key]:
                    raise PresentationModelError(f"{pp}.{key}: expected non-empty string")
            if not isinstance(parameter["value"], (str, int, float)) or isinstance(parameter["value"], bool):
                raise PresentationModelError(f"{pp}.value: expected a string or number")
            for key in ("label", "title"):
                if key in parameter and (not isinstance(parameter[key], str) or not parameter[key]):
                    raise PresentationModelError(f"{pp}.{key}: expected a non-empty string")


def _mortgage_interest_explanation(
    *, resolved_members: Sequence[Mapping[str, Any]], state: FindingState,
    publications: Sequence[Any], publications_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Project one completed, current mortgage account from the saved run."""
    from packages.kernel.currency import compute_currency
    from packages.kernel.facts import facts_of

    fact_map = facts_of(state.fact_state)
    current = compute_currency(state).current_finding_ids
    reason_publications = [
        pub.finding for pub in publications
        if isinstance(pub.finding, Mapping) and str(pub.finding.get("symbol", "")).startswith(_MORTGAGE_REASON_SYMBOL + "|")
    ]
    amount_publications = [
        pub.finding for pub in publications
        if isinstance(pub.finding, Mapping) and pub.finding.get("symbol") == _MORTGAGE_AMOUNT_SYMBOL
    ]

    def identity_from_pins(finding: Mapping[str, Any]) -> tuple[str, str, str] | None:
        found: set[tuple[str, str, str]] = set()
        for pin in finding.get("pins", []) or []:
            if not isinstance(pin, Mapping) or pin.get("role") != "input":
                continue
            source = state.findings.get(str(pin.get("id")))
            fact = fact_map.get(str(source.get("fact_id"))) if source is not None else None
            if fact is None or fact.fact_type_id != _MORTGAGE_BOX1_FACT_TYPE:
                continue
            keys = dict(fact.keys)
            values = (keys.get("payer"), keys.get("statement"), keys.get("tax-year"))
            if all(isinstance(value, str) and value for value in values):
                found.add((str(values[0]), str(values[1]), str(values[2])))
        if len(found) > 1:
            raise PresentationModelError("mortgage result pins more than one statement")
        return next(iter(found)) if found else None

    reason_rows = [(finding, identity_from_pins(finding)) for finding in reason_publications]
    amount_rows = [(finding, identity_from_pins(finding)) for finding in amount_publications]

    # No completed pair and multiple statements remain outside this singleton
    # account. Once both completed publications exist, identity must join exactly.
    if len(reason_rows) > 1 or len(amount_rows) > 1:
        return None
    if not reason_rows or not amount_rows:
        return None
    reason_publication, reason_identity = reason_rows[0]
    amount_publication, amount_identity = amount_rows[0]
    if reason_identity is None or reason_identity != amount_identity:
        raise PresentationModelError("completed mortgage reason and amount do not share one recorded statement identity")
    ident = reason_identity
    reason_finding = reason_publication
    amount_finding = amount_publication
    reason = str(reason_finding.get("value"))
    if reason not in {"qualified", *_MORTGAGE_COMPLETED_ZERO_REASONS}:
        return None

    reason_basis, reason_pin = _exact_rule_basis(
        reason_publication, resolved_members=resolved_members, expected_rule_id=_MORTGAGE_REASON_RULE_ID,
    )
    amount_basis, amount_pin = _exact_rule_basis(
        amount_publication, resolved_members=resolved_members, expected_rule_id=_MORTGAGE_AMOUNT_RULE_ID,
    )
    reason_rule = next(member for member in resolved_members
                       if member.get("id") == reason_pin["id"] and member.get("version") == reason_pin["version"])
    def mappings(value: Any) -> list[Mapping[str, Any]]:
        found: list[Mapping[str, Any]] = []
        if isinstance(value, Mapping):
            found.append(value)
            for nested in value.values():
                found.extend(mappings(nested))
        elif isinstance(value, list):
            for nested in value:
                found.extend(mappings(nested))
        return found

    output_types = {
        (node["fact_type"].get("id"), node["fact_type"].get("version"))
        for node in mappings(reason_rule.get("value"))
        if node.get("op") == "category_literal" and isinstance(node.get("fact_type"), Mapping)
        and node["fact_type"].get("id") == _MORTGAGE_REASON_SYMBOL
    }
    if len(output_types) != 1:
        raise PresentationModelError("the pinned mortgage reason rule does not establish one exact output category type")
    reason_type_id, reason_type_version = next(iter(output_types))
    exact_reason_type = [
        fact_type for member in resolved_members
        for fact_type in ([member] if str(member.get("schema", "")).startswith("fact-type.") else
                          [item for item in member.get("fact_types", []) if isinstance(item, Mapping)]
                          if str(member.get("schema", "")).startswith("bundle.") else [])
        if fact_type.get("id") == reason_type_id and fact_type.get("version") == reason_type_version
    ]
    if len(exact_reason_type) != 1:
        raise PresentationModelError("the pinned mortgage reason category type is not uniquely resolved")
    value_schema = exact_reason_type[0].get("value_schema")
    entries = value_schema.get("oneOf") if isinstance(value_schema, Mapping) else None
    descriptions = {
        item.get("const"): item.get("description") for item in entries if isinstance(item, Mapping)
        and isinstance(item.get("const"), str) and isinstance(item.get("description"), str)
    } if isinstance(entries, list) else {}
    description = descriptions.get(reason)
    if not description:
        raise PresentationModelError(f"the mortgage reason value {reason!r} has no declared description")
    answers = _mortgage_basis_answers(
        reason_publication, publications_by_id=publications_by_id, state=state, fact_map=fact_map,
        resolved_members=resolved_members, reason_rule=reason_rule,
    )
    box1_pins = [pin for pin in reason_finding.get("pins", []) or []
                 if isinstance(pin, Mapping) and pin.get("role") == "input"
                 and pin.get("id") in state.findings
                 and (fact := fact_map.get(str(state.findings[pin["id"]].get("fact_id")))) is not None
                 and fact.fact_type_id == _MORTGAGE_BOX1_FACT_TYPE]
    if len(box1_pins) != 1:
        raise PresentationModelError("completed mortgage reason must pin exactly one recorded box 1 amount")
    box1_source = state.findings[box1_pins[0]["id"]]
    box1_title = state.fact_state.fact_types[_MORTGAGE_BOX1_FACT_TYPE]["title"]
    account: dict[str, Any] = {
        "statementKeys": {"payer": ident[0], "statement": ident[1], "taxYear": ident[2]},
        "statementLabel": _statement_label({"lender": ident[0], "statement": ident[1], "tax-year": ident[2]}, state),
        "reportedInterest": {
            "value": _numeric_value(box1_source.get("value"), symbol=_MORTGAGE_BOX1_FACT_TYPE),
            "sourceFindingId": box1_pins[0]["id"], "sourceFactType": _MORTGAGE_BOX1_FACT_TYPE,
            "title": box1_title,
        },
        "deductibleAmount": _numeric_value(amount_finding.get("value"), symbol=_MORTGAGE_AMOUNT_SYMBOL),
        "reason": reason,
        "description": description,
        **answers,
        "reasonRule": {"id": reason_pin["id"], "version": reason_pin["version"]},
        "amountRule": {"id": amount_pin["id"], "version": amount_pin["version"]},
    }
    if reason == "qualified":
        if amount_basis is None:
            raise PresentationModelError("the pinned mortgage amount rule has no declared basis")
        account["basis"] = {key: list(amount_basis[key]) for key in ("said", "derived", "assumed", "left_with_person")}
    return {"schema": MORTGAGE_EXPLANATION_VERSION, "accounts": [account]}


def _validate_mortgage_interest_explanation(value: Any) -> None:
    path = "$.mortgageInterestExplanation"
    _require_keys(value, frozenset({"schema", "accounts"}), frozenset(), path)
    if value["schema"] != MORTGAGE_EXPLANATION_VERSION:
        raise PresentationModelError(f"{path}.schema: unsupported explanation version")
    accounts = value["accounts"]
    if not isinstance(accounts, list) or len(accounts) != 1:
        raise PresentationModelError(f"{path}.accounts: expected one bounded statement account")
    account = accounts[0]
    _require_keys(account, frozenset({"statementKeys", "statementLabel", "reportedInterest", "deductibleAmount", "reason", "description", "sourceDocuments", "personAnswers", "declaredDefaults", "reasonRule", "amountRule"}), frozenset({"basis"}), f"{path}.accounts[0]")
    keys = account["statementKeys"]
    _require_keys(keys, frozenset({"payer", "statement", "taxYear"}), frozenset(), f"{path}.accounts[0].statementKeys")
    if not all(isinstance(keys[key], str) and keys[key] for key in keys):
        raise PresentationModelError(f"{path}.accounts[0].statementKeys: expected non-empty strings")
    label = account["statementLabel"]
    if not isinstance(label, dict) or set(label) - {"lender", "statement", "taxYear"} or not all(isinstance(v, str) and v for v in label.values()):
        raise PresentationModelError(f"{path}.accounts[0].statementLabel: malformed label")
    reported = account["reportedInterest"]
    _require_keys(reported, frozenset({"value", "sourceFindingId", "sourceFactType", "title"}), frozenset(), f"{path}.accounts[0].reportedInterest")
    if not isinstance(reported["value"], (int, float)) or isinstance(reported["value"], bool) or not math.isfinite(reported["value"]) or reported["value"] < 0:
        raise PresentationModelError(f"{path}.accounts[0].reportedInterest.value: expected non-negative number")
    if reported["sourceFactType"] != _MORTGAGE_BOX1_FACT_TYPE or not all(
        isinstance(reported[key], str) and reported[key] for key in ("sourceFindingId", "title")
    ):
        raise PresentationModelError(f"{path}.accounts[0].reportedInterest: malformed box 1 source")
    if not isinstance(account["deductibleAmount"], (int, float)) or isinstance(account["deductibleAmount"], bool) or not math.isfinite(account["deductibleAmount"]):
        raise PresentationModelError(f"{path}.accounts[0].deductibleAmount: expected published number")
    reason = account["reason"]
    if reason not in {"qualified", *_MORTGAGE_COMPLETED_ZERO_REASONS}:
        raise PresentationModelError(f"{path}.accounts[0].reason: not a completed conclusion")
    for key in ("description",):
        if not isinstance(account[key], str) or not account[key]:
            raise PresentationModelError(f"{path}.accounts[0].{key}: expected non-empty string")
    for key in ("reasonRule", "amountRule"):
        _require_keys(account[key], frozenset({"id", "version"}), frozenset(), f"{path}.accounts[0].{key}")
        if not all(isinstance(account[key][field], str) and account[key][field] for field in ("id", "version")):
            raise PresentationModelError(f"{path}.accounts[0].{key}: malformed rule pin")
    if account["reasonRule"]["id"] != _MORTGAGE_REASON_RULE_ID or account["amountRule"]["id"] != _MORTGAGE_AMOUNT_RULE_ID:
        raise PresentationModelError(f"{path}.accounts[0]: unexpected producing rule")
    if reason in _MORTGAGE_COMPLETED_ZERO_REASONS and account["deductibleAmount"] != 0:
        raise PresentationModelError(f"{path}.accounts[0]: a justified-zero reason requires the published zero")
    if reason == "qualified" and account["deductibleAmount"] < 0:
        raise PresentationModelError(f"{path}.accounts[0]: a qualified amount cannot be negative")
    for group_name in ("sourceDocuments", "personAnswers", "declaredDefaults"):
        group = account[group_name]
        if not isinstance(group, list):
            raise PresentationModelError(f"{path}.accounts[0].{group_name}: expected list")
        for index, item in enumerate(group):
            ip = f"{path}.accounts[0].{group_name}[{index}]"
            _require_keys(item, frozenset({"findingId", "factType", "title", "response", "origin"}), frozenset({"responseLabel"}), ip)
            if not all(isinstance(item[key], str) and item[key] for key in ("findingId", "factType", "title", "response")):
                raise PresentationModelError(f"{ip}: malformed current support value")
            if "responseLabel" in item and (not isinstance(item["responseLabel"], str) or not item["responseLabel"]):
                raise PresentationModelError(f"{ip}.responseLabel: expected a non-empty content description")
            origin = item["origin"]
            if group_name == "declaredDefaults":
                _require_keys(origin, frozenset({"kind", "parameter"}), frozenset(), f"{ip}.origin")
                if origin["kind"] != "declared-default":
                    raise PresentationModelError(f"{ip}.origin: expected declared default")
                _require_keys(origin["parameter"], frozenset({"id", "version"}), frozenset(), f"{ip}.origin.parameter")
                if not all(isinstance(origin["parameter"][key], str) and origin["parameter"][key] for key in ("id", "version")):
                    raise PresentationModelError(f"{ip}.origin.parameter: malformed exact pin")
            else:
                _require_keys(origin, frozenset({"kind", "findingId"}), frozenset(), f"{ip}.origin")
                if origin["kind"] != "recorded" or origin["findingId"] != item["findingId"]:
                    raise PresentationModelError(f"{ip}.origin: malformed recorded source")
                if (group_name == "sourceDocuments") != (".box" in item["factType"]):
                    raise PresentationModelError(f"{ip}: source-document/person-answer classification mismatch")
    if reason == "qualified":
        basis = account.get("basis")
        if not isinstance(basis, dict) or set(basis) != {"said", "derived", "assumed", "left_with_person"}:
            raise PresentationModelError(f"{path}.accounts[0].basis: qualified result requires all four groups")
        if any(not isinstance(basis[key], list) or not all(isinstance(item, str) and item for item in basis[key]) for key in basis):
            raise PresentationModelError(f"{path}.accounts[0].basis: malformed basis group")
    elif "basis" in account:
        raise PresentationModelError(f"{path}.accounts[0]: justified zero cannot reuse qualified basis")


_MORTGAGE_BORROWING_EXPLANATION_VERSION = "mortgage-borrowing-explanation.v4"
_MORTGAGE_BORROWING_EXPLANATION_COMPARISON_VERSIONS = frozenset({
    "mortgage-borrowing-explanation.v3", "mortgage-borrowing-explanation.v4",
})
_MORTGAGE_BORROWING_EXPLANATION_LEGACY_VERSIONS = frozenset({
    "mortgage-borrowing-explanation.v1", "mortgage-borrowing-explanation.v2",
})
_MORTGAGE_REPORT_LINK_TYPES = {
    "tax.us.2025.f1098.borrowing-inclusion": "affirmed",
    "tax.us.2025.f1098.borrowing-denied": "denied",
    "tax.us.2025.f1098.borrowing-unresolved": "cannot-tell",
    "tax.us.2025.f1098.borrowing-withdrawn": "withdrawn",
}
_MORTGAGE_LOCAL_FACT_TYPES = frozenset({
    "tax.us.2025.f1098.filing-unit-owns-home",
    "tax.us.2025.f1098.shared-main-home",
    "tax.us.2025.f1098.home-is-collateral",
    "tax.us.2025.f1098.paid-the-interest",
    "tax.us.2025.f1098.owes-the-loan",
    "tax.us.2025.f1098.no-one-else-owes-it",
    "tax.us.2025.f1098.what-the-money-paid-for",
    "tax.us.2025.f1098.this-is-the-original-loan",
    "tax.us.2025.f1098.mortgage-credit-certificate-received",
})
_MORTGAGE_SHARED_CONFLICTS = {
    "tax.us.2025.f1098.owes-the-loan": (
        "tax.us.2025.mortgage.shared-owes-the-loan", "Who owes this borrowing?", None,
    ),
    "tax.us.2025.f1098.no-one-else-owes-it": (
        "tax.us.2025.mortgage.shared-no-one-else-owes-it", "Does anyone else owe this borrowing?", None,
    ),
    "tax.us.2025.f1098.what-the-money-paid-for": (
        "tax.us.2025.mortgage.shared-proceeds-use", "What did this borrowing's proceeds pay for?", None,
    ),
    "tax.us.2025.f1098.this-is-the-original-loan": (
        "tax.us.2025.mortgage.shared-original-loan", "Is this the original loan?", None,
    ),
    "tax.us.2025.f1098.mortgage-credit-certificate-received": (
        "tax.us.2025.mortgage.shared-credit-certificate", "Was a mortgage credit certificate received?",
        {"yes": "received", "no": "not-received", "cannot-tell": "cannot-tell"},
    ),
}


def _mortgage_support_slot(fact_type_id: str, keys: Mapping[str, Any]) -> str:
    """Name one recorded-claim slot. Extra identity keys keep sibling facts distinct."""
    extra = [
        (name, keys[name]) for name in sorted(keys)
        if name not in {"borrowing", "tax-year"}
        and isinstance(keys.get(name), str) and keys[name]
    ]
    if not extra:
        return fact_type_id
    packed = ",".join(f"{name}={value}" for name, value in extra)
    return f"{fact_type_id}|{packed}"


def _mortgage_claim_statement_label(keys: Mapping[str, Any], state: FindingState) -> str | None:
    """Card heading for a claim that belongs to one statement, or none.

    The report card joins the recorded statement label, the recorded payer
    label, and the tax year, dropping any part that is blank. A claim with a
    statement identity uses that same heading. A borrowing-wide claim has no
    statement key and stays unlabeled.
    """
    statement = keys.get("statement")
    if not isinstance(statement, str) or not statement:
        return None
    label_keys = {
        name: value for name, value in keys.items()
        if isinstance(name, str) and isinstance(value, str)
    }
    recorded = _statement_label(label_keys, state)
    parts = [recorded.get("statement"), recorded.get("lender"), recorded.get("taxYear")]
    label = ", ".join(part for part in parts if part)
    return label or None


def _mortgage_borrowing_explanation(
    *, run_id: str, workspace_revision: int | None, resolved_members: Sequence[Mapping[str, Any]], state: FindingState,
    publications: Sequence[Any], dispositions: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Project current borrowing/report support from this run's recorded state.

    This block is intentionally a bounded evidence ledger, not an eligibility
    calculation. Every row is keyed from a current recorded fact identity; no
    report identity is parsed from a display suffix and no workspace is read.
    """
    from packages.kernel.currency import compute_currency
    from packages.kernel.facts import facts_of

    if not any(member.get("id") == "tax.us.2025.mortgage-borrowing" and member.get("version") == "v1"
               and member.get("schema") == "bundle.v2" for member in resolved_members):
        return None

    fact_map = facts_of(state.fact_state)
    currency = compute_currency(state)
    current = currency.current_finding_ids
    current_findings = [
        (finding_id, state.findings[finding_id], fact_map.get(str(state.findings[finding_id].get("fact_id"))))
        for finding_id in current if finding_id in state.findings
    ]
    source_reports: dict[tuple[str, str, str], dict[str, Any]] = {}
    for source_id, source, source_fact in current_findings:
        if source_fact is None or source_fact.fact_type_id != _MORTGAGE_BOX1_FACT_TYPE:
            continue
        keys = dict(source_fact.keys)
        payer, statement, tax_year = (keys.get(key) for key in ("payer", "statement", "tax-year"))
        if not all(isinstance(item, str) and item for item in (payer, statement, tax_year)):
            raise PresentationModelError("current Form 1098 box 1 source has incomplete identity")
        source_ident = (str(payer), str(statement), str(tax_year))
        if source_ident in source_reports:
            raise PresentationModelError("multiple current Form 1098 box 1 findings share one exact report identity")
        entity_label = _statement_label(keys, state)
        source_reports[source_ident] = {
            "payer": source_ident[0], "statement": source_ident[1], "taxYear": source_ident[2],
            "statementLabel": entity_label,
            "reportedInterest": {"findingId": source_id, "value": source.get("value")},
            "boxObservations": [],
            "reasonChain": None, "localAnswers": [], "relationships": [], "effectiveAnswers": [],
            "paymentComparisons": [],
        }
    reports: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    orphan_relationships: list[dict[str, Any]] = []
    for finding_id, finding, fact in current_findings:
        if fact is not None and fact.fact_type_id in _MORTGAGE_BOX_FACT_TYPES and fact.fact_type_id != _MORTGAGE_BOX1_FACT_TYPE:
            keys = dict(fact.keys)
            report_ident = (keys.get("payer"), keys.get("statement"), keys.get("tax-year"))
            if report_ident in source_reports:
                source_reports[report_ident]["boxObservations"].append({
                    "findingId": finding_id, "factType": fact.fact_type_id,
                    "value": finding.get("value"),
                })
        if fact is None or fact.fact_type_id not in _MORTGAGE_REPORT_LINK_TYPES:
            continue
        keys = dict(fact.keys)
        if not all(isinstance(keys.get(key), str) and keys[key] for key in ("payer", "statement", "tax-year", "borrowing")):
            raise PresentationModelError("current mortgage report relationship has incomplete identity")
        relationship_ident = (keys["borrowing"], keys["payer"], keys["statement"], keys["tax-year"])
        report_ident = (relationship_ident[1], relationship_ident[2], relationship_ident[3])
        relationship = {"borrowing": relationship_ident[0], "findingId": finding_id, "factType": fact.fact_type_id,
                        "response": str(finding.get("value")),
                        "disposition": _MORTGAGE_REPORT_LINK_TYPES[fact.fact_type_id]}
        if report_ident in source_reports:
            source_reports[report_ident]["relationships"].append(relationship)
        else:
            orphan_relationships.append({**relationship, "payer": relationship_ident[1], "statement": relationship_ident[2], "taxYear": relationship_ident[3]})
        row = reports.setdefault(relationship_ident, {"borrowing": relationship_ident[0], "report": {
            "payer": relationship_ident[1], "statement": relationship_ident[2], "taxYear": relationship_ident[3],
            "relationship": relationship,
            "reportedInterest": None, "reasonChain": None, "localAnswers": [], "effectiveAnswers": [],
            "paymentComparisons": [],
        }})
        existing = row["report"]["relationship"]
        if existing["factType"] != fact.fact_type_id:
            raise PresentationModelError("multiple current mortgage relationship outcomes for one report and borrowing")
        box1 = [
            (source_id, source, source_fact) for source_id, source, source_fact in current_findings
            if source_fact is not None and source_fact.fact_type_id == _MORTGAGE_BOX1_FACT_TYPE
            and dict(source_fact.keys) == {"payer": relationship_ident[1], "statement": relationship_ident[2], "tax-year": relationship_ident[3]}
        ]
        if len(box1) > 1:
            raise PresentationModelError("multiple current box 1 sources for one exact report")
        if box1:
            source_id, source, _ = box1[0]
            row["report"]["reportedInterest"] = {"findingId": source_id, "value": source.get("value")}
        local = [
            (source_id, source, source_fact) for source_id, source, source_fact in current_findings
            if source_fact is not None and source_fact.fact_type_id in _MORTGAGE_LOCAL_FACT_TYPES
            and dict(source_fact.keys) == {"payer": relationship_ident[1], "statement": relationship_ident[2], "tax-year": relationship_ident[3]}
        ]
        row["report"]["localAnswers"] = [
            {"findingId": source_id, "factType": source_fact.fact_type_id, "value": source.get("value"),
             "title": _mortgage_answer_description(source_fact.fact_type_id, source.get("value"), state)[0],
             "valueLabel": _mortgage_answer_description(source_fact.fact_type_id, source.get("value"), state)[1]}
            for source_id, source, source_fact in sorted(local, key=lambda item: (item[2].fact_type_id, item[0]))
        ]
        if report_ident in source_reports:
            source_reports[report_ident]["localAnswers"] = list(row["report"]["localAnswers"])

    for report_ident, report in source_reports.items():
        if report["localAnswers"]:
            continue
        exact_keys = {"payer": report_ident[0], "statement": report_ident[1], "tax-year": report_ident[2]}
        report["localAnswers"] = [
            {"findingId": source_id, "factType": source_fact.fact_type_id, "value": source.get("value"),
             "title": _mortgage_answer_description(source_fact.fact_type_id, source.get("value"), state)[0],
             "valueLabel": _mortgage_answer_description(source_fact.fact_type_id, source.get("value"), state)[1]}
            for source_id, source, source_fact in sorted(
                [(source_id, source, source_fact) for source_id, source, source_fact in current_findings
                 if source_fact is not None and source_fact.fact_type_id in _MORTGAGE_LOCAL_FACT_TYPES
                 and dict(source_fact.keys) == exact_keys],
                key=lambda item: (item[2].fact_type_id, item[0]),
            )
        ]

    if not reports and not source_reports and not orphan_relationships:
        return None
    derived: list[Mapping[str, Any]] = []
    reason_findings: list[Mapping[str, Any]] = []
    for publication in publications:
        finding = publication.finding
        if not isinstance(finding, Mapping) or not isinstance(finding.get("symbol"), str):
            continue
        symbol = finding["symbol"]
        if symbol.startswith("tax.us.2025.f1098.effective-"):
            derived.append(finding)
        elif symbol.startswith("tax.us.2025.f1098.residence-interest-reason|"):
            reason_findings.append(finding)
    for report_ident, report in source_reports.items():
        report_source_id = report["reportedInterest"]["findingId"]
        matching_reasons = [
            finding for finding in reason_findings
            if any(isinstance(pin, Mapping) and pin.get("role") == "input" and pin.get("id") == report_source_id
                   for pin in cast(Sequence[Any], finding.get("pins", []) or []))
        ]
        if len(matching_reasons) > 1:
            raise PresentationModelError("multiple current mortgage reason results pin one exact report source")
        if matching_reasons:
            reason = matching_reasons[0]
            report["reasonChain"] = {"findingId": reason.get("id"), "value": reason.get("value"),
                                      "pins": list(reason.get("pins", []))}
    effective_outputs = {
        str(member.get("publishes")): member
        for member in resolved_members
        if isinstance(member.get("publishes"), str)
        and member["publishes"].startswith("tax.us.2025.f1098.effective-")
    }
    for relationship_ident, row in reports.items():
        report_ident = (relationship_ident[1], relationship_ident[2], relationship_ident[3])
        report_keys = {"payer": relationship_ident[1], "statement": relationship_ident[2], "tax-year": relationship_ident[3], "borrowing": relationship_ident[0]}
        for derived_finding in derived:
            output = str(derived_finding["symbol"]).partition("|")[0]
            declaration = effective_outputs.get(output)
            subject = declaration.get("subject") if isinstance(declaration, Mapping) else None
            subject_type = subject.get("id") if isinstance(subject, Mapping) else None
            subject_keys = report_keys if subject_type == "tax.us.2025.f1098.borrowing-inclusion" else {
                key: value for key, value in report_keys.items() if key != "borrowing"
            }
            subject_facts = [fact for fact in fact_map.values()
                             if subject_type is not None and fact.fact_type_id == subject_type
                             and dict(fact.keys) == subject_keys]
            if (len(subject_facts) == 1
                    and derived_finding.get("symbol") == f"{output}|{subject_facts[0].fact_id}"):
                # The complete expected symbol comes from the declaration's
                # output and its exact existing subject fact identity. The
                # selected local branch need not have read/pinned that subject.
                finding_id = cast(str, derived_finding.get("id"))
                row["report"]["effectiveAnswers"].append({
                    "findingId": finding_id, "factType": output,
                    "value": derived_finding.get("value"), "pins": list(derived_finding.get("pins", [])),
                    "title": _mortgage_answer_description(output, derived_finding.get("value"), state)[0],
                    "valueLabel": _mortgage_answer_description(output, derived_finding.get("value"), state)[1],
                })
                if report_ident in source_reports:
                    source_reports[report_ident]["effectiveAnswers"].append({
                        "borrowing": relationship_ident[0], "findingId": finding_id,
                        "factType": output, "value": derived_finding.get("value"),
                        "pins": list(derived_finding.get("pins", [])),
                        "title": _mortgage_answer_description(output, derived_finding.get("value"), state)[0],
                        "valueLabel": _mortgage_answer_description(output, derived_finding.get("value"), state)[1],
                    })
                continue
            # For non-subject-scoped outputs, an actual exact inclusion pin is
            # still required to establish the report/borrowing relationship.
            matching_link = False
            for pin in cast(Sequence[Any], derived_finding.get("pins", []) or []):
                pin_source_id = pin.get("id") if isinstance(pin, Mapping) else None
                pin_source = state.findings.get(pin_source_id) if isinstance(pin_source_id, str) else None
                source_fact = fact_map.get(str(pin_source["fact_id"])) if isinstance(pin_source, Mapping) else None
                if source_fact is not None and source_fact.fact_type_id == "tax.us.2025.f1098.borrowing-inclusion" and dict(source_fact.keys) == report_keys:
                    matching_link = True
                    break
            if not matching_link:
                continue
            finding_id = cast(str, derived_finding.get("id"))
            row["report"]["effectiveAnswers"].append({
                "findingId": finding_id, "factType": str(derived_finding["symbol"]).partition("|")[0],
                "value": derived_finding.get("value"), "pins": list(derived_finding.get("pins", [])),
                "title": _mortgage_answer_description(str(derived_finding["symbol"]).partition("|")[0], derived_finding.get("value"), state)[0],
                "valueLabel": _mortgage_answer_description(str(derived_finding["symbol"]).partition("|")[0], derived_finding.get("value"), state)[1],
            })
            if report_ident in source_reports:
                source_reports[report_ident]["effectiveAnswers"].append({
                    "borrowing": relationship_ident[0], "findingId": finding_id,
                    "factType": str(derived_finding["symbol"]).partition("|")[0],
                    "value": derived_finding.get("value"), "pins": list(derived_finding.get("pins", [])),
                    "title": _mortgage_answer_description(str(derived_finding["symbol"]).partition("|")[0], derived_finding.get("value"), state)[0],
                    "valueLabel": _mortgage_answer_description(str(derived_finding["symbol"]).partition("|")[0], derived_finding.get("value"), state)[1],
                })
        row["report"]["effectiveAnswers"].sort(key=lambda item: item["factType"])

    from packages.tax.mortgage_borrowing_recording import current_mortgage_payment_comparison_applicability

    comparison_readings = current_mortgage_payment_comparison_applicability(
        (), None, state=state, currency=currency, lattice=fact_map,
    )
    # The applicability reader emits comparisons in finding-id order.
    for reading in comparison_readings:
        statement = reading.get("statement")
        if not isinstance(statement, Mapping):
            continue
        report_key_values = [statement.get(key) for key in ("payer", "statement", "tax-year")]
        if not all(isinstance(item, str) and item for item in report_key_values):
            continue
        report_ident = cast(tuple[str, str, str], tuple(report_key_values))
        reading_finding_id = reading.get("finding_id")
        comparison_finding = state.findings.get(reading_finding_id) if isinstance(reading_finding_id, str) else None
        comparison_evidence_ids = comparison_finding.get("evidence_ids") if comparison_finding is not None else None
        comparison_evidence_id = (comparison_evidence_ids[0] if isinstance(comparison_evidence_ids, list)
                                  and len(comparison_evidence_ids) == 1 else None)
        evidence = state.evidence.get(comparison_evidence_id) if isinstance(comparison_evidence_id, str) else None
        evidence_value = evidence.evidence if evidence is not None else {}
        evidence_content_raw = evidence_value.get("content", {}) if isinstance(evidence_value, Mapping) else {}
        evidence_content = evidence_content_raw if isinstance(evidence_content_raw, Mapping) else {}
        peer = evidence_content.get("peer_statement")
        peer_available = isinstance(peer, Mapping) and all(
            isinstance(peer.get(key), str) and peer.get(key)
            for key in ("payer", "statement", "tax-year")
        )
        if not peer_available:
            peer = None
        fact = fact_map.get(str(reading.get("fact_id")))
        fact_type_id = fact.fact_type_id if fact is not None else ""
        title, value_label = _mortgage_answer_description(fact_type_id, reading.get("value"), state)
        comparison_support = reading.get("comparison_support")
        support_ids: list[str] = []
        if isinstance(comparison_support, Mapping):
            for report_support in comparison_support.get("reports", []):
                if isinstance(report_support, Mapping):
                    for key in ("box1_finding_id", "inclusion_finding_id"):
                        if isinstance(report_support.get(key), str):
                            support_ids.append(report_support[key])
            if isinstance(comparison_support.get("recognition_finding_id"), str):
                support_ids.append(comparison_support["recognition_finding_id"])
        applicability = reading.get("applicability")
        if not peer_available:
            explanation = ("This recorded comparison cannot be used because the peer report identity is unavailable. "
                           "No answer about whether the payments are separate has been inferred.")
        elif applicability != "current":
            explanation = ("This saved answer no longer matches the current report, source, link, or recognition support. "
                           "It is not used; review the current pair and answer again if it still applies.")
        elif reading.get("value") == "different-payments":
            explanation = "This answer affirms that all payments on this report are separate from the named peer report."
        elif reading.get("value") == "copy-or-correction":
            explanation = "This report is a copy or correction; correct the existing report instead of adding its payments again."
        elif reading.get("value") == "cannot-tell":
            explanation = "The payment comparison is uncertain, so the two-report total is withheld."
        else:
            explanation = "This payment-comparison answer was withdrawn and does not support a total."
        entry = {
            "findingId": reading.get("finding_id"), "value": reading.get("value"), "title": title,
            "valueLabel": value_label, "peer": dict(cast(Mapping[str, Any], peer)) if peer_available else None,
            "peerIdentityStatus": "present" if peer_available else "unavailable",
            "applicability": applicability, "supportFindingIds": sorted(set(support_ids)),
            "explanation": explanation,
        }
        if report_ident in source_reports:
            source_reports[report_ident]["paymentComparisons"].append(entry)
        for relationship_ident, report_row in reports.items():
            if relationship_ident[1:] == report_ident and relationship_ident[0] == reading.get("borrowing"):
                report_row["report"]["paymentComparisons"].append(entry)

    support: dict[str, dict[str, Any]] = {}
    for finding_id, finding, fact in current_findings:
        if fact is None:
            continue
        keys = dict(fact.keys)
        borrowing = keys.get("borrowing")
        if not isinstance(borrowing, str):
            continue
        if (fact.fact_type_id.startswith("tax.us.2025.mortgage.")
                or fact.fact_type_id in {
                    "tax.us.2025.f1098.borrowing-year-ceiling",
                    "tax.us.2025.mortgage.continuing-borrowing",
                    "tax.us.2025.mortgage.continuing-borrowing-denied",
                    "tax.us.2025.mortgage.continuing-borrowing-unresolved",
                    "tax.us.2025.mortgage.continuing-borrowing-withdrawn",
                }):
            slot = _mortgage_support_slot(fact.fact_type_id, keys)
            bucket = support.setdefault(borrowing, {})
            if slot in bucket:
                raise PresentationModelError(
                    "multiple current mortgage claims share one explanation slot"
                )
            title, value_label = _mortgage_answer_description(fact.fact_type_id, finding.get("value"), state)
            claim: dict[str, Any] = {
                "findingId": finding_id, "value": finding.get("value"), "keys": keys,
                "title": title, "valueLabel": value_label,
            }
            statement_label = _mortgage_claim_statement_label(keys, state)
            if statement_label is not None:
                claim["statementLabel"] = statement_label
            bucket[slot] = claim
    conflicts_by_report: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for relationship_ident, row in reports.items():
        borrowing = relationship_ident[0]
        borrowing_label = _recorded_entity_label(borrowing, state)
        borrowing_answers = support.get(borrowing, {})
        conflicts = []
        # Keep conflicts in the same question order as the local answers.
        for local in row["report"]["localAnswers"]:
            shared_type, question, normalization = _MORTGAGE_SHARED_CONFLICTS.get(
                str(local["factType"]), ("", "", None))
            shared = borrowing_answers.get(shared_type)
            if not shared_type or shared is None:
                continue
            local_value = normalization.get(local["value"], local["value"]) if normalization else local["value"]
            if local_value == shared["value"]:
                continue
            conflicts.append({
                "question": question,
                "borrowing": borrowing,
                "borrowingLabel": borrowing_label,
                "local": {"scope": "this exact Form 1098", "findingId": local["findingId"],
                          "factType": local["factType"], "value": local["value"],
                          "valueLabel": local.get("valueLabel")},
                "shared": {
                    "scope": f"this named borrowing ({borrowing_label}) for 2025",
                    "findingId": shared["findingId"],
                    "factType": shared_type, "value": shared["value"],
                    "valueLabel": shared.get("valueLabel"),
                },
                "correctionGuidance": (
                    "Review both answers. Correct the answer at the scope where it is wrong; "
                    "the application does not choose which account is accurate."
                ),
            })
        row["report"]["answerConflicts"] = conflicts
        report_ident = (relationship_ident[1], relationship_ident[2], relationship_ident[3])
        if report_ident in source_reports:
            conflicts_by_report.setdefault(report_ident, []).extend(conflicts)
    for report_ident, merged in conflicts_by_report.items():
        merged.sort(key=lambda item: (
            str(item["local"]["factType"]), item["borrowing"],
            str(item["local"]["findingId"]), str(item["shared"]["findingId"]),
        ))
        source_reports[report_ident]["answerConflicts"] = merged
    # Keep saved pins, findings, dispositions and content in their source
    # sequence (the producing finding, run ledger or resolved package).
    amounts = [dict(row) for row in dispositions if row.get("artifact_id") == "tax.us.2025.rule.f1098-line8a"]
    if (source_reports or orphan_relationships) and len(amounts) != 1:
        raise PresentationModelError(f"mortgage report projection requires one exact line-8a disposition, found {len(amounts)}")
    # Preserve the actual published line-8a finding separately from the run
    # disposition. A disposition says whether the producer ran; it is not the
    # numeric result or its consumed provenance. Inapplicable/blocked results
    # have no publication and are deliberately not filled from a subtotal.
    line8a_findings: list[dict[str, Any]] = []
    for publication in publications:
        finding = publication.finding
        if not isinstance(finding, Mapping) or finding.get("symbol") != "tax.us.2025.schedule-a.line8a":
            continue
        saved_finding = dict(finding)
        saved_finding["value"] = _numeric_value(
            finding.get("value"), symbol="tax.us.2025.schedule-a.line8a"
        )
        line8a_findings.append(saved_finding)
    published_by_id = {
        str(publication.finding["id"]): publication.finding
        for publication in publications
        if isinstance(publication.finding, Mapping) and isinstance(publication.finding.get("id"), str)
    }
    consumed_ids: set[str] = set()
    pending = [str(pin["id"]) for finding in line8a_findings
               for pin in finding.get("pins", []) if isinstance(pin, Mapping) and isinstance(pin.get("id"), str)]
    while pending:
        finding_id = pending.pop()
        if finding_id in consumed_ids:
            continue
        consumed_ids.add(finding_id)
        upstream = published_by_id.get(finding_id)
        if isinstance(upstream, Mapping):
            pending.extend(str(pin["id"]) for pin in upstream.get("pins", [])
                           if isinstance(pin, Mapping) and isinstance(pin.get("id"), str))
    for row in reports.values():
        for answer in row["report"]["effectiveAnswers"]:
            answer["consumption"] = "consumed" if answer["findingId"] in consumed_ids else "available-not-consumed"
    for report in source_reports.values():
        # Order the assembled rows here. The current-finding walk also
        # selects rows, so reordering that walk could change membership.
        report["boxObservations"].sort(
            key=lambda item: (_MORTGAGE_BOX_NUMBERS[item["factType"]], item["findingId"]),
        )
        report["relationships"].sort(
            key=lambda item: (item["borrowing"], item["factType"], item["findingId"]),
        )
        report["effectiveAnswers"].sort(
            key=lambda item: (item["borrowing"], item["factType"], item["findingId"]),
        )
        for answer in report["effectiveAnswers"]:
            answer["consumption"] = "consumed" if answer["findingId"] in consumed_ids else "available-not-consumed"
    chain_publications = []
    for publication in publications:
        finding = publication.finding
        if not isinstance(finding, Mapping) or not isinstance(finding.get("symbol"), str):
            continue
        symbol = finding["symbol"]
        if (symbol.startswith("tax.us.2025.mortgage.")
                or symbol.startswith("tax.us.2025.f1098.effective-")
                or symbol.startswith("tax.us.2025.f1098.residence-interest-reason|")
                or symbol.startswith("tax.us.2025.f1098.principal-within-ceiling|")
                or symbol == "tax.us.2025.schedule-a.line8a"):
            chain_publications.append(dict(finding))
    chain_output_prefixes = (
        "tax.us.2025.mortgage.", "tax.us.2025.f1098.effective-",
        "tax.us.2025.f1098.residence-interest-reason", "tax.us.2025.f1098.principal-within-ceiling",
    )
    chain_rule_ids = {str(member["id"]) for member in resolved_members
                      if isinstance(member.get("id"), str)
                      and (member.get("publishes") == "tax.us.2025.schedule-a.line8a"
                           or isinstance(member.get("publishes"), str)
                           and member["publishes"].startswith(chain_output_prefixes))}
    chain_dispositions = [dict(row) for row in dispositions if row.get("artifact_id") in chain_rule_ids]
    chain_content = [dict(member) for member in resolved_members
                     if member.get("id") in chain_rule_ids
                     or member.get("id") == "tax.us.2025.f1098.mortgage-interest-limit"]
    consumed_by_borrowing = {
        borrowing: sorted(claim["findingId"] for claim in claims.values()
                          if claim["findingId"] in consumed_ids)
        for borrowing, claims in support.items()
    }
    return {
        "schema": _MORTGAGE_BORROWING_EXPLANATION_VERSION,
        "runId": run_id,
        "workspaceRevision": workspace_revision,
        "reports": [row for _, row in sorted(source_reports.items())],
        "orphanRelationships": sorted(orphan_relationships, key=lambda item: (
            item["payer"], item["statement"], item["taxYear"], item["borrowing"],
            item["factType"], item["findingId"],
        )),
        "line8aDispositions": amounts,
        "line8aFindings": line8a_findings,
        "calculationChain": {"publications": chain_publications, "dispositions": chain_dispositions,
                             "resolvedContent": chain_content},
        "groups": [{"borrowing": borrowing,
                    "borrowingLabel": _recorded_entity_label(borrowing, state),
                    "recordedApplicableClaims": dict(sorted(support.get(borrowing, {}).items())),
                    "consumedFindingIds": consumed_by_borrowing.get(borrowing, []),
                    "reportKeys": [{"payer": relationship_ident[1], "statement": relationship_ident[2], "taxYear": relationship_ident[3]}
                                   for relationship_ident in sorted(reports) if relationship_ident[0] == borrowing and (relationship_ident[1], relationship_ident[2], relationship_ident[3]) in source_reports]}
                   for borrowing in sorted({relationship_ident[0] for relationship_ident in reports} | set(support))],
    }


def _validate_mortgage_borrowing_explanation(value: Any) -> None:
    path = "$.mortgageBorrowingExplanation"
    schema_version = value.get("schema") if isinstance(value, Mapping) else None
    legacy = schema_version == "mortgage-borrowing-explanation.v1"
    comparison_version = schema_version in _MORTGAGE_BORROWING_EXPLANATION_COMPARISON_VERSIONS
    required = {"schema", "runId", "workspaceRevision", "reports", "orphanRelationships", "line8aDispositions", "line8aFindings", "groups"}
    if not legacy:
        required.add("calculationChain")
    _require_keys(value, frozenset(required), frozenset(), path)
    if value["schema"] not in (_MORTGAGE_BORROWING_EXPLANATION_COMPARISON_VERSIONS
                                | _MORTGAGE_BORROWING_EXPLANATION_LEGACY_VERSIONS) or not isinstance(value["runId"], str) or not value["runId"]:
        raise PresentationModelError(f"{path}: unsupported schema or missing run id")
    if value["workspaceRevision"] is not None and (not isinstance(value["workspaceRevision"], int) or value["workspaceRevision"] < 0):
        raise PresentationModelError(f"{path}.workspaceRevision: expected non-negative integer or null")
    groups = value["groups"]
    if not isinstance(groups, list):
        raise PresentationModelError(f"{path}.groups: expected list")
    reports = value["reports"]
    if not isinstance(reports, list):
        raise PresentationModelError(f"{path}.reports: expected list")
    report_keys: set[tuple[str, str, str]] = set()
    for index, report in enumerate(reports):
        rp = f"{path}.reports[{index}]"
        report_keys_required = {"payer", "statement", "taxYear", "reportedInterest", "reasonChain", "localAnswers", "relationships", "effectiveAnswers"}
        if not legacy:
            report_keys_required |= {"statementLabel", "boxObservations"}
        if comparison_version:
            report_keys_required.add("paymentComparisons")
        _require_keys(report, frozenset(report_keys_required),
                      frozenset() if legacy else frozenset({"answerConflicts"} | ({"paymentComparisons"} if not comparison_version else set())), rp)
        key = tuple(report.get(field) for field in ("payer", "statement", "taxYear"))
        if not all(isinstance(item, str) and item for item in key) or key in report_keys:
            raise PresentationModelError(f"{rp}: malformed or duplicate current report identity")
        report_keys.add(key)
        source = report["reportedInterest"]
        _require_keys(source, frozenset({"findingId", "value"}), frozenset(), f"{rp}.reportedInterest")
        if (not isinstance(source["findingId"], str) or not source["findingId"]
                or not isinstance(source["value"], (int, float)) or isinstance(source["value"], bool)
                or not math.isfinite(float(source["value"])) or source["value"] < 0):
            raise PresentationModelError(f"{rp}.reportedInterest: malformed Box 1 source")
        if not legacy and (
            not isinstance(report["statementLabel"], dict)
            or any(key not in {"lender", "statement", "taxYear"} or not isinstance(label, str) or not label
                   for key, label in report["statementLabel"].items())
            or report["statementLabel"].get("taxYear") not in (None, report["taxYear"])
            or not isinstance(report["boxObservations"], list)
        ):
            raise PresentationModelError(f"{rp}: malformed report label or Box 2/3 observations")
        for bindex, observation in enumerate(report.get("boxObservations", [])):
            bp = f"{rp}.boxObservations[{bindex}]"
            _require_keys(observation, frozenset({"findingId", "factType", "value"}), frozenset(), bp)
            if observation["factType"] not in (_MORTGAGE_BOX_FACT_TYPES - {_MORTGAGE_BOX1_FACT_TYPE}) or not isinstance(observation["findingId"], str) or not observation["findingId"]:
                raise PresentationModelError(f"{bp}: malformed Box 2/3 source observation")
            if observation["factType"] == "tax.us.2025.f1098.box2-outstanding-principal":
                if (not isinstance(observation["value"], (int, float)) or isinstance(observation["value"], bool)
                        or not math.isfinite(float(observation["value"])) or observation["value"] < 0):
                    raise PresentationModelError(f"{bp}: Box 2 must be the finite observed numeric value")
            elif not isinstance(observation["value"], str) or not observation["value"]:
                raise PresentationModelError(f"{bp}: Box 3 must be the observed date string")
        reason = report["reasonChain"]
        if reason is not None:
            _require_keys(reason, frozenset({"findingId", "value", "pins"}), frozenset(), f"{rp}.reasonChain")
            if not isinstance(reason["findingId"], str) or not reason["findingId"] or not isinstance(reason["value"], str) or not isinstance(reason["pins"], list):
                raise PresentationModelError(f"{rp}.reasonChain: malformed actual reason finding")
        for list_key in ("localAnswers", "relationships", "effectiveAnswers"):
            if not isinstance(report[list_key], list):
                raise PresentationModelError(f"{rp}.{list_key}: expected list")
        for aindex, answer in enumerate(report["localAnswers"]):
            ap = f"{rp}.localAnswers[{aindex}]"
            answer_keys = {"findingId", "factType", "value"}
            optional_answer_keys: set[str] = set()
            if not legacy:
                answer_keys.add("title")
                optional_answer_keys.add("valueLabel")
            _require_keys(answer, frozenset(answer_keys), frozenset(optional_answer_keys), ap)
            if answer["factType"] not in _MORTGAGE_LOCAL_FACT_TYPES or not isinstance(answer["findingId"], str):
                raise PresentationModelError(f"{ap}: malformed statement-local answer")
            if not legacy and (not isinstance(answer["title"], str) or not answer["title"] or (answer.get("valueLabel") is not None and not isinstance(answer["valueLabel"], str))):
                raise PresentationModelError(f"{ap}: malformed statement-local wording")
        for aindex, answer in enumerate(report["effectiveAnswers"]):
            ap = f"{rp}.effectiveAnswers[{aindex}]"
            answer_keys = {"borrowing", "findingId", "factType", "value", "pins"}
            optional_answer_keys = set()
            if not legacy:
                answer_keys.add("title")
                answer_keys.add("consumption")
                optional_answer_keys.add("valueLabel")
            _require_keys(answer, frozenset(answer_keys), frozenset(optional_answer_keys), ap)
            if not isinstance(answer["borrowing"], str) or not answer["borrowing"] or not isinstance(answer["pins"], list):
                raise PresentationModelError(f"{ap}: malformed effective answer provenance")
            if not legacy and (not isinstance(answer["title"], str) or not answer["title"]
                               or answer["consumption"] not in {"consumed", "available-not-consumed"}
                               or (answer.get("valueLabel") is not None and not isinstance(answer["valueLabel"], str))):
                raise PresentationModelError(f"{ap}: malformed effective answer wording")
        if not legacy and "answerConflicts" in report and not isinstance(report["answerConflicts"], list):
            raise PresentationModelError(f"{rp}.answerConflicts: expected list")
        for cindex, conflict in enumerate(report.get("answerConflicts", [])):
            cp = f"{rp}.answerConflicts[{cindex}]"
            _require_keys(
                conflict,
                frozenset({"question", "local", "shared", "correctionGuidance"}),
                frozenset({"borrowing", "borrowingLabel"}),
                cp,
            )
            if any(key in conflict and (not isinstance(conflict[key], str) or not conflict[key])
                   for key in ("borrowing", "borrowingLabel")):
                raise PresentationModelError(f"{cp}: malformed borrowing attribution")
            for side in ("local", "shared"):
                answer = conflict[side]
                _require_keys(answer, frozenset({"scope", "findingId", "factType", "value"}),
                              frozenset({"valueLabel"}), f"{cp}.{side}")
                if any(not isinstance(answer[key], str) or not answer[key]
                       for key in ("scope", "findingId", "factType")):
                    raise PresentationModelError(f"{cp}.{side}: malformed scoped answer")
            if any(not isinstance(conflict[key], str) or not conflict[key]
                   for key in ("question", "correctionGuidance")):
                raise PresentationModelError(f"{cp}: malformed question or correction guidance")
        if comparison_version:
            if not isinstance(report["paymentComparisons"], list):
                raise PresentationModelError(f"{rp}.paymentComparisons: expected list")
            for pindex, comparison in enumerate(report["paymentComparisons"]):
                cp = f"{rp}.paymentComparisons[{pindex}]"
                comparison_keys = {"findingId", "value", "title", "peer", "applicability",
                                   "supportFindingIds", "explanation"}
                if schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION:
                    comparison_keys.add("peerIdentityStatus")
                _require_keys(comparison, frozenset(comparison_keys), frozenset({"valueLabel"}), cp)
                peer_ok = (
                    isinstance(comparison["peer"], Mapping)
                    and all(isinstance(comparison["peer"].get(key), str) and comparison["peer"].get(key)
                            for key in ("payer", "statement", "tax-year"))
                )
                peer_missing_ok = (
                    schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION
                    and comparison.get("peerIdentityStatus") == "unavailable"
                    and comparison["peer"] is None
                    and comparison["applicability"] == "unresolved-applicability"
                )
                if schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION:
                    peer_ok = peer_ok and comparison.get("peerIdentityStatus") == "present"
                if (not isinstance(comparison["findingId"], str) or not comparison["findingId"]
                        or comparison["value"] not in {"different-payments", "copy-or-correction", "cannot-tell", "withdrawn"}
                        or not isinstance(comparison["title"], str) or not comparison["title"]
                        or not (peer_ok or peer_missing_ok)
                        or comparison["applicability"] not in {"current", "unresolved-applicability"}
                        or not isinstance(comparison["supportFindingIds"], list)
                        or not all(isinstance(item, str) and item for item in comparison["supportFindingIds"])
                        or not isinstance(comparison["explanation"], str) or not comparison["explanation"]
                        or (comparison.get("valueLabel") is not None and not isinstance(comparison["valueLabel"], str))):
                    raise PresentationModelError(f"{cp}: malformed saved payment comparison")
        for lindex, relationship in enumerate(report["relationships"]):
            lp = f"{rp}.relationships[{lindex}]"
            _require_keys(relationship, frozenset({"borrowing", "findingId", "factType", "response", "disposition"}), frozenset(), lp)
            if relationship["factType"] not in _MORTGAGE_REPORT_LINK_TYPES or relationship["disposition"] != _MORTGAGE_REPORT_LINK_TYPES[relationship["factType"]]:
                raise PresentationModelError(f"{lp}: unknown current relationship outcome")
    orphans = value["orphanRelationships"]
    if not isinstance(orphans, list):
        raise PresentationModelError(f"{path}.orphanRelationships: expected list")
    orphan_identities: set[tuple[str, str, str, str, str]] = set()
    for index, orphan in enumerate(orphans):
        op = f"{path}.orphanRelationships[{index}]"
        _require_keys(orphan, frozenset({"borrowing", "findingId", "factType", "response", "disposition", "payer", "statement", "taxYear"}), frozenset(), op)
        if tuple(orphan[key] for key in ("payer", "statement", "taxYear")) in report_keys:
            raise PresentationModelError(f"{op}: orphan relationship has a current exact report")
        orphan_key = tuple(orphan[key] for key in ("borrowing", "payer", "statement", "taxYear", "findingId"))
        if orphan_key in orphan_identities:
            raise PresentationModelError(f"{op}: duplicate orphan relationship")
        orphan_identities.add(orphan_key)
    amounts = value["line8aDispositions"]
    if not isinstance(amounts, list) or ((reports or orphans) and len(amounts) != 1):
        raise PresentationModelError(f"{path}.line8aDispositions: expected exactly one adopted line-8a disposition")
    for index, amount in enumerate(amounts):
        ap = f"{path}.line8aDispositions[{index}]"
        if (not isinstance(amount, Mapping) or amount.get("artifact_id") != "tax.us.2025.rule.f1098-line8a"
                or amount.get("disposition") not in {"published", "blocked", "inapplicable"}):
            raise PresentationModelError(f"{ap}: not the exact adopted line-8a publisher")
    line_findings = value["line8aFindings"]
    if not isinstance(line_findings, list) or len(line_findings) > 1:
        raise PresentationModelError(f"{path}.line8aFindings: expected at most one actual published line-8a finding")
    for index, finding in enumerate(line_findings):
        fp = f"{path}.line8aFindings[{index}]"
        if (not isinstance(finding, Mapping) or finding.get("symbol") != "tax.us.2025.schedule-a.line8a"
                or not isinstance(finding.get("id"), str) or not finding.get("id")
                or not isinstance(finding.get("pins"), list)
                or not isinstance(finding.get("value"), (int, float)) or isinstance(finding.get("value"), bool)
                or not math.isfinite(float(finding["value"])) or finding["value"] < 0):
            raise PresentationModelError(f"{fp}: malformed actual numeric line-8a publication")
    published_dispositions = [
        row for row in amounts if row.get("disposition") == "published"
    ]
    if bool(published_dispositions) != bool(line_findings):
        raise PresentationModelError(
            f"{path}.line8aFindings: published disposition and actual finding must agree"
        )
    if line_findings and published_dispositions[0].get("finding_id") != line_findings[0].get("id"):
        raise PresentationModelError(f"{path}.line8aFindings: actual finding does not match its exact publisher disposition")
    if not legacy:
        chain = value["calculationChain"]
        _require_keys(chain, frozenset({"publications", "dispositions", "resolvedContent"}), frozenset(), f"{path}.calculationChain")
        if (not isinstance(chain["publications"], list) or not isinstance(chain["dispositions"], list)
                or not isinstance(chain["resolvedContent"], list)):
            raise PresentationModelError(f"{path}.calculationChain: expected saved publications, dispositions and resolved content")
        for index, finding in enumerate(chain["publications"]):
            if (not isinstance(finding, Mapping) or not isinstance(finding.get("id"), str) or not finding["id"]
                    or not isinstance(finding.get("symbol"), str) or not isinstance(finding.get("pins"), list)):
                raise PresentationModelError(f"{path}.calculationChain.publications[{index}]: malformed actual publication")
        for index, row in enumerate(chain["dispositions"]):
            if (not isinstance(row, Mapping) or not isinstance(row.get("artifact_id"), str)
                    or row.get("disposition") not in {"published", "blocked", "inapplicable"}):
                raise PresentationModelError(f"{path}.calculationChain.dispositions[{index}]: malformed actual disposition")
        for index, member in enumerate(chain["resolvedContent"]):
            if (not isinstance(member, Mapping) or not isinstance(member.get("id"), str)
                    or not isinstance(member.get("schema"), str)):
                raise PresentationModelError(f"{path}.calculationChain.resolvedContent[{index}]: malformed resolved content")
    seen_borrowings: set[str] = set()
    for index, group in enumerate(groups):
        gp = f"{path}.groups[{index}]"
        group_required = {"borrowing", "recordedApplicableClaims", "consumedFindingIds", "reportKeys"}
        if not legacy:
            group_required.add("borrowingLabel")
        _require_keys(group, frozenset(group_required), frozenset(), gp)
        if not isinstance(group["borrowing"], str) or not group["borrowing"] or group["borrowing"] in seen_borrowings:
            raise PresentationModelError(f"{gp}.borrowing: missing or duplicate borrowing")
        if not legacy and (not isinstance(group["borrowingLabel"], str) or not group["borrowingLabel"]):
            raise PresentationModelError(f"{gp}.borrowingLabel: expected recorded label or exact identity")
        seen_borrowings.add(group["borrowing"])
        if not isinstance(group["recordedApplicableClaims"], dict):
            raise PresentationModelError(f"{gp}: malformed recorded support")
        if not isinstance(group["consumedFindingIds"], list) or not all(isinstance(item, str) and item for item in group["consumedFindingIds"]):
            raise PresentationModelError(f"{gp}.consumedFindingIds: expected finding ids")
        if not isinstance(group["reportKeys"], list):
            raise PresentationModelError(f"{gp}.reportKeys: expected list")
        for rindex, key in enumerate(group["reportKeys"]):
            rp = f"{gp}.reportKeys[{rindex}]"
            _require_keys(key, frozenset({"payer", "statement", "taxYear"}), frozenset(), rp)
            ident = tuple(key[field] for field in ("payer", "statement", "taxYear"))
            if ident not in report_keys:
                raise PresentationModelError(f"{rp}: account reference does not resolve to a current report")
        for claim_id, claim in group["recordedApplicableClaims"].items():
            cp = f"{gp}.recordedApplicableClaims[{claim_id!r}]"
            claim_required = {"findingId", "value", "keys"}
            claim_optional = set()
            if not legacy:
                claim_required.add("title")
                claim_optional.add("valueLabel")
            if schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION:
                claim_optional.add("statementLabel")
            _require_keys(claim, frozenset(claim_required), frozenset(claim_optional), cp)
            if not isinstance(claim["findingId"], str) or not claim["findingId"] or not isinstance(claim["keys"], dict):
                raise PresentationModelError(f"{cp}: malformed recorded claim")
            if not legacy and (not isinstance(claim["title"], str) or not claim["title"] or (claim.get("valueLabel") is not None and not isinstance(claim["valueLabel"], str))):
                raise PresentationModelError(f"{cp}: malformed recorded claim wording")
            if schema_version == _MORTGAGE_BORROWING_EXPLANATION_VERSION:
                statement_key = claim["keys"].get("statement")
                names_statement = isinstance(statement_key, str) and bool(statement_key)
                statement_label = claim.get("statementLabel")
                if names_statement and (not isinstance(statement_label, str) or not statement_label):
                    raise PresentationModelError(f"{cp}: statement-keyed claim must name its statement")
                if not names_statement and "statementLabel" in claim:
                    raise PresentationModelError(f"{cp}: borrowing-wide claim must not name a statement")
            elif "statementLabel" in claim:
                raise PresentationModelError(f"{cp}: statement label is not part of this explanation version")
            if claim["keys"].get("borrowing") != group["borrowing"]:
                raise PresentationModelError(f"{cp}: claim belongs to a different borrowing")
            if claim["keys"].get("tax-year") != "2025":
                raise PresentationModelError(f"{cp}: claim belongs to an unsupported tax year")


_F1099K_REASON_SYMBOL = "tax.us.2025.f1099k.statement-loss-reason"
_F1099K_BOX1A_FACT_TYPE = "tax.us.2025.f1099k.box1a-gross-amount"
_F1099K_COMPUTATION_SYMBOLS = {
    "tax.us.2025.f1099k.amount-realized": "amountRealized",
    "tax.us.2025.f1099k.selling-expenses": "sellingExpenses",
    "tax.us.2025.f1099k.net-proceeds": "netProceeds",
    "tax.us.2025.f1099k.adjusted-basis": "adjustedBasis",
    "tax.us.2025.f1099k.expected-box1a-gross-amount": "expectedBox1aGrossAmount",
}
_F1099K_COMPARISONS = {
    "supported-loss": "net proceeds < adjusted basis",
    "unsupported-gain": "net proceeds > adjusted basis",
    "break-even-sale": "net proceeds == adjusted basis",
}


def _extract_f1099k_statement_keys(symbol: str) -> dict[str, str]:
    """Parse identity keys from the statement suffix of a Form 1099-K symbol."""
    suffix = str(symbol).partition("|")[2]
    last_seg = suffix.split("|")[-1]
    keys: dict[str, str] = {}
    for part in last_seg.split(","):
        if "=" in part:
            k, _, v = part.partition("=")
            keys[k.strip()] = v.strip()
    return keys


def _f1099k_statement_assumptions(
    reason_finding: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
) -> Any:
    """Collect declared_default input pins on the reason finding, or 'none' if empty."""
    default_pins = [
        pin for pin in reason_finding.get("pins", []) or []
        if isinstance(pin, Mapping)
        and pin.get("role") == "input"
        and pin.get("origin") == "declared_default"
    ]
    if not default_pins:
        return "none"
    assumptions: list[dict[str, Any]] = []
    for pin in default_pins:
        pin_id = pin.get("id")
        if not pin_id:
            continue
        pub = publications_by_id.get(str(pin_id))
        if pub is None and hasattr(state, "findings"):
            pub = state.findings.get(str(pin_id))
        if pub is None:
            continue
        fact_id = (
            pub.get("resolved_input", {}).get("fact_id")
            or pub.get("fact_id")
            or str(pub.get("symbol", ""))
        )
        val = pub.get("value")
        if val == "not-asked":
            continue
        default_val: Any
        try:
            default_val = _numeric_value(val, symbol=str(pub.get("symbol", "")))
        except (PresentationModelError, InvalidOperation, ValueError, TypeError):
            default_val = val
        assumptions.append({
            "factId": fact_id,
            "declaredDefault": default_val,
        })
    return assumptions if assumptions else "none"


def _f1099k_statement_computation(
    reason_finding: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    *,
    publications: Sequence[Any] = (),
    statement_keys: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Extract the 5 recorded Form 1099-K computation figures and comparison from published findings."""
    result: dict[str, Any] = {
        "amountRealized": "missing",
        "sellingExpenses": "missing",
        "netProceeds": "missing",
        "adjustedBasis": "missing",
        "expectedBox1aGrossAmount": "missing",
        "comparison": "not-computed",
    }
    for pin in reason_finding.get("pins", []) or []:
        if not isinstance(pin, Mapping):
            continue
        pin_id = pin.get("id")
        if not pin_id:
            continue
        pub = publications_by_id.get(str(pin_id))
        if pub is None:
            continue
        sym = str(pub.get("symbol", "")).split("|")[0]
        if sym in _F1099K_COMPUTATION_SYMBOLS:
            field_name = _F1099K_COMPUTATION_SYMBOLS[sym]
            val = pub.get("value")
            if val == "not-computed":
                result[field_name] = "not-computed"
            else:
                result[field_name] = _numeric_value(val, symbol=sym)

    missing_fields = {
        fact_id: field_name
        for fact_id, field_name in _F1099K_COMPUTATION_SYMBOLS.items()
        if result[field_name] == "missing"
    }
    if missing_fields and publications:
        if statement_keys is None:
            statement_keys = _extract_f1099k_statement_keys(str(reason_finding.get("symbol", "")))
        reason_payer = statement_keys.get("payer")
        reason_stmt = statement_keys.get("statement")
        reason_tax_year = statement_keys.get("tax-year")
        if (
            isinstance(reason_payer, str) and reason_payer
            and isinstance(reason_stmt, str) and reason_stmt
            and isinstance(reason_tax_year, str) and reason_tax_year
        ):
            target_identity = (reason_payer, reason_stmt, reason_tax_year)
            for pub_item in publications:
                pub_finding = getattr(pub_item, "finding", pub_item if isinstance(pub_item, Mapping) else None)
                if not isinstance(pub_finding, Mapping):
                    continue
                sym = str(pub_finding.get("symbol", ""))
                fact_id = pub_finding.get("fact_id") or sym.split("|")[0]
                if fact_id not in missing_fields:
                    continue
                fig_keys = _extract_f1099k_statement_keys(sym)
                if not fig_keys and pub_finding.get("fact_id"):
                    fig_keys = _extract_f1099k_statement_keys(str(pub_finding.get("fact_id", "")))
                fig_identity = (
                    fig_keys.get("payer"),
                    fig_keys.get("statement"),
                    fig_keys.get("tax-year"),
                )
                if fig_identity == target_identity:
                    field_name = missing_fields[fact_id]
                    val = pub_finding.get("value")
                    if val == "not-computed":
                        result[field_name] = "not-computed"
                    else:
                        result[field_name] = _numeric_value(val, symbol=sym)
                    del missing_fields[fact_id]
                    if not missing_fields:
                        break

    reason_val = str(reason_finding.get("value", ""))
    result["comparison"] = _F1099K_COMPARISONS.get(reason_val, "not-computed")
    return result


def _f1099k_statement_explanation(
    *,
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    publications: Sequence[Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Project Form 1099-K statement computation and explanation per statement from the saved run."""
    current_statement_keys: list[dict[str, str]] = []
    if hasattr(state, "findings") and state.findings and hasattr(state, "fact_state") and state.fact_state is not None:
        from packages.kernel.currency import compute_currency
        from packages.kernel.facts import facts_of
        current = compute_currency(state).current_finding_ids
        lattice = facts_of(state.fact_state, include_displaced=True)
        for fid, finding in state.findings.items():
            if fid in current and finding.get("fact_id") in lattice:
                fact = lattice[finding["fact_id"]]
                if fact.fact_type_id == _F1099K_BOX1A_FACT_TYPE:
                    k_dict = dict(fact.keys)
                    if k_dict not in current_statement_keys:
                        current_statement_keys.append(k_dict)

    reason_publications = [
        getattr(pub, "finding", pub) for pub in publications
        if isinstance(getattr(pub, "finding", pub), Mapping)
        and str(getattr(pub, "finding", pub).get("symbol", "")).startswith(_F1099K_REASON_SYMBOL)
    ]

    # If no statement keys were discovered from finding state, discover from publications and dispositions as fallback
    if not current_statement_keys:
        for rf in reason_publications:
            keys = _extract_f1099k_statement_keys(str(rf.get("symbol", "")))
            if keys and keys not in current_statement_keys:
                current_statement_keys.append(keys)
        if dispositions:
            for row in dispositions:
                if (
                    isinstance(row, Mapping)
                    and str(row.get("symbol", "")).startswith(_F1099K_REASON_SYMBOL)
                ):
                    keys = _extract_f1099k_statement_keys(str(row["symbol"]))
                    if keys and keys not in current_statement_keys:
                        current_statement_keys.append(keys)

    if not current_statement_keys and not reason_publications:
        return None

    # Statement entity ids are composed by joining payer, year and reference, so
    # two statements with different full identities can share one entity id. A
    # statement keeps its entity id as its explanation key only while that id
    # names exactly one current statement; otherwise every statement sharing it
    # is keyed by its full Box 1a fact identity, which is collision-safe. The
    # reader never trusts the key: it matches each entry's recorded statementKeys.
    statement_id_counts: dict[str, int] = {}
    for sk in current_statement_keys:
        sid = sk.get("statement")
        if sid:
            statement_id_counts[sid] = statement_id_counts.get(sid, 0) + 1

    explanations: dict[str, Any] = {}
    for stmt_keys in sorted(
        current_statement_keys,
        key=lambda k: (k.get("tax-year", ""), k.get("payer", ""), k.get("statement", "")),
    ):
        stmt_id = stmt_keys.get("statement") or str(stmt_keys)
        target_tuple = tuple(sorted(stmt_keys.items()))

        # 1. Match published reason finding if one exists
        matching_rf = None
        for rf in reason_publications:
            rf_keys = _extract_f1099k_statement_keys(str(rf.get("symbol", "")))
            if not rf_keys:
                for pin in rf.get("pins", []) or []:
                    if isinstance(pin, Mapping) and pin.get("role") == "input":
                        src = publications_by_id.get(str(pin.get("id"))) or (
                            state.findings.get(str(pin.get("id"))) if hasattr(state, "findings") else None
                        )
                        if src is not None:
                            src_keys = _extract_f1099k_statement_keys(str(src.get("fact_id", "")))
                            if src_keys.get("statement"):
                                rf_keys = src_keys
                                break
            if rf_keys and tuple(sorted(rf_keys.items())) == target_tuple:
                matching_rf = rf
                break

        if matching_rf is not None:
            comp = _f1099k_statement_computation(
                matching_rf,
                publications_by_id,
                publications=publications,
                statement_keys=stmt_keys,
            )
            assumptions = _f1099k_statement_assumptions(matching_rf, publications_by_id, state)
            reason_val = str(matching_rf.get("value", ""))

            expl_data = {
                "statementKeys": stmt_keys,
                "reason": reason_val,
                "computation": comp,
                "assumptions": assumptions,
            }
        else:
            # 2. Blocked reason: capture blocked code and missing dependencies from dispositions
            blocked_row = None
            if dispositions:
                for row in dispositions:
                    if not isinstance(row, Mapping) or row.get("disposition") != "blocked":
                        continue
                    sym = str(row.get("symbol", ""))
                    art_id = str(row.get("artifact_id", ""))
                    if sym.startswith(_F1099K_REASON_SYMBOL) or art_id == "tax.us.2025.rule.f1099k-statement-loss-reason":
                        row_keys = _extract_f1099k_statement_keys(sym)
                        if row_keys and tuple(sorted(row_keys.items())) == target_tuple:
                            blocked_row = row
                            break
            code = str((blocked_row or {}).get("code") or "DEPENDENCY_ABSENT")
            missing = list((blocked_row or {}).get("missing") or [])

            expl_data = {
                "statementKeys": stmt_keys,
                "disposition": "blocked",
                "code": code,
                "missing": missing,
                "computation": None,
                "assumptions": "none",
            }

        explanation_key = (
            stmt_id
            if statement_id_counts.get(stmt_id, 0) == 1
            else fact_id_for(_F1099K_BOX1A_FACT_TYPE, target_tuple)
        )
        if explanation_key in explanations:
            raise PresentationModelError(
                f"duplicate Form 1099-K statement explanation key {explanation_key!r}"
            )
        explanations[explanation_key] = expl_data

    return explanations if explanations else None


def _validate_f1099k_statement_explanation(value: Any) -> None:
    path = "$.f1099kStatementExplanation"
    if not isinstance(value, Mapping):
        raise PresentationModelError(f"{path}: expected an object")
    if not value:
        raise PresentationModelError(f"{path}: expected non-empty mapping")

    # If legacy unkeyed dictionary (has 'computation' and 'assumptions' directly):
    if "computation" in value and "assumptions" in value:
        items: list[tuple[str, Any]] = [("<legacy>", value)]
    else:
        items = list(value.items())

    for stmt_id, stmt_data in items:
        sp = path if stmt_id == "<legacy>" else f"{path}[{stmt_id!r}]"
        if not isinstance(stmt_id, str) or not stmt_id:
            raise PresentationModelError(f"{path}: expected non-empty string statement identity key")
        if not isinstance(stmt_data, Mapping):
            raise PresentationModelError(f"{sp}: expected an object")
        _require_keys(
            stmt_data,
            frozenset({"computation", "assumptions"}),
            frozenset({"statementKeys", "reason", "disposition", "code", "missing"}),
            sp,
        )
        if "disposition" in stmt_data:
            disp = stmt_data["disposition"]
            if disp != "blocked":
                raise PresentationModelError(f"{sp}.disposition: expected 'blocked'")
            if "code" not in stmt_data or not isinstance(stmt_data["code"], str) or not stmt_data["code"]:
                raise PresentationModelError(f"{sp}.code: expected non-empty string")
            if "missing" not in stmt_data or not isinstance(stmt_data["missing"], list):
                raise PresentationModelError(f"{sp}.missing: expected a list")
        if "reason" in stmt_data:
            reason = stmt_data["reason"]
            if not isinstance(reason, str) or not reason:
                raise PresentationModelError(f"{sp}.reason: expected non-empty string")
        assumptions = stmt_data["assumptions"]
        if assumptions != "none":
            if not isinstance(assumptions, list) or not assumptions:
                raise PresentationModelError(f"{sp}.assumptions: expected 'none' or a non-empty list")
            for idx, item in enumerate(assumptions):
                ipath = f"{sp}.assumptions[{idx}]"
                if not isinstance(item, Mapping):
                    raise PresentationModelError(f"{ipath}: expected an object")
                _require_keys(
                    item,
                    frozenset({"factId", "declaredDefault"}),
                    frozenset(),
                    ipath,
                )
                if not isinstance(item["factId"], str) or not item["factId"]:
                    raise PresentationModelError(f"{ipath}.factId: expected non-empty string")
        comp = stmt_data["computation"]
        if comp is not None:
            if not isinstance(comp, Mapping):
                raise PresentationModelError(f"{sp}.computation: expected an object")
            _require_keys(
                comp,
                frozenset({
                    "amountRealized",
                    "sellingExpenses",
                    "netProceeds",
                    "adjustedBasis",
                    "expectedBox1aGrossAmount",
                    "comparison",
                }),
                frozenset(),
                f"{sp}.computation",
            )
            for k in (
                "amountRealized",
                "sellingExpenses",
                "netProceeds",
                "adjustedBasis",
                "expectedBox1aGrossAmount",
            ):
                val = comp[k]
                if not (isinstance(val, (int, float)) and not isinstance(val, bool)) and val not in ("not-computed", "missing"):
                    raise PresentationModelError(
                        f"{sp}.computation.{k}: expected number, 'not-computed', or 'missing'"
                    )
            comp_val = comp["comparison"]
            if not isinstance(comp_val, str) or not comp_val:
                raise PresentationModelError(f"{sp}.computation.comparison: expected non-empty string")
        if "statementKeys" in stmt_data:
            sk = stmt_data["statementKeys"]
            if not isinstance(sk, Mapping):
                raise PresentationModelError(f"{sp}.statementKeys: expected a mapping")


def _section_id(field: Mapping[str, Any]) -> str:
    return f"line-{field['line']}"


def _citation_identity(citation: Any, *, owner: str) -> tuple[str, str]:
    """Return one declared citation identity, rejecting malformed references."""
    if not isinstance(citation, Mapping):
        raise PresentationModelError(f"{owner} lacks a well-formed citation")
    citation_id, citation_version = citation.get("id"), citation.get("version")
    if not isinstance(citation_id, str) or not citation_id or not isinstance(citation_version, str) or not citation_version:
        raise PresentationModelError(f"{owner} has an invalid citation")
    return citation_id, citation_version


def _require_declared_field_citation_chain(
    field: Mapping[str, Any], row: Mapping[str, Any], rules_by_id: Mapping[str, Mapping[str, Any]],
    citations: Mapping[tuple[str, str], Mapping[str, Any]],
) -> None:
    """Validate a field → owning-rule → graph citation chain when declared.

    Historical rules with no ``citations`` declaration remain on their
    established presentation path.  Once a rule declares citations, however,
    the chain is exact and fail-closed for every field without tax-specific
    identifiers or branches.
    """
    artifact_id = row.get("artifact_id")
    rule = rules_by_id.get(artifact_id) if isinstance(artifact_id, str) else None
    if rule is None or rule.get("publishes") != field.get("binds_symbol"):
        raise PresentationModelError(f"field {field['id']!r} lacks a joined owning rule")
    rule_citations = rule.get("citations")
    if not rule_citations:
        return
    if not isinstance(rule_citations, list):
        raise PresentationModelError(f"owning rule {rule['id']!r} has invalid citations")
    identity = _citation_identity(field.get("citation"), owner=f"field {field['id']!r}")
    exact = sum(_citation_identity(item, owner=f"owning rule {rule['id']!r}") == identity for item in rule_citations)
    if exact != 1:
        raise PresentationModelError(f"owning rule {rule['id']!r} must declare the field citation exactly once")
    if identity not in citations:
        raise PresentationModelError(f"field {field['id']!r} cites an unresolved field citation")


def _recorded_derived_pin_identities(
    finding_id: str,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    *,
    seen: frozenset[str],
) -> set[tuple[str, str]]:
    finding = publications_by_id.get(finding_id)
    if finding is None:
        return set()
    identities: set[tuple[str, str]] = set()
    next_seen = seen | {finding_id}
    for pin in finding.get("pins") or []:
        if not isinstance(pin, Mapping):
            continue
        pin_id = pin.get("id")
        version = pin.get("version") or "v1"
        role = pin.get("role")
        if not isinstance(pin_id, str) or not pin_id:
            continue
        if pin_id in next_seen:
            continue
        if role in {"citation", "computation"}:
            identities.add((pin_id, str(version)))
        elif role in {"input", "choice"}:
            if pin_id in publications_by_id:
                identities |= _recorded_derived_pin_identities(
                    pin_id, publications_by_id, seen=next_seen
                )
            else:
                identities.add((pin_id, str(version)))
    return identities


def _reader_label_for_finding(finding: Mapping[str, Any], adjustment_label: str) -> str:
    symbol = finding.get("symbol")
    if isinstance(symbol, str):
        tail = symbol.rsplit("|", 1)[-1]
        for piece in tail.split(","):
            piece = piece.strip()
            if piece.startswith("payer="):
                return f"{adjustment_label} — {piece.split('=', 1)[1]}"
    return f"{adjustment_label} report group"


def _pin_identity(value: Any) -> tuple[str, str] | None:
    if not isinstance(value, Mapping):
        return None
    pin_id, version = value.get("id"), value.get("version")
    if not isinstance(pin_id, str) or not pin_id or not isinstance(version, str) or not version:
        return None
    return pin_id, version


def _declared_adjustment_specs(adjustment: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Flatten direct/selected declarations into presentation join specs."""
    common = {
        "kind": adjustment.get("kind"),
        "label": adjustment.get("label"),
        "sign": adjustment.get("sign"),
    }
    selection = adjustment.get("selection")
    if isinstance(selection, Mapping):
        specs: list[dict[str, Any]] = []
        for path in selection.get("paths") or []:
            if not isinstance(path, Mapping):
                continue
            spec = dict(common)
            spec.update({
                "path_id": path.get("id"),
                "rows": path.get("rows"),
                "subtotal_symbol": path.get("subtotal_symbol"),
            })
            specs.append(spec)
        return specs
    spec = dict(common)
    spec.update({
        "rows": adjustment.get("rows"),
        "subtotal_symbol": adjustment.get("subtotal_symbol"),
    })
    return [spec]


def _serialized_row_matches(
    serialized: Mapping[str, Any],
    declared: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    """Join one serialized adjustment row to its declared producer shape."""
    for key in ("kind", "label", "sign"):
        if serialized.get(key) != declared.get(key):
            return False
    subtotal = serialized.get("subtotal")
    if not isinstance(subtotal, Mapping) or subtotal.get("symbol") != declared.get("subtotal_symbol"):
        return False
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return False
    operation = rows_spec.get("op")
    if operation == "collect_members":
        return _pin_identity(serialized.get("source_family")) == _pin_identity(rows_spec.get("source_family"))
    if operation != "enumerate_published":
        return False
    fact_type = rows_spec.get("fact_type")
    serialized_fact_type = serialized.get("fact_type")
    if _pin_identity(fact_type) == _pin_identity(serialized_fact_type):
        return True
    prefix = rows_spec.get("symbol_prefix")
    if not isinstance(prefix, str) or not prefix:
        return False
    serialized_rows = serialized.get("rows")
    if not isinstance(serialized_rows, list) or not serialized_rows:
        return False
    for row in serialized_rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("finding_id"), str):
            return False
        finding = publications_by_id.get(row["finding_id"])
        if finding is None or not isinstance(finding.get("symbol"), str) or not finding["symbol"].startswith(prefix):
            return False
    return True


def _declared_adjustment_active(
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]],
) -> bool:
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return False
    operation = rows_spec.get("op")
    if operation == "collect_members":
        member_pin = _pin_identity(rows_spec.get("member_fact_type"))
        if member_pin is None:
            return False
        fact_type_id, _version = member_pin
        prefix = f"{fact_type_id}|"
        return any(
            finding_id in current_finding_ids
            and isinstance(state.findings.get(finding_id, {}).get("fact_id"), str)
            and (
                state.findings[finding_id]["fact_id"] == fact_type_id
                or state.findings[finding_id]["fact_id"].startswith(prefix)
            )
            for finding_id in current_finding_ids
        )
    if operation == "enumerate_published":
        fact_pin = _pin_identity(rows_spec.get("fact_type"))
        if fact_pin is not None:
            fact_type_id, _version = fact_pin
            return derived_activity_present(
                publications=list(publications_by_id.values()),
                dispositions=dispositions,
                fact_type_id=fact_type_id,
            )
        symbol_prefix: Any = rows_spec.get("symbol_prefix")
        return isinstance(symbol_prefix, str) and any(
            isinstance(finding.get("symbol"), str) and finding["symbol"].startswith(symbol_prefix)
            for finding in publications_by_id.values()
        )
    return False


def _current_adjustment_contributor_ids(
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> frozenset[str]:
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return frozenset()
    if rows_spec.get("op") == "collect_members":
        member_pin = _pin_identity(rows_spec.get("member_fact_type"))
        if member_pin is None:
            return frozenset()
        fact_type_id, _version = member_pin
        return frozenset(
            finding_id
            for finding_id in current_finding_ids
            if isinstance(state.findings.get(finding_id, {}).get("fact_id"), str)
            and (
                state.findings[finding_id]["fact_id"] == fact_type_id
                or state.findings[finding_id]["fact_id"].startswith(f"{fact_type_id}|")
            )
        )
    if rows_spec.get("op") == "enumerate_published":
        fact_pin = _pin_identity(rows_spec.get("fact_type"))
        prefix = fact_pin[0] if fact_pin is not None else rows_spec.get("symbol_prefix")
        if not isinstance(prefix, str):
            return frozenset()
        return frozenset(
            finding_id
            for finding_id, finding in publications_by_id.items()
            if isinstance(finding.get("symbol"), str)
            and (
                fact_type_matches_symbol(finding["symbol"], prefix)
                if fact_pin is not None
                else finding["symbol"].startswith(prefix)
            )
        )
    return frozenset()


def _serialized_adjustment_contributors_match(
    serialized: Mapping[str, Any],
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    rows = serialized.get("rows")
    if not isinstance(rows, list):
        return False
    contributor_ids: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("finding_id"), str):
            return False
        contributor_ids.append(row["finding_id"])
    if len(contributor_ids) != len(set(contributor_ids)):
        return False
    return frozenset(contributor_ids) == _current_adjustment_contributor_ids(
        declared,
        current_finding_ids=current_finding_ids,
        state=state,
        publications_by_id=publications_by_id,
    )


def _validate_serialized_adjustment_correspondence(
    attachment: Mapping[str, Any],
    itemization: Mapping[str, Any],
    value_itemization: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    dispositions: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    """Require serialized adjustment rows to be declared and, for v11, selected."""
    declared_adjustments = [
        adjustment for adjustment in itemization.get("adjustment_rows", [])
        if isinstance(adjustment, Mapping)
    ]
    serialized = value_itemization.get("adjustment_rows")
    if not isinstance(serialized, list):
        raise PresentationModelError("attachment finding has malformed adjustment_rows")
    serialized_rows: list[Mapping[str, Any]] = []
    for index, row in enumerate(serialized):
        if not isinstance(row, Mapping):
            raise PresentationModelError(f"serialized adjustment row {index} is not an object")
        serialized_rows.append(row)

    needs_activity = attachment.get("schema") in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS
    if needs_activity:
        from packages.kernel.currency import compute_currency

        current_finding_ids = compute_currency(state).current_finding_ids
    else:
        current_finding_ids = frozenset()
    used: set[int] = set()
    row_claims: dict[int, int] = {}
    for adjustment in declared_adjustments:
        claim_key = id(adjustment)
        specs = _declared_adjustment_specs(adjustment)
        if not specs:
            raise PresentationModelError("adjustment declaration has no joinable row or selection path")
        is_selection = isinstance(adjustment.get("selection"), Mapping)
        if is_selection:
            active_specs = [
                spec for spec in specs
                if _declared_adjustment_active(
                    spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                    dispositions=dispositions,
                )
            ]
            if len(active_specs) > 1:
                raise PresentationModelError(
                    f"selected adjustment {adjustment.get('label')!r} has multiple active paths"
                )
            matched_rows: list[tuple[int, Any]] = []
            for index, row in enumerate(serialized_rows):
                matching_specs = [
                    spec for spec in specs
                    if _serialized_row_matches(row, spec, publications_by_id)
                ]
                if len(matching_specs) > 1:
                    raise PresentationModelError(
                        f"serialized adjustment row {index} ambiguously matches selected paths"
                    )
                if matching_specs:
                    matched_rows.append((index, matching_specs[0].get("path_id")))
            selected_paths = {path_id for _index, path_id in matched_rows}
            if len(selected_paths) > 1:
                raise PresentationModelError(
                    f"selected adjustment {adjustment.get('label')!r} has multiple serialized paths"
                )
            if len(active_specs) == 1:
                active_path_id: Any = active_specs[0].get("path_id")
                active_spec = active_specs[0]
                active_contributors = _current_adjustment_contributor_ids(
                    active_spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                )
                active_fact_pin = _pin_identity(active_spec.get("rows", {}).get("fact_type"))
                if (
                    active_spec.get("rows", {}).get("op") == "enumerate_published"
                    and not active_contributors
                    and active_fact_pin is not None
                    and any(
                        row.get("disposition") == "blocked"
                        and isinstance(row.get("symbol"), str)
                        and fact_type_matches_symbol(row["symbol"], active_fact_pin[0])
                        for row in dispositions
                    )
                ):
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} is blocked and cannot publish contributors"
                    )
                active_rows = [
                    index for index, path_id in matched_rows if path_id == active_path_id
                ]
                if len(active_rows) != 1:
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} lacks exactly one serialized row"
                    )
                if not _serialized_adjustment_contributors_match(
                    serialized_rows[active_rows[0]],
                    active_spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                ):
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} has incorrect contributors"
                    )
            elif matched_rows:
                raise PresentationModelError(
                    f"serialized adjustment {adjustment.get('label')!r} has no active declared path"
                )
            for index, _path_id in matched_rows:
                prior_claim = row_claims.get(index)
                if prior_claim is not None and prior_claim != claim_key:
                    raise PresentationModelError(
                        f"serialized adjustment row {index} satisfies multiple declarations"
                    )
                row_claims[index] = claim_key
                used.add(index)
            continue
        matches = [
            index for index, row in enumerate(serialized_rows)
            if _serialized_row_matches(row, specs[0], publications_by_id)
        ]
        if len(matches) != 1:
            raise PresentationModelError(
                f"serialized adjustment rows do not correspond exactly to declared {adjustment.get('label')!r}"
            )
        row_index = matches[0]
        if row_index in row_claims:
            raise PresentationModelError(
                f"serialized adjustment row {row_index} satisfies multiple declarations"
            )
        if attachment.get("schema") in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS and not _serialized_adjustment_contributors_match(
            serialized_rows[row_index],
            specs[0],
            current_finding_ids=current_finding_ids,
            state=state,
            publications_by_id=publications_by_id,
        ):
            raise PresentationModelError(
                f"direct adjustment {adjustment.get('label')!r} has incorrect contributors"
            )
        row_claims[row_index] = claim_key
        used.add(row_index)

    if len(used) != len(serialized_rows):
        raise PresentationModelError("serialized adjustment rows contain an undeclared adjustment")
    return serialized_rows


def _derived_attachment_subject_sources(
    spec: Mapping[str, Any],
    row_set: Mapping[str, Any],
    *,
    attachment_finding: Mapping[str, Any],
    subtotal: Mapping[str, Any],
    publications: Mapping[str, Mapping[str, Any]],
    acts: Mapping[str, Mapping[str, Any]],
    ledger: Mapping[str, Mapping[str, Any]],
    subjects: Mapping[str, str],
    run_id: str,
) -> dict[str, str]:
    """Reconcile the ordered itemization with the subtotal and recorded subjects."""
    from packages.derivation.publication_correspondence import matches_publication_act
    from packages.derivation.runner import _value_str, itemized_subject_results

    adopted = [pin for pin in attachment_finding["pins"] if pin.get("role") == "adoption"]
    if len(adopted) != 1 or adopted[0] not in subtotal["pins"]:
        raise PresentationModelError("derived attachment and subtotal disagree on the adopted package")
    symbol = spec["symbol"]
    publisher = spec["publisher"]
    publisher_pin = {"role": "computation", **publisher}
    prefix = symbol + "|"
    published_subjects: set[str] = set()
    for act in acts.values():
        finding = act["finding"]
        keyed = finding.get("symbol")
        if not isinstance(keyed, str) or not keyed.startswith(prefix):
            continue
        subject = keyed.removeprefix(prefix)
        if subject not in subjects or publisher_pin not in finding.get("pins", ()):
            continue
        if subject in published_subjects:
            raise PresentationModelError(f"ambiguous derived attachment publications for current subject {subject!r}")
        published_subjects.add(subject)
    leaves: dict[str, str] = {}
    expected: dict[str, dict[str, str]] = {}
    for pin in subtotal["pins"]:
        if pin.get("role") != "input" or pin.get("origin") != "derived":
            continue
        fid = pin["id"]
        finding = publications.get(fid, {})
        disposition = ledger.get(fid, {})
        keyed = finding.get("symbol", "")
        subject = keyed.removeprefix(prefix)
        source_id = subjects.get(subject)
        if (
            not keyed.startswith(prefix)
            or subject in expected
            or source_id is None
            or finding.get("id") != fid
            or pin["version"] != finding.get("version")
            or pin not in attachment_finding["pins"]
            or adopted[0] not in finding.get("pins", ())
            or disposition.get("artifact_id") != publisher["id"]
            or disposition.get("symbol") != keyed
            or not matches_publication_act(finding, acts.get(fid), run_id, disposition.get("act_id"))
            or publisher_pin not in finding["pins"]
            or {"role": "input", "id": source_id, "version": "v1", "origin": "assertion"} not in finding["pins"]
        ):
            raise PresentationModelError(f"derived attachment row {fid!r} disagrees with its publication or current subject")
        expected[subject] = {"finding_id": fid, "value": _value_str(finding["value"])}
        leaves[subject] = source_id

    covered = tuple((subject, "", expected[subject]["value"]) for subject in sorted(expected))
    itemized = [subject for subject, _, _ in itemized_subject_results(spec, covered)]
    rows = [expected[subject] for subject in itemized]
    leaves = {subject: leaves[subject] for subject in itemized}
    total = sum((Decimal(row["value"]) for row in rows), Decimal(0))
    if (
        expected.keys() != subjects.keys()
        or row_set.get("source_family") != spec["source_family"]
        or row_set.get("rows") != rows
        or row_set.get("row_sum") != _value_str(total)
        or row_set.get("subtotal") != {"symbol": subtotal["symbol"], "value": _value_str(total)}
        or Decimal(str(subtotal["value"])) != total
    ):
        raise PresentationModelError(f"derived attachment rows disagree with the ordered subtotal coverage for {symbol!r}")
    return leaves


_F8949_ATTACHMENT_ID = "tax.us.2025.rule.attachment.f8949"
_F8949_ATTACHMENT_SYMBOL = "tax.us.2025.form8949.disposition"


def _f8949_sale_display(part_id: str, sale: Mapping[str, Any], description: str) -> dict[str, Any]:
    box = part_id.split("-")[1].upper()
    correction = Decimal(0)
    if part_id.endswith("-code-b-proceeds"):
        correction = Decimal(str(sale["basis"])) - Decimal(str(sale["corrected_basis"]))
    wash_field = (
        "box_1g_wash_sale_disallowed_amount"
        if part_id in {"box-a-proceeds", "box-d-proceeds"} else "wash_disallowed"
    )
    amounts = {key: Decimal(str(sale[key])) for key in ("proceeds", "basis", wash_field)}
    if not all(amount.is_finite() for amount in (*amounts.values(), correction)):
        raise ValueError("invalid Form 8949 sale amount")
    wash = amounts[wash_field]
    code = ("B" if correction else "") + ("W" if wash > 0 else "")
    return {
        "box": box, "description": description, "columnF": code,
        "columnD": format(amounts["proceeds"], "f"),
        "columnE": format(amounts["basis"], "f"),
        "columnG": format(correction + wash, "f") if code else None,
    }


def _f8949_sale_rows(
    part_id: str,
    sales: Mapping[str, Mapping[str, Any]],
    sites: Sequence[dict[str, Any]],
    pin_labels: Mapping[str, str],
) -> list[dict[str, Any]]:
    sites_by_pin = {site["pinId"]: site for site in sites}
    return [
        {
            "subject": subject, "citation": sites_by_pin[sale["id"]],
            **_f8949_sale_display(
                part_id, sale["value"], pin_labels.get(sale["id"], "Supporting record"),
            ),
        }
        for subject, sale in sales.items()
    ]


def _resolve_attachment(
    attachment: Mapping[str, Any],
    *,
    dispositions_by_symbol: Mapping[str, list[Mapping[str, Any]]],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    pin_labels: dict[str, str],
    dispositions: Sequence[Mapping[str, Any]] | None = None,
    publication_acts: Mapping[str, Mapping[str, Any]] | None = None,
    current_finding_ids: frozenset[str] | None = None,
    run_id: str | None = None,
    provenance_out: list[dict[str, Any]] | None = None,
    facts: Mapping[str, Fact] | None = None,
    members: Sequence[Mapping[str, Any]] | None = None,
    citation_names: Mapping[tuple[str, str], str] | None = None,
    show_f8949_row_codes: bool = False,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Resolve one attachment citizen to its status entry and, only when
    published, its itemization detail (ADR-0056).

    Returns ``(status, citation_group)``. ``status`` is always present -
    one of the three atomic dispositions (ADR-0036 Decision 1), never
    silence - and feeds the model's ``attachments`` list. ``citation_group``
    is non-``None`` only for the published case and feeds the unchanged
    ``citationGroups`` list, exactly as before this ADR.
    """
    symbol = attachment["publishes"]
    row = _one_row(dispositions_by_symbol.get(symbol, []), symbol=symbol)
    attachment_id = attachment["id"]
    title = attachment["title"].split(":", 1)[0].strip()

    if row["disposition"] == "inapplicable":
        if row.get("guard_result") is not False:
            raise PresentationModelError(f"unrecognized inapplicable disposition for attachment {attachment['id']!r}")
        status = {
            "id": attachment_id, "title": title,
            "resolved": {"disposition": "guard_inapplicable", "activeCodes": [], "act": None},
        }
        return status, None
    if row["disposition"] == "blocked":
        codes = [row["code"]] if "code" in row else []
        status = {
            "id": attachment_id, "title": title,
            "resolved": {"disposition": "blocked", "activeCodes": codes, "act": None},
        }
        return status, None
    if row["disposition"] != "published":
        raise PresentationModelError(f"unknown disposition {row['disposition']!r} for attachment {attachment['id']!r}")

    attachment_finding = publications_by_id.get(row.get("finding_id", ""))
    if attachment_finding is None:
        raise PresentationModelError(f"attachment cites unrecorded finding {row.get('finding_id')!r}")
    derived_parts = [
        part for part in attachment["itemizations"]
        if any(row_set["rows"]["op"] == "collect_subject_results" for row_set in part.get("row_sets", []))
    ]
    if derived_parts:
        from packages.derivation.publication_correspondence import matches_publication_act

        if publication_acts is None or run_id is None or current_finding_ids is None:
            raise PresentationModelError("derived attachment rows require same-run acts and current subjects")
        if not matches_publication_act(
            attachment_finding, publication_acts.get(attachment_finding["id"]), run_id, row.get("act_id"),
        ):
            raise PresentationModelError("attachment finding disagrees with its publication act")
        value = attachment_finding["value"]
        if (
            not isinstance(value, Mapping)
            or [item.get("part_id") for item in value.get("itemizations", [])]
            != [part["part_id"] for part in attachment["itemizations"]]
        ):
            raise PresentationModelError("derived attachment disagrees with the declared itemization parts")
        ledger = {
            entry["finding_id"]: entry
            for entry in dispositions or ()
            if entry.get("disposition") == "published" and "finding_id" in entry
        }
        current_facts = facts_of(state.fact_state)
        subject_types = {
            part["row_sets"][0]["rows"]["subject"]["id"] for part in derived_parts
        }
        current_subjects: dict[str, dict[str, str]] = {type_id: {} for type_id in subject_types}
        for fid in current_finding_ids:
            recorded = state.findings.get(fid)
            if recorded is None:
                continue
            fact_id = recorded["fact_id"]
            fact = current_facts.get(fact_id)
            if fact is not None and fact.fact_type_id in current_subjects:
                current = current_subjects[fact.fact_type_id]
                if fact_id in current:
                    raise PresentationModelError(f"derived attachment subject {fact_id!r} has multiple current findings")
                current[fact_id] = fid
    parts: list[dict[str, Any]] = []
    for itemization in attachment["itemizations"]:
        subject_sources: dict[str, str] = {}
        if attachment.get("schema") in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS and not any(
            entry.get("part_id") == itemization["part_id"]
            for entry in (attachment_finding.get("value") or {}).get("itemizations", [])
        ):
            # attachment-rule.v12: a part the run omitted is absent from the
            # page; the reason stays in the finding's `omitted_parts`.
            continue
        tie_symbol = itemization["tie_out"]["line_symbol"]
        tie_row = _one_row(dispositions_by_symbol.get(tie_symbol, []), symbol=tie_symbol)
        if tie_row["disposition"] != "published":
            raise PresentationModelError(f"itemization tie-out {tie_symbol!r} is not published")
        finding = publications_by_id.get(tie_row["finding_id"])
        if finding is None:
            raise PresentationModelError(f"itemization tie-out cites unrecorded finding {tie_row['finding_id']!r}")
        value = _numeric_value(finding["value"], symbol=tie_symbol)
        part_id = itemization["part_id"]
        value_itemization = None
        if isinstance(attachment_finding.get("value"), dict):
            value_itemization = next(
                (entry for entry in attachment_finding["value"].get("itemizations", []) if entry.get("part_id") == part_id),
                None,
            )
        if attachment.get("schema") in ATTACHMENT_PROJECTION_ROW_SETS_SCHEMAS:
            if value_itemization is None:
                raise PresentationModelError(f"attachment finding omits itemization value for {part_id!r}")
            assert isinstance(value_itemization, dict)
            if itemization in derived_parts:
                assert publication_acts is not None and run_id is not None
                rows = value_itemization.get("row_sets", [])
                if len(rows) != 1:
                    raise PresentationModelError(f"expected exactly one derived row set for {part_id!r}")
                spec = itemization["row_sets"][0]["rows"]
                if (
                    finding.get("symbol") != tie_symbol
                    or value_itemization.get("adjustment_rows") != []
                    or value_itemization.get("part_sum") != rows[0].get("row_sum")
                    or value_itemization.get("tie_out") != {
                        "line_symbol": tie_symbol, "line_value": rows[0].get("row_sum"),
                    }
                ):
                    raise PresentationModelError("derived attachment disagrees with its part tie-out")
                if not matches_publication_act(
                    finding, publication_acts.get(finding["id"]), run_id, tie_row.get("act_id"),
                ):
                    raise PresentationModelError("derived attachment subtotal disagrees with its publication act")
                subject_sources = _derived_attachment_subject_sources(
                    spec, rows[0], attachment_finding=attachment_finding, subtotal=finding,
                    publications=publications_by_id, acts=publication_acts, ledger=ledger,
                    subjects=current_subjects.get(spec["subject"]["id"], {}), run_id=run_id,
                )
                leaves = {(fid, "v1") for fid in subject_sources.values()}
            else:
                positive_ids = {
                    row["finding_id"]
                    for row_set in value_itemization.get("row_sets", [])
                    for row in row_set.get("rows", [])
                }
                leaves = {(finding_id, "v1") for finding_id in positive_ids}
                for finding_id, _version in leaves:
                    if finding_id not in state.findings:
                        raise PresentationModelError(f"citation lineage references unrecorded finding {finding_id!r}")
        else:
            leaves = _raw_leaves(
                finding["pins"], publications_by_id=publications_by_id, state=state, root_id=finding["id"]
            )
        sites: list[dict[str, Any]] = []
        for index, (leaf_id, leaf_version) in enumerate(sorted(leaves)):
            if _is_closure_finding(leaf_id, state):
                continue
            _store_pin_label(
                pin_labels,
                leaf_id,
                _finding_record_label(
                    leaf_id, state, facts=facts, members=members, citation_names=citation_names,
                ),
            )
            sites.append(_citation_site(f"{part_id}-src-{index}", leaf_id, leaf_version, itemization["label"]))
        tie_out_text = f"Reported subtotal: {value}"
        if attachment.get("schema") in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS and isinstance(value_itemization, dict) and "limited_to" in value_itemization:
            limited = value_itemization["limited_to"]
            def plain(text: Any) -> str:
                return format(Decimal(str(text)).normalize(), "f")

            tie_out_text = (
                f"Recorded: {plain(value_itemization['part_sum'])}. Limited to {limited['label']} of {plain(limited['value'])}. "
                f"On this line: {plain(value)}. Not counted: {plain(value_itemization['not_counted'])}."
            )
        part_model = {
            "heading": itemization["label"],
            "citationSites": sites,
            "tieOutText": tie_out_text,
        }
        if show_f8949_row_codes and part_id.endswith("-proceeds") and subject_sources:
            sales = {subject: state.findings[source_id] for subject, source_id in subject_sources.items()}
            part_model["saleRows"] = _f8949_sale_rows(part_id, sales, sites, pin_labels)
        parts.append(part_model)
        if attachment.get("schema") in ATTACHMENT_ADJUSTMENT_ROWS_PROJECTION_SCHEMAS:
            assert isinstance(value_itemization, dict)
            selected_adjustments = _validate_serialized_adjustment_correspondence(
                attachment,
                itemization,
                value_itemization,
                publications_by_id,
                state,
                dispositions or [row for rows in dispositions_by_symbol.values() for row in rows],
            )
            for adjustment_value in selected_adjustments:
                if not isinstance(adjustment_value, dict):
                    continue
                adj_label = str(adjustment_value.get("label") or "")
                adj_kind = str(adjustment_value.get("kind") or "")
                adjustment_sites: list[dict[str, Any]] = []
                existing_adjustment_part = next(
                    (
                        part for part in parts
                        if attachment.get("schema") in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS
                        and part.get("heading") == adj_label
                        and part.get("adjustmentKind") == adj_kind
                    ),
                    None,
                )
                site_offset = len(existing_adjustment_part.get("citationSites", [])) if existing_adjustment_part else 0
                for index, row in enumerate(adjustment_value.get("rows", [])):
                    leaf_id = row["finding_id"]
                    # v11's derived nominee path itemizes a published finding
                    # rather than a projected source assertion.  Keep the
                    # row-level citation on that published finding; the
                    # provenance walk below expands it to the recorded source
                    # leaves.  Direct/legacy rows still require a projected
                    # finding, as before.
                    if leaf_id not in state.findings and not (
                        attachment.get("schema") in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS
                        and leaf_id in publications_by_id
                        and str(leaf_id).startswith("finding:derived:")
                    ):
                        raise PresentationModelError(f"citation lineage references unrecorded finding {leaf_id!r}")
                    _store_pin_label(
                        pin_labels,
                        leaf_id,
                        _finding_record_label(
                            leaf_id, state, facts=facts, members=members, citation_names=citation_names,
                        ),
                    )
                    adjustment_sites.append(
                        _citation_site(
                            f"{part_id}-adjustment-{site_offset + index}",
                            leaf_id,
                            "v1",
                            adj_label,
                        )
                    )
                adjustment_part = {
                    "heading": adj_label,
                    "citationSites": adjustment_sites,
                    "tieOutText": f"Adjustment: -{adjustment_value['row_sum']}",
                }
                if attachment.get("schema") in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS:
                    # Preserve the producer's declared kind beside the
                    # displayed adjustment so standalone payload validation
                    # can check the group relationship without tax-specific
                    # labels or ids.
                    adjustment_part["adjustmentKind"] = adj_kind
                if existing_adjustment_part is None:
                    parts.append(adjustment_part)
                else:
                    # The form displays one aggregate adjustment label while
                    # provenanceGroups retain one group per report finding.
                    existing_adjustment_part["citationSites"].extend(adjustment_sites)
                    existing_adjustment_part["tieOutText"] += f"; {adjustment_part['tieOutText']}"
                if provenance_out is None:
                    continue
                for index, row in enumerate(adjustment_value.get("rows") or []):
                    fid = row.get("finding_id")
                    if not isinstance(fid, str) or not fid.startswith("finding:derived:"):
                        continue
                    finding = publications_by_id.get(fid)
                    if finding is None:
                        continue
                    finding_pins = finding.get("pins") or []
                    if not any(pin.get("role") == "citation" for pin in finding_pins if isinstance(pin, Mapping)):
                        raise PresentationModelError(
                            f"derived adjustment finding {fid!r} is missing citation lineage"
                        )
                    if not any(pin.get("role") == "computation" for pin in finding_pins if isinstance(pin, Mapping)):
                        raise PresentationModelError(
                            f"derived adjustment finding {fid!r} is missing rule lineage"
                        )
                    if not any(
                        pin.get("role") in {"input", "choice"}
                        for pin in finding_pins
                        if isinstance(pin, Mapping)
                    ):
                        raise PresentationModelError(
                            f"derived adjustment finding {fid!r} is missing contributing input lineage"
                        )
                    identities = _recorded_derived_pin_identities(
                        fid, publications_by_id, seen=frozenset()
                    )
                    if not identities:
                        raise PresentationModelError(
                            f"derived adjustment finding {fid!r} has empty recorded lineage"
                        )
                    reader = _reader_label_for_finding(finding, adj_label)
                    sites = []
                    for site_index, (leaf_id, leaf_version) in enumerate(sorted(identities)):
                        _store_pin_label(
                            pin_labels,
                            leaf_id,
                            _finding_record_label(
                                leaf_id, state, facts=facts, members=members, citation_names=citation_names,
                            ),
                        )
                        sites.append(
                            _citation_site(
                                f"provenance-{fid}-{site_index}",
                                leaf_id,
                                leaf_version,
                                reader,
                            )
                        )
                    provenance_out.append({
                        "id": fid,
                        "attachmentId": attachment_id,
                        "adjustmentKind": adj_kind,
                        "adjustmentLabel": adj_label,
                        "label": reader,
                        "citationSites": sites,
                        "tieOutText": f"Recorded contributing reduction {finding.get('value')}",
                    })

    group = {"id": attachment_id, "title": title, "parts": parts}
    status = {
        "id": attachment_id, "title": title,
        "resolved": {"disposition": "published", "activeCodes": [], "act": None},
    }
    return status, group


def build_presentation_model(
    *,
    run_id: str,
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    publications: Sequence[Any],
    dispositions: Sequence[Mapping[str, Any]],
    authorization: Mapping[str, Any] | None = None,
    workspace_revision: int | None = None,
    symbol_fact_types: Mapping[str, str] | None = None,
    adopted_package: tuple[str, str] | None = None,
    current_finding_ids: frozenset[str] | None = None,
    authoritative_acts: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the presentation-model.v1 payload from coordinator-internal state only.

    ``publications`` is ``RunResult.publications`` (a sequence of objects with
    an ``.act``/``.finding`` pair); ``dispositions`` is ``RunResult.dispositions``.
    Raises :class:`PresentationModelError` on any missing/ambiguous join,
    unknown disposition, invalid numeric publication, or untraceable citation
    lineage — never on a guess.

    ``symbol_fact_types``, when supplied, is the package's input-binding map
    (symbol -> fact type id); it lets a line blocked on a binding symbol name
    the question declared for that fact type. Omitted, behaviour is unchanged.

    ``authorization``, when supplied, is the production
    ``authorization.authorization_provenance(resolution)`` payload for this
    run's resolved standing authorization, so the resolved authorization
    reaches the production presentation/explanation root, not only the
    in-memory ``LiveCoordinatorOutcome``. Optional and omitted entirely from
    the model when ``None``, so existing callers that never resolve an
    authorization are unaffected.

    ``workspace_revision``, when supplied, is the workspace revision
    ``live_coordinate_run`` read for this run. It is the only addition this
    function reads from outside its own four coordinator-internal inputs,
    and only feeds the optional ``line21Explanation`` block (Track 1a); it is
    never read from the workspace log after the run.

    ``adopted_package``, when supplied, is ``(package id, version)`` of the
    package the run adopted. From core v75 a blocked selection line whose
    roots include an unconfirmed family names that family's closure question
    beside its selection reason. Omitted, or any earlier package, the
    selection reason stands alone, as before.
    """
    from packages.tax.loader import (
        COVERED_FLAG_REFUSAL_CODE,
        COVERED_FLAG_REFUSAL_SENTENCE,
        IDENTITY_EXCLUSIVITY_COLLISION_SENTENCE,
        SALE_COLLISION_CATEGORY_LABELS,
        STATEMENT_QUESTION_ENTITY_KINDS,
        STATEMENT_QUESTION_NEEDS,
        covered_flag_refusal_map,
        explains_identity_exclusivity_collision,
        labels_empty_selection_blocks,
        labels_statement_questions,
        later_any_arm_refs_while_count_blocked,
        shows_f8949_row_codes,
        unconfirmed_family_names_closure_question,
        withholding_statement_question_entities,
    )

    names_closure_question = (
        adopted_package is not None
        and unconfirmed_family_names_closure_question(adopted_package[0], adopted_package[1])
    )
    names_later_refs = (
        adopted_package is not None
        and later_any_arm_refs_while_count_blocked(adopted_package[0], adopted_package[1])
    )
    names_covered_flag_refusal = (
        adopted_package is not None
        and covered_flag_refusal_map(adopted_package[0], adopted_package[1]) is not None
    )
    explains_collision = (
        adopted_package is not None
        and explains_identity_exclusivity_collision(adopted_package[0], adopted_package[1])
    )
    refusal_sentence = COVERED_FLAG_REFUSAL_SENTENCE if names_covered_flag_refusal else None
    refusal_token = COVERED_FLAG_REFUSAL_CODE if names_covered_flag_refusal else None
    collision_sentence = IDENTITY_EXCLUSIVITY_COLLISION_SENTENCE if explains_collision else None
    collision_category_labels = SALE_COLLISION_CATEGORY_LABELS if explains_collision else None
    constraint_meanings = _constraint_meanings(resolved_members) if names_covered_flag_refusal else None
    _reject_unsupported_presentation_schemas(resolved_members)
    fields = [m for m in resolved_members if m.get("schema") in FIELD_SCHEMAS]
    attachments = [m for m in resolved_members if m.get("schema") in ATTACHMENT_SCHEMAS]
    rules_by_id = _rules_by_id(resolved_members)
    citation_names = {
        (member["fact_type"]["id"], member["fact_type"]["version"]): member["name"]
        for member in resolved_members if member.get("schema") == "citation-name.v1"
    }
    citations: dict[tuple[str, str], Mapping[str, Any]] = {}
    for member in resolved_members:
        if member.get("schema") == "citation.v1":
            identity = _citation_identity(member, owner="resolved citation citizen")
            if identity in citations:
                raise PresentationModelError(f"duplicate resolved citation identity {identity!r}")
            citations[identity] = member
    publications_by_id: dict[str, Mapping[str, Any]] = {}
    publication_act_findings: dict[str, Mapping[str, Any]] = {}
    publication_acts: dict[str, Mapping[str, Any]] = {}
    for publication in publications:
        finding = publication.finding
        finding_id = finding.get("id") if isinstance(finding, Mapping) else None
        if not isinstance(finding_id, str) or not finding_id:
            raise PresentationModelError("publication finding is missing a non-empty id")
        if finding_id in publications_by_id:
            raise PresentationModelError(f"duplicate publication finding id {finding_id!r}")
        publications_by_id[finding_id] = finding
        act = getattr(publication, "act", None)
        if isinstance(act, Mapping) and act.get("run_id") == run_id and isinstance(act.get("finding"), Mapping):
            publication_acts[finding_id] = act
            publication_act_findings[finding_id] = act["finding"]
    by_symbol = _dispositions_by_symbol(dispositions, rules_by_id)
    question_groups, question_refs_by_family, question_refs_by_fact_type = _question_group_catalog(
        resolved_members, state, current_finding_ids=current_finding_ids,
        authoritative_acts=authoritative_acts,
    )
    roster_members = _RosterMembers(rules_by_id, state)
    statement_questions = (
        _StatementQuestions(
            rules_by_id=rules_by_id, state=state, resolved_members=resolved_members,
            publications_by_id=publications_by_id, by_symbol=by_symbol,
            entity_kinds=STATEMENT_QUESTION_ENTITY_KINDS, needs=STATEMENT_QUESTION_NEEDS,
            withholding_entities=withholding_statement_question_entities(*adopted_package),
            current_finding_ids=current_finding_ids,
            adopted_package=adopted_package,
        )
        if adopted_package is not None and labels_statement_questions(adopted_package[0], adopted_package[1])
        else None
    )
    labels_selection_blocks = adopted_package is not None and labels_empty_selection_blocks(*adopted_package)
    sale_questions = _SaleQuestions(
        adopted_package, state, current_finding_ids, resolved_members, publications_by_id, publication_act_findings,
    )
    answer_explanations = _answer_explanation_sentences(
        resolved_members, state, current_finding_ids=current_finding_ids,
    )
    # A current Form 2555 amount needs a review link beside its separate
    # answer explanation. The linked target stays the same as when unanswered.
    amount_fact = "tax.us.2025.ctc.sch8812.no-form-2555-line45-or-line50-amount"
    amount_review_prompt = "Review your recorded answer about Form 2555 amounts."
    amount_explanations = {}
    for group_id, question_group in question_groups.items():
        target = question_group["answerTarget"]
        if target["factTypeId"] == amount_fact and target["factId"] in answer_explanations:
            amount_explanations[group_id] = answer_explanations[target["factId"]]
    member_violation_targets: dict[tuple[str, str], set[str]] = {}
    for pub in publications_by_id.values():
        sym = str(pub.get("symbol") or "")
        marker = ".member-validation.synthesized."
        if marker not in sym:
            continue
        fam_id = sym.split(marker, 1)[0]
        val = pub.get("value")
        if not isinstance(val, Mapping):
            continue
        mfid = val.get("member_fact_id")
        if not isinstance(mfid, str) or not mfid:
            continue
        for viol in val.get("violations") or ():
            if isinstance(viol, Mapping) and isinstance(viol.get("block_code"), str):
                member_violation_targets.setdefault((fam_id, viol["block_code"]), set()).add(mfid)

    pin_labels: dict[str, str] = {}
    sections: list[dict[str, Any]] = []
    graph_builder = GraphBuilder(publications_by_id, state.findings, run_id=run_id)
    section_roots: dict[str, dict[str, Any]] = {}
    disposition_nodes: dict[str, dict[str, Any]] = {}
    disposition_active: set[str] = set()
    producers_by_symbol: dict[str, list[Mapping[str, Any]]] = {}
    for rule in rules_by_id.values():
        producers_by_symbol.setdefault(str(rule["publishes"]), []).append(rule)

    def disposition_walk(symbol: str) -> str:
        if symbol in disposition_active:
            raise PresentationModelError("cyclic disposition explanation")
        if symbol in disposition_nodes:
            return symbol
        disposition_active.add(symbol)
        rows = by_symbol.get(symbol, [])
        published = [r for r in rows if r.get("disposition") == "published"]
        if len(published) > 1:
            raise PresentationModelError("ambiguous published disposition predecessor")
        blocked = [r for r in rows if r.get("disposition") == "blocked"]
        inapplicable = [r for r in rows if r.get("disposition") == "inapplicable"]
        selected = published[:1] or blocked or inapplicable
        node: dict[str, Any] = {"symbol": symbol, "records": [dict(r) for r in selected], "children": []}
        if published:
            try:
                node["findingRoot"] = graph_builder.add_root(str(published[0]["finding_id"]), role="input")
            except (KeyError, TypeError, ValueError) as exc:
                raise PresentationModelError("invalid disposition predecessor") from exc
        elif selected:
            selected_ids = {str(row.get("artifact_id")) for row in selected}
            relevant = [rule for rule in producers_by_symbol.get(symbol, []) if
                        not blocked or str(rule.get("id")) in selected_ids]
            required = {dep for rule in relevant for dep in rule.get("requires", []) if isinstance(dep, str)}
            for dependency in sorted(required & producers_by_symbol.keys()):
                node["children"].append(disposition_walk(dependency))
        disposition_active.remove(symbol)
        disposition_nodes[symbol] = node
        return symbol

    def field_closure_reasons(
        field: Mapping[str, Any], row: Mapping[str, Any], answer_sentences: set[str],
    ) -> list[dict[str, Any]]:
        closure_options: dict[str, Any] = {
            "resolved_members": resolved_members,
            "by_symbol": by_symbol,
            "question_refs_out": row_question_candidates,
            "withholding_reasons_out": withholding_reasons,
            "sale_reasons_out": sale_reasons,
            "sale_questions": sale_questions,
            "question_refs_by_family": question_refs_by_family,
            "question_refs_by_fact_type": question_refs_by_fact_type,
            "symbol_fact_types": symbol_fact_types,
            "later_any_arm_refs": names_later_refs,
            "refusal_sentence": refusal_sentence,
            "refusal_token": refusal_token,
            "constraint_meanings": constraint_meanings,
            "roster_members": roster_members,
            "member_violation_targets": member_violation_targets,
            "collision_sentence": collision_sentence,
            "collision_category_labels": collision_category_labels,
            "statement_questions": statement_questions,
            "labels_selection_blocks": labels_selection_blocks,
            "answer_explanations": answer_explanations,
            "answer_sentences_out": answer_sentences,
        }
        mixed_blocker = _line9_mixed_blocker_explanation(
            field, row, by_symbol, adopted_package,
        )
        if mixed_blocker is not None:
            explanation, partial_leaf = mixed_blocker
            closure_options.update({
                "partial_family": _NONCOVERED_LT_FAMILY,
                "partial_leaf": partial_leaf,
                "partial_explanation": explanation,
            })
        return _closure_question_reasons(row, **closure_options)

    for field in sorted(fields, key=lambda f: f["id"]):
        symbol = field["binds_symbol"]
        row = _one_row(by_symbol.get(symbol, []), symbol=symbol)
        section_id = _section_id(field)
        resolved, citation_sites = _resolve_field_row(
            row, field, section_id=section_id, publications_by_id=publications_by_id,
            state=state, run_id=run_id, pin_labels=pin_labels, members=resolved_members,
            citation_names=citation_names,
        )
        if resolved["disposition"] in _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS:
            _require_declared_field_citation_chain(field, row, rules_by_id, citations)
        producer = rules_by_id.get(str(row.get("artifact_id")))
        selection_attached = False
        row_question_candidates: list[dict[str, Any]] = []
        withholding_reasons: dict[str, list[dict[str, Any]]] = {}
        sale_reasons: dict[str, list[dict[str, Any]]] = {}
        answer_sentences: set[str] = set()
        if (resolved["disposition"] == "blocked" and producer is not None
                and producer.get("schema") in RULE_V13_SELECTION_SCHEMAS and "selection" in producer):
            reasons = _selection_blocked_reasons(
                row, producer, resolved_members=resolved_members, rules_by_id=rules_by_id, state=state,
                publications_by_id=publications_by_id, dispositions=dispositions,
            )
            if reasons:
                resolved["reasons"] = reasons
                selection_attached = True
        if resolved["disposition"] == "blocked" and "reasons" not in resolved:
            closure_reasons = field_closure_reasons(field, row, answer_sentences)
            if closure_reasons:
                resolved["reasons"] = closure_reasons
        elif selection_attached and names_closure_question and resolved["disposition"] == "blocked":
            # The selection reason is already attached, which used to skip
            # the closure walk. From core v75 the walk still runs, and its
            # question is named beside that reason.
            closure_reasons = field_closure_reasons(field, row, answer_sentences)
            if closure_reasons:
                selection_reasons = resolved["reasons"]
                combined_reasons, closure_reason_indices = _reasons_beside(
                    selection_reasons, closure_reasons,
                )
                resolved["reasons"] = combined_reasons
                for reference in row_question_candidates:
                    reference["reasonIndices"] = closure_reason_indices.get(
                        str(reference.get("question")), [],
                    )
        if row_question_candidates:
            question_refs = _finalize_question_references(
                row_question_candidates, resolved.get("reasons", []),
            )
            if question_refs:
                resolved["questionRefs"] = question_refs
        display_reasons = withholding_reasons | sale_reasons
        if display_reasons:
            resolved["reasons"] = _expand_withholding_reasons(
                resolved["reasons"], resolved.get("questionRefs", ()), display_reasons,
            )
        for reference in resolved.get("questionRefs", ()):
            explanation = amount_explanations.get(reference["groupId"])
            if explanation is not None:
                for index in reference["reasonIndices"]:
                    resolved["reasons"][index]["sentence"] = amount_review_prompt
                answer_sentences.add(explanation)
        if answer_sentences:
            # Append the unlinked sentences after assigning existing reason indices.
            reasons = resolved.setdefault("reasons", [])
            existing = {reason["sentence"] for reason in reasons}
            reasons.extend({"sentence": sentence} for sentence in sorted(answer_sentences - existing))
        if row["disposition"] == "published":
            try:
                graph_builder.add_root(str(row["finding_id"]), role="output", authorization=authorization)
            except (KeyError, TypeError, ValueError) as exc:
                raise PresentationModelError("invalid published explanation") from exc
            section_roots[section_id] = {"kind": "published", "root": len(graph_builder.roots) - 1}
        else:
            section_roots[section_id] = {"kind": "disposition", "root": disposition_walk(str(symbol))}
        sections.append({
            "id": section_id,
            "field": dict(field),
            "resolved": resolved,
            "citationSites": citation_sites,
        })

    decisions = _tie_breaker_decisions(
        state=state,
        publications_by_id=publications_by_id,
        members=resolved_members,
    )
    if decisions:
        for section in sections:
            if section["field"].get("binds_symbol") == _DTB_CHILD_COUNT_SYMBOL:
                section["tieBreakerDecisions"] = decisions

    field_citation_labels: dict[str, str | None] = {}
    presented = _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS
    for section in sections:
        if section["resolved"]["disposition"] not in presented:
            continue
        citation = section["field"].get("citation") or {}
        citation_id = citation.get("id")
        field_label = section["field"].get("label")
        if not isinstance(citation_id, str) or not citation_id:
            continue
        if not isinstance(field_label, str) or not field_label:
            continue
        previous = field_citation_labels.get(citation_id, field_label)
        field_citation_labels[citation_id] = field_label if previous == field_label else None
    for citation_id, field_label in field_citation_labels.items():
        _store_pin_label(pin_labels, citation_id, field_label)

    citation_groups: list[dict[str, Any]] = []
    attachments_out: list[dict[str, Any]] = []
    provenance_groups: list[dict[str, Any]] = []
    for attachment in sorted(attachments, key=lambda a: a["id"]):
        resolver_kwargs: dict[str, Any] = {
            "dispositions_by_symbol": by_symbol,
            "publications_by_id": publications_by_id,
            "state": state,
            "pin_labels": pin_labels,
            "dispositions": dispositions,
            "members": resolved_members,
        }
        if citation_names:
            resolver_kwargs["citation_names"] = citation_names
        # The contract-unit prototype installs a temporary resolver wrapper
        # with the pre-carrier signature. Keep that exploratory harness
        # runnable while the production resolver receives the new collector
        # explicitly; no prototype behavior is part of admission.
        if "provenance_out" in inspect.signature(_resolve_attachment).parameters:
            resolver_kwargs["provenance_out"] = provenance_groups
        if attachment["schema"] in ATTACHMENT_DERIVED_POSITIVE_ROW_SCHEMAS:
            resolver_kwargs.update(
                publication_acts=publication_acts, current_finding_ids=current_finding_ids, run_id=run_id,
            )
        if (
            attachment["id"] == _F8949_ATTACHMENT_ID and adopted_package is not None
            and shows_f8949_row_codes(*adopted_package)
        ):
            resolver_kwargs["show_f8949_row_codes"] = True
        status, group = _resolve_attachment(attachment, **resolver_kwargs)
        attachments_out.append(status)
        if group is not None:
            citation_groups.append(group)
            if resolver_kwargs.get("show_f8949_row_codes"):
                row = _one_row(by_symbol.get(attachment["publishes"], []), symbol=attachment["publishes"])
                graph_builder.add_root(row["finding_id"], role="output", authorization=authorization)

    unsupported_source_findings = [
        {
            "factTypeId": finding.fact_type_id,
            "factTypeTitle": finding.fact_type_title,
            "findingId": finding.finding_id,
            "factId": finding.fact_id,
            "value": finding.value,
        }
        for finding in untranslated_source_findings(state, resolved_members)
    ]

    used_question_group_ids = {
        reference["groupId"]
        for section in sections
        for reference in section["resolved"].get("questionRefs", [])
    }
    explanation_graph = graph_builder.to_dict()
    from packages.tax.f1099k_box4 import CORES as F1099K_BOX4_CORES

    if adopted_package in F1099K_BOX4_CORES:
        _label_f1099k_box4_trace(explanation_graph, pin_labels, state)
    model = {
        "schema": PRESENTATION_MODEL_VERSION,
        "runId": run_id,
        "pinLabels": pin_labels,
        "sections": sections,
        "citationGroups": citation_groups,
        "attachments": attachments_out,
        "unsupportedSourceFindings": unsupported_source_findings,
        "explanationGraph": explanation_graph,
        "sectionRoots": section_roots,
        "dispositionNodes": disposition_nodes,
        "questionGroups": [
            {**question_groups[group_id], "question": amount_review_prompt}
            if group_id in amount_explanations else question_groups[group_id]
            for group_id in sorted(used_question_group_ids)
        ],
    }
    if provenance_groups:
        model["provenanceGroups"] = provenance_groups
    if authorization is not None:
        model["authorization"] = dict(authorization)
    calculation_view = _calculation_view(
        resolved_members=resolved_members, state=state,
        publications=publications_by_id, dispositions=dispositions,
    )
    if calculation_view is not None:
        model["calculationView"] = calculation_view
    line21_explanation = _sli_line21_explanation(
        run_id=run_id, workspace_revision=workspace_revision, resolved_members=resolved_members,
        state=state, publications=publications, publications_by_id=publications_by_id, sections=sections,
    )
    if line21_explanation is not None:
        model["line21Explanation"] = line21_explanation
    mortgage_borrowing_adopted = any(
        member.get("id") == "tax.us.2025.mortgage-borrowing" and member.get("version") == "v1"
        and member.get("schema") == "bundle.v2" for member in resolved_members
    )
    mortgage_borrowing_activity = False
    if mortgage_borrowing_adopted:
        from packages.kernel.currency import compute_currency
        from packages.kernel.facts import facts_of
        current_ids = compute_currency(state).current_finding_ids
        current_facts = facts_of(state.fact_state)
        # Only current route carriers mean the connected-account path is
        # selected. Retained ceiling, shared answer, or other-debt findings
        # are not route activity (notably after an explicit account clear).
        mortgage_route_fact_types = {
            "tax.us.2025.mortgage.continuing-borrowing",
            "tax.us.2025.mortgage.continuing-borrowing-denied",
            "tax.us.2025.mortgage.continuing-borrowing-unresolved",
            "tax.us.2025.mortgage.continuing-borrowing-withdrawn",
            "tax.us.2025.f1098.borrowing-inclusion",
            "tax.us.2025.f1098.borrowing-denied",
            "tax.us.2025.f1098.borrowing-unresolved",
            "tax.us.2025.f1098.borrowing-withdrawn",
        }
        mortgage_borrowing_activity = any(
            finding_id in current_ids
            and (fact := current_facts.get(str(finding.get("fact_id")))) is not None
            and fact.fact_type_id in mortgage_route_fact_types
            for finding_id, finding in state.findings.items()
        )
    mortgage_explanation = None if mortgage_borrowing_activity else _mortgage_interest_explanation(
        resolved_members=resolved_members, state=state, publications=publications,
        publications_by_id=publications_by_id,
    )
    if mortgage_explanation is not None:
        model["mortgageInterestExplanation"] = mortgage_explanation
    mortgage_borrowing_explanation = _mortgage_borrowing_explanation(
        run_id=run_id, workspace_revision=workspace_revision, resolved_members=resolved_members, state=state,
        publications=publications, dispositions=dispositions,
    )
    if mortgage_borrowing_explanation is not None:
        model["mortgageBorrowingExplanation"] = mortgage_borrowing_explanation
    f1099k_explanation = _f1099k_statement_explanation(
        resolved_members=resolved_members, state=state, publications=publications,
        publications_by_id=publications_by_id, dispositions=dispositions,
    )
    if f1099k_explanation is not None:
        model["f1099kStatementExplanation"] = f1099k_explanation
    validate_presentation_model(model)
    return model


def _check_no_unsafe_strings(value: Any, path: str) -> None:
    if isinstance(value, str):
        if _UNSAFE_STRING_PATTERN.search(value):
            raise PresentationModelError(f"{path}: contains an unsafe serialization sequence")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_no_unsafe_strings(item, f"{path}[{index}]")
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or _UNSAFE_STRING_PATTERN.search(key):
                raise PresentationModelError(f"{path}: unsafe or non-string key {key!r}")
            _check_no_unsafe_strings(item, f"{path}.{key}")


def _validate_tie_breaker_decisions(rows: Any, path: str) -> None:
    """The optional child-count key: label, deciding fact, answer, and path.

    The sentence for that key lives on the page. This check rejects a missing
    or extra field. It does not accept a title gloss in place of the key.
    """
    if not isinstance(rows, list) or not rows:
        raise PresentationModelError(f"{path}: expected a non-empty list")
    required = frozenset({"childLabel", "factType", "answer", "path"})
    for index, row in enumerate(rows):
        row_path = f"{path}[{index}]"
        _require_keys(row, required, frozenset(), row_path)
        for key in ("childLabel", "factType", "answer", "path"):
            if not isinstance(row[key], str) or not row[key]:
                raise PresentationModelError(f"{row_path}.{key}: expected non-empty string")


def _require_keys(obj: Mapping[str, Any], required: frozenset[str], optional: frozenset[str], path: str) -> None:
    if not isinstance(obj, dict):
        raise PresentationModelError(f"{path}: expected an object")
    keys = set(obj)
    missing = required - keys
    if missing:
        raise PresentationModelError(f"{path}: missing key(s) {sorted(missing)}")
    unknown = keys - required - optional
    if unknown:
        raise PresentationModelError(f"{path}: unknown key(s) {sorted(unknown)}")


def _validate_citation_site(site: Mapping[str, Any], path: str) -> None:
    _require_keys(site, frozenset({"siteId", "pinId", "pinVersion", "context"}), frozenset(), path)
    for key in ("siteId", "pinId", "pinVersion", "context"):
        if not isinstance(site[key], str) or not site[key]:
            raise PresentationModelError(f"{path}.{key}: expected non-empty string")


def _validate_authorization_provenance(authorization: Any, path: str) -> None:
    """The optional ``authorization.authorization_provenance(...)`` payload.

    The resolved standing authorization is represented on the production
    presentation root, not only on the in-memory coordinator outcome.
    """
    _require_keys(
        authorization,
        frozenset({"kind", "role", "status", "grant_id", "detail", "admitted"}),
        frozenset(),
        path,
    )
    if authorization["kind"] != "authorization" or authorization["role"] != "authorization":
        raise PresentationModelError(f"{path}: expected kind/role 'authorization'")
    if not isinstance(authorization["status"], str) or not authorization["status"]:
        raise PresentationModelError(f"{path}.status: expected non-empty string")
    if authorization["grant_id"] is not None and not isinstance(authorization["grant_id"], str):
        raise PresentationModelError(f"{path}.grant_id: expected string or null")
    if not isinstance(authorization["detail"], dict):
        raise PresentationModelError(f"{path}.detail: expected an object")
    if not isinstance(authorization["admitted"], bool):
        raise PresentationModelError(f"{path}.admitted: expected boolean")


def _validate_resolved(resolved: Mapping[str, Any], path: str) -> None:
    if not isinstance(resolved, dict) or "disposition" not in resolved:
        raise PresentationModelError(f"{path}: missing disposition")
    disposition = resolved["disposition"]
    if disposition not in _KNOWN_DISPOSITIONS:
        raise PresentationModelError(f"{path}.disposition: unknown disposition {disposition!r}")
    if disposition in _NUMERIC_DISPOSITIONS:
        _require_keys(resolved, frozenset({"disposition", "value", "act"}), frozenset(), path)
        if not isinstance(resolved["value"], (int, float)) or isinstance(resolved["value"], bool):
            raise PresentationModelError(f"{path}.value: expected a number")
        if not isinstance(resolved["act"], dict):
            raise PresentationModelError(f"{path}.act: expected an object")
    elif disposition == "published_categorical":
        _require_keys(resolved, frozenset({"disposition", "act"}), frozenset(), path)
        if not isinstance(resolved["act"], dict):
            raise PresentationModelError(f"{path}.act: expected an object")
    elif disposition == "blocked":
        _require_keys(resolved, frozenset({"disposition", "activeCodes", "act"}), frozenset({"reasons"}), path)
        if resolved["act"] is not None:
            raise PresentationModelError(f"{path}.act: must be null for a blocked line")
        if not isinstance(resolved["activeCodes"], list) or not all(isinstance(c, str) for c in resolved["activeCodes"]):
            raise PresentationModelError(f"{path}.activeCodes: expected a list of strings")
        if "reasons" in resolved:
            reasons = resolved["reasons"]
            if not isinstance(reasons, list) or not reasons:
                raise PresentationModelError(f"{path}.reasons: expected a non-empty list")
            for index, reason in enumerate(reasons):
                rp = f"{path}.reasons[{index}]"
                _require_keys(reason, frozenset({"sentence"}), frozenset({
                    "factId", "statementLabel", "statementPayerLabel", "memberLabel", "memberOrdinal", "saleLabel",
                    "box7LossGroup",
                }), rp)
                if not isinstance(reason["sentence"], str) or not reason["sentence"]:
                    raise PresentationModelError(f"{rp}.sentence: expected non-empty string")
                if "memberLabel" in reason and (not isinstance(reason["memberLabel"], str) or not reason["memberLabel"]):
                    raise PresentationModelError(f"{rp}.memberLabel: expected non-empty string")
                if "memberOrdinal" in reason and ("memberLabel" not in reason
                                                  or not isinstance(reason["memberOrdinal"], int)
                                                  or isinstance(reason["memberOrdinal"], bool)
                                                  or reason["memberOrdinal"] < 1):
                    raise PresentationModelError(f"{rp}.memberOrdinal: expected a positive integer beside memberLabel")
                if "factId" in reason and (not isinstance(reason["factId"], str) or not reason["factId"]):
                    raise PresentationModelError(f"{rp}.factId: expected non-empty string")
                if "saleLabel" in reason:
                    name = reason["saleLabel"]
                    if set(reason) != {"sentence", "saleLabel"} or not has_sale_label_text(name):
                        raise PresentationModelError(f"{rp}.saleLabel: expected a display-only recorded sale name")
                label = reason.get("statementLabel", {})
                if not isinstance(label, dict) or not all(isinstance(v, str) and v for v in label.values()) \
                        or set(label) - {"lender", "statement", "taxYear"}:
                    raise PresentationModelError(f"{rp}.statementLabel: expected lender/statement/taxYear strings")
                if "statementPayerLabel" in reason:
                    name = reason["statementPayerLabel"]
                    if (not isinstance(name, str) or not name.strip()
                            or not label.get("statement", "").strip() or not label.get("taxYear", "").strip()
                            or "memberLabel" in reason or "factId" in reason):
                        raise PresentationModelError(f"{rp}.statementPayerLabel: expected a recorded name beside a statement")
                if "box7LossGroup" in reason:
                    group = reason["box7LossGroup"]
                    if (not isinstance(group, str) or not group.strip()
                            or not label.get("statement", "").strip() or not label.get("taxYear", "").strip()
                            or "memberLabel" in reason or "factId" in reason or "saleLabel" in reason):
                        raise PresentationModelError(
                            f"{rp}.box7LossGroup: expected a declared grouping key beside a statement"
                        )
    else:  # guard_inapplicable
        _require_keys(resolved, frozenset({"disposition", "act"}), frozenset(), path)
        if resolved["act"] is not None:
            raise PresentationModelError(f"{path}.act: must be null for a guard-inapplicable line")


_ATTACHMENT_DISPOSITIONS = frozenset({"published", "blocked", "guard_inapplicable"})


def _validate_attachment_resolved(resolved: Mapping[str, Any], path: str) -> None:
    """An attachment status entry (ADR-0056): always the same three keys,
    across all three dispositions - unlike a field row, an attachment has no
    single numeric/categorical value of its own to carry."""
    _require_keys(resolved, frozenset({"disposition", "activeCodes", "act"}), frozenset(), path)
    disposition = resolved.get("disposition")
    if disposition not in _ATTACHMENT_DISPOSITIONS:
        raise PresentationModelError(f"{path}.disposition: unknown attachment disposition {disposition!r}")
    if not isinstance(resolved["activeCodes"], list) or not all(isinstance(c, str) for c in resolved["activeCodes"]):
        raise PresentationModelError(f"{path}.activeCodes: expected a list of strings")
    if resolved["act"] is not None:
        raise PresentationModelError(f"{path}.act: must be null for an attachment status entry")


def _validate_calculation_view(view: Any) -> None:
    path = "$.calculationView"
    _require_keys(view, frozenset({"integrated", "amountSymbol", "groups"}), frozenset(), path)
    if view["integrated"] is not False:
        raise PresentationModelError(f"{path}.integrated: must be false")
    if not isinstance(view["amountSymbol"], str) or not view["amountSymbol"]:
        raise PresentationModelError(f"{path}.amountSymbol: expected non-empty string")
    groups = view["groups"]
    if not isinstance(groups, list) or not groups:
        raise PresentationModelError(f"{path}.groups: expected a non-empty list")
    seen: set[str] = set()

    def check_missing(entries: Any, where: str) -> None:
        if not isinstance(entries, list):
            raise PresentationModelError(f"{where}: expected a list")
        shapes = {"diagnostic": {"kind", "value"}, "symbol": {"kind", "value"},
                  "text": {"kind", "value"}, "parameter": {"kind", "id"},
                  "finding": {"kind", "findingId"}}
        for mi, entry in enumerate(entries):
            mp = f"{where}[{mi}]"
            if not isinstance(entry, Mapping) or entry.get("kind") not in shapes:
                raise PresentationModelError(f"{mp}: invalid classified missing entry")
            kind = entry["kind"]
            optional = {"factId", "symbol"} if kind == "finding" else {"version"} if kind == "parameter" else set()
            _require_keys(entry, frozenset(shapes[kind]), frozenset(optional), mp)
            for key in (shapes[kind] - {"kind"}) | (set(entry) & optional):
                if not isinstance(entry[key], str):
                    raise PresentationModelError(f"{mp}.{key}: expected string")
                if not entry[key]:
                    raise PresentationModelError(f"{mp}.{key}: expected non-empty string")
            if kind == "finding" and not any(key in entry for key in ("factId", "symbol")):
                raise PresentationModelError(f"{mp}: finding missing entry requires recorded factId or symbol")

    def check_pins(pins: Any, where: str) -> None:
        if not isinstance(pins, list):
            raise PresentationModelError(f"{where}: expected a list")
        for pi, pin in enumerate(pins):
            if not isinstance(pin, Mapping):
                raise PresentationModelError(f"{where}[{pi}]: expected a pin object")
            if pin.get("role") == "parameter" and ("origin" in pin or "basisOrigin" in pin):
                raise PresentationModelError(f"{where}[{pi}]: parameter pin cannot carry origin")

    for index, group in enumerate(groups):
        p = f"{path}.groups[{index}]"
        required = {"symbol", "factId", "ruleId", "ruleVersion", "disposition", "pins", "nodes", "responsibilities", "statementOutcome", "sourceFindings", "assumptions"}
        optional = {"statementLabel", "findingId", "value", "missing", "lineNote", "code"}
        _require_keys(group, frozenset(required), frozenset(optional), p)
        for key in ("symbol", "factId", "ruleId", "ruleVersion"):
            if not isinstance(group[key], str) or not group[key]:
                raise PresentationModelError(f"{p}.{key}: expected non-empty string")
        if group["symbol"] != f"{view['amountSymbol']}|{group['factId']}":
            raise PresentationModelError(f"{p}.symbol: does not match the exact keyed amount symbol")
        if group["symbol"] in seen:
            raise PresentationModelError(f"{p}.symbol: duplicate keyed amount")
        seen.add(group["symbol"])
        disposition = group["disposition"]
        if disposition not in {"published", "blocked", "inapplicable"}:
            raise PresentationModelError(f"{p}.disposition: unknown disposition {disposition!r}")
        if disposition == "published":
            if not isinstance(group.get("findingId"), str) or "value" not in group:
                raise PresentationModelError(f"{p}: published amount requires findingId and value")
            if "missing" in group or "code" in group:
                raise PresentationModelError(f"{p}: missing and code are forbidden on a published amount")
        elif disposition == "blocked":
            if ("findingId" in group or "value" in group or not isinstance(group.get("missing"), list)
                or not isinstance(group.get("code"), str) or not group["code"]):
                raise PresentationModelError(f"{p}: blocked amount requires missing and code, and forbids a value")
            check_missing(group["missing"], f"{p}.missing")
        elif "code" in group:
            raise PresentationModelError(f"{p}.code: forbidden on a non-blocked amount")
        elif any(key in group for key in ("findingId", "value", "missing")):
            raise PresentationModelError(f"{p}: inapplicable amount cannot carry a value or missing list")
        if not isinstance(group["pins"], list) or not isinstance(group["nodes"], list) or not isinstance(group["responsibilities"], list):
            raise PresentationModelError(f"{p}: pins, nodes and responsibilities must be lists")
        check_pins(group["pins"], f"{p}.pins")
        if not isinstance(group["sourceFindings"], list) or not isinstance(group["assumptions"], list):
            raise PresentationModelError(f"{p}: sourceFindings and assumptions must be lists")
        source_ids: set[str] = set()
        for si, source in enumerate(group["sourceFindings"]):
            sp = f"{p}.sourceFindings[{si}]"
            _require_keys(source, frozenset({"findingId", "factId", "value", "factTypeId", "factTypeVersion", "factTypeTitle"}), frozenset({"label", "origin"}), sp)
            if not all(isinstance(source.get(k), str) and source[k] for k in ("findingId", "factId", "factTypeId", "factTypeVersion", "factTypeTitle")):
                raise PresentationModelError(f"{sp}: finding and fact-type identity fields must be non-empty strings")
            if source["findingId"] in source_ids:
                raise PresentationModelError(f"{sp}.findingId: duplicate source finding")
            source_ids.add(source["findingId"])
            if "label" in source and (not isinstance(source["label"], str) or not source["label"]):
                raise PresentationModelError(f"{sp}.label: expected non-empty recorded label")
            if source.get("origin") not in {None, "assertion", "declared_default"}:
                raise PresentationModelError(f"{sp}.origin: invalid origin")
        assumption_ids: set[tuple[str, str, str]] = set()
        for ai, assumption in enumerate(group["assumptions"]):
            ap = f"{p}.assumptions[{ai}]"
            _require_keys(assumption, frozenset({"id", "version", "value", "consumerRuleId", "consumerFindingId"}), frozenset(), ap)
            if not all(isinstance(assumption.get(k), str) and assumption[k] for k in ("id", "version", "consumerRuleId")):
                raise PresentationModelError(f"{ap}: malformed parameter assumption")
            if assumption["consumerFindingId"] is not None and not isinstance(assumption["consumerFindingId"], str):
                raise PresentationModelError(f"{ap}.consumerFindingId: expected string or null")
            identity = (assumption["id"], assumption["version"], assumption["consumerRuleId"])
            if identity in assumption_ids:
                raise PresentationModelError(f"{ap}: duplicate assumption consumer")
            assumption_ids.add(identity)
        for ni, node in enumerate(group["nodes"]):
            np = f"{p}.nodes[{ni}]"
            _require_keys(node, frozenset({"findingId", "ruleId", "ruleVersion", "symbol", "value", "pins"}), frozenset({"basisOrigin"}), np)
            if not isinstance(node["pins"], list) or node.get("basisOrigin") not in {None, "assertion", "declared_default"}:
                raise PresentationModelError(f"{np}: malformed pins or basisOrigin")
            check_pins(node["pins"], f"{np}.pins")
        if "statementLabel" in group:
            label = group["statementLabel"]
            _require_keys(label, frozenset(), frozenset({"lender", "statement", "taxYear"}), f"{p}.statementLabel")
            if not label or any(not isinstance(v, str) or not v for v in label.values()):
                raise PresentationModelError(f"{p}.statementLabel: expected non-empty recorded labels")
        if "lineNote" in group and (not isinstance(group["lineNote"], str) or not group["lineNote"]):
            raise PresentationModelError(f"{p}.lineNote: expected non-empty string")
        outcome = group["statementOutcome"]
        _require_keys(outcome, frozenset({"route", "statementScope", "conclusion", "responsibilityFailures"}), frozenset(), f"{p}.statementOutcome")
        for axis_name in ("route", "statementScope", "conclusion"):
            axis = outcome[axis_name]
            _require_keys(axis, frozenset({"interpretation"}), frozenset({"ruleId", "ruleVersion", "readerRole", "symbol", "disposition", "code", "pins", "findingId", "value", "missing", "claims", "factId", "label", "suppliedFindingId", "suppliedValue", "claimType", "claimTypeVersion"}), f"{p}.statementOutcome.{axis_name}")
            if not isinstance(axis["interpretation"], str) or not axis["interpretation"]:
                raise PresentationModelError(f"{p}.statementOutcome.{axis_name}.interpretation: expected string")
            if "ruleId" in axis and (not isinstance(axis.get("readerRole"), str) or not isinstance(axis.get("ruleVersion"), str)):
                raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: producer identity is incomplete")
            disposition = axis.get("disposition")
            if disposition == "blocked":
                if "findingId" in axis or "value" in axis or "missing" not in axis:
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: malformed blocked outcome")
            elif disposition == "published":
                if not isinstance(axis.get("findingId"), str) or "value" not in axis or "missing" in axis:
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: malformed published outcome")
            elif disposition == "inapplicable":
                if any(k in axis for k in ("findingId", "value", "missing")):
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: inapplicable outcome carries a result")
            elif disposition is not None:
                raise PresentationModelError(f"{p}.statementOutcome.{axis_name}: unknown disposition")
            if "missing" in axis:
                if disposition != "blocked":
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}.missing: only allowed for blocked outcomes")
                check_missing(axis["missing"], f"{p}.statementOutcome.{axis_name}.missing")
            if "claims" in axis:
                if not isinstance(axis["claims"], list):
                    raise PresentationModelError(f"{p}.statementOutcome.{axis_name}.claims: expected a list")
                for ci, claim in enumerate(axis["claims"]):
                    cp = f"{p}.statementOutcome.{axis_name}.claims[{ci}]"
                    claim_optional = {"ruleId", "ruleVersion", "readerRole", "symbol", "disposition", "code", "pins", "findingId", "value", "missing", "label", "claimType", "claimTypeVersion", "suppliedFindingId", "suppliedValue"}
                    _require_keys(claim, frozenset({"interpretation", "factId"}), frozenset(claim_optional), cp)
                    if not all(isinstance(claim[k], str) and claim[k] for k in ("interpretation", "factId")):
                        raise PresentationModelError(f"{cp}: interpretation and factId must be non-empty strings")
                    if "label" in claim and (not isinstance(claim["label"], str) or not claim["label"]):
                        raise PresentationModelError(f"{cp}.label: expected a recorded non-empty label")
                    if "missing" in claim:
                        check_missing(claim["missing"], f"{cp}.missing")
                    if "ruleId" in claim and (not isinstance(claim.get("readerRole"), str) or not isinstance(claim.get("ruleVersion"), str)):
                        raise PresentationModelError(f"{cp}: classifier producer identity is incomplete")
                    if "claimTypeVersion" in claim and not isinstance(claim["claimTypeVersion"], str):
                        raise PresentationModelError(f"{cp}.claimTypeVersion: expected string")
                    if "pins" in claim:
                        check_pins(claim["pins"], f"{cp}.pins")
        if not isinstance(outcome["responsibilityFailures"], list):
            raise PresentationModelError(f"{p}.statementOutcome.responsibilityFailures: expected a list")
        for fi, failure in enumerate(outcome["responsibilityFailures"]):
            fp = f"{p}.statementOutcome.responsibilityFailures[{fi}]"
            _require_keys(failure, frozenset({"ruleId", "symbol", "code", "missing", "explainedBy"}), frozenset(), fp)
            if not all(isinstance(failure[k], str) for k in ("ruleId", "symbol", "code")) or not isinstance(failure["explainedBy"], list):
                raise PresentationModelError(f"{fp}: malformed responsibility failure")
            check_missing(failure["missing"], f"{fp}.missing")
        for rindex, responsibility in enumerate(group["responsibilities"]):
            rp = f"{p}.responsibilities[{rindex}]"
            _require_keys(responsibility, frozenset({"ruleId", "ruleVersion", "symbol", "findingId", "value", "pins"}), frozenset({"wording"}), rp)
            for key in ("ruleId", "ruleVersion", "symbol", "findingId"):
                if not isinstance(responsibility[key], str) or not responsibility[key]:
                    raise PresentationModelError(f"{rp}.{key}: expected non-empty string")
            if not isinstance(responsibility["pins"], list):
                raise PresentationModelError(f"{rp}.pins: expected a list")
            check_pins(responsibility["pins"], f"{rp}.pins")
            if "wording" in responsibility and (not isinstance(responsibility["wording"], str) or not responsibility["wording"]):
                raise PresentationModelError(f"{rp}.wording: expected non-empty string")
        if (outcome["conclusion"].get("interpretation") != "published"
            and (group["responsibilities"] or "lineNote" in group)):
            raise PresentationModelError(f"{p}: responsibilities and lineNote require a published conclusion")
        if outcome["conclusion"].get("interpretation") == "published":
            if (outcome["route"].get("interpretation") != "bare"
                or outcome["statementScope"].get("interpretation") != "no-whole-amount-disqualifier"):
                raise PresentationModelError(f"{p}: published bare conclusion lacks its required outcome axes")
        if "lineNote" in group:
            conclusion_fid = outcome["conclusion"].get("findingId")
            if not isinstance(conclusion_fid, str) or not any(
                any(pin.get("id") == conclusion_fid for pin in resp.get("pins", []) if isinstance(pin, Mapping))
                for resp in group["responsibilities"]
            ):
                raise PresentationModelError(f"{p}.lineNote: requires a published responsibility pinned to the conclusion")


def project_presentation_v1(model: Mapping[str, Any]) -> dict[str, Any]:
    """Return the named historical view without inventing graph data."""
    validate_presentation_model(model)
    result = dict(model)
    if result["schema"] in {V2_PRESENTATION_MODEL_VERSION, PRESENTATION_MODEL_VERSION}:
        result.pop("explanationGraph")
        result.pop("sectionRoots")
        result.pop("dispositionNodes")
        if result["schema"] == PRESENTATION_MODEL_VERSION:
            result.pop("questionGroups")
            projected_sections = []
            for section in result["sections"]:
                row = dict(section)
                resolved = dict(row["resolved"])
                resolved.pop("questionRefs", None)
                row["resolved"] = resolved
                projected_sections.append(row)
            result["sections"] = projected_sections
        result["schema"] = LEGACY_PRESENTATION_MODEL_VERSION
    return result


def _validate_question_groups(model: Mapping[str, Any]) -> None:
    from packages.tax.sale_recording import is_sale_flag_producer
    groups = model.get("questionGroups")
    if not isinstance(groups, list):
        raise PresentationModelError("$.questionGroups: expected a list")
    by_id: dict[str, Mapping[str, Any]] = {}
    by_target: set[tuple[str, str, str, str | None]] = set()
    for index, group in enumerate(groups):
        path = f"$.questionGroups[{index}]"
        _require_keys(group, frozenset({"id", "question", "answerTarget", "producers"}), frozenset(), path)
        if not isinstance(group["id"], str) or not group["id"] or group["id"] in by_id:
            raise PresentationModelError(f"{path}.id: expected unique non-empty string")
        if not isinstance(group["question"], str) or not group["question"].strip():
            raise PresentationModelError(f"{path}.question: expected non-empty string")
        target = group["answerTarget"]
        tp = f"{path}.answerTarget"
        _require_keys(
            target,
            frozenset({"factTypeId", "factTypeVersion", "factId", "identityKeys"}),
            frozenset({"statementLabel"}),
            tp,
        )
        for key in ("factTypeId", "factTypeVersion", "factId"):
            if not isinstance(target[key], str) or not target[key]:
                raise PresentationModelError(f"{tp}.{key}: expected non-empty string")
        keys = target["identityKeys"]
        if not isinstance(keys, list) or not keys:
            raise PresentationModelError(f"{tp}.identityKeys: expected a non-empty list")
        key_names: set[str] = set()
        identity: list[tuple[str, str]] = []
        for key_index, key in enumerate(keys):
            kp = f"{tp}.identityKeys[{key_index}]"
            _require_keys(key, frozenset({"name", "value"}), frozenset(), kp)
            name, value = key["name"], key["value"]
            if not isinstance(name, str) or not name or name in key_names:
                raise PresentationModelError(f"{kp}.name: expected a unique non-empty string")
            if not isinstance(value, str) or not value:
                raise PresentationModelError(f"{kp}.value: expected non-empty string")
            key_names.add(name)
            identity.append((name, value))
        statement_label = target.get("statementLabel")
        if statement_label is not None:
            label_path = f"{tp}.statementLabel"
            _require_keys(
                statement_label,
                frozenset(),
                frozenset({"lender", "statement", "taxYear"}),
                label_path,
            )
            if (
                not isinstance(statement_label, Mapping)
                or not (statement_label.get("statement") or statement_label.get("lender"))
                or any(not isinstance(value, str) or not value for value in statement_label.values())
            ):
                raise PresentationModelError(f"{label_path}: expected safe statement labels")
        try:
            canonical_fact_id = fact_id_for(target["factTypeId"], tuple(identity))
        except (TypeError, ValueError) as exc:
            raise PresentationModelError(f"{tp}: malformed identity keys") from exc
        if target["factId"] != canonical_fact_id:
            raise PresentationModelError(f"{tp}.factId: does not match its identity keys")
        producers = group["producers"]
        if not isinstance(producers, list) or not producers:
            raise PresentationModelError(f"{path}.producers: expected a non-empty list")
        seen_producers: set[tuple[str, str, str]] = set()
        for producer_index, producer in enumerate(producers):
            pp = f"{path}.producers[{producer_index}]"
            _require_keys(producer, frozenset({"schema", "id", "version"}), frozenset(), pp)
            if any(not isinstance(producer[key], str) or not producer[key] for key in ("schema", "id", "version")):
                raise PresentationModelError(f"{pp}: expected non-empty producer identity strings")
            producer_key = (producer["schema"], producer["id"], producer["version"])
            if producer_key in seen_producers:
                raise PresentationModelError(f"{pp}: duplicate producer reference")
            seen_producers.add(producer_key)
        flag_producers = [pin for pin in producers if is_sale_flag_producer(target["factTypeId"], pin)]
        if flag_producers and len(producers) != 1:
            raise PresentationModelError(f"{path}.producers: conflicting sale field producers")
        field_question = flag_producers[0]["id"] if flag_producers else None
        expected_id = _question_group_id(target["factTypeId"], target["factTypeVersion"], keys, field_question)
        if group["id"] != expected_id:
            raise PresentationModelError(f"{path}.id: does not match answer target")
        target_key = (target["factTypeId"], target["factTypeVersion"], target["factId"], field_question)
        if target_key in by_target:
            raise PresentationModelError(f"{path}.answerTarget: duplicate group for answer target")
        by_target.add(target_key)
        by_id[group["id"]] = group

    referenced_groups: set[str] = set()
    for section_index, section in enumerate(model.get("sections", [])):
        if not isinstance(section, Mapping) or not isinstance(section.get("resolved"), Mapping):
            continue
        resolved = section["resolved"]
        refs = resolved.get("questionRefs")
        if refs is None:
            continue
        rp = f"$.sections[{section_index}].resolved.questionRefs"
        if resolved.get("disposition") != "blocked" or not isinstance(refs, list) or not refs:
            raise PresentationModelError(f"{rp}: expected non-empty references on a blocked row")
        reasons = resolved.get("reasons")
        if not isinstance(reasons, list) or not reasons:
            raise PresentationModelError(f"{rp}: linked reasons are missing")
        row_group_ids: set[str] = set()
        for reference_index, reference in enumerate(refs):
            p = f"{rp}[{reference_index}]"
            _require_keys(reference, frozenset({"groupId", "reasonIndices", "scopes"}), frozenset(), p)
            group_id = reference["groupId"]
            group = by_id.get(group_id) if isinstance(group_id, str) else None
            if group is None or group_id in row_group_ids:
                raise PresentationModelError(f"{p}.groupId: unknown or duplicate group reference")
            row_group_ids.add(group_id)
            referenced_groups.add(group_id)
            indices = reference["reasonIndices"]
            if not isinstance(indices, list) or not indices:
                raise PresentationModelError(f"{p}.reasonIndices: expected a non-empty list")
            seen_indices: set[int] = set()
            for reason_index in indices:
                if not isinstance(reason_index, int) or isinstance(reason_index, bool) or reason_index < 0 or reason_index >= len(reasons) or reason_index in seen_indices:
                    raise PresentationModelError(f"{p}.reasonIndices: invalid reason index")
                reason = reasons[reason_index]
                if not isinstance(reason, Mapping) or reason.get("sentence") != group["question"]:
                    raise PresentationModelError(f"{p}.reasonIndices: linked reason differs from question")
                if "memberLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: member reasons cannot link to a question group")
                if "saleLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: sale names cannot link to a question group")
                if "statementPayerLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: payer-labelled reasons cannot link to a question group")
                if "box7LossGroup" in reason:
                    raise PresentationModelError(
                        f"{p}.reasonIndices: grouped loss reasons cannot link to a question group"
                    )
                seen_indices.add(reason_index)
            scopes = reference["scopes"]
            if not isinstance(scopes, list) or not scopes:
                raise PresentationModelError(f"{p}.scopes: expected a non-empty list")
            seen_scopes: set[tuple[str, str, str, str]] = set()
            for scope_index, scope in enumerate(scopes):
                sp = f"{p}.scopes[{scope_index}]"
                if not isinstance(scope, Mapping):
                    raise PresentationModelError(f"{sp}: expected an object")
                kind = scope.get("kind")
                expected = {"kind", "id", "status"} if kind == "fact" else {"kind", "id", "version", "status"}
                optional = {"horizonId"} if kind == "family" else set()
                _require_keys(scope, frozenset(expected), frozenset(optional), sp)
                if not isinstance(scope["id"], str) or not scope["id"]:
                    raise PresentationModelError(f"{sp}.id: expected non-empty string")
                if kind == "family" and (not isinstance(scope["version"], str) or not scope["version"]):
                    raise PresentationModelError(f"{sp}.version: expected non-empty string")
                if "horizonId" in scope and (not isinstance(scope["horizonId"], str) or not scope["horizonId"]):
                    raise PresentationModelError(f"{sp}.horizonId: expected non-empty string")
                if kind not in {"family", "fact"} or scope["status"] not in {"current", "stale", "unanswered"}:
                    raise PresentationModelError(f"{sp}: invalid scope kind or status")
                if kind == "fact" and scope["id"] != group["answerTarget"]["factId"]:
                    raise PresentationModelError(f"{sp}.id: fact scope differs from answer target")
                scope_key = (str(kind), str(scope["id"]), str(scope.get("version", "")), str(scope.get("horizonId", "")))
                if scope_key in seen_scopes:
                    raise PresentationModelError(f"{sp}: duplicate scope")
                seen_scopes.add(scope_key)
    if referenced_groups != set(by_id):
        raise PresentationModelError("$.questionGroups: every group must be linked from a row")


@cache
def _f8949_itemization_specs() -> tuple[Mapping[str, Any], ...]:
    # Core v119 adopts this immutable citizen. Its labels are the authority
    # for saved headings, including headings of parts with no citation sites.
    from packages.tax.loader import TAX_CONTENT_DIR

    attachment = json.loads((TAX_CONTENT_DIR / "attachment.f8949.v8.json").read_bytes())
    return tuple(attachment["itemizations"])


def _f8949_pinned_parts(
    model: Mapping[str, Any], graph: Mapping[str, Any],
) -> list[dict[str, Any]] | None:
    """Rebuild the complete ordered Form 8949 group from its pinned attachment."""
    from packages.derivation.runner import derived_finding_id
    from packages.tax.loader import shows_f8949_row_codes

    published = any(
        entry["id"] == _F8949_ATTACHMENT_ID and entry["resolved"]["disposition"] == "published"
        for entry in model["attachments"]
    )
    has_group = any(group["id"] == _F8949_ATTACHMENT_ID for group in model["citationGroups"])
    if not (published or has_group):
        return None

    nodes = graph["nodes"]
    # The run's adoption pins identify a successor even when the attachment
    # root has been removed. No optional presentation row is the version gate.
    if not any(
        edge["pin"]["role"] == "adoption"
        and shows_f8949_row_codes(edge["pin"]["id"], edge["pin"]["version"])
        for node in nodes.values() for edge in node["edges"]
    ):
        return None
    if not published or not has_group:
        raise ValueError("Form 8949 group disagrees with the published attachment status")
    root, = (
        root for root in graph["roots"] if root["role"] == "output"
        and nodes[root["target"]]["symbol"] == _F8949_ATTACHMENT_SYMBOL
    )
    attachment = nodes[root["target"]]
    pins = sorted(
        (edge["pin"] for edge in attachment["edges"]),
        key=lambda pin: (pin["role"], pin["id"], pin["version"]),
    )
    adoption, = (pin for pin in pins if pin["role"] == "adoption")
    if (
        not shows_f8949_row_codes(adoption["id"], adoption["version"])
        or root.get("authorization") != model.get("authorization")
        or derived_finding_id({"symbol": attachment["symbol"], "value": attachment["value"], "pins": pins})
        != attachment["id"]
    ):
        raise ValueError("invalid Form 8949 attachment publication")

    publications = {
        edge["pin"]["id"]: nodes[edge["target"]]
        for edge in attachment["edges"]
        if edge["pin"]["role"] == "input" and edge["pin"].get("origin") == "derived"
    }
    parts = []
    for spec, itemization in zip(_f8949_itemization_specs(), attachment["value"]["itemizations"], strict=True):
        part_id, heading = spec["part_id"], spec["label"]
        row_spec, = spec["row_sets"]
        row_set, = itemization["row_sets"]
        tie_out = itemization["tie_out"]
        if part_id != itemization["part_id"] or tie_out["line_symbol"] != spec["tie_out"]["line_symbol"]:
            raise ValueError("invalid Form 8949 itemization")
        subtotal = _numeric_value(tie_out["line_value"], symbol=tie_out["line_symbol"])
        sales = {}
        for row in row_set["rows"]:
            column = publications[row["finding_id"]]
            symbol, sep, subject = column["symbol"].partition("|")
            if (
                column["kind"] != "derived" or not sep or not subject or subject in sales
                or symbol != row_spec["rows"]["symbol"] or not subject.startswith(row_spec["rows"]["subject"]["id"] + "|")
                or column["value"] != row["value"]
            ):
                raise ValueError("invalid Form 8949 column publication")
            sale, = (
                nodes[edge["target"]] for edge in column["edges"]
                if edge["pin"]["role"] == "input" and edge["pin"].get("origin") == "assertion"
                and nodes[edge["target"]]["kind"] == "input"
            )
            sales[subject] = sale
        pins_by_sale = sorted({(sale["id"], sale["version"]) for sale in sales.values()})
        sites = [_citation_site(f"{part_id}-src-{index}", pin_id, version, heading)
                 for index, (pin_id, version) in enumerate(pins_by_sale)]
        part: dict[str, Any] = {
            "heading": heading, "tieOutText": f"Reported subtotal: {subtotal}", "citationSites": sites,
        }
        if part_id.endswith("-proceeds") and sales:
            part["saleRows"] = _f8949_sale_rows(part_id, sales, sites, model["pinLabels"])
        parts.append(part)
    return parts


def _validate_f8949_part(part: Mapping[str, Any], pinned: Mapping[str, Any], path: str) -> None:
    for key in ("heading", "tieOutText", "citationSites"):
        if part[key] != pinned[key]:
            raise PresentationModelError(f"{path}.{key}: disagrees with the pinned itemization")
    rows, expected = part.get("saleRows", []), pinned.get("saleRows", [])
    if part.keys() != pinned.keys() or not isinstance(rows, list) or len(rows) != len(expected):
        raise PresentationModelError(f"{path}.saleRows: expected complete coverage of the pinned itemization")
    for index, (row, pinned_row) in enumerate(zip(rows, expected, strict=True)):
        if row != pinned_row:
            raise PresentationModelError(f"{path}.saleRows[{index}]: disagrees with the pinned sale")


def validate_presentation_model(model: Mapping[str, Any]) -> None:
    """Strict structural validation: unknown keys and invalid combinations reject."""
    if model.get("schema") in {V2_PRESENTATION_MODEL_VERSION, PRESENTATION_MODEL_VERSION}:
        schema_name = str(model["schema"])
        if "explanationGraph" not in model or "sectionRoots" not in model or "dispositionNodes" not in model:
            raise PresentationModelError("missing shared explanation")
        try:
            validate_output_schema(schema_name, model)
            if schema_name == PRESENTATION_MODEL_VERSION:
                _validate_question_groups(model)
            graph = model["explanationGraph"]
            validate_graph(graph)
            pinned_parts = _f8949_pinned_parts(model, graph) if schema_name == PRESENTATION_MODEL_VERSION else None
            if graph["run_id"] != model["runId"]:
                raise ValueError("explanation run mismatch")
            roots = model["sectionRoots"]
            if not isinstance(roots, dict) or set(roots) != {section["id"] for section in model["sections"]}:
                raise ValueError("section roots do not match sections")
            for section in model["sections"]:
                item = roots[section["id"]]
                if section["resolved"]["disposition"] in _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS:
                    if set(item) != {"kind", "root"} or item["kind"] != "published" or not isinstance(item["root"], int) or isinstance(item["root"], bool) or not 0 <= item["root"] < len(graph["roots"]):
                        raise ValueError("invalid section root")
                    root = graph["roots"][item["root"]]
                    if root.get("authorization") != model.get("authorization"):
                        raise ValueError("section authorization mismatch")
                    target = root["target"]
                    node = graph["nodes"][target]
                    finding = section["resolved"]["act"]["finding"]
                    if section["resolved"]["act"].get("run_id") != model["runId"]:
                        raise ValueError("section run mismatch")
                    if node["kind"] != "derived" or any(node[key] != finding.get(source) for key, source in (("id", "id"), ("version", "version"), ("symbol", "symbol"), ("value", "value"))):
                        raise ValueError("section root finding mismatch")
                    pins = sorted(finding["pins"], key=lambda pin: (pin["role"], pin["id"]))
                    if [edge["pin"] for edge in node["edges"]] != pins:
                        raise ValueError("section root pins mismatch")
                    producers = [pin for pin in finding["pins"] if pin["role"] in {"computation", "applicability", "field-mapping", "cross-form-bridge"}]
                    if node["produced_by"] != (producers[-1] if producers else None):
                        raise ValueError("section producer mismatch")
                elif set(item) != {"kind", "root"} or item["kind"] != "disposition":
                    raise ValueError("invalid disposition root")
                else:
                    entry = model["dispositionNodes"][item["root"]]
                    records = entry["records"]
                    if not isinstance(records, list) or not records or not all(isinstance(row, dict) and row.get("disposition") == ("inapplicable" if section["resolved"]["disposition"] == "guard_inapplicable" else section["resolved"]["disposition"]) for row in records):
                        raise ValueError("section disposition mismatch")
                    if entry["symbol"] != section["field"]["binds_symbol"]:
                        raise ValueError("section disposition symbol mismatch")
            disposition_nodes = model["dispositionNodes"]
            if not isinstance(disposition_nodes, dict):
                raise ValueError("invalid disposition table")
            active: set[str] = set()
            done: set[str] = set()
            def check_disposition(key: str) -> None:
                if key in active:
                    raise ValueError("cyclic disposition explanation")
                if key in done:
                    return
                entry = disposition_nodes[key]
                if not isinstance(entry, dict) or not {"symbol", "records", "children"} <= set(entry) or set(entry) - {"symbol", "records", "children", "findingRoot"} or entry.get("symbol") != key or not isinstance(entry.get("children"), list) or not isinstance(entry["records"], list) or not all(isinstance(row, dict) for row in entry["records"]):
                    raise ValueError("invalid disposition node")
                if "findingRoot" in entry:
                    if entry["findingRoot"] not in graph["nodes"] or graph["nodes"][entry["findingRoot"]]["kind"] != "derived" or len(entry["records"]) != 1 or entry["records"][0].get("disposition") != "published" or entry["records"][0].get("finding_id") != graph["nodes"][entry["findingRoot"]]["id"]:
                        raise ValueError("invalid disposition predecessor")
                elif any(row.get("disposition") == "published" for row in entry["records"]):
                    raise ValueError("missing disposition predecessor")
                active.add(key)
                for child in entry["children"]:
                    check_disposition(child)
                active.remove(key)
                done.add(key)
            for key in disposition_nodes:
                check_disposition(key)
        except (AttributeError, InvalidOperation, KeyError, OSError, OverflowError, TypeError, ValueError) as exc:
            raise PresentationModelError("invalid shared explanation") from exc
        legacy = dict(model)
        legacy.pop("explanationGraph")
        legacy.pop("sectionRoots")
        legacy.pop("dispositionNodes")
        if schema_name == PRESENTATION_MODEL_VERSION:
            legacy.pop("questionGroups")
            legacy_sections = []
            for section in legacy["sections"]:
                row = dict(section)
                resolved = dict(row["resolved"])
                resolved.pop("questionRefs", None)
                row["resolved"] = resolved
                legacy_sections.append(row)
            legacy["sections"] = legacy_sections
        legacy["schema"] = LEGACY_PRESENTATION_MODEL_VERSION
        _validate_legacy_presentation_model(legacy, pinned_parts=pinned_parts)
        return
    _validate_legacy_presentation_model(model)


def _validate_legacy_presentation_model(
    model: Mapping[str, Any], *, pinned_parts: Sequence[Mapping[str, Any]] | None = None,
) -> None:
    _require_keys(
        model,
        frozenset({
            "schema", "runId", "pinLabels", "sections", "citationGroups", "attachments",
            "unsupportedSourceFindings",
        }),
        frozenset({"authorization", "provenanceGroups", "calculationView", "line21Explanation", "mortgageInterestExplanation", "mortgageBorrowingExplanation", "f1099kStatementExplanation"}),
        "$",
    )
    if "authorization" in model:
        _validate_authorization_provenance(model["authorization"], "$.authorization")
    if "calculationView" in model:
        _validate_calculation_view(model["calculationView"])
    if "line21Explanation" in model:
        _validate_line21_explanation(model["line21Explanation"])
    if "mortgageInterestExplanation" in model:
        _validate_mortgage_interest_explanation(model["mortgageInterestExplanation"])
    if "mortgageBorrowingExplanation" in model:
        _validate_mortgage_borrowing_explanation(model["mortgageBorrowingExplanation"])
    if "f1099kStatementExplanation" in model:
        _validate_f1099k_statement_explanation(model["f1099kStatementExplanation"])
    if model["schema"] != LEGACY_PRESENTATION_MODEL_VERSION:
        raise PresentationModelError(f"$.schema: expected {LEGACY_PRESENTATION_MODEL_VERSION!r}")
    if not isinstance(model["runId"], str) or not model["runId"]:
        raise PresentationModelError("$.runId: expected non-empty string")
    if not isinstance(model["pinLabels"], dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v for k, v in model["pinLabels"].items()
    ):
        raise PresentationModelError("$.pinLabels: expected a string-to-non-empty-string mapping")

    if not isinstance(model["sections"], list):
        raise PresentationModelError("$.sections: expected a list")
    seen_section_ids: set[str] = set()
    for index, section in enumerate(model["sections"]):
        path = f"$.sections[{index}]"
        _require_keys(
            section,
            frozenset({"id", "field", "resolved", "citationSites"}),
            frozenset({"tieBreakerDecisions"}),
            path,
        )
        if "tieBreakerDecisions" in section:
            _validate_tie_breaker_decisions(section["tieBreakerDecisions"], f"{path}.tieBreakerDecisions")
        if not isinstance(section["id"], str) or not section["id"]:
            raise PresentationModelError(f"{path}.id: expected non-empty string")
        if section["id"] in seen_section_ids:
            raise PresentationModelError(f"{path}.id: duplicate section id {section['id']!r}")
        seen_section_ids.add(section["id"])
        if not isinstance(section["field"], dict) or section["field"].get("schema") not in FIELD_SCHEMAS:
            raise PresentationModelError(f"{path}.field: expected a form-field citizen")
        _validate_resolved(section["resolved"], f"{path}.resolved")
        if not isinstance(section["citationSites"], list):
            raise PresentationModelError(f"{path}.citationSites: expected a list")
        for site_index, site in enumerate(section["citationSites"]):
            _validate_citation_site(site, f"{path}.citationSites[{site_index}]")

    if not isinstance(model["citationGroups"], list):
        raise PresentationModelError("$.citationGroups: expected a list")
    seen_pinned_group = False
    for index, group in enumerate(model["citationGroups"]):
        path = f"$.citationGroups[{index}]"
        _require_keys(group, frozenset({"id", "title", "parts"}), frozenset(), path)
        if not isinstance(group["id"], str) or not group["id"]:
            raise PresentationModelError(f"{path}.id: expected non-empty string")
        if not isinstance(group["title"], str) or not group["title"]:
            raise PresentationModelError(f"{path}.title: expected non-empty string")
        if not isinstance(group["parts"], list) or not group["parts"]:
            raise PresentationModelError(f"{path}.parts: expected a non-empty list")
        optional_part_keys = {"adjustmentKind"}
        check_pinned = pinned_parts is not None and group["id"] == _F8949_ATTACHMENT_ID
        if check_pinned:
            assert pinned_parts is not None
            if seen_pinned_group or len(group["parts"]) != len(pinned_parts):
                raise PresentationModelError(f"{path}.parts: expected the complete pinned Form 8949 group")
            seen_pinned_group = True
            optional_part_keys.add("saleRows")
        for part_index, part in enumerate(group["parts"]):
            part_path = f"{path}.parts[{part_index}]"
            _require_keys(
                part,
                frozenset({"heading", "citationSites", "tieOutText"}),
                frozenset(optional_part_keys),
                part_path,
            )
            if not isinstance(part["heading"], str) or not part["heading"]:
                raise PresentationModelError(f"{part_path}.heading: expected non-empty string")
            if not isinstance(part["tieOutText"], str) or not part["tieOutText"]:
                raise PresentationModelError(f"{part_path}.tieOutText: expected non-empty string")
            if not isinstance(part["citationSites"], list):
                raise PresentationModelError(f"{part_path}.citationSites: expected a list")
            for site_index, site in enumerate(part["citationSites"]):
                _validate_citation_site(site, f"{part_path}.citationSites[{site_index}]")
            if check_pinned:
                assert pinned_parts is not None
                _validate_f8949_part(part, pinned_parts[part_index], part_path)

    if not isinstance(model["attachments"], list):
        raise PresentationModelError("$.attachments: expected a list")
    seen_attachment_ids: set[str] = set()
    for index, attachment in enumerate(model["attachments"]):
        path = f"$.attachments[{index}]"
        _require_keys(attachment, frozenset({"id", "title", "resolved"}), frozenset(), path)
        if not isinstance(attachment["id"], str) or not attachment["id"]:
            raise PresentationModelError(f"{path}.id: expected non-empty string")
        if attachment["id"] in seen_attachment_ids:
            raise PresentationModelError(f"{path}.id: duplicate attachment id {attachment['id']!r}")
        seen_attachment_ids.add(attachment["id"])
        if not isinstance(attachment["title"], str) or not attachment["title"]:
            raise PresentationModelError(f"{path}.title: expected non-empty string")
        _validate_attachment_resolved(attachment["resolved"], f"{path}.resolved")

    if "provenanceGroups" in model:
        groups = model["provenanceGroups"]
        if not isinstance(groups, list):
            raise PresentationModelError("$.provenanceGroups: expected a list")
        published_group_ids = {
            group["id"]
            for group in model.get("citationGroups") or []
            if isinstance(group, Mapping) and isinstance(group.get("id"), str)
        }
        parts_by_attachment: dict[str, list[dict[str, Any]]] = {}
        for citation_group in model.get("citationGroups") or []:
            if not isinstance(citation_group, Mapping):
                continue
            gid = citation_group.get("id")
            if isinstance(gid, str):
                parts_by_attachment[gid] = [
                    part for part in (citation_group.get("parts") or []) if isinstance(part, dict)
                ]
        required = frozenset({
            "id", "attachmentId", "adjustmentKind", "adjustmentLabel",
            "label", "citationSites", "tieOutText",
        })
        seen_ids: set[str] = set()
        kinds_by_part: dict[tuple[str, str], str] = {}
        expected_ids_by_part: dict[tuple[str, str], set[str]] = {}
        groups_by_part: dict[tuple[str, str], set[str]] = {}
        for index, group in enumerate(groups):
            path = f"$.provenanceGroups[{index}]"
            _require_keys(group, required, frozenset(), path)
            for key in (
                "id", "attachmentId", "adjustmentKind", "adjustmentLabel", "label", "tieOutText",
            ):
                if not isinstance(group[key], str) or not group[key]:
                    raise PresentationModelError(f"{path}.{key}: expected non-empty string")
            if group["id"] in seen_ids:
                raise PresentationModelError(f"{path}.id: duplicate provenance group id {group['id']!r}")
            seen_ids.add(group["id"])
            attachment_id = group["attachmentId"]
            if attachment_id not in published_group_ids:
                raise PresentationModelError(
                    f"{path}.attachmentId: {attachment_id!r} is not a published citation group"
                )
            part_key = (attachment_id, group["adjustmentLabel"])
            prior_kind = kinds_by_part.get(part_key)
            if prior_kind is not None and prior_kind != group["adjustmentKind"]:
                raise PresentationModelError(
                    f"{path}: adjustmentKind {group['adjustmentKind']!r} conflicts with the other groups for adjustmentLabel {group['adjustmentLabel']!r}"
                )
            kinds_by_part[part_key] = group["adjustmentKind"]
            matching_parts = [
                part for part in parts_by_attachment.get(attachment_id, [])
                if part.get("heading") == group["adjustmentLabel"]
            ]
            if len(matching_parts) != 1:
                raise PresentationModelError(
                    f"{path}.adjustmentLabel: {group['adjustmentLabel']!r} does not uniquely identify an adjustment part on {attachment_id!r}"
                )
            displayed_kind = matching_parts[0].get("adjustmentKind")
            if not isinstance(displayed_kind, str) or not displayed_kind:
                raise PresentationModelError(
                    f"{path}.adjustmentKind: displayed adjustment does not declare its producer kind"
                )
            if group["adjustmentKind"] != displayed_kind:
                raise PresentationModelError(
                    f"{path}.adjustmentKind: does not match the displayed adjustment kind"
                )
            sites = group["citationSites"]
            if not isinstance(sites, list) or not sites:
                raise PresentationModelError(f"{path}.citationSites: expected a non-empty list")
            site_ids: set[str] = set()
            for site_index, site in enumerate(sites):
                _validate_citation_site(site, f"{path}.citationSites[{site_index}]")
                site_id = site["siteId"]
                if site_id in site_ids:
                    raise PresentationModelError(f"{path}.citationSites: duplicate site id {site_id!r}")
                site_ids.add(site_id)
            if group["id"] in {site["pinId"] for site in sites}:
                raise PresentationModelError(f"{path}: grouping id must not be presented as a citation pin")
            groups_by_part.setdefault(part_key, set()).add(group["id"])

        # Each derived adjustment row is one and only one provenance group.
        # The row's citation sites are the structural join available in this
        # presentation-only model; this keeps cardinality checking generic
        # and avoids teaching the validator tax-specific fact identities.
        for attachment_id, parts in parts_by_attachment.items():
            for part in parts:
                label = part.get("heading")
                if not isinstance(label, str):
                    continue
                part_key = (attachment_id, label)
                expected = {
                    site["pinId"]
                    for site in part.get("citationSites", [])
                    if isinstance(site, Mapping)
                    and isinstance(site.get("pinId"), str)
                    and site["pinId"].startswith("finding:derived:")
                }
                if expected:
                    expected_ids_by_part[part_key] = expected
                    actual = groups_by_part.get(part_key, set())
                    if actual != expected:
                        raise PresentationModelError(
                            f"$.provenanceGroups: expected exactly one group for each contributing finding on {attachment_id!r}/{label!r}"
                        )
        for part_key in groups_by_part:
            if part_key not in expected_ids_by_part:
                raise PresentationModelError(
                    f"$.provenanceGroups: group has no contributing finding on {part_key[0]!r}/{part_key[1]!r}"
                )

    if not isinstance(model["unsupportedSourceFindings"], list):
        raise PresentationModelError("$.unsupportedSourceFindings: expected a list")
    for index, entry in enumerate(model["unsupportedSourceFindings"]):
        path = f"$.unsupportedSourceFindings[{index}]"
        _require_keys(
            entry,
            frozenset({"factTypeId", "factTypeTitle", "findingId", "factId", "value"}),
            frozenset(),
            path,
        )
        for key in ("factTypeId", "factTypeTitle", "findingId", "factId"):
            if not isinstance(entry[key], str) or not entry[key]:
                raise PresentationModelError(f"{path}.{key}: expected non-empty string")

    _check_no_unsafe_strings(model, "$")


__all__ = [
    "PRESENTATION_MODEL_VERSION",
    "PresentationModelError",
    "build_presentation_model",
    "validate_presentation_model",
]
