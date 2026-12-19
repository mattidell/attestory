"""Runner contracts, closure checks and content-addressed identity."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any, Mapping

from packages.derivation.evaluator import (
    BLOCK_CLOSURE,
    Environment,
    EvalBlocked,
    collect_decided_causes,
)
from packages.derivation.shapes import is_attachment, takes_subject_selection
from packages.derivation.source_authority import families_refused_for_unreported_basis
from packages.derivation.runner_parts.records import RunContext


def _value_str(value: Any) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


_LEDGER_EXCLUDED_PIN_ROLES = frozenset(
    {"computation", "applicability", "field-mapping", "cross-form-bridge"}
)

# ADR-0036: attachment rules (``shapes.is_attachment``) carry no
# `when`/`value` expression tree - they are interpreted directly from their
# declarative requirement/itemizations/completeness structure by
# `_Run.attempt_attachment`, not by `evaluate()`.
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
    """A rule declaring a subject-reading ``selection`` (ADR 0077 Part 4)."""
    return takes_subject_selection(rule) and "selection" in rule


def _never_ordinary(rule: dict[str, Any]) -> bool:
    """A rule-artifact shape the ordinary value path must never evaluate.

    The bounded v9 line-2b citizen and a v13 selection have their own
    dispatch. Anything else carrying ``selection`` or ``aggregation``, or
    lacking a top-level ``value``, would otherwise fall through to
    ``rule["value"]``.
    """
    if is_attachment(rule):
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
    rule: dict[str, Any], block: EvalBlocked, missing: list[str], env: Environment,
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
    other_withholding = collect_decided_causes({**when, "args": original}, env)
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
