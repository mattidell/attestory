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

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Mapping, Sequence

from packages.derivation.authorization import AuthorizationResolution
from packages.derivation.evaluator import (
    BLOCK_ABSENT,
    BLOCK_CLOSURE,
    BLOCK_INVALID,
    AccessLog,
    Environment,
    EvalBlocked,
    PairedSourceRow,
    SubjectResults,
    collect_decided_causes,
    collect_unconditional_causes,
    categorical_domain_key,
    evaluate,
    parameter_exact,
    parameter_unversioned,
)
from packages.kernel.act_log import ActLog
from packages.derivation.derived_enumeration import (
    derived_activity_present,
    enumerate_published_findings,
)
from packages.derivation.loader import DerivationSchemas, PUBLICATION_ACT_SCHEMA
from packages.derivation.records import (
    RecordStream,
    closing_record,
    start_run,
)
from packages.derivation.schema_capabilities import (
    ATTACHMENT_ADJUSTMENT_ROWS_EXECUTABLE_SCHEMAS,
    ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS,
    ATTACHMENT_EAGER_ADJUSTMENT_REQUIRES_SCHEMAS,
    ATTACHMENT_EXECUTABLE_SCHEMAS,
    ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS,
    ATTACHMENT_LEGACY_SINGLE_ROW_SET_SCHEMAS,
    ATTACHMENT_ROW_SET_SCHEMAS,
    RULE_LINE2B_V9_SCHEMAS,
    RULE_V2_RECORD_SCHEMAS,
    RULE_V13_SELECTION_SCHEMAS,
)
from packages.derivation.source_authority import (
    ClosureFindingRecord,
    SourceAuthorityError,
    audit_collect_authority,
    covered_flag_block,
    families_refused_for_unreported_basis,
    group_member_counts,
    mapping_family_rows,
    resolve_closure_admissions,
)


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


def _value_str(value: Any) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


_LEDGER_EXCLUDED_PIN_ROLES = frozenset(
    {"computation", "applicability", "field-mapping", "cross-form-bridge"}
)

# ADR-0036: the schema tag identifying an attachment citizen. Attachment
# rules carry no `when`/`value` expression tree - they are interpreted
# directly from their declarative requirement/itemizations/completeness
# structure by `_Run.attempt_attachment`, not by `evaluate()`.
ATTACHMENT_SCHEMAS = ATTACHMENT_EXECUTABLE_SCHEMAS
_V6_SHAPE_ATTACHMENT_SCHEMAS = ATTACHMENT_ADJUSTMENT_ROWS_EXECUTABLE_SCHEMAS
ITEMIZATION_TIE_OUT_VIOLATION = "ITEMIZATION_TIE_OUT_VIOLATION"
EXCLUSIVE_PRESENCE_CONFLICT = "EXCLUSIVE_PRESENCE_CONFLICT"
# ADR-0055 Decision 2: a required answer present as a current finding but
# valued other than its declared required value - distinct from absence
# (DEPENDENCY_ABSENT), never folded into it, never silence.
COMPLETENESS_VALUE_VIOLATION = "COMPLETENESS_VALUE_VIOLATION"

# derivation-record.v9 closed blocked-code set, plus the four codes v11
# keeps. Named pairing/supportability codes must survive `_record_blocked`
# and pairing-scoped dispatch rather than collapsing to DEPENDENCY_INVALID.
# ADR-0074 adds NOMINEE_ALLOCATIONS_EXCEED_REPORT. The four v11 codes are
# the same set as records.KEPT_BLOCK_CODES. ADR 0084 keeps the covered-flag
# row at DEPENDENCY_INVALID; BASIS_NOT_REPORTED_ON_COVERED stays in missing.
RECORD_CODES = frozenset(
    {
        "DEPENDENCY_ABSENT",
        "DEPENDENCY_INVALID",
        "CATEGORICAL_DOMAIN_MISMATCH",
        "SOURCE_SET_UNCLOSED",
        "VALUE_INVALID",
        "ITEMIZATION_TIE_OUT_VIOLATION",
        "COMPLETENESS_VALUE_VIOLATION",
        "MULTIPLE_F1098_OUT_OF_SCOPE",
        "F1098_SCOPE_CONTRADICTION",
        "SLI_MFS_INELIGIBLE",
        "SLI_UNIVERSAL_COMPONENT_VIOLATION",
        "SLI_SCHEDULE1_PART_II_OUT_OF_SCOPE",
        "ASSOCIATION_AMBIGUOUS",
        "ASSOCIATION_UNCONFIRMED",
        "ACCRUED_EXCEEDS_ASSOCIATED_REPORT",
        "SUPPORTABILITY_NOT_ESTABLISHED",
        "AGGREGATE_ACCRUED_EXCEEDS_REPORT",
        "ASSOCIATION_MIGRATION_ADOPTION_REQUIRED",
        "NOMINEE_ALLOCATIONS_EXCEED_REPORT",
        "ITEMIZED_TOTAL_WITH_GAMBLING_LOSSES",
        "FAMILY_VALIDATION_BLOCKED",
        "LOOKUP_MISS",
        "EXCLUSIVE_PRESENCE_CONFLICT",
    }
)

# ADR 0077 Part 4 contract-failure tokens: the existing ones, no new code.
SELECTION_TOP_LEVEL_INVALID = "declarative-top-level-contract-invalid"
SELECTION_PATH_ID_DUPLICATE = "selection-path-id-duplicate"
SELECTION_PATH_PIN_CONTRACT_INVALID = "selection-path-pin-contract-invalid"


def is_v13_selection_rule(rule: dict[str, Any]) -> bool:
    """A ``rule-artifact.v13`` (or ``v14``, ADR 0078) rule declaring ``selection``
    (ADR 0077 Part 4). v14 carries the same ``selection`` shape unchanged."""
    return rule.get("schema") in RULE_V13_SELECTION_SCHEMAS and "selection" in rule


def _never_ordinary(rule: dict[str, Any]) -> bool:
    """A rule-artifact shape the ordinary value path must never evaluate.

    The bounded v9 line-2b citizen and a v13 selection have their own
    dispatch. Anything else carrying ``selection`` or ``aggregation``, or
    lacking a top-level ``value``, would otherwise fall through to
    ``rule["value"]``.
    """
    if rule.get("schema") in ATTACHMENT_SCHEMAS:
        return False
    return "selection" in rule or "aggregation" in rule or "value" not in rule


def _is_closure_check_witness(rule: dict[str, Any]) -> bool:
    """A rule whose only job is to name one family's closure.

    ``value`` is JSON true and ``when`` is exactly one ``require_closed``.
    No adopted computing rule has that shape. The predicate keeps the
    preference off the wash-sale subtotals, which already use a single
    ``require_closed`` and publish an amount.
    """
    if rule.get("value") is not True:
        return False
    when = rule.get("when")
    return (
        isinstance(when, dict)
        and set(when) == {"op", "source_set"}
        and when.get("op") == "require_closed"
        and isinstance(when.get("source_set"), str)
    )


def _box4_closure_causes(
    rule: dict[str, Any], block: EvalBlocked, missing: list[str], env: Environment, *,
    settle_decided: bool,
) -> list[str] | None:
    from packages.tax.f1099k_box4 import FAMILY, READINESS

    if (rule.get("id"), rule.get("version")) != ("tax.us.2025.rule.form1040-line25b", "v11"):
        return None
    # v11 prepends the new closure and readiness checks to the other
    # withholding guards. When either new check blocks, collect the original
    # guards independently so the new prerequisites cannot hide questions the
    # filer could already answer.
    if (block.category, block.missing) not in ((BLOCK_CLOSURE, [FAMILY]), ("DEPENDENCY_ABSENT", [READINESS])):
        return None
    when = rule["when"]
    new_guards = (
        {"op": "require_closed", "source_set": FAMILY},
        {"op": "compare", "cmp": "eq", "left": {"op": "ref", "name": READINESS}, "right": 0},
    )
    original = [arg for arg in when["args"] if arg not in new_guards]
    if len(original) != len(when["args"]) - len(new_guards):
        return None
    collect = collect_decided_causes if settle_decided else collect_unconditional_causes
    other_withholding = collect({**when, "args": original}, env)
    subtotal = "tax.us.2025.f1099k.b4-withholding-subtotal"
    causes = [*block.missing, *(name for name in missing if name != subtotal), *other_withholding.names]
    return list(dict.fromkeys(causes))


def _expr_has_op(node: Any, op: str) -> bool:
    if isinstance(node, dict):
        if node.get("op") == op:
            return True
        return any(_expr_has_op(value, op) for value in node.values())
    if isinstance(node, list):
        return any(_expr_has_op(item, op) for item in node)
    return False


def _later_arm_names(exc: EvalBlocked) -> list[str]:
    """Family ids and later-arm refs carried on a count block, or nothing.

    A ``require_closed`` failure has no ``later_refs``, so its family is not
    copied onto an unrelated row.
    """
    later = [name for name in exc.later_refs if isinstance(name, str)]
    if not later:
        return []
    names: list[str] = []
    for name in list(exc.missing) + later:
        if isinstance(name, str) and name not in names:
            names.append(name)
    return names


def _selection_contract_failure(rule: dict[str, Any]) -> str | None:
    """The token for a v13 selection contract failure before the plan runs."""
    if rule.get("when") is not True or rule.get("requires") != [] or rule.get("pins") != []:
        return SELECTION_TOP_LEVEL_INVALID
    if "value" in rule or isinstance(rule.get("subject"), dict):
        return SELECTION_TOP_LEVEL_INVALID
    selection = rule.get("selection")
    if not isinstance(selection, dict):
        return SELECTION_TOP_LEVEL_INVALID
    paths = selection.get("paths")
    default = selection.get("default")
    if not isinstance(paths, list) or not isinstance(default, dict):
        return SELECTION_TOP_LEVEL_INVALID
    ids: list[Any] = []
    for path in paths:
        if not isinstance(path, dict) or not isinstance(path.get("id"), str):
            return SELECTION_PATH_ID_DUPLICATE
        ids.append(path["id"])
    if len(ids) != len(set(ids)) or default.get("id") in ids:
        return SELECTION_PATH_ID_DUPLICATE
    return None


def _selection_pins_truthful(declaration: dict[str, Any]) -> bool:
    """ADR 0077 Part 4: one pin per ``requires`` entry, same ids, same order.

    Role ``choice`` is version v1 with no origin. Every other declared pin
    is role ``input``, version v1, origin ``assertion``.
    """
    requires = declaration.get("requires")
    pins = declaration.get("pins")
    if not isinstance(requires, list) or not isinstance(pins, list) or len(requires) != len(pins):
        return False
    for name, pin in zip(requires, pins):
        if not isinstance(name, str) or not isinstance(pin, dict):
            return False
        if pin.get("id") != name or pin.get("version") != "v1":
            return False
        if pin.get("role") == "choice":
            if "origin" in pin:
                return False
        elif pin.get("role") != "input" or pin.get("origin") != "assertion":
            return False
    return True


def _declared_reads(declaration: dict[str, Any]) -> list[dict[str, Any]]:
    reads = declaration.get("reads_subject_results")
    if not isinstance(reads, list):
        return []
    return [
        read for read in reads
        if isinstance(read, dict)
        and isinstance(read.get("symbol"), str)
        and isinstance(read.get("subject"), dict)
        and isinstance(read["subject"].get("id"), str)
    ]


def _inert_selection_path(path: Any) -> bool:
    """A path whose guard is ``true`` and whose value is a literal refusal.

    The selection shape requires a second path; such a path completes it,
    names no cause and can only refuse.
    """
    return (
        isinstance(path, dict)
        and path.get("when", True) is True
        and isinstance(path.get("value"), dict)
        and path["value"].get("op") == "block"
        and not path.get("requires")
    )


def _activity_members(activity: Any) -> tuple[str | None, list[str]]:
    """``(kind, fact type ids)`` one activity names."""
    if not isinstance(activity, dict):
        return None, []
    kind = activity.get("kind")
    pins: list[Any]
    if kind == "source_nonempty":
        listed = activity.get("member_fact_types")
        single = activity.get("member_fact_type")
        pins = listed if isinstance(listed, list) else ([single] if single is not None else [])
    elif kind == "derived_activity":
        pins = [activity.get("fact_type")]
    else:
        return None, []
    ids = [pin["id"] for pin in pins if isinstance(pin, dict) and isinstance(pin.get("id"), str)]
    return str(kind), ids


def _uses_attachment_machinery(rules: list[dict[str, Any]]) -> bool:
    return any(rule.get("schema") in ATTACHMENT_SCHEMAS for rule in rules)


def _canonical(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _content_id(prefix: str, payload: Any) -> str:
    return prefix + hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:24]


def derived_finding_id(finding: Mapping[str, Any]) -> str:
    """Content identity of a publication over its symbol, value, and pins."""
    return _content_id("finding:derived:", {key: finding[key] for key in ("symbol", "value", "pins")})


def itemized_subject_results(
    rows: Mapping[str, Any], entries: tuple[tuple[str, str, str], ...],
) -> tuple[tuple[str, str, str], ...]:
    """The per-subject results a derived row set itemizes, in subject order.

    attachment-rule.v14 ``omit_zero_rows`` leaves a zero result off the page,
    as a Form 8949 column (g) with no adjustment is left blank. The result
    still counts toward its subtotal and coverage, and is still pinned. The
    runner and the projector both call this to decide which rows appear.
    """
    if rows.get("omit_zero_rows") is not True:
        return entries
    return tuple(entry for entry in entries if Decimal(entry[2]) != 0)


