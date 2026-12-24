"""What an expression tree names, computed once from its typed nodes.

``ExprFacts`` is the product of one traversal over one or more expression
roots. Each field replaces a recursive dict walk that validation, authorization
closure and marshalling repeated per call. The sets are the same ones those
walkers computed; ``tests/derivation/test_rule_ast.py`` holds the parity.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Final, Iterable, Iterator, Mapping, final

from packages.derivation.rule_ast.nodes import (
    BoundSourcesExpr,
    BracketFoldExpr,
    CategoricalCompareExpr,
    CategoryLiteralExpr,
    CollectCategoricalAllEqualExpr,
    CollectExpr,
    CollectMembersExpr,
    CollectSubjectResultsExpr,
    CompareExpr,
    ConditionalDependencySetExpr,
    CountExpr,
    ExactPin,
    Expr,
    Layered,
    LinkCountExpr,
    LinkCoverageExpr,
    Node,
    ParameterExpr,
    RangeLookupExpr,
    RefExpr,
    RequireClosedExpr,
    RequirePairedExpr,
    Scalar,
    SharedKeyCountExpr,
)

# Operands a comparison only tests: a literal there is compared against,
# never published.
_COMPARED_OPERANDS: Final[Mapping[str, tuple[str, ...]]] = {
    "compare": ("left", "right"),
    "categorical_compare": ("left", "right"),
    "collect_categorical_all_equal": ("value",),
}

# Field names per node class, in declaration order. A node class's fields are
# fixed when the class is defined, so this is a pure function of the class;
# ``dataclasses.fields`` rebuilt the same tuple on every visit.
_FIELD_NAMES: Final[dict[type, tuple[str, ...]]] = {}


def _field_names(node: object) -> tuple[str, ...]:
    kind = type(node)
    names = _FIELD_NAMES.get(kind)
    if names is None:
        names = tuple(field.name for field in fields(node))  # type: ignore[arg-type]
        _FIELD_NAMES[kind] = names
    return names


def _child_nodes(node: Node) -> list[Node]:
    found: list[Node] = []
    for name in _field_names(node):
        value = getattr(node, name)
        if isinstance(value, Node):
            found.append(value)
        elif isinstance(value, tuple):
            for item in value:
                if isinstance(item, Node):
                    found.append(item)
    return found


def children(node: Node) -> Iterator[Node]:
    """Direct child nodes of ``node``, in declaration order (scalars are not nodes)."""
    return iter(_child_nodes(node))


def walk(root: Node | Scalar) -> Iterator[Node]:
    """Every node in the tree rooted at ``root``, parents before children."""
    if not isinstance(root, Node):
        return
    stack: list[Node] = [root]
    while stack:
        node = stack.pop()
        yield node
        found = _child_nodes(node)
        found.reverse()
        stack.extend(found)


@final
@dataclass(frozen=True, slots=True)
class ExprFacts:
    """Everything one or more expression roots name.

    Node tuples keep repeats, in node-field order (not the citizen's JSON key
    order); the rest are sets.
    """

    refs: tuple[RefExpr, ...] = ()
    ref_names: frozenset[str] = frozenset()
    ref_field_bindings: frozenset[tuple[str, str]] = frozenset()
    cds_member_names: frozenset[str] = frozenset()
    # Every family or source set an expression or row source names.
    source_sets: frozenset[str] = frozenset()
    collect_source_sets: frozenset[str] = frozenset()
    require_closed_source_sets: frozenset[str] = frozenset()
    bound_source_names: frozenset[str] = frozenset()
    categorical_collect_names: frozenset[str] = frozenset()
    parameter_and_table_ids: frozenset[str] = frozenset()
    category_literal_fact_types: frozenset[str] = frozenset()
    category_literal_pins: frozenset[tuple[str, str]] = frozenset()
    ops: frozenset[str] = frozenset()
    string_literals: frozenset[str] = frozenset()
    collect_exprs: tuple[CollectExpr, ...] = ()
    require_closed_exprs: tuple[RequireClosedExpr, ...] = ()
    link_coverage_nodes: tuple[LinkCoverageExpr, ...] = ()
    link_count_nodes: tuple[LinkCountExpr, ...] = ()
    shared_key_count_nodes: tuple[SharedKeyCountExpr, ...] = ()
    require_paired_nodes: tuple[RequirePairedExpr, ...] = ()


def expr_facts(roots: Iterable[Expr]) -> ExprFacts:
    """One traversal over ``roots`` (each a node or scalar literal)."""
    refs: list[RefExpr] = []
    cds: set[str] = set()
    source_sets: set[str] = set()
    collect_sets: set[str] = set()
    required_closed: set[str] = set()
    bound: set[str] = set()
    categorical: set[str] = set()
    params: set[str] = set()
    literal_types: set[str] = set()
    literal_pins: set[tuple[str, str]] = set()
    ops: set[str] = set()
    literals: set[str] = set()
    collects: list[CollectExpr] = []
    closed_exprs: list[RequireClosedExpr] = []
    coverage: list[LinkCoverageExpr] = []
    link_counts: list[LinkCountExpr] = []
    shared: list[SharedKeyCountExpr] = []
    paired: list[RequirePairedExpr] = []

    for root in roots:
        literals.update(string_literals(root))
        for node in walk(root):
            ops.add(node.op)
            if isinstance(node, RefExpr):
                refs.append(node)
            elif isinstance(node, ConditionalDependencySetExpr):
                cds.update(member.name for member in node.members)
            elif isinstance(node, CollectExpr):
                collects.append(node)
                if node.source_set is not None:
                    collect_sets.add(node.source_set)
                    source_sets.add(node.source_set)
            elif isinstance(node, CountExpr):
                source_sets.add(node.source_set)
            elif isinstance(node, RequireClosedExpr):
                closed_exprs.append(node)
                required_closed.add(node.source_set)
                source_sets.add(node.source_set)
            elif isinstance(node, BoundSourcesExpr):
                bound.add(node.name)
            elif isinstance(node, CollectCategoricalAllEqualExpr):
                categorical.add(node.name)
            elif isinstance(node, ParameterExpr):
                params.add(node.parameter_id)
            elif isinstance(node, RangeLookupExpr | BracketFoldExpr):
                params.add(node.table_id)
            elif isinstance(node, CategoryLiteralExpr):
                literal_types.add(node.fact_type.id)
                literal_pins.add((node.fact_type.id, node.fact_type.version))
            elif isinstance(node, LinkCoverageExpr):
                coverage.append(node)
            elif isinstance(node, LinkCountExpr):
                link_counts.append(node)
            elif isinstance(node, SharedKeyCountExpr):
                shared.append(node)
            elif isinstance(node, RequirePairedExpr):
                paired.append(node)
            elif isinstance(node, CollectMembersExpr | CollectSubjectResultsExpr):
                source_sets.add(node.source_family.id)

    return ExprFacts(
        refs=tuple(refs),
        ref_names=frozenset(ref.name for ref in refs),
        ref_field_bindings=frozenset(
            (ref.name, ref.field) for ref in refs if ref.field is not None
        ),
        cds_member_names=frozenset(cds),
        source_sets=frozenset(source_sets),
        collect_source_sets=frozenset(collect_sets),
        require_closed_source_sets=frozenset(required_closed),
        bound_source_names=frozenset(bound),
        categorical_collect_names=frozenset(categorical),
        parameter_and_table_ids=frozenset(params),
        category_literal_fact_types=frozenset(literal_types),
        category_literal_pins=frozenset(literal_pins),
        ops=frozenset(ops),
        string_literals=frozenset(literals),
        collect_exprs=tuple(collects),
        require_closed_exprs=tuple(closed_exprs),
        link_coverage_nodes=tuple(coverage),
        link_count_nodes=tuple(link_counts),
        shared_key_count_nodes=tuple(shared),
        require_paired_nodes=tuple(paired),
    )


def layered_symbols(layered: Layered) -> tuple[str, ...]:
    """The symbols a layered block reads: the node, then each child in declared
    order, then the posture. This is the order the runners demand them in."""
    names = [layered.node.id, *(child.source for child in layered.children)]
    if layered.standing_default is not None:
        names.append(layered.standing_default.posture.id)
    return tuple(names)


def layered_fact_pins(layered: Layered) -> frozenset[ExactPin]:
    """The fact types a layered block pins: node, fact-type children, posture."""
    pins = {layered.node, *(child.fact_type for child in layered.children if child.fact_type is not None)}
    if layered.standing_default is not None:
        pins.add(layered.standing_default.posture)
    return frozenset(pins)


def layered_values(layered: Layered) -> frozenset[str]:
    """Every string a layered block can publish: the node's values, the
    default's and, for ``same``, the child's. The other combiners only test
    a child's values."""
    found: set[str] = {value for value in (*layered.qualifies, *layered.fails) if isinstance(value, str)}
    if layered.combine == "same":
        for child in layered.children:
            found.update(value for value in (*child.qualifies, *child.fails) if isinstance(value, str))
    if layered.standing_default is not None and isinstance(layered.standing_default.value, str):
        found.add(layered.standing_default.value)
    return frozenset(found)


