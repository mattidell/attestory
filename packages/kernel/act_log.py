"""The act log: the workspace's sole authoritative store.

Per ADR-0002: one append-only JSON Lines file per workspace. Each line
is a complete, schema-versioned act envelope; a line is committed only
when newline-terminated. An interrupted write therefore leaves a valid
shorter log plus a quarantined partial tail — the workspace is
incomplete, never wrong (Article 6). A malformed line anywhere but the
tail is a misstatement of history and is an error, never repaired
(Article 9).

A revision is a position in the act sequence (Ontology §1, Revision):
revision N is the state after the first N acts, and the act at index k
commits against revision k.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Iterator, Sequence

from packages.kernel.canonical import canonical_json
from packages.kernel.findings import (
    FindingModelError,
    FindingState,
    _CurrentLatticeHolder,
    _apply_project_act,
    companion_registry_for_package,
    companion_registry_in_force,
    apply_act,
    declares_new_write_invariants,
    enforce_new_write_invariants,
    initial_state,
    member_restoration_is_on_removal_lineage,
    new_write_invariants_may_apply,
    package_in_force,
    project,
)
from packages.kernel.horizons import HorizonModelError
from packages.kernel.schema_registry import SchemaRegistry

ACT_ENVELOPE_SCHEMA = "act.v1"
ACT_LOG_FILENAME = "acts.jsonl"
# ``append_batch`` writes a whole save here, then renames it over the log.
PENDING_SUFFIX = ".pending"

LIFECYCLE_ACT_KINDS = frozenset({"horizon-genesis", "member-transition", "family-handover"})


class SaveObserver:
    """Sees every save before it writes; the default does nothing.

    The seam for tests that stop a save part way (a crash, a torn line, another
    writer). Production never installs one. Install with :func:`observing_saves`.
    """

    def on_save(self, kind: str, acts: Sequence[dict[str, Any]]) -> None:
        """Called when ``append`` (``kind`` "append") or ``append_batch`` ("batch") starts."""

    def before_new_write_check(self) -> None:
        """Called after projecting the prefix, immediately before the new-write check."""

    def write_line(self, handle: IO[bytes], line: bytes, index: int) -> None:
        """Write the ``index``-th act line of a batch to its pending file."""
        handle.write(line)

    def before_commit(self) -> None:
        """Called just before a batch's fsynced pending file is renamed over the log."""

    def after_commit(self) -> None:
        """Called just after that rename, before the caller learns the save succeeded."""


_observer = SaveObserver()


def current_save_observer() -> SaveObserver:
    """The observer installed now, so a new one can pass calls on to it."""
    return _observer


@contextmanager
def observing_saves(observer: SaveObserver) -> Iterator[SaveObserver]:
    """Install an observer for every act log in this process within the scope."""
    global _observer
    previous, _observer = _observer, observer
    try:
        yield observer
    finally:
        _observer = previous


def _enforce_second_genesis_rule(finding_state: Any, payload: dict[str, Any]) -> None:
    family_id = payload["family"]["id"]
    scope_tuple = tuple(sorted(payload["scope"].items()))
    for key in finding_state.horizon_state.current_by_chain:
        if key[0] == family_id and key[2] == scope_tuple:
            raise HorizonModelError("active chain already exists in scope")


