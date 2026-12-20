"""Live derivation entrypoint: runs consume facts, not inputs (ADR-0032 D3).

The production path admits only a closed ``run-request.v1`` (no value-bearing
members) and builds ``RunContext`` exclusively through the marshal-only
constructor from projected record state. The fixture adapter in
``runners/derive.py`` remains production-fenced: it is not importable as a
live path and cannot be reached through this module.
"""

from __future__ import annotations

import inspect
import json
from dataclasses import dataclass
from pathlib import Path
from contextlib import contextmanager
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Iterator, Mapping, Sequence, final

from packages.derivation.authorization import authorization_provenance
from packages.derivation.authorization_closure import Corpus
from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.marshal import ClaimApplicabilityMissing, marshal_live_run_context
from packages.derivation.package_validation import (
    CLOSURE_MAPPING_SCHEMAS,
    selection_activity_fact_pins,
    subject_result_read_symbols,
    v13_selection_declarations,
)
from packages.derivation.presentation_projection import PresentationModelError, build_presentation_model
from packages.derivation.production_executor import execute_and_record_marshaled, execute_marshaled
from packages.derivation.production_resolver import PublicationSurface, Refusal, resolve_production_package
from packages.derivation.records import RecordStream
from packages.derivation.shapes import (
    is_rule,
    is_rule_or_attachment,
)
from packages.derivation.subject_dispatch import (
    _iter_cds_member_names,
    distinguishing_identity_keys,
)
from packages.kernel.currency import CurrencyView
from packages.kernel.currency import compute_currency
from packages.kernel.facts import Fact
from packages.kernel.findings import FindingRecord, FindingState, companion_registry_for_package, project
from packages.kernel.schema_registry import SchemaRegistry
from packages.tax.loader import (
    domain_companion_presence_pairs,
    install_domain_companion_equalities,
    install_domain_companion_presence,
    install_domain_declaration_signal_contradictions,
    retired_sale_companions,
)
from packages.tax.ssa_benefits import validate_projected_source_boundary
from packages.derivation.live_workspace import LiveWorkspace, WorkspaceCapability, bootstrap_workspace
from packages.mypyc_compat import mypyc_attr

if TYPE_CHECKING:
    from packages.derivation.production_resolver import ResolvedGraph
    from packages.derivation.runner import Publication, RunContext, RunResult

RUN_REQUEST_SCHEMA = "run-request.v1"


