"""The closed set of expression nodes a rule or attachment can contain.

One frozen, slotted class per ``op`` the published schemas admit. A node
holds only its declared fields; the raw citizen dict stays on the parsed
citizen (``parse.py``). A child expression is another node or a scalar
literal, so nothing here is typed ``Any``.

``Node`` is only the common base that gives every class an ``op`` and lets
``symbols.py`` find children without a per-class table. The closed unions
(``Expr``, ``RowSource``) are what a reader matches on.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, TypeAlias

Scalar: TypeAlias = str | int | float | bool | None


class Node:
    """Base of every expression node; carries the schema ``op`` it parses from."""

    __slots__ = ()
    op: ClassVar[str]


@dataclass(frozen=True, slots=True)
class ExactPin:
    """An ``{id, version}`` pin. Not a node: it has no ``op``."""

    id: str
    version: str


# -- reads -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RefExpr(Node):
    op: ClassVar[str] = "ref"
    name: str
    field: str | None = None


@dataclass(frozen=True, slots=True)
class CollectExpr(Node):
    op: ClassVar[str] = "collect"
    name: str
    # The schema requires it. The evaluator has always read a collect without
    # one as an unclosed set named by ``name``, and tests pin that.
    source_set: str | None


@dataclass(frozen=True, slots=True)
class CountExpr(Node):
    op: ClassVar[str] = "count"
    name: str
    source_set: str


@dataclass(frozen=True, slots=True)
class CollectCategoricalAllEqualExpr(Node):
    op: ClassVar[str] = "collect_categorical_all_equal"
    name: str
    value: Expr


@dataclass(frozen=True, slots=True)
class BoundSourcesExpr(Node):
    op: ClassVar[str] = "bound_sources"
    name: str


@dataclass(frozen=True, slots=True)
class RequireClosedExpr(Node):
    op: ClassVar[str] = "require_closed"
    source_set: str


@dataclass(frozen=True, slots=True)
class ParameterExpr(Node):
    op: ClassVar[str] = "parameter"
    parameter_id: str
    key: Expr = None
    # ``key`` absent and ``"key": null`` are different citizens; the evaluator
    # looks a key up only when one is declared.
    has_key: bool = False


@dataclass(frozen=True, slots=True)
class RangeLookupExpr(Node):
    op: ClassVar[str] = "range_lookup"
    table_id: str
    key: Expr
    value: Expr


@dataclass(frozen=True, slots=True)
class BracketFoldExpr(Node):
    op: ClassVar[str] = "bracket_fold"
    table_id: str
    key: Expr
    value: Expr


@dataclass(frozen=True, slots=True)
class LinkCoverageExpr(Node):
    op: ClassVar[str] = "link_coverage"
    links: str
    reductions: str
    empty_parameter: ExactPin


@dataclass(frozen=True, slots=True)
class LinkCountExpr(Node):
    op: ClassVar[str] = "link_count"
    links: str


@dataclass(frozen=True, slots=True)
class SharedKeyCountExpr(Node):
    op: ClassVar[str] = "shared_key_count"
    fact_type: str
    key: str


@dataclass(frozen=True, slots=True)
class RequirePairedExpr(Node):
    op: ClassVar[str] = "require_paired"
    key: str
    withholding: str
    income: tuple[str, ...]
    income_required: bool = False


@dataclass(frozen=True, slots=True)
class CategoryLiteralExpr(Node):
    op: ClassVar[str] = "category_literal"
    fact_type: ExactPin
    value: str


# -- arithmetic and logic ----------------------------------------------------


@dataclass(frozen=True, slots=True)
class AddExpr(Node):
    op: ClassVar[str] = "add"
    args: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class MaxExpr(Node):
    op: ClassVar[str] = "max"
    args: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class AllExpr(Node):
    op: ClassVar[str] = "all"
    args: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class AnyExpr(Node):
    op: ClassVar[str] = "any"
    args: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class SubtractExpr(Node):
    op: ClassVar[str] = "subtract"
    left: Expr
    right: Expr


@dataclass(frozen=True, slots=True)
class MultiplyExpr(Node):
    op: ClassVar[str] = "multiply"
    left: Expr
    right: Expr


@dataclass(frozen=True, slots=True)
class DivideExpr(Node):
    op: ClassVar[str] = "divide"
    left: Expr
    right: Expr
    min_decimal_places: int
    rounding: str


@dataclass(frozen=True, slots=True)
class RoundExpr(Node):
    op: ClassVar[str] = "round"
    value: Expr
    mode: Expr


@dataclass(frozen=True, slots=True)
class CompareExpr(Node):
    op: ClassVar[str] = "compare"
    left: Expr
    right: Expr
    cmp: str


@dataclass(frozen=True, slots=True)
class DateCompareExpr(Node):
    op: ClassVar[str] = "date_compare"
    left: Expr
    date: str
    cmp: str


@dataclass(frozen=True, slots=True)
class CategoricalCompareExpr(Node):
    op: ClassVar[str] = "categorical_compare"
    left: Expr
    right: Expr
    cmp: str


@dataclass(frozen=True, slots=True)
class NotExpr(Node):
    op: ClassVar[str] = "not"
    value: Expr


@dataclass(frozen=True, slots=True)
class ChooseExpr(Node):
    """``else`` is a Python keyword, so the schema's ``else`` is ``otherwise``."""

    op: ClassVar[str] = "choose"
    when: Expr
    then: Expr
    otherwise: Expr


