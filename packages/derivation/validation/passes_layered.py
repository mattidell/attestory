"""Pass 10d of package validation: layered rules and the tier guard (Stage 2B decisions 5 and 6).

The schema fixes a ``layered`` block's shape. This pass checks what the shape
cannot: that the node, the children and the posture name members of the
package, that every declared value is in its domain, the combiner's arity and
value rules, the posture's scope, one producer per node, and the tier guard
that refuses a standing default on a fact the person must always answer,
directly or through a helper that republishes it.

A posture is a fact type whose value is ``{"default": "on"|"off", "overrides":
[{"scope", "value"}]}`` (decision 4). It declares its scopes as the enum of an
override's ``scope``; ``posture_scopes`` reads them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Iterator, Mapping, TypeAlias

from packages.derivation.rule_ast import ExactPin, Expr, Layered, LayeredChild, ParsedRuleArtifact, layered_symbols
from packages.derivation.rule_ast.nodes import BlockExpr, CategoryLiteralExpr, ChooseExpr, RefExpr
from packages.derivation.shapes import is_rule
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.walkers import _corpus_key
from packages.kernel import json_schema

# Decision 6. Filing status, and the identity attributes (age, blindness, SSN
# or TIN validity): the question rationale says these may default only from
# the same attribute recorded elsewhere, never from a standing default.
FILING_STATUS_FACT_TYPE = "tax.us.2025.filing-status"
IDENTITY_ATTRIBUTE_FACT_TYPES = frozenset({
    "tax.us.2025.ctc.child.under-17",
    "tax.us.2025.ctc.spouse-ssn-or-itin",
    "tax.us.2025.eic.age-25-under-65",
    "tax.us.2025.eic.child.age",
    "tax.us.2025.eic.child.ssn",
    "tax.us.2025.eic.spouse-valid-ssn",
    "tax.us.2025.eic.taxpayer-valid-ssn",
    "tax.us.2025.odc.child.tin",
    "tax.us.2025.odc.dependent.tin",
    "tax.us.2025.odc.spouse-tin",
    "tax.us.2025.odc.taxpayer-tin",
    "tax.us.2025.senior-deduction.spouse-valid-ssn",
    "tax.us.2025.senior-deduction.taxpayer-valid-ssn",
    "tax.us.2025.spouse-blind",
    "tax.us.2025.spouse-over-65",
    "tax.us.2025.taxpayer-blind",
    "tax.us.2025.taxpayer-over-65",
})
# The entity kinds the four roster families (ctc.child-roster, eic.child-roster,
# odc.child-roster, odc.relative-roster) key their members on. A fact keyed on
# one is about a dependent and never takes a standing default.
ROSTER_ENTITY_KINDS = frozenset({"tax.us.eic-child", "tax.us.odc-dependent"})

FactType: TypeAlias = Mapping[str, Any]
FactKey: TypeAlias = tuple[str, str]
ValueTest: TypeAlias = Callable[[object], bool]


# -- what a fact type's value schema admits -------------------------------------


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _admits_number(schema: object) -> bool:
    """Whether some number may satisfy ``schema``. Every keyword read here can
    rule numbers out; one that is not read is taken to admit them."""
    if not isinstance(schema, Mapping):
        return schema is not False
    if "type" in schema:
        kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if "number" not in kinds and "integer" not in kinds:
            return False
    if "enum" in schema and not any(_is_number(value) for value in schema["enum"]):
        return False
    if "const" in schema and not _is_number(schema["const"]):
        return False
    if not all(any(_admits_number(branch) for branch in schema[key]) for key in ("oneOf", "anyOf") if key in schema):
        return False
    return all(_admits_number(branch) for branch in schema.get("allOf", ()))


def _named_categories(schema: object) -> set[str]:
    """The strings ``schema`` names in ``enum`` or ``const``, in any branch."""
    if not isinstance(schema, Mapping):
        return set()
    named = {value for value in (*schema.get("enum", ()), schema.get("const")) if isinstance(value, str)}
    for key in ("oneOf", "anyOf", "allOf"):
        for branch in schema.get(key, ()):
            named |= _named_categories(branch)
    return named


def _schema_fault(fact_type: FactType) -> str | None:
    try:
        json_schema.check_schema(fact_type.get("value_schema"))
    except json_schema.SchemaDocumentError as exc:
        return exc.message
    return None


def _categories(fact_type: FactType) -> set[str]:
    """The string categories a fact type with a valid schema admits."""
    schema = fact_type["value_schema"]
    validator = json_schema.Validator(schema)
    return {value for value in _named_categories(schema) if validator.is_valid(value)}


def _is_boolean_fact(fact_type: FactType) -> bool:
    """Whether a fact type with a valid schema is a plain boolean."""
    schema = fact_type.get("value_schema")
    return isinstance(schema, Mapping) and schema.get("type") == "boolean" and set(schema) - _ANNOTATIONS == {"type"}


def _value_test(fact_type: FactType) -> ValueTest:
    """Whether a value is in the fact type's domain: a string must be a named
    category, and every value must satisfy the whole schema."""
    categories = _categories(fact_type)
    validator = json_schema.Validator(fact_type["value_schema"])
    return lambda value: value in categories if isinstance(value, str) else validator.is_valid(value)


def is_numeric_fact(fact_type: FactType) -> bool:
    """A fact whose value can be a number: an amount, a count, a quantity."""
    return (
        fact_type.get("source_amount") is True
        or "quantity" in fact_type
        or _admits_number(fact_type.get("value_schema", True))
    )


_ANNOTATIONS = frozenset({"title", "description"})


def _closed_object(schema: object, names: tuple[str, ...]) -> Mapping[str, Any] | None:
    """The properties of an object schema that requires exactly ``names`` and admits no other."""
    if not isinstance(schema, Mapping) or set(schema) - _ANNOTATIONS != {
            "type", "properties", "required", "additionalProperties"}:
        return None
    properties, required = schema["properties"], schema["required"]
    if schema["type"] != "object" or schema["additionalProperties"] is not False:
        return None
    if not isinstance(properties, Mapping) or set(properties) != set(names):
        return None
    if not isinstance(required, list) or len(required) != len(names) or any(name not in required for name in names):
        return None
    return properties


def _closed_strings(schema: object) -> tuple[str, ...] | None:
    """The values of a schema that is a plain enum of distinct strings."""
    if not isinstance(schema, Mapping) or not {"enum"} <= set(schema) <= {"enum", "type"} | _ANNOTATIONS:
        return None
    values = schema["enum"]
    if schema.get("type", "string") != "string" or not isinstance(values, list) or not values:
        return None
    if not all(isinstance(value, str) for value in values) or len(set(values)) != len(values):
        return None
    return tuple(values)


def posture_scopes(fact_type: FactType) -> tuple[str, ...] | None:
    """The scope enum of a posture fact type, or ``None`` when it is not one.

    The value schema must be the posture shape and nothing else, so no other
    keyword can admit a further value or refuse a legitimate one.
    """
    posture = _closed_object(fact_type.get("value_schema"), ("default", "overrides"))
    if posture is None or _schema_fault(fact_type) is not None:
        return None
    overrides = posture["overrides"]
    if not isinstance(overrides, Mapping) or overrides.get("type") != "array":
        return None
    if set(overrides) - _ANNOTATIONS - {"uniqueItems"} != {"type", "items"}:
        return None
    override = _closed_object(overrides["items"], ("scope", "value"))
    if override is None:
        return None
    if any(set(_closed_strings(setting) or ()) != {"on", "off"} for setting in (posture["default"], override["value"])):
        return None
    return _closed_strings(override["scope"])


def _is_roster_fact(fact_type: FactType) -> bool:
    return any(
        isinstance(key, Mapping) and key.get("entity_kind") in ROSTER_ENTITY_KINDS
        for key in fact_type.get("identity_keys", ())
    )


def standing_default_refusal(fact_type: FactType, *, allow_numeric: bool = False) -> str | None:
    """Why decision 6 refuses a standing default on ``fact_type``, or ``None``."""
    if _schema_fault(fact_type) is not None:
        return "a fact whose value_schema is not valid"
    if not allow_numeric and is_numeric_fact(fact_type):
        return "a numeric fact"
    if fact_type.get("id") == FILING_STATUS_FACT_TYPE:
        return "filing status"
    if _is_roster_fact(fact_type):
        return "a fact keyed on a child or relative roster entity"
    if fact_type.get("id") in IDENTITY_ATTRIBUTE_FACT_TYPES:
        return "an identity attribute"
    if fact_type.get("nature") == "elective":
        return "an elective fact"
    return None


# -- the package as a layered rule reads it ---------------------------------------


@dataclass(frozen=True, slots=True)
class _Surface:
    """The package's fact types and rule producers, by exact pin and by symbol."""

    fact_types: Mapping[FactKey, FactType]
    versions: Mapping[str, tuple[FactKey, ...]]
    bindings: Mapping[str, FactKey]
    producers: Mapping[str, list[ParsedRuleArtifact]]

    def facts_named(self, symbol: str) -> tuple[FactKey, ...]:
        """The fact types a symbol can read: its binding's exact pin, else every
        admitted version of the id it spells."""
        bound = self.bindings.get(symbol)
        return (bound,) if bound is not None else self.versions.get(symbol, ())


