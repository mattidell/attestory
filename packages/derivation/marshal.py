"""Marshal closure authority from projected record state.

The persistence boundary between the kernel projection and the runner:
given immutable projected state and its computed currency, extract the
closure findings and current horizons the runner's dispatch resolves
admission from (ADR-0014 decision 4). Nothing here decides authority —
a caller gets exactly what the record says, and the runner alone judges
it. Only *current* findings are marshalled, so a displaced closure
finding is indistinguishable from an absent one downstream.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping, NoReturn, Sequence, final

from packages.derivation.rule_ast import layered_fact_pins, parsed_citizen, parsed_rule
from packages.derivation.shapes import (
    is_attachment,
    is_group_mapping,
    is_rule,
)
from packages.derivation.source_authority import (
    ClosureFindingRecord,
    SourceAuthorityError,
    mapping_family_rows,
    pin_id,
    unfinished_entries,
)
from packages.kernel import facts as kernel_facts
from packages.kernel.currency import CurrencyView
from packages.kernel.findings import FindingRecord, FindingState

# A runtime import: mypyc looks up the dataclass field annotations of
# ``MarshalledRunContext`` in the module namespace when it creates the class.
from packages.derivation.runner import RunContext


_MARSHAL_SEAL = object()


@final
@dataclass(frozen=True, slots=True)
class MarshalledRunContext:
    """Opaque product of record-state marshalling for the live executor.

    The contained context intentionally has no public accessor.  Fixture code
    may continue to construct ``RunContext`` for scenario coverage, but a live
    execution must first pass through ``marshal_live_run_context``.
    """

    _context: RunContext
    _seal: tuple[object, RunContext] = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self._is_minted():
            raise TypeError("MarshalledRunContext may only be minted by marshal_live_run_context")

    def __replace__(self, /, **changes: Any) -> NoReturn:
        raise TypeError("MarshalledRunContext may only be minted by marshal_live_run_context")

    @classmethod
    def _mint(cls, context: RunContext) -> MarshalledRunContext:
        return cls(_context=context, _seal=(_MARSHAL_SEAL, context))

    def _is_minted(self) -> bool:
        return (
            isinstance(self._seal, tuple)
            and len(self._seal) == 2
            and self._seal[0] is _MARSHAL_SEAL
            and self._seal[1] is self._context
        )


def _rule_required_symbols(rule: dict[str, Any]) -> list[str]:
    """Every symbol a rule's own eligibility/completeness surface names.

    Reads the precomputed ``required_symbols`` from ``rule_ast.parsed_citizen``
    (parsed once per process) for rule-artifact and attachment-rule citizens,
    falling back to ``requires`` for any other dict.
    """
    if is_attachment(rule) or is_rule(rule):
        return list(parsed_citizen(rule).required_symbols)
    return list(rule.get("requires", []))


def _fact_type_id(fact_id: str) -> str:
    """The type portion of a canonical fact id: ``type|name=value,...``.

    Shared by every binding route below so the split convention is defined
    once rather than reimplemented per route.
    """
    return fact_id.split("|", 1)[0]


def _fact_id_has_type(fact_id: str, type_id: str) -> bool:
    """True when ``fact_id`` is keyed under the ``type_id|...`` prefix."""
    return fact_id.startswith(f"{type_id}|")


def _agreeing_values(findings: list[dict[str, Any]]) -> bool:
    """True when every finding in a multi-match group shares one value.

    Track 6b guard: an unkeyed symbol resolved from two or more current
    findings for the same fact type is only genuinely ambiguous when those
    findings actually disagree. A multi-statement family whose members all
    answer the same way (the common case) has one true, unambiguous value —
    which finding happens to be picked to carry it is immaterial. Order
    dependence is a real defect only when the picked finding could change
    the disposition; that risk exists only on disagreement.
    """
    values = {_agreement_key(f["value"]) for f in findings}
    return len(values) <= 1


def _agreement_key(value: object) -> str:
    return json.dumps(value, sort_keys=True) if isinstance(value, dict) else str(value)


def _input_role(finding: dict[str, Any]) -> str:
    """"choice" for an elective-basis finding, else the default "input" role."""
    return "choice" if finding.get("basis") == "elective" else "input"


def _fact_keys(fact_id: str) -> dict[str, str]:
    """Parse the canonical fact id rendering: ``type|name=value,...``."""
    _, _, bound = fact_id.partition("|")
    keys: dict[str, str] = {}
    for pair in bound.split(","):
        name, _, value = pair.partition("=")
        keys[name] = value
    return keys


@final
class ClaimApplicabilityMissing(ValueError):
    """A current statement inclusion was marshalled without its applicability reading.

    ADR 0077 Part 5, replay step 2: only the reading can say whether an
    inclusion may be joined. Marshalling it without one would join an
    inclusion whose statement changed without review.
    """


@final
class MortgagePaymentApplicabilityMissing(ValueError):
    """A current mortgage payment comparison was marshalled without its reading."""


@final
class MortgagePaymentApplicabilityInvalid(ValueError):
    """Supplied mortgage applicability did not exactly match this projection."""


def _omit_unestablished_inclusions(
    current_findings: list[dict[str, Any]],
    lattice: Mapping[str, Any],
    claim_applicability: Sequence[Mapping[str, str]] | None,
) -> tuple[list[dict[str, Any]], list[tuple[str, str, str, tuple[tuple[str, str], ...] | None]]]:
    """Split out current statement inclusions whose applicability is not established.

    ADR 0077 Part 5, replay steps 2 and 3. ``claim_applicability`` is the
    output of ``current_claim_applicability`` over the same acts the state
    was projected from. A current statement inclusion that it does not
    report ``current`` -- including one it does not report at all -- is
    removed from the findings every input and source is built from. In its
    place the caller supplies one marker source per omitted inclusion:
    ``(marker fact type, marker fact id, omitted finding id, identity keys)``.
    Nothing else is removed; the box 1 finding the inclusion names stays.

    ``None`` means the caller supplied no applicability reading. A state with
    no current statement inclusion has nothing to omit and marshals as it is.
    A state with one is refused with ``ClaimApplicabilityMissing``: without
    the reading there is no way to tell a joinable inclusion from one whose
    statement changed without review.
    """
    from packages.tax.sli_relationship_recording import (
        INCLUSION_APPLICABILITY_UNESTABLISHED,
        STATEMENT_INCLUSION,
    )

    if claim_applicability is None:
        unread = sorted(finding["fact_id"] for finding in current_findings
                        if _fact_type_id(finding["fact_id"]) == STATEMENT_INCLUSION)
        if unread:
            raise ClaimApplicabilityMissing(
                f"current statement inclusion {unread[0]} cannot be marshalled without claim_applicability "
                f"({len(unread)} current); supply current_claim_applicability over the same acts "
                "(live_coordinate_run does)")
        return current_findings, []

    established = {
        row.get("finding_id")
        for row in claim_applicability
        if row.get("relationship_type") == STATEMENT_INCLUSION and row.get("applicability") == "current"
    }
    kept: list[dict[str, Any]] = []
    markers: list[tuple[str, str, str, tuple[tuple[str, str], ...] | None]] = []
    for finding in current_findings:
        fact_id = finding["fact_id"]
        if _fact_type_id(fact_id) != STATEMENT_INCLUSION or finding["id"] in established:
            kept.append(finding)
            continue
        lattice_fact = lattice.get(fact_id)
        keys = tuple(lattice_fact.keys) if lattice_fact is not None else None
        # The marker keeps the inclusion's identity keys (its statement's keys
        # plus ``borrowing``). Without a lattice the keys are unavailable; the
        # marker then carries ``keys=None`` and the inclusion's own rendered
        # bindings under the marker type, never a re-parse of them.
        marker_fact_id = (
            kernel_facts.fact_id_for(INCLUSION_APPLICABILITY_UNESTABLISHED, keys)
            if keys is not None
            else f"{INCLUSION_APPLICABILITY_UNESTABLISHED}|{fact_id.partition('|')[2]}"
        )
        markers.append((INCLUSION_APPLICABILITY_UNESTABLISHED, marker_fact_id, finding["id"], keys))
    return kept, markers


def marshal_closure_authority(
    state: FindingState,
    currency: CurrencyView,
    mappings: list[dict[str, Any]],
) -> tuple[list[ClosureFindingRecord], dict[str, str]]:
    """Extract closure findings and current horizons for the run context.

    For each adopted mapping: every *current* finding answering the
    mapped closure fact type becomes a record, with the horizon read
    from the identity key the mapping names. The current horizon per
    family comes from projected horizon chains matching the adopted
    mapping's exact family version. A family spanning multiple scope
    chains for the selected version in one workspace is a marshalling
    error, not a guess; unadopted versions neither satisfy nor make
    ambiguous that selected version.
    """
    records: list[ClosureFindingRecord] = []
    recorded_group: set[tuple[str, str]] = set()
    for mapping in mappings:
        if is_group_mapping(mapping):
            fact_type_id = pin_id(mapping.get("closure_fact_type"))
            for finding_id in sorted(currency.current_finding_ids):
                finding = state.findings.get(finding_id)
                if finding is None or not _fact_id_has_type(finding["fact_id"], fact_type_id):
                    continue
                key = (fact_type_id, finding_id)
                if key in recorded_group:
                    continue
                recorded_group.add(key)
                records.append(
                    ClosureFindingRecord(
                        finding_id=finding_id,
                        fact_type=fact_type_id,
                        horizon_id="",
                        value=finding["value"],
                    )
                )
            continue
        fact_type = mapping["closure_fact_type"]
        fact_type_id = fact_type["id"] if isinstance(fact_type, dict) else fact_type
        horizon_key = mapping["closure_horizon_key"]
        for finding_id in sorted(currency.current_finding_ids):
            finding = state.findings.get(finding_id)
            if finding is None or not _fact_id_has_type(finding["fact_id"], fact_type_id):
                continue
            keys = _fact_keys(finding["fact_id"])
            horizon_id = keys.get(horizon_key)
            if horizon_id is None:
                raise SourceAuthorityError(
                    f"closure finding {finding_id} has no {horizon_key!r} "
                    f"identity key; mapping {mapping['id']} cannot read it"
                )
            records.append(
                ClosureFindingRecord(
                    finding_id=finding_id,
                    fact_type=fact_type_id,
                    horizon_id=horizon_id,
                    value=finding["value"],
                )
            )

    adopted_family_versions: dict[str, str] = {}
    for mapping in mappings:
        if is_group_mapping(mapping):
            family_pins = [
                row.get("family") for row in mapping_family_rows(mapping)
            ]
        else:
            family_pins = [mapping.get("family")]
        for fam in family_pins:
            if isinstance(fam, dict):
                fid, fver = fam.get("id"), fam.get("version")
                if fid and fver:
                    if fid in adopted_family_versions and adopted_family_versions[fid] != fver:
                        raise SourceAuthorityError(
                            f"ambiguous mapping versions for family {fid}: "
                            f"{adopted_family_versions[fid]} vs {fver}"
                        )
                    adopted_family_versions[fid] = fver

    # Typed Any: compiled, a ChainKey unpack is checked against its declared
    # (str, str, scope-tuple) shape, and test doubles carry other scope keys.
    current_by_chain: dict[Any, str] = state.horizon_state.current_by_chain
    current_horizons: dict[str, str] = {}
    for family_id, version in sorted(adopted_family_versions.items()):
        chains_by_scope: dict[Any, list[str]] = {}
        for (c_fid, c_ver, c_scope) in current_by_chain:
            if c_fid == family_id:
                chains_by_scope.setdefault(c_scope, []).append(c_ver)

        for _scope_key, vers in chains_by_scope.items():
            if len(vers) > 1:
                raise SourceAuthorityError(
                    f"family {family_id} has multiple active version chains"
                )

        matching = [
            horizon_id
            for (c_fid, c_ver, _scope), horizon_id in sorted(current_by_chain.items())
            if c_fid == family_id and c_ver == version
        ]
        if len(matching) > 1:
            raise SourceAuthorityError(
                f"family {family_id} has horizon chains in multiple scopes; "
                "one run marshals exactly one scope"
            )
        if len(matching) == 1:
            current_horizons[family_id] = matching[0]

    return records, current_horizons


def marshal_run_context(
    *,
    run_id: str,
    state: FindingState,
    currency: CurrencyView,
    rules: list[dict[str, Any]],
    parameters: dict[str, dict[str, Any]],
    canon: dict[str, dict[str, Any]],
    adoption_pin: dict[str, Any],
    governance_pins: list[dict[str, Any]],
    family_declarations: list[dict[str, Any]] | None = None,
    closure_mappings: list[dict[str, Any]] | None = None,
    fact_types: list[dict[str, Any]] | None = None,
    input_bindings: list[dict[str, Any]] | None = None,
    collect_source_names: list[str] | None = None,
    emission_only_source_names: list[str] | None = None,
    companion_presence_pairs: dict[str, str | list[str]] | None = None,
    authorization: Any | None = None,
    reporting_year: int | None = None,
    parameter_index: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
    claim_applicability: Sequence[Mapping[str, str]] | None = None,
    mortgage_payment_applicability: Sequence[Mapping[str, Any]] | None = None,
    authoritative_acts: Sequence[Mapping[str, Any]] | None = None,
) -> RunContext:
    """Build a RunContext from current record state only (ADR-0032 MUST).

    This is the sole production constructor path for evaluator input. It
    never accepts caller-supplied InputFinding / SourceFact values: every
    input and source is projected from *current* findings. The fixture
    adapter in ``runners/derive.py`` remains a separate, production-fenced
    path and is not used here.

    ``claim_applicability`` is ``current_claim_applicability`` read over the
    acts ``state`` was projected from (ADR 0077 Part 5 replay rule). A
    current statement inclusion it does not report ``current`` is not joined;
    one applicability-unestablished marker source stands in its place.
    ``live_coordinate_run`` always supplies it. Left out while a current
    statement inclusion is present, marshalling raises
    ``ClaimApplicabilityMissing``; a state with none marshals without it.
    """
    # Local imports keep the kernel↔derivation cycle shallow at module load.
    from packages.derivation.runner import InputFinding, RunContext, SourceFact

    bindings = list(input_bindings or [])
    mappings = list(closure_mappings or [])
    families = list(family_declarations or [])
    ftypes = list(fact_types or [])
    collect_names = set(collect_source_names or [])
    # Emission-only names are sources. They are not collect names: the
    # input-binding loop and the legacy fallback below consult
    # ``collect_names`` only. A finding emitted solely for an emission-only
    # name is not marked used. The fallback skips a used id before that
    # collect-name test, so marking it would drop the run-wide scalar the
    # fallback still binds when current values agree. A name that is also
    # a collect name keeps today's used-id exclusion.
    emission_only = set(emission_only_source_names or [])
    emission_names = collect_names | emission_only

    current_findings = [
        row.to_json() if isinstance(row, FindingRecord) else row
        for row in (
            state.findings[fid]
            for fid in sorted(currency.current_finding_ids)
            if fid in state.findings
        )
    ]
    # Structured identity bindings for every current fact. ``fact_id`` is a
    # lossy join (see SourceFact.keys); consumers that need a component read
    # these instead of re-parsing the string. Fixture/stub states used by
    # older scenario tests carry no kernel fact lattice; those sources get
    # ``keys=None``, which every consumer must treat as fail-closed rather
    # than falling back to parsing the rendered id.
    _fact_state = getattr(state, "fact_state", None)
    _lattice = kernel_facts.facts_of(_fact_state) if _fact_state is not None else {}
    # ADR 0077 Part 5 replay: an inclusion whose applicability is not
    # established is not joined, by any input or source below.
    current_findings, replay_markers = _omit_unestablished_inclusions(
        current_findings, _lattice, claim_applicability
    )

    payment_support_marker = "tax.us.2025.mortgage.payment-comparison-support-marker"
    payment_comparison_unresolved_marker = "tax.us.2025.mortgage.payment-comparison-applicability-unresolved"
    mortgage_comparison_types = {
        "tax.us.2025.mortgage.report-payment-comparison",
        "tax.us.2025.mortgage.report-payment-copy-or-correction",
        "tax.us.2025.mortgage.report-payment-comparison-unresolved",
        "tax.us.2025.mortgage.report-payment-comparison-withdrawn",
    }
    current_mortgage_comparison_ids = {
        finding["id"] for finding in current_findings
        if _fact_type_id(finding["fact_id"]) in mortgage_comparison_types
    }
    from packages.tax.mortgage_borrowing_recording import (
        mortgage_payment_comparison_applicability_from_projection,
    )

    expected_mortgage_applicability = mortgage_payment_comparison_applicability_from_projection(
        state, currency, _lattice)
    expected_mortgage_ids = {str(row["finding_id"]) for row in expected_mortgage_applicability}
    if expected_mortgage_ids != current_mortgage_comparison_ids:
        raise MortgagePaymentApplicabilityInvalid(
            "the current projection could not establish every mortgage comparison reading"
        )
    if mortgage_payment_applicability is None:
        if expected_mortgage_applicability:
            raise MortgagePaymentApplicabilityMissing(
                "current mortgage payment comparison cannot be marshalled without mortgage_payment_applicability "
                "from the same projection (live_coordinate_run does)"
            )
        supplied_mortgage_rows: list[Mapping[str, Any]] = []
    elif (not isinstance(mortgage_payment_applicability, Sequence)
          or isinstance(mortgage_payment_applicability, (str, bytes, bytearray))):
        raise MortgagePaymentApplicabilityInvalid("mortgage payment applicability must be a finite row sequence")
    else:
        supplied_mortgage_rows = list(mortgage_payment_applicability)

    expected_by_id = {str(row["finding_id"]): row for row in expected_mortgage_applicability}
    supplied_by_id: dict[str, Mapping[str, Any]] = {}
    for reading in supplied_mortgage_rows:
        if not isinstance(reading, Mapping) or not isinstance(reading.get("finding_id"), str):
            raise MortgagePaymentApplicabilityInvalid("mortgage payment applicability contains a malformed row")
        finding_id = reading["finding_id"]
        if finding_id in supplied_by_id:
            raise MortgagePaymentApplicabilityInvalid("mortgage payment applicability repeats a current comparison")
        supplied_by_id[finding_id] = reading
    if set(supplied_by_id) != set(expected_by_id):
        raise MortgagePaymentApplicabilityInvalid(
            "mortgage payment applicability must exactly cover current comparison findings"
        )
    for finding_id, reading in supplied_by_id.items():
        if dict(reading) != expected_by_id[finding_id]:
            raise MortgagePaymentApplicabilityInvalid(
                "mortgage payment applicability disagrees with current comparison evidence or support"
            )
    # Consume the canonical result from this state/currency/lattice, not the
    # caller's dictionaries, after verifying the supplied complete reading.
    mortgage_payment_applicability = expected_mortgage_applicability

    unresolved_mortgage_comparison_ids: set[str] = set()
    if current_mortgage_comparison_ids:
        unresolved_mortgage_comparison_ids = {
            str(row["finding_id"])
            for row in mortgage_payment_applicability
            if str(row.get("finding_id")) in current_mortgage_comparison_ids
            and row.get("applicability") != "current"
        }

    # Mortgage support-marker findings are runtime facts synthesized below
    # from validated current applicability. Ordinary assertions of this
    # otherwise admitted fact type are never system support and must not enter
    # any binding, collect-source, or legacy fallback route.
    current_findings = [
        finding for finding in current_findings
        if finding["id"] not in unresolved_mortgage_comparison_ids
        and _fact_type_id(finding["fact_id"]) != payment_support_marker
    ]

    inputs: list[InputFinding] = []
    used_finding_ids: set[str] = set()
    unbound_inputs: set[str] = set()
    for binding in bindings:
        symbol = binding["symbol"]
        fact_type_id = binding["fact_type"]["id"]
        matches = [
            f for f in current_findings if _fact_id_has_type(f["fact_id"], fact_type_id)
        ]
        if not matches:
            # Absent current finding: leave unbound; runner records
            # DEPENDENCY_ABSENT rather than inventing a value. (Both binding
            # modes take this same path here — `mode` only changes runner
            # dispatch downstream, never marshalling.)
            continue
        # One binding → one current finding for that fact type. If several
        # members exist (collectable families), they feed sources instead.
        if len(matches) == 1 or symbol not in collect_names:
            if len(matches) > 1 and not _agreeing_values(matches):
                # Track 6b guard: an unkeyed binding (no per-member key)
                # that matches two or more current findings for a symbol
                # the rule never declared as a collect source name is
                # ambiguous only when those findings actually *disagree* —
                # picking `matches[0]` unconditionally (this branch's
                # pre-repair shape) made the resulting disposition depend
                # on finding-id sort order rather than on the facts
                # themselves whenever the members disagreed (the
                # f1098e-student-loan-interest-agi milestone Track 6
                # path-(j) defect). When every match agrees there is no
                # real ambiguity to resolve — refusing to bind here would
                # regress an already-correct disposition that never
                # depended on which agreeing finding was picked (e.g. Form
                # 1098's own latent multi-statement witnesses, proven by
                # `tests/test_f1098_mortgage_interest_lifecycle.py`'s
                # `test_multiple_statements_block_line8a_out_of_scope`,
                # which must keep reaching its own
                # MULTIPLE_F1098_OUT_OF_SCOPE cardinality block unchanged).
                # Refuse only on genuine disagreement: leave the symbol
                # unbound, mirroring the `if not matches: continue` shape
                # above, so the runner's own ordinary DEPENDENCY_ABSENT/
                # completeness machinery produces a blocked disposition,
                # never an unguarded pick or a crash.
                unbound_inputs.add(symbol)
                continue
            finding = matches[0]
            inputs.append(
                InputFinding(
                    symbol=symbol,
                    value=finding["value"],
                    finding_id=finding["id"],
                    role=_input_role(finding),
                )
            )
            used_finding_ids.add(finding["id"])
        else:
            unbound_inputs.add(symbol)

    binding_fact_types = {
        b["symbol"]: b["fact_type"]["id"]
        for b in bindings
        if isinstance(b.get("symbol"), str)
        and isinstance(b.get("fact_type"), Mapping)
        and isinstance(b["fact_type"].get("id"), str)
    }
    sources: list[SourceFact] = []
    layered_sources: dict[str, list[SourceFact]] = {}
    for rule in rules:
        if "layered" in rule:
            layer = parsed_rule(rule).layered
            assert layer is not None
            for pin in layered_fact_pins(layer):
                layered_sources.setdefault(pin.id, [])

    def _source_row(name: str, finding: Mapping[str, Any]) -> SourceFact:
        raw_value = finding["value"]
        # An object-valued member (e.g. a whole-transaction fact
        # type) is rendered as JSON, not Python repr, so runner-side
        # per-member reads can parse the object back losslessly; a
        # scalar keeps its existing decimal string rendering
        # untouched.
        value = json.dumps(raw_value, sort_keys=True) if isinstance(raw_value, dict) else str(raw_value)
        fact_id = finding["fact_id"]
        lattice_fact = _lattice.get(fact_id)
        return SourceFact(
            name=name, value=value, finding_id=finding["id"], fact_id=fact_id,
            keys=lattice_fact.keys if lattice_fact is not None else None,
        )

    for name in sorted(emission_names):
        target_type = binding_fact_types.get(name, name)
        for finding in current_findings:
            # Collectable sources match by fact type id prefix or exact type.
            fact_id = finding["fact_id"]
            if _fact_type_id(fact_id) == target_type or _fact_id_has_type(fact_id, target_type):
                sources.append(_source_row(name, finding))
                if name in collect_names:
                    used_finding_ids.add(finding["id"])
    for name in sorted(layered_sources):
        for finding in current_findings:
            fact_id = finding["fact_id"]
            if _fact_type_id(fact_id) == name or _fact_id_has_type(fact_id, name):
                layered_sources[name].append(_source_row(name, finding))
    # ADR 0077 Part 5 replay step 3: one marker per omitted inclusion, in
    # finding-id order. It pins the omitted inclusion's finding. No act is
    # written; the marker exists only in this run's sources.
    from packages.tax.sli_relationship_recording import INCLUSION_APPLICABILITY_UNESTABLISHED_VALUE

    for marker_type, marker_fact_id, omitted_finding_id, marker_keys in replay_markers:
        sources.append(
            SourceFact(
                name=marker_type,
                value=INCLUSION_APPLICABILITY_UNESTABLISHED_VALUE,
                finding_id=omitted_finding_id,
                fact_id=marker_fact_id,
                keys=marker_keys,
            )
        )

    from packages.tax.f1099k_box4 import AMOUNT_NEEDED, STATEMENT_UNMATCHED, coverage_issues

    # The adopted readiness rule reads transient coverage markers. Each points to
    # the current finding whose full statement identity needs review. A box left
    # blank is not one: the rule itself assumes it or asks for it.
    if {AMOUNT_NEEDED, STATEMENT_UNMATCHED} & emission_names:
        for marker, finding_id, keys in coverage_issues(current_findings, _lattice, blanks=False):
            sources.append(SourceFact(
                name=marker, value="unresolved", finding_id=finding_id,
                fact_id=kernel_facts.fact_id_for(marker, keys), keys=keys,
            ))

    for reading in mortgage_payment_applicability or ():
        if reading.get("applicability") != "current" or reading.get("value") != "different-payments":
            continue
        support = reading.get("comparison_support")
        if not isinstance(support, Mapping):
            continue
        statement = reading.get("statement")
        if not isinstance(statement, Mapping):
            continue
        for report in support.get("reports", ()):
            report_keys = report.get("keys") if isinstance(report, Mapping) else None
            if not isinstance(report_keys, Mapping):
                continue
            own = {key: str(statement[key]) for key in ("payer", "statement", "tax-year")}
            if {key: str(report_keys[key]) for key in ("payer", "statement", "tax-year")} != own:
                continue
            support_ids = (
                ("comparison", str(reading["finding_id"])),
                ("box1", str(report["box1_finding_id"])),
                ("inclusion", str(report["inclusion_finding_id"])),
                ("recognition", str(support["recognition_finding_id"])),
            )
            for support_kind, support_finding_id in support_ids:
                keys = (("payer", own["payer"]), ("statement", own["statement"]),
                        ("tax-year", own["tax-year"]), ("borrowing", str(reading["borrowing"])),
                        ("support-kind", support_kind))
                sources.append(SourceFact(
                    name=payment_support_marker,
                    value="ready",
                    finding_id=support_finding_id,
                    fact_id=kernel_facts.fact_id_for(payment_support_marker, keys),
                    keys=keys,
                ))

    # A current but unusable ordinary comparison remains visible as a
    # distinct, transient system marker. It is not projected into the
    # person's answer vocabulary and cannot be read through ordinary aliases.
    # The original finding id and exact report identity are retained so the
    # blocked route remains attributable without making it usable.
    # ``current_findings`` excludes unusable claims before normal routes;
    # collect those directly from the supplied same-projection readings.
    if unresolved_mortgage_comparison_ids:
        for finding_id in sorted(unresolved_mortgage_comparison_ids):
            unresolved_finding = state.findings.get(finding_id)
            fact = (_lattice.get(str(unresolved_finding.get("fact_id")))
                    if unresolved_finding is not None else None)
            if fact is None:
                continue
            sources.append(SourceFact(
                name=payment_comparison_unresolved_marker,
                value="unresolved-applicability",
                finding_id=finding_id,
                fact_id=kernel_facts.fact_id_for(payment_comparison_unresolved_marker, fact.keys),
                keys=fact.keys,
            ))

    # Also marshal unbound current findings whose fact type equals a rule
    # input symbol (legacy demo path: symbol == fact type id).
    bound_symbols = {i.symbol for i in inputs}
    # Track 6b guard: this loop's own pre-repair shape appended one
    # InputFinding per matching current finding, with no de-duplication by
    # type_id — a second (or later) statement's finding for the same
    # unkeyed type_id silently produced a second InputFinding of the same
    # symbol, and the runner's dict-keyed symbol table
    # (`self.symbols[i.symbol] = i.value`) then let the *last one appended*
    # win. Appended order here follows `current_findings`' own sort order
    # (ascending finding id), so this was the actual live mechanism behind
    # the "last-current-finding-wins" order dependence path (j) observed
    # (Form 1098-E student-loan witnesses and Form 1098 mortgage witnesses
    # both reach the run this way — neither has an explicit package-level
    # `input_bindings` entry). Fixed the same way as the bindings loop
    # above: gather every eligible fallback match first, then bind when a
    # type_id's matches agree (one true value, order immaterial); refuse
    # (leave unbound) only on genuine disagreement — an ordinary
    # DEPENDENCY_ABSENT/completeness block downstream, never a silent pick
    # or a crash. A type_id already a collect source name is excluded here
    # too — it is read via `sources` above (every member), never via this
    # single-symbol fallback.
    fallback_matches: dict[str, list[dict[str, Any]]] = {}
    # Each rule's required symbols are computed once, on the first finding
    # that needs them (as before, a run with no such finding computes none); a
    # type id is required by some rule exactly when it is in the union.
    required_by_any_rule: set[str] | None = None
    for finding in current_findings:
        if finding["id"] in used_finding_ids:
            continue
        type_id = _fact_type_id(finding["fact_id"])
        if type_id in bound_symbols or type_id in collect_names:
            continue
        # Only surface as input when some rule requires this type id as a
        # symbol — keeps marshalling from flooding the context with noise.
        # An attachment-rule.v1 citizen has no `requires` field; its own
        # analogous symbol surface is requirement.subtotals plus every
        # completeness answer symbol (base and branch-triggered) - the
        # legacy-path fallback must see those too, or a live Part III
        # answer assertion would never reach the run at all.
        if required_by_any_rule is None:
            required_by_any_rule = set()
            for rule in rules:
                required_by_any_rule.update(_rule_required_symbols(rule))
        required_by_rules = type_id in required_by_any_rule
        if not required_by_rules:
            continue
        fallback_matches.setdefault(type_id, []).append(finding)

    for type_id, type_matches in sorted(fallback_matches.items()):
        if len(type_matches) > 1 and not _agreeing_values(type_matches):
            unbound_inputs.add(type_id)
            continue
        finding = type_matches[0]
        inputs.append(
            InputFinding(
                symbol=type_id,
                value=finding["value"],
                finding_id=finding["id"],
                role=_input_role(finding),
            )
        )

    closure_records, current_horizons = marshal_closure_authority(
        state, currency, mappings
    )
    member_types = {_fact_type_id(finding["fact_id"]) for finding in current_findings}
    occupied_families = frozenset(
        str(row["family"]["id"])
        for mapping in mappings
        for row in mapping_family_rows(mapping)
        if pin_id(row.get("member_fact_type")) in member_types
    )

    return RunContext(
        run_id=run_id,
        rules=list(rules),
        parameters=dict(parameters),
        canon=dict(canon),
        inputs=inputs,
        sources=sources,
        layered_sources=layered_sources,
        unbound_inputs=frozenset(unbound_inputs),
        adoption_pin=dict(adoption_pin),
        governance_pins=[dict(p) for p in governance_pins],
        family_declarations=families,
        closure_mappings=mappings,
        closure_findings=list(closure_records),
        current_horizons=dict(current_horizons),
        occupied_families=occupied_families,
        unfinished_families=frozenset(unfinished_entries(
            families, {str(finding["fact_id"]) for finding in current_findings}, state,
        )),
        fact_types=ftypes,
        input_bindings=bindings,
        companion_presence_pairs=dict(companion_presence_pairs or {}),
        authorization=authorization,
        reporting_year=reporting_year,
        authoritative_acts=tuple(dict(act) for act in (authoritative_acts or ())),
        parameter_index={
            str(param_id): {
                str(version): dict(citizen)
                for version, citizen in versions.items()
                if isinstance(citizen, Mapping)
            }
            for param_id, versions in (parameter_index or {}).items()
            if isinstance(versions, Mapping)
        },
    )


def marshal_live_run_context(
    *,
    run_id: str,
    state: FindingState,
    currency: CurrencyView,
    rules: list[dict[str, Any]],
    parameters: dict[str, dict[str, Any]],
    canon: dict[str, dict[str, Any]],
    adoption_pin: dict[str, Any],
    governance_pins: list[dict[str, Any]],
    family_declarations: list[dict[str, Any]] | None = None,
    closure_mappings: list[dict[str, Any]] | None = None,
    fact_types: list[dict[str, Any]] | None = None,
    input_bindings: list[dict[str, Any]] | None = None,
    collect_source_names: list[str] | None = None,
    emission_only_source_names: list[str] | None = None,
    companion_presence_pairs: dict[str, str | list[str]] | None = None,
    authorization: Any | None = None,
    reporting_year: int | None = None,
    parameter_index: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
    claim_applicability: Sequence[Mapping[str, str]] | None = None,
    mortgage_payment_applicability: Sequence[Mapping[str, Any]] | None = None,
    authoritative_acts: Sequence[Mapping[str, Any]] | None = None,
) -> MarshalledRunContext:
    """Create the opaque marshalling result accepted by the production executor."""
    return MarshalledRunContext._mint(
        marshal_run_context(
            run_id=run_id,
            state=state,
            currency=currency,
            rules=rules,
            parameters=parameters,
            canon=canon,
            adoption_pin=adoption_pin,
            governance_pins=governance_pins,
            family_declarations=family_declarations,
            closure_mappings=closure_mappings,
            fact_types=fact_types,
            input_bindings=input_bindings,
            collect_source_names=collect_source_names,
            emission_only_source_names=emission_only_source_names,
            companion_presence_pairs=companion_presence_pairs,
            authorization=authorization,
            reporting_year=reporting_year,
            parameter_index=parameter_index,
            claim_applicability=claim_applicability,
            mortgage_payment_applicability=mortgage_payment_applicability,
            authoritative_acts=authoritative_acts,
        )
    )
