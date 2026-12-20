"""Compile a parsed expression into a flat instruction tuple.

``evaluation/vm.py`` runs the result under ``ATTESTORY_EVAL=bytecode`` or
``check``. The tree walker (``evaluation/core.py``) stays the reference
semantics; a program is the same evaluation unrolled into a stack machine,
so the VM reads operands, raises and writes the ``AccessLog`` in exactly the
order the walker does.

Format (stable: the Rust VM of Stage 7C-3 reads it):

- A program is a ``tuple`` of instructions. Each instruction is a 3-tuple
  ``(opcode, a, b)``; unused slots are ``None``. Opcodes are the ``int``
  constants below and never change meaning; a new instruction takes a new
  number.
- Execution starts at index 0 with an empty value stack and ends when the
  program counter passes the last instruction. The one value left on the
  stack is the result.
- A jump target is an absolute instruction index. Jumps only go forward.
- ``a`` and ``b`` hold plain data (a literal, a count, a ``cmp`` string, a
  jump target) or the parsed node an instruction reads its declared fields
  from. A node operand is never evaluated by the instruction that holds it,
  except by ``FALLBACK`` and ``READ``.
- Every instruction that completes an expression node writes that node's
  ``AccessLog.result_fact_type``, as ``evaluate`` does after each node.

A *deep* program (``shallow=False``) inlines every operand. A *shallow*
program is what ``evaluate(..., read=callback)`` runs: the root's operand
reads become ``READ`` instructions that hand the operand to the callback,
and only the root's own operation is unrolled. Both are stack programs over
the same opcodes.

Op coverage: all 29 expression ops compile to their own instructions. The 3
attachment row-source ops (``collect_members``, ``enumerate_published``,
``collect_subject_results``) are read by the runner's row-source reader, not
by ``evaluate``; they compile to ``FALLBACK``, which runs the tree walker on
that node and so fails exactly as the walker does. ``any`` under
``Environment.record_later_any_refs`` also falls back, at run time
(``ANY_RECORDING``), because its later-arm bookkeeping rewrites the arm's
exception.
"""

from __future__ import annotations

from typing import Any, Final, TypeAlias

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
    Expr,
    LinkCountExpr,
    LinkCoverageExpr,
    MaxExpr,
    MultiplyExpr,
    Node,
    NotExpr,
    ParameterExpr,
    RangeLookupExpr,
    RefExpr,
    RequireClosedExpr,
    RequirePairedExpr,
    RoundExpr,
    SharedKeyCountExpr,
    SubtractExpr,
)

Instruction: TypeAlias = tuple[int, Any, Any]
Program: TypeAlias = tuple[Instruction, ...]

# -- opcodes -----------------------------------------------------------------
# Stack effects are written ``before -> after``; ``v`` is any value, ``d`` a
# Decimal, ``p`` a ``(domain, value)`` categorical operand.

