"""Read or disturb a live run, through ``live.observing_live_runs``.

Each helper installs an observer that passes every call on to the observer
that was installed before it, so helpers nest.
"""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from typing import Any, Callable, Iterator, Mapping, Sequence

from packages.derivation.live import LiveRunObserver, current_live_run_observer, observing_live_runs
from packages.derivation.production_resolver import ResolvedGraph
from packages.derivation.runner import RunContext
from packages.kernel.currency import CurrencyView
from packages.kernel.facts import Fact
from packages.kernel.findings import FindingState
from packages.kernel.schema_registry import SchemaRegistry


class _Passing(LiveRunObserver):
    def __init__(self) -> None:
        self.inner = current_live_run_observer()

    def before_material(self, resolved: ResolvedGraph) -> None:
        self.inner.before_material(resolved)

    def statement_inclusion_applicability(
        self, acts: Sequence[dict[str, Any]], registry: SchemaRegistry, state: FindingState,
        currency: CurrencyView, lattice: Mapping[str, Fact], readings: list[dict[str, str]],
    ) -> None:
        self.inner.statement_inclusion_applicability(acts, registry, state, currency, lattice, readings)

    def mortgage_payment_applicability(self, readings: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return self.inner.mortgage_payment_applicability(readings)

    def context(self, context: RunContext) -> None:
        self.inner.context(context)

    def before_presentation(self, inputs: Mapping[str, Any]) -> None:
        self.inner.before_presentation(inputs)

    def after_start_record(self, run_id: str) -> None:
        self.inner.after_start_record(run_id)


@contextmanager
def capturing_contexts() -> Iterator[list[RunContext]]:
    """Collect the marshalled context of every live run inside this block."""
    contexts: list[RunContext] = []

    class _Capturing(_Passing):
        def context(self, context: RunContext) -> None:
            contexts.append(context)
            super().context(context)

    with observing_live_runs(_Capturing()):
        yield contexts


@contextmanager
def capturing_presentation_inputs() -> Iterator[list[dict[str, Any]]]:
    """Collect a deep copy of the presentation projector's inputs for each run."""
    seen: list[dict[str, Any]] = []

    class _Capturing(_Passing):
        def before_presentation(self, inputs: Mapping[str, Any]) -> None:
            seen.append(deepcopy(dict(inputs)))
            super().before_presentation(inputs)

    with observing_live_runs(_Capturing()):
        yield seen


@contextmanager
def failing_material(error: BaseException) -> Iterator[None]:
    """Raise ``error`` where the run turns its resolved package into material."""

    class _Failing(_Passing):
        def before_material(self, resolved: ResolvedGraph) -> None:
            raise error

    with observing_live_runs(_Failing()):
        yield


@contextmanager
def failing_presentation(error: BaseException) -> Iterator[None]:
    """Raise ``error`` where the run builds its presentation model."""

    class _Failing(_Passing):
        def before_presentation(self, inputs: Mapping[str, Any]) -> None:
            raise error

    with observing_live_runs(_Failing()):
        yield


@contextmanager
def altering_mortgage_applicability(
    alter: Callable[[list[dict[str, Any]]], list[dict[str, Any]]],
) -> Iterator[None]:
    """Replace the comparison readings a run marshals with ``alter(readings)``."""

    class _Altering(_Passing):
        def mortgage_payment_applicability(self, readings: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return super().mortgage_payment_applicability(alter(readings))

    with observing_live_runs(_Altering()):
        yield