@mypyc_attr(allow_interpreted_subclasses=True)
class LiveRunObserver:
    """Sees what a live run hands between its steps; the default does nothing.

    The seam for tests that read or disturb a run without patching its
    internals. Production never installs one. Install with
    :func:`observing_live_runs`. Each hook runs where the step it stands
    beside runs, so an exception it raises takes that step's path.
    """

    def before_material(self, resolved: ResolvedGraph) -> None:
        """Called before the resolved package is turned into run material."""

    def statement_inclusion_applicability(
        self, acts: Sequence[dict[str, Any]], registry: SchemaRegistry, state: FindingState,
        currency: CurrencyView, lattice: Mapping[str, Fact], readings: list[dict[str, str]],
    ) -> None:
        """See the exact inputs and readings at the statement applicability handoff."""

    def mortgage_payment_applicability(self, readings: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The comparison readings the run will marshal; may return others."""
        return readings

    def context(self, context: RunContext) -> None:
        """Called with the marshalled run context, before the run starts."""

    def after_start_record(self, run_id: str) -> None:
        """Called once the started record is appended, before the run executes."""

    def before_presentation(self, inputs: Mapping[str, Any]) -> None:
        """Called with the presentation projector's inputs, before it builds the model."""


_observer = LiveRunObserver()


def current_live_run_observer() -> LiveRunObserver:
    """The observer installed now, so a new one can pass calls on to it."""
    return _observer


@contextmanager
def observing_live_runs(observer: LiveRunObserver) -> Iterator[LiveRunObserver]:
    """Install ``observer`` for every ``live_coordinate_run`` in this process, then restore the previous one."""
    global _observer
    previous, _observer = _observer, observer
    try:
        yield observer
    finally:
        _observer = previous


class LiveRunError(Exception):
    """A live run request or marshalling step is inadmissible."""


@final
class TransportContractError(LiveRunError):
    """A required input declaration for subject transport violates the transport contract."""

    def __init__(self, detail: str, *, reason: str = "TRANSPORT_CONTRACT_ERROR") -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


F1099K_BOX1A_SUBJECT_ID = "tax.us.2025.f1099k.box1a-gross-amount"
F1099K_BOX1A_SUBJECT_VERSION = "v1"
F1099K_STATEMENT_IDENTITY_KEYS: tuple[str, ...] = ("payer", "statement", "tax-year")

F1099K_ALLOWED_PER_STATEMENT_INPUTS: frozenset[str] = frozenset({
    "tax.us.2025.f1099k.box4-federal-withholding",
    "tax.us.2025.f1099k.covers-only-single-item",
    "tax.us.2025.f1099k.acquired-by-purchase",
    "tax.us.2025.f1099k.primary-purpose-at-acquisition",
    "tax.us.2025.f1099k.exclusive-personal-use",
    "tax.us.2025.f1099k.digital-asset-involvement",
    "tax.us.2025.f1099k.agreed-item-price",
    "tax.us.2025.f1099k.shipping-arrangement",
    "tax.us.2025.f1099k.platform-fees",
    "tax.us.2025.f1099k.seller-paid-shipping",
    "tax.us.2025.f1099k.sales-tax-collected-by-platform",
    "tax.us.2025.f1099k.refund-amount",
    "tax.us.2025.f1099k.buyer-paid-shipping",
    "tax.us.2025.f1099k.cost-basis-known",
    "tax.us.2025.f1099k.purchase-cost",
    "tax.us.2025.f1099k.lasting-improvements-or-adjustments",
})


@final
@dataclass(frozen=True)
class LiveCoordinatorOutcome:
    """A capability-gated live attempt, with no repository-facing payload."""

    refusal: Refusal | None
    output_path: Path | None
    run_id: str | None
    # Additive: the confined presentation-model.v1 artifact path (Presentation
    # L2 Integration Grounding, Track 1). None on refusal, same as output_path.
    presentation_path: Path | None = None
    # Additive (Form 1098-E / Student Loan Interest milestone, Track 8): the
    # full in-memory publication list this run already computed, so a caller
    # can walk a real derived finding's own pin chain (packages/derivation/
    # explanation.py) without re-deriving anything or resorting to a
    # RunContext shortcut -- the two durable output files intentionally carry
    # only summarized dispositions (no `value`), which is enough for the
    # presentation projector but not for `explain()`'s node values. None on
    # refusal, same as output_path.
    publications: "tuple[Publication, ...] | None" = None
    current: bool | None = None
    authorization_status: str | None = None
    # Display-only data for the live viewer, available from this run's fold.
    f1099k_orphan_reviews: Mapping[str, Any] | None = None


_LINK_OPS: Final = ("link_coverage", "link_count")
_SHARED_KEY_COUNT_OPS: Final = ("shared_key_count",)
_REQUIRE_PAIRED_OPS: Final = ("require_paired",)
_COLLECT_CATEGORICAL_OPS: Final = ("collect_categorical_all_equal",)


def _op_nodes(expr: object, ops: tuple[str, ...]) -> list[dict[str, object]]:
    """Every dict under ``expr`` whose ``op`` is in ``ops``, parents first.

    The walk visits every dict value and list item of the raw expression, as
    each walker below did with its own recursive generator.
    """
    found: list[dict[str, object]] = []
    _op_nodes_into(expr, ops, found)
    return found


def _op_nodes_into(expr: object, ops: tuple[str, ...], found: list[dict[str, object]]) -> None:
    if isinstance(expr, dict):
        if expr.get("op") in ops:
            found.append(expr)
        for value in expr.values():
            _op_nodes_into(value, ops, found)
    elif isinstance(expr, list):
        for item in expr:
            _op_nodes_into(item, ops, found)


def _link_coverage_link_types(expr: object) -> list[str]:
    """``links`` from every link coverage or count node.

    ``reductions`` is not returned: it is not a collect name and not an
    emission name. The reduction row arrives as a same-run live source. The
    walk adds no source-family member and no closure read.
    """
    names: list[str] = []
    for node in _op_nodes(expr, _LINK_OPS):
        links = node.get("links")
        if isinstance(links, str) and links:
            names.append(links)
    return names


def _shared_key_count_fact_types(expr: object) -> list[str]:
    """``fact_type`` from every ``shared_key_count`` node (ADR 0077 Part 1).

    The counted rows are keyed sources the per-subject dispatcher reads by
    name. Without them in the run's sources every count would silently be
    zero. Not a collect name: the rows are counted, never summed.
    """
    names: list[str] = []
    for node in _op_nodes(expr, _SHARED_KEY_COUNT_OPS):
        fact_type = node.get("fact_type")
        if isinstance(fact_type, str) and fact_type:
            names.append(fact_type)
    return names


def _require_paired_fact_types(expr: object) -> list[str]:
    """The withholding fact type and each income fact type, per node.

    The rows are keyed sources. A name already collected stays a collect
    name; this walk only admits a name the families do not already collect.
    """
    names: list[str] = []
    for node in _op_nodes(expr, _REQUIRE_PAIRED_OPS):
        withholding = node.get("withholding")
        if isinstance(withholding, str) and withholding:
            names.append(withholding)
        income = node.get("income")
        if isinstance(income, list):
            for name in income:
                if isinstance(name, str) and name:
                    names.append(name)
    return names


@final
@dataclass(frozen=True)
class RunMaterial:
    """Runner inputs compiled from one validated package's members."""

    rules: list[dict[str, Any]]
    parameters: dict[str, dict[str, Any]]
    families: list[dict[str, Any]]
    mappings: list[dict[str, Any]]
    fact_types: list[dict[str, Any]]
    bindings: list[dict[str, Any]]
    collect_names: list[str]
    emission_only_names: tuple[str, ...]
    parameter_index: dict[str, dict[str, dict[str, Any]]]


@final
@mypyc_attr(native_class=False)
class _ResolvedRunMaterial(tuple[
    list[dict[str, Any]],
    dict[str, dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[str],
]):
    """Seven runner fields, plus the emission-only source names.

    Unpacking still yields rules, parameters, families, mappings, fact
    types, input bindings, and collect names. ``emission_only_names`` is
    not one of those seven: a caller that only reads collect names is
    unchanged, and a link type admitted only for coverage is not a collect
    name.
    """

    emission_only_names: tuple[str, ...]
    parameter_index: dict[str, dict[str, dict[str, Any]]]

    def __new__(
        cls,
        rules: list[dict[str, Any]],
        parameters: dict[str, dict[str, Any]],
        families: list[dict[str, Any]],
        mappings: list[dict[str, Any]],
        fact_types: list[dict[str, Any]],
        bindings: list[dict[str, Any]],
        collect_names: list[str],
        emission_only_names: list[str],
        parameter_index: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
    ) -> _ResolvedRunMaterial:
        material = tuple.__new__(
            cls,
            (rules, parameters, families, mappings, fact_types, bindings, collect_names),
        )
        material.emission_only_names = tuple(emission_only_names)
        material.parameter_index = {
            str(param_id): {
                str(version): dict(citizen)
                for version, citizen in versions.items()
            }
            for param_id, versions in (parameter_index or {}).items()
        }
        return material


def _collect_categorical_names(expr: object) -> list[str]:
    """``name`` values from every ``collect_categorical_all_equal`` node.

    Track 6b repair (f1098e-student-loan-interest-agi): a rule reading a
    per-member categorical witness via this op needs its fact type
    registered as a collect source name the same way a `source-family.v1`
    member predicate is, or ``marshal.py`` would never populate
    ``env.sources`` for it. Unlike a family's member predicate, this is a
    per-rule declaration inside `when`/`value`, so it is discovered by
    walking the rule content directly rather than from a family citizen.
    """
    names: list[str] = []
    for node in _op_nodes(expr, _COLLECT_CATEGORICAL_OPS):
        name = node.get("name")
        if isinstance(name, str):
            names.append(name)
    return names


def _parameters_by_exact_version(
    members: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, dict[str, Any]]]]:
    """Split parameters into the id-keyed map and the exact ``(id, version)`` index.

    The id-keyed map holds a citizen only when that id has one version, and
    nothing else. Every version lives in the index.
    """
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    for member in members:
        if member.get("schema") != "parameter-declaration.v1":
            continue
        grouped.setdefault(str(member["id"]), {})[str(member["version"])] = dict(member)
    parameters: dict[str, dict[str, Any]] = {}
    for param_id, versions in grouped.items():
        if len(versions) == 1:
            parameters[param_id] = next(iter(versions.values()))
    return parameters, grouped


