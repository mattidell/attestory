"""The run's expressions, parsed once per run (planner decision 4).

The runner keeps reading its citizens as dicts: ids, pins, records and
output come from the raw citizen. What it evaluates is the typed node. Each
expression dict is parsed the first time the run reads it and remembered by
identity, so a rule the run builds mid-saturation (a prepared successor) is
parsed once too. ``RunContext.rules`` are parsed when the run starts, so an
op outside the closed union fails the run before any rule fires.

Only expressions are parsed, not whole citizens: a citizen's symbol facts
cost more to compute than a forward run takes. The runner reads two facts,
found by one walk each: the ``link_coverage`` nodes of a subject rule's
value, and whether a guard holds an ``any``.
"""

from __future__ import annotations

from typing import Any, Iterable

from packages.derivation.rule_ast import Expr, RowSource, parse_expr, parse_row_source, walk
from packages.derivation.rule_ast.nodes import AnyExpr, LinkCoverageExpr
from packages.derivation.shapes import is_attachment


class ParsedExprs:
    """Typed forms of the expression and row-source dicts one run reads."""

    __slots__ = ("_exprs", "_link_coverage", "_row_sources")

    def __init__(self, rules: Iterable[dict[str, Any]]) -> None:
        # id(raw) -> (raw, parsed). Holding ``raw`` keeps its id from being
        # reused while the entry lives.
        self._exprs: dict[int, tuple[object, Expr]] = {}
        self._link_coverage: dict[int, tuple[object, tuple[LinkCoverageExpr, ...]]] = {}
        self._row_sources: dict[int, tuple[object, RowSource]] = {}
        for rule in rules:
            if is_attachment(rule):
                continue
            for key in ("when", "value"):
                self.expr(rule.get(key))
            selection = rule.get("selection")
            if isinstance(selection, dict):
                arms = [*(selection.get("paths") or []), selection.get("default")]
                for arm in arms:
                    if isinstance(arm, dict):
                        self.expr(arm.get("when", True))
                        self.expr(arm.get("value"))

    def expr(self, raw: object) -> Expr:
        """The node ``raw`` declares; a scalar is its own literal."""
        if not isinstance(raw, dict):
            return parse_expr(raw)
        hit = self._exprs.get(id(raw))
        if hit is not None and hit[0] is raw:
            return hit[1]
        parsed = parse_expr(raw)
        self._exprs[id(raw)] = (raw, parsed)
        return parsed

    def link_coverage_nodes(self, raw: object) -> tuple[LinkCoverageExpr, ...]:
        """The ``link_coverage`` nodes in the expression ``raw``, found once."""
        hit = self._link_coverage.get(id(raw))
        if hit is not None and hit[0] is raw:
            return hit[1]
        nodes = tuple(node for node in walk(self.expr(raw)) if isinstance(node, LinkCoverageExpr))
        self._link_coverage[id(raw)] = (raw, nodes)
        return nodes

    def has_any(self, raw: object) -> bool:
        """Whether the expression ``raw`` contains an ``any``."""
        return any(isinstance(node, AnyExpr) for node in walk(self.expr(raw)))

    def row_source(self, raw: dict[str, Any]) -> RowSource:
        """The attachment row source ``raw`` declares."""
        hit = self._row_sources.get(id(raw))
        if hit is not None and hit[0] is raw:
            return hit[1]
        parsed = parse_row_source(raw)
        self._row_sources[id(raw)] = (raw, parsed)
        return parsed
