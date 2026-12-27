"""The saturation runner: derivation becomes executable.

Eligibility is read from declared state (a rule fires when its `requires` are
all present); the runner saturates to a fixpoint, publishing each derived
value as a `derived-finding.v1` through a `derived-publication-act`
(ADR-0007/0009). Pins are built from what evaluation actually read (the
AccessLog) plus the run's adoption and governance identity — and those
identities are *passed in* as versioned inputs, never minted as constants
here (ADR-0007 decision 4; the pins audit test enforces it). Ids are
content-addressed over canonical payloads (decision 5) so a re-run or a
shuffled evaluation order yields byte-identical findings.

Blocking is contained and categorized (ADR-0006 decision 8): a rule whose
dependency never arrives, whose value is present-but-invalid, or whose empty
source set is unclosed is recorded — the run still saturates the rest. The
completion record distinguishes published, inapplicable (false guard), and
blocked dispositions (ADR-0008 decision 4).
"""

from __future__ import annotations

import json
from typing import (
    Any,
)

from packages.derivation.evaluation.environment import index_categorical_domain_versions
from packages.derivation.evaluator import (
    Environment,
    PairedSourceRow,
    categorical_domain_key,
    parameter_exact,
)
from packages.kernel.act_log import ActLog
from packages.derivation.loader import DerivationSchemas
from packages.derivation.records import RecordStream, closing_record, start_run
from packages.derivation.shapes import (
    is_attachment,
)
from packages.derivation.source_authority import (
    audit_collect_authority,
    group_member_counts,
    SOURCE_COMPLETENESS_POSTURE,
    ClosureAdmission,
    posture_closure_admissions,
    resolve_closure_admissions,
)
from packages.derivation.runner_parts.records import (
    InputFinding as InputFinding,
    SourceFact as SourceFact,
    RunContext as RunContext,
    Publication as Publication,
    RunResult as RunResult,
)
from packages.derivation.runner_parts.layered import POSTURE_ORIGINS, posture_on
from packages.derivation.runner_parts.parsed import ParsedExprs
from packages.derivation.validation.passes_bindings import ORDINARY_DEFAULTS_POSTURE
from packages.derivation.validation.passes_layered import is_about_a_person, posture_scopes
from packages.derivation.rule_ast import Layered, parsed_rule
from packages.derivation.runner_parts.helpers import (
    _value_str as _value_str,
    ITEMIZATION_TIE_OUT_VIOLATION as ITEMIZATION_TIE_OUT_VIOLATION,
    EXCLUSIVE_PRESENCE_CONFLICT as EXCLUSIVE_PRESENCE_CONFLICT,
    COMPLETENESS_VALUE_VIOLATION as COMPLETENESS_VALUE_VIOLATION,
    RECORD_CODES as RECORD_CODES,
    SELECTION_TOP_LEVEL_INVALID as SELECTION_TOP_LEVEL_INVALID,
    SELECTION_PATH_ID_DUPLICATE as SELECTION_PATH_ID_DUPLICATE,
    SELECTION_PATH_PIN_CONTRACT_INVALID as SELECTION_PATH_PIN_CONTRACT_INVALID,
    is_v13_selection_rule as is_v13_selection_rule,
    _never_ordinary as _never_ordinary,
    _declared_reads as _declared_reads,
    _content_id as _content_id,
    derived_finding_id as derived_finding_id,
    itemized_subject_results as itemized_subject_results,
    _sorted_pins as _sorted_pins,
    _refused_covered_families,
)
from packages.derivation.runner_parts.selection import (
    _selection_plan,
    _selection_requires,
    _subject_results,
    _selection_block,
    _selection_env,
    _selection_closure_causes,
)
from packages.derivation.runner_parts.scheduling import _requires, awaits_conditional_member, is_eligible
from packages.derivation.runner_parts.pins import (
    effective_default,
    ordinary_defaults_posture_pin,
    dependency_pins_for_access,
    ledger_pins_for,
    pins_for,
)
from packages.derivation.runner_parts.attempt import (
    attempt,
    _attempt_subject_scoped,
    _unconditional_causes,
    _record_blocked,
    record_named_block,
    _apply_covered_flag_block,
)
from packages.derivation.runner_parts.family_validation import (
    _evaluate_family_validation,
)
from packages.derivation.runner_parts.attachments import (
    _symbol_pin_entry,
    _attachment_block,
    _attachment_family_nonempty_trigger,
    _select_adjustment,
    _row_source_present,
    _collect_row_source,
    _attachment_threshold_trigger,
    _v12_part_symbols,
    _v12_part_status,
    _derived_attachment_rows,
    attempt_attachment,
)
from packages.derivation.runner_parts.scoped import (
    evaluate_pairing_scoped_rule,
    evaluate_subject_scoped_rule,
    _try_pairing_scoped,
    _evaluate_pairing_scoped_consequence,
)
from packages.derivation.runner_parts.publication import (
    _encode_source_value,
    _append_live_source,
    _append_live_source_from_finding,
    _record_derived_publication,
    absorb_association_result,
    publish_symbol_finding,
)
from packages.derivation.runner_parts.finalize import (
    settle_layered_predecessor,
    _finalize_publisher,
    finalize_unreached,
)


