"""`run_reference` as it stood before Stage 7A-D3, kept to pin its attempt order.

The only addition is the `on_attempt` call, placed where the live function
puts it. Everything else is the original traversal, unchanged, so a test can
compare the order in which each version attempts rules. Do not edit it to
follow `packages/derivation/reference_runner.py`.
"""

from __future__ import annotations

from typing import Any, Callable

from packages.derivation.loader import DerivationSchemas
from packages.derivation.runner import RunContext, RunResult, _Run
from packages.derivation.runner_parts.scheduling import demand_names, is_eligible
from packages.derivation.shapes import is_attachment


def frozen_run_reference(
    ctx: RunContext, schemas: DerivationSchemas, *, on_attempt: Callable[[str], None] | None = None
) -> RunResult:
    state = _Run(ctx, schemas)
    producers: dict[str, list[dict[str, Any]]] = {}
    for rule in ctx.rules:
        producers.setdefault(rule["publishes"], []).append(rule)

    resolving: set[str] = set()
    attempts = 0
    ineligible_at: dict[str, int] = {}

    def resolve(symbol: str) -> None:
        nonlocal attempts
        if symbol in state.symbols:
            return
        if symbol in resolving:
            return
        resolving.add(symbol)
        for rule in producers.get(symbol, []):
            if rule["id"] in state.resolved:
                continue
            for req in demand_names(state, rule):
                resolve(req)
            if ineligible_at.get(rule["id"]) == attempts:
                continue
            if is_eligible(state, rule):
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
        resolving.discard(symbol)

    changed = True
    while changed:
        before = len(state.resolved)
        for target in sorted(producers):
            resolve(target)
        changed = len(state.resolved) > before

    state.finalize_unreached()
    return state.result()


def attempt_orders(ctx: RunContext, schemas: DerivationSchemas) -> tuple[list[str], list[str]]:
    """The rule ids attempted by the frozen traversal and by the live one, in order."""
    from packages.derivation.reference_runner import run_reference

    frozen: list[str] = []
    live: list[str] = []
    frozen_run_reference(ctx, schemas, on_attempt=frozen.append)
    run_reference(ctx, schemas, on_attempt=live.append)
    return frozen, live
