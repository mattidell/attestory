"""Production package resolver: one authority chain, or a typed refusal (ADR-0033).

The resolver never trusts a caller-provided package id, path, catalog, or fixture
``adoption_pin``. Authority flows one way (ADR-0033 Decisions 1-3):

    current user adoption -> verified release -> verified registry bytes
    -> verified package instance -> verified exclusive member graph
    -> hard ``validation.ok == True`` -> resolved graph

Any break refuses fail-closed with a typed :class:`Refusal` — refusals are return
values, never exceptions-as-control-flow. This module is import-fenced from the
raw evaluator (``runner.run`` / ``runners.derive``): it produces a resolved member
graph for the live entrypoint to marshal and run, and never hand-assembles an
``InputFinding``. It is a strict superset of the fixture path's guarantees: same
validator, more mandatory verification, and a hard gate the fixture path skips.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Final, Iterator, Mapping, Sequence, final

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import (
    PackageIntegrityError,
    PackageValidation,
    citizen_checksum,
    load_published_citizen_checksums,
    load_published_package_checksums,
    package_instance_checksum,
    validate_package,
    verify_published_package,
)
from packages.kernel.schema_registry import SchemaValidationError

ADOPTION_SCHEMA = "act-package-adoption.v1"
RELEASE_SCHEMA = "release-registry.v1"


@final
@dataclass(frozen=True)
class Refusal:
    """A typed, fail-closed resolution refusal. Never an authorization."""

    reason: str
    detail: str
    issues: tuple[dict[str, str], ...] = ()

    @property
    def ok(self) -> bool:
        return False


@final
@dataclass(frozen=True)
class ResolvedGraph:
    """An exclusive, verified member graph cleared by the hard gate."""

    package: dict[str, Any]
    resolved_members: tuple[dict[str, Any], ...]
    adoption_act_id: str
    release_id: str

    @property
    def ok(self) -> bool:
        return True


@final
@dataclass(frozen=True)
class PublicationSurface:
    """The immutable publication surface the resolver reads bytes from.

    ``release_dir`` holds ``release-registry.v1`` documents named
    ``<id>.<version>.json``; ``package_registry_path`` is the exact registry
    document a release attests; ``member_dir`` holds candidate citizen and
    package bodies. Bytes are read and verified — never trusted by location.
    """

    release_dir: Path
    package_registry_path: Path
    member_dir: Path


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Validation memo (Track 1, rust-kernel-experiment). ``validate_package`` is a
# pure function of the package body, the member bodies, the published member
# checksums, the schema documents and its own code. A replay validates the same
# package bytes twice (the Social Security handover, then the run), so the
# verdict is kept per process, keyed on content: a SHA-256 of the canonical
# package bytes, the exact (id, version, checksum) of every member, the
# (id, version, checksum) of every member body actually in the corpus handed
# to the validator (computed from the bodies, so a corpus that disagrees with
# the registry checksums misses rather than hits), a SHA-256 of
# every schema document in the registry, and the validator's code object (so
# a swapped validator never hits). Any changed byte changes the key. The corpus
# checksums are the member cache's (validation-checksum-reuse) when the corpus
# was just copied from cache entries by ``_resolve_member_corpus``: each is the
# canonical checksum of the private parse the body was copied from, which is
# keyed on the SHA-256 of the bytes read and never reachable outside this
# module, so it is the checksum of the body. Any other corpus body is
# checksummed here, as before. It lives
# in this module's globals for the life of the process and keeps the last
# ``_VALIDATION_MEMO_LIMIT`` keys; ``clear_validation_memo`` empties it. A hit
# returns a deep copy, so callers never share mutable members.
_VALIDATION_MEMO_LIMIT = 4
_VALIDATION_MEMO: "OrderedDict[tuple[Any, ...], PackageValidation]" = OrderedDict()


def clear_validation_memo() -> None:
    """Forget every memoized validation verdict."""
    _VALIDATION_MEMO.clear()


def _validation_memo_key(
    package: Mapping[str, Any],
    corpus: Mapping[tuple[str, str], dict[str, Any]],
    citizen_checksums: Mapping[tuple[str, str], str],
    schemas: DerivationSchemas,
    corpus_checksums: Mapping[tuple[str, str], str] | None = None,
    *,
    validator: Callable[..., PackageValidation] = validate_package,
) -> tuple[Any, ...]:
    known = corpus_checksums or {}
    package_digest = hashlib.sha256(
        json.dumps(package, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    members = tuple(
        (pin["id"], pin["version"], citizen_checksums.get((pin["id"], pin["version"])))
        for pin in package.get("members", [])
    )
    corpus_digest = tuple(
        sorted(
            (ident, version, known.get((ident, version)) or citizen_checksum(body))
            for (ident, version), body in corpus.items()
        )
    )
    schema_digest = hashlib.sha256(
        json.dumps([[sid, schemas.get(sid)] for sid in schemas.schema_ids()],
                   sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return (validator.__code__, package_digest, members, corpus_digest, schema_digest)


def _validate_once(
    package: dict[str, Any],
    corpus: dict[tuple[str, str], dict[str, Any]],
    schemas: DerivationSchemas,
    citizen_checksums: Mapping[tuple[str, str], str],
    corpus_checksums: Mapping[tuple[str, str], str] | None = None,
    *,
    validator: Callable[..., PackageValidation] = validate_package,
) -> PackageValidation:
    """``validator`` (``validate_package``), computed once per identical package bytes.

    ``corpus_checksums`` is only ever the mapping ``_resolve_member_corpus``
    returns beside the corpus it just copied (see the memo comment above).
    ``validator`` is a test seam: production never passes it, and the memo
    keys on the validator's code so another validator never hits this one's entry.
    """

    def validate() -> PackageValidation:
        if corpus_checksums is None:
            return validator(package, corpus, schemas, citizen_checksums)
        return validator(package, corpus, schemas, citizen_checksums, corpus_checksums=corpus_checksums)

    try:
        key = _validation_memo_key(
            package, corpus, citizen_checksums, schemas, corpus_checksums, validator=validator,
        )
    except (TypeError, ValueError, KeyError):
        return validate()
    cached = _VALIDATION_MEMO.get(key)
    if cached is not None:
        _VALIDATION_MEMO.move_to_end(key)
        return copy.deepcopy(cached)
    validation = validate()
    _VALIDATION_MEMO[key] = copy.deepcopy(validation)
    while len(_VALIDATION_MEMO) > _VALIDATION_MEMO_LIMIT:
        _VALIDATION_MEMO.popitem(last=False)
    return validation


# Member-file cache (member-reads-once). A replay lists the publication
# surface's member directory several times (two resolutions, two callers
# each), and every listing parsed and canonically checksummed every file. The
# cache is keyed on the bytes this call read, never on a path, size or
# modification time: ``_member_candidates`` reads each file, hashes those
# bytes, and reuses the parse and the canonical checksum only for an entry of
# the same SHA-256. A file edited between calls therefore re-parses, and a
# cache hit can only serve a parse of bytes it has just seen. Entries are
# shared and never handed out: callers get a read-only view for inspection
# (scalars as they are, any nested object or array as a private copy, so no
# caller can reach the shared parse) and a private copy (``body()``) for
# anything they keep. The shared parse is therefore only ever what
# ``json.loads`` returned for the bytes keyed, and its canonical checksum is
# a function of those bytes: validation reuses it for the bodies
# ``_resolve_member_corpus`` copies (validation-checksum-reuse). The cache
# lives in this module for the life of the process, keeps the last
# ``_MEMBER_CACHE_LIMIT`` distinct contents (about twice the published
# member corpus, which must fit or a sequential scan thrashes), and
# ``clear_member_cache`` empties it.
_MEMBER_CACHE_LIMIT = 4096
_MEMBER_CACHE: "OrderedDict[str, _MemberEntry]" = OrderedDict()


def clear_member_cache() -> None:
    """Forget every cached member-file parse and checksum."""
    _MEMBER_CACHE.clear()


def _copy_json(value: Any) -> Any:
    """A private deep copy of a parsed JSON value (dict, list, scalars only)."""
    kind = type(value)
    if kind is dict:
        return _copy_json_object(value)
    if kind is list:
        return _copy_json_array(value)
    return value


def _copy_json_object(value: dict[str, object]) -> dict[str, object]:
    copied: dict[str, object] = {}
    for key, item in value.items():
        if type(item) is dict:
            copied[key] = _copy_json_object(item)
        elif type(item) is list:
            copied[key] = _copy_json_array(item)
        else:
            copied[key] = item
    return copied


def _copy_json_array(value: list[object]) -> list[object]:
    copied: list[object] = []
    for item in value:
        if type(item) is dict:
            copied.append(_copy_json_object(item))
        elif type(item) is list:
            copied.append(_copy_json_array(item))
        else:
            copied.append(item)
    return copied


_JSON_SCALARS: Final = (str, int, float, bool, type(None))


@final
class _MemberView(Mapping[str, Any]):
    """A read-only view of a shared parse that never hands out a shared object.

    Scalars are returned as they are (they are immutable); a nested object or
    array is returned as a private copy, so mutating it cannot reach the
    shared parse, its cached checksum, or any later caller.
    """

    __slots__ = ("_body",)

    def __init__(self, body: dict[str, Any]) -> None:
        self._body = body

    def __getitem__(self, key: str) -> Any:
        value = self._body[key]
        return value if type(value) in _JSON_SCALARS else _copy_json(value)

    def get(self, key: str, default: Any = None) -> Any:
        if key not in self._body:
            return default
        return self[key]

    def __iter__(self) -> Iterator[str]:
        return iter(tuple(self._body))

    def __len__(self) -> int:
        return len(self._body)

    def __contains__(self, key: object) -> bool:
        return key in self._body


@final
class _MemberEntry:
    """One distinct file content: its parse and (lazily) its canonical checksum.

    ``_body`` is the parse of the keyed bytes and is never handed out (only
    ``_MemberView`` reads and ``body()`` copies), so ``checksum()`` stands for
    exactly those bytes.
    """

    __slots__ = ("_body", "view", "_checksum")

    def __init__(self, body: dict[str, Any]) -> None:
        self._body = body
        self.view: Mapping[str, Any] = _MemberView(body)
        self._checksum: str | None = None

    def checksum(self) -> str:
        if self._checksum is None:
            self._checksum = citizen_checksum(self._body)
        return self._checksum

    def body(self) -> dict[str, Any]:
        return _copy_json(self._body)  # type: ignore[no-any-return]


@final
@dataclass(frozen=True)
class MemberCandidate:
    """A parseable object file on a surface.

    ``view`` is a read-only mapping over a parse shared with other callers;
    read scalar fields from it (nested values come back as private copies).
    ``body()`` returns a private copy a caller may keep or mutate.
    ``checksum()`` is the canonical citizen checksum of the bytes read.
    """

    _entry: _MemberEntry

    @property
    def view(self) -> Mapping[str, Any]:
        return self._entry.view

    def checksum(self) -> str:
        return self._entry.checksum()

    def body(self) -> dict[str, Any]:
        return self._entry.body()


def _read_member(path: Path, cache_limit: int = _MEMBER_CACHE_LIMIT) -> _MemberEntry:
    """Parse ``path`` (strict UTF-8, one JSON object), reusing a parse of identical bytes."""
    raw = path.read_bytes()
    key = hashlib.sha256(raw).hexdigest()
    entry = _MEMBER_CACHE.get(key)
    if entry is not None:
        _MEMBER_CACHE.move_to_end(key)
        return entry
    loaded = json.loads(raw.decode("utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError("JSON document must be an object")
    entry = _MemberEntry(loaded)
    _MEMBER_CACHE[key] = entry
    while len(_MEMBER_CACHE) > cache_limit:
        _MEMBER_CACHE.popitem(last=False)
    return entry


def _member_candidates(
    directory: Path, *, cache_limit: int = _MEMBER_CACHE_LIMIT,
) -> tuple[MemberCandidate, ...]:
    """Parseable object candidates in a deterministic order, parsed once per content.

    A publication surface is allowed to have unrelated or malformed co-located
    files.  They cannot become authority merely by being present, so callers
    select only checksum-verified candidates from this neutral inventory.
    """
    try:
        paths = sorted(directory.rglob("*.json"))
    except OSError:
        return ()
    candidates: list[MemberCandidate] = []
    for path in paths:
        try:
            candidates.append(MemberCandidate(_read_member(path, cache_limit)))
        except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError):
            continue
    return tuple(candidates)


def _json_candidates(directory: Path) -> tuple[dict[str, Any], ...]:
    """The candidates as private, freely mutable bodies (the uncached contract)."""
    return tuple(candidate.body() for candidate in _member_candidates(directory))


# --- Decision 1: release-rooted, current-user adoption ----------------------


def _well_formed_adoption(
    act: Mapping[str, Any], schemas: DerivationSchemas, *, expected_kind: str = "package-adoption"
) -> bool:
    if act.get("schema") != "act.v1" or act.get("kind") != expected_kind:
        return False
    payload = act.get("payload")
    if not isinstance(payload, Mapping):
        return False
    try:
        schemas.validate("act.v1", dict(act))
        schemas.validate(ADOPTION_SCHEMA, dict(payload))
    except Exception:
        return False
    return True


def select_current_adoption(
    adoption_acts: Sequence[Mapping[str, Any]],
    *,
    run_scope: Mapping[str, str],
    scope_user: str,
    workspace_revision: int,
    schemas: DerivationSchemas,
    expected_kind: str = "package-adoption",
) -> Mapping[str, Any] | Refusal:
    """Select exactly one current adoption by the sole user in scope (Decision 1).

    Considers only well-formed ``act-package-adoption.v1`` acts by ``scope_user``
    whose payload scope equals ``run_scope`` and that were committed at or before
    the fixed ``workspace_revision``. Applies supersession, then requires a unique
    maximum ``revision``. Zero candidates or a tie refuses. A non-user act, a
    stale (superseded) act, or a caller argument never selects authority.

    ``expected_kind`` reuses this same selection algorithm and payload schema
    for a distinct act kind (the Track 1 surface artifact's ``surface-
    adoption``, see ``surface_resolver.py``) without commingling its
    candidates, revisions, or supersession chain with ordinary package
    adoptions that happen to share a scope.
    """
    candidates: dict[str, Mapping[str, Any]] = {}
    for act in adoption_acts:
        if not _well_formed_adoption(act, schemas, expected_kind=expected_kind):
            continue
        if act.get("actor") != scope_user:
            continue  # a non-user act never selects authority
        committed = act.get("committed_against")
        if isinstance(committed, int) and committed > workspace_revision:
            continue  # not yet current at this fixed workspace revision
        payload = act["payload"]
        if dict(payload.get("scope", {})) != dict(run_scope):
            continue
        act_id = str(act.get("act_id"))
        prior = candidates.get(act_id)
        if prior is not None and prior != act:
            return Refusal("ADOPTION_AMBIGUOUS", f"conflicting bodies for adoption act {act_id}")
        candidates[act_id] = act

    superseded: set[str] = set()
    for act_id, act in candidates.items():
        ref = act["payload"].get("supersedes")
        if ref is None:
            continue
        if ref not in candidates:
            # A fixed-revision projection may contain only the current act;
            # its predecessor remains historical state outside this resolver's
            # candidate projection.  It cannot be made current by this absent
            # reference, but neither may absence erase an otherwise valid act.
            continue
        if int(act["payload"]["revision"]) <= int(candidates[ref]["payload"]["revision"]):
            return Refusal(
                "ADOPTION_SUPERSESSION_INVALID",
                f"adoption {act_id} does not advance superseded adoption {ref}",
            )
        superseded.add(ref)

    live = [act for act_id, act in candidates.items() if act_id not in superseded]
    if not live:
        return Refusal("ADOPTION_NONE_CURRENT", "no current user adoption in scope")

    max_revision = max(int(act["payload"]["revision"]) for act in live)
    top = [act for act in live if int(act["payload"]["revision"]) == max_revision]
    if len(top) != 1:
        return Refusal(
            "ADOPTION_AMBIGUOUS",
            f"{len(top)} current adoptions tie at revision {max_revision}",
        )
    return top[0]


def resolve_adopted_surface(
    adoption_acts: Sequence[Mapping[str, Any]],
    *,
    run_scope: Mapping[str, str],
    scope_user: str,
    workspace_revision: int,
    release_dir: Path,
    member_dir: Path,
    schemas: DerivationSchemas | None = None,
) -> PublicationSurface | Refusal:
    """Choose the publication surface the workspace's current adoption names.

    Selects the current adoption (:func:`select_current_adoption`), finds in
    ``release_dir`` the release whose id, version and byte checksum equal the
    adoption's release pin, then finds in ``member_dir`` the
    ``published-packages*.json`` whose sha256 equals that release's
    ``package_registry_sha256``. No filename is derived from a version.

    This only chooses which registry to offer; :func:`resolve_production_package`
    still verifies every byte, so a wrong choice refuses rather than miscalculates.
    Refuses with the selection's own reason (no adoption, ambiguity),
    ``RELEASE_ABSENT_OR_MISMATCH`` or ``REGISTRY_ABSENT``.
    """
    selected = select_current_adoption(
        adoption_acts,
        run_scope=run_scope,
        scope_user=scope_user,
        workspace_revision=workspace_revision,
        schemas=schemas or DerivationSchemas(),
    )
    if isinstance(selected, Refusal):
        return selected
    pin = selected["payload"]["release"]
    attested: set[str] = set()
    try:
        release_paths = sorted(release_dir.rglob("*.json"))
    except OSError:
        release_paths = []
    for path in release_paths:
        try:
            raw = path.read_bytes()
            candidate = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if (
            isinstance(candidate, dict)
            and candidate.get("id") == pin["id"]
            and candidate.get("version") == pin["version"]
            and _sha256_bytes(raw) == str(pin["checksum"])
            and isinstance(candidate.get("package_registry_sha256"), str)
        ):
            attested.add(candidate["package_registry_sha256"])
    if not attested:
        return Refusal(
            "RELEASE_ABSENT_OR_MISMATCH",
            f"no verified release {pin['id']}@{pin['version']} on surface",
        )
    if len(attested) > 1:
        return Refusal("RELEASE_AMBIGUOUS", "multiple distinct release bodies share the pinned identity")
    (registry_sha,) = attested
    try:
        registry_paths = sorted(member_dir.glob("published-packages*.json"))
    except OSError:
        registry_paths = []
    for path in registry_paths:
        try:
            if _sha256_bytes(path.read_bytes()) == registry_sha:
                return PublicationSurface(release_dir, path, member_dir)
        except OSError:
            continue
    return Refusal("REGISTRY_ABSENT", "no registry on the member directory matches the release attestation")


# --- Decision 2: verify release bytes before registry authenticates supply ---


def _verify_release_and_registry(
    adoption_payload: Mapping[str, Any],
    surface: PublicationSurface,
    schemas: DerivationSchemas,
) -> tuple[dict[str, Any], Path] | Refusal:
    release_pin = adoption_payload["release"]
    # Never turn an adoption's id/version strings into a filesystem path.  The
    # release is selected from the immutable surface by its declared identity
    # and its adoption-pinned bytes, so a crafted id cannot escape that surface.
    matching: dict[str, dict[str, Any]] = {}
    try:
        release_paths = sorted(surface.release_dir.rglob("*.json"))
    except OSError:
        release_paths = []
    for path in release_paths:
        try:
            raw = path.read_bytes()
            candidate = json.loads(raw.decode("utf-8"))
            if not isinstance(candidate, dict):
                continue
            if candidate.get("id") != release_pin["id"] or candidate.get("version") != release_pin["version"]:
                continue
            schemas.validate(RELEASE_SCHEMA, candidate)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, SchemaValidationError, ValueError):
            continue
        matching[_sha256_bytes(raw)] = candidate
    release = matching.get(str(release_pin["checksum"]))
    if release is None:
        return Refusal(
            "RELEASE_ABSENT_OR_MISMATCH",
            f"no verified release {release_pin['id']}@{release_pin['version']} on surface",
        )
    if len(matching) > 1:
        return Refusal("RELEASE_AMBIGUOUS", "multiple distinct release bodies share the pinned identity")

    try:
        registry_bytes = surface.package_registry_path.read_bytes()
    except OSError as exc:
        return Refusal("REGISTRY_ABSENT", str(exc))
    if _sha256_bytes(registry_bytes) != release.get("package_registry_sha256"):
        # replaced registry bytes under an honest release
        return Refusal("REGISTRY_CHECKSUM_MISMATCH", "registry bytes do not match the release attestation")
    return release, surface.package_registry_path


# --- Decision 3: exclusive, verified member graph or refuse -----------------


def _resolve_member_corpus(
    package: Mapping[str, Any],
    surface: PublicationSurface,
    citizen_checksums: Mapping[tuple[str, str], str],
) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[tuple[str, str], str]] | Refusal:
    """Walk exact member pins; admit only checksum-verified bodies (Decision 3).

    For each pinned (id, version) the resolver gathers every candidate body on
    the surface, computes its canonical checksum, and admits only a body whose
    checksum equals the registry-verified expected digest. Byte-identical
    duplicates collapse; two distinct bodies for one key refuse. Filesystem and
    glob order never affect admission (candidates are matched by digest, not
    order). Co-located unpinned files are never candidates for any key.

    Returns the corpus and, beside it, the canonical checksum of each body:
    the member cache's checksum of the bytes the body was just copied from.
    The caller hands both straight to validation and nothing else.
    """
    # Index candidate bodies by (id, version) -> set of distinct canonical checksums.
    by_key: dict[tuple[str, str], dict[str, MemberCandidate]] = {}
    for candidate in _member_candidates(surface.member_dir):
        cid = candidate.view.get("id")
        if not isinstance(cid, str):
            continue
        key = (cid, str(candidate.view.get("version", "v1")))
        by_key.setdefault(key, {})[candidate.checksum()] = candidate

    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    checksums: dict[tuple[str, str], str] = {}
    for pin in package.get("members", []):
        key = (pin["id"], pin["version"])
        expected = citizen_checksums.get(key)
        if expected is None:
            return Refusal("MEMBER_UNPUBLISHED", f"member {key[0]}@{key[1]} not in verified registry")
        matches = [found for digest, found in by_key.get(key, {}).items() if digest == expected]
        if not matches:
            return Refusal("MEMBER_ABSENT_OR_MISMATCH", f"no verified body for member {key[0]}@{key[1]}")
        if len(matches) > 1:  # pragma: no cover - identical digests dedupe in the dict
            return Refusal("MEMBER_AMBIGUOUS", f"ambiguous verified bodies for member {key[0]}@{key[1]}")
        corpus[key] = matches[0].body()
        checksums[key] = matches[0].checksum()
    return corpus, checksums


def resolve_production_package(
    adoption_acts: Sequence[Mapping[str, Any]],
    *,
    run_scope: Mapping[str, str],
    scope_user: str,
    workspace_revision: int,
    surface: PublicationSurface,
    schemas: DerivationSchemas | None = None,
) -> ResolvedGraph | Refusal:
    """Resolve the adopted package to an exclusive verified graph, or refuse.

    The whole authority chain, fail-closed. Returns a :class:`ResolvedGraph`
    only when a current user adoption, a verified release, verified registry
    bytes, a verified package instance, an exclusive verified member graph, and
    a hard ``validation.ok == True`` all hold; otherwise a typed :class:`Refusal`.
    """
    schemas = schemas or DerivationSchemas()

    selected = select_current_adoption(
        adoption_acts,
        run_scope=run_scope,
        scope_user=scope_user,
        workspace_revision=workspace_revision,
        schemas=schemas,
    )
    if isinstance(selected, Refusal):
        return selected
    payload = selected["payload"]

    verified = _verify_release_and_registry(payload, surface, schemas)
    if isinstance(verified, Refusal):
        return verified

    try:
        package_checksums = load_published_package_checksums(surface.package_registry_path)
        citizen_checksums = load_published_citizen_checksums(surface.package_registry_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, PackageIntegrityError) as exc:
        return Refusal("REGISTRY_INVALID", str(exc))

    # Locate the adopted package body by pin and verify its instance checksum
    # against the adoption pin and the verified registry (no self-checksum evasion).
    pkg_pin = payload["package"]
    matching_packages: dict[str, dict[str, Any]] = {}
    for candidate in _member_candidates(surface.member_dir):
        seen = candidate.view
        if seen.get("id") != pkg_pin["id"] or str(seen.get("version", "")) != pkg_pin["version"]:
            continue
        body = candidate.body()
        try:
            digest = package_instance_checksum(body)
        except (TypeError, ValueError):
            continue
        if body.get("package_checksum") == digest:
            matching_packages[digest] = body
    package = matching_packages.get(str(pkg_pin["checksum"]))
    if package is None:
        return Refusal("PACKAGE_ABSENT_OR_MISMATCH", f"no verified package {pkg_pin['id']}@{pkg_pin['version']} on surface")
    if len(matching_packages) > 1:
        return Refusal("PACKAGE_AMBIGUOUS", "multiple distinct package bodies share the pinned identity")
    try:
        verify_published_package(package, package_checksums)
    except PackageIntegrityError as exc:
        return Refusal("PACKAGE_INTEGRITY", str(exc))

    admitted = _resolve_member_corpus(package, surface, citizen_checksums)
    if isinstance(admitted, Refusal):
        return admitted
    corpus, corpus_checksums = admitted

    validation = _validate_once(package, corpus, schemas, citizen_checksums, corpus_checksums)
    if not validation.ok:
        # Contained issues are reported in the refusal; they never authorize a
        # clean subset or an allowlist (ADR-0033 Decision 3 / Decision 5).
        issues = tuple(
            {"id": i.member_id, "version": i.version, "code": i.code, "detail": i.detail}
            for i in validation.issues
        )
        return Refusal("HARD_GATE_REFUSED", f"validation.ok is False ({len(issues)} contained issues)", issues)

    return ResolvedGraph(
        package=package,
        resolved_members=tuple(validation.resolved_members),
        adoption_act_id=str(selected["act_id"]),
        release_id=str(payload["release"]["id"]),
    )