CONST: Final = 0             # a=literal            -> v
REF: Final = 1               # a=RefExpr            -> v
CATEGORY_LITERAL: Final = 2  # a=CategoryLiteralExpr -> str
JUMP_IF_FALSE: Final = 3     # a=target   v ->        (``choose``: jump unless bool(v))
JUMP: Final = 4              # a=target
CATEGORY_OPERAND_LITERAL: Final = 5  # a=CategoryLiteralExpr -> p (not an evaluation)
CATEGORY_OPERAND_REF: Final = 6      # a=RefExpr  v -> p
CATEGORY_OPERAND_INVALID: Final = 7  # a=operand  raises the domain mismatch
CATEGORICAL_COMPARE: Final = 8       # a=cmp      p p -> bool
DECIMAL: Final = 9           # v -> d (``_as_decimal``)
COMPARE: Final = 10          # a=cmp      d d -> bool
ALL_TEST: Final = 11         # a=target   v -> | False and jump
ALL_TRUE: Final = 12         # -> True
ANY_RECORDING: Final = 13    # a=AnyExpr b=target; under record_later_any_refs: -> bool and jump
ANY_TEST: Final = 14         # a=target   v -> | True and jump
ANY_FALSE: Final = 15        # -> False
NOT: Final = 16              # v -> bool
ADD: Final = 17              # a=n        v*n -> d
MAX: Final = 18              # a=n        v*n -> d
SUBTRACT: Final = 19         # d d -> d
MULTIPLY: Final = 20         # d d -> d
DIVIDE: Final = 21           # a=DivideExpr  d d -> d
ROUND_BEGIN: Final = 22      # -> spec
ROUND_MODE: Final = 23       # spec v -> spec v (refuses an unknown mode)
ROUND_END: Final = 24        # spec v d -> d
TABLE_BEGIN: Final = 25      # a=RangeLookupExpr|BracketFoldExpr b=op name  -> spec param
RANGE_LOOKUP_END: Final = 26  # a=RangeLookupExpr  spec param v d -> d
BRACKET_FOLD_END: Final = 27  # a=BracketFoldExpr  spec param v d -> d
DATE_COMPARE: Final = 28     # a=DateCompareExpr  v -> bool
PARAMETER_KEYED: Final = 29  # a=ParameterExpr  -> values
PARAMETER_LOOKUP: Final = 30  # a=ParameterExpr  values v -> d
COLLECT_CATEGORICAL_BEGIN: Final = 31  # a=CollectCategoricalAllEqualExpr  -> rows
COLLECT_CATEGORICAL_END: Final = 32    # rows p -> bool
CDS_TEST: Final = 33         # a=target   v -> | True and jump
CDS_MEMBERS: Final = 34      # a=ConditionalDependencySetExpr  -> True (members inline)
CDS_MEMBERS_READ: Final = 35  # a=ConditionalDependencySetExpr -> True (members through READ)
READ: Final = 36             # a=operand b=True for an all/any arm  -> read(operand, env, access)
FALLBACK: Final = 37         # a=node     -> tree walker's evaluate(node)
# Leaves whose semantics are one shared helper call: a=node -> v
PARAMETER: Final = 38
COLLECT: Final = 39
COUNT: Final = 40
BOUND_SOURCES: Final = 41
REQUIRE_CLOSED: Final = 42
LINK_COVERAGE: Final = 43
LINK_COUNT: Final = 44
SHARED_KEY_COUNT: Final = 45
REQUIRE_PAIRED: Final = 46
BLOCK: Final = 47

FIRST_LEAF: Final = PARAMETER

OPCODE_NAMES: Final[tuple[str, ...]] = (
    "CONST", "REF", "CATEGORY_LITERAL", "JUMP_IF_FALSE", "JUMP",
    "CATEGORY_OPERAND_LITERAL", "CATEGORY_OPERAND_REF", "CATEGORY_OPERAND_INVALID",
    "CATEGORICAL_COMPARE", "DECIMAL", "COMPARE", "ALL_TEST", "ALL_TRUE", "ANY_RECORDING",
    "ANY_TEST", "ANY_FALSE", "NOT", "ADD", "MAX", "SUBTRACT", "MULTIPLY", "DIVIDE",
    "ROUND_BEGIN", "ROUND_MODE", "ROUND_END", "TABLE_BEGIN", "RANGE_LOOKUP_END",
    "BRACKET_FOLD_END", "DATE_COMPARE", "PARAMETER_KEYED", "PARAMETER_LOOKUP",
    "COLLECT_CATEGORICAL_BEGIN", "COLLECT_CATEGORICAL_END", "CDS_TEST", "CDS_MEMBERS",
    "CDS_MEMBERS_READ", "READ", "FALLBACK", "PARAMETER", "COLLECT", "COUNT",
    "BOUND_SOURCES", "REQUIRE_CLOSED", "LINK_COVERAGE", "LINK_COUNT", "SHARED_KEY_COUNT",
    "REQUIRE_PAIRED", "BLOCK",
)

_LEAVES: Final[dict[type[Node], int]] = {
    CollectExpr: COLLECT,
    CountExpr: COUNT,
    BoundSourcesExpr: BOUND_SOURCES,
    RequireClosedExpr: REQUIRE_CLOSED,
    LinkCoverageExpr: LINK_COVERAGE,
    LinkCountExpr: LINK_COUNT,
    SharedKeyCountExpr: SHARED_KEY_COUNT,
    RequirePairedExpr: REQUIRE_PAIRED,
    BlockExpr: BLOCK,
}