class _Run:
    """Mutable per-run state, kept off the frozen public surface."""

    # Existing tests and evidence probes call these methods on prepared runs.
    # Selection blocking is also intercepted by the line 10 evidence census.
    is_eligible = is_eligible
    _requires = _requires
    _selection_plan = _selection_plan
    _selection_requires = staticmethod(_selection_requires)
    _selection_env = _selection_env
    _selection_closure_causes = _selection_closure_causes
    _selection_block = _selection_block
    _subject_results = _subject_results
    dependency_pins_for_access = dependency_pins_for_access
    pins_for = pins_for
    ledger_pins_for = ledger_pins_for
    attempt = attempt
    _attempt_subject_scoped = _attempt_subject_scoped
    _unconditional_causes = _unconditional_causes
    _record_blocked = _record_blocked
    record_named_block = record_named_block
    _apply_covered_flag_block = _apply_covered_flag_block
    _evaluate_family_validation = _evaluate_family_validation
    _symbol_pin_entry = _symbol_pin_entry
    _attachment_block = _attachment_block
    _attachment_family_nonempty_trigger = _attachment_family_nonempty_trigger
    _select_adjustment = _select_adjustment
    _row_source_present = _row_source_present
    _collect_row_source = _collect_row_source
    _attachment_threshold_trigger = _attachment_threshold_trigger
    _v12_part_symbols = staticmethod(_v12_part_symbols)
    _v12_part_status = _v12_part_status
    _derived_attachment_rows = _derived_attachment_rows
    attempt_attachment = attempt_attachment
    evaluate_pairing_scoped_rule = evaluate_pairing_scoped_rule
    evaluate_subject_scoped_rule = evaluate_subject_scoped_rule
    _try_pairing_scoped = _try_pairing_scoped
    _evaluate_pairing_scoped_consequence = _evaluate_pairing_scoped_consequence
    _encode_source_value = _encode_source_value
    _append_live_source = _append_live_source
    _append_live_source_from_finding = _append_live_source_from_finding
    _record_derived_publication = _record_derived_publication
    absorb_association_result = absorb_association_result
    publish_symbol_finding = publish_symbol_finding
    _finalize_publisher = _finalize_publisher
    finalize_unreached = finalize_unreached

    _live_sources: list[SourceFact]
    source_finding_versions: dict[str, str]

    @property
    def live_sources(self) -> list[SourceFact]:
        return self._live_sources

    @live_sources.setter
    def live_sources(self, sources: list[SourceFact]) -> None:
        versions = self.source_finding_versions.copy()
        for fact in sources:
            if not isinstance(fact.finding_version, str) or not fact.finding_version:
                raise ValueError("missing source finding version")
            previous = versions.setdefault(fact.finding_id, fact.finding_version)
            if previous != fact.finding_version:
                raise ValueError("conflicting source finding versions")
        self.source_finding_versions = versions
        self._live_sources = sources

    def __init__(self, ctx: RunContext, schemas: DerivationSchemas) -> None:
        self.source_finding_versions = {}
        self.ctx = ctx
        self.schemas = schemas
        self.parsed = ParsedExprs(ctx.rules)
        self.layers: dict[str, Layered] = {}
        self.assumed_findings: set[str] = set()
        self.disagreed_default_symbols: dict[str, str] = {}
        self.disagreed_default_findings: set[str] = set()
        self.checked_publications = 0

        # Per-run pure indexes over the run's immutable inputs (rules,
        # input_bindings, fact_types). Shared by both runners without carrying
        # any traversal state.
        from packages.tax.nominee_consequences import is_nominee_reduction_rule

        producers: dict[str, list[str]] = {}
        producer_rules: dict[str, list[dict[str, Any]]] = {}
        nominee_reduction_ids: list[str] = []
        rule_order: dict[str, int] = {}
        for idx, rule in enumerate(ctx.rules):
            rule_id = rule["id"]
            rule_order[rule_id] = idx
            if "layered" in rule:
                layer = parsed_rule(rule).layered
                assert layer is not None
                self.layers[rule_id] = layer
            publishes = rule.get("publishes")
            if isinstance(publishes, str):
                producers.setdefault(publishes, []).append(rule_id)
                producer_rules.setdefault(publishes, []).append(rule)
            if is_nominee_reduction_rule(rule):
                nominee_reduction_ids.append(rule_id)
        self.producers_by_symbol: dict[str, tuple[str, ...]] = {
            symbol: tuple(ids) for symbol, ids in producers.items()
        }
        self.producer_rules_by_symbol: dict[str, tuple[dict[str, Any], ...]] = {
            symbol: tuple(rules) for symbol, rules in producer_rules.items()
        }
        self.nominee_reduction_rule_ids: tuple[str, ...] = tuple(nominee_reduction_ids)
        self._rule_order: dict[str, int] = rule_order

        bindings_by_symbol: dict[str, list[dict[str, Any]]] = {}
        for binding in ctx.input_bindings:
            symbol = binding.get("symbol")
            if isinstance(symbol, str):
                bindings_by_symbol.setdefault(symbol, []).append(binding)
        self.input_bindings_by_symbol: dict[str, tuple[dict[str, Any], ...]] = {
            symbol: tuple(bindings) for symbol, bindings in bindings_by_symbol.items()
        }

        self.fact_types_by_id: dict[str, dict[str, Any]] = {}
        self.fact_types_by_exact_key: dict[tuple[str, str], dict[str, Any]] = {}
        for ft in ctx.fact_types:
            ft_id = ft.get("id")
            if isinstance(ft_id, str):
                self.fact_types_by_id.setdefault(ft_id, ft)
                ft_ver = ft.get("version")
                if isinstance(ft_ver, str):
                    self.fact_types_by_exact_key.setdefault((ft_id, ft_ver), ft)
        audit_collect_authority(
            ctx.rules, ctx.closure_mappings, ctx.family_declarations
        )
        self.refused_covered_families = _refused_covered_families(ctx)
        self.symbol_fact_types: dict[str, str] = {}
        self.symbol_fact_versions: dict[str, str] = {}
        self.symbol_result_fact_types: dict[str, tuple[str, str]] = {}
        self.declared_input_types: dict[str, tuple[str, str]] = {
            binding["symbol"]: (binding["fact_type"]["id"], version)
            for binding in ctx.input_bindings
            if isinstance(version := binding["fact_type"].get("version"), str)
        }
        self.categorical_domains: dict[str, list[str]] = {}
        fact_versions_by_id: dict[str, set[str]] = {}

        # Track 5c Round 2 (Defect 4, same class as Defect 2): keyed by the
        # exact (id, version) a binding pins, never by id alone. An id-only
        # map (last declaration wins) let a binding pinning a version with
        # no `optional_default` declared publish another version's default
        # anyway, whenever that other version happened to be built last.
        fact_types_by_key: dict[tuple[str, str], dict[str, Any]] = {
            (ft["id"], ft.get("version", "v1")): ft for ft in ctx.fact_types
        }
        for fact_id, version in fact_types_by_key:
            fact_versions_by_id.setdefault(fact_id, set()).add(version)
        self.fact_type_versions = {
            fact_id: frozenset(versions)
            for fact_id, versions in fact_versions_by_id.items()
        }
        enums_by_id: dict[str, list[tuple[str, list[str]]]] = {}
        for ft in ctx.fact_types:
            val_schema = ft.get("value_schema", {})
            if isinstance(val_schema, dict) and "enum" in val_schema:
                version = str(ft.get("version", "v1"))
                enum = val_schema["enum"]
                self.categorical_domains[categorical_domain_key(ft["id"], version)] = enum
                enums_by_id.setdefault(ft["id"], []).append((version, enum))
        for fact_id, entries in enums_by_id.items():
            if len(entries) == 1:
                self.categorical_domains[fact_id] = entries[0][1]
        self.categorical_domain_versions = index_categorical_domain_versions(
            self.categorical_domains
        )

        self.symbols: dict[str, Any] = {}
        # symbol -> (finding_id, version, pin-role, provenance)
        self.symbol_pin: dict[str, tuple[str, str, str, str | None]] = {}
        # fact type -> its default's pin, while another statement's record binds the symbol
        self.unbound_defaults: dict[str, tuple[str, str, str, str]] = {}

        for i in ctx.inputs:
            self.symbols[i.symbol] = i.value
            fact_type_id = i.symbol
            fact_type_version: str | None = None
            symbol_bindings = self.input_bindings_by_symbol.get(i.symbol)
            if symbol_bindings:
                binding = symbol_bindings[0]
                fact_type_id = binding["fact_type"]["id"]
                raw_version = binding["fact_type"].get("version")
                if isinstance(raw_version, str):
                    fact_type_version = raw_version
            self.symbol_fact_types[i.symbol] = fact_type_id
            if fact_type_version is not None:
                self.symbol_fact_versions[i.symbol] = fact_type_version
            provenance = "assertion"
            self.symbol_pin[i.symbol] = (i.finding_id, "v1", i.role, provenance)

        self.publications: list[Publication] = []
        # Mid-run copy so identity-association publications and pairing-scoped
        # findings become collectable sources for later rules in this same
        # saturation (Seam 2 → 3 → 5). Isolation tests that pre-marshal
        # pairing findings keep them here from the start.
        self.live_sources = list(ctx.sources)

        # A posture decides whether the other defaults apply, so it is bound first.
        postures = (ORDINARY_DEFAULTS_POSTURE, SOURCE_COMPLETENESS_POSTURE)
        for binding in sorted(ctx.input_bindings, key=lambda b: b["fact_type"]["id"] not in postures):
            symbol = binding["symbol"]
            bound = symbol in self.symbols
            if binding["mode"] == "optional_default":
                fact_type_id = binding["fact_type"]["id"]
                fact_type_version = binding["fact_type"].get("version", "v1")
                ft_def: dict[str, Any] | None = fact_types_by_key.get((fact_type_id, fact_type_version))
                # One statement's record leaves the default in force for the others.
                if bound and not (ft_def is not None and binding.get("posture_scope") and any(
                    key.get("kind") == "entity" for key in ft_def.get("identity_keys") or ()
                )):
                    continue
                if not bound:
                    self.symbol_fact_types[symbol] = fact_type_id
                    self.symbol_fact_versions[symbol] = fact_type_version
                # A default about a child or relative is made for each one listed
                # (``subject_dispatch``), never for the return as a whole.
                if ft_def is not None and "optional_default" in ft_def and not is_about_a_person(ft_def):
                    opt_def = ft_def["optional_default"]
                    param_id = opt_def["parameter"]["id"]
                    param_version = opt_def["parameter"]["version"]
                    param = parameter_exact(
                        ctx.parameters, param_id, param_version, ctx.parameter_index,
                    )
                    param_val = None if param is None else param.get("values")
                    if param_val is not None:
                        from packages.derivation.runner_parts.pins import build_declared_default_finding

                        raw_scope = binding.get("posture_scope")
                        posture_scope = raw_scope if isinstance(raw_scope, str) else None
                        finding = build_declared_default_finding(
                            self,
                            symbol=symbol,
                            fact_type_id=fact_type_id,
                            param_id=param_id,
                            param_version=param_version,
                            param_val=param_val,
                            posture_scope=posture_scope,
                            when_recorded=binding.get("when_recorded"),
                        )
                        if finding is not None:
                            self.schemas.validate_declared(finding)
                            act = {"run_id": self.ctx.run_id, "finding": finding}
                            self.publications.append(Publication(act=act, finding=finding))
                            default_pin = (finding["id"], "v1", "input", "declared_default")
                            if bound:
                                self.unbound_defaults[fact_type_id] = default_pin
                            else:
                                self.symbols[symbol] = effective_default(param_val, finding)
                                self.symbol_pin[symbol] = default_pin

        self._admit_closures(ctx)

        self.sources: dict[str, list[str]] = {}
        self.source_fids: dict[str, list[str]] = {}
        self._paired_source_rows: dict[str, list[PairedSourceRow]] = {}
        # ADR-0061 Decision 2 amended / Track 1 repair round 3: the raw
        # ADR-0011 fact ids actually asserted this run, keyed the same way
        # as `self.sources`/`self.source_fids` - the identity-key collision
        # guard's only consumer. Falls back to `finding_id` (never a real
        # identity string) when a source carries no `fact_id`, so an absent
        # value can never manufacture a false collision.
        self.source_fact_ids: dict[str, list[str]] = {}
        for fact in ctx.sources:
            if not isinstance(fact.finding_version, str) or not fact.finding_version:
                raise ValueError("missing source finding version")
            existing_version = self.source_finding_versions.setdefault(fact.finding_id, fact.finding_version)
            if existing_version != fact.finding_version:
                raise ValueError("conflicting source finding versions")
            self.sources.setdefault(fact.name, []).append(fact.value)
            self.source_fids.setdefault(fact.name, []).append(fact.finding_id)
            self.source_fact_ids.setdefault(fact.name, []).append(
                fact.fact_id if fact.fact_id is not None else fact.finding_id
            )
            self._record_paired_source(fact)
        # ADR 0077 Part 4: activity is decided from the marshalled current
        # sources, not from same-run sources appended during saturation, so
        # both schedulers reach the same plan whatever their order.
        self.current_source_fids: dict[str, list[str]] = {}
        for fact in ctx.sources:
            self.current_source_fids.setdefault(fact.name, []).append(fact.finding_id)
        self.resolved: set[str] = set()
        self.dispositions: list[dict[str, Any]] = []
        self.blocked: list[dict[str, Any]] = []
        self.symbol_publisher: dict[str, dict[str, Any]] = {}

    def _admit_closures(self, ctx: RunContext) -> None:
        """Single dispatch: the admitted family set is computed here from
        adopted mappings and record state; both runners share it, and no
        other constructor path exists (ADR-0014 decision 4). Runs after the
        inputs are bound, because the source-completeness posture is one.
        """
        recorded_admissions = resolve_closure_admissions(
            ctx.closure_mappings,
            ctx.family_declarations,
            ctx.closure_findings,
            ctx.current_horizons,
            member_counts=group_member_counts(ctx.closure_mappings, ctx.sources),
            acts=tuple(ctx.authoritative_acts),
        )
        self.posture_admissions: dict[str, ClosureAdmission] = {}
        for binding in ctx.input_bindings:
            symbol = binding["symbol"]
            pin = self.symbol_pin.get(symbol)
            posture_type = self.fact_types_by_id.get(SOURCE_COMPLETENESS_POSTURE)
            if (binding["fact_type"]["id"] != SOURCE_COMPLETENESS_POSTURE or posture_type is None
                    or pin is None or pin[3] not in POSTURE_ORIGINS):
                continue
            self.posture_admissions = posture_closure_admissions(
                ctx.closure_mappings,
                ctx.family_declarations,
                ctx.closure_findings,
                ctx.current_horizons,
                families={
                    family for family in posture_scopes(posture_type) or ()
                    if posture_on(self.symbols[symbol], family)
                },
                posture_finding_id=pin[0],
                posture_origin=str(pin[3]),
            )
        recorded_admissions.update(self.posture_admissions)
        # A list with an unfinished entry is not complete, whether that was assumed or said.
        for unfinished in ctx.unfinished_families:
            recorded_admissions.pop(unfinished, None)
            self.posture_admissions.pop(unfinished, None)
        # An empty family's result rests wholly on the posture, so layered
        # rules treat it as assumed rather than as evidence.
        self.assumed_closures = frozenset(self.posture_admissions) - ctx.occupied_families
        self.admissions = {
            family: admission for family, admission in recorded_admissions.items()
            if family not in self.refused_covered_families
        }
        self.recorded_column_admissions = {
            family: recorded_admissions[family]
            for rule in ctx.rules
            if (family := rule.get("recorded_column_family")) in self.refused_covered_families
            and family in recorded_admissions
        }

    def source_finding_version(self, finding_id: str) -> str:
        version = self.source_finding_versions.get(finding_id)
        if version is None:
            raise ValueError("missing source finding version")
        return version

    def env(self) -> Environment:
        return Environment(
            symbols=self.symbols,
            sources=self.sources,
            closed_sets=frozenset(self.admissions),
            parameters=self.ctx.parameters,
            canon=self.ctx.canon,
            symbol_fact_types=self.symbol_fact_types,
            categorical_domains=self.categorical_domains,
            authorization=self.ctx.authorization,
            symbol_fact_versions=self.symbol_fact_versions,
            parameter_index=self.ctx.parameter_index,
            fact_type_versions=self.fact_type_versions,
            symbol_result_fact_types=self.symbol_result_fact_types,
            record_later_any_refs=True,
            paired_sources=self.paired_sources(),
            paired_default=self.paired_default,
            declared_input_types=self.declared_input_types,
            categorical_domain_versions=self.categorical_domain_versions,
        )

    def recorded_column_env(self, rule: dict[str, Any]) -> Environment:
        from dataclasses import replace

        env = self.env()
        # An unconstrained column retains its recorded subtotal even when a
        # covered-basis refusal prevents the sale from contributing to the
        # tax line or attachment. Only the column may use that closure.
        family = rule.get("recorded_column_family")
        if isinstance(family, str) and family in self.recorded_column_admissions:
            env = replace(env, closed_sets=env.closed_sets | {family})
        return env

    def paired_sources(self) -> dict[str, tuple[PairedSourceRow, ...]]:
        """Current rows by fact-type id, keys only, for ``require_paired``."""
        return {name: tuple(rows) for name, rows in self._paired_source_rows.items()}

    def paired_default(self, fact_type: str) -> tuple[str, str, str, str] | None:
        """The declared default that answers ``fact_type`` for a statement with none recorded."""
        if any("when_recorded" in binding for binding in self.input_bindings_by_symbol.get(fact_type, ())):
            return None
        return self.default_pin(fact_type)

    def default_pin(self, fact_type: str) -> tuple[str, str, str, str] | None:
        """The declared default in force for ``fact_type``, if there is one."""
        bound = self.symbol_pin.get(fact_type)
        if bound is not None and bound[3] == "declared_default":
            return (bound[0], bound[1], bound[2], bound[3])
        return self.unbound_defaults.get(fact_type)

    def _record_paired_source(self, fact: SourceFact) -> None:
        self._paired_source_rows.setdefault(fact.name, []).append(
            PairedSourceRow(finding_id=fact.finding_id, keys=fact.keys)
        )

    def result(self) -> RunResult:
        auth = self.ctx.authorization
        return RunResult(
            run_id=self.ctx.run_id,
            publications=self.publications,
            dispositions=self.dispositions,
            blocked=self.blocked,
            stop_reason="saturated",
            symbols=self.symbols,
            current=True if auth is None else auth.admitted,
            authorization_status=None if auth is None else auth.status,
        )