def _surface(ctx: ValidationContext) -> _Surface:
    versions: dict[str, tuple[FactKey, ...]] = {}
    for key in sorted(ctx.fact_types_by_key):
        versions[key[0]] = (*versions.get(key[0], ()), key)
    producers: dict[str, list[ParsedRuleArtifact]] = {}
    for pin, citizen in ctx.resolved:
        if is_rule(citizen):
            producers.setdefault(citizen["publishes"], []).append(
                ctx.parsed_rules[_corpus_key(pin["id"], pin["version"])])
    bindings = {
        symbol: (fact_id, ctx.binding_versions[symbol])
        for symbol, fact_id in ctx.binding_fact_types.items() if symbol in ctx.binding_versions
    }
    return _Surface(ctx.fact_types_by_key, versions, bindings, producers)


def _key(pin: ExactPin) -> FactKey:
    return pin.id, pin.version


def _equals(literal: object) -> ValueTest:
    return lambda value: type(value) is type(literal) and value == literal


def _value_roots(parsed: ParsedRuleArtifact) -> list[Expr] | None:
    """The expressions whose value the rule publishes, ``choose`` branches
    opened, or ``None`` for an aggregation, which has none."""
    pending: list[Expr]
    if parsed.selection is not None:
        default = parsed.selection.default
        pending = [arm.value for arm in (*parsed.selection.paths, *((default,) if default is not None else ()))]
    elif "value" in parsed.raw:
        pending = [parsed.value]
    else:
        return None
    roots: list[Expr] = []
    while pending:
        root = pending.pop()
        if isinstance(root, ChooseExpr):
            pending += [root.then, root.otherwise]
        else:
            roots.append(root)
    return roots


