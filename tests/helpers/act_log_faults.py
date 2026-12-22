"""Stop an act-log save part way, through ``act_log.observing_saves``.

Each helper installs an observer that passes every call on to the observer
that was installed before it, so helpers nest: a test can record saves,
refuse single appends and interrupt a line at once.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from typing import IO, Any, Callable, Iterator, Sequence

from packages.kernel.act_log import SaveObserver, current_save_observer, observing_saves


class Interrupted(Exception):
    """The process stopping mid-save."""


class _Passing(SaveObserver):
    def __init__(self) -> None:
        self.inner = current_save_observer()

    def on_save(self, kind: str, acts: Sequence[dict[str, Any]]) -> None:
        self.inner.on_save(kind, acts)

    def before_new_write_check(self) -> None:
        self.inner.before_new_write_check()

    def write_line(self, handle: IO[bytes], line: bytes, index: int) -> None:
        self.inner.write_line(handle, line, index)

    def before_commit(self) -> None:
        self.inner.before_commit()

    def after_commit(self) -> None:
        self.inner.after_commit()


@contextmanager
def interrupt_at(
    line: Callable[[int], bool], *, torn: bool, error: BaseException | None = None,
) -> Iterator[None]:
    """Stop while a batch writes its act lines.

    ``line(k)`` is asked before the k-th act line written inside this block
    (counted from 0 across saves); when it answers yes the save stops there,
    after half writing that line if ``torn``. ``error`` is raised, by default
    :class:`Interrupted`.
    """

    class _Interrupting(_Passing):
        written = 0

        def write_line(self, handle: IO[bytes], data: bytes, index: int) -> None:
            if line(self.written):
                if torn:
                    handle.write(data[: len(data) // 2])
                    handle.flush()
                raise error if error is not None else Interrupted()
            self.written += 1
            super().write_line(handle, data, index)

    with observing_saves(_Interrupting()):
        yield


@contextmanager
def interrupt_on_act(matches: Callable[[dict[str, Any]], bool], error: BaseException) -> Iterator[None]:
    """Stop a batch, raising ``error``, before it writes the first act line ``matches`` accepts."""

    class _Matching(_Passing):
        def write_line(self, handle: IO[bytes], data: bytes, index: int) -> None:
            if matches(json.loads(data)):
                raise error
            super().write_line(handle, data, index)

    with observing_saves(_Matching()):
        yield


@contextmanager
def interrupt_before_commit(error: BaseException | None = None) -> Iterator[None]:
    """Stop a batch after its pending file is written, before it replaces the log."""

    class _Stopping(_Passing):
        def before_commit(self) -> None:
            raise error if error is not None else Interrupted()

    with observing_saves(_Stopping()):
        yield


@contextmanager
def interrupt_after_commit(error: BaseException | None = None) -> Iterator[None]:
    """Stop a batch after it has replaced the log, before its caller hears back."""

    class _Stopping(_Passing):
        def after_commit(self) -> None:
            raise error if error is not None else Interrupted()

    with observing_saves(_Stopping()):
        yield


@contextmanager
def before_first_line(action: Callable[[], None]) -> Iterator[None]:
    """Run ``action`` once, as the first batch inside this block starts writing."""

    class _Once(_Passing):
        done = False

        def write_line(self, handle: IO[bytes], data: bytes, index: int) -> None:
            if not self.done:
                self.done = True
                action()
            super().write_line(handle, data, index)

    with observing_saves(_Once()):
        yield


@contextmanager
def recording_saves(*, refuse_single_appends: bool = False) -> Iterator[list[tuple[str, list[dict[str, Any]]]]]:
    """Record each save as ``(kind, acts)``; optionally refuse every single ``append``."""
    saves: list[tuple[str, list[dict[str, Any]]]] = []

    class _Recording(_Passing):
        def on_save(self, kind: str, acts: Sequence[dict[str, Any]]) -> None:
            if refuse_single_appends and kind == "append":
                raise AssertionError(f"the save appended a single act: {acts[0]['kind']}")
            saves.append((kind, [dict(act) for act in acts]))
            super().on_save(kind, acts)

    with observing_saves(_Recording()):
        yield saves