def compile_run_material(
    resolved_members: Sequence[dict[str, Any]],
    input_bindings: Sequence[dict[str, Any]],
    companion_pairs: dict[str, Any],
) -> RunMaterial:
    """Compile runner inputs from an exclusive graph and its companion pairs."""
    members = list(resolved_members)
    # ADR-0036: an attachment citizen is interpreted directly from its
    # declarative requirement/itemizations/completeness structure (by
    # `_Run.attempt_attachment`, not `evaluate()`) but shares the same
    # saturation loop and ledger as every rule-artifact schema, so it
    # belongs in the same `rules` material the runner saturates over.
    rules = [
        member for member in members
        if is_rule_or_attachment(member)
    ]
    parameters, parameter_index = _parameters_by_exact_version(members)
    families = [member for member in members if member.get("schema") == "source-family.v1"]
    mappings = [member for member in members if member.get("schema") in CLOSURE_MAPPING_SCHEMAS]
    fact_types = [fact for member in members if member.get("schema") == "bundle.v1" for fact in member.get("fact_types", [])]
    # Track 5c (ADR-0076 Part 1/2 live path): package validation accepts a
    # standalone ``fact-type.v2`` member (not only a bundle-contained one --
    # a v11 rule's ``subject``/``joined`` pin resolves against exactly that
    # surface, per `package_validation`'s own fact-surface compilation).
    # Every declared version of an id is kept: de-duplicate only identical
    # (id, version) entries, never collapse to "first by id" -- runtime
    # identity reads (``subject_dispatch._identity_names``) resolve the
    # exact pinned version, and collapsing here would silently discard the
    # very declaration a rule pins.
    _fact_type_keys = {(ft.get("id"), ft.get("version")) for ft in fact_types}
    for member in members:
        if member.get("schema") != "fact-type.v1":
            continue
        key = (member.get("id"), member.get("version"))
        if key in _fact_type_keys:
            continue
        _fact_type_keys.add(key)
        fact_types.append(member)
    collect_names = [family["member_predicate"]["fact_type"] for family in families]
    # Companion authorities for collected members must be marshaled as sources
    # so derivation pins can form ADR-0010 displacement edges (box-13 / box-9).
    # Fail closed: a loader or pair-map failure must not silently drop companions
    # and leave dependent derivations unpinned (box-9 / box-13 displacement).
    if not isinstance(companion_pairs, dict):
        raise LiveRunError(
            f"domain companion-presence pairs must be a mapping; got {type(companion_pairs)!r}"
        )
    extra: list[str] = []
    for sub, comp in companion_pairs.items():
        if sub not in collect_names:
            continue
        companions = [comp] if isinstance(comp, str) else list(comp or ())
        for companion in companions:
            if (
                isinstance(companion, str)
                and companion
                and companion not in collect_names
                and companion not in extra
            ):
                extra.append(companion)
    collect_names = list(collect_names) + extra
    # Track 6b repair: any rule reading a per-member categorical witness via
    # collect_categorical_all_equal needs its fact type registered as a
    # collect source name too, or marshal.py would never populate
    # env.sources for it (see _collect_categorical_names above).
    for rule in rules:
        expressions = [rule.get("when"), rule.get("value")]
        declared_reads: set[str] = set()
        # ADR 0077 Part 4: a v13 selection's expressions sit under its paths
        # and default. An undeclared collect there reads sources the same
        # way; a symbol the declaration reads through
        # ``reads_subject_results`` is a same-run result, not a source.
        for declaration in v13_selection_declarations(rule):
            expressions.extend((declaration.get("when"), declaration.get("value")))
            declared_reads.update(subject_result_read_symbols(declaration))
        for expression in expressions:
            for name in _collect_categorical_names(expression):
                if name not in collect_names and name not in declared_reads:
                    collect_names.append(name)
    # link_coverage/link_count emit ``links`` only, and not as a collect name. The
    # walk is value only. A name already collected (a family member, for
    # example) stays on ``collect_names`` and keeps that exclusion.
    # ``reductions`` is on neither list.
    emission_only: list[str] = []
    for rule in rules:
        for name in _link_coverage_link_types(rule.get("value")):
            if name not in collect_names and name not in emission_only:
                emission_only.append(name)
        for name in _shared_key_count_fact_types(rule.get("value")):
            if name not in collect_names and name not in emission_only:
                emission_only.append(name)
    for rule in rules:
        expressions = [rule.get("when"), rule.get("value")]
        for declaration in v13_selection_declarations(rule):
            expressions.extend((declaration.get("when"), declaration.get("value")))
        for expression in expressions:
            for name in _require_paired_fact_types(expression):
                if name not in collect_names and name not in emission_only:
                    emission_only.append(name)
    # ADR-0076 Parts 1/2 (Track 5c): a v11 rule's own ``subject`` and
    # ``joined`` fact types are keyed sources -- the per-subject dispatcher
    # (`subject_dispatch.py`) reads every subject row and every joined row
    # by name from `sources`, never from a collected scalar. Neither is a
    # collect name: a subject/joined row is never summed, averaged, or read
    # as an ordinary member of a source family, and marking it a collect
    # name would additionally mark its finding "used" (Track 4's option B),
    # changing what the legacy scalar fallback binds for an unrelated rule
    # that happens to share the same fact-type id. No artificial source
    # family and no added ``ref`` is needed: the walk is the rule's own
    # declared pins, structurally, the same way link_coverage's ``links``
    # is found above.
    for rule in rules:
        if not is_rule(rule):
            continue
        for pin_field in ("subject", "joined"):
            pin = rule.get(pin_field)
            if not isinstance(pin, dict):
                continue
            pin_id = pin.get("id")
            if isinstance(pin_id, str) and pin_id and pin_id not in collect_names and pin_id not in emission_only:
                emission_only.append(pin_id)
    # ADR 0077 Part 4: activity is a current-source predicate even when its
    # fact type appears nowhere in an expression. Emit those rows as sources
    # so the runner can see them. They are emission-only, never collect
    # names, so registering them binds no scalar and marks no finding used.
    for rule in rules:
        for declaration in v13_selection_declarations(rule):
            activity = declaration.get("activity")
            if not isinstance(activity, Mapping) or activity.get("kind") != "source_nonempty":
                continue
            for fact_pin in selection_activity_fact_pins(activity):
                fact_id = fact_pin.get("id")
                if isinstance(fact_id, str) and fact_id and fact_id not in collect_names and fact_id not in emission_only:
                    emission_only.append(fact_id)
    # ADR-0070: the supportability rule reads pairing / acquisition /
    # report sources by pinned fact id, not by an ordinary symbol binding.
    from packages.tax.supportability import COLLECT_SOURCE_NAMES, RULE_ID
    if any(rule.get("id") == RULE_ID for rule in rules):
        for name in COLLECT_SOURCE_NAMES:
            if name not in collect_names:
                collect_names.append(name)

    # ADR-0071: the two pairing-scoped consequence rules read the same way.
    from packages.tax.pairing_consequences import (
        is_pairing_scoped_consequence_rule,
        pairing_scoped_collect_source_names,
    )

    if any(is_pairing_scoped_consequence_rule(rule) for rule in rules):
        for name in pairing_scoped_collect_source_names():
            if name not in collect_names:
                collect_names.append(name)

    from packages.tax.nominee_consequences import (
        COLLECT_SOURCE_NAMES as NOMINEE_COLLECT_SOURCE_NAMES,
        RULE_ID as NOMINEE_RULE_ID,
    )

    if any(rule.get("id") == NOMINEE_RULE_ID for rule in rules):
        for name in NOMINEE_COLLECT_SOURCE_NAMES:
            if name not in collect_names:
                collect_names.append(name)

    from packages.tax.identity_association import collect_source_names as association_names

    if any(
        rule.get("id") == RULE_ID or is_pairing_scoped_consequence_rule(rule)
        for rule in rules
    ):
        for name in association_names():
            if name not in collect_names:
                collect_names.append(name)

    # Track 1: Generalize per-subject input discovery. Emits required raw inputs
    # for subject-scoped rules as SourceFact rows so subject_dispatch can bind
    # them directly by shared keys, never from the run-wide environment.
    # Form 1099-K preserves its explicit bounded fail-closed contract.
    binding_by_symbol = {
        b.get("symbol"): b
        for b in input_bindings
        if isinstance(b, Mapping) and isinstance(b.get("symbol"), str)
    }
    ft_by_id_version = {
        (ft.get("id"), ft.get("version")): ft
        for ft in fact_types
        if isinstance(ft, Mapping)
    }

    for rule in rules:
        subj = rule.get("subject")
        if not (isinstance(subj, Mapping) and "id" in subj):
            continue

        if (
            subj.get("id") == F1099K_BOX1A_SUBJECT_ID
            and subj.get("version") == F1099K_BOX1A_SUBJECT_VERSION
        ):
            for req_sym in rule.get("requires", []):
                if not isinstance(req_sym, str):
                    continue

                binding = binding_by_symbol.get(req_sym)
                if binding is None and req_sym not in F1099K_ALLOWED_PER_STATEMENT_INPUTS:
                    continue

                if req_sym not in F1099K_ALLOWED_PER_STATEMENT_INPUTS:
                    raise TransportContractError(
                        f"subject-scoped rule {rule.get('id')} requires input binding {req_sym!r} "
                        f"outside allowed per-statement input set"
                    )

                if binding is None:
                    raise TransportContractError(
                        f"subject-scoped rule {rule.get('id')} requires allowed input {req_sym!r} "
                        f"with no matching input binding in package"
                    )

                bound_ft = binding.get("fact_type")
                if not isinstance(bound_ft, Mapping):
                    raise TransportContractError(
                        f"input binding for {req_sym!r} has malformed fact_type descriptor"
                    )
                if binding.get("symbol") != bound_ft.get("id"):
                    raise TransportContractError(
                        f"input binding for {req_sym!r} uses alias: symbol {binding.get('symbol')!r} "
                        f"!= fact_type.id {bound_ft.get('id')!r}"
                    )

                if binding.get("mode") != "optional_default":
                    raise TransportContractError(
                        f"input binding for {req_sym!r} mode is {binding.get('mode')!r}, "
                        f"expected 'optional_default'"
                    )
                if bound_ft.get("version") != "v1":
                    raise TransportContractError(
                        f"input binding for {req_sym!r} fact_type version is {bound_ft.get('version')!r}, "
                        f"expected 'v1'"
                    )

                ft_decl = ft_by_id_version.get((bound_ft.get("id"), bound_ft.get("version")))
                if ft_decl is None:
                    raise TransportContractError(
                        f"fact type declaration for {bound_ft.get('id')!r}@{bound_ft.get('version')!r} not found"
                    )
                decl_keys = tuple(
                    k["name"] if isinstance(k, Mapping) and "name" in k else str(k)
                    for k in (ft_decl.get("identity_keys") or ())
                )
                if decl_keys != F1099K_STATEMENT_IDENTITY_KEYS:
                    raise TransportContractError(
                        f"fact type {bound_ft.get('id')!r} identity keys {decl_keys!r} "
                        f"do not match expected statement keys {list(F1099K_STATEMENT_IDENTITY_KEYS)!r}"
                    )

                if req_sym not in collect_names and req_sym not in emission_only:
                    emission_only.append(req_sym)
            continue

        subj_id = subj.get("id")
        subj_ver = subj.get("version")
        subj_ft = ft_by_id_version.get((subj_id, subj_ver))
        if subj_ft is None:
            subj_ft = next((ft for ft in fact_types if ft.get("id") == subj_id), None)
        if subj_ft is None:
            continue
        subj_keys = distinguishing_identity_keys(subj_ft)
        if not subj_keys:
            continue

        candidate_symbols = [s for s in rule.get("requires", []) if isinstance(s, str)]
        for name in _iter_cds_member_names(rule.get("when")):
            if name not in candidate_symbols:
                candidate_symbols.append(name)
        for name in _iter_cds_member_names(rule.get("value")):
            if name not in candidate_symbols:
                candidate_symbols.append(name)

        for req_sym in candidate_symbols:
            binding = binding_by_symbol.get(req_sym)
            req_ft = None
            if binding is not None:
                b_ft = binding.get("fact_type")
                if isinstance(b_ft, Mapping):
                    req_ft = ft_by_id_version.get((b_ft.get("id"), b_ft.get("version")))
            if req_ft is None:
                req_ft = ft_by_id_version.get((req_sym, "v1"))
            if req_ft is None:
                req_ft = next((ft for ft in fact_types if ft.get("id") == req_sym), None)
            if req_ft is None:
                continue

            req_keys = distinguishing_identity_keys(req_ft)
            if subj_keys & req_keys:
                if req_sym not in collect_names and req_sym not in emission_only:
                    emission_only.append(req_sym)

    emission_only = [name for name in emission_only if name not in collect_names]
    return RunMaterial(
        rules=rules,
        parameters=parameters,
        families=families,
        mappings=mappings,
        fact_types=fact_types,
        bindings=list(input_bindings),
        collect_names=collect_names,
        emission_only_names=tuple(emission_only),
        parameter_index=parameter_index,
    )


