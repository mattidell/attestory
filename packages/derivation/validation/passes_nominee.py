"""Pass 2b of package validation: the bounded declared nominee contract.

The v9 rule schema is intentionally generic enough to carry a future declarative
shape, but only the exact line-2b successor and its distinct aggregate producer
are authorized in this package family. This keeps copied syntax inspectable and
inert.
"""

from __future__ import annotations

from functools import partial
from typing import Any, Callable, Mapping

from packages.derivation.shapes import has_declared_shape
from packages.derivation.validation.closure import (
    _DECLARED_LINE2B_BASE_REQUIRES,
    _DECLARED_LINE2B_DERIVED_SUBTOTAL,
    _DECLARED_LINE2B_ID,
    _DECLARED_LINE2B_LEGACY_FAMILY,
    _DECLARED_LINE2B_LEGACY_MEMBER,
    _DECLARED_LINE2B_LEGACY_SUBTOTAL,
    _DECLARED_LINE2B_VERSION,
    _NOMINEE_AGGREGATE_ID,
    _NOMINEE_AGGREGATE_VERSION,
    _NOMINEE_REDUCTION_FACT_TYPE,
    _NOMINEE_REDUCTION_ID,
    _NOMINEE_REDUCTION_SYMBOL_PREFIX,
    _NOMINEE_REDUCTION_VERSION,
)
from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.expressions import _iter_bounded_selection_dynamic_ops
from packages.derivation.validation.walkers import (
    _iter_bound_source_names,
    _iter_collect_source_sets,
    _iter_parameter_and_table_refs,
    _iter_ref_names,
    _iter_require_closed_source_sets,
)


_ContractIssue = Callable[[Mapping[str, Any], str, str], None]


def _report_contract_issue(
    ctx: ValidationContext, member: Mapping[str, Any], code: str, detail: str
) -> None:
    from packages.derivation.package_validation import MemberIssue

    ctx.issues.append(MemberIssue(
        str(member.get("id", ctx.package_id)),
        str(member.get("version", ctx.package.get("version", ""))),
        code,
        detail,
    ))