# How each of the 32 node types compiles. ``"compiled"`` ops have their own
# instructions; ``"fallback"`` ops run the tree walker through ``FALLBACK``.
OP_COVERAGE: Final[dict[str, str]] = {
    **{node.op: "compiled" for node in (
        RefExpr, CollectExpr, CountExpr, CollectCategoricalAllEqualExpr, BoundSourcesExpr,
        RequireClosedExpr, ParameterExpr, RangeLookupExpr, BracketFoldExpr, LinkCoverageExpr,
        LinkCountExpr, SharedKeyCountExpr, RequirePairedExpr, CategoryLiteralExpr, AddExpr,
        MaxExpr, AllExpr, AnyExpr, SubtractExpr, MultiplyExpr, DivideExpr, RoundExpr,
        CompareExpr, DateCompareExpr, CategoricalCompareExpr, NotExpr, ChooseExpr,
        ConditionalDependencySetExpr, BlockExpr,
    )},
    **{node.op: "fallback" for node in (
        CollectMembersExpr, EnumeratePublishedExpr, CollectSubjectResultsExpr,
    )},
}


def compile_expr(expr: Expr | Node, *, shallow: bool = False) -> Program:
    """The program that evaluates ``expr``; see the module docstring for ``shallow``."""
    out: list[list[Any]] = []
    _Compiler(out, shallow).root(expr)
    return tuple((op, a, b) for op, a, b in out)