def _execute(ctx: RunContext, schemas: DerivationSchemas) -> RunResult:
    """Evaluator implementation shared by fixture and marshalled live paths."""
    state = _Run(ctx, schemas)
    from packages.tax.identity_association import try_publish_on_run

    try_publish_on_run(state)
    # The report-scoped nominee dispatcher feeds a form-facing aggregate that
    # line 2b and Schedule B may consume in the same saturation pass. Run that
    # producer once before ordinary graph order so a lexicographically earlier
    # form consumer cannot resolve against a not-yet-enumerated group.
    from packages.tax.nominee_consequences import (
        is_nominee_aggregate_rule,
        is_nominee_reduction_rule,
    )
    for nominee_rule in ctx.rules:
        if is_nominee_reduction_rule(nominee_rule):
            if nominee_rule["id"] not in state.resolved and is_eligible(state, nominee_rule):
                state.attempt(nominee_rule)
            break
    for aggregate_rule in ctx.rules:
        if is_nominee_aggregate_rule(aggregate_rule):
            if aggregate_rule["id"] not in state.resolved and is_eligible(state, aggregate_rule):
                state.attempt(aggregate_rule)
            break
    progress = True
    while progress:
        progress = False
        for rule in ctx.rules:
            if rule["id"] in state.resolved or not is_eligible(state, rule):
                continue
            if awaits_conditional_member(state, rule):
                continue
            if is_attachment(rule):
                state.attempt_attachment(rule)
            else:
                state.attempt(rule)
            progress = True
        if not progress:
            progress = settle_layered_predecessor(state)
    state.finalize_unreached()
    return state.result()


