"""Inputs, run context and publication results."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from packages.derivation.authorization import AuthorizationResolution
from packages.derivation.source_authority import ClosureFindingRecord


@dataclass(frozen=True)
class InputFinding:
    """A workspace finding feeding the run: a human answer or a prior value."""

    symbol: str
    value: Any
    finding_id: str
    role: str  # "input" or "choice"


@dataclass(frozen=True)
class SourceFact:
    """One collectable raw fact instance (e.g. one W-2's box 1)."""

    name: str
    value: str
    finding_id: str
    # ADR-0011 identity-bearing fact id (`type|broker=...,statement=...,
    # transaction=...,tax-year=...`), distinct from `finding_id` (the
    # human/system-authored finding label used for pins). Optional and
    # defaulted so existing fixture scenario JSON that omits it keeps
    # working unchanged. Declared identity exclusivity reads this field;
    # an unset value carries no identity components.
    fact_id: str | None = None
    # ADR-0011 identity key bindings, structured, exactly as the kernel
    # fact lattice holds them. Scope of the guarantee: these avoid RE-PARSING
    # a rendered id, which is what truncates an ordinary comma-bearing payer
    # name. They do NOT repair the rendering itself, which is non-injective --
    # two distinct binding tuples can render byte-identically, and the lattice
    # is a dict keyed on that rendering, so a collision collapses before any
    # consumer sees it. Consumers must additionally refuse ambiguously
    # rendered identities. ``fact_id`` is a *lossy* rendering of these:
    # ``_fact_id`` joins ``name=value`` pairs on "," without escaping, so a
    # value legitimately containing "," (a payer name like "Demo Bank, N.A.")
    # cannot be recovered by splitting the string. Any consumer needing a
    # component of the identity must read this field, never re-parse
    # ``fact_id``. Optional and defaulted so fixture-constructed sources keep
    # working; ``None`` means the identity components are unavailable, which
    # a consumer must treat as fail-closed rather than guessing.
    keys: tuple[tuple[str, str], ...] | None = None
    result_fact_type: tuple[str, str] | None = None
    # Version of this finding, distinct from its fact type or producing rule.
    finding_version: str = "v1"


@dataclass(frozen=True)
class RunContext:
    """Everything one run reads. There is no closed-set input.

    Closure authority arrives only as adopted declaration/mapping citizens
    plus closure findings and current horizons marshalled from record
    state; the runner resolves admission internally (ADR-0014 decision 4).
    A caller cannot name a set closed — it can only present the record.
    """

    run_id: str
    rules: list[dict[str, Any]]
    parameters: dict[str, dict[str, Any]]
    canon: dict[str, dict[str, Any]]
    inputs: list[InputFinding]
    sources: list[SourceFact]
    adoption_pin: dict[str, Any]
    governance_pins: list[dict[str, Any]]
    family_declarations: list[dict[str, Any]] = field(default_factory=list)
    closure_mappings: list[dict[str, Any]] = field(default_factory=list)
    closure_findings: list[ClosureFindingRecord] = field(default_factory=list)
    current_horizons: dict[str, str] = field(default_factory=dict)
    # Source families with at least one current member in record state.
    occupied_families: frozenset[str] = frozenset()
    # Source families with an entry that was started and not finished.
    unfinished_families: frozenset[str] = frozenset()
    fact_types: list[dict[str, Any]] = field(default_factory=list)
    input_bindings: list[dict[str, Any]] = field(default_factory=list)
    companion_presence_pairs: dict[str, str | list[str]] = field(default_factory=dict)
    # ADR-0069: optional pre-resolved standing authorization for this
    # composition. The runner copies it onto Environment; evaluation does
    # not consult it. Exhaustive-total admission that blocks on a non-
    # admitted disposition is an Integration-checkpoint consumer.
    authorization: AuthorizationResolution | None = None
    # ADR-0068: the run's own reporting-year context, sourced from
    # ``run_scope["year"]`` (see ``packages.derivation.live.
    # live_coordinate_run``), never from any acquisition-supplied field.
    # Consumed only by ``packages.tax.identity_association.associate`` (via
    # ``try_publish_on_run``) to select which reports are in scope for its
    # join. ``None`` when no run scope named a year (e.g. most fixture/test
    # paths); the association path then treats every candidate as out of
    # scope, the same honest zero-candidate behavior as any other case.
    reporting_year: int | None = None
    # Parameter id -> version -> citizen. Empty unless marshalling supplied
    # the exact index. The ``parameters`` dict holds only parameter citizens,
    # and only for an id that has a single version.
    parameter_index: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    # Ordered record acts. v4 admission reads them to see a member added
    # after the current shared answer. Empty on fixture paths that do not
    # supply the log; v2 and v3 admission does not read the field.
    authoritative_acts: tuple[Any, ...] = ()
    # Keep keyed answers separate from collect sources. A scalar binding
    # cannot distinguish two disagreeing rows from a wholly absent answer.
    layered_sources: dict[str, list[SourceFact]] = field(default_factory=dict)
    # Input symbols with current findings that marshalling left unbound
    # (for example, disagreeing rows), so layered helpers cannot treat
    # their absence as a genuine gap.
    unbound_inputs: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Publication:
    act: dict[str, Any]       # act-derived-publication payload {run_id, finding}
    finding: dict[str, Any]   # derived-finding.v1


@dataclass(frozen=True)
class RunResult:
    run_id: str
    publications: list[Publication]
    dispositions: list[dict[str, Any]]
    blocked: list[dict[str, Any]]
    stop_reason: str
    symbols: dict[str, Any] = field(default_factory=dict)
    # ADR-0069 / Integration: tax publications are independent of standing
    # authorization. When a resolution is bound, `current` is that
    # resolution's admitted flag; when none is bound, the run is current.
    current: bool = True
    authorization_status: str | None = None