class _Compiler:
    __slots__ = ("out", "shallow")

    def __init__(self, out: list[list[Any]], shallow: bool) -> None:
        self.out = out
        self.shallow = shallow

    def emit(self, op: int, a: Any = None, b: Any = None) -> int:
        self.out.append([op, a, b])
        return len(self.out) - 1

    def here(self) -> int:
        return len(self.out)

    def patch(self, index: int, slot: int, target: int) -> None:
        self.out[index][slot] = target

    def root(self, expr: Expr | Node) -> None:
        if self.shallow:
            self.node(expr, self.read)
        else:
            self.deep(expr)

    def read(self, operand: Expr | Node, arm: bool = False) -> None:
        self.emit(READ, operand, True if arm else None)

    def deep(self, expr: Expr | Node) -> None:
        self.node(expr, self.deep)

    def node(self, expr: Expr | Node, operand: Any) -> None:
        """Emit ``expr``'s own operation, reading each operand with ``operand``."""
        if not isinstance(expr, Node):
            self.emit(CONST, expr)
            return
        kind = type(expr)
        if kind is RefExpr:
            self.emit(REF, expr)
        elif kind is CategoryLiteralExpr:
            self.emit(CATEGORY_LITERAL, expr)
        elif kind in _LEAVES:
            self.emit(_LEAVES[kind], expr)
        elif isinstance(expr, ParameterExpr):
            if expr.has_key:
                self.emit(PARAMETER_KEYED, expr)
                operand(expr.key)
                self.emit(PARAMETER_LOOKUP, expr)
            else:
                self.emit(PARAMETER, expr)
        elif isinstance(expr, ChooseExpr):
            operand(expr.when)
            test = self.emit(JUMP_IF_FALSE)
            operand(expr.then)
            skip = self.emit(JUMP)
            self.patch(test, 1, self.here())
            operand(expr.otherwise)
            self.patch(skip, 1, self.here())
        elif isinstance(expr, CategoricalCompareExpr):
            self.categorical_operand(expr.left, operand)
            self.categorical_operand(expr.right, operand)
            self.emit(CATEGORICAL_COMPARE, expr.cmp)
        elif isinstance(expr, CompareExpr):
            self.decimal_operands(expr.left, expr.right, operand)
            self.emit(COMPARE, expr.cmp)
        elif isinstance(expr, AllExpr):
            tests = []
            for arm in expr.args:
                self.arm(arm, operand)
                tests.append(self.emit(ALL_TEST))
            self.emit(ALL_TRUE)
            for test in tests:
                self.patch(test, 1, self.here())
        elif isinstance(expr, AnyExpr):
            recording = self.emit(ANY_RECORDING, expr)
            tests = []
            for arm in expr.args:
                self.arm(arm, operand)
                tests.append(self.emit(ANY_TEST))
            self.emit(ANY_FALSE)
            self.patch(recording, 2, self.here())
            for test in tests:
                self.patch(test, 1, self.here())
        elif isinstance(expr, NotExpr):
            operand(expr.value)
            self.emit(NOT)
        elif isinstance(expr, AddExpr | MaxExpr):
            for arg in expr.args:
                operand(arg)
            self.emit(ADD if isinstance(expr, AddExpr) else MAX, len(expr.args))
        elif isinstance(expr, SubtractExpr):
            self.decimal_operands(expr.left, expr.right, operand)
            self.emit(SUBTRACT)
        elif isinstance(expr, MultiplyExpr):
            self.decimal_operands(expr.left, expr.right, operand)
            self.emit(MULTIPLY)
        elif isinstance(expr, DivideExpr):
            self.decimal_operands(expr.left, expr.right, operand)
            self.emit(DIVIDE, expr)
        elif isinstance(expr, RoundExpr):
            self.emit(ROUND_BEGIN)
            operand(expr.mode)
            self.emit(ROUND_MODE)
            operand(expr.value)
            self.emit(DECIMAL)
            self.emit(ROUND_END)
        elif isinstance(expr, RangeLookupExpr | BracketFoldExpr):
            self.emit(TABLE_BEGIN, expr, expr.op)
            operand(expr.key)
            operand(expr.value)
            self.emit(DECIMAL)
            self.emit(RANGE_LOOKUP_END if isinstance(expr, RangeLookupExpr) else BRACKET_FOLD_END, expr)
        elif isinstance(expr, DateCompareExpr):
            operand(expr.left)
            self.emit(DATE_COMPARE, expr)
        elif isinstance(expr, CollectCategoricalAllEqualExpr):
            self.emit(COLLECT_CATEGORICAL_BEGIN, expr)
            self.categorical_operand(expr.value, operand)
            self.emit(COLLECT_CATEGORICAL_END)
        elif isinstance(expr, ConditionalDependencySetExpr):
            operand(expr.condition)
            test = self.emit(CDS_TEST)
            self.emit(CDS_MEMBERS_READ if operand == self.read else CDS_MEMBERS, expr)
            self.patch(test, 1, self.here())
        else:
            # The row sources, and any node type the walker does not dispatch.
            self.emit(FALLBACK, expr)

    def arm(self, arm: Expr, operand: Any) -> None:
        # ``all`` / ``any`` read arms in a generator expression (see READ).
        if operand == self.read:
            self.read(arm, arm=True)
        else:
            operand(arm)

    def decimal_operands(self, left: Expr, right: Expr, operand: Any) -> None:
        # ``_as_decimal(read(left))`` runs before the right operand is read.
        operand(left)
        self.emit(DECIMAL)
        operand(right)
        self.emit(DECIMAL)

    def categorical_operand(self, expr: Expr, operand: Any) -> None:
        # ``_eval_categorical_operand``: a literal is validated, not read; a
        # ref is read; anything else is refused before any read.
        if isinstance(expr, CategoryLiteralExpr):
            self.emit(CATEGORY_OPERAND_LITERAL, expr)
        elif isinstance(expr, RefExpr):
            operand(expr)
            self.emit(CATEGORY_OPERAND_REF, expr)
        else:
            self.emit(CATEGORY_OPERAND_INVALID, expr)


def disassemble(program: Program) -> list[str]:
    """One readable line per instruction, for tests and debugging."""
    lines = []
    for index, (op, a, b) in enumerate(program):
        args = [repr(x.op) if isinstance(x, Node) else repr(x) for x in (a, b) if x is not None]
        lines.append(f"{index:3d} {OPCODE_NAMES[op]} {' '.join(args)}".rstrip())
    return lines