def string_literals(root: Expr | ExactPin) -> Iterator[str]:
    """Every string an expression carries as a value: the literal strings it
    can yield, and also each node's op, names and pins.

    This is the set the dict walker it replaces produced, so a rule that names
    ``plain-case-supported`` anywhere in a publishable position is still
    found. An operand a comparison only tests is skipped: it is compared
    against, never published.
    """
    found: list[str] = []
    _string_literals_into(root, found)
    yield from found


def _string_literals_into(root: object, found: list[str]) -> None:
    if isinstance(root, str):
        found.append(root)
    elif isinstance(root, ExactPin):
        found.append(root.id)
        found.append(root.version)
    elif isinstance(root, Node):
        found.append(root.op)
        compared = _COMPARED_OPERANDS.get(root.op, ())
        for name in _field_names(root):
            if name in compared:
                continue
            value = getattr(root, name)
            if isinstance(value, tuple):
                for item in value:
                    _string_literals_into(item, found)
            else:
                _string_literals_into(value, found)


def selection_dependency_names(
    root: Expr,
    family_members: Mapping[str, str],
    satisfied_collects: frozenset[tuple[str, str]] = frozenset(),
) -> Iterator[str]:
    """``ref`` names and collect-family names, as ADR 0077 Part 4 counts them.

    A name that is only a ``conditional_dependency_set`` member is not
    yielded (its condition is). A ``count`` whose ``source_set`` is an adopted
    family and whose ``name`` is that family's member is a closed-family count,
    not a dependency. A ``collect`` of a (name, family) the path's activity
    already names is also not a dependency (ADR 0085).
    """
    found: list[str] = []
    _selection_dependency_names_into(root, family_members, satisfied_collects, found)
    yield from found


def _selection_dependency_names_into(
    root: object,
    family_members: Mapping[str, str],
    satisfied_collects: frozenset[tuple[str, str]],
    found: list[str],
) -> None:
    if not isinstance(root, Node):
        return
    if isinstance(root, RefExpr):
        found.append(root.name)
    elif isinstance(root, CollectExpr | CountExpr | CollectCategoricalAllEqualExpr):
        source_set = None if isinstance(root, CollectCategoricalAllEqualExpr) else root.source_set
        closed_family_count = (
            isinstance(root, CountExpr) and family_members.get(str(source_set)) == root.name
        )
        activity_collect = (
            isinstance(root, CollectExpr) and (root.name, root.source_set) in satisfied_collects
        )
        if not closed_family_count and not activity_collect:
            found.append(root.name)
    skip_members = isinstance(root, ConditionalDependencySetExpr)
    for name in _field_names(root):
        if skip_members and name == "members":
            continue
        value = getattr(root, name)
        if isinstance(value, tuple):
            for child in value:
                _selection_dependency_names_into(child, family_members, satisfied_collects, found)
        else:
            _selection_dependency_names_into(value, family_members, satisfied_collects, found)
