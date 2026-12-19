"""Rule expression roots, field bindings and category literals."""

from __future__ import annotations

from typing import Any, Iterable, Mapping, TYPE_CHECKING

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


def _iter_bounded_selection_dynamic_ops(expr: Any) -> Iterable[str]:
    """Yield dynamic evaluator nodes outside the bounded path contract.

    The v9 expression grammar is intentionally broader than the selected
    nominee path.  A path/default may use ordinary refs and arithmetic, but a
    source-set, parameter, table, categorical, rounding, or conditional
    dependency node would need its own declaration and provenance surface.
    Reject every such node here rather than letting one of the older walkers
    miss a newly-added operation (for example ``count`` or
    ``conditional_dependency_set``).
    """
    if isinstance(expr, dict):
        op = expr.get("op")
        if isinstance(op, str) and op in _BOUNDED_SELECTION_DYNAMIC_OPS:
            yield op
        for value in expr.values():
            yield from _iter_bounded_selection_dynamic_ops(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_bounded_selection_dynamic_ops(item)


def _rule_expression_nodes(citizen: Mapping[str, Any]) -> tuple[Any, ...]:
    """Return every expression declared by an ordinary or v9 rule.

    v9 keeps the evaluator grammar unchanged but moves the selected line-2b
    expressions under ``selection``.  The aggregate producer has no value
    expression.  Centralizing this walk keeps package reachability,
    parameter closure, and the structural guards honest without inventing a
    second expression language.
    """
    nodes: list[Any] = [citizen.get("when"), citizen.get("value")]
    selection = citizen.get("selection")
    if isinstance(selection, Mapping):
        nodes.append(selection)
        for path in selection.get("paths", []):
            if isinstance(path, Mapping):
                nodes.extend((path.get("when"), path.get("value")))
        default = selection.get("default")
        if isinstance(default, Mapping):
            nodes.extend((default.get("when"), default.get("value")))
    return tuple(nodes)


def _iter_ref_field_bindings(expr: Any) -> Iterable[tuple[str, str]]:
    """Yield ``(name, field)`` for every ``ref`` node that names a field."""
    if isinstance(expr, dict):
        if (
            expr.get("op") == "ref"
            and isinstance(expr.get("name"), str)
            and isinstance(expr.get("field"), str)
        ):
            yield expr["name"], expr["field"]
        for value in expr.values():
            yield from _iter_ref_field_bindings(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_ref_field_bindings(item)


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
    from packages.derivation.package_validation import MemberIssue

    issues: list[MemberIssue] = []
    pin_id = str(citizen.get("id", ""))
    pin_version = str(citizen.get("version", ""))
    seen: set[tuple[str, str]] = set()
    for expr_key in ("when", "value"):
        for symbol, field in _iter_ref_field_bindings(citizen.get(expr_key)):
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


def _iter_cds_member_names(expr: Any) -> Iterable[str]:
    """Yield ``ref`` names declared as ``conditional_dependency_set`` members.

    ADR-0037's node names its active dependency set in one closed list; this
    is a narrower cousin of ``_iter_ref_names`` used only to locate the
    declared-absence symbols ADR-0038's domain guard must check, never the
    ordinary reads elsewhere in the expression tree.
    """
    if isinstance(expr, dict):
        if expr.get("op") == "conditional_dependency_set":
            for member in expr.get("members", []):
                if isinstance(member, dict) and member.get("op") == "ref" and isinstance(member.get("name"), str):
                    yield member["name"]
        for value in expr.values():
            yield from _iter_cds_member_names(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_cds_member_names(item)


def _iter_category_literal_fact_types(expr: Any) -> Iterable[str]:
    """Yield fact type ids named by ``category_literal`` nodes anywhere in
    an expression tree - the signal that a symbol is read categorically,
    not merely present as an ordinary numeric/other conditional_dependency_
    set member."""
    if isinstance(expr, dict):
        if expr.get("op") == "category_literal":
            fact_type = expr.get("fact_type")
            fact_type_id = fact_type.get("id") if isinstance(fact_type, dict) else fact_type
            if isinstance(fact_type_id, str):
                yield fact_type_id
        for value in expr.values():
            yield from _iter_category_literal_fact_types(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_category_literal_fact_types(item)


def _iter_category_literal_fact_type_pins(expr: Any) -> Iterable[tuple[str, str]]:
    """Yield ``(id, version)`` exact pins named by ``category_literal`` nodes.

    Unlike ``_iter_category_literal_fact_types``, which discards the version
    for check 10a's domain guard, this keeps it: an exact pin declares a
    specific fact-type version, and a package that no longer admits that
    exact version as a member has silently changed what the citizen actually
    validates against without changing the citizen's own declared bytes.
    """
    if isinstance(expr, dict):
        if expr.get("op") == "category_literal":
            fact_type = expr.get("fact_type")
            if isinstance(fact_type, dict):
                fact_type_id = fact_type.get("id")
                fact_type_version = fact_type.get("version")
                if isinstance(fact_type_id, str) and isinstance(fact_type_version, str):
                    yield (fact_type_id, fact_type_version)
        for value in expr.values():
            yield from _iter_category_literal_fact_type_pins(value)
    elif isinstance(expr, list):
        for item in expr:
            yield from _iter_category_literal_fact_type_pins(item)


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