def _output_tests(surface: _Surface, symbol: str, seen: frozenset[str] = frozenset()) -> list[ValueTest] | None:
    """Tests that together admit every value ``symbol``'s producers can publish,
    or ``None`` when an output is computed and its values are not declared."""
    if symbol in seen:
        return []
    seen |= {symbol}
    tests: list[ValueTest] = []

    def add_facts(keys: Iterable[FactKey]) -> bool:
        for key in keys:
            fact_type = surface.fact_types.get(key)
            if fact_type is None or _schema_fault(fact_type) is not None:
                return False
            tests.append(_value_test(fact_type))
        return True

    for parsed in surface.producers.get(symbol, ()):
        if parsed.layered is not None:
            if not add_facts((_key(parsed.layered.node),)):
                return None
            continue
        roots = _value_roots(parsed)
        if roots is None:
            return None
        for root in roots:
            if isinstance(root, BlockExpr):
                continue
            if isinstance(root, CategoryLiteralExpr):
                root = root.value
            if isinstance(root, RefExpr) and root.field is None:
                if not add_facts(surface.facts_named(root.name)):
                    return None
                read = _output_tests(surface, root.name, seen) if root.name in surface.producers else []
                if read is None or not (surface.facts_named(root.name) or root.name in surface.producers):
                    return None
                tests += read
            elif isinstance(root, str | bool) or _is_number(root):
                tests.append(_equals(root))
            else:
                return None
    return tests


def _answered_facts(surface: _Surface, child: LayeredChild) -> Iterator[FactType]:
    """The fact types that answering ``child`` answers: the fact itself, a
    fact its producer republishes, or a layered producer's node and the children
    that node would assume with it."""
    pending: list[FactKey | str] = [_key(child.fact_type) if child.fact_type is not None else child.source]
    seen: set[FactKey | str] = set()
    while pending:
        item = pending.pop()
        if item in seen:
            continue
        seen.add(item)
        if isinstance(item, tuple):
            if item in surface.fact_types:
                yield surface.fact_types[item]
            continue
        pending += surface.facts_named(item)
        for parsed in surface.producers.get(item, ()):
            layered = parsed.layered
            if layered is None:
                pending += [root.name for root in _value_roots(parsed) or () if isinstance(root, RefExpr)]
                continue
            pending.append(_key(layered.node))
            if layered.combine != "any_proves":
                pending += [_key(inner.fact_type) if inner.fact_type is not None else inner.source
                            for inner in layered.children]