def _resolved_run_material(
    graph: Any, companion_pairs: dict[str, Any] | None = None,
) -> _ResolvedRunMaterial:
    """Compatibility for test callers that unpack the seven original fields."""
    material = compile_run_material(
        graph.resolved_members,
        graph.package["input_bindings"],
        domain_companion_presence_pairs() if companion_pairs is None else companion_pairs,
    )
    return _ResolvedRunMaterial(
        material.rules, material.parameters, material.families, material.mappings,
        material.fact_types, material.bindings, material.collect_names,
        list(material.emission_only_names), material.parameter_index,
    )


def _statement_inclusion_applicability(
    acts: Sequence[dict[str, Any]],
    registry: SchemaRegistry,
    state: FindingState,
    currency: CurrencyView,
) -> list[dict[str, str]]:
    """The applicability reading the ADR 0077 Part 5 replay rule consults.

    The private shared row computation consumes the exact live projection,
    currency and its state-derived lattice. The public cold API remains for
    readers without this invocation-local observation. This runs only when a
    current statement inclusion exists; otherwise the empty reading marshals
    the same as today.
    """
    from packages.kernel.facts import facts_of
    from packages.tax.sli_relationship_recording import (
        STATEMENT_INCLUSION,
        _claim_applicability_from_current,
    )

    prefix = f"{STATEMENT_INCLUSION}|"
    if not any(
        isinstance(row, (dict, FindingRecord)) and str(row.get("fact_id", "")).startswith(prefix)
        for finding_id, row in state.findings.items()
        if finding_id in currency.current_finding_ids
    ):
        return []
    lattice = facts_of(state.fact_state)
    readings = _claim_applicability_from_current(acts, registry, state, currency, lattice)
    _observer.statement_inclusion_applicability(acts, registry, state, currency, lattice, readings)
    return readings


