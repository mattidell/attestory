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

from typing import Any

from packages.derivation.loader import DerivationSchemas
from packages.derivation.runner import RunContext, RunResult, _Run
from packages.derivation.runner_parts.scheduling import demand_names, is_eligible
from packages.derivation.shapes import is_attachment


def run_reference(ctx: RunContext, schemas: DerivationSchemas) -> RunResult:
    state = _Run(ctx, schemas)
    producers: dict[str, list[dict[str, Any]]] = {}
    for rule in ctx.rules:
        producers.setdefault(rule["publishes"], []).append(rule)

    resolving: set[str] = set()
    # Eligibility reads only the run state, and only an attempt changes it.
    # A rule found ineligible stays ineligible until the next attempt, so it
    # is not asked again before then. Demand order is unchanged.
    attempts = 0
    ineligible_at: dict[str, int] = {}

    def resolve(symbol: str) -> None:
        """Ensure `symbol` is derived if any producer can fire from current state."""
        nonlocal attempts
        if symbol in state.symbols:
            return
        if symbol in resolving:
            return  # cyclic demand; the fixpoint pass below still terminates
        resolving.add(symbol)
        for rule in producers.get(symbol, []):
            if rule["id"] in state.resolved:
                continue
            # ADR 0077 Part 3: a v13 selection demands only its selected
            # declaration's requires and declared per-subject symbols.
            for req in demand_names(state, rule):
                resolve(req)
            if ineligible_at.get(rule["id"]) == attempts:
                continue
            if is_eligible(state, rule):
                if is_attachment(rule):
                    state.attempt_attachment(rule)
                else:
                    state.attempt(rule)
                attempts += 1
                if symbol in state.symbols:
                    break
            else:
                ineligible_at[rule["id"]] = attempts
        resolving.discard(symbol)

    # Demand every declared output. A second pass catches any rule made eligible
    # only after a sibling published (guarded exclusivity, late dependencies).
    changed = True
    while changed:
        before = len(state.resolved)
        for target in sorted(producers):
            resolve(target)
        changed = len(state.resolved) > before

    state.finalize_unreached()
    return state.result()