# -- one layered rule --------------------------------------------------------------


def _side_issues(label: str, qualifies: tuple[object, ...], fails: tuple[object, ...],
                 tests: list[ValueTest] | None) -> Iterator[tuple[str, str]]:
    both = sorted(
        str(value)
        for _, value in {(type(v), v) for v in qualifies} & {(type(v), v) for v in fails}
    )
    if both:
        yield "LAYERED_VALUE_BOTH_SIDES", f"{label} lists {both} as both qualifying and failing"
    if tests is not None:
        outside = sorted(str(value) for value in (*qualifies, *fails) if not any(test(value) for test in tests))
        if outside:
            yield "LAYERED_VALUE_OUTSIDE_DOMAIN", f"{label} values {outside} are not in its domain"


def _layered_issues(
    surface: _Surface, requires: tuple[str, ...], layered: Layered,
) -> Iterator[tuple[str, str]]:
    fact_types = surface.fact_types
    node = layered.node
    node_type = fact_types.get(_key(node))
    if node_type is None:
        yield "LAYERED_FACT_TYPE_NOT_ADMITTED", f"node {node.id!r} {node.version!r} is not in the package fact surface"
    elif (fault := _schema_fault(node_type)) is not None:
        yield "LAYERED_VALUE_SCHEMA_INVALID", f"node {node.id!r} value_schema is not valid JSON Schema: {fault}"
    elif (not _categories(node_type) and not _is_boolean_fact(node_type)) or is_numeric_fact(node_type):
        yield "LAYERED_NODE_NOT_CATEGORICAL", f"node {node.id!r} must be a categorical fact type"
    else:
        yield from _side_issues(f"node {node.id!r}", layered.qualifies, layered.fails, [_value_test(node_type)])

    seen = {node.id}
    for child in layered.children:
        if child.source in seen:
            yield "LAYERED_CHILD_DUPLICATE", f"child {child.source!r} is the node or another child"
        seen.add(child.source)
        label = f"child {child.source!r}"
        tests: list[ValueTest] | None = None
        if child.fact_type is not None:
            child_type = fact_types.get(_key(child.fact_type))
            if child_type is None:
                yield ("LAYERED_FACT_TYPE_NOT_ADMITTED",
                       f"{label} {child.fact_type.version!r} is not in the package fact surface")
            elif (fault := _schema_fault(child_type)) is not None:
                yield "LAYERED_VALUE_SCHEMA_INVALID", f"{label} value_schema is not valid JSON Schema: {fault}"
            else:
                tests = [_value_test(child_type)]
        elif child.source not in surface.producers:
            yield "LAYERED_CHILD_SYMBOL_UNPRODUCED", f"{label} is published by no member rule"
        else:
            for answered in _answered_facts(surface, child):
                if (fault := _schema_fault(answered)) is not None:
                    yield ("LAYERED_VALUE_SCHEMA_INVALID",
                           f"{label} answers {answered.get('id')!r}, whose value_schema is not valid: {fault}")
            tests = _output_tests(surface, child.source)
        yield from _side_issues(label, child.qualifies, child.fails, tests)

    if layered.combine == "same":
        if len(layered.children) != 1:
            yield "LAYERED_SAME_ARITY", f"combine 'same' has {len(layered.children)} children, not exactly one"
        else:
            child = layered.children[0]
            if (
                not {(type(v), v) for v in child.qualifies} <= {(type(v), v) for v in layered.qualifies}
                or not {(type(v), v) for v in child.fails} <= {(type(v), v) for v in layered.fails}
            ):
                yield ("LAYERED_SAME_VALUE_SIDE",
                       f"child {child.source!r} values must qualify and fail as the node's do")
    elif len(layered.qualifies) != 1 or (layered.combine == "all" and len(layered.fails) != 1):
        wanted = "one qualifying and one failing value" if layered.combine == "all" else "one qualifying value"
        yield "LAYERED_NODE_VALUE_ARITY", f"combine {layered.combine!r} needs the node to declare {wanted}"

    named = sorted(set(requires) & set(layered_symbols(layered)))
    if named:
        yield "LAYERED_REQUIRES_LAYER", f"requires names {named}, which the layered block reads as optional"

    standing = layered.standing_default
    if standing is None:
        return
    posture = standing.posture
    posture_type = fact_types.get(_key(posture))
    if posture_type is None:
        yield ("LAYERED_FACT_TYPE_NOT_ADMITTED",
               f"posture {posture.id!r} {posture.version!r} is not in the package fact surface")
    else:
        scopes = posture_scopes(posture_type)
        if scopes is None:
            yield "LAYERED_POSTURE_NOT_POSTURE", f"{posture.id!r} does not declare the posture value shape"
        elif standing.scope not in scopes:
            yield "LAYERED_POSTURE_SCOPE_UNKNOWN", f"scope {standing.scope!r} is not a scope of {posture.id!r}"

    if layered.combine == "same":
        allowed: tuple[object, ...] = (
            (*layered.children[0].qualifies, *layered.children[0].fails) if len(layered.children) == 1 else ()
        )
        if (type(standing.value), standing.value) not in {(type(v), v) for v in allowed}:
            yield ("LAYERED_STANDING_DEFAULT_VALUE",
                   f"standing default {standing.value!r} is not a resolved value of the child")
    elif (type(standing.value), standing.value) not in {(type(v), v) for v in layered.qualifies[:1]}:
        yield ("LAYERED_STANDING_DEFAULT_VALUE",
               f"standing default {standing.value!r} is not the node's qualifying value")

    if node_type is not None and (reason := standing_default_refusal(node_type)) is not None:
        yield "LAYERED_STANDING_DEFAULT_REFUSED", f"node {node.id!r} is {reason}"
    assumed: tuple[LayeredChild, ...] = ()
    if layered.combine == "all":
        assumed = layered.children
    elif layered.combine == "same":
        assumed = layered.children[:1]
    for child in assumed:
        refusals = sorted({
            f"{fact_type['id']!r}, {reason}"
            for fact_type in _answered_facts(surface, child)
            if (reason := standing_default_refusal(fact_type)) is not None
        })
        if refusals:
            yield ("LAYERED_STANDING_DEFAULT_REFUSED",
                   f"child {child.source!r} would be assumed and answers {'; '.join(refusals)}")
        elif layered.combine == "all" and not isinstance(child.qualifies[0], str | bool):
            yield ("LAYERED_STANDING_DEFAULT_REFUSED",
                   f"child {child.source!r} would be assumed at the number {child.qualifies[0]!r}")


