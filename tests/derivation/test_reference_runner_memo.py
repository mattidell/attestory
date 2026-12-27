"""Stage 7A-D3: the reference runner's per-call memo leaves its traversal alone.

`run_reference` skips re-walking a symbol whose demand subtree was already
walked, with no rule attempted, since the last attempt. The skip is only sound
if the sequence of rule attempts is the one the unmemoized traversal makes. So
every case here compares the order reported through `on_attempt` with a frozen
copy of the traversal as it was before the memo
(`tests/derivation/frozen_reference_runner.py`).

* Random rule graphs, with cycles, shared prerequisites, guarded exclusivity
  and rules that resolve without publishing, run on a stand-in run state.
* The recorded and demo lists the Stage 2A oracle samples, run through the
  live coordinator for their real marshalled contexts.
* The memo is local to the call: one run's memo never reaches the next.
"""

from __future__ import annotations

import os
import random
from types import SimpleNamespace
from typing import Any
from unittest import mock

import pytest

from packages.derivation import reference_runner
from packages.derivation.loader import DerivationSchemas
from packages.derivation.runner import RunContext
from packages.derivation.runner_parts import scheduling
from packages.derivation.runner_parts.finalize import settle_layered_predecessor
from tests.derivation import frozen_reference_runner
from tests.derivation.frozen_reference_runner import frozen_run_reference
from tests.derivation.test_portability import _findings_blob
from tests.helpers.live_run_probes import capturing_contexts
from tests.test_reference_outputs import SAMPLE_PREFIXES

Rule = dict[str, Any]


class _FakeRun:
    """The slice of `_Run` the traversal touches, over a made-up rule graph."""

    def __init__(self, ctx: Any, schemas: Any) -> None:
        self.layers: dict[str, Any] = {}
        self.symbols: set[str] = set()
        self.resolved: set[str] = set()

    def attempt(self, rule: Rule) -> None:
        self.resolved.add(rule["id"])
        if rule["fires"]:
            self.symbols.add(rule["publishes"])

    attempt_attachment = attempt

    def finalize_unreached(self) -> None:
        pass

    def result(self) -> tuple[list[str], list[str]]:
        return sorted(self.symbols), sorted(self.resolved)


def _demand_names(state: _FakeRun, rule: Rule) -> list[str]:
    return [*rule["requires"], *rule["also_demands"]]


def _is_eligible(state: _FakeRun, rule: Rule) -> bool:
    return all(r in state.symbols for r in rule["requires"]) \
        and not any(b in state.symbols for b in rule["unless"])


def _never_waits(state: _FakeRun, rule: Rule) -> bool:
    """The made-up rules have no conditional members."""
    return False


def _random_graph(seed: int) -> list[Rule]:
    rng = random.Random(seed)
    symbols = [f"s{i}" for i in range(rng.randint(3, 14))]
    rules: list[Rule] = []
    for index in range(rng.randint(len(symbols), 3 * len(symbols))):
        rules.append({
            "id": f"r{index}",
            "publishes": rng.choice(symbols),
            "requires": rng.sample(symbols, rng.randint(0, min(3, len(symbols)))),
            "also_demands": rng.sample(symbols, rng.randint(0, 2)),
            "unless": rng.sample(symbols, rng.randint(0, 1)),
            "fires": rng.random() < 0.8,
        })
    return rules


def _has_cycle(rules: list[Rule]) -> bool:
    edges: dict[str, set[str]] = {}
    for rule in rules:
        edges.setdefault(rule["publishes"], set()).update(rule["requires"], rule["also_demands"])
    done: set[str] = set()

    def visit(symbol: str, path: tuple[str, ...]) -> bool:
        if symbol in path:
            return True
        if symbol in done:
            return False
        found = any(visit(next_symbol, (*path, symbol)) for next_symbol in edges.get(symbol, ()))
        done.add(symbol)
        return found

    return any(visit(symbol, ()) for symbol in sorted(edges))


def _run_both(rules: list[Rule]) -> tuple[tuple[list[str], list[str]], tuple[list[str], list[str]], Any, Any]:
    ctx = SimpleNamespace(rules=rules)
    frozen: list[str] = []
    live: list[str] = []
    with mock.patch.object(reference_runner, "_Run", _FakeRun), \
            mock.patch.object(reference_runner, "demand_names", _demand_names), \
            mock.patch.object(reference_runner, "is_eligible", _is_eligible), \
            mock.patch.object(reference_runner, "awaits_conditional_member", _never_waits), \
            mock.patch.object(frozen_reference_runner, "_Run", _FakeRun), \
            mock.patch.object(frozen_reference_runner, "demand_names", _demand_names), \
            mock.patch.object(frozen_reference_runner, "is_eligible", _is_eligible):
        frozen_result = frozen_run_reference(ctx, None, on_attempt=frozen.append)  # type: ignore[arg-type]
        live_result = reference_runner.run_reference(ctx, None, on_attempt=live.append)  # type: ignore[arg-type]
    return (frozen, []), (live, []), frozen_result, live_result