def _sorted_pins(pins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique = {(p["role"], p["id"], p["version"]): p for p in pins}
    return [unique[key] for key in sorted(unique)]


def _refused_covered_families(ctx: RunContext) -> frozenset[str]:
    """Families the adopted package refuses because basis was not reported.

    Off unless that package's companion declaration names the map. An
    earlier core, including v78, gets an empty set.
    """
    from packages.tax.loader import covered_flag_refusal_map

    pin = ctx.adoption_pin
    package_id = pin.get("id")
    version = pin.get("version")
    if not isinstance(package_id, str) or not isinstance(version, str):
        return frozenset()
    objects = covered_flag_refusal_map(package_id, version)
    if objects is None:
        return frozenset()
    return families_refused_for_unreported_basis(ctx.sources, objects)


class _Run:
    """Mutable per-run state, kept off the frozen public surface."""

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
        # Single dispatch: the admitted family set is computed here from
        # adopted mappings and record state; both runners share it, and no
        # other constructor path exists (ADR-0014 decision 4).
        audit_collect_authority(
            ctx.rules, ctx.closure_mappings, ctx.family_declarations
        )
        self.refused_covered_families = _refused_covered_families(ctx)
        recorded_admissions = resolve_closure_admissions(
            ctx.closure_mappings,
            ctx.family_declarations,
            ctx.closure_findings,
            ctx.current_horizons,
            member_counts=group_member_counts(ctx.closure_mappings, ctx.sources),
            acts=tuple(ctx.authoritative_acts),
        )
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

        self.use_v2 = any(
            rule.get("schema") in RULE_V2_RECORD_SCHEMAS
            for rule in ctx.rules
        ) or _uses_attachment_machinery(ctx.rules)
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

        self.symbols: dict[str, Any] = {}
        # symbol -> (finding_id, version, pin-role, provenance)
        self.symbol_pin: dict[str, tuple[str, str, str, str | None]] = {}

        for i in ctx.inputs:
            self.symbols[i.symbol] = i.value
            fact_type_id = i.symbol
            fact_type_version: str | None = None
            for binding in ctx.input_bindings:
                if binding["symbol"] == i.symbol:
                    fact_type_id = binding["fact_type"]["id"]
                    raw_version = binding["fact_type"].get("version")
                    if isinstance(raw_version, str):
                        fact_type_version = raw_version
                    break
            self.symbol_fact_types[i.symbol] = fact_type_id
            if fact_type_version is not None:
                self.symbol_fact_versions[i.symbol] = fact_type_version
            provenance = "assertion" if self.use_v2 else None
            self.symbol_pin[i.symbol] = (i.finding_id, "v1", i.role, provenance)

        self.publications: list[Publication] = []
        # Mid-run copy so identity-association publications and pairing-scoped
        # findings become collectable sources for later rules in this same
        # saturation (Seam 2 → 3 → 5). Isolation tests that pre-marshal
        # pairing findings keep them here from the start.
        self.live_sources = list(ctx.sources)

        if self.use_v2:
            for binding in ctx.input_bindings:
                symbol = binding["symbol"]
                if symbol in self.symbols:
                    continue
                if binding["mode"] == "optional_default":
                    fact_type_id = binding["fact_type"]["id"]
                    fact_type_version = binding["fact_type"].get("version", "v1")
                    self.symbol_fact_types[symbol] = fact_type_id
                    self.symbol_fact_versions[symbol] = fact_type_version
                    ft_def: dict[str, Any] | None = fact_types_by_key.get((fact_type_id, fact_type_version))
                    if ft_def is not None and "optional_default" in ft_def:
                        opt_def = ft_def["optional_default"]
                        param_id = opt_def["parameter"]["id"]
                        param_version = opt_def["parameter"]["version"]
                        param = parameter_exact(
                            ctx.parameters, param_id, param_version, ctx.parameter_index,
                        )
                        param_val = None if param is None else param.get("values")
                        if param_val is not None:
                            pins = [self.ctx.adoption_pin] + self.ctx.governance_pins
                            pins.append({
                                "role": "parameter",
                                "id": param_id,
                                "version": param_version
                            })
                            pins = _sorted_pins(pins)

                            body = {
                                "symbol": symbol,
                                "value": _value_str(param_val),
                                "pins": pins,
                                "resolved_input": {
                                    "fact_id": fact_type_id,
                                    "origin": "declared_default"
                                }
                            }
                            finding_id = _content_id("finding:derived:", body)
                            finding = {
                                "schema": "derived-finding.v2",
                                "id": finding_id,
                                "symbol": symbol,
                                "value": body["value"],
                                "version": "v2",
                                "pins": pins,
                                "resolved_input": body["resolved_input"]
                            }
                            self.schemas.validate_declared(finding)
                            act = {"run_id": self.ctx.run_id, "finding": finding}
                            self.publications.append(Publication(act=act, finding=finding))
                            self.symbols[symbol] = param_val
                            self.symbol_pin[symbol] = (finding_id, "v2", "input", "declared_default")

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
            record_later_any_refs=self._later_any_arm_refs_while_count_blocked(),
            paired_sources=self.paired_sources(),
            declared_input_types=self.declared_input_types,
        )

    def paired_sources(self) -> dict[str, tuple[PairedSourceRow, ...]]:
        """Current rows by fact-type id, keys only, for ``require_paired``."""
        return {name: tuple(rows) for name, rows in self._paired_source_rows.items()}

    def _record_paired_source(self, fact: SourceFact) -> None:
        self._paired_source_rows.setdefault(fact.name, []).append(
            PairedSourceRow(finding_id=fact.finding_id, keys=fact.keys)
        )

    def dependency_pins_for_access(self, access: AccessLog) -> list[dict[str, Any]]:
        """Convert one ``AccessLog``'s declared-dependency reads into pins.

        Extracted from ``pins_for`` so a dispatch path that assembles its
        own rule/citation/adoption/governance pins independently — the
        pairing-scoped consequence rules in
        ``packages.tax.pairing_consequences`` — can still convert whatever
        parameters, tables, operations, refs, and closure reads the same
        expression evaluator (``packages.derivation.evaluator.evaluate``)
        recorded into the exact pin classes ordinary rule evaluation uses,
        without duplicating the rule-identity/citation/adoption/governance
        pins that caller already adds itself. Unsorted; callers combine this
        with their own pins and sort once at the end (``_sorted_pins`` is
        idempotent regardless of input order).
        """
        pins: list[dict[str, Any]] = []
        for name in access.refs:
            # A blocked evaluation can have read a declared ref only far
            # enough to establish that no current finding exists.  Absence is
            # recorded in the disposition's missing list; it has no finding
            # identity to pin.  Present refs retain their ordinary pins.
            source = self.symbol_pin.get(name)
            if source is None:
                continue
            fid, ver, role, provenance = source
            pin = {"role": role, "id": fid, "version": ver}
            if self.use_v2 and role == "input":
                pin["origin"] = provenance if provenance is not None else "assertion"
            pins.append(pin)
        for name in access.collects:
            fids = self.source_fids.get(name, [])
            fact_ids = self.source_fact_ids.get(name, [])
            for index, fid in enumerate(fids):
                pin = {"role": "input", "id": fid, "version": self.source_finding_version(fid)}
                if self.use_v2:
                    pin["origin"] = "assertion"
                pins.append(pin)
                # Same-statement companion authorities (box-13 / box-9) are
                # not composition inputs but must form ADR-0010 displacement
                # edges when the companion finding is corrected. Fail closed:
                # a declared companion that cannot be matched must stop the
                # run rather than publish an unpinned dependent derivation.
                pairs = getattr(self.ctx, "companion_presence_pairs", None) or {}
                companion_raw = pairs.get(name)
                if not companion_raw:
                    continue
                companion_types = (
                    [companion_raw]
                    if isinstance(companion_raw, str)
                    else [c for c in companion_raw if isinstance(c, str) and c]
                )
                collected_fact_id = fact_ids[index] if index < len(fact_ids) else None
                if not isinstance(collected_fact_id, str) or "|" not in collected_fact_id:
                    raise SourceAuthorityError(
                        f"companion provenance required for collected {name!r} "
                        f"but fact id is not identity-bearing: {collected_fact_id!r}"
                    )
                suffix = collected_fact_id.split("|", 1)[1]
                for companion_type in companion_types:
                    companion_fids = self.source_fids.get(companion_type, [])
                    companion_fact_ids = self.source_fact_ids.get(companion_type, [])
                    matched = False
                    for c_index, c_fact_id in enumerate(companion_fact_ids):
                        if not isinstance(c_fact_id, str) or "|" not in c_fact_id:
                            continue
                        if c_fact_id.split("|", 1)[1] != suffix:
                            continue
                        if c_index >= len(companion_fids):
                            continue
                        c_pin = {
                            "role": "input",
                            "id": companion_fids[c_index],
                            "version": self.source_finding_version(companion_fids[c_index]),
                        }
                        if self.use_v2:
                            c_pin["origin"] = "assertion"
                        pins.append(c_pin)
                        matched = True
                        break
                    if not matched:
                        raise SourceAuthorityError(
                            f"companion provenance missing for {collected_fact_id}: "
                            f"no same-statement {companion_type} source to pin "
                            f"(ADR-0010 displacement edge required)"
                        )
        for finding_id in access.require_paired_findings:
            pin = {
                "role": "input",
                "id": finding_id,
                "version": self.source_finding_version(finding_id),
            }
            if self.use_v2:
                pin["origin"] = "assertion"
            pins.append(pin)
        # ADR 0077 Part 3: a per-subject publication read through a declared
        # selection read. It is a derived result, not an asserted input.
        for finding_id, version in sorted(access.subject_result_findings):
            pins.append({"role": "input", "id": finding_id, "version": version, "origin": "derived"})
        recorded = set(access.parameter_versions)
        for pid, version in sorted(recorded):
            pins.append({"role": "parameter", "id": pid, "version": version})
        named = {pid for pid, _version in recorded}
        for pid in (access.parameters | access.tables) - named:
            citizen = parameter_unversioned(self.ctx.parameters, pid, self.ctx.parameter_index)
            if citizen is None or "version" not in citizen:
                continue
            pins.append({"role": "parameter", "id": pid, "version": citizen["version"]})
        # A closure-backed zero pins the exact adopted mapping and
        # declaration versions plus the exact current closure finding it
        # stood on; the horizon identity travels in that finding's fact key
        # (ADR-0014 decision 5). Present-source paths never reach here.
        for family_id in access.closure_reads:
            admission = self.admissions.get(family_id) or self.recorded_column_admissions[family_id]
            pins.append({"role": "package", "id": admission.mapping_id,
                         "version": admission.mapping_version})
            pins.append({"role": "package", "id": admission.declaration_id,
                         "version": admission.declaration_version})
            pin = {"role": "input", "id": admission.closure_finding_id,
                   "version": "v1"}
            if self.use_v2:
                pin["origin"] = "assertion"
            pins.append(pin)
        for op in access.operations:
            pins.append({"role": "operation-semantics", "id": op, "version": self.ctx.canon[op]["version"]})
        return pins

    def pins_for(self, rule: dict[str, Any], access: AccessLog) -> list[dict[str, Any]]:
        pins: list[dict[str, Any]] = [
            {"role": rule["role"], "id": rule["id"], "version": rule["version"]}
        ]
        pins.extend(self.dependency_pins_for_access(access))
        # Declared rule citations (ADR-0029 / ADR-0050 line-7b exact citation pin).
        for citation in rule.get("citations", []):
            pins.append({
                "role": "citation",
                "id": citation["id"],
                "version": citation["version"],
            })
        # Adoption and governance identity come from the run context — versioned
        # inputs, never constants invented here (ADR-0007 decision 4).
        pins.append(self.ctx.adoption_pin)
        pins.extend(self.ctx.governance_pins)
        return _sorted_pins(pins)

    def ledger_pins_for(self, rule: dict[str, Any], access: AccessLog) -> list[dict[str, Any]]:
        """Return v2 disposition evidence in the record schema's pin vocabulary."""
        pins = self.pins_for(rule, access)
        if not self.use_v2:
            return pins
        return [pin for pin in pins if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES]

    def _requires(self, rule: dict[str, Any]) -> list[str]:
        """Ordinary rules declare `requires` directly; an attachment rule has
        no such field - its eligibility gate is exactly the requirement
        conditional's subtotal symbols (ADR-0036 decision 2), which are also
        every itemization's tie-out line symbol in this milestone's content."""
        if rule.get("schema") in ATTACHMENT_SCHEMAS:
            requirement = rule["requirement"]
            # Threshold requirement: eligibility gates on its subtotal
            # symbols. Categorical family_nonempty requirement (ADR-0053
            # Decision 1) gates on nothing upfront - attempt_attachment
            # reads closure/membership state directly and blocks honestly
            # if the pinned family is unclosed.
            symbols = list(requirement.get("subtotals", []))
            if rule.get("schema") in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS:
                # v12: a part that does not apply contributes nothing; a part whose
                # condition is not yet readable waits only for the condition.
                for part in rule["itemizations"]:
                    status, detail = self._v12_part_status(part)
                    if status == "applies":
                        symbols.extend(self._v12_part_symbols(part))
                    elif status == "unreadable" and part.get("applies_when") == "line_nonzero":
                        symbols.append(part["tie_out"]["line_symbol"])
            elif rule.get("schema") in ATTACHMENT_ROW_SET_SCHEMAS:
                for part in rule["itemizations"]:
                    symbols.append(part["tie_out"]["line_symbol"])
                    symbols.extend(row_set["subtotal_symbol"] for row_set in part["row_sets"])
                    if rule.get("schema") in ATTACHMENT_EAGER_ADJUSTMENT_REQUIRES_SCHEMAS:
                        symbols.extend(
                            row["subtotal_symbol"] for row in part["adjustment_rows"]
                        )
                        symbols.extend(part["tie_out"]["positive_subtotals"])
                        symbols.extend(part["tie_out"]["adjustment_subtotals"])
            # ADR-0066 / Track 2 Repair 4: the package compiler
            # (`compile_validation_graph`) may have added a synthesized
            # `<family>.member-validation` prerequisite to this attachment
            # citizen's compiled `requires` - a field the attachment-rule
            # schema itself does not declare, so it can only appear here as
            # a post-compile in-memory addition. It must gate eligibility
            # the same as any other rule's compiled prerequisite, or the
            # synthesized edge is not load-bearing for attachment scheduling.
            symbols.extend(
                req for req in rule.get("requires", []) if req.endswith(".member-validation")
            )
            return sorted(set(symbols))
        return list(rule["requires"])

    def is_eligible(self, rule: dict[str, Any]) -> bool:
        from packages.tax.pairing_consequences import (
            aggregate_supportability_eligibility,
            consequence_eligibility,
            is_aggregate_supportability_rule,
            is_current_year_subtotal_rule,
            is_pairing_scoped_consequence_rule,
            subtotal_eligibility,
        )

        if is_v13_selection_rule(rule):
            return self._selection_eligible(rule)
        if is_current_year_subtotal_rule(rule):
            return subtotal_eligibility(self)
        if is_aggregate_supportability_rule(rule):
            return aggregate_supportability_eligibility(self)
        if is_pairing_scoped_consequence_rule(rule):
            return consequence_eligibility(self)
        from packages.tax.nominee_consequences import (
            declarative_top_level_is_neutral,
            declared_line2b_selection_requires,
            is_line2b_declared_selection_rule,
            is_line2b_nominee_successor,
            is_nominee_aggregate_rule,
            is_nominee_reduction_rule,
            line2b_effective_requires,
        )
        if is_line2b_declared_selection_rule(rule):
            if not declarative_top_level_is_neutral(rule):
                return False
            return all(
                req in self.symbols
                for req in declared_line2b_selection_requires(self, rule)
            )
        if is_nominee_aggregate_rule(rule):
            if not declarative_top_level_is_neutral(rule):
                return False
            return any(
                is_nominee_reduction_rule(candidate)
                and candidate["id"] in self.resolved
                for candidate in self.ctx.rules
            )
        if is_line2b_nominee_successor(rule):
            return all(req in self.symbols for req in line2b_effective_requires(self, rule))
        if isinstance(rule.get("subject"), dict):
            return self._subject_scheduling_eligible(rule)
        return all(req in self.symbols for req in self._requires(rule))

    def _subject_scheduling_predecessor_names(self, rule: dict[str, Any]) -> list[str]:
        """ADR 0076 Part 1: names a declared-subject rule's eligibility waits on.

        Every ``requires`` entry, plus this rule's own ``link_coverage.
        reductions`` field when it declares one -- load-bearing for the
        coverage operator (ADR 0075) but deliberately not a ``requires``
        entry (ADR 0075's chain: "the reductions edge is load-bearing and is
        not a `requires` entry").
        """
        from packages.derivation.package_validation import _iter_link_coverage_nodes

        names = list(rule.get("requires", []))
        for node in _iter_link_coverage_nodes(rule.get("value")):
            reductions_name = node.get("reductions")
            if (
                isinstance(reductions_name, str)
                and reductions_name
                and reductions_name not in names
            ):
                names.append(reductions_name)
        return names

    def _subject_scheduling_eligible(self, rule: dict[str, Any]) -> bool:
        """ADR 0076 Part 1: wait until every predecessor rule has resolved,
        not until an unsuffixed symbol appears in ``self.symbols``.

        A predecessor's keyed publication (``publishes|fact_id``) never
        populates the unsuffixed name, so the ordinary ``requires``-against-
        ``self.symbols`` test can never see it. If no rule in this run
        publishes a given name, do not wait on it (the same posture
        ``consequence_eligibility`` takes when its named predecessor is
        absent from the package) -- traced as the don't-wait branch.
        """
        for name in self._subject_scheduling_predecessor_names(rule):
            producer_ids = [r["id"] for r in self.ctx.rules if r.get("publishes") == name]
            if not producer_ids:
                continue
            if not all(pid in self.resolved for pid in producer_ids):
                return False
        return True

    def _attempt_declared_line2b_selection(self, rule: dict[str, Any]) -> str:
        """Evaluate exactly the selected v9 path expression."""
        from packages.tax.nominee_consequences import (
            DECLARATIVE_TOP_LEVEL_INVALID,
            SELECTION_PATH_ID_DUPLICATE,
            declared_line2b_selection_plan,
            declared_path_pin_contract_is_truthful,
            declarative_top_level_is_neutral,
            declared_selection_activity_pins,
            selection_path_ids_are_unique,
        )

        def contract_block(missing: str) -> str:
            self.record_named_block(
                rule_id=rule["id"],
                code=BLOCK_INVALID,
                missing=[missing],
                pins=_sorted_pins([
                    {
                        "role": rule.get("role", "computation"),
                        "id": rule["id"],
                        "version": rule["version"],
                    },
                    self.ctx.adoption_pin,
                    *self.ctx.governance_pins,
                ]),
                symbol=rule.get("publishes"),
            )
            self.resolved.add(rule["id"])
            return "blocked"

        if not declarative_top_level_is_neutral(rule):
            return contract_block(DECLARATIVE_TOP_LEVEL_INVALID)
        if not selection_path_ids_are_unique(rule):
            return contract_block(SELECTION_PATH_ID_DUPLICATE)

        selection = rule.get("selection", {})
        plan, declaration = declared_line2b_selection_plan(self, rule)
        if plan == "conflict":
            refusal = selection.get("refusal", {}) if isinstance(selection, dict) else {}
            code = refusal.get("code", "DEPENDENCY_INVALID")
            missing = list(refusal.get("missing", [
                "legacy-and-derived-nominee-both-present"
            ]))
            pins = [
                {
                    "role": rule.get("role", "computation"),
                    "id": rule["id"],
                    "version": rule["version"],
                },
                self.ctx.adoption_pin,
                *self.ctx.governance_pins,
                *declared_selection_activity_pins(self, rule),
            ]
            self.record_named_block(
                rule_id=rule["id"],
                code=code,
                missing=missing,
                pins=_sorted_pins(pins),
                symbol=rule.get("publishes"),
            )
            self.resolved.add(rule["id"])
            return "blocked"

        if not isinstance(declaration, dict) or not declared_path_pin_contract_is_truthful(declaration):
            return contract_block("selection-path-pin-contract-invalid")

        required = list(rule.get("requires", [])) + list(
            declaration.get("requires", [])
        )
        missing = [req for req in required if req not in self.symbols]
        if missing:
            pins = [
                {
                    "role": rule.get("role", "computation"),
                    "id": rule["id"],
                    "version": rule["version"],
                },
                self.ctx.adoption_pin,
                *self.ctx.governance_pins,
            ]
            self.record_named_block(
                rule_id=rule["id"],
                code="DEPENDENCY_ABSENT",
                missing=missing,
                pins=_sorted_pins(pins),
                symbol=rule.get("publishes"),
            )
            self.resolved.add(rule["id"])
            return "blocked"

        symbol = rule["publishes"]
        if symbol in self.symbols:
            winner = self.symbol_publisher.get(symbol)
            row: dict[str, Any] = {
                "artifact_id": rule["id"],
                "disposition": "inapplicable",
                "pins": [],
            }
            if self.use_v2 and winner:
                row["superseded_by"] = {
                    "role": "package",
                    "id": winner["id"],
                    "version": winner["version"],
                }
            self.dispositions.append(row)
            self.resolved.add(rule["id"])
            return "inapplicable"

        access = AccessLog()
        try:
            guard = evaluate(declaration["when"], self.env(), access)
        except EvalBlocked as exc:
            self._record_blocked(rule, access, exc.category, exc.missing)
            return "blocked"
        if not guard:
            self.dispositions.append({
                "artifact_id": rule["id"],
                "disposition": "inapplicable",
                "guard_result": False,
                "pins": self.ledger_pins_for(rule, access),
            })
            self.resolved.add(rule["id"])
            return "inapplicable"

        try:
            value = evaluate(declaration["value"], self.env(), access)
        except EvalBlocked as exc:
            self._record_blocked(rule, access, exc.category, exc.missing)
            return "blocked"

        pins = self.pins_for(rule, access)
        body = {"symbol": symbol, "value": _value_str(value), "pins": pins}
        finding = {
            "schema": "derived-finding.v2",
            "id": _content_id("finding:derived:", body),
            "symbol": symbol,
            "value": body["value"],
            "version": "v2",
            "pins": pins,
        }
        act = {"run_id": self.ctx.run_id, "finding": finding}
        self.schemas.validate_declared(finding)
        self.publications.append(Publication(act=act, finding=finding))
        self.symbol_publisher[symbol] = rule
        self.dispositions.append({
            "artifact_id": rule["id"],
            "disposition": "published",
            "pins": self.ledger_pins_for(rule, access),
            "finding_id": finding["id"],
            "act_id": _content_id("act:publication:", act),
            "symbol": symbol,
        })
        self.symbols[symbol] = value
        if access.result_fact_type is not None:
            self.symbol_result_fact_types[symbol] = access.result_fact_type
        self.symbol_pin[symbol] = (finding["id"], "v2", "input", "assertion")
        self.resolved.add(rule["id"])
        return "published"

    # ------------------------------------------------------------------
    # ADR 0077 Parts 3 and 4: v13 presence selection with same-run reads.
    # ------------------------------------------------------------------

    def _derived_activity_publishers(self, fact_type_id: str) -> list[str]:
        return [
            candidate["id"] for candidate in self.ctx.rules
            if candidate.get("publishes") == fact_type_id
        ]

    def _selection_activity_decided(self, rule: dict[str, Any]) -> bool:
        """A derived activity is decided only once its publishers resolved."""
        selection = rule.get("selection") or {}
        for path in selection.get("paths") or []:
            kind, members = _activity_members(path.get("activity") if isinstance(path, dict) else None)
            if kind != "derived_activity":
                continue
            for member in members:
                if not all(pid in self.resolved for pid in self._derived_activity_publishers(member)):
                    return False
        return True

    def _selection_path_active(self, path: dict[str, Any]) -> bool:
        kind, members = _activity_members(path.get("activity"))
        if kind == "source_nonempty":
            return any(self.current_source_fids.get(member) for member in members)
        if kind == "derived_activity":
            return any(
                derived_activity_present(
                    publications=self.publications,
                    dispositions=self.dispositions,
                    fact_type_id=member,
                )
                for member in members
            )
        return False

    def _selection_active_paths(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        selection = rule.get("selection") or {}
        return [
            path for path in selection.get("paths") or []
            if isinstance(path, dict) and self._selection_path_active(path)
        ]

    def _selection_plan(self, rule: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """``conflict``, ``path`` or ``default``, decided from activity alone."""
        selection = rule.get("selection") or {}
        active = self._selection_active_paths(rule)
        if len(active) > 1:
            refusal = selection.get("refusal")
            return "conflict", refusal if isinstance(refusal, dict) else {}
        if active:
            return "path", active[0]
        default = selection.get("default")
        return "default", default if isinstance(default, dict) else {}

    def _selection_activity_pins(self, rule: dict[str, Any]) -> list[dict[str, Any]]:
        """The current source findings that made each active path true."""
        pins: list[dict[str, Any]] = []
        for path in self._selection_active_paths(rule):
            kind, members = _activity_members(path.get("activity"))
            if kind == "source_nonempty":
                for member in members:
                    for finding_id in self.current_source_fids.get(member, []):
                        pins.append({"role": "input", "id": finding_id, "version": self.source_finding_version(finding_id), "origin": "assertion"})
            elif kind == "derived_activity":
                for member in members:
                    for finding in enumerate_published_findings(self.publications, member):
                        if isinstance(finding.get("id"), str):
                            pins.append({
                                "role": "input", "id": finding["id"],
                                "version": str(finding.get("version", "v2")), "origin": "assertion",
                            })
        return pins

    def selection_read_publishers(self, declaration: dict[str, Any]) -> list[dict[str, Any]]:
        """Every rule publishing a symbol the declaration reads."""
        symbols = {read["symbol"] for read in _declared_reads(declaration)}
        return [candidate for candidate in self.ctx.rules if candidate.get("publishes") in symbols]

    @staticmethod
    def _selection_requires(rule: dict[str, Any], plan: str, declaration: dict[str, Any]) -> list[str]:
        validation = rule.get("validation_requires", ())
        if plan == "default" and rule.get("validation_on_default") is False:
            validation = ()
        return [*validation, *(declaration.get("requires") or [])]

    def _selection_eligible(self, rule: dict[str, Any]) -> bool:
        """Part 3 "Runtime": wait only for the selected declaration.

        A contract failure or a conflict is eligible at once and waits for
        nothing. A selected path or the default waits until each ordinary
        ``requires`` name is a symbol and each publisher of a symbol it
        declares in ``reads_subject_results`` has resolved. A blocked
        publisher is resolved. The other path's publishers are not a wait.
        """
        if _selection_contract_failure(rule) is not None:
            return True
        if not self._selection_activity_decided(rule):
            return False
        plan, declaration = self._selection_plan(rule)
        if plan == "conflict":
            return True
        if not all(req in self.symbols for req in self._selection_requires(rule, plan, declaration)):
            return False
        return all(
            publisher["id"] in self.resolved
            for publisher in self.selection_read_publishers(declaration)
        )

    def demand_names(self, rule: dict[str, Any]) -> list[str]:
        """Names a demand-driven scheduler resolves before trying ``rule``."""
        if not is_v13_selection_rule(rule) or _selection_contract_failure(rule) is not None:
            return self._requires(rule)
        if not self._selection_activity_decided(rule):
            names: list[str] = []
            for path in (rule.get("selection") or {}).get("paths") or []:
                kind, members = _activity_members(path.get("activity") if isinstance(path, dict) else None)
                if kind == "derived_activity":
                    names.extend(members)
            return names
        plan, declaration = self._selection_plan(rule)
        if plan == "conflict":
            return []
        return [
            *self._selection_requires(rule, plan, declaration),
            *(read["symbol"] for read in _declared_reads(declaration)),
        ]

    def _subject_results(self, read: dict[str, Any]) -> SubjectResults:
        """The entries one declared symbol exposes, one per current subject.

        An entry is the keyed publication ``symbol|subject fact id`` or the
        block that per-subject rule recorded for that subject. A block is a
        result. A subject with neither, or with more than one, is uncovered.
        """
        symbol = read["symbol"]
        subject_type = read["subject"]["id"]
        publisher_ids = {
            candidate["id"] for candidate in self.ctx.rules if candidate.get("publishes") == symbol
        }
        subjects = sorted({
            source.fact_id or source.finding_id
            for source in self.live_sources
            if source.name == subject_type
        })
        published: dict[str, list[tuple[str, str, str]]] = {}
        for publication in self.publications:
            keyed = publication.finding.get("symbol")
            if not isinstance(keyed, str) or not keyed.startswith(symbol + "|"):
                continue
            published.setdefault(keyed[len(symbol) + 1:], []).append((
                str(publication.finding["id"]),
                str(publication.finding.get("version", "v2")),
                _value_str(publication.finding.get("value")),
            ))
        blocked_count: dict[str, int] = {}
        for row in self.blocked:
            subject_fact_id = row.get("subject_fact_id")
            if row.get("artifact_id") in publisher_ids and isinstance(subject_fact_id, str):
                blocked_count[subject_fact_id] = blocked_count.get(subject_fact_id, 0) + 1
        uncovered: list[str] = []
        blocked: list[str] = []
        values: list[tuple[str, str, str]] = []
        for subject in subjects:
            found = published.get(subject, [])
            blocks = blocked_count.get(subject, 0)
            if len(found) + blocks != 1:
                uncovered.append(subject)
            elif blocks:
                blocked.append(subject)
            else:
                values.append(found[0])
        return SubjectResults(uncovered=tuple(uncovered), blocked=tuple(blocked), published=tuple(values))

    def _selection_block(self, rule: dict[str, Any], *, code: str, missing: list[str],
                         extra_pins: list[dict[str, Any]] | None = None,
                         explanation_causes: Sequence[str] = ()) -> str:
        self.record_named_block(
            rule_id=rule["id"],
            code=code,
            missing=missing,
            pins=_sorted_pins([
                {"role": rule.get("role", "computation"), "id": rule["id"], "version": rule["version"]},
                self.ctx.adoption_pin,
                *self.ctx.governance_pins,
                *(extra_pins or []),
            ]),
            symbol=rule.get("publishes"),
            explanation_causes=explanation_causes,
        )
        self.resolved.add(rule["id"])
        return "blocked"

    def _selection_env(self, rule: dict[str, Any], declaration: dict[str, Any]) -> Environment:
        from dataclasses import replace

        env = self.env()
        # An unconstrained column retains its recorded subtotal even when a
        # covered-basis refusal prevents the sale from contributing to the
        # tax line or attachment. Only the column may use that closure.
        family = rule.get("recorded_column_family")
        if isinstance(family, str) and family in self.recorded_column_admissions:
            env = replace(env, closed_sets=env.closed_sets | {family})
        return replace(
            env,
            subject_results={read["symbol"]: self._subject_results(read) for read in _declared_reads(declaration)},
        )

    def _selection_declaration_causes(self, rule: dict[str, Any], declaration: dict[str, Any]) -> list[str]:
        """Causes one declaration reaches: its ``when``, and its ``value`` once the guard settles true."""
        env = self._selection_env(rule, declaration)
        guard = collect_decided_causes(declaration.get("when", True), env)
        names = list(guard.names)
        if guard.state == "value" and guard.value:
            names.extend(collect_decided_causes(declaration["value"], env).names)
        return names

    def _selection_closure_causes(self, rule: dict[str, Any], declaration: dict[str, Any]) -> list[str]:
        # An unanswered binding of a selector's own fact type can add a
        # source, and derived activity can change even after its publisher
        # has resolved in the current run.
        unanswered_types = {
            fact_type for symbol, (fact_type, _) in self.declared_input_types.items()
            if symbol not in self.symbols
        }
        activities = [_activity_members(path.get("activity")) for path in rule["selection"]["paths"]]
        if any(kind != "source_nonempty" or unanswered_types.intersection(members)
               for kind, members in activities):
            return []
        names = self._selection_declaration_causes(rule, declaration)
        if declaration is rule["selection"].get("default"):
            # An answer can record a path's member source (a scope answer,
            # or a closure answered by adding a member), moving the rule
            # off its default. The runner cannot tell which sources an
            # answer can create, so a default names only what every path
            # also reaches. The one exception is an inert path, which
            # only refuses: it is never a route that makes a cause moot.
            for path in rule["selection"]["paths"]:
                if _inert_selection_path(path):
                    continue
                reached = set(self._selection_declaration_causes(rule, path))
                names = [name for name in names if name in reached]
        # Only mapped closure questions can safely extend a question walk.
        # A derived marker without a mapped question can end the whole walk.
        question_families = {
            row["family"]["id"]
            for mapping in self.ctx.closure_mappings if mapping.get("closure_question")
            for row in mapping_family_rows(mapping)
        }
        return [name for name in dict.fromkeys(names) if name in question_families]

    def _attempt_v13_selection(self, rule: dict[str, Any]) -> str:
        """ADR 0077 Part 4 "Runtime": evaluate exactly the selected declaration."""
        failure = _selection_contract_failure(rule)
        if failure is not None:
            return self._selection_block(rule, code=BLOCK_INVALID, missing=[failure])

        plan, declaration = self._selection_plan(rule)
        if plan == "conflict":
            # No path value is evaluated and no path's publishers are read.
            return self._selection_block(
                rule,
                code=str(declaration.get("code") or BLOCK_INVALID),
                missing=[str(item) for item in declaration.get("missing") or []],
                extra_pins=self._selection_activity_pins(rule),
            )
        if not _selection_pins_truthful(declaration):
            return self._selection_block(rule, code=BLOCK_INVALID, missing=[SELECTION_PATH_PIN_CONTRACT_INVALID])

        missing = [req for req in self._selection_requires(rule, plan, declaration) if req not in self.symbols]
        if missing:
            from packages.tax.loader import selection_causes_named

            pin = self.ctx.adoption_pin
            causes = (
                self._selection_closure_causes(rule, declaration)
                if selection_causes_named(pin.get("id", ""), pin.get("version", ""))
                else ()
            )
            return self._selection_block(rule, code=BLOCK_ABSENT, missing=missing, explanation_causes=causes)

        symbol = rule["publishes"]
        if symbol in self.symbols:
            winner = self.symbol_publisher.get(symbol)
            row: dict[str, Any] = {"artifact_id": rule["id"], "disposition": "inapplicable", "pins": []}
            if self.use_v2 and winner:
                row["superseded_by"] = {"role": "package", "id": winner["id"], "version": winner["version"]}
            self.dispositions.append(row)
            self.resolved.add(rule["id"])
            return "inapplicable"

        env = self._selection_env(rule, declaration)
        access = AccessLog()
        try:
            guard = evaluate(declaration.get("when", True), env, access)
            if not guard:
                self.dispositions.append({
                    "artifact_id": rule["id"],
                    "disposition": "inapplicable",
                    "guard_result": False,
                    "pins": self.ledger_pins_for(rule, access),
                })
                self.resolved.add(rule["id"])
                return "inapplicable"
            value = evaluate(declaration["value"], env, access)
        except EvalBlocked as exc:
            self._record_blocked(rule, access, exc.category, [str(item) for item in exc.missing])
            return "blocked"

        pins = self.pins_for(rule, access)
        carries_derived = any(pin.get("origin") == "derived" for pin in pins)
        schema_ver = "v3" if carries_derived else "v2"
        body = {"symbol": symbol, "value": _value_str(value), "pins": pins}
        finding = {
            "schema": f"derived-finding.{schema_ver}",
            "id": derived_finding_id(body),
            "symbol": symbol,
            "value": body["value"],
            "version": schema_ver,
            "pins": pins,
        }
        act = {"run_id": self.ctx.run_id, "finding": finding}
        self.schemas.validate_declared(finding)
        self.publications.append(Publication(act=act, finding=finding))
        self.symbol_publisher[symbol] = rule
        self.dispositions.append({
            "artifact_id": rule["id"],
            "disposition": "published",
            "pins": self.ledger_pins_for(rule, access),
            "finding_id": finding["id"],
            "act_id": _content_id("act:publication:", act),
            "symbol": symbol,
        })
        self.symbols[symbol] = value
        if access.result_fact_type is not None:
            self.symbol_result_fact_types[symbol] = access.result_fact_type
        # A downstream ref keeps the pin an ordinary derived symbol has; it
        # does not itself carry the derived entry pin.
        self.symbol_pin[symbol] = (finding["id"], schema_ver, "input", "assertion")
        self.resolved.add(rule["id"])
        return "published"

    def attempt(self, rule: dict[str, Any]) -> str:
        """Fire one eligible rule, recording its outcome. Returns the outcome.

        This is the single per-rule step both schedulers share: eligibility is
        the caller's precondition, everything downstream (guard, value, publish,
        pins, finding assembly) is identical regardless of traversal order — so
        two schedulers reaching a rule with the same state produce byte-identical
        findings.
        """
        rule_id = rule["id"]
        access = AccessLog()

        pairing_outcome = self._try_pairing_scoped(rule)
        if pairing_outcome is not None:
            return pairing_outcome

        if isinstance(rule.get("subject"), dict):
            return self._attempt_subject_scoped(rule)

        if rule_id.endswith(".member-validation.synthesized"):
            return self._evaluate_family_validation(rule, access)

        from packages.tax.pairing_consequences import is_pairing_scoped_consequence_rule

        if is_pairing_scoped_consequence_rule(rule):
            return self._evaluate_pairing_scoped_consequence(rule)

        from packages.tax.nominee_consequences import (
            dispatch_nominee_consequences_on_run,
            dispatch_nominee_aggregate_producer_on_run,
            is_line2b_declared_selection_rule,
            is_nominee_reduction_rule,
            is_nominee_aggregate_rule,
        )

        if is_nominee_aggregate_rule(rule):
            return dispatch_nominee_aggregate_producer_on_run(self, rule)

        if is_nominee_reduction_rule(rule):
            return dispatch_nominee_consequences_on_run(self, rule)

        if rule.get("schema") in RULE_LINE2B_V9_SCHEMAS and (
            "selection" in rule or "aggregation" in rule
        ):
            if is_line2b_declared_selection_rule(rule):
                return self._attempt_declared_line2b_selection(rule)
            # A copied v9 declarative shape is schema-valid but deliberately
            # has no generic runtime binding path.
            self.record_named_block(
                rule_id=rule["id"],
                code="DEPENDENCY_INVALID",
                missing=["v9-declarative-binding-unauthorized"],
                pins=_sorted_pins([
                    {
                        "role": rule.get("role", "computation"),
                        "id": rule["id"],
                        "version": rule["version"],
                    },
                    self.ctx.adoption_pin,
                    *self.ctx.governance_pins,
                ]),
                symbol=rule.get("publishes"),
            )
            self.resolved.add(rule["id"])
            return "blocked"

        if is_v13_selection_rule(rule):
            return self._attempt_v13_selection(rule)
        if _never_ordinary(rule):
            # Guard: no other shape may reach ``rule["value"]`` below.
            return self._selection_block(rule, code=BLOCK_INVALID, missing=[SELECTION_TOP_LEVEL_INVALID])

        from packages.tax.nominee_consequences import (
            BOTH_PRESENT_MISSING,
            DERIVED_NOMINEE_SYMBOL,
            DEPENDENCY_ABSENT as NOMINEE_DEPENDENCY_ABSENT,
            DEPENDENCY_INVALID as NOMINEE_DEPENDENCY_INVALID,
            is_line2b_nominee_successor,
            prepare_line2b_nominee_successor,
        )

        # v7 is immutable historical compatibility.  The adopted v8 successor
        # is handled by the exact declared-selection branch above, so the
        # deep-copy/delete path below is never the production mechanism for the
        # final package.
        if is_line2b_nominee_successor(rule) and not rule.get("_runtime_nominee_paths"):
            policy, prepared = prepare_line2b_nominee_successor(self, rule)
            policy_pins = [
                {
                    "role": rule.get("role", "computation"),
                    "id": rule["id"],
                    "version": rule["version"],
                },
                self.ctx.adoption_pin,
                *self.ctx.governance_pins,
            ]
            if policy == "refuse":
                self.record_named_block(
                    rule_id=rule["id"],
                    code=NOMINEE_DEPENDENCY_INVALID,
                    missing=[BOTH_PRESENT_MISSING],
                    pins=_sorted_pins(policy_pins),
                    symbol=rule.get("publishes"),
                )
                self.resolved.add(rule["id"])
                return "blocked"
            if policy == "blocked":
                self.record_named_block(
                    rule_id=rule["id"],
                    code=NOMINEE_DEPENDENCY_ABSENT,
                    missing=[DERIVED_NOMINEE_SYMBOL],
                    pins=_sorted_pins(policy_pins),
                    symbol=rule.get("publishes"),
                )
                self.resolved.add(rule["id"])
                return "blocked"
            if prepared is not None:
                return self.attempt(prepared)

        from packages.tax.pairing_consequences import is_aggregate_supportability_rule

        if is_aggregate_supportability_rule(rule):
            from packages.tax.pairing_consequences import (
                dispatch_aggregate_supportability_on_run,
            )

            return dispatch_aggregate_supportability_on_run(self, rule)

        from packages.tax.pairing_consequences import is_current_year_subtotal_rule

        if is_current_year_subtotal_rule(rule):
            from packages.tax.pairing_consequences import (
                dispatch_current_year_subtotal_on_run,
            )

            return dispatch_current_year_subtotal_on_run(self, rule)

        # 1. If any declared dependency is absent -> blocked.
        # A closure-check witness names its family before an injected
        # member-validation require, which would otherwise hide that closure.
        # A rule whose guard is any keeps a later arm's ref on this same row
        # when the count blocked and a compared set already has a member.
        missing = [req for req in rule["requires"] if req not in self.symbols]
        if missing:
            if self._later_any_arm_refs_while_count_blocked():
                if _is_closure_check_witness(rule):
                    preflight = AccessLog()
                    try:
                        evaluate(rule["when"], self.env(), preflight)
                    except EvalBlocked as exc:
                        self._record_blocked(rule, preflight, exc.category, list(exc.missing))
                        return "blocked"
                elif _expr_has_op(rule.get("when"), "any"):
                    preflight = AccessLog()
                    try:
                        evaluate(rule["when"], self.env(), preflight)
                    except EvalBlocked as exc:
                        if causes := _box4_closure_causes(
                            rule, exc, missing, self.env(), settle_decided=self._settles_decided_causes(),
                        ):
                            self._record_blocked(rule, preflight, exc.category, causes)
                            return "blocked"
                        for name in _later_arm_names(exc):
                            if name not in missing:
                                missing.append(name)
            self._record_blocked(rule, access, "DEPENDENCY_ABSENT", missing)
            return "blocked"

        # 2. Else, if the output symbol is already published by another producer under conflict semantics
        symbol = rule["publishes"]
        if symbol in self.symbols:
            winner = self.symbol_publisher.get(symbol)
            disposition_row = {
                "artifact_id": rule_id,
                "disposition": "inapplicable",
                "pins": []
            }
            if self.use_v2:
                if winner:
                    disposition_row["superseded_by"] = {"role": "package", "id": winner["id"], "version": winner["version"]}
            self.dispositions.append(disposition_row)
            self.resolved.add(rule_id)
            return "inapplicable"

        # 3. Evaluate guard
        try:
            guard = evaluate(rule["when"], self.env(), access)
        except EvalBlocked as exc:
            self._record_blocked(rule, access, exc.category, exc.missing)
            return "blocked"
        if not guard:
            disposition_row = {
                "artifact_id": rule_id,
                "disposition": "inapplicable",
                "guard_result": False,
                "pins": self.ledger_pins_for(rule, access)
            }
            self.dispositions.append(disposition_row)
            self.resolved.add(rule_id)
            return "inapplicable"

        # 4. Evaluate value
        try:
            value = evaluate(rule["value"], self.env(), access)
        except EvalBlocked as exc:
            self._record_blocked(rule, access, exc.category, exc.missing)
            return "blocked"

        pins = self.pins_for(rule, access)

        provenance = "assertion"
        if self.use_v2:
            for pin in pins:
                if pin.get("role") == "input" and pin.get("origin") == "declared_default":
                    provenance = "declared_default"
                    break

        schema_ver = "v2" if self.use_v2 else "v1"
        body = {"symbol": symbol, "value": _value_str(value), "pins": pins}
        finding = {
            "schema": f"derived-finding.{schema_ver}",
            "id": _content_id("finding:derived:", body),
            "symbol": symbol,
            "value": body["value"],
            "version": schema_ver,
            "pins": pins,
        }
        act = {"run_id": self.ctx.run_id, "finding": finding}
        if self.use_v2:
            self.schemas.validate_declared(finding)
        else:
            self.schemas.validate(PUBLICATION_ACT_SCHEMA, act)
            self.schemas.validate_declared(finding)
        self.publications.append(Publication(act=act, finding=finding))

        self.symbol_publisher[symbol] = rule

        disposition_row = {
            "artifact_id": rule_id,
            "disposition": "published",
            "pins": self.ledger_pins_for(rule, access)
        }
        if self.use_v2:
            disposition_row["finding_id"] = finding["id"]
            disposition_row["act_id"] = _content_id("act:publication:", act)
            disposition_row["symbol"] = symbol
        self.dispositions.append(disposition_row)

        self.symbols[symbol] = value
        if access.result_fact_type is not None:
            self.symbol_result_fact_types[symbol] = access.result_fact_type
        # Downstream refs to this symbol pin THIS derived finding, as an input.
        self.symbol_pin[symbol] = (finding["id"], schema_ver, "input", provenance if self.use_v2 else None)
        self.resolved.add(rule_id)
        return "published"

    def _attempt_subject_scoped(self, rule: dict[str, Any]) -> str:
        """ADR 0076 Part 1: dispatch a declared-subject rule once per subject,
        instead of the single run-wide evaluation ordinary rules take.

        ``evaluate_subject_scoped_rule`` (below) does the recording -- one
        published finding, one inapplicable row, or one blocked row per
        subject -- and adds the rule id to ``resolved`` itself. The return
        value here only reports this attempt's outcome to a caller in the
        same shape ordinary ``attempt`` uses.
        """
        subject_type = rule["subject"]["id"]
        result = self.evaluate_subject_scoped_rule(subject_type=subject_type, rule=rule)
        if result.publications:
            return "published"
        if result.blocked:
            return "blocked"
        return "inapplicable"

    def _symbol_pin_entry(self, symbol: str) -> dict[str, Any]:
        fid, ver, role, provenance = self.symbol_pin[symbol]
        pin: dict[str, Any] = {"role": role, "id": fid, "version": ver}
        if self.use_v2 and role == "input":
            pin["origin"] = provenance if provenance is not None else "assertion"
        return pin

    def _attachment_block(self, rule_id: str, code: str, missing: list[str], pins: list[dict[str, Any]]) -> None:
        self.blocked.append({"artifact_id": rule_id, "code": code, "missing": missing})
        self.dispositions.append({
            "artifact_id": rule_id,
            "disposition": "blocked",
            # The durable derivation-record schema has a closed blocked-code
            # vocabulary.  The production Schedule B v11 collision maps its
            # internal exclusive-presence diagnostic to the existing
            # dependency-invalid category before it reaches this helper.  A
            # generic attachment keeps its internal diagnostic here so the
            # runtime contract remains observable to direct consumers.
            "code": code,
            "missing": missing,
            "pins": _sorted_pins(pins),
        })
        self.resolved.add(rule_id)

    def _attachment_family_nonempty_trigger(
        self,
        rule_id: str,
        requirement: dict[str, Any],
        governance_pins: list[dict[str, Any]],
    ) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]], str | None]:
        """ADR-0053 Decision 1: categorical `family_nonempty` requirement.

        Required when the pinned source family is current and closed with
        at least one member; not required when current and closed-empty;
        blocked (never a silent default) when unclosed. Reuses the same
        generic closure-admission and collectible-source state `collect`
        and `require_closed` already read - no new evaluator operation or
        generic substrate.

        Returns ``(required, base_pins, triggers, outcome)``. When
        ``outcome`` is not ``None`` the blocked/inapplicable disposition has
        already been recorded and the caller must return that outcome
        immediately.
        """
        family_id = requirement["source_family"]["id"]
        citation = requirement["citation"]

        if family_id not in self.admissions:
            self._attachment_block(rule_id, BLOCK_ABSENT, [family_id], governance_pins)
            return False, [], [], "blocked"

        admission = self.admissions[family_id]
        declaration = next(
            d for d in self.ctx.family_declarations if d["id"] == family_id
        )
        member_fact_type_id = declaration["member_predicate"]["fact_type"]
        member_values = self.sources.get(member_fact_type_id, [])
        required = len(member_values) > 0

        base_pins: list[dict[str, Any]] = [
            {"role": "package", "id": admission.mapping_id, "version": admission.mapping_version},
            {"role": "package", "id": admission.declaration_id, "version": admission.declaration_version},
        ]
        closure_pin = {"role": "input", "id": admission.closure_finding_id, "version": "v1"}
        if self.use_v2:
            closure_pin["origin"] = "assertion"
        base_pins.append(closure_pin)
        base_pins.append({"role": "citation", "id": citation["id"], "version": citation["version"]})
        base_pins.append(self.ctx.adoption_pin)
        base_pins.extend(self.ctx.governance_pins)

        triggers = [{
            "source_family": family_id,
            "member_count": len(member_values),
            "over": required,
        }]
        return required, base_pins, triggers, None

    def _names_unconfirmed_family_question(self) -> bool:
        """The one core-version switch the projection also reads."""
        from packages.tax.loader import unconfirmed_family_names_closure_question

        pin = self.ctx.adoption_pin
        package_id = pin.get("id")
        version = pin.get("version")
        if not isinstance(package_id, str) or not isinstance(version, str):
            return False
        return unconfirmed_family_names_closure_question(package_id, version)

    def _later_any_arm_refs_while_count_blocked(self) -> bool:
        """The core v76 switch. Off, a blocked row names only what it named before."""
        from packages.tax.loader import later_any_arm_refs_while_count_blocked

        pin = self.ctx.adoption_pin
        package_id = pin.get("id")
        version = pin.get("version")
        if not isinstance(package_id, str) or not isinstance(version, str):
            return False
        return later_any_arm_refs_while_count_blocked(package_id, version)

    def _unconditional_causes_named(self) -> bool:
        """The core v118 switch. Off, a requires-blocked row names what it named before."""
        from packages.tax.loader import unconditional_causes_named

        pin = self.ctx.adoption_pin
        package_id = pin.get("id")
        version = pin.get("version")
        if not isinstance(package_id, str) or not isinstance(version, str):
            return False
        return unconditional_causes_named(package_id, version)

    def _settles_decided_causes(self) -> bool:
        from packages.tax.loader import settles_decided_causes

        pin = self.ctx.adoption_pin
        package_id, version = pin.get("id"), pin.get("version")
        return isinstance(package_id, str) and isinstance(version, str) and settles_decided_causes(package_id, version)

    def _unconditional_causes(self, rule: dict[str, Any]) -> list[str]:
        """Causes a requires-blocked rule reaches in ``when``, then ``value``.

        ``value`` is reached only when ``when`` is known true or can only
        settle to true. Its own ``AccessLog``: the row's pins do not change.
        """
        env = self.env()
        settle_decided = self._settles_decided_causes()
        collect = collect_decided_causes if settle_decided else collect_unconditional_causes
        guard = collect(rule["when"], env)
        names = list(guard.names)
        if guard.value or (not settle_decided and guard.state == "pending"):
            value = collect(rule["value"], env)
            for name in value.names:
                if name not in names:
                    names.append(name)
        return names

    def _evaluate_family_validation(self, rule: dict[str, Any], access: AccessLog) -> str:
        rule_id = rule["id"]
        family_id = rule_id[:-len(".member-validation.synthesized")]

        if family_id not in self.admissions:
            # An unadmitted constrained family has not been confirmed. From
            # core v75 the block is the same one ``require_closed`` records,
            # so the line can name that family's existing closure question.
            # Admitted families, and every earlier core, stay on this path.
            code = BLOCK_CLOSURE if self._names_unconfirmed_family_question() else BLOCK_ABSENT
            self._record_blocked(rule, access, code, [family_id])
            return "blocked"

        admission = self.admissions[family_id]
        declaration = next((d for d in self.ctx.family_declarations if d["id"] == family_id), None)
        if declaration is None:
            self._record_blocked(rule, access, "FAMILY_VALIDATION_BLOCKED", ["FAMILY_DECLARATION_ABSENT"])
            return "blocked"

        declaration_pin = {"role": "package", "id": declaration["id"], "version": declaration["version"]}

        member_fact_type_id = declaration["member_predicate"]["fact_type"]
        member_values_raw = self.sources.get(member_fact_type_id, [])
        member_fact_ids = self.source_fact_ids.get(member_fact_type_id, [])
        member_fids = self.source_fids.get(member_fact_type_id, [])

        if not (len(member_values_raw) == len(member_fact_ids) == len(member_fids)):
            self._record_blocked(rule, access, "FAMILY_VALIDATION_BLOCKED", ["MEMBER_SOURCE_INDEX_SKEW"])
            return "blocked"

        from packages.derivation.declarative_validation import (
            Evaluator,
            GrammarError,
            IdentityBindingError,
            MemberConstraintTooDeep,
            identity_tuple,
        )

        evaluator = Evaluator()
        constraints = declaration.get("member_constraints", [])
        exclusivity = declaration.get("identity_exclusivity", [])

        codes: list[str] = []
        member_results: list[dict[str, Any]] = []
        # (fact_id, member_value or None) for every current member, decoded
        # once and reused by both constraint evaluation and cross-family
        # identity comparison below.
        decoded_members: list[tuple[str, dict[str, Any] | None]] = []

        for fact_id, fid, raw in zip(member_fact_ids, member_fids, member_values_raw):
            malformed = False
            member_value: dict[str, Any] | None
            try:
                decoded = json.loads(raw) if isinstance(raw, str) else raw
            except (TypeError, ValueError):
                decoded = None
                malformed = True
            if not malformed and not isinstance(decoded, dict):
                decoded = None
                malformed = True
            member_value = decoded
            decoded_members.append((fact_id, member_value))

            if malformed:
                violations_value: list[dict[str, Any]] = [{
                    "constraint_id": "MEMBER_VALUE_MALFORMED",
                    "block_code": "MEMBER_VALUE_MALFORMED",
                    "meaning": "canonical member JSON did not decode to an object",
                }]
                codes.append("MEMBER_VALUE_MALFORMED")
            else:
                try:
                    violations = evaluator.evaluate_member(constraints, member_value) if constraints else []
                except (GrammarError, ArithmeticError, MemberConstraintTooDeep) as exc:
                    violations_value = [{
                        "constraint_id": "CONSTRAINT_EVALUATION_FAILED",
                        "block_code": "CONSTRAINT_EVALUATION_FAILED",
                        "meaning": f"member constraint evaluation raised: {exc}",
                    }]
                    codes.append("CONSTRAINT_EVALUATION_FAILED")
                else:
                    violations_value = [
                        {"constraint_id": v.constraint_id, "block_code": v.block_code, "meaning": v.meaning}
                        for v in violations
                    ]
                    if violations:
                        codes.extend(sorted({v.block_code for v in violations}))

            member_pin = {"role": "input", "id": fid, "version": self.source_finding_version(fid)}
            if self.use_v2:
                member_pin["origin"] = "assertion"
            member_pins = _sorted_pins(
                [member_pin, declaration_pin, self.ctx.adoption_pin] + list(self.ctx.governance_pins)
            )
            member_value_out = {"member_fact_id": fact_id, "violations": violations_value}
            member_body = {
                "member_fact_id": fact_id,
                "member_value_pin": {"id": fid, "version": self.source_finding_version(fid)},
                "declaration": {"id": declaration["id"], "version": declaration["version"]},
                "violations": violations_value,
            }
            schema_ver = "v2" if self.use_v2 else "v1"
            member_finding = {
                "schema": f"derived-finding.{schema_ver}",
                "id": _content_id(f"derived-finding.{schema_ver}:", member_body),
                "symbol": f"{rule_id}.{fact_id}",
                "value": member_value_out,
                "version": schema_ver,
                "pins": member_pins,
            }
            self.schemas.validate_declared(member_finding)
            act = {"run_id": self.ctx.run_id, "finding": member_finding}
            self.publications.append(Publication(act=act, finding=member_finding))
            member_results.append(member_finding)

        # ADR-0066 cross-family identity exclusivity: an identity collides
        # only when the same declared components resolve to the same value
        # across THIS family's current members and the exact declared
        # `incompatible_family`'s current members - never within one
        # family's own membership, and never through name inference.
        for excl in exclusivity:
            counterpart_id = excl["incompatible_family"]["id"]
            counterpart = next(
                (d for d in self.ctx.family_declarations if d["id"] == counterpart_id), None
            )
            if counterpart is None:
                codes.append("IDENTITY_EXCLUSIVITY_FAMILY_ABSENT")
                codes.append(f"identity_exclusivity:{excl['id']}:{counterpart_id}")
                continue

            counterpart_member_type = counterpart["member_predicate"]["fact_type"]
            counterpart_values_raw = self.sources.get(counterpart_member_type, [])
            counterpart_fact_ids = self.source_fact_ids.get(counterpart_member_type, [])
            if len(counterpart_values_raw) != len(counterpart_fact_ids):
                codes.append("MEMBER_SOURCE_INDEX_SKEW")
                continue

            own_identities: set[tuple[str, ...]] = set()
            missing_component = False
            for fact_id, member_value in decoded_members:
                try:
                    own_identities.add(identity_tuple(
                        fact_id=fact_id, member_value=member_value, components=excl["components"]
                    ))
                except IdentityBindingError:
                    missing_component = True

            collision = False
            for other_fact_id, other_raw in zip(counterpart_fact_ids, counterpart_values_raw):
                try:
                    other_decoded = json.loads(other_raw) if isinstance(other_raw, str) else other_raw
                except (TypeError, ValueError):
                    other_decoded = None
                other_value = other_decoded if isinstance(other_decoded, dict) else None
                try:
                    other_identity = identity_tuple(
                        fact_id=other_fact_id, member_value=other_value, components=excl["components"]
                    )
                except IdentityBindingError:
                    missing_component = True
                    continue
                if other_identity in own_identities:
                    collision = True

            if missing_component:
                codes.append("IDENTITY_COMPONENT_MISSING")
                codes.append(f"identity_exclusivity:{excl['id']}")
            if collision:
                codes.append("IDENTITY_EXCLUSIVITY_COLLISION")
                codes.append(f"identity_exclusivity:{excl['id']}")

        if codes:
            self._record_blocked(rule, access, "FAMILY_VALIDATION_BLOCKED", sorted(set(codes)))
            return "blocked"

        pins = []
        pins.append({"role": "package", "id": admission.mapping_id, "version": admission.mapping_version})
        pins.append(declaration_pin)

        cf_pin = {"role": "input", "id": admission.closure_finding_id, "version": "v1"}
        hz_pin = {"role": "input", "id": admission.horizon_id, "version": "v1"}
        if self.use_v2:
            cf_pin["origin"] = "assertion"
            hz_pin["origin"] = "assertion"
        pins.append(cf_pin)
        pins.append(hz_pin)

        # Add result pins for each successful member
        for res in member_results:
            pins.append({"role": "composition", "id": str(res["id"]), "version": str(res["version"])})

        pins.append(self.ctx.adoption_pin)
        pins.extend(self.ctx.governance_pins)

        sorted_pins = _sorted_pins(pins)
        symbol = rule["publishes"]

        schema_ver = "v2" if self.use_v2 else "v1"
        finding = {
            "schema": f"derived-finding.{schema_ver}",
            "id": _content_id("finding:derived:", {
                "symbol": symbol,
                "value": "true",
                "pins": sorted_pins,
            }),
            "symbol": symbol,
            "value": "true",
            "version": schema_ver,
            "pins": sorted_pins,
        }
        self.schemas.validate_declared(finding)
        act = {"run_id": self.ctx.run_id, "finding": finding}
        self.publications.append(Publication(act=act, finding=finding))
        self.symbol_publisher[symbol] = rule
        # The synthesized prerequisite is only load-bearing for a downstream
        # consumer's eligibility (ordinary `requires` or the attachment
        # `.member-validation` gate) if the published symbol actually enters
        # the run's symbol table - the same publish contract `attempt` uses.
        self.symbols[symbol] = "true"
        self.symbol_pin[symbol] = (finding["id"], schema_ver, "input", "assertion" if self.use_v2 else None)

        disposition_row = {
            "artifact_id": rule_id,
            "disposition": "published",
            "pins": sorted_pins
        }
        if self.use_v2:
            disposition_row["finding_id"] = finding["id"]
            disposition_row["act_id"] = _content_id("act:publication:", act)
            disposition_row["symbol"] = symbol
        self.dispositions.append(disposition_row)
        self.resolved.add(rule_id)

        return "published"

    def _select_adjustment(
        self, adjustment: dict[str, Any]
    ) -> tuple[str, dict[str, Any] | None]:
        """Return (omit|refuse|ok, spec). spec has rows_spec and subtotal_symbol."""
        selection = adjustment.get("selection")
        if not isinstance(selection, dict):
            return "ok", {
                "kind": adjustment["kind"],
                "label": adjustment["label"],
                "sign": adjustment["sign"],
                "rows_spec": adjustment["rows"],
                "subtotal_symbol": adjustment["subtotal_symbol"],
            }
        active: list[dict[str, Any]] = []
        for path in selection.get("paths") or []:
            if self._row_source_present(path["rows"]):
                active.append(path)
        if len(active) > 1:
            return "refuse", None
        if not active:
            return "omit", None
        path = active[0]
        return "ok", {
            "kind": adjustment["kind"],
            "label": adjustment["label"],
            "sign": adjustment["sign"],
            "rows_spec": path["rows"],
            "subtotal_symbol": path["subtotal_symbol"],
            "path_id": path.get("id"),
        }

    def _row_source_present(self, rows_spec: dict[str, Any]) -> bool:
        op = rows_spec.get("op")
        if op == "collect_members":
            fact_name = rows_spec["member_fact_type"]["id"]
            return bool(self.sources.get(fact_name, []))
        if op == "enumerate_published":
            fact_type_id = rows_spec["fact_type"]["id"]
            return derived_activity_present(
                publications=self.publications,
                dispositions=self.dispositions,
                fact_type_id=fact_type_id,
            )
        raise RuntimeError(f"unsupported attachment row op {op!r}")

    def _collect_row_source(self, rows_spec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Return (row dicts, input pins) for one collect_members or enumerate_published spec."""
        op = rows_spec.get("op")
        if op == "collect_members":
            fact_name = rows_spec["member_fact_type"]["id"]
            values = self.sources.get(fact_name, [])
            fids = self.source_fids.get(fact_name, [])
            rows = [{"finding_id": fid, "value": val} for val, fid in zip(values, fids)]
            pins = [
                {"role": "input", "id": fid, "version": self.source_finding_version(fid),
                 **({"origin": "assertion"} if self.use_v2 else {})}
                for fid in fids
            ]
            return rows, pins
        if op == "enumerate_published":
            fact_type_id = rows_spec["fact_type"]["id"]
            findings = enumerate_published_findings(self.publications, fact_type_id)
            rows = []
            pins = []
            for finding in findings:
                fid = str(finding["id"])
                rows.append({"finding_id": fid, "value": str(finding.get("value"))})
                pins.append(
                    {"role": "input", "id": fid, "version": finding.get("version") or "v1",
                     **({"origin": "assertion"} if self.use_v2 else {})}
                )
            return rows, pins
        raise RuntimeError(f"unsupported attachment row op {op!r}")

    def _attachment_threshold_trigger(
        self,
        requirement: dict[str, Any],
        governance_pins: list[dict[str, Any]],
        rule_id: str,
    ) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]], str | None]:
        subtotal_symbols: list[str] = requirement["subtotals"]
        missing_subtotals = [s for s in subtotal_symbols if s not in self.symbols]
        if missing_subtotals:
            self._attachment_block(rule_id, BLOCK_ABSENT, missing_subtotals, governance_pins)
            return False, [], [], "blocked"
        threshold_pin = requirement["threshold_parameter"]
        threshold_param = parameter_exact(
            self.ctx.parameters,
            str(threshold_pin["id"]),
            str(threshold_pin["version"]),
            getattr(self.ctx, "parameter_index", None),
        )
        if threshold_param is None:
            self._attachment_block(rule_id, BLOCK_ABSENT, [threshold_pin["id"]], governance_pins)
            return False, [], [], "blocked"
        threshold = Decimal(str(threshold_param["values"]))
        base_pins = [self._symbol_pin_entry(s) for s in subtotal_symbols]
        base_pins.append({"role": "parameter", "id": threshold_pin["id"], "version": threshold_pin["version"]})
        citation = requirement["citation"]
        base_pins.append({"role": "citation", "id": citation["id"], "version": citation["version"]})
        base_pins.append(self.ctx.adoption_pin)
        base_pins.extend(self.ctx.governance_pins)
        triggers = [
            {"subtotal": s, "value": _value_str(self.symbols[s]),
             "over": Decimal(str(self.symbols[s])) > threshold}
            for s in subtotal_symbols
        ]
        required = any(t["over"] for t in triggers)
        return required, base_pins, triggers, None

    @staticmethod
    def _v12_part_symbols(part: dict[str, Any]) -> list[str]:
        """attachment-rule.v12: every symbol an applying part reads."""
        symbols = [part["tie_out"]["line_symbol"], *(row_set["subtotal_symbol"] for row_set in part["row_sets"])]
        limited_to = part["tie_out"].get("limited_to")
        if isinstance(limited_to, dict):
            symbols.append(limited_to["symbol"])
        return symbols

    def _v12_part_status(self, part: dict[str, Any]) -> tuple[str, str | None]:
        """attachment-rule.v12: ``applies``, ``omitted`` (detail is the reason), or
        ``unreadable`` (detail names what the condition needs; never read as omission)."""
        condition = part.get("applies_when", "always")
        if condition == "line_nonzero":
            line_symbol = part["tie_out"]["line_symbol"]
            if line_symbol not in self.symbols:
                return "unreadable", line_symbol
            return ("applies", None) if Decimal(str(self.symbols[line_symbol])) != 0 else ("omitted", "line_is_zero")
        if condition == "family_nonempty":
            family_id = part["authority"]["source_family"]["id"]
            if family_id not in self.admissions:
                return "unreadable", family_id
            declaration = next(d for d in self.ctx.family_declarations if d["id"] == family_id)
            members = self.sources.get(declaration["member_predicate"]["fact_type"], [])
            return ("applies", None) if len(members) > 0 else ("omitted", "family_empty")
        return "applies", None

    @staticmethod
    def _derived_attachment_rows(rule: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            row_set["rows"]
            for part in rule["itemizations"]
            for row_set in part.get("row_sets", [])
            if row_set["rows"]["op"] == "collect_subject_results"
        ]

    def attempt_attachment(self, rule: dict[str, Any]) -> str:
        """Interpret one ADR-0036 attachment citizen directly from its
        declarative requirement/itemizations/completeness structure.

        Three atomic outcomes on the ratified triad, never an embedded state
        field: not-required is `inapplicable` (the ordinary guard_inapplicable
        family every other rule already uses when its guard evaluates false);
        required-and-incomplete is `blocked`, naming exactly the missing
        required answers (reusing DEPENDENCY_ABSENT - no new vocabulary);
        required-and-complete is `published`, pinned to every subtotal,
        itemization row, and Part III answer consumed. A tie-out mismatch
        hard-fails the attachment only (ITEMIZATION_TIE_OUT_VIOLATION),
        checked only once completeness already holds.
        """
        rule_id = rule["id"]
        requirement = rule["requirement"]

        governance_pins = [self.ctx.adoption_pin] + list(self.ctx.governance_pins)

        derived_rows: dict[str, tuple[tuple[str, str, str], ...]] = {}
        for derived_spec in self._derived_attachment_rows(rule):
            family_id = derived_spec["source_family"]["id"]
            if family_id not in self.admissions:
                # Keep the threshold's missing-prerequisite diagnostic when
                # an unadmitted family also leaves required subtotals or
                # lines unavailable. Coverage still gates every itemized row.
                if "subtotals" in requirement:
                    _, _, _, outcome = self._attachment_threshold_trigger(
                        requirement, governance_pins, rule_id,
                    )
                    if outcome is not None:
                        return outcome
                self._attachment_block(rule_id, "SOURCE_SET_UNCLOSED", [family_id], governance_pins)
                return "blocked"
            results = self._subject_results(derived_spec)
            missing_subjects = results.uncovered or results.blocked
            if missing_subjects:
                self._attachment_block(rule_id, BLOCK_INVALID, list(missing_subjects), governance_pins)
                return "blocked"
            derived_rows[derived_spec["symbol"]] = results.published

        if requirement.get("kind") == "family_nonempty":
            required, base_pins, triggers, outcome = self._attachment_family_nonempty_trigger(
                rule_id, requirement, governance_pins
            )
            if outcome is not None:
                return outcome
        elif requirement.get("kind") == "any_trigger":
            required = False
            base_pins = [self.ctx.adoption_pin, *list(self.ctx.governance_pins)]
            triggers = []
            for trigger in requirement["triggers"]:
                if trigger.get("kind") == "derived_activity":
                    fact_type_id = trigger["fact_type"]["id"]
                    active = derived_activity_present(
                        publications=self.publications,
                        dispositions=self.dispositions,
                        fact_type_id=fact_type_id,
                    )
                    citation = trigger["citation"]
                    base_pins.append({"role": "citation", "id": citation["id"], "version": citation["version"]})
                    triggers.append({
                        "kind": "derived_activity",
                        "fact_type": fact_type_id,
                        "over": active,
                    })
                    required = required or active
                else:
                    t_required, t_pins, t_triggers, outcome = self._attachment_threshold_trigger(
                        trigger, governance_pins, rule_id
                    )
                    if outcome is not None:
                        return outcome
                    base_pins.extend(t_pins)
                    triggers.extend(t_triggers)
                    required = required or t_required
        else:
            required, base_pins, triggers, outcome = self._attachment_threshold_trigger(
                requirement, governance_pins, rule_id
            )
            if outcome is not None:
                return outcome

        if not required:
            self.dispositions.append({
                "artifact_id": rule_id,
                "disposition": "inapplicable",
                "guard_result": False,
                "pins": _sorted_pins(base_pins),
            })
            self.resolved.add(rule_id)
            return "inapplicable"

        # attachment-rule.v12: decide which parts apply; every other schema evaluates all parts.
        parts_to_run: list[dict[str, Any]] = rule["itemizations"]
        omitted_parts: list[dict[str, str]] = []
        tie_out_violations: list[str] = []
        if rule["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS:
            parts_to_run = []
            for part in rule["itemizations"]:
                status, detail = self._v12_part_status(part)
                if status == "unreadable":
                    self._attachment_block(rule_id, BLOCK_ABSENT, [str(detail)], base_pins)
                    return "blocked"
                if status == "applies":
                    parts_to_run.append(part)
                    continue
                omitted_parts.append({"part_id": part["part_id"], "reason": str(detail)})
                line_symbol = part["tie_out"]["line_symbol"]
                if line_symbol in self.symbols and Decimal(str(self.symbols[line_symbol])) != 0:
                    tie_out_violations.append(f"{part['part_id']}:omitted_but_line_present")

        itemization_pins: list[dict[str, Any]] = []
        if rule["schema"] in ATTACHMENT_ROW_SET_SCHEMAS:
            itemization_symbols = sorted({
                symbol
                for part in parts_to_run
                for symbol in (
                    part["tie_out"]["line_symbol"],
                    *(row_set["subtotal_symbol"] for row_set in part["row_sets"]),
                    *([part["tie_out"]["limited_to"]["symbol"]] if rule["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS and isinstance(part["tie_out"].get("limited_to"), dict) else []),
                )
            })
            if rule["schema"] in _V6_SHAPE_ATTACHMENT_SCHEMAS:
                adjustment_symbols: list[str] = []
                for part in rule["itemizations"]:
                    has_selection = False
                    for adjustment in part["adjustment_rows"]:
                        selection = adjustment.get("selection")
                        if isinstance(selection, dict):
                            has_selection = True
                            status, spec = self._select_adjustment(adjustment)
                            if status == "refuse":
                                missing = [f"{part['part_id']}:{adjustment['kind']}"]
                                if (
                                    rule["schema"] in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS
                                    and adjustment.get("kind") == "nominee_distribution"
                                ):
                                    # The legacy/new nominee collision has a
                                    # shared bounded refusal vocabulary with
                                    # line 2b.  Keep the internal exclusive
                                    # diagnostic, but expose the same marker
                                    # on both dependents' durable ledgers.
                                    from packages.tax.nominee_consequences import BOTH_PRESENT_MISSING
                                    missing = [BOTH_PRESENT_MISSING]
                                block_code = (
                                    "DEPENDENCY_INVALID"
                                    if (
                                        rule["schema"] in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS
                                        and rule_id == "tax.us.2025.rule.attachment.schedule-b"
                                        and adjustment.get("kind") == "nominee_distribution"
                                    )
                                    else EXCLUSIVE_PRESENCE_CONFLICT
                                )
                                self._attachment_block(
                                    rule_id,
                                    block_code,
                                    missing,
                                    base_pins,
                                )
                                return "blocked"
                            if status == "ok" and spec is not None:
                                adjustment_symbols.append(spec["subtotal_symbol"])
                        else:
                            adjustment_symbols.append(adjustment["subtotal_symbol"])
                    adjustment_symbols.extend(part["tie_out"]["positive_subtotals"])
                    # A legacy direct row's tie-out may carry its subtotal
                    # only at the tie-out level.  For an exclusive row, the
                    # selected path above is the sole required adjustment
                    # subtotal; the tie-out list intentionally also names
                    # the unselected alternative(s).
                    if not has_selection:
                        adjustment_symbols.extend(part["tie_out"]["adjustment_subtotals"])
                itemization_symbols = sorted(set(itemization_symbols) | set(adjustment_symbols))
            missing_itemization = [symbol for symbol in itemization_symbols if symbol not in self.symbols]
            if missing_itemization:
                self._attachment_block(rule_id, BLOCK_ABSENT, missing_itemization, base_pins)
                return "blocked"
            itemization_pins = [self._symbol_pin_entry(symbol) for symbol in itemization_symbols]

        # Completeness: every required answer's presence is checked
        # independently before any value is read (ADR-0036 decision 4) - a
        # missing answer never masks, nor is masked by, another's presence.
        completeness = rule["completeness"]
        answer_specs: dict[str, dict[str, Any]] = {a["symbol"]: a for a in completeness["required_answers"]}
        required_answers: list[str] = list(answer_specs)
        branch_requirements = completeness.get("branch_requirements", [])

        missing_answers: list[str] = [s for s in required_answers if s not in self.symbols]
        triggered_extra_symbols: list[str] = []
        named_obligations: list[dict[str, str]] = []
        for branch in branch_requirements:
            when = branch["when_answer"]
            trigger_symbol = when["symbol"]
            if trigger_symbol not in self.symbols:
                # The trigger answer is itself required and already counted
                # in missing_answers; its branch cannot be evaluated without
                # reading a value ahead of presence, so it is skipped, not
                # guessed at (presence-before-value, never the reverse).
                continue
            if str(self.symbols[trigger_symbol]) != when["equals"]:
                continue
            for extra in branch.get("adds_required", []):
                extra_symbol = extra["symbol"]
                triggered_extra_symbols.append(extra_symbol)
                answer_specs[extra_symbol] = extra
                if extra_symbol not in self.symbols:
                    missing_answers.append(extra_symbol)
            for obligation in branch.get("names_obligations", []):
                named_obligations.append(dict(obligation))

        missing_answers = sorted(set(missing_answers))
        if missing_answers:
            answer_pins = list(base_pins)
            for s in required_answers + triggered_extra_symbols:
                if s in self.symbols:
                    answer_pins.append(self._symbol_pin_entry(s))
            self._attachment_block(rule_id, BLOCK_ABSENT, missing_answers, answer_pins)
            return "blocked"

        used_answer_symbols = sorted(set(required_answers) | set(triggered_extra_symbols))

        # ADR-0055 Decision 2/3: presence is checked first, independently
        # per answer, above; a "value"-checked answer already found present
        # is now compared to its declared required value. A mismatch is a
        # completeness violation distinct from absence - the current
        # finding read here is the exact one the presence check already
        # confirmed exists, never a new lookup. One pass names every
        # currently violated answer, never only the first.
        violated_answers = sorted(
            f"{s}={_value_str(self.symbols[s])}"
            for s in used_answer_symbols
            if answer_specs[s].get("check") == "value"
            and _value_str(self.symbols[s]) != answer_specs[s]["equals"]
        )
        if violated_answers:
            answer_pins = [self._symbol_pin_entry(s) for s in used_answer_symbols]
            self._attachment_block(
                rule_id, COMPLETENESS_VALUE_VIOLATION, violated_answers, base_pins + answer_pins
            )
            return "blocked"

        answers_value = {s: _value_str(self.symbols[s]) for s in used_answer_symbols}
        answer_pins = [self._symbol_pin_entry(s) for s in used_answer_symbols]

        # Itemization: rows pin the member findings collect_members gathers
        # from the same closed family, at the same horizon, lines 2b/3b
        # already collected; each part's row-sum ties out to its named line.
        itemizations_value: list[dict[str, Any]] = []
        row_pins: list[dict[str, Any]] = []
        for part in parts_to_run:
            if rule["schema"] in ATTACHMENT_LEGACY_SINGLE_ROW_SET_SCHEMAS:
                row_sets = [{"rows": part["rows"], "subtotal_symbol": part["tie_out"]["line_symbol"]}]
            else:
                row_sets = part["row_sets"]
            row_sets_value: list[dict[str, Any]] = []
            part_sum = Decimal(0)
            for row_set in row_sets:
                rows_spec = row_set["rows"]
                if rows_spec["op"] == "collect_subject_results":
                    entries = derived_rows[rows_spec["symbol"]]
                    pins = [
                        {"role": "input", "id": fid, "version": version, "origin": "derived"}
                        for fid, version, _ in entries
                    ]
                    entries = itemized_subject_results(rows_spec, entries)
                    values = [value for _, _, value in entries]
                    fids = [fid for fid, _, _ in entries]
                else:
                    fact_name = rows_spec["member_fact_type"]["id"]
                    values = self.sources.get(fact_name, [])
                    fids = self.source_fids.get(fact_name, [])
                    pins = [
                        {"role": "input", "id": fid, "version": self.source_finding_version(fid),
                         **({"origin": "assertion"} if self.use_v2 else {})}
                        for fid in fids
                    ]
                rows = [{"finding_id": fid, "value": val} for val, fid in zip(values, fids)]
                row_sum = sum((Decimal(v) for v in values), Decimal(0))
                subtotal_symbol = row_set["subtotal_symbol"]
                subtotal_value = Decimal(str(self.symbols[subtotal_symbol]))
                row_sets_value.append({
                    "source_family": rows_spec["source_family"],
                    "rows": rows,
                    "row_sum": _value_str(row_sum),
                    "subtotal": {"symbol": subtotal_symbol, "value": _value_str(subtotal_value)},
                })
                if row_sum != subtotal_value:
                    tie_out_violations.append(
                        f"{part['part_id']}:{rows_spec['source_family']['id']}:{subtotal_symbol}"
                    )
                part_sum += row_sum
                row_pins.extend(pins)
            adjustment_rows_value: list[dict[str, Any]] = []
            if rule["schema"] in _V6_SHAPE_ATTACHMENT_SCHEMAS:
                positive_subtotals = [
                    row_set["subtotal_symbol"] for row_set in part["row_sets"]
                ]
                declared_adjustment_subtotals: list[str] = []
                for row in part["adjustment_rows"]:
                    if "selection" in row:
                        declared_adjustment_subtotals.extend(
                            path["subtotal_symbol"] for path in row["selection"]["paths"]
                        )
                    else:
                        declared_adjustment_subtotals.append(row["subtotal_symbol"])
                tie_out = part["tie_out"]
                if (
                    tie_out["positive_subtotals"] != positive_subtotals
                    or tie_out["adjustment_subtotals"] != declared_adjustment_subtotals
                ):
                    tie_out_violations.append(f"{part['part_id']}:tie_out_declaration")
                for adjustment in part["adjustment_rows"]:
                    status, spec = self._select_adjustment(adjustment)
                    if status == "refuse":
                        missing = [f"{part['part_id']}:{adjustment['kind']}"]
                        if (
                            rule["schema"] in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS
                            and rule_id == "tax.us.2025.rule.attachment.schedule-b"
                            and adjustment.get("kind") == "nominee_distribution"
                        ):
                            from packages.tax.nominee_consequences import BOTH_PRESENT_MISSING
                            missing = [BOTH_PRESENT_MISSING]
                        block_code = (
                            "DEPENDENCY_INVALID"
                            if (
                                rule["schema"] in ATTACHMENT_EXCLUSIVE_SELECTION_SCHEMAS
                                and rule_id == "tax.us.2025.rule.attachment.schedule-b"
                                and adjustment.get("kind") == "nominee_distribution"
                            )
                            else EXCLUSIVE_PRESENCE_CONFLICT
                        )
                        self._attachment_block(
                            rule_id,
                            block_code,
                            missing,
                            governance_pins,
                        )
                        return "blocked"
                    if status == "omit" or spec is None:
                        continue
                    rows_spec = spec["rows_spec"]
                    rows, extra_pins = self._collect_row_source(rows_spec)
                    row_sum = sum((Decimal(str(row["value"])) for row in rows), Decimal(0))
                    subtotal_symbol = spec["subtotal_symbol"]
                    if subtotal_symbol not in self.symbols:
                        self._attachment_block(
                            rule_id, BLOCK_ABSENT, [subtotal_symbol], governance_pins
                        )
                        return "blocked"
                    subtotal_value = Decimal(str(self.symbols[subtotal_symbol]))
                    source_ref = (
                        rows_spec["source_family"]
                        if rows_spec.get("op") == "collect_members"
                        else rows_spec.get("fact_type")
                    )
                    adjustment_rows_value.append({
                        "kind": spec["kind"],
                        "label": spec["label"],
                        "sign": spec["sign"],
                        **({"source_family": source_ref} if rows_spec.get("op") == "collect_members" else {"fact_type": source_ref}),
                        "rows": rows,
                        "row_sum": _value_str(row_sum),
                        "signed_sum": _value_str(-row_sum),
                        "subtotal": {"symbol": subtotal_symbol, "value": _value_str(subtotal_value)},
                    })
                    if any(Decimal(str(row["value"])) < 0 for row in rows) or row_sum != subtotal_value:
                        tie_out_violations.append(
                            f"{part['part_id']}:{source_ref}:{subtotal_symbol}"
                        )
                    part_sum -= row_sum
                    row_pins.extend(extra_pins)
            tie_symbol = part["tie_out"]["line_symbol"]
            line_value = Decimal(str(self.symbols[tie_symbol]))
            if rule["schema"] in ATTACHMENT_LEGACY_SINGLE_ROW_SET_SCHEMAS:
                legacy = row_sets_value[0]
                itemizations_value.append({
                    "part_id": part["part_id"],
                    "rows": legacy["rows"],
                    "row_sum": legacy["row_sum"],
                    "tie_out": {"line_symbol": tie_symbol, "line_value": _value_str(line_value)},
                })
            else:
                itemizations_value.append({
                    "part_id": part["part_id"],
                    "row_sets": row_sets_value,
                    **({"adjustment_rows": adjustment_rows_value} if rule["schema"] in _V6_SHAPE_ATTACHMENT_SCHEMAS else {}),
                    "part_sum": _value_str(part_sum),
                    "tie_out": {"line_symbol": tie_symbol, "line_value": _value_str(line_value)},
                    **(
                        {
                            "limited_to": {
                                "symbol": part["tie_out"]["limited_to"]["symbol"],
                                "label": part["tie_out"]["limited_to"]["label"],
                                "value": _value_str(Decimal(str(self.symbols[part["tie_out"]["limited_to"]["symbol"]]))),
                            },
                            "not_counted": _value_str(part_sum - line_value),
                        }
                        if rule["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS and isinstance(part["tie_out"].get("limited_to"), dict)
                        else {}
                    ),
                })
            expected_line = part_sum
            if rule["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS and isinstance(part["tie_out"].get("limited_to"), dict):
                expected_line = min(part_sum, Decimal(str(self.symbols[part["tie_out"]["limited_to"]["symbol"]])))
            if expected_line != line_value:
                tie_out_violations.append(f"{part['part_id']}:{tie_symbol}")

        if tie_out_violations:
            self._attachment_block(
                rule_id, ITEMIZATION_TIE_OUT_VIOLATION, sorted(set(tie_out_violations)),
                base_pins + itemization_pins + answer_pins + (row_pins if rule["schema"] in ATTACHMENT_ROW_SET_SCHEMAS else []),
            )
            return "blocked"

        value = {
            "required": True,
            "triggers": triggers,
            "itemizations": itemizations_value,
            "answers": answers_value,
            "named_obligations": named_obligations,
            **({"omitted_parts": omitted_parts} if rule["schema"] in ATTACHMENT_CONDITIONAL_LIMITED_PART_SCHEMAS else {}),
        }
        symbol = rule["publishes"]
        pins = _sorted_pins(base_pins + itemization_pins + answer_pins + row_pins)
        schema_ver = "v3" if any(pin.get("origin") == "derived" for pin in row_pins) else "v2"
        body = {"symbol": symbol, "value": value, "pins": pins}
        finding = {
            "schema": f"derived-finding.{schema_ver}",
            "id": derived_finding_id(body),
            "symbol": symbol,
            "value": value,
            "version": schema_ver,
            "pins": pins,
        }
        act = {"run_id": self.ctx.run_id, "finding": finding}
        self.schemas.validate_declared(finding)
        self.publications.append(Publication(act=act, finding=finding))
        self.symbol_publisher[symbol] = rule
        self.dispositions.append({
            "artifact_id": rule_id,
            "disposition": "published",
            "pins": pins,
            "finding_id": finding["id"],
            "act_id": _content_id("act:publication:", act),
            "symbol": symbol,
        })
        self.symbols[symbol] = value
        self.symbol_pin[symbol] = (finding["id"], schema_ver, "input", "assertion")
        self.resolved.add(rule_id)
        return "published"

    def _record_blocked(self, rule: dict[str, Any], access: AccessLog, code: str, missing: list[str]) -> None:
        code, missing = self._apply_covered_flag_block(code, missing)
        rule_id = rule["id"]
        self.blocked.append({"artifact_id": rule_id, "code": code, "missing": missing})
        disposition_row = {
            "artifact_id": rule_id,
            "disposition": "blocked",
            "pins": self.ledger_pins_for(rule, access)
        }
        if self.use_v2:
            # derivation-record.v8 enumerates a closed blocked-code set.
            # Internal family-validation codes stay on `self.blocked`; the
            # recorded disposition uses the existing invalid-dependency
            # category and carries the named missing codes unchanged.
            disposition_row["code"] = (
                code if code in RECORD_CODES else "DEPENDENCY_INVALID"
            )
            disposition_row["missing"] = missing
        self.dispositions.append(disposition_row)
        self.resolved.add(rule_id)

    def record_named_block(
        self,
        *,
        rule_id: str,
        code: str,
        missing: list[str],
        pins: list[dict[str, Any]],
        symbol: str | None = None,
        explanation_causes: Sequence[str] = (),
    ) -> None:
        """Append one named blocked disposition row without an ``AccessLog``.

        For dispatch shapes that block per group rather than once per rule
        id (ADR successor aggregate-supportability: one row per report
        whose combined current-year claim exceeds it) and so cannot go
        through ``_record_blocked``'s evaluator-access-derived pin
        resolution. Mirrors its v2 disposition shape and the same
        ``RECORD_CODES`` collapse-to-``DEPENDENCY_INVALID`` fallback.
        Does not mark ``rule_id`` resolved — callers append one row per
        group and resolve the rule id once, after every group is checked.
        ``symbol`` is the ADR-0074 group identity on a nominee row; omitted
        for existing aggregate-supportability callers.
        """
        code, missing = self._apply_covered_flag_block(code, missing)
        # Classification uses the ordinary blocker. Additional names only
        # explain the already classified result.
        for name in explanation_causes:
            if name not in missing:
                missing.append(name)
        self.blocked.append({"artifact_id": rule_id, "code": code, "missing": list(missing)})
        ledger_pins = [pin for pin in pins if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES]
        disposition_row: dict[str, Any] = {
            "artifact_id": rule_id,
            "disposition": "blocked",
            "pins": _sorted_pins(ledger_pins),
        }
        if self.use_v2:
            disposition_row["code"] = code if code in RECORD_CODES else "DEPENDENCY_INVALID"
            disposition_row["missing"] = list(missing)
        if symbol is not None:
            disposition_row["symbol"] = symbol
        self.dispositions.append(disposition_row)

    def _apply_covered_flag_block(self, code: str, missing: list[str]) -> tuple[str, list[str]]:
        """Name the covered-flag refusal when this row's missing family was dropped."""
        from packages.tax.loader import COVERED_FLAG_REFUSAL_CODE

        return covered_flag_block(
            code, missing, self.refused_covered_families, COVERED_FLAG_REFUSAL_CODE,
        )

    def evaluate_pairing_scoped_rule(
        self,
        *,
        pairing_type: str,
        left_type: str,
        right_type: str,
        rule_id: str,
        rule_version: str,
        symbol_for: Any,
        evaluate_one: Any,
        rule_role: str = "computation",
        extra_pins: list[dict[str, Any]] | None = None,
    ) -> Any:
        """Apply the ADR-0070/0071 per-pairing dispatch primitive on this run.

        Later production rules (supportability; current-year and basis
        consequences) call this once per rule id. Each call publishes at
        most one finding per pairing; two rules are two independent calls.
        Blocked pairings write the named code onto the schema-validated
        disposition ledger when it is in RECORD_CODES.
        """
        from packages.derivation.pairing_dispatch import (
            evaluate_pairing_scoped_rule as dispatch,
        )

        pins = (
            list(extra_pins)
            if extra_pins is not None
            else [self.ctx.adoption_pin, *self.ctx.governance_pins]
        )
        result = dispatch(
            sources=self.live_sources,
            pairing_type=pairing_type,
            left_type=left_type,
            right_type=right_type,
            rule_id=rule_id,
            rule_version=rule_version,
            rule_role=rule_role,
            symbol_for=symbol_for,
            evaluate_one=evaluate_one,
            extra_pins=pins,
            schemas=self.schemas,
        )
        for finding in result.publications:
            self._record_derived_publication(finding, rule_id=rule_id)
            self._append_live_source_from_finding(finding)
        for row in result.blocked:
            self.blocked.append({
                "artifact_id": rule_id,
                "code": row.code,
                "missing": list(row.missing),
                "pairing_fact_id": row.pairing_fact_id,
            })
            ledger_pins = [
                pin for pin in row.pins
                if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES
            ]
            disposition_row = {
                "artifact_id": rule_id,
                "disposition": "blocked",
                "pins": ledger_pins,
            }
            if self.use_v2:
                disposition_row["code"] = (
                    row.code if row.code in RECORD_CODES else "DEPENDENCY_INVALID"
                )
                disposition_row["missing"] = list(row.missing)
            self.dispositions.append(disposition_row)
        self.resolved.add(rule_id)
        return result

    def evaluate_subject_scoped_rule(
        self,
        *,
        subject_type: str,
        rule: dict[str, Any],
    ) -> Any:
        """Evaluate one declared rule once per collected subject.

        Calling code invokes this. Nothing in the rule content selects it.
        Each subject records one published finding, one inapplicable row, or
        one blocked row, and one subject's outcome does not bind another
        subject's findings.

        A published finding is also appended as a temporary same-run source
        carrying that subject's structured keys, taken from the subject
        ``SourceFact`` at dispatch time. The finding itself gains no keys.
        """
        from packages.derivation.subject_dispatch import (
            evaluate_subject_scoped_rule as dispatch,
        )

        result = dispatch(
            sources=self.live_sources,
            subject_type=subject_type,
            rule=rule,
            run=self,
        )
        # Init records this finding only when the symbol is unbound. A
        # subject can still pin it. One derived-finding.v2 per content id,
        # validated, and no disposition row — the same shape init uses.
        recorded = {pub.finding.get("id") for pub in self.publications}
        for finding in result.declared_defaults:
            finding_id = finding["id"]
            if finding_id in recorded:
                continue
            self.schemas.validate_declared(finding)
            act = {"run_id": self.ctx.run_id, "finding": finding}
            self.publications.append(Publication(act=act, finding=finding))
            recorded.add(finding_id)
        rule_id = str(rule["id"])
        for finding, subject_keys, result_type in zip(
            result.publications,
            result.publication_subject_keys,
            result.publication_result_fact_types,
            strict=True,
        ):
            self._record_derived_publication(finding, rule_id=rule_id)
            if result_type is not None:
                # Keep the exact keyed symbol's type for ordinary refs to
                # ``publishes|subject_fact_id`` as well as on its SourceFact
                # row for declared-subject joins. Each subject has its own
                # full symbol key, so one result cannot overwrite another.
                self.symbol_result_fact_types[str(finding["symbol"])] = result_type
            self._append_live_source_from_finding(
                finding, keys=subject_keys, result_fact_type=result_type,
            )
        for inapplicable_outcome in result.inapplicable:
            ledger_pins = [
                pin for pin in inapplicable_outcome.pins
                if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES
            ]
            inapplicable_row: dict[str, Any] = {
                "artifact_id": rule_id,
                "disposition": "inapplicable",
                "guard_result": False,
                "pins": ledger_pins,
            }
            if self.use_v2:
                inapplicable_row["symbol"] = inapplicable_outcome.symbol
            self.dispositions.append(inapplicable_row)
        for blocked_outcome in result.blocked:
            self.blocked.append({
                "artifact_id": rule_id,
                "code": blocked_outcome.code,
                "missing": list(blocked_outcome.missing),
                "subject_fact_id": blocked_outcome.subject_fact_id,
            })
            ledger_pins = [
                pin for pin in blocked_outcome.pins
                if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES
            ]
            blocked_row: dict[str, Any] = {
                "artifact_id": rule_id,
                "disposition": "blocked",
                "pins": ledger_pins,
            }
            if self.use_v2:
                blocked_row["code"] = (
                    blocked_outcome.code if blocked_outcome.code in RECORD_CODES else "DEPENDENCY_INVALID"
                )
                blocked_row["missing"] = list(blocked_outcome.missing)
                blocked_row["symbol"] = blocked_outcome.symbol
            self.dispositions.append(blocked_row)
        self.resolved.add(rule_id)
        return result

    def _try_pairing_scoped(self, rule: dict[str, Any]) -> str | None:
        """Dispatch a pairing-scoped adopted rule, or ``None`` if not one.

        Lazy import keeps the derivation↔tax cycle at call time (the same
        shape as this method's ``pairing_dispatch`` import): tax.supportability
        already imports runner helpers, so a module-level import here would
        fail at load.
        """
        from packages.tax.supportability import try_dispatch

        return try_dispatch(self, rule)

    def _evaluate_pairing_scoped_consequence(self, rule: dict[str, Any]) -> str:
        """ADR-0071: one pairing-scoped consequence rule, via the shared primitive."""
        from packages.tax.pairing_consequences import dispatch_consequence_on_run

        result = dispatch_consequence_on_run(self, rule)
        if result.publications:
            return "published"
        if result.blocked:
            return "blocked"
        return "published"

    def _encode_source_value(self, value: Any) -> str:
        if isinstance(value, (dict, list, bool)) or value is None:
            return json.dumps(value, sort_keys=True)
        return str(value)

    def _append_live_source(
        self,
        *,
        name: str,
        value: Any,
        finding_id: str,
        fact_id: str | None,
        keys: tuple[tuple[str, str], ...] | None = None,
        result_fact_type: tuple[str, str] | None = None,
        finding_version: str = "v1",
    ) -> None:
        # Keys are supplied by the caller or omitted. The rendered symbol is
        # not parsed for them. Per-subject dispatch passes the subject
        # SourceFact's structured keys onto this temporary source only.
        # Every other caller leaves them unset, and a consumer that needs
        # identity from an unkeyed source must refuse it rather than parse
        # the suffix (packages/tax/nominee_consequences._validated_keys).
        encoded = self._encode_source_value(value)
        if not isinstance(finding_version, str) or not finding_version:
            raise ValueError("missing source finding version")
        previous = self.source_finding_versions.setdefault(finding_id, finding_version)
        if previous != finding_version:
            raise ValueError("conflicting source finding versions")
        recorded = SourceFact(
            name=name,
            value=encoded,
            finding_id=finding_id,
            fact_id=fact_id,
            keys=keys,
            result_fact_type=result_fact_type or self.symbol_result_fact_types.get(name),
            finding_version=finding_version,
        )
        self.live_sources.append(recorded)
        self.sources.setdefault(name, []).append(encoded)
        self.source_fids.setdefault(name, []).append(finding_id)
        self.source_fact_ids.setdefault(name, []).append(fact_id or finding_id)
        self._record_paired_source(recorded)

    def _append_live_source_from_finding(
        self,
        finding: dict[str, Any],
        *,
        keys: tuple[tuple[str, str], ...] | None = None,
        result_fact_type: tuple[str, str] | None = None,
    ) -> None:
        symbol = finding["symbol"]
        prefix, separator, suffix = symbol.partition("|")
        source_name = prefix
        source_fact_id = suffix if separator else finding["id"]
        self._append_live_source(
            name=source_name,
            value=finding["value"],
            finding_id=finding["id"],
            fact_id=source_fact_id or finding["id"],
            keys=keys,
            result_fact_type=result_fact_type or self.symbol_result_fact_types.get(symbol),
            finding_version=finding["version"],
        )

    def _record_derived_publication(
        self, finding: dict[str, Any], *, rule_id: str
    ) -> None:
        act = {"run_id": self.ctx.run_id, "finding": finding}
        self.publications.append(Publication(act=act, finding=finding))
        self.symbols[finding["symbol"]] = finding["value"]
        self.symbol_pin[finding["symbol"]] = (
            finding["id"],
            finding.get("version", "v2"),
            "input",
            "assertion" if self.use_v2 else None,
        )
        ledger_pins = [
            pin for pin in finding["pins"]
            if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES
        ]
        disposition_row = {
            "artifact_id": rule_id,
            "disposition": "published",
            "pins": ledger_pins,
        }
        if self.use_v2:
            disposition_row["finding_id"] = finding["id"]
            disposition_row["act_id"] = _content_id("act:publication:", act)
            disposition_row["symbol"] = finding["symbol"]
        self.dispositions.append(disposition_row)

    def absorb_association_result(self, result: Any) -> None:
        """Fold ADR-0068 publications and refusals onto this run's ledger."""
        from packages.tax.identity_association import (
            ASSOCIATION_AMBIGUOUS,
            ASSOCIATION_SYMBOL,
        )

        for finding in result.publications:
            self._record_derived_publication(finding, rule_id=ASSOCIATION_SYMBOL)
            self._append_live_source(
                name=ASSOCIATION_SYMBOL,
                value=finding["value"],
                finding_id=finding["id"],
                fact_id=finding["id"],
                finding_version=finding["version"],
            )
        for refusal in result.refusals:
            self.blocked.append({
                "artifact_id": ASSOCIATION_SYMBOL,
                "code": refusal.code,
                "missing": list(refusal.candidate_right_fact_ids),
                "left_fact_id": refusal.left_fact_id,
            })
            disposition_row = {
                "artifact_id": ASSOCIATION_SYMBOL,
                "disposition": "blocked",
                # ADR-0072 production wiring: identity_association is not a
                # package rule-artifact member (it has no "publishes"), so
                # the presentation projector's ``_dispositions_by_symbol``
                # cannot resolve ``artifact_id`` through ``rules_by_id`` the
                # way it does for ordinary rule blocks. Naming the symbol
                # directly (the same per-acquisition symbol a successful
                # association would have published) closes this gap for
                # every association refusal code, not only the new one.
                "symbol": f"{ASSOCIATION_SYMBOL}|{refusal.left_fact_id}",
                "pins": [self.ctx.adoption_pin, *self.ctx.governance_pins],
            }
            if self.use_v2:
                disposition_row["code"] = (
                    refusal.code if refusal.code in RECORD_CODES else ASSOCIATION_AMBIGUOUS
                )
                disposition_row["missing"] = list(refusal.candidate_right_fact_ids)
            self.dispositions.append(disposition_row)

    def publish_symbol_finding(
        self,
        *,
        rule_id: str,
        symbol: str,
        value: Any,
        pins: list[dict[str, Any]],
        source_name: str,
        source_fact_id: str,
    ) -> dict[str, Any]:
        """Publish one derived finding and expose it as a live source."""
        sorted_pins = _sorted_pins(pins)
        body = {"symbol": symbol, "value": value, "pins": sorted_pins}
        finding = {
            "schema": "derived-finding.v2",
            "id": _content_id("finding:derived:", body),
            "symbol": symbol,
            "value": value,
            "version": "v2",
            "pins": sorted_pins,
        }
        self.schemas.validate_declared(finding)
        self._record_derived_publication(finding, rule_id=rule_id)
        self._append_live_source(
            name=source_name,
            value=value,
            finding_id=finding["id"],
            fact_id=source_fact_id,
            finding_version=finding["version"],
        )
        self.resolved.add(rule_id)
        return finding

    def _finalize_publisher(self, rule: dict[str, Any]) -> None:
        """Resolve one unreached publisher of a declared read, as finalize would."""
        if isinstance(rule.get("subject"), dict):
            self.evaluate_subject_scoped_rule(subject_type=rule["subject"]["id"], rule=rule)
        else:
            self.attempt(rule)

    def finalize_unreached(self) -> None:
        """Rules that never became eligible saturate blocked on their gap."""
        for rule in self.ctx.rules:
            if rule["id"] in self.resolved:
                continue

            if isinstance(rule.get("subject"), dict):
                # A rule the loop never found eligible is otherwise
                # evaluated once, unsuffixed, below. ADR 0076 Part 1: the
                # same per-subject call takes this path too.
                self.evaluate_subject_scoped_rule(
                    subject_type=rule["subject"]["id"], rule=rule
                )
                continue

            if rule.get("schema") in ATTACHMENT_SCHEMAS:
                # The compiled `.member-validation` prerequisite must gate
                # attachment scheduling here too - `attempt_attachment`
                # itself never reads `requires`, only its own requirement/
                # itemization symbols, so an unresolved rule that only ever
                # reaches this fallback path must still honor the compiled
                # edge instead of silently attempting anyway.
                missing_prereqs = [
                    req for req in rule.get("requires", [])
                    if req.endswith(".member-validation") and req not in self.symbols
                ]
                if missing_prereqs:
                    governance_pins = [self.ctx.adoption_pin] + list(self.ctx.governance_pins)
                    self._attachment_block(rule["id"], BLOCK_ABSENT, missing_prereqs, governance_pins)
                    continue
                publisher_ids = {spec["publisher"]["id"] for spec in self._derived_attachment_rows(rule)}
                for publisher in self.ctx.rules:
                    if publisher["id"] in publisher_ids and publisher["id"] not in self.resolved:
                        self._finalize_publisher(publisher)
                self.attempt_attachment(rule)
                continue

            if rule.get("schema") in RULE_LINE2B_V9_SCHEMAS and (
                "selection" in rule or "aggregation" in rule
            ):
                # Selection and aggregation declarations own their fallback
                # behavior; the ordinary fallback below assumes a top-level
                # `value`, which v9 deliberately omits for these shapes.
                self.attempt(rule)
                continue

            if is_v13_selection_rule(rule):
                # Part 3: the selected declaration's per-subject publishers
                # record their results before the read, here as in the loop.
                if _selection_contract_failure(rule) is None:
                    for path in (rule.get("selection") or {}).get("paths") or []:
                        kind, members = _activity_members(path.get("activity") if isinstance(path, dict) else None)
                        if kind != "derived_activity":
                            continue
                        for member in members:
                            for candidate in self.ctx.rules:
                                if candidate.get("publishes") == member and candidate["id"] not in self.resolved:
                                    self._finalize_publisher(candidate)
                    plan, declaration = self._selection_plan(rule)
                    if plan != "conflict":
                        for publisher in self.selection_read_publishers(declaration):
                            if publisher["id"] not in self.resolved:
                                self._finalize_publisher(publisher)
                self.attempt(rule)
                continue

            if _never_ordinary(rule):
                self.attempt(rule)
                continue

            # A false guard is an atomic inapplicable disposition even when
            # later numeric dependencies are absent.  Preflight only far
            # enough to prove false: a true or blocked preflight retains the
            # established missing-dependency/conflict/fallback precedence
            # below.  This lets declared guards classify their branch before
            # numeric work without turning missing inputs into assumed values.
            guard_access = AccessLog()
            guard_blocked: EvalBlocked | None = None
            try:
                guard_preflight = evaluate(rule["when"], self.env(), guard_access)
            except EvalBlocked as exc:
                guard_preflight = None
                guard_blocked = exc
            if guard_preflight is False:
                self.dispositions.append({
                    "artifact_id": rule["id"],
                    "disposition": "inapplicable",
                    "guard_result": False,
                    "pins": self.ledger_pins_for(rule, guard_access),
                })
                self.resolved.add(rule["id"])
                continue

            # 1. If any dependency is absent -> blocked.
            # Same two preferences as attempt(): a closure-check witness records
            # its require_closed before an injected member-validation require,
            # and a blocked count inside any contributes its later-arm refs.
            missing = [req for req in rule["requires"] if req not in self.symbols]
            if missing:
                if (
                    guard_blocked is not None
                    and guard_blocked.from_declaring_block
                    and guard_blocked.missing
                ):
                    self._record_blocked(
                        rule, guard_access, guard_blocked.category, list(guard_blocked.missing)
                    )
                    continue
                if guard_blocked is not None:
                    causes = _box4_closure_causes(
                        rule, guard_blocked, missing, self.env(),
                        settle_decided=self._settles_decided_causes(),
                    )
                    if causes:
                        self._record_blocked(rule, guard_access, guard_blocked.category, causes)
                        continue
                if guard_blocked is not None and self._later_any_arm_refs_while_count_blocked():
                    if _is_closure_check_witness(rule):
                        self._record_blocked(
                            rule, guard_access, guard_blocked.category, list(guard_blocked.missing)
                        )
                        continue
                    for name in _later_arm_names(guard_blocked):
                        if name not in missing:
                            missing.append(name)
                if self._unconditional_causes_named():
                    # Core v118: after the recorded list, every cause the
                    # rule reaches whatever the unanswered inputs are.
                    for name in self._unconditional_causes(rule):
                        if name not in missing:
                            missing.append(name)
                self.blocked.append({"artifact_id": rule["id"], "code": BLOCK_ABSENT, "missing": missing})
                disposition_row = {
                    "artifact_id": rule["id"],
                    "disposition": "blocked",
                    "pins": []
                }
                if self.use_v2:
                    disposition_row["code"] = "DEPENDENCY_ABSENT"
                    disposition_row["missing"] = missing
                self.dispositions.append(disposition_row)
                self.resolved.add(rule["id"])
                continue

            # 2. Else if output symbol already published by another producer under conflict semantics -> inapplicable conflict-loser
            symbol = rule["publishes"]
            if symbol in self.symbols:
                winner = self.symbol_publisher.get(symbol)
                disposition_row = {
                    "artifact_id": rule["id"],
                    "disposition": "inapplicable",
                    "pins": []
                }
                if self.use_v2:
                    if winner:
                        disposition_row["superseded_by"] = {"role": "package", "id": winner["id"], "version": winner["version"]}
                self.dispositions.append(disposition_row)
                self.resolved.add(rule["id"])
                continue

            # 3. Else evaluate (fallback)
            access = AccessLog()
            try:
                guard = evaluate(rule["when"], self.env(), access)
            except EvalBlocked as exc:
                self._record_blocked(rule, access, exc.category, exc.missing)
                continue
            if not guard:
                disposition_row = {
                    "artifact_id": rule["id"],
                    "disposition": "inapplicable",
                    "guard_result": False,
                    "pins": self.ledger_pins_for(rule, access)
                }
                self.dispositions.append(disposition_row)
                self.resolved.add(rule["id"])
                continue

            try:
                value = evaluate(rule["value"], self.env(), access)
            except EvalBlocked as exc:
                self._record_blocked(rule, access, exc.category, exc.missing)
                continue

            pins = self.pins_for(rule, access)
            provenance = "assertion"
            if self.use_v2:
                for pin in pins:
                    if pin.get("role") == "input" and pin.get("origin") == "declared_default":
                        provenance = "declared_default"
                        break
            schema_ver = "v2" if self.use_v2 else "v1"
            body = {"symbol": symbol, "value": _value_str(value), "pins": pins}
            finding = {
                "schema": f"derived-finding.{schema_ver}",
                "id": _content_id("finding:derived:", body),
                "symbol": symbol,
                "value": body["value"],
                "version": schema_ver,
                "pins": pins,
            }
            act = {"run_id": self.ctx.run_id, "finding": finding}
            if self.use_v2:
                self.schemas.validate_declared(finding)
            else:
                self.schemas.validate(PUBLICATION_ACT_SCHEMA, act)
                self.schemas.validate_declared(finding)
            self.publications.append(Publication(act=act, finding=finding))

            self.symbol_publisher[symbol] = rule

            disposition_row = {
                "artifact_id": rule["id"],
                "disposition": "published",
                "pins": self.ledger_pins_for(rule, access)
            }
            if self.use_v2:
                disposition_row["finding_id"] = finding["id"]
                disposition_row["act_id"] = _content_id("act:publication:", act)
                disposition_row["symbol"] = symbol
            self.dispositions.append(disposition_row)

            self.symbols[symbol] = value
            if access.result_fact_type is not None:
                self.symbol_result_fact_types[symbol] = access.result_fact_type
            # Downstream refs to this symbol pin THIS derived finding, as an input.
            self.symbol_pin[symbol] = (finding["id"], schema_ver, "input", provenance if self.use_v2 else None)
            self.resolved.add(rule["id"])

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
            if nominee_rule["id"] not in state.resolved and state.is_eligible(nominee_rule):
                state.attempt(nominee_rule)
            break
    for aggregate_rule in ctx.rules:
        if is_nominee_aggregate_rule(aggregate_rule):
            if aggregate_rule["id"] not in state.resolved and state.is_eligible(aggregate_rule):
                state.attempt(aggregate_rule)
            break
    progress = True
    while progress:
        progress = False
        for rule in ctx.rules:
            if rule["id"] in state.resolved or not state.is_eligible(rule):
                continue
            if rule.get("schema") in ATTACHMENT_SCHEMAS:
                state.attempt_attachment(rule)
            else:
                state.attempt(rule)
            progress = True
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
    use_v2 = any(
        rule.get("schema") in RULE_V2_RECORD_SCHEMAS
        for rule in ctx.rules
    ) or _uses_attachment_machinery(ctx.rules)
    start_run(
        stream,
        record_id=start_record_id,
        run_id=ctx.run_id,
        workspace_revision=workspace_revision,
        governance_pins=ctx.governance_pins,
        adoption_pin=ctx.adoption_pin,
        adopted_packages=adopted_packages,
        use_v2=use_v2,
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
            use_v2=use_v2,
        )
    )
    return result
