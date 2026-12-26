"""Parse a schema-valid rule or attachment citizen into typed nodes, once.

The raw citizen dict is kept on the parsed citizen: checksums, records and
output still read it. What the engine reads repeatedly (the symbols an
expression names, the source sets it touches) is computed here, at parse
time, instead of by a recursive dict walk at each use.

An op outside the closed union raises ``RuleAstError``. So does a field a node
declares but the citizen lacks or mistypes: parsing trusts the published
schema for shape, not for the closed set of ops it cannot enforce by type.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from packages.derivation.rule_ast.nodes import (
    AddExpr,
    AllExpr,
    AnyExpr,
    BlockExpr,
    BoundSourcesExpr,
    BracketFoldExpr,
    CategoricalCompareExpr,
    CategoryLiteralExpr,
    ChooseExpr,
    CollectCategoricalAllEqualExpr,
    CollectExpr,
    CollectMembersExpr,
    CollectSubjectResultsExpr,
    CompareExpr,
    ConditionalDependencySetExpr,
    CountExpr,
    DateCompareExpr,
    DivideExpr,
    EnumeratePublishedExpr,
    ExactPin,
    Expr,
    Layered,
    LayeredChild,
    LayeredNodeValue,
    LayeredValue,
    LinkCountExpr,
    LinkCoverageExpr,
    MaxExpr,
    MultiplyExpr,
    NotExpr,
    ParameterExpr,
    RangeLookupExpr,
    RefExpr,
    RequireClosedExpr,
    RequirePairedExpr,
    RoundExpr,
    RowSource,
    SharedKeyCountExpr,
    StandingDefault,
    SubtractExpr,
)
from packages.derivation.rule_ast.symbols import ExprFacts, expr_facts, layered_symbols, layered_values
from packages.derivation.shapes import ATTACHMENT_RULE_SCHEMA, RULE_ARTIFACT_SCHEMA


class RuleAstError(ValueError):
    """A citizen holds an op or field the closed node union does not."""


# -- field access ------------------------------------------------------------


def _where(raw: Mapping[str, Any]) -> str:
    return f"op {raw.get('op')!r}"


def _str(raw: Mapping[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str):
        raise RuleAstError(f"{_where(raw)}: {key!r} must be a string")
    return value


def _int(raw: Mapping[str, Any], key: str) -> int:
    value = raw.get(key)
    if isinstance(value, float) and value.is_integer():
        return int(value)  # the schema's "integer" admits 2.0
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuleAstError(f"{_where(raw)}: {key!r} must be an integer")
    return value


def _optional_str(raw: Mapping[str, Any], key: str) -> str | None:
    if key not in raw:
        return None
    return _str(raw, key)


def _strs(raw: Mapping[str, Any], key: str, *, required: bool = True) -> tuple[str, ...]:
    value = raw.get(key)
    if value is None and not required:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise RuleAstError(f"{_where(raw)}: {key!r} must be a list of strings")
    return tuple(value)


def _pin(raw: Mapping[str, Any], key: str) -> ExactPin:
    return _pin_of(raw.get(key), f"{_where(raw)}: {key!r}")


def _pin_of(value: object, label: str) -> ExactPin:
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("id"), str)
        or not isinstance(value.get("version"), str)
    ):
        raise RuleAstError(f"{label} must be an exact {{id, version}} pin")
    return ExactPin(value["id"], value["version"])


def _child(raw: Mapping[str, Any], key: str) -> Expr:
    if key not in raw:
        raise RuleAstError(f"{_where(raw)}: missing {key!r}")
    return parse_expr(raw[key])


def _args(raw: Mapping[str, Any]) -> tuple[Expr, ...]:
    args = raw.get("args")
    if not isinstance(args, list) or not args:
        raise RuleAstError(f"{_where(raw)}: 'args' must be a non-empty list")
    return tuple(parse_expr(arg) for arg in args)


def _ref(raw: Mapping[str, Any]) -> RefExpr:
    field_name = raw.get("field")
    if "field" in raw and not isinstance(field_name, str):
        raise RuleAstError("op 'ref': 'field' must be a string")
    return RefExpr(_str(raw, "name"), field_name)


def _members(raw: Mapping[str, Any]) -> tuple[RefExpr, ...]:
    members = raw.get("members")
    if not isinstance(members, list):
        raise RuleAstError("op 'conditional_dependency_set': 'members' must be a list")
    parsed = tuple(parse_expr(member) for member in members)
    if not all(isinstance(member, RefExpr) for member in parsed):
        raise RuleAstError("op 'conditional_dependency_set': every member must be a ref")
    return tuple(member for member in parsed if isinstance(member, RefExpr))


def _empty_parameter(raw: Mapping[str, Any]) -> ExactPin:
    empty = raw.get("empty")
    if not isinstance(empty, dict):
        raise RuleAstError("op 'link_coverage': 'empty' must be an object")
    return _pin(empty, "parameter")


# -- expressions -------------------------------------------------------------

_EXPR_PARSERS: Mapping[str, Callable[[Mapping[str, Any]], Expr]] = {
    "ref": _ref,
    "collect": lambda r: CollectExpr(_str(r, "name"), _optional_str(r, "source_set")),
    "count": lambda r: CountExpr(_str(r, "name"), _str(r, "source_set")),
    "collect_categorical_all_equal": lambda r: CollectCategoricalAllEqualExpr(
        _str(r, "name"), _child(r, "value")),
    "bound_sources": lambda r: BoundSourcesExpr(_str(r, "name")),
    "require_closed": lambda r: RequireClosedExpr(_str(r, "source_set")),
    "parameter": lambda r: ParameterExpr(
        _str(r, "parameter_id"), parse_expr(r.get("key")), "key" in r),
    "range_lookup": lambda r: RangeLookupExpr(
        _str(r, "table_id"), _child(r, "key"), _child(r, "value")),
    "bracket_fold": lambda r: BracketFoldExpr(
        _str(r, "table_id"), _child(r, "key"), _child(r, "value")),
    "link_coverage": lambda r: LinkCoverageExpr(
        _str(r, "links"), _str(r, "reductions"), _empty_parameter(r)),
    "link_count": lambda r: LinkCountExpr(_str(r, "links")),
    "shared_key_count": lambda r: SharedKeyCountExpr(_str(r, "fact_type"), _str(r, "key")),
    "require_paired": lambda r: RequirePairedExpr(
        _str(r, "key"), _str(r, "withholding"), _strs(r, "income"), r.get("income_required") is True),
    "category_literal": lambda r: CategoryLiteralExpr(_pin(r, "fact_type"), _str(r, "value")),
    "add": lambda r: AddExpr(_args(r)),
    "max": lambda r: MaxExpr(_args(r)),
    "all": lambda r: AllExpr(_args(r)),
    "any": lambda r: AnyExpr(_args(r)),
    "subtract": lambda r: SubtractExpr(_child(r, "left"), _child(r, "right")),
    "multiply": lambda r: MultiplyExpr(_child(r, "left"), _child(r, "right")),
    "divide": lambda r: DivideExpr(
        _child(r, "left"), _child(r, "right"), _int(r, "min_decimal_places"), _str(r, "rounding")),
    "round": lambda r: RoundExpr(_child(r, "value"), _child(r, "mode")),
    "compare": lambda r: CompareExpr(_child(r, "left"), _child(r, "right"), _str(r, "cmp")),
    "date_compare": lambda r: DateCompareExpr(_child(r, "left"), _str(r, "date"), _str(r, "cmp")),
    "categorical_compare": lambda r: CategoricalCompareExpr(
        _child(r, "left"), _child(r, "right"), _str(r, "cmp")),
    "not": lambda r: NotExpr(_child(r, "value")),
    "choose": lambda r: ChooseExpr(_child(r, "when"), _child(r, "then"), _child(r, "else")),
    "conditional_dependency_set": lambda r: ConditionalDependencySetExpr(
        _child(r, "condition"), _members(r)),
    "block": lambda r: BlockExpr(_str(r, "code"), _strs(r, "missing", required=False)),
}

def _omit_zero_rows(raw: Mapping[str, Any]) -> bool:
    if "omit_zero_rows" not in raw:
        return False
    if raw["omit_zero_rows"] is not True:
        raise RuleAstError("op 'collect_subject_results': 'omit_zero_rows' is true when declared")
    return True


_ROW_SOURCE_PARSERS: Mapping[str, Callable[[Mapping[str, Any]], RowSource]] = {
    "collect_members": lambda r: CollectMembersExpr(
        _pin(r, "member_fact_type"), _pin(r, "source_family")),
    "enumerate_published": lambda r: EnumeratePublishedExpr(_pin(r, "fact_type")),
    "collect_subject_results": lambda r: CollectSubjectResultsExpr(
        _pin(r, "source_family"), _pin(r, "subject"), _pin(r, "publisher"),
        _str(r, "symbol"), _omit_zero_rows(r)),
}


def parse_expr(raw: object) -> Expr:
    """A scalar literal, or the node an expression object declares."""
    if raw is None or isinstance(raw, str | int | float | bool):
        return raw
    if not isinstance(raw, dict):
        raise RuleAstError(f"an expression is a literal or an object, not {type(raw).__name__}")
    op = raw.get("op")
    parser = _EXPR_PARSERS.get(op) if isinstance(op, str) else None
    if parser is None:
        raise RuleAstError(f"unknown expression op {op!r}")
    return parser(raw)


def parse_row_source(raw: object) -> RowSource:
    """An attachment row source (``collect_members``, ``enumerate_published``,
    ``collect_subject_results``)."""
    op = raw.get("op") if isinstance(raw, dict) else None
    parser = _ROW_SOURCE_PARSERS.get(op) if isinstance(op, str) else None
    if parser is None or not isinstance(raw, dict):
        raise RuleAstError(f"unknown row-source op {op!r}")
    return parser(raw)


# -- declaration blocks (not expressions) -------------------------------------


def _declared_source_sets(raw: Any) -> frozenset[str]:
    """Source sets and families named anywhere in a declaration block.

    A rule's ``selection`` and an attachment's itemizations hold pins that are
    not expression nodes (an activity's ``source_family``, an authority's), so
    they cannot come from typed nodes. They are read once, here.
    """
    found: set[str] = set()

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            named = node.get("source_set")
            if isinstance(named, str):
                found.add(named)
            elif isinstance(named, dict) and isinstance(named.get("id"), str):
                found.add(named["id"])
            family = node.get("source_family")
            if isinstance(family, dict) and isinstance(family.get("id"), str):
                found.add(family["id"])
            for child in node.values():
                visit(child)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(raw)
    return frozenset(found)


def _find_row_sources(raw: Any) -> list[RowSource]:
    """Every row source in an itemization, wherever the schema puts it
    (``row_sets``, ``adjustment_rows``, an exclusive selection's paths)."""
    found: list[RowSource] = []
    if isinstance(raw, dict):
        if "op" in raw:
            found.append(parse_row_source(raw))
        else:
            for child in raw.values():
                found.extend(_find_row_sources(child))
    elif isinstance(raw, list):
        for item in raw:
            found.extend(_find_row_sources(item))
    return found


# -- citizens ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SelectionArm:
    """One path or the default of a rule's ``selection``."""

    raw: Mapping[str, Any] = field(repr=False, compare=False)
    requires: tuple[str, ...]
    when: Expr
    value: Expr
    when_facts: ExprFacts
    value_facts: ExprFacts
    facts: ExprFacts
    # Declarations authorization closure reads beside the expressions: the
    # subject-result symbols the arm reads, and the fact types and source
    # family its activity names.
    subject_result_symbols: tuple[str, ...]
    activity_fact_ids: tuple[str, ...]
    activity_source_family_id: str | None
    # Strings the arm's non-expression declarations carry (its expressions' are
    # in ``facts``).
    declared_strings: frozenset[str]


@dataclass(frozen=True, slots=True)
class ParsedSelection:
    raw: Mapping[str, Any] = field(repr=False, compare=False)
    paths: tuple[SelectionArm, ...]
    default: SelectionArm | None
    # Source sets and families the whole block names, activity pins included.
    source_sets: frozenset[str]
    # Strings the block's non-expression declarations carry.
    declared_strings: frozenset[str]


@dataclass(frozen=True, slots=True)
class ParsedRuleArtifact:
    """A parsed rule-artifact citizen.

    ``facts`` covers every expression root (``when``, ``value`` and each
    selection arm's). ``referenced_symbols``, ``source_sets`` and
    ``required_symbols`` are the three sets validation, authorization closure
    and marshalling each recomputed. A ``layered`` block adds its node,
    children and posture to ``referenced_symbols`` and ``required_symbols``.
    """

    raw: dict[str, Any] = field(repr=False, compare=False)
    requires: tuple[str, ...]
    when: Expr
    value: Expr
    selection: ParsedSelection | None
    layered: Layered | None
    when_facts: ExprFacts
    value_facts: ExprFacts
    facts: ExprFacts
    # Every ``ref`` name in any expression root, and the layered block's symbols.
    referenced_symbols: frozenset[str]
    # Every source set or family an expression root or the selection block names.
    source_sets: frozenset[str]
    # ``requires`` plus every ref outside it, selection arms included, with
    # repeats, in node-field order, then the layered block's symbols in demand
    # order (the marshalling fallback's surface).
    required_symbols: tuple[str, ...]
    # Every string the rule's expressions and selection declarations carry,
    # and every value its layered block can publish.
    string_literals: frozenset[str]


@dataclass(frozen=True, slots=True)
class ParsedItemization:
    raw: Mapping[str, Any] = field(repr=False, compare=False)
    row_sources: tuple[RowSource, ...]
    source_sets: frozenset[str]


@dataclass(frozen=True, slots=True)
class ParsedAttachmentRule:
    """A parsed attachment-rule citizen.

    An attachment reads no ``ref`` expressions, so ``referenced_symbols`` is
    empty; its symbol surface is ``required_symbols`` (the requirement's
    subtotals plus every completeness answer symbol).
    """

    raw: dict[str, Any] = field(repr=False, compare=False)
    itemizations: tuple[ParsedItemization, ...]
    referenced_symbols: frozenset[str]
    source_sets: frozenset[str]
    required_symbols: tuple[str, ...]


ParsedCitizen = ParsedRuleArtifact | ParsedAttachmentRule


def _symbol_list(raw: Mapping[str, Any], key: str) -> list[str]:
    value = raw.get(key, [])
    if not isinstance(value, list):
        raise RuleAstError(f"{key!r} must be a list")
    if not all(isinstance(item, str) for item in value):
        raise RuleAstError(f"{key!r} must hold strings")
    return list(value)


def _parse_arm(raw: Mapping[str, Any]) -> SelectionArm:
    when, value = parse_expr(raw.get("when")), parse_expr(raw.get("value"))
    return SelectionArm(
        raw=raw,
        requires=tuple(_symbol_list(raw, "requires")),
        when=when,
        value=value,
        when_facts=expr_facts([when]),
        value_facts=expr_facts([value]),
        facts=expr_facts([when, value]),
        subject_result_symbols=_subject_result_symbols(raw),
        activity_fact_ids=_activity_fact_ids(raw.get("activity")),
        activity_source_family_id=_activity_family_id(raw.get("activity")),
        declared_strings=_declared_strings({k: v for k, v in raw.items() if k not in ("when", "value")}),
    )


def _subject_result_symbols(raw: Mapping[str, Any]) -> tuple[str, ...]:
    reads = raw.get("reads_subject_results")
    if not isinstance(reads, list):
        return ()
    return tuple(
        read["symbol"] for read in reads
        if isinstance(read, dict) and isinstance(read.get("symbol"), str)
    )


def _activity_fact_ids(activity: Any) -> tuple[str, ...]:
    """Ids of the fact-type pins one activity names (ADR 0077 Part 4)."""
    if not isinstance(activity, dict):
        return ()
    kind = activity.get("kind")
    pins: list[Any] = []
    if kind == "source_nonempty":
        listed = activity.get("member_fact_types")
        pins = [p for p in listed if isinstance(p, dict)] if isinstance(listed, list) else [
            activity.get("member_fact_type")]
    elif kind == "derived_activity":
        pins = [activity.get("fact_type")]
    return tuple(p["id"] for p in pins if isinstance(p, dict) and isinstance(p.get("id"), str))


def _activity_family_id(activity: Any) -> str | None:
    family = activity.get("source_family") if isinstance(activity, dict) else None
    return family["id"] if isinstance(family, dict) and isinstance(family.get("id"), str) else None


def _declared_strings(raw: Any) -> frozenset[str]:
    """Every string value in a declaration block."""
    if isinstance(raw, str):
        return frozenset((raw,))
    if isinstance(raw, dict):
        return frozenset().union(*(_declared_strings(v) for v in raw.values()))
    if isinstance(raw, list):
        return frozenset().union(*(_declared_strings(v) for v in raw))
    return frozenset()


def _parse_selection(raw: Mapping[str, Any]) -> ParsedSelection:
    paths = raw.get("paths", [])
    if not isinstance(paths, list):
        raise RuleAstError("selection: 'paths' must be a list")
    default = raw.get("default")
    return ParsedSelection(
        raw=raw,
        paths=tuple(_parse_arm(path) for path in paths if isinstance(path, dict)),
        default=_parse_arm(default) if isinstance(default, dict) else None,
        source_sets=_declared_source_sets(raw),
        declared_strings=_declared_strings({k: v for k, v in raw.items() if k not in ("paths", "default")}),
    )


def _layered_values(raw: Mapping[str, Any], key: str, label: str) -> tuple[LayeredValue, ...]:
    values = raw.get(key)
    if not isinstance(values, list):
        raise RuleAstError(f"layered {label}: {key!r} must be a list")
    parsed: list[LayeredValue] = []
    for value in values:
        if isinstance(value, float) and value.is_integer():
            value = int(value)  # the schema's "integer" admits 2.0
        if not isinstance(value, str | int | bool):
            raise RuleAstError(f"layered {label}: {key!r} must hold strings, integers, or booleans")
        parsed.append(value)
    return tuple(parsed)


def _layered_node_values(raw: Mapping[str, Any], key: str, label: str) -> tuple[LayeredNodeValue, ...]:
    values = _layered_values(raw, key, label)
    if not all(isinstance(item, str | bool) for item in values):
        raise RuleAstError(f"layered {label}: {key!r} must be a list of strings or booleans")
    return tuple(item for item in values if isinstance(item, str | bool))


def _layered_node_value(raw: Mapping[str, Any], key: str, label: str) -> LayeredNodeValue:
    value = raw.get(key)
    if not isinstance(value, str | bool):
        raise RuleAstError(f"layered {label}: {key!r} must be a string or boolean")
    return value


def _layered_strings(raw: Mapping[str, Any], key: str, label: str) -> tuple[str, ...]:
    values = _layered_values(raw, key, label)
    if not all(isinstance(item, str) for item in values):
        raise RuleAstError(f"layered {label}: {key!r} must be a list of strings")
    return tuple(str(item) for item in values)


def _layered_text(raw: Mapping[str, Any], key: str, label: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str):
        raise RuleAstError(f"layered {label}: {key!r} must be a string")
    return value


def _parse_layered_child(raw: object, index: int) -> LayeredChild:
    label = f"child {index}"
    if not isinstance(raw, dict) or ("fact_type" in raw) == ("symbol" in raw):
        raise RuleAstError(f"layered {label}: declares exactly one of 'fact_type' or 'symbol'")
    fact_type = _pin_of(raw["fact_type"], f"layered {label}: 'fact_type'") if "fact_type" in raw else None
    symbol = _layered_text(raw, "symbol", label) if fact_type is None else None
    return LayeredChild(
        source=fact_type.id if fact_type is not None else str(symbol),
        fact_type=fact_type,
        symbol=symbol,
        qualifies=_layered_values(raw, "qualifies", label),
        fails=_layered_values(raw, "fails", label),
        description=_layered_text(raw, "description", label),
    )


def _parse_layered(raw: object) -> Layered:
    """A rule's ``layered`` block (Stage 2B decision 5)."""
    if not isinstance(raw, dict):
        raise RuleAstError("'layered' must be an object")
    node = raw.get("node")
    if not isinstance(node, dict):
        raise RuleAstError("layered: 'node' must be an object")
    children = raw.get("children")
    if not isinstance(children, list):
        raise RuleAstError("layered: 'children' must be a list")
    default_raw = raw.get("standing_default")
    standing_default = None
    if default_raw is not None:
        if not isinstance(default_raw, dict):
            raise RuleAstError("layered: 'standing_default' must be an object")
        standing_default = StandingDefault(
            posture=_pin_of(default_raw.get("posture"), "layered standing_default: 'posture'"),
            scope=_layered_text(default_raw, "scope", "standing_default"),
            value=_layered_node_value(default_raw, "value", "standing_default"),
        )
    return Layered(
        node=_pin_of(node.get("fact_type"), "layered node: 'fact_type'"),
        qualifies=_layered_node_values(node, "qualifies", "node"),
        fails=_layered_node_values(node, "fails", "node"),
        description=_layered_text(node, "description", "node"),
        children=tuple(_parse_layered_child(child, index) for index, child in enumerate(children)),
        combine=_layered_text(raw, "combine", "block"),
        standing_default=standing_default,
        left_with_person=_layered_strings(raw, "left_with_person", "block"),
    )


def parse_rule(raw: dict[str, Any]) -> ParsedRuleArtifact:
    """Parse a ``rule-artifact.v1`` citizen."""
    if raw.get("schema") != RULE_ARTIFACT_SCHEMA:
        raise RuleAstError(f"not a {RULE_ARTIFACT_SCHEMA} citizen: {raw.get('schema')!r}")
    when, value = parse_expr(raw.get("when")), parse_expr(raw.get("value"))
    selection_raw = raw.get("selection")
    selection = _parse_selection(selection_raw) if isinstance(selection_raw, dict) else None
    layered = _parse_layered(raw["layered"]) if "layered" in raw else None
    layered_names = layered_symbols(layered) if layered is not None else ()
    arms = [] if selection is None else [
        *selection.paths, *([selection.default] if selection.default is not None else []),
    ]
    roots = [when, value]
    for arm in arms:
        roots.extend((arm.when, arm.value))
    facts = expr_facts(roots)
    when_facts, value_facts = expr_facts([when]), expr_facts([value])

    requires = tuple(_symbol_list(raw, "requires"))
    required = [*requires, *(ref.name for ref in when_facts.refs),
                *(ref.name for ref in value_facts.refs)]
    for arm in arms:
        required.extend(arm.requires)
        required.extend(ref.name for ref in arm.when_facts.refs)
        required.extend(ref.name for ref in arm.value_facts.refs)
    required.extend(layered_names)
    return ParsedRuleArtifact(
        raw=raw,
        requires=requires,
        when=when,
        value=value,
        selection=selection,
        layered=layered,
        when_facts=when_facts,
        value_facts=value_facts,
        facts=facts,
        referenced_symbols=facts.ref_names.union(layered_names),
        source_sets=facts.source_sets | (selection.source_sets if selection else frozenset()),
        required_symbols=tuple(required),
        string_literals=facts.string_literals.union(
            *(arm.declared_strings | arm.facts.string_literals for arm in arms),
            *([selection.declared_strings] if selection else []),
            *([layered_values(layered)] if layered else []),
        ),
    )


def _attachment_required_symbols(raw: Mapping[str, Any]) -> tuple[str, ...]:
    requirement = raw["requirement"]
    symbols = list(requirement.get("subtotals", []))
    for trigger in requirement.get("triggers", []):
        if isinstance(trigger, dict):
            symbols.extend(trigger.get("subtotals", []))
    completeness = raw.get("completeness", {})
    symbols.extend(answer["symbol"] for answer in completeness.get("required_answers", []))
    for branch in completeness.get("branch_requirements", []):
        symbols.append(branch["when_answer"]["symbol"])
        symbols.extend(answer["symbol"] for answer in branch.get("adds_required", []))
    return tuple(symbols)


def parse_attachment(raw: dict[str, Any]) -> ParsedAttachmentRule:
    """Parse an ``attachment-rule.v1`` citizen."""
    if raw.get("schema") != ATTACHMENT_RULE_SCHEMA:
        raise RuleAstError(f"not a {ATTACHMENT_RULE_SCHEMA} citizen: {raw.get('schema')!r}")
    items = raw.get("itemizations", [])
    if not isinstance(items, list):
        raise RuleAstError("attachment: 'itemizations' must be a list")
    itemizations = tuple(
        ParsedItemization(
            raw=item,
            row_sources=tuple(_find_row_sources(item)),
            source_sets=_declared_source_sets(item),
        )
        for item in items
        if isinstance(item, dict)
    )
    try:
        required = _attachment_required_symbols(raw)
    except (KeyError, TypeError, AttributeError) as error:
        raise RuleAstError(f"attachment: requirement or completeness is malformed ({error!r})") from error
    return ParsedAttachmentRule(
        raw=raw,
        itemizations=itemizations,
        referenced_symbols=frozenset(),
        source_sets=frozenset().union(*(item.source_sets for item in itemizations)),
        required_symbols=required,
    )


def parse_citizen(raw: dict[str, Any]) -> ParsedCitizen:
    """Parse a rule or attachment citizen by the schema it declares."""
    schema = raw.get("schema")
    if schema == RULE_ARTIFACT_SCHEMA:
        return parse_rule(raw)
    if schema == ATTACHMENT_RULE_SCHEMA:
        return parse_attachment(raw)
    raise RuleAstError(f"not a rule or attachment citizen: {schema!r}")