def run(ctx: RunContext, schemas: DerivationSchemas) -> RunResult:
    """Fixture/test evaluator entrypoint for a deliberately assembled context.

    Production callers use ``production_executor.execute_marshaled`` instead;
    that entrypoint accepts only the opaque result of the record-state
    marshaller.  Keeping the fixture entrypoint preserves the deterministic
    legacy scenario corpus without making it a live-run route.
    """
    return _execute(ctx, schemas)


def append_publications(act_log: ActLog, result: RunResult, *, actor: str, at: str) -> int:
    """Append each publication as a `derived-publication` act-log envelope.

    ADR-0010: publication acts land in the workspace act log (ADR-0008), so
    derived findings enter the projection from the record. The envelope's actor
    and timestamp come from the persistence boundary — not the sealed runner —
    while the act_id is content-addressed over the payload, so it is stable
    across runs. Returns the new revision.
    """
    revision = act_log.read().revision
    for pub in result.publications:
        envelope = {
            "schema": "act.v1",
            "act_id": _content_id("act:publication:", pub.act),
            "kind": "derived-publication",
            "actor": actor,
            "at": at,
            "committed_against": revision,
            "payload": pub.act,
        }
        revision = act_log.append(envelope, expected_revision=revision)
    return revision


def run_and_record(
    ctx: RunContext,
    schemas: DerivationSchemas,
    stream: RecordStream,
    *,
    workspace_revision: int,
    adopted_packages: set[str],
    start_record_id: str,
    completion_record_id: str,
) -> RunResult:
    """Gate on adoption, bound the run with a started/completed record pair.

    The started record is written before any evaluation (so a crash mid-run is
    a detectable open run, ADR-0008); the completion record carries the run's
    published/blocked surface and per-rule dispositions.
    """
    start_run(
        stream,
        record_id=start_record_id,
        run_id=ctx.run_id,
        workspace_revision=workspace_revision,
        governance_pins=ctx.governance_pins,
        adoption_pin=ctx.adoption_pin,
        adopted_packages=adopted_packages,
    )
    result = run(ctx, schemas)
    published = [
        {"symbol": pub.finding["symbol"], "finding_id": pub.finding["id"],
         "act_id": _content_id("act:publication:", pub.act)}
        for pub in result.publications
    ]
    stream.append(
        closing_record(
            record_id=completion_record_id,
            run_id=ctx.run_id,
            phase="completed",
            workspace_revision=workspace_revision,
            governance_pins=ctx.governance_pins,
            adoption_pin=ctx.adoption_pin,
            stop_reason=result.stop_reason,
            published=published,
            blocked=result.blocked,
            dispositions=result.dispositions,
        )
    )
    return result
