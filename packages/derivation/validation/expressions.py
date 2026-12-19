"""Rule expression helpers, field bindings and category-domain checks."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, TYPE_CHECKING

from packages.derivation.rule_ast import expr_facts, parse_expr

if TYPE_CHECKING:
    from packages.derivation.package_validation import MemberIssue


_BOUNDED_SELECTION_DYNAMIC_OPS = frozenset({
    "bound_sources",
    "bracket_fold",
    "category_literal",
    "categorical_compare",
    "collect",
    "collect_categorical_all_equal",
    "conditional_dependency_set",
    "count",
    "parameter",
    "range_lookup",
    "require_closed",
    "round",
})


FIELD_REF_UNKNOWN_FIELD = "FIELD_REF_UNKNOWN_FIELD"
FIELD_REF_NOT_OBJECT = "FIELD_REF_NOT_OBJECT"


def _fact_type_for_pin(
    fact_type_id: str,
    version: str | None,
    fact_types_by_id: Mapping[str, Mapping[str, Any]],
    fact_types_by_key: Mapping[tuple[str, str], Mapping[str, Any]] | None,
) -> Mapping[str, Any] | None:
    """The fact type a binding names. Several versions and no pin do not collapse."""
    if fact_types_by_key is not None and version is not None:
        return fact_types_by_key.get((fact_type_id, version))
    if fact_types_by_key is not None:
        matches = [fact for (fact_id, _fact_version), fact in fact_types_by_key.items() if fact_id == fact_type_id]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            return None
    return fact_types_by_id.get(fact_type_id)


def _check_field_ref_pairs(
    pin_id: str,
    pin_version: str,
    pairs: Iterable[tuple[str, str]],
    fact_types_by_id: Mapping[str, Mapping[str, Any]],
    binding_fact_types: Mapping[str, str],
    *,
    fact_types_by_key: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    binding_versions: Mapping[str, str] | None = None,
) -> list[MemberIssue]:
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    seen: set[tuple[str, str]] = set()
    for symbol, field in pairs:
        key = (symbol, field)
        if key in seen:
            continue
        seen.add(key)
        fact_type_id = binding_fact_types.get(symbol, symbol)
        version = None if binding_versions is None else binding_versions.get(symbol)
        fact_type = _fact_type_for_pin(
            fact_type_id, version, fact_types_by_id, fact_types_by_key,
        )
        if fact_type is None:
            issues.append(MemberIssue(
                pin_id, pin_version, FIELD_REF_UNKNOWN_FIELD,
                f"field-ref binds symbol {symbol!r} (fact type "
                f"{fact_type_id!r}), which is not a known fact type in "
                f"this package's surface",
            ))
            continue
        value_schema = fact_type.get("value_schema")
        properties = value_schema.get("properties") if isinstance(value_schema, dict) else None
        if not isinstance(properties, dict):
            issues.append(MemberIssue(
                pin_id, pin_version, FIELD_REF_NOT_OBJECT,
                f"field-ref names {field!r} on {fact_type_id!r}, which "
                f"has no value_schema.properties (scalar or non-object "
                f"fact types cannot be field-indexed)",
            ))
            continue
        if field not in properties:
            issues.append(MemberIssue(
                pin_id, pin_version, FIELD_REF_UNKNOWN_FIELD,
                f"field-ref names {field!r} on {fact_type_id!r}, which "
                f"has no such property in its value_schema "
                f"(known: {sorted(properties)})",
            ))
    return issues


def check_field_ref_bindings(
    citizen: Mapping[str, Any],
    fact_types_by_id: Mapping[str, Mapping[str, Any]],
    binding_fact_types: Mapping[str, str],
    *,
    fact_types_by_key: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    binding_versions: Mapping[str, str] | None = None,
) -> list[MemberIssue]:
    """Reject ``field`` selectors the bound fact type cannot support.

    ADR-0067 Decision 4: a misspelled field, a field on a fact type with no
    ``value_schema.properties``, and a field on a scalar fact type all fail
    closed at load time — never a silent None/zero at evaluation.

    When ``binding_versions`` is supplied, the lookup is the binding's exact
    ``(id, version)``. A sibling version of the same id is not consulted.
    Callers that only have an id-keyed map keep that map.
    """
    facts = expr_facts([parse_expr(citizen.get("when")), parse_expr(citizen.get("value"))])
    pairs = ((ref.name, ref.field) for ref in facts.refs if ref.field is not None)
    return _check_field_ref_pairs(
        str(citizen.get("id", "")),
        str(citizen.get("version", "")),
        pairs,
        fact_types_by_id,
        binding_fact_types,
        fact_types_by_key=fact_types_by_key,
        binding_versions=binding_versions,
    )


def _is_yes_no_domain(value_schema: dict[str, Any]) -> bool:
    """Whether ``value_schema`` declares the closed {yes, no} categorical domain.

    ADR-0038 production condition 1 requires the *domain*, not one specific
    JSON serialization of it. Two spellings are accepted as equivalent,
    because the corpus uses both for the identical closed {yes, no} domain:

    - ``{"enum": ["yes", "no"]}``
    - ``{"type": "string", "enum": ["yes", "no"]}``

    Both require the enum to be *exactly* ``{"yes", "no"}`` (no additional
    values), and when ``type`` is present it must be ``"string"`` (rejecting
    booleans and any other incompatible type). No other key is tolerated:
    this is a bounded recognition of two equivalent spellings, not general
    JSON-Schema equivalence, so a materially different schema (extra
    constraints, a different structure) still fails.
    """
    keys = set(value_schema)
    if keys not in ({"enum"}, {"type", "enum"}):
        return False
    if "type" in value_schema and value_schema["type"] != "string":
        return False
    domain = value_schema.get("enum")
    return isinstance(domain, list) and set(domain) == {"yes", "no"} and len(domain) == 2


def _version_at_least(version: object, minimum: int) -> bool:
    """True when a "vN" version string names N >= minimum (a malformed version is not)."""
    text = str(version)
    return text.startswith("v") and text[1:].isdigit() and int(text[1:]) >= minimum
