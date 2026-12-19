"""Shared constants, error type, and lookup helpers for presentation projection."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Sequence

from packages.kernel.facts import FactTypeDeclaration
from packages.kernel.findings import FindingState

PRESENTATION_MODEL_VERSION = "presentation-model.v1"
# The flat view of a saved presentation: the model without its explanation
# graph, section roots, disposition nodes and question groups. Not a
# published schema; ``project_presentation_v1`` produces it and the
# validator checks a model's core fields through it.
LEGACY_PRESENTATION_MODEL_VERSION = "presentation-model.flat"

FIELD_SCHEMAS = frozenset({"form-field.v1"})
ATTACHMENT_SCHEMAS = frozenset({"attachment-rule.v1"})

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
    declaration: Mapping[str, Any] = state.fact_state.fact_types.get(fact_type_id, {})
    title = declaration.get("title") if isinstance(declaration, Mapping) else None
    schema = declaration.get("value_schema") if isinstance(declaration, Mapping) else None
    if isinstance(declaration, FactTypeDeclaration) and schema is not None:
        schema = declaration.value_schema_json()
    labels = schema.get("oneOf") if isinstance(schema, Mapping) else None
    value_label = next((row.get("description") for row in labels or []
                        if isinstance(row, Mapping) and row.get("const") == value
                        and isinstance(row.get("description"), str)), None)
    return (title if isinstance(title, str) and title else fact_type_id, value_label)


def _sli_statement_identity(raw_keys: Any) -> tuple[str, str, str] | None:
    keys = dict(raw_keys)
    lender, statement, tax_year = keys.get("lender"), keys.get("statement"), keys.get("tax-year")
    if not isinstance(lender, str) or not isinstance(statement, str) or not isinstance(tax_year, str):
        return None
    if not lender or not statement or not tax_year:
        return None
    return (lender, statement, tax_year)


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
