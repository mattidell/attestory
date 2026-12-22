"""A second, demand-driven runner for portability re-proof (ADR-0007 §5.4).

The primary runner (`runner.run`) is forward and data-driven: it fires every
eligible rule until a fixpoint. This reference runner is backward and
demand-driven: for each output symbol it recursively resolves the producing
rule's dependencies, then fires it. The two schedule rules in different orders
and by different control flow.

They deliberately share the pure evaluator (the operation-semantics canon is
the single reference semantics — re-deriving arithmetic would test a copy, not
portability) and the per-rule step (`_Run.attempt`, which owns finding
assembly, pins, and content-addressed ids). What differs is traversal. So a
byte-identical published-finding set across both runners proves the derived
record is a function of (artifacts, canon, inputs) alone — independent of
evaluation order (E11.3) and serialization strategy (E11.2). A divergence
would mean a scheduler is smuggling meaning the artifacts do not carry.
"""

from __future__ import annotations

from typing import Any, Callable

from packages.derivation.loader import DerivationSchemas
from packages.derivation.runner import RunContext, RunResult, _Run
from packages.derivation.runner_parts.finalize import settle_layered_predecessor
from packages.derivation.runner_parts.scheduling import awaits_conditional_member, demand_names, is_eligible
from packages.derivation.shapes import is_attachment

_NO_CUT = 1 << 30


def run_reference(
    ctx: RunContext, schemas: DerivationSchemas, *, on_attempt: Callable[[str], None] | None = None
) -> RunResult:
    """Run the demand-driven traversal; `on_attempt` hears each attempted rule id.

    The callback exists so a test can compare the order in which rules are
    attempted. Production passes nothing.
    """
    state = _Run(ctx, schemas)
    producers: dict[str, list[dict[str, Any]]] = {}
    for rule in ctx.rules:
        producers.setdefault(rule["publishes"], []).append(rule)

    # Symbols in progress, each with its depth on the demand stack.
    resolving: dict[str, int] = {}
    # Eligibility reads only the run state, and only an attempt changes it.
    # A rule found ineligible stays ineligible until the next attempt, so it
    # is not asked again before then. Demand order is unchanged.
    attempts = 0
    ineligible_at: dict[str, int] = {}
    # A symbol whose whole demand subtree was walked in one epoch without an
    # attempt has every reachable producer already resolved or marked
    # ineligible at that epoch, so walking it again before the next attempt
    # can attempt nothing and change nothing. The walk must also not have been
    # cut by the cycle guard at a symbol above it: a cut hides producers that
    # a walk from another stack would reach. `lowest_cut` is the shallowest
    # stack depth the current walk was cut at.
    explored: dict[str, int] = {}
    lowest_cut = _NO_CUT

    def resolve(symbol: str) -> None:
        """Ensure `symbol` is derived if any producer can fire from current state."""
        nonlocal attempts, lowest_cut
        if symbol in state.symbols or explored.get(symbol) == attempts:
            return
        cut_at = resolving.get(symbol)
        if cut_at is not None:
            # cyclic demand; the fixpoint pass below still terminates
            lowest_cut = min(lowest_cut, cut_at)
            return
        depth = len(resolving)
        resolving[symbol] = depth
        started_at = attempts
        outer_cut, lowest_cut = lowest_cut, _NO_CUT
        for rule in producers.get(symbol, []):
            if rule["id"] in state.resolved:
                continue
            # ADR 0077 Part 3: a v13 selection demands only its selected
            # declaration's requires and declared per-subject symbols.
            for req in demand_names(state, rule):
                resolve(req)
            if ineligible_at.get(rule["id"]) == attempts:
                continue
            if is_eligible(state, rule) and not awaits_conditional_member(state, rule):
                if on_attempt is not None:
                    on_attempt(rule["id"])
                if is_attachment(rule):
                    state.attempt_attachment(rule)
                else:
                    state.attempt(rule)
                attempts += 1
                if symbol in state.symbols:
                    break
            else:
                ineligible_at[rule["id"]] = attempts
        del resolving[symbol]
        if lowest_cut >= depth:
            if attempts == started_at:
                explored[symbol] = attempts
            lowest_cut = outer_cut
        else:
            lowest_cut = min(lowest_cut, outer_cut)

    # Demand every declared output. A second pass catches any rule made eligible
    # only after a sibling published (guarded exclusivity, late dependencies).
    changed = True
    while changed:
        before = len(state.resolved)
        for target in sorted(producers):
            resolve(target)
        changed = len(state.resolved) > before
        if not changed and settle_layered_predecessor(state):
            attempts += 1
            changed = True

    state.finalize_unreached()
    return state.result()