class _SaveFold:
    """One save's fold of the committed prefix plus the acts staged before it.

    ``through`` applies only acts not yet folded, using ``project``'s applier
    and one lattice holder. Callers ask for a projection only when the act
    being admitted is checked. The sequence must extend the one already
    applied, so an unchecked act that fails during folding is still refused
    at that later request and not before it.
    """

    def __init__(self, registry: SchemaRegistry) -> None:
        self._base = registry
        self._registry = registry
        self._scoped = bool(
            getattr(registry, "package_companion_declarations", None)
        ) and not getattr(registry, "companion_scope_fixed", False)
        self._package: tuple[str, str] | None = None
        self._scanned = 0
        if self._scoped:
            self._registry = companion_registry_for_package(registry, None)
        self._state = initial_state()
        self._holder = _CurrentLatticeHolder()
        self._count = 0

    def through(self, acts: Sequence[dict[str, Any]]) -> FindingState:
        assert self._count <= len(acts)
        self._follow_package_in_force(acts)
        while self._count < len(acts):
            self._state = _apply_project_act(
                self._state, acts[self._count], self._registry, self._holder
            )
            self._count += 1
        return self._state

    @property
    def registry(self) -> SchemaRegistry:
        """The registry the fold applies acts with: the package in force's maps."""
        return self._registry

    def _follow_package_in_force(self, acts: Sequence[dict[str, Any]]) -> None:
        # ADR-0082: ``project`` folds every act under the maps of the prefix's
        # package in force. Only an adoption act can change that package; when
        # one does, the fold restarts under the new maps so it stays equal to
        # ``project`` of the same prefix.
        if not self._scoped:
            return
        fresh = acts[self._scanned :]
        self._scanned = len(acts)
        if not any(act.get("kind") == "package-adoption" for act in fresh):
            return
        package = package_in_force(acts)
        if package == self._package:
            return
        self._package = package
        self._registry = companion_registry_for_package(self._base, package)
        self._state = initial_state()
        self._holder = _CurrentLatticeHolder()
        self._count = 0



class ActLogError(Exception):
    """A rejected append: stale revision, invalid act, duplicate id."""


class ActLogCorruption(Exception):
    """The log misstates history: a malformed line before the tail."""


@dataclass(frozen=True)
class LogContents:
    """Committed acts plus any quarantined, uncommitted partial tail."""

    acts: tuple[dict[str, Any], ...]
    incomplete_tail: str | None

    @property
    def revision(self) -> int:
        return len(self.acts)


def _payload_schema_id(kind: str, payload: dict[str, Any] | None = None) -> str:
    """The published payload schema for an act kind: ``act-<kind>.v1``."""
    return f"act-{kind}.v1"