@dataclass(frozen=True, slots=True)
class ConditionalDependencySetExpr(Node):
    op: ClassVar[str] = "conditional_dependency_set"
    condition: Expr
    members: tuple[RefExpr, ...]


@dataclass(frozen=True, slots=True)
class BlockExpr(Node):
    """``missing`` is empty when the node declares none (the schema forbids ``[]``)."""

    op: ClassVar[str] = "block"
    code: str
    missing: tuple[str, ...] = ()


# -- attachment row sources --------------------------------------------------


@dataclass(frozen=True, slots=True)
class CollectMembersExpr(Node):
    op: ClassVar[str] = "collect_members"
    member_fact_type: ExactPin
    source_family: ExactPin


@dataclass(frozen=True, slots=True)
class EnumeratePublishedExpr(Node):
    op: ClassVar[str] = "enumerate_published"
    fact_type: ExactPin


@dataclass(frozen=True, slots=True)
class CollectSubjectResultsExpr(Node):
    op: ClassVar[str] = "collect_subject_results"
    source_family: ExactPin
    subject: ExactPin
    publisher: ExactPin
    symbol: str
    omit_zero_rows: bool = False


Expr: TypeAlias = (
    Scalar
    | RefExpr
    | CollectExpr
    | CountExpr
    | CollectCategoricalAllEqualExpr
    | BoundSourcesExpr
    | RequireClosedExpr
    | ParameterExpr
    | RangeLookupExpr
    | BracketFoldExpr
    | LinkCoverageExpr
    | LinkCountExpr
    | SharedKeyCountExpr
    | RequirePairedExpr
    | CategoryLiteralExpr
    | AddExpr
    | MaxExpr
    | AllExpr
    | AnyExpr
    | SubtractExpr
    | MultiplyExpr
    | DivideExpr
    | RoundExpr
    | CompareExpr
    | DateCompareExpr
    | CategoricalCompareExpr
    | NotExpr
    | ChooseExpr
    | ConditionalDependencySetExpr
    | BlockExpr
)

RowSource: TypeAlias = CollectMembersExpr | EnumeratePublishedExpr | CollectSubjectResultsExpr


# -- layered declarations (not nodes) ------------------------------------------
#
# A rule's ``layered`` block is a declaration, like ``selection``: it has no
# ``op`` and is not in the closed expression union.

LayeredNodeValue: TypeAlias = str | bool
LayeredValue: TypeAlias = str | int | bool


@dataclass(frozen=True, slots=True)
class LayeredChild:
    """One child: an explicit answer (``fact_type``) or a helper rule's result
    (``symbol``). ``source`` is the fact type id or the symbol, whichever it is."""

    source: str
    fact_type: ExactPin | None
    symbol: str | None
    qualifies: tuple[LayeredValue, ...]
    fails: tuple[LayeredValue, ...]
    description: str


@dataclass(frozen=True, slots=True)
class StandingDefault:
    posture: ExactPin
    scope: str
    value: LayeredNodeValue


@dataclass(frozen=True, slots=True)
class Layered:
    """A rule's ``layered`` block: the node, its children and how they combine."""

    node: ExactPin
    qualifies: tuple[LayeredNodeValue, ...]
    fails: tuple[LayeredNodeValue, ...]
    description: str
    children: tuple[LayeredChild, ...]
    combine: str
    standing_default: StandingDefault | None
    left_with_person: tuple[str, ...]


EXPR_NODE_TYPES: tuple[type[Node], ...] = (
    RefExpr, CollectExpr, CountExpr, CollectCategoricalAllEqualExpr, BoundSourcesExpr,
    RequireClosedExpr, ParameterExpr, RangeLookupExpr, BracketFoldExpr, LinkCoverageExpr,
    LinkCountExpr, SharedKeyCountExpr, RequirePairedExpr, CategoryLiteralExpr, AddExpr,
    MaxExpr, AllExpr, AnyExpr, SubtractExpr, MultiplyExpr, DivideExpr, RoundExpr,
    CompareExpr, DateCompareExpr, CategoricalCompareExpr, NotExpr, ChooseExpr,
    ConditionalDependencySetExpr, BlockExpr,
)
ROW_SOURCE_TYPES: tuple[type[Node], ...] = (
    CollectMembersExpr, EnumeratePublishedExpr, CollectSubjectResultsExpr,
)
NODE_TYPES: tuple[type[Node], ...] = EXPR_NODE_TYPES + ROW_SOURCE_TYPES