def test_random_graphs_attempt_rules_in_the_unmemoized_order() -> None:
    cyclic = 0
    for seed in range(150):
        rules = _random_graph(seed)
        cyclic += _has_cycle(rules)
        frozen, live, frozen_result, live_result = _run_both(rules)
        assert live[0] == frozen[0], f"attempt order differs for graph seed {seed}"
        assert live_result == frozen_result, f"outcome differs for graph seed {seed}"
    assert cyclic > 25, "the generator no longer produces cyclic demand"


def _rule(rule_id: str, publishes: str, requires: list[str]) -> Rule:
    return {"id": rule_id, "publishes": publishes, "requires": requires, "also_demands": [],
            "unless": [], "fires": True}


def test_memo_does_not_outlive_the_call() -> None:
    # In the first graph `s` cannot fire at epoch zero, so a run records it as explored there.
    # In the second it can; a memo kept past the first call would skip it.
    stuck = _run_both([_rule("r.s", "s", ["x"])])
    free = _run_both([_rule("r.s", "s", [])])
    assert stuck[1][0] == []
    assert free[0][0] == free[1][0] == ["r.s"]


# The unmemoized traversal follows every path through the rules, so its cost grows with each
# tax topic. On these lists it needs from 45 s to 14 minutes, which is the cost the memo
# removes. They run only with REFERENCE_OUTPUTS=1, as the whole oracle corpus does. The rest
# run every time, beside the random graphs above. Run these after a change to either traversal.
LIGHT_PREFIXES = ("demo/coverage/", "demo/eic/", "demo/posture/")
HEAVY_PREFIXES = tuple(prefix for prefix in SAMPLE_PREFIXES if prefix not in LIGHT_PREFIXES)


def _sample_key(prefix: str, keys: list[str]) -> str:
    match = [key for key in keys if key.startswith(prefix)]
    assert match, f"no reference list under {prefix}"
    return match[len(match) // 2]


def _sample_param(prefix: str) -> Any:
    heavy = prefix in HEAVY_PREFIXES
    return pytest.param(
        prefix, id=prefix.strip("/"),
        marks=pytest.mark.skipif(
            heavy and os.environ.get("REFERENCE_OUTPUTS") != "1",
            reason="the unmemoized traversal takes from a minute to a quarter of an hour; set REFERENCE_OUTPUTS=1",
        ),
    )


def _eligible_and_not_waiting(state: Any, rule: Rule) -> bool:
    return scheduling.is_eligible(state, rule) and not scheduling.awaits_conditional_member(state, rule)


# The lists the Stage 2A oracle samples, one per recorded set and demo source. Each is a
# witness that the real marshalled context, not just a made-up graph, keeps its order.
@pytest.mark.live
@pytest.mark.parametrize("prefix", [_sample_param(prefix) for prefix in SAMPLE_PREFIXES])
def test_oracle_sample_attempts_rules_in_the_unmemoized_order(prefix: str) -> None:
    from tools import reference_outputs as ro

    inputs = ro.load_inputs()
    key = _sample_key(prefix, sorted(inputs))
    with capturing_contexts() as captured:
        ro.run_saved(ro.materialize(inputs[key]))
    [context] = captured
    assert isinstance(context, RunContext)
    schemas = DerivationSchemas()
    frozen: list[str] = []
    live: list[str] = []
    # The frozen copy predates holding a rule back for a conditional member. That is a rule of
    # eligibility, not of the memo, so both traversals get it.
    with mock.patch.object(frozen_reference_runner, "is_eligible", _eligible_and_not_waiting):
        frozen_result = frozen_run_reference(context, schemas, on_attempt=frozen.append)
    # The frozen copy also predates settling a layered rule once nothing else can run, so it
    # stops there. The orders are compared up to that point.
    settled_at: list[int] = []

    def settle(state: Any) -> bool:
        settled = settle_layered_predecessor(state)
        if settled:
            settled_at.append(len(live))
        return settled

    with mock.patch.object(reference_runner, "settle_layered_predecessor", settle):
        live_result = reference_runner.run_reference(context, schemas, on_attempt=live.append)
    assert frozen, key
    assert live[:settled_at[0] if settled_at else None] == frozen, key
    assert _findings_blob(live_result) == _findings_blob(frozen_result), key