def _mortgage_payment_comparison_applicability(
    acts: Sequence[dict[str, Any]],
    registry: Any,
    state: FindingState,
    currency: CurrencyView,
) -> list[dict[str, Any]]:
    """Read comparison provenance from the coordinator's one current projection."""
    from packages.kernel.facts import facts_of
    from packages.tax.mortgage_borrowing_recording import current_mortgage_payment_comparison_applicability

    if not any(
        finding_id in currency.current_finding_ids and
        str(finding.get("fact_id", "")).startswith("tax.us.2025.mortgage.report-payment-")
        for finding_id, finding in state.findings.items()
    ):
        return []
    lattice = facts_of(state.fact_state)
    return current_mortgage_payment_comparison_applicability(
        acts, registry, state=state, currency=currency, lattice=lattice)


def live_coordinate_run(
    capability: WorkspaceCapability,
    *,
    repo_root: Path,
    authoritative_acts: Sequence[Mapping[str, Any]],
    workspace_revision: int,
    run_scope: Mapping[str, str],
    scope_user: str,
    request: Mapping[str, Any],
    run_id: str,
    governance_pins: Sequence[Mapping[str, Any]],
    surface: PublicationSurface,
    output_name: str,
    schemas: DerivationSchemas | None = None,
) -> LiveCoordinatorOutcome:
    """Run the one production path from capability, record, and resolved graph.

    There is intentionally no caller package, catalog, path, raw context,
    fixture adapter, or direct ``runner.run`` parameter. A resolver refusal
    returns before the record stream is opened, so it cannot manufacture a
    run account. All durable output remains below ``LiveWorkspace``.
    """
    schemas = schemas or DerivationSchemas()
    workspace: LiveWorkspace = bootstrap_workspace(capability, repo_root=repo_root)
    guards = workspace.install_envelope_guards()
    # A live coordinator cannot silently choose a --no-verify/raw-transport
    # route: both installed gates are entered before any run record or output.
    workspace.guarded_commit(guards, ())
    workspace.guarded_push(guards, ())
    resolved = resolve_production_package(
        authoritative_acts, run_scope=run_scope, scope_user=scope_user,
        workspace_revision=workspace_revision, surface=surface, schemas=schemas,
    )
    if isinstance(resolved, Refusal):
        return LiveCoordinatorOutcome(refusal=resolved, output_path=None, run_id=None)
    validate_run_request(request, schemas)
    # Domain companion-presence pairs (B12-C3 box-13; B8-C2 box-9) and
    # declaration/signal contradictions (including Path A no-f1099int vs box-8)
    # live on tax_registry(); production projection must install the same maps
    # so live-path admission matches the domain registry.
    install_domain_companion_presence(schemas.registry)
    install_domain_companion_equalities(schemas.registry)
    install_domain_declaration_signal_contradictions(schemas.registry)
    # ADR-0082: companion admission belongs to the package being run. The
    # package is the one the resolver selected above, not a scan of the log, so
    # admission here and the pins below use the maps of the package that will
    # read the statements.
    run_registry = companion_registry_for_package(
        schemas.registry, (resolved.package["id"], resolved.package["version"])
    )
    run_acts = tuple(dict(act) for act in authoritative_acts)
    state = project(run_acts, run_registry)
    # ADR-0073 Decision 5 / substrate unit: the SSA source boundary reads
    # the same full projection every other kernel reader uses, not a
    # withdrawn-fact-id-only channel that could not see a retracted
    # finding, an entity-superseded statement, or a migration-superseded
    # fact type. Currency is computed once, here, and reused below.
    currency = compute_currency(state)
    retired_amounts = retired_sale_companions(resolved.package["id"], resolved.package["version"])
    if retired_amounts and any(
        state.findings[fid].fact_id.partition("|")[0] in retired_amounts
        for fid in currency.current_finding_ids if fid in state.findings
    ):
        return LiveCoordinatorOutcome(
            refusal=Refusal(reason="RETIRED_SALE_COMPANION",
                            detail="This core requires sale amounts to be recorded on the sale."),
            output_path=None, run_id=None,
        )
    validate_projected_source_boundary(state.findings.values(), currency.current_finding_ids)
    try:
        _observer.before_material(resolved)
        material = compile_run_material(
            resolved.resolved_members, resolved.package["input_bindings"],
            run_registry.companion_presence_pairs,
        )
    except TransportContractError as exc:
        return LiveCoordinatorOutcome(
            refusal=Refusal(reason=exc.reason, detail=exc.detail),
            output_path=None,
            run_id=None,
            presentation_path=None,
        )
    rules, fact_types = material.rules, material.fact_types
    retired = state.fact_state.retired_fact_type_ids
    if retired:
        fact_types = [ft for ft in fact_types if ft.get("id") not in retired]
    authorization = _resolve_run_authorization(
        authoritative_acts,
        run_scope=run_scope,
        scope_user=scope_user,
        rules=rules,
        corpus={(member["id"], member["version"]): member for member in resolved.resolved_members},
        package=resolved.package,
    )
    # ADR-0068: the run's own reporting-year context for
    # ``packages.tax.identity_association.associate`` (via
    # ``try_publish_on_run``), read from the same ``run_scope`` this
    # coordinator already threads for package resolution and standing
    # authorization above -- never a new, separately-asked value. Absent or
    # blank is honestly ``None`` (no reporting-year context), not a guess.
    reporting_year_str = run_scope.get("year")
    reporting_year = int(reporting_year_str) if reporting_year_str else None
    context = marshal_live_run_context(
        run_id=run_id, state=state, currency=currency, rules=rules, parameters=material.parameters,
        claim_applicability=_statement_inclusion_applicability(
            run_acts, run_registry, state, currency),
        mortgage_payment_applicability=_observer.mortgage_payment_applicability(
            _mortgage_payment_comparison_applicability(run_acts, run_registry, state, currency)),
        canon=load_canon(schemas),
        adoption_pin={"role": "adoption", "id": resolved.package["id"], "version": resolved.package["version"]},
        governance_pins=[dict(pin) for pin in governance_pins],
        family_declarations=material.families, closure_mappings=material.mappings, fact_types=fact_types,
        input_bindings=material.bindings, collect_source_names=material.collect_names,
        emission_only_source_names=list(material.emission_only_names),
        companion_presence_pairs=dict(run_registry.companion_presence_pairs),
        authorization=authorization,
        reporting_year=reporting_year,
        parameter_index=material.parameter_index,
        authoritative_acts=run_acts,
    )
    _observer.context(context._context)
    # The nominee coordinator has a deliberately bounded identity policy.  It
    # consumes only the current report/allocation sources marshalled for the
    # adopted v38 graph, so validate that exact set before reserving outputs or
    # opening the derivation record stream.  A malformed rendered identity is
    # a typed live refusal, never an exception that can strand an open run.
    from packages.tax.nominee_consequences import (
        NomineeIdentityError,
        RULE_ID as NOMINEE_RULE_ID,
        validate_nominee_identity_sources,
    )

    if any(rule.get("id") == NOMINEE_RULE_ID for rule in rules):
        try:
            validate_nominee_identity_sources(
                context._context.sources,
                reporting_year=reporting_year,
            )
        except NomineeIdentityError as identity_error:  # not ``exc``: mypyc types a name once per function
            return LiveCoordinatorOutcome(
                refusal=Refusal(reason="NOMINEE_IDENTITY", detail=str(identity_error)),
                output_path=None,
                run_id=None,
                presentation_path=None,
            )

    # Resolve the declared destinations only after all pre-run checks.  An
    # invalid/escaping request is a residency refusal, not a run that can
    # create a started/completed account.
    output_path = workspace.reserve_live_output_path(Path("outputs") / output_name)
    presentation_path = workspace.reserve_live_output_path(
        Path("outputs") / f"{Path(output_name).stem}.presentation.json"
    )
    stream = RecordStream(workspace.live_output_path(Path("records")), schemas)
    result = execute_and_record_marshaled(
        context, schemas, stream, workspace_revision=workspace_revision,
        adopted_packages={resolved.package["id"]},
        start_record_id=f"record:{run_id}:started", completion_record_id=f"record:{run_id}:completed",
    )
    # Construct and validate the presentation model before writing any durable
    # output. A projector rejection (missing/ambiguous join, unknown
    # disposition, invalid numeric publication, untraceable lineage) must not
    # leave a completed-looking result file or a stranded empty presentation
    # artifact behind (Track 1 repair, Finding 1) — the derivation record
    # stream may still accurately retain the run it recorded; only these two
    # reserved output files are this repair's concern.
    try:
        presentation_inputs: dict[str, Any] = dict(
            run_id=result.run_id,
            resolved_members=resolved.resolved_members,
            state=state,
            publications=result.publications,
            dispositions=result.dispositions,
            authorization=authorization_provenance(authorization),
            workspace_revision=workspace_revision,
            symbol_fact_types={b["symbol"]: b["fact_type"]["id"] for b in resolved.package.get("input_bindings", [])
                               if isinstance(b.get("symbol"), str) and isinstance(b.get("fact_type"), dict)},
            adopted_package=(resolved.package["id"], resolved.package["version"]),
            current_finding_ids=currency.current_finding_ids,
            authoritative_acts=run_acts,
        )
        _observer.before_presentation(MappingProxyType(presentation_inputs))
        model = build_presentation_model(**presentation_inputs)
    except PresentationModelError:
        output_path.unlink(missing_ok=True)
        presentation_path.unlink(missing_ok=True)
        raise

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps({
        "run_id": result.run_id, "stop_reason": result.stop_reason,
        "dispositions": result.dispositions,
        # Persisted so a reader of this durable file can recover the standing
        # authority, its status, or which grant it came from, without relying
        # on the in-memory `LiveCoordinatorOutcome` alone.
        "current": authorization.admitted,
        "authorization_status": authorization.status,
        "authorization_grant_id": authorization.grant_id,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    presentation_path.write_text(json.dumps(model, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    from packages.tax.f1099k_box4 import CORES as F1099K_BOX4_CORES

    orphan_reviews = None
    if (resolved.package["id"], resolved.package["version"]) in F1099K_BOX4_CORES:
        from packages.tax.f1099k_statement_review import f1099k_orphan_reviews_for_page

        orphan_reviews = f1099k_orphan_reviews_for_page(state, currency.current_finding_ids, model["questionGroups"])
    return LiveCoordinatorOutcome(
        refusal=None, output_path=output_path, run_id=run_id, presentation_path=presentation_path,
        publications=tuple(result.publications),
        current=result.current,
        authorization_status=result.authorization_status,
        f1099k_orphan_reviews=orphan_reviews,
    )


def _resolve_run_authorization(
    acts: Sequence[Mapping[str, Any]],
    *,
    run_scope: Mapping[str, str],
    scope_user: str,
    rules: Sequence[dict[str, Any]],
    corpus: Corpus,
    package: Mapping[str, Any],
) -> Any:
    """Always resolve standing authorization -- absence is explicit, not unbound.

    An act log with no grant/end acts still resolves through the same fold:
    ``authorization.resolve`` falls through every precedence case to
    ``STATUS_ABSENT`` when there is no live grant at this ``(subject, year)``
    key. The prior behavior returned ``None`` here, which `runner.py`'s
    `result()` then read as an unconditional `current=True` -- absence may
    still permit the calculation (tax arithmetic is unaffected, matching the
    suspend/withdraw invariant this milestone already established), but it
    must never silently supply currentness that the standing-authorization
    model assigns only to an actual admitted grant.

    The calculation subject is ``scope_user`` -- the workspace actor this
    run's authoritative-package selection is already independently scoped
    to (``production_resolver.select_current_adoption`` admits only
    ``act-package-adoption.v1`` acts by this same actor, per Decision 1).
    It is supplied by the caller before any act log is folded, never
    derived from the grants being checked: picking whichever subject a
    grant happens to name and then resolving that same grant against
    itself would always admit, defeating the check entirely.

    ``root_rule_ids`` is the actually-executed root passed to
    ``resolve_for_composition``: the package's own declared entrypoints
    (the fixed roots ``package_validation.py``'s reachability BFS starts
    from), restricted to the rule-schema members this run actually
    resolved -- not every resolved rule. Every resolved rule is that BFS's
    *output* (the whole reachable closure), not the calculation's roots;
    rooting the re-authorization boundary there collapses back to a
    whole-package digest, exactly what ADR-0069 Decision 5 rejects.

    Production resolves and publishes every entrypoint in
    ``root_rule_ids`` regardless of any
    ``calculation-scope-declaration`` act on the log (there is no
    run-request field able to select one calculation, ADR-0032 Decision 3),
    so ``root_rule_ids`` is never replaced by a declared scope -- only
    widened by one (``authorization.resolve_for_composition``). A
    declaration can still shield a *genuinely unrelated* entrypoint the
    package resolves but this run does not execute (see
    ``root_rule_ids`` above -- it is already restricted to resolved rule
    members), but it can never narrow the boundary below what this run
    actually executes and publishes.
    """
    from packages.derivation.authorization import resolve_for_composition

    subject_id = scope_user
    tax_year = str(run_scope.get("year", ""))
    entrypoint_ids = {
        entry["id"] for entry in package.get("entrypoints", [])
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }
    root_rule_ids = {rule["id"] for rule in rules if rule["id"] in entrypoint_ids}
    return resolve_for_composition(
        acts,
        subject_id=subject_id,
        tax_year=tax_year,
        root_rule_ids=root_rule_ids,
        corpus=dict(corpus),
        package=package,
    )


def validate_run_request(request: Mapping[str, Any], schemas: DerivationSchemas) -> None:
    """Admit a closed run-request.v1. Value-bearing members are schema-rejected."""
    schemas.validate(RUN_REQUEST_SCHEMA, dict(request))


def live_run(
    request: Mapping[str, Any],
    *,
    run_id: str,
    state: FindingState,
    currency: CurrencyView,
    rules: Sequence[dict[str, Any]],
    parameters: Mapping[str, dict[str, Any]],
    canon: Mapping[str, dict[str, Any]],
    adoption_pin: Mapping[str, Any],
    governance_pins: Sequence[Mapping[str, Any]],
    schemas: DerivationSchemas,
    family_declarations: Sequence[dict[str, Any]] | None = None,
    closure_mappings: Sequence[dict[str, Any]] | None = None,
    fact_types: Sequence[dict[str, Any]] | None = None,
    input_bindings: Sequence[Mapping[str, Any]] | None = None,
    collect_source_names: Sequence[str] | None = None,
    emission_only_source_names: Sequence[str] | None = None,
    companion_presence_pairs: Mapping[str, str] | None = None,
    parameter_index: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
) -> RunResult:
    """Execute one live run from record state only.

    Signature deliberately omits ``inputs``, ``sources``, ``InputFinding``, and
    any raw-value channel. A caller cannot hand-assemble ghost findings into
    this entrypoint — the only path to evaluator input is
    :func:`marshal_run_context`.

    It receives no acts, so it cannot read statement-inclusion applicability
    (ADR 0077 Part 5). A state holding a current statement inclusion is
    refused with ``LiveRunError``; ``live_coordinate_run`` is its route.
    """
    validate_run_request(request, schemas)
    try:
        ctx = marshal_live_run_context(
            run_id=run_id,
            state=state,
            currency=currency,
            rules=list(rules),
            parameters=dict(parameters),
            canon=dict(canon),
            adoption_pin=dict(adoption_pin),
            governance_pins=[dict(p) for p in governance_pins],
            family_declarations=list(family_declarations or ()),
            closure_mappings=list(closure_mappings or ()),
            fact_types=list(fact_types or ()),
            input_bindings=[dict(b) for b in (input_bindings or ())],
            collect_source_names=list(collect_source_names or ()),
            emission_only_source_names=list(emission_only_source_names or ()),
            companion_presence_pairs=dict(companion_presence_pairs or {}),
            parameter_index=parameter_index,
        )
    except ClaimApplicabilityMissing as exc:
        raise LiveRunError(f"live_run cannot read statement-inclusion applicability: {exc}") from exc
    return execute_marshaled(ctx, schemas)


def live_entrypoint_accepts_raw_inputs() -> bool:
    """Structural probe: does the live signature admit a raw-input parameter?

    Used by the ADR-0032 reachability kill-test. Returns False when the live
    entrypoint has no parameter that could carry hand-assembled InputFinding
    / SourceFact / raw value payloads.
    """
    params = inspect.signature(live_run).parameters
    forbidden = {
        "inputs",
        "sources",
        "raw_inputs",
        "input_findings",
        "source_facts",
        "values",
        "scenario",
    }
    return bool(forbidden.intersection(params))


__all__ = [
    "RUN_REQUEST_SCHEMA",
    "LiveRunError",
    "LiveCoordinatorOutcome",
    "live_coordinate_run",
    "live_entrypoint_accepts_raw_inputs",
    "live_run",
    "validate_run_request",
]
