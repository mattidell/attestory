"""Safe incremental projection stepping for tax recording and review helpers.

A durable tax operation often projects a log, appends a small batch of acts,
and returns the projected state of the resulting log. Re-projecting the whole
log from scratch repeats work over every earlier act.

``advance_projection`` steps an existing ``FindingState`` across only the
newly appended acts via the public ``findings.fold_session`` API when it can
prove that stepping is equivalent to a cold ``findings.project``:

1. ``base_acts`` is an exact prefix of ``target_acts``.
2. ``companion_registry_in_force`` selects an equivalent companion registry
   for ``base_acts`` and ``target_acts`` (a ``package-adoption`` act can
   retroactively change companion declarations for earlier acts, so any change
   forces a cold replay).

Whenever either condition does not hold, ``advance_projection`` falls back to
a cold ``findings.project(target_acts, registry)``.

``projection_scope`` and ``project_or_reuse`` pass a single operation's already
computed ``(acts, state, registry)`` from a review revalidation call down into
the durable recorder it invokes, without altering public recorder signatures
and without retaining any state past the ``with`` block. No module-level cache
is kept.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Sequence

from packages.kernel import findings
from packages.kernel.finding_enforcers import companion_registry_in_force
from packages.kernel.findings import FindingState
from packages.kernel.schema_registry import SchemaRegistry


@dataclass(frozen=True, slots=True)
class _ScopedProjection:
    acts: tuple[dict[str, Any], ...]
    state: FindingState
    registry: SchemaRegistry


_SCOPED_PROJECTION: ContextVar[_ScopedProjection | None] = ContextVar(
    "tax_scoped_projection", default=None,
)


@contextmanager
def projection_scope(
    acts: tuple[dict[str, Any], ...],
    state: FindingState,
    registry: SchemaRegistry,
) -> Iterator[None]:
    """Share one operation's projection with its callee for the ``with`` block only."""
    token = _SCOPED_PROJECTION.set(_ScopedProjection(acts=acts, state=state, registry=registry))
    try:
        yield
    finally:
        _SCOPED_PROJECTION.reset(token)


def project_or_reuse(
    acts: tuple[dict[str, Any], ...],
    registry: SchemaRegistry,
    *,
    project_fn: Callable[[tuple[dict[str, Any], ...], SchemaRegistry], FindingState] = findings.project,
) -> FindingState:
    """Reuse the active call's projection when ``acts`` and ``registry`` match, else fold."""
    scoped = _SCOPED_PROJECTION.get()
    if scoped is not None and scoped.registry is registry and scoped.acts == acts:
        return scoped.state
    return project_fn(acts, registry)


def _same_companion_registry(left: SchemaRegistry, right: SchemaRegistry) -> bool:
    """True when two selected registries enforce identical companion rules."""
    if left is right:
        return True
    if type(left) is not type(right):
        return False
    return (
        getattr(left, "companion_presence_pairs", None)
        == getattr(right, "companion_presence_pairs", None)
        and getattr(left, "companion_value_domains", None)
        == getattr(right, "companion_value_domains", None)
        and getattr(left, "package_companion_declarations", None)
        == getattr(right, "package_companion_declarations", None)
        and getattr(left, "companion_scope_fixed", False)
        == getattr(right, "companion_scope_fixed", False)
    )


def advance_projection(
    base_acts: Sequence[dict[str, Any]],
    base_state: FindingState | None,
    target_acts: Sequence[dict[str, Any]],
    registry: SchemaRegistry,
    *,
    project_fn: Callable[[tuple[dict[str, Any], ...], SchemaRegistry], FindingState] = findings.project,
) -> FindingState:
    """Return the exact projection of ``target_acts`` under ``registry``.

    When ``base_state`` is the projection of ``base_acts`` under ``registry``,
    ``base_acts`` is an exact prefix of ``target_acts``, and
    ``companion_registry_in_force`` is unchanged between ``base_acts`` and
    ``target_acts``, steps ``base_state`` through ``target_acts[len(base_acts):]``
    in a ``findings.fold_session``. Otherwise projects ``target_acts`` cold.
    """
    target_tuple = target_acts if isinstance(target_acts, tuple) else tuple(target_acts)
    if base_state is None:
        return project_fn(target_tuple, registry)
    base_tuple = base_acts if isinstance(base_acts, tuple) else tuple(base_acts)
    prefix_len = len(base_tuple)
    if len(target_tuple) < prefix_len or target_tuple[:prefix_len] != base_tuple:
        return project_fn(target_tuple, registry)
    old_registry = companion_registry_in_force(base_tuple, registry)
    new_registry = companion_registry_in_force(target_tuple, registry)
    if not _same_companion_registry(old_registry, new_registry):
        return project_fn(target_tuple, registry)
    if len(target_tuple) == prefix_len:
        return base_state
    state = base_state
    with findings.fold_session() as fold:
        for act in target_tuple[prefix_len:]:
            state = fold.step(state, act, new_registry)
    return state