# -- the pass ----------------------------------------------------------------------


def _roster_families(ctx: ValidationContext, surface: _Surface) -> set[str]:
    """Families whose member predicate is keyed on a roster entity. The predicate
    names its fact type by id, so any admitted version counts."""
    found = set()
    for _pin, citizen in ctx.resolved:
        if citizen["schema"] != "source-family.v1":
            continue
        predicate = citizen.get("member_predicate")
        member = predicate.get("fact_type") if isinstance(predicate, Mapping) else None
        if any(_is_roster_fact(surface.fact_types[key]) for key in surface.versions.get(str(member), ())):
            found.add(citizen["id"])
    return found


def check_layered_rules(ctx: ValidationContext) -> None:
    """Pass 10d: every layered rule against the package, then one producer per node."""
    from packages.derivation.package_validation import MemberIssue

    issues = ctx.issues
    surface = _surface(ctx)
    owners: dict[str, FactKey] = {}
    for pin, citizen in ctx.resolved:
        if not is_rule(citizen):
            continue
        key = _corpus_key(pin["id"], pin["version"])
        parsed = ctx.parsed_rules[key]
        if parsed.layered is None:
            continue
        for code, detail in _layered_issues(surface, parsed.requires, parsed.layered):
            issues.append(MemberIssue(pin["id"], pin["version"], code, detail))
        node_id = parsed.layered.node.id
        owner = owners.setdefault(node_id, key)
        if owner != key:
            issues.append(MemberIssue(pin["id"], pin["version"], "LAYERED_NODE_PRODUCER_DUPLICATE",
                                      f"node {node_id!r} already has the layered producer {owner!r}"))

    # Decision 6: source completeness never closes a roster family.
    rosters = _roster_families(ctx, surface)
    for (fact_id, version), fact_type in sorted(ctx.fact_types_by_key.items()):
        named = sorted(rosters.intersection(posture_scopes(fact_type) or ()))
        if named:
            issues.append(MemberIssue(fact_id, version, "POSTURE_SCOPE_ROSTER_FAMILY",
                                      f"posture scopes {named} are roster families"))
