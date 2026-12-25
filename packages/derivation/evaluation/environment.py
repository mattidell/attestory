"""Environment, access log and the shared leaf helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable, Any, Mapping

from packages.derivation.authorization import AuthorizationResolution


# Blocking categories (ADR-0006 decision 8). The vocabulary distinguishes a
# dependency that is absent from one that is present but invalid, and an
# unclosed source set from either.
BLOCK_ABSENT = "DEPENDENCY_ABSENT"

BLOCK_INVALID = "DEPENDENCY_INVALID"

BLOCK_CLOSURE = "SOURCE_SET_UNCLOSED"

BLOCK_LOOKUP_MISS = "LOOKUP_MISS"

BLOCK_CATEGORICAL_DOMAIN_MISMATCH = "CATEGORICAL_DOMAIN_MISMATCH"

# Slot value per-subject dispatch writes when ``_scope`` returns None for
# a name ``link_coverage`` declares. Not a row, and not an empty join.
KEYS_UNAVAILABLE = "keys_unavailable"

LINK_COVERAGE_SCOPE_UNBOUND = "link-coverage-scope-unbound"

LINK_COVERAGE_KEYS_UNAVAILABLE = "link-coverage-keys-unavailable"


class EvalBlocked(Exception):
    """Evaluation cannot proceed for a contained, categorized reason."""

    def __init__(self, category: str, missing: list[str]) -> None:
        self.category = category
        self.missing = missing
        # Set by count, and copied when any records later-arm refs. Callers
        # that only read category and missing are unchanged.
        self.from_count = False
        self.later_refs: list[str] = []
        # True only for ``op == "block"``. A when-guard collect or ref block
        # is not a declaring block.missing.
        self.from_declaring_block = False
        super().__init__(f"{category}: {', '.join(missing)}")


_CATEGORICAL_VERSION_SEP = "\x1f"


def categorical_domain_key(fact_type_id: str, version: str) -> str:
    """Domain-map key for one fact-type version. Not an id-only key."""
    return f"{fact_type_id}{_CATEGORICAL_VERSION_SEP}{version}"


def index_categorical_domain_versions(
    categorical_domains: Mapping[str, list[str]],
) -> dict[str, tuple[str, ...]]:
    """Index ``fact_type_id -> versions`` from versioned ``categorical_domains`` keys.

    Keys are minted by ``categorical_domain_key`` with ``_CATEGORICAL_VERSION_SEP``
    (ASCII unit separator ``\\x1f``), which fact-type ids never contain.
    """
    grouped: dict[str, list[str]] = {}
    for key in categorical_domains:
        fact_type_id, sep, version = key.partition(_CATEGORICAL_VERSION_SEP)
        if sep:
            grouped.setdefault(fact_type_id, []).append(version)
    return {fact_type_id: tuple(versions) for fact_type_id, versions in grouped.items()}


def _indexed_versions(
    index: Mapping[str, Mapping[str, Any]] | None, param_id: str,
) -> Mapping[str, Any] | None:
    """Versions of ``param_id`` in the exact index, or None when it does not list that id.

    An empty index lists nothing, so a hand-built context keeps the id-keyed
    citizen. An id the index does list is never answered by a sibling.
    """
    if not index:
        return None
    versions = index.get(param_id)
    return versions if isinstance(versions, dict) else None


def parameter_exact(
    parameters: Mapping[str, Any],
    param_id: str,
    version: str,
    index: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """The citizen named by ``(id, version)``, or None. Never a sibling."""
    versions = _indexed_versions(index, param_id)
    if versions is not None:
        found = versions.get(version)
        return found if isinstance(found, dict) else None
    citizen = parameters.get(param_id)
    if not isinstance(citizen, dict) or "values" not in citizen:
        return None
    # A hand-built citizen may omit version. A citizen that names one is
    # that version only, never a stand-in for a different pin.
    citizen_version = citizen.get("version")
    if citizen_version is None or citizen_version == version:
        return citizen
    return None


def parameter_version_count(
    parameters: Mapping[str, Any],
    param_id: str,
    index: Mapping[str, Mapping[str, Any]] | None = None,
) -> int:
    versions = _indexed_versions(index, param_id)
    if versions is not None:
        return len(versions)
    citizen = parameters.get(param_id)
    if isinstance(citizen, dict) and isinstance(citizen.get("version"), str) and "values" in citizen:
        return 1
    return 0


def parameter_unversioned(
    parameters: Mapping[str, Any],
    param_id: str,
    index: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """The only version of ``param_id``, or None when it is missing or ambiguous."""
    versions = _indexed_versions(index, param_id)
    if versions is not None:
        if len(versions) != 1:
            return None
        found = next(iter(versions.values()))
        return found if isinstance(found, dict) else None
    citizen = parameters.get(param_id)
    if isinstance(citizen, dict) and isinstance(citizen.get("version"), str) and "values" in citizen:
        return citizen
    return None


@dataclass
class AccessLog:
    """What an evaluation actually read, for truthful pinning."""

    refs: set[str] = field(default_factory=set)
    # Declared defaults used for rows that are missing, as ``(id, version, role, origin)``.
    default_pins: set[tuple[str, str, str, str]] = field(default_factory=set)
    collects: set[str] = field(default_factory=set)
    parameters: set[str] = field(default_factory=set)
    tables: set[str] = field(default_factory=set)
    # ``(id, version)`` actually read. Pinning uses this rather than whichever
    # citizen an id-keyed map happens to hold.
    parameter_versions: set[tuple[str, str]] = field(default_factory=set)
    operations: set[str] = field(default_factory=set)
    # Families whose closure authority an empty collect actually stood on;
    # a closure-backed zero pins these, present-source aggregation never
    # populates it (ADR-0014 decision 5).
    closure_reads: set[str] = field(default_factory=set)
    # ADR-0074: names read through bound_sources. Never merged into
    # ``collects`` — dependency_pins_for_access pins every source_fids
    # entry for collects, which is the run-wide pin leak.
    bound_source_names: set[str] = field(default_factory=set)
    # Coverage contract: finding ids this operation matched or left
    # uncovered. Not merged into ``collects`` — that channel pins every
    # row of the source name, including other statements.
    link_coverage_findings: set[str] = field(default_factory=set)
    link_count_findings: set[str] = field(default_factory=set)
    # ADR 0077 Part 1: counted rows ``shared_key_count`` agreed on, or the
    # bad counted rows it blocked on. Not merged into ``collects``.
    shared_key_count_findings: set[str] = field(default_factory=set)
    # Rows whose keys ``require_paired`` read, or the bad rows it blocked on.
    # Not merged into ``collects``: that channel pins every source of the
    # name and its companions, and this operation reads keys only.
    require_paired_findings: set[str] = field(default_factory=set)
    # ADR 0077 Part 3: ``(finding id, version)`` of each per-subject
    # publication read through a selection path's ``reads_subject_results``.
    # Pinned role input, origin derived. Not merged into ``collects``: that
    # channel pins live same-run sources as asserted inputs.
    subject_result_findings: set[tuple[str, str]] = field(default_factory=set)
    # Exact categorical type of the expression's result, when the expression
    # itself produces a category. Runtime-only metadata; never serialized.
    result_fact_type: tuple[str, str] | None = None
    resolution: dict[str, Any] | None = None


@dataclass(frozen=True)
class SharedKeyScope:
    """What ``shared_key_count`` reads for one subject (ADR 0077 Part 1).

    ``subject_keys`` is the subject's structured identity, or None when it
    is unavailable. ``rows`` maps each counted fact-type id the rule names
    to that type's current rows. Values are never read.
    """

    subject_keys: tuple[tuple[str, str], ...] | None
    rows: Mapping[str, tuple[Any, ...]]


@dataclass(frozen=True)
class PairedSourceRow:
    """One current row ``require_paired`` may read. It carries no value."""

    finding_id: str
    keys: tuple[tuple[str, str], ...] | None


@dataclass(frozen=True)
class Environment:
    """Everything a rule may read, plus the canon that gives ops meaning."""

    symbols: dict[str, Any]                 # published/input symbol -> value
    sources: dict[str, list[str]]           # collectable raw fact name -> decimal-strings
    closed_sets: frozenset[str]             # source sets asserted complete (layer 2)
    parameters: dict[str, dict[str, Any]]   # parameter id -> parameter citizen
    canon: dict[str, dict[str, Any]]        # operation -> operation-semantics citizen
    symbol_fact_types: dict[str, str] = field(default_factory=dict)
    categorical_domains: dict[str, list[str]] = field(default_factory=dict)
    # ADR-0069: resolved standing-authorization disposition for this
    # composition. Evaluation of expression trees does not consult it (tax
    # arithmetic stays independent of currentness). Callers that need
    # currentness read ``authorization`` and pin it via
    # ``authorization_provenance`` / ``explain(..., authorization=...)``.
    authorization: AuthorizationResolution | None = None
    # ADR-0074: coordinator-selected nonempty groups, keyed by fact type.
    # Defaulted so the committed five-positional Environment construction
    # at pairing_consequences.py keeps working. Ordinary _Run.env() leaves
    # this empty; the operator then fail-closes.
    bound_sources: dict[str, list[Any]] = field(default_factory=dict)
    # Coverage contract. Defaulted like bound_sources so an ordinary
    # Environment leaves the slot unbound and the operation fail-closes.
    # Per-subject dispatch installs one entry per declared name: a list
    # of rows, or the keys_unavailable sentinel. The operation does not
    # read ``sources``.
    keyed_sources: dict[str, Any] = field(default_factory=dict)
    # Symbol name -> fact-type version the binding or declaration pinned.
    # Absent means the symbol named no version (a derived symbol's fallback).
    symbol_fact_versions: dict[str, str] = field(default_factory=dict)
    # Parameter id -> version -> citizen. Empty for a hand-built environment;
    # an id listed here is read by exact version and is not borrowed from
    # ``parameters``.
    parameter_index: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    # Fact-type id -> every resolved definition version, including
    # noncategorical definitions. Categorical domains alone cannot establish
    # whether a pinned scalar definition exists beside an enum sibling.
    fact_type_versions: dict[str, frozenset[str]] = field(default_factory=dict)
    symbol_result_fact_types: dict[str, tuple[str, str]] = field(default_factory=dict)
    # ADR 0077 Part 1. Installed by per-subject dispatch only; an ordinary
    # Environment leaves it None and ``shared_key_count`` fail-closes.
    shared_key_scope: SharedKeyScope | None = None
    # ADR 0077 Part 3. Installed by the runner only while it evaluates the
    # selected path of a v13 selection, one entry per declared symbol. An
    # ordinary Environment leaves it empty and every collect is unchanged.
    subject_results: dict[str, "SubjectResults"] = field(default_factory=dict)
    # Core v76. Default false so an existing Environment keeps the
    # short-circuiting any, and a blocked count names only its own set.
    record_later_any_refs: bool = False
    # Current rows keyed by fact-type id, for ``require_paired``. None means
    # the slot was not installed and the operation fail-closes. An installed
    # map with no entry for a name means zero rows of that name.
    paired_sources: Mapping[str, tuple[PairedSourceRow, ...]] | None = None
    # Asked only for rows ``require_paired`` finds missing: the pin of the declared default that answers them.
    paired_default: Callable[[str], tuple[str, str, str, str] | None] | None = None
    # A collector can reason about valid answers before the symbol is bound.
    declared_input_types: Mapping[str, tuple[str, str]] = field(default_factory=dict)
    # Precomputed ``fact_type_id -> versions`` index over ``categorical_domains``.
    # Filled once per run on ``_Run`` and built in ``__post_init__`` when omitted
    # or when ``dataclasses.replace`` swaps ``categorical_domains``.
    categorical_domain_versions: Mapping[str, tuple[str, ...]] | None = None
    _indexed_categorical_domains: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if (
            self.categorical_domain_versions is None
            or (
                self._indexed_categorical_domains is not None
                and self._indexed_categorical_domains is not self.categorical_domains
            )
        ):
            object.__setattr__(
                self,
                "categorical_domain_versions",
                index_categorical_domain_versions(self.categorical_domains)
                if self.categorical_domains
                else {},
            )
        object.__setattr__(self, "_indexed_categorical_domains", self.categorical_domains)


@dataclass(frozen=True)
class SubjectResults:
    """The entries one declared symbol exposes: one per current subject.

    ``uncovered`` names subjects with no result or with more than one.
    ``blocked`` names subjects whose result is a block. ``published`` holds
    ``(finding id, version, value)`` for every other subject. All three are
    sorted by subject fact id.
    """

    uncovered: tuple[str, ...]
    blocked: tuple[str, ...]
    published: tuple[tuple[str, str, str], ...]


def _declared_subject_values(name: str, env: Environment, access: AccessLog) -> list[str] | None:
    """Read a declared symbol's entries, or None when ``name`` is not declared.

    Refuses ``DEPENDENCY_INVALID``: first on a coverage gap, naming those
    subjects, then on any block, naming the blocked subjects. A block is
    never skipped and never read as an empty or favorable value.
    """
    entries = env.subject_results.get(name)
    if entries is None:
        return None
    if entries.uncovered:
        raise EvalBlocked(BLOCK_INVALID, list(entries.uncovered))
    if entries.blocked:
        raise EvalBlocked(BLOCK_INVALID, list(entries.blocked))
    access.subject_result_findings.update((fid, version) for fid, version, _value in entries.published)
    return [value for _fid, _version, value in entries.published]


def _as_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):  # guard against bool-as-int surprises
        raise EvalBlocked(BLOCK_INVALID, [f"expected number, got boolean {value}"])
    try:
        return Decimal(str(value))
    except Exception as exc:  # noqa: BLE001 - contained as a block, not a crash
        raise EvalBlocked(BLOCK_INVALID, [f"not a number: {value!r}"]) from exc


def _lookup_rows(param: dict[str, Any], key: str) -> list[dict[str, Any]]:
    values = param["values"]
    if isinstance(values, dict) and key in values:
        rows = values[key]
        if isinstance(rows, list):
            return rows
    raise EvalBlocked(BLOCK_LOOKUP_MISS, [f"no rows for key {key!r} in {param['id']}"])


def _in_band(x: Decimal, lower: Decimal, upper: Decimal | None, boundary: str) -> bool:
    if boundary == "lower_inclusive_upper_exclusive":
        return x >= lower and (upper is None or x < upper)
    return x > lower and (upper is None or x <= upper)