class ActLog:
    """Append-only act log for one workspace directory."""

    def __init__(
        self,
        workspace_dir: Path,
        registry: SchemaRegistry,
        *,
        read_only: bool = False,
        undeclared_test_log: bool = False,
    ) -> None:
        """Open one workspace's act log.

        ADR 0077 Part 5, acceptance condition: a writable log is built only
        over a registry that carries a well-formed new-write declaration
        (``scoped_supersession_declarations``, installed by a domain loader),
        so the new-write step in ``append`` cannot be skipped by registry
        choice. Any other registry fails here, loudly. Two explicit
        exceptions: ``read_only=True`` opens a log that refuses every
        ``append``; ``undeclared_test_log=True`` is for tests only and is
        never used under ``packages/``.
        """
        self._path = workspace_dir / ACT_LOG_FILENAME
        self._registry = registry
        self._read_only = read_only
        self._requires_declaration = not (read_only or undeclared_test_log)
        self._check_declaration()

    def _check_declaration(self) -> None:
        if self._requires_declaration and not declares_new_write_invariants(self._registry):
            raise ActLogError(
                "registry carries no well-formed new-write declaration "
                "(scoped_supersession_declarations); a writable ActLog requires one "
                "(ADR 0077 Part 5); open it read_only=True to read"
            )

    @property
    def path(self) -> Path:
        return self._path

    @property
    def registry(self) -> SchemaRegistry:
        return self._registry

    def read(self) -> LogContents:
        """Read committed acts; quarantine an uncommitted partial tail.

        The commit marker is the terminating newline. A trailing chunk
        without one — whether or not it happens to parse — was never
        committed and is returned for visibility, never as an act.
        """
        if not self._path.exists():
            return LogContents(acts=(), incomplete_tail=None)
        return self._contents_of(self._path.read_bytes())

    def _contents_of(self, raw: bytes) -> LogContents:
        acts: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        lines = raw.split(b"\n")
        tail = lines[-1]  # b"" when the final line was newline-terminated
        for index, line in enumerate(lines[:-1]):
            act = self._parse_committed_line(index, line)
            if act["committed_against"] != index:
                raise ActLogCorruption(
                    f"act at index {index} commits against revision "
                    f"{act['committed_against']}"
                )
            if act["act_id"] in seen_ids:
                raise ActLogCorruption(f"duplicate act_id: {act['act_id']}")
            seen_ids.add(act["act_id"])
            acts.append(act)
        incomplete_tail = tail.decode("utf-8", errors="replace") if tail else None
        return LogContents(acts=tuple(acts), incomplete_tail=incomplete_tail)

    def _parse_committed_line(self, index: int, line: bytes) -> dict[str, Any]:
        try:
            act: dict[str, Any] = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ActLogCorruption(
                f"malformed committed line at index {index}: {exc}"
            ) from exc
        self._registry.validate(ACT_ENVELOPE_SCHEMA, act)
        self._registry.validate(_payload_schema_id(act["kind"], act["payload"]), act["payload"])
        return act

    def append(self, act: dict[str, Any], expected_revision: int) -> int:
        """Commit one complete act against an expected revision.

        Returns the new revision. Validation precedes the write; the
        write is a single newline-terminated line, flushed and fsynced,
        so interruption can only lose the act, never corrupt history.

        ADR 0077 Part 5: after the envelope, payload and revision checks and
        before the write, the new-write step runs on the projection of the
        acts already in the log. A refusal raises ``FindingModelError`` and
        writes nothing. ``read`` and ``project`` never run the step.
        """
        if self._read_only:
            raise ActLogError("read-only act log: append is refused")
        _observer.on_save("append", (act,))
        # The registry is mutable; a declaration removed after construction
        # must not let a write skip the step.
        self._check_declaration()
        self._registry.validate(ACT_ENVELOPE_SCHEMA, act)
        self._registry.validate(_payload_schema_id(act["kind"], act["payload"]), act["payload"])
        contents = self.read()
        current = contents.revision
        if expected_revision != current:
            raise ActLogError(
                f"stale revision: expected {expected_revision}, workspace is at {current}"
            )
        if act["committed_against"] != current:
            raise ActLogError(
                f"act commits against revision {act['committed_against']}, "
                f"workspace is at {current}"
            )
        if any(existing["act_id"] == act["act_id"] for existing in contents.acts):
            raise ActLogError(f"duplicate act_id: {act['act_id']}")
        # One act, one projection. No fold is kept for a later call.
        self._check_act_against_prefix(contents.acts, act, None)
        line = canonical_json(act)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("ab") as handle:
            handle.write(line.encode("utf-8") + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        return current + 1

    def append_batch(self, acts: Sequence[dict[str, Any]], expected_revision: int) -> int:
        """Commit several acts as one save: all of them, or none.

        Every act is validated, its revision and identity checked, and the
        ADR 0077 Part 5 new-write step run against the acts staged before it,
        before anything is written. A refusal of any act writes nothing.
        Inside this call, a checked act reuses the prefix already folded for
        an earlier checked act. The fold is not kept after the call returns.
        An unchecked act is folded only when a later checked act in this call
        asks for that prefix.

        The write is the committed log plus the new lines in a pending file
        beside it, fsynced, then renamed over the log. An interruption before
        the rename leaves the log byte for byte as it was; after it, the whole
        save is committed. The committed prefix is copied unchanged, so the log
        only grows. A log with an uncommitted partial tail is refused, never
        written onto. A log that changed while the save was being written is
        refused and left as the other writer left it.
        """
        if self._read_only:
            raise ActLogError("read-only act log: append is refused")
        _observer.on_save("batch", acts)
        self._check_declaration()
        if not acts:
            raise ActLogError("a batch with no acts is refused")
        for act in acts:
            self._registry.validate(ACT_ENVELOPE_SCHEMA, act)
            self._registry.validate(_payload_schema_id(act["kind"], act["payload"]), act["payload"])
        raw = self._path.read_bytes() if self._path.exists() else b""
        contents = self._contents_of(raw)
        if contents.incomplete_tail is not None:
            raise ActLogError(
                "act log has an uncommitted partial tail; a batch is not written onto it"
            )
        current = contents.revision
        if expected_revision != current:
            raise ActLogError(
                f"stale revision: expected {expected_revision}, workspace is at {current}"
            )
        staged = list(contents.acts)
        known = {existing["act_id"] for existing in staged}
        fold = _SaveFold(self._registry)
        for act in acts:
            if act["committed_against"] != len(staged):
                raise ActLogError(
                    f"act commits against revision {act['committed_against']}, "
                    f"batch position is revision {len(staged)}"
                )
            if act["act_id"] in known:
                raise ActLogError(f"duplicate act_id: {act['act_id']}")
            self._check_act_against_prefix(staged, act, fold)
            known.add(act["act_id"])
            staged.append(act)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        pending = self._path.with_name(self._path.name + PENDING_SUFFIX)
        with pending.open("wb") as handle:
            handle.write(raw)
            for index, act in enumerate(acts):
                line = canonical_json(act).encode("utf-8")
                _observer.write_line(handle, line + b"\n", index)
            handle.flush()
            os.fsync(handle.fileno())
        # Single writer per workspace (ADR-0002). Another writer that committed
        # while this save was written is not overwritten.
        on_disk = self._path.stat().st_size if self._path.exists() else 0
        if on_disk != len(raw):
            pending.unlink()
            raise ActLogError("stale revision: the act log changed during the save; nothing was written")
        _observer.before_commit()
        os.replace(pending, self._path)
        _observer.after_commit()
        _fsync_directory(self._path.parent)
        return current + len(acts)

    def _check_act_against_prefix(
        self,
        prefix: Sequence[dict[str, Any]],
        act: dict[str, Any],
        fold: _SaveFold | None,
    ) -> None:
        """Run the new-write and lifecycle checks for ``act`` against ``prefix``.

        ``fold`` is this batch's incremental projection. ``None`` projects the
        prefix from scratch, which is what a single ``append`` does.
        """
        proj: FindingState | None = None
        if new_write_invariants_may_apply(act, self._registry):
            proj = self._projection(prefix, fold)
            _observer.before_new_write_check()
            enforce_new_write_invariants(proj, act, self._registry)
        if act["kind"] in LIFECYCLE_ACT_KINDS:
            if proj is None:
                proj = self._projection(prefix, fold)
            if act["kind"] == "horizon-genesis":
                _enforce_second_genesis_rule(proj, act["payload"])
            if act["kind"] == "member-transition" and not member_restoration_is_on_removal_lineage(
                proj, act["payload"]
            ):
                raise FindingModelError(
                    "restored member transition must descend from its recorded removal horizon"
                )
            registry = (
                companion_registry_in_force(prefix, self._registry)
                if fold is None
                else fold.registry
            )
            apply_act(proj, act, registry)
        if act["kind"] == "package-adoption" and getattr(
            self._registry, "package_companion_declarations", None
        ):
            # ADR-0082: adopting a package changes which companion maps govern
            # every statement already in the log. Refuse an adoption under
            # which the log would no longer project, rather than write a log
            # that cannot be run.
            project((*prefix, act), self._registry)

    def _projection(
        self,
        prefix: Sequence[dict[str, Any]],
        fold: _SaveFold | None,
    ) -> FindingState:
        if fold is None:
            return project(tuple(prefix), self._registry)
        return fold.through(prefix)


def _fsync_directory(directory: Path) -> None:
    """Make a rename in ``directory`` durable where the platform allows it."""
    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)