def _check_selection_path(
    ctx: ValidationContext,
    citizen: Mapping[str, Any],
    path_id: str,
    expected: dict[str, Any],
    path: Mapping[str, Any],
    expected_requires: Mapping[str, frozenset[str]],
    contract_source_families: Mapping[Any, dict[str, Any]],
    _contract_issue: _ContractIssue,
) -> None:
    """One declared line-2b selection path: activity, dependencies, expressions and pins."""
    fact_surface = ctx.fact_surface

    if path.get("activity") != expected:
        _contract_issue(
            citizen,
            "RULE_SELECTION_ACTIVITY_INVALID",
            f"line-2b {path_id} path activity does not name the "
            "adopted legacy source or derived nominee fact type",
        )
    activity = path.get("activity")
    if isinstance(activity, Mapping):
        if path_id == "legacy":
            family_pin = activity.get("source_family")
            family = (
                contract_source_families.get((family_pin.get("id"), family_pin.get("version")))
                if isinstance(family_pin, Mapping)
                else None
            )
            member_pin = activity.get("member_fact_type")
            member_key = (
                (member_pin.get("id"), member_pin.get("version"))
                if isinstance(member_pin, Mapping)
                else (None, None)
            )
            expected_member_key = (
                _DECLARED_LINE2B_LEGACY_MEMBER,
                "v1",
            )
            if (
                family is None
                or family.get("authorizes_subtotal") != _DECLARED_LINE2B_LEGACY_SUBTOTAL
                or family.get("member_predicate", {}).get("fact_type")
                != _DECLARED_LINE2B_LEGACY_MEMBER
                or member_key != expected_member_key
                or member_key not in fact_surface
            ):
                _contract_issue(
                    citizen,
                    "RULE_SELECTION_ACTIVITY_SURFACE_INVALID",
                    "line-2b legacy activity must resolve to its admitted "
                    "nominee source family and member fact type",
                )
        else:
            fact_pin = activity.get("fact_type")
            fact_key = (
                (fact_pin.get("id"), fact_pin.get("version"))
                if isinstance(fact_pin, Mapping)
                else (None, None)
            )
            if fact_key != (_NOMINEE_REDUCTION_FACT_TYPE, "v1") or fact_key not in fact_surface:
                _contract_issue(
                    citizen,
                    "RULE_SELECTION_ACTIVITY_SURFACE_INVALID",
                    "line-2b new activity must resolve to the admitted "
                    "nominee-reduction fact type",
                )
    actual_requires = set(path.get("requires", []))
    if actual_requires != expected_requires[path_id]:
        _contract_issue(
            citizen,
            "RULE_SELECTION_DEPENDENCIES_INVALID",
            f"line-2b {path_id} path requires {sorted(actual_requires)}, "
            f"expected {sorted(expected_requires[path_id])}",
        )
    when_refs = set(_iter_ref_names(path.get("when")))
    value_refs = set(_iter_ref_names(path.get("value")))
    expression_refs = when_refs | value_refs
    if expression_refs != actual_requires:
        _contract_issue(
            citizen,
            "RULE_SELECTION_EXPRESSION_INVALID",
            f"line-2b {path_id} when/value refs {sorted(expression_refs)} "
            "do not equal its selected dependency surface",
        )
    dynamic_dependencies = {
        *(_iter_parameter_and_table_refs(path.get("when"))),
        *(_iter_parameter_and_table_refs(path.get("value"))),
        *(_iter_bound_source_names(path.get("when"))),
        *(_iter_bound_source_names(path.get("value"))),
        *(_iter_collect_source_sets(path.get("when"))),
        *(_iter_collect_source_sets(path.get("value"))),
        *(_iter_require_closed_source_sets(path.get("when"))),
        *(_iter_require_closed_source_sets(path.get("value"))),
        *(
            f"op:{op}"
            for op in _iter_bounded_selection_dynamic_ops(path.get("when"))
        ),
        *(
            f"op:{op}"
            for op in _iter_bounded_selection_dynamic_ops(path.get("value"))
        ),
    }
    if dynamic_dependencies:
        _contract_issue(
            citizen,
            "RULE_SELECTION_DYNAMIC_DEPENDENCY_INVALID",
            f"line-2b {path_id} uses unsupported dynamic dependency "
            f"nodes {sorted(dynamic_dependencies)} in the bounded "
            "path declaration",
        )
    path_pins = path.get("pins")
    pin_ids: list[str] = []
    pins_valid = isinstance(path_pins, list)
    if isinstance(path_pins, list):
        for pin in path_pins:
            if not isinstance(pin, Mapping):
                pins_valid = False
                continue
            pin_id = pin.get("id")
            if (
                pin.get("role") != "input"
                or pin.get("version") != "v1"
                or pin.get("origin") != "assertion"
                or not isinstance(pin_id, str)
            ):
                pins_valid = False
            elif isinstance(pin_id, str):
                pin_ids.append(pin_id)
    if (
        not pins_valid
        or len(pin_ids) != len(set(pin_ids))
        or set(pin_ids) != actual_requires
    ):
        _contract_issue(
            citizen,
            "RULE_SELECTION_PINS_INVALID",
            f"line-2b {path_id} path input pins do not equal its "
            "selected dependency surface with v1 assertion origins",
        )


def _check_selection_default(
    citizen: Mapping[str, Any],
    selection: Mapping[str, Any],
    _contract_issue: _ContractIssue,
) -> None:
    """The line-2b `neither` default: base dependencies, expressions and pins."""
    default = selection.get("default", {})
    default_requires = set(default.get("requires", [])) if isinstance(default, Mapping) else set()
    expected_default = set(_DECLARED_LINE2B_BASE_REQUIRES)
    if default.get("id") != "neither" or default_requires != expected_default:
        _contract_issue(
            citizen,
            "RULE_SELECTION_DEFAULT_INVALID",
            "line-2b neither path must be the ordinary base plus ABP/current "
            "expression with no nominee dependency",
        )
    if isinstance(default, Mapping):
        default_when_refs = set(_iter_ref_names(default.get("when")))
        default_value_refs = set(_iter_ref_names(default.get("value")))
        default_refs = default_when_refs | default_value_refs
        if default_refs != default_requires:
            _contract_issue(
                citizen,
                "RULE_SELECTION_EXPRESSION_INVALID",
                "line-2b neither when/value refs do not equal its "
                "declared dependency surface",
            )
        default_dynamic_dependencies = {
            *(_iter_parameter_and_table_refs(default.get("when"))),
            *(_iter_parameter_and_table_refs(default.get("value"))),
            *(_iter_bound_source_names(default.get("when"))),
            *(_iter_bound_source_names(default.get("value"))),
            *(_iter_collect_source_sets(default.get("when"))),
            *(_iter_collect_source_sets(default.get("value"))),
            *(_iter_require_closed_source_sets(default.get("when"))),
            *(_iter_require_closed_source_sets(default.get("value"))),
            *(
                f"op:{op}"
                for op in _iter_bounded_selection_dynamic_ops(default.get("when"))
            ),
            *(
                f"op:{op}"
                for op in _iter_bounded_selection_dynamic_ops(default.get("value"))
            ),
        }
        if default_dynamic_dependencies:
            _contract_issue(
                citizen,
                "RULE_SELECTION_DYNAMIC_DEPENDENCY_INVALID",
                "line-2b neither uses unsupported dynamic dependency "
                f"nodes {sorted(default_dynamic_dependencies)}",
            )
        default_pins = default.get("pins")
        default_pin_ids: list[str] = []
        default_pins_valid = isinstance(default_pins, list)
        if isinstance(default_pins, list):
            for pin in default_pins:
                if not isinstance(pin, Mapping):
                    default_pins_valid = False
                    continue
                pin_id = pin.get("id")
                if (
                    pin.get("role") != "input"
                    or pin.get("version") != "v1"
                    or pin.get("origin") != "assertion"
                    or not isinstance(pin_id, str)
                ):
                    default_pins_valid = False
                elif isinstance(pin_id, str):
                    default_pin_ids.append(pin_id)
        if (
            not default_pins_valid
            or len(default_pin_ids) != len(set(default_pin_ids))
            or set(default_pin_ids) != default_requires
        ):
            _contract_issue(
                citizen,
                "RULE_SELECTION_DEFAULT_INVALID",
                "line-2b neither pins must match its declared base "
                "dependency surface with v1 assertion origins",
            )


