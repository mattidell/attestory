"""The run's expressions, parsed once per run (planner decision 4).

The runner keeps reading its citizens as dicts: ids, pins, records and
output come from the raw citizen. What it evaluates is the typed node. Each
expression dict is parsed the first time the run reads it and remembered by
identity, so a rule the run builds mid-saturation (a prepared successor) is
parsed once too. ``RunContext.rules`` are parsed when the run starts, so an
op outside the closed union fails the run before any rule fires. A rule whose
parse is already cached (``rule_ast.cache``: authorization closure and
marshalling put each pinned core citizen there) lends its parsed expressions
instead; its content parsed, so it holds no op outside the union.

Only expressions are parsed, not whole citizens: a citizen's symbol facts
cost more to compute than a forward run takes. The runner reads two facts,
found by one walk each: the ``link_coverage`` nodes of a subject rule's
value, and whether a guard holds an ``any``. So a rule the cache does not hold
is not added to it here.
"""

from __future__ import annotations

from typing import Any, Iterable

from packages.derivation.rule_ast import (
    Expr,
    ParsedRuleArtifact,
    RowSource,
    cached_citizen,
    parse_expr,
    parse_row_source,
    walk,
)
from packages.derivation.rule_ast.nodes import (
    AnyExpr,
    ConditionalDependencySetExpr,
    CollectCategoricalAllEqualExpr,
    LinkCountExpr,
    LinkCoverageExpr,
    SharedKeyCountExpr,
)
from packages.derivation.shapes import is_attachment


class ParsedExprs:
    """Typed forms of the expression and row-source dicts one run reads."""

    __slots__ = (
        "_exprs",
        "_link_coverage",
        "_link_operators",
        "_shared_key_counts",
        "_categorical_reads",
        "_cds_members",
        "_row_sources",
    )

    def __init__(self, rules: Iterable[dict[str, Any]]) -> None:
        # id(raw) -> (raw, parsed). Holding ``raw`` keeps its id from being
        # reused while the entry lives.
        self._exprs: dict[int, tuple[object, Expr]] = {}
        self._link_coverage: dict[int, tuple[object, tuple[LinkCoverageExpr, ...]]] = {}
        self._link_operators: dict[int, tuple[object, tuple[LinkCoverageExpr | LinkCountExpr, ...]]] = {}
        self._categorical_reads: dict[int, tuple[object, tuple[str, ...]]] = {}
        self._shared_key_counts: dict[int, tuple[object, tuple[str, ...]]] = {}
        self._cds_members: dict[int, tuple[object, tuple[str, ...]]] = {}
        self._row_sources: dict[int, tuple[object, RowSource]] = {}
        for rule in rules:
            if is_attachment(rule):
                continue
            cached = cached_citizen(rule)
            if isinstance(cached, ParsedRuleArtifact):
                self._remember(rule, cached)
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

    def _remember(self, rule: dict[str, Any], parsed: ParsedRuleArtifact) -> None:
        """Take the expression nodes of a cached parse of ``rule``."""
        roots: list[tuple[object, Expr]] = [(rule.get("when"), parsed.when), (rule.get("value"), parsed.value)]
        if parsed.selection is not None:
            arms = [*parsed.selection.paths, *filter(None, [parsed.selection.default])]
            for arm in arms:
                roots.extend(((arm.raw.get("when"), arm.when), (arm.raw.get("value"), arm.value)))
        for raw, node in roots:
            if isinstance(raw, dict):
                self._exprs[id(raw)] = (raw, node)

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
        if not isinstance(raw, dict):
            return ()
        hit = self._link_coverage.get(id(raw))
        if hit is not None and hit[0] is raw:
            return hit[1]
        nodes = tuple(node for node in walk(self.expr(raw)) if isinstance(node, LinkCoverageExpr))
        self._link_coverage[id(raw)] = (raw, nodes)
        return nodes

    def link_operator_nodes(self, raw: object) -> tuple[LinkCoverageExpr | LinkCountExpr, ...]:
        """The ``link_coverage`` and ``link_count`` nodes in ``raw``, found once."""
        if not isinstance(raw, dict):
            return ()
        hit = self._link_operators.get(id(raw))
        if hit is not None and hit[0] is raw:
            return hit[1]
        nodes = tuple(
            node
            for node in walk(self.expr(raw))
            if isinstance(node, (LinkCoverageExpr, LinkCountExpr))
        )
        self._link_operators[id(raw)] = (raw, nodes)
        return nodes

    def categorical_reads(self, raw: object) -> tuple[str, ...]:
        """Collections can read optional, same-run subject results."""
        if not isinstance(raw, dict):
            return ()
        hit = self._categorical_reads.get(id(raw))
        if hit is not None and hit[0] is raw:
            return hit[1]
        names = tuple(node.name for node in walk(self.expr(raw))
                      if isinstance(node, CollectCategoricalAllEqualExpr))
        self._categorical_reads[id(raw)] = (raw, names)
        return names

    def shared_key_count_fact_types(self, raw: object) -> tuple[str, ...]:
        """Counted fact-type ids in ``shared_key_count`` nodes of ``raw``, in order."""
        if not isinstance(raw, dict):
            return ()
        hit = self._shared_key_counts.get(id(raw))
        if hit is not None and hit[0] is raw:
            return hit[1]
        names: list[str] = []
        for node in walk(self.expr(raw)):
            if isinstance(node, SharedKeyCountExpr) and node.fact_type and node.fact_type not in names:
                names.append(node.fact_type)
        result = tuple(names)
        self._shared_key_counts[id(raw)] = (raw, result)
        return result

    def cds_member_names(self, raw: object) -> tuple[str, ...]:
        """Ref names declared as ``conditional_dependency_set`` members in ``raw``."""
        if not isinstance(raw, dict):
            return ()
        hit = self._cds_members.get(id(raw))
        if hit is not None and hit[0] is raw:
            return hit[1]
        names = tuple(
            member.name
            for node in walk(self.expr(raw))
            if isinstance(node, ConditionalDependencySetExpr)
            for member in node.members
        )
        self._cds_members[id(raw)] = (raw, names)
        return names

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