def _check_line2b_selection(
    ctx: ValidationContext,
    citizen: Mapping[str, Any],
    selection: Mapping[str, Any],
    _contract_issue: _ContractIssue,
) -> bool:
    """The line-2b selection contract; False when this member's checks end here."""
    resolved = ctx.resolved
    aggregate_member = ctx.resolved_by_key.get((_NOMINEE_AGGREGATE_ID, _NOMINEE_AGGREGATE_VERSION))

    authorized = (
        citizen.get("id") == _DECLARED_LINE2B_ID
        and citizen.get("version") == _DECLARED_LINE2B_VERSION
    )
    if not authorized:
        _contract_issue(
            citizen,
            "RULE_SELECTION_UNAUTHORIZED",
            "rule-artifact.v9 selection is authorized only for the exact "
            "tax.us.2025.rule.form1040-line2b@v8 successor",
        )
        return False
    if citizen.get("requires") or citizen.get("pins"):
        _contract_issue(
            citizen,
            "RULE_SELECTION_TOP_LEVEL_GATE",
            "the bounded line-2b selection keeps inactive paths out of "
            "top-level eligibility; top-level requires and pins must be empty",
        )
    raw_paths = selection.get("paths", [])
    raw_path_ids = [
        path.get("id") for path in raw_paths if isinstance(path, Mapping)
    ]
    if len(raw_path_ids) != len(set(raw_path_ids)):
        _contract_issue(
            citizen,
            "RULE_SELECTION_PATH_IDS_NOT_UNIQUE",
            "line-2b selection paths must have unique ids; duplicate "
            "objects may not be collapsed into one executable path",
        )
        return False
    paths = {
        str(path.get("id")): path
        for path in raw_paths
        if isinstance(path, Mapping)
    }
    expected_paths = {"legacy", "new"}
    if set(paths) != expected_paths:
        _contract_issue(
            citizen,
            "RULE_SELECTION_SHAPE_INVALID",
            f"line-2b selection must declare exactly legacy/new paths, got {sorted(paths)}",
        )
    expected_activity = {
        "legacy": {
            "kind": "source_nonempty",
            "source_family": {
                "id": _DECLARED_LINE2B_LEGACY_FAMILY,
                "version": "v1",
            },
            "member_fact_type": {
                "id": _DECLARED_LINE2B_LEGACY_MEMBER,
                "version": "v1",
            },
        },
        "new": {
            "kind": "derived_activity",
            "fact_type": {
                "id": _NOMINEE_REDUCTION_FACT_TYPE,
                "version": "v1",
            },
        },
    }
    contract_source_families = {
        (pin["id"], pin["version"]): family
        for pin, family in resolved
        if family.get("schema") == "source-family.v1"
    }
    expected_requires = {
        "legacy": _DECLARED_LINE2B_BASE_REQUIRES | {
            _DECLARED_LINE2B_LEGACY_SUBTOTAL,
        },
        "new": _DECLARED_LINE2B_BASE_REQUIRES | {
            _DECLARED_LINE2B_DERIVED_SUBTOTAL,
        },
    }
    for path_id, expected in expected_activity.items():
        path = paths.get(path_id)
        if path is None:
            continue
        _check_selection_path(
            ctx, citizen, path_id, expected, path,
            expected_requires, contract_source_families, _contract_issue,
        )
    _check_selection_default(citizen, selection, _contract_issue)
    refusal = selection.get("refusal", {})
    if (
        refusal.get("code") != "DEPENDENCY_INVALID"
        or refusal.get("missing") != ["legacy-and-derived-nominee-both-present"]
        or refusal.get("pins") != []
    ):
        _contract_issue(
            citizen,
            "RULE_SELECTION_REFUSAL_INVALID",
            "line-2b both-active refusal must preserve the named "
            "legacy-and-derived-nominee-both-present policy",
        )
    if aggregate_member is None:
        _contract_issue(
            citizen,
            "NOMINEE_AGGREGATE_PRODUCER_MISSING",
            "the declared line-2b successor requires the distinct nominee "
            "aggregate producer member",
        )
    return True


def _check_nominee_aggregation(
    ctx: ValidationContext,
    citizen: Mapping[str, Any],
    aggregation: Mapping[str, Any],
    _contract_issue: _ContractIssue,
) -> None:
    """The nominee aggregate producer's source rule, fact type and symbol prefix."""
    fact_surface = ctx.fact_surface
    resolved_by_key = ctx.resolved_by_key

    if citizen.get("id") != _NOMINEE_AGGREGATE_ID or citizen.get("version") != _NOMINEE_AGGREGATE_VERSION:
        _contract_issue(
            citizen,
            "NOMINEE_AGGREGATE_ID_INVALID",
            "the nominee aggregation shape is authorized only on the "
            "distinct derived-nominee-subtotal producer",
        )
        return
    expected_source_rule = {
        "id": _NOMINEE_REDUCTION_ID,
        "version": _NOMINEE_REDUCTION_VERSION,
    }
    expected_source_fact = {
        "id": _NOMINEE_REDUCTION_FACT_TYPE,
        "version": "v1",
    }
    if citizen.get("publishes") != _DECLARED_LINE2B_DERIVED_SUBTOTAL:
        _contract_issue(citizen, "NOMINEE_AGGREGATE_OUTPUT_INVALID", "nominee aggregate must publish the derived nominee subtotal")
    if aggregation.get("source_rule") != expected_source_rule or aggregation.get("source_fact_type") != expected_source_fact:
        _contract_issue(citizen, "NOMINEE_AGGREGATION_SOURCE_INVALID", "nominee aggregate must enumerate the nominee-reduction fact type from its exact report rule")
    if aggregation.get("source_symbol_prefix") != _NOMINEE_REDUCTION_SYMBOL_PREFIX:
        _contract_issue(citizen, "NOMINEE_AGGREGATION_PREFIX_INVALID", "nominee aggregate must enumerate the suffixed nominee-reduction symbol prefix")
    declared_source = aggregation.get("source_fact_type")
    source_key = (
        (declared_source.get("id"), declared_source.get("version"))
        if isinstance(declared_source, Mapping)
        else (None, None)
    )
    if source_key not in fact_surface:
        _contract_issue(citizen, "NOMINEE_AGGREGATION_FACT_TYPE_ABSENT", "nominee aggregate source fact type is not in the package fact surface")
    if (_NOMINEE_REDUCTION_ID, _NOMINEE_REDUCTION_VERSION) not in resolved_by_key:
        _contract_issue(citizen, "NOMINEE_AGGREGATION_RULE_ABSENT", "nominee aggregate source rule is not an exact package member")


def check_declared_nominee_contract(ctx: ValidationContext) -> None:
    """Pass 2b, second half: declared selection and aggregation shapes."""
    _contract_issue = partial(_report_contract_issue, ctx)

    for _pin, citizen in ctx.resolved:
        if not has_declared_shape(citizen):
            continue
        selection = citizen.get("selection")
        aggregation = citizen.get("aggregation")
        if selection is not None or aggregation is not None:
            if (
                citizen.get("when") is not True
                or citizen.get("requires") != []
                or citizen.get("pins") != []
            ):
                _contract_issue(
                    citizen,
                    "RULE_DECLARATIVE_TOP_LEVEL_INVALID",
                    "v9 selection and aggregation variants must keep top-level "
                    "when=true, requires=[], and pins=[]; execution uses their "
                    "declared sub-shape instead",
                )
        if selection is not None:
            if not _check_line2b_selection(ctx, citizen, selection, _contract_issue):
                continue
        if aggregation is not None:
            _check_nominee_aggregation(ctx, citizen, aggregation, _contract_issue)
