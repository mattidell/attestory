"""Validate and run a declared package of production rules over synthetic acts."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from packages.derivation.authorization import AuthorizationResolution, resolve_for_composition
from packages.derivation.live import RunMaterial, compile_run_material
from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.marshal import marshal_run_context
from packages.derivation.package_validation import (
    PackageValidation,
    package_instance_checksum,
    validate_package,
)
from packages.derivation.reference_runner import run_reference
from packages.derivation.runner import RunResult, run
from packages.kernel.currency import CurrencyView, compute_currency
from packages.kernel.findings import FindingState, companion_registry_for_package, project
from packages.kernel.schema_registry import SchemaRegistry
from packages.tax.loader import (
    install_domain_companion_equalities,
    install_domain_companion_presence,
    install_domain_declaration_signal_contradictions,
)
from packages.tax.mortgage_borrowing_recording import (
    current_mortgage_payment_comparison_applicability,
)
from packages.tax.sli_relationship_recording import current_claim_applicability

Pin = tuple[str, str]
Corpus = dict[Pin, dict[str, Any]]


@dataclass(frozen=True)
class SliceSpec:
    package_id: str
    scope: dict[str, Any]
    members: tuple[tuple[str, str, str], ...]
    roots: tuple[Pin, ...]
    input_bindings: tuple[dict[str, Any], ...] = ()
    composition_obligations: tuple[str, ...] = ()


@dataclass(frozen=True)
class RuleSlice:
    package: dict[str, Any]
    members: tuple[dict[str, Any], ...]
    material: RunMaterial
    schemas: DerivationSchemas
    canon: dict[str, dict[str, Any]]
    registry: SchemaRegistry


@dataclass(frozen=True)
class SliceRun:
    slice: RuleSlice
    acts: tuple[dict[str, Any], ...]
    revision: int
    state: FindingState
    currency: CurrencyView
    authorization: AuthorizationResolution | None
    forward: RunResult
    reference: RunResult


def _required_symbols(member: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for key in ("requires", "validation_requires"):
        for name in member.get(key) or []:
            if isinstance(name, str):
                names.append(name)
    return names


def slice_from_validation(
    package: dict[str, Any], validation: PackageValidation, *,
    keep: Callable[[dict[str, Any]], bool] | None = None,
    registry_package: Pin | None = None,
) -> RuleSlice:
    """Cut a slice from a package validation, never from raw documents.

    The members are ``validation.resolved_members``: the compiled graph, with
    any injected ``<family>.member-validation`` requirement and its synthesized
    producer. ``keep`` chooses the members a test reads. The cut then adds every
    compiled member that publishes a symbol a kept member requires, and the
    family declaration of any synthesized validation producer, until nothing
    new is required. So the kept rules run exactly as the validated package
    compiled them. ``package`` stays the adoption pin: it is the package that
    was validated.
    """
    if not validation.ok:
        raise AssertionError("\n".join(
            f"{issue.member_id}@{issue.version} {issue.code}: {issue.detail}"
            for issue in validation.issues
        ))
    if validation.package_id != str(package.get("id")):
        raise AssertionError(f"validation is for {validation.package_id!r}, not {package.get('id')!r}")
    resolved = tuple(validation.resolved_members)
    if keep is None:
        members = resolved
    else:
        producers: dict[str, list[int]] = {}
        by_id: dict[str, list[int]] = {}
        for index, member in enumerate(resolved):
            symbol = member.get("publishes")
            if isinstance(symbol, str):
                producers.setdefault(symbol, []).append(index)
            by_id.setdefault(str(member.get("id")), []).append(index)
        chosen = {index for index, member in enumerate(resolved) if keep(member)}
        pending = list(chosen)
        while pending:
            member = resolved[pending.pop()]
            wanted = [index for name in _required_symbols(member) for index in producers.get(name, [])]
            member_id = str(member.get("id"))
            if member_id.endswith(".member-validation.synthesized"):
                wanted.extend(by_id.get(member_id[:-len(".member-validation.synthesized")], []))
            for index in wanted:
                if index not in chosen:
                    chosen.add(index)
                    pending.append(index)
        members = tuple(member for index, member in enumerate(resolved) if index in chosen)
    schemas = DerivationSchemas()
    install_domain_companion_presence(schemas.registry)
    install_domain_companion_equalities(schemas.registry)
    install_domain_declaration_signal_contradictions(schemas.registry)
    registry = companion_registry_for_package(
        schemas.registry, registry_package or (str(package["id"]), str(package["version"])),
    )
    material = compile_run_material(
        members, package.get("input_bindings") or [], dict(registry.companion_presence_pairs),
    )
    return RuleSlice(package, members, material, schemas, load_canon(schemas), registry)


def prepare_slice(
    spec: SliceSpec, corpus: Corpus, *, registry_package: Pin | None = None,
) -> RuleSlice:
    """Resolve the exact pins once for cases sharing an immutable declaration.

    A slice cut from an installed package can inherit that package's companion
    policy while keeping its own validated members and authorization boundary.
    """
    members = [
        {"id": citizen_id, "version": version, "role": role,
         "schema": corpus.get((citizen_id, version), {}).get("schema", "rule-artifact.v1")}
        for citizen_id, version, role in spec.members
    ]
    package: dict[str, Any] = {
        "schema": "artifact-package.v1", "id": spec.package_id, "version": "v1",
        "scope": spec.scope, "members": members,
        "admitted_schemas": sorted({member["schema"] for member in members}),
        "entrypoints": [{"id": citizen_id, "version": version} for citizen_id, version in spec.roots],
        "input_bindings": list(spec.input_bindings),
        "composition_obligations": list(spec.composition_obligations),
    }
    package["package_checksum"] = package_instance_checksum(package)
    schemas = DerivationSchemas()
    validation = validate_package(package, corpus, schemas)
    if not validation.ok:
        raise AssertionError("\n".join(
            f"{issue.member_id}@{issue.version} {issue.code}: {issue.detail}"
            for issue in validation.issues
        ))
    install_domain_companion_presence(schemas.registry)
    install_domain_companion_equalities(schemas.registry)
    install_domain_declaration_signal_contradictions(schemas.registry)
    registry = companion_registry_for_package(schemas.registry, registry_package)
    material = compile_run_material(validation.resolved_members, package["input_bindings"],
                                    registry.companion_presence_pairs)
    return RuleSlice(package, validation.resolved_members, material, schemas, load_canon(schemas), registry)


def canonical_rows(rows: Any) -> list[str]:
    """Ignore row order while retaining every row, including duplicates."""
    return sorted(json.dumps(row, sort_keys=True) for row in rows)


def assert_run_parity(forward: RunResult, reference: RunResult) -> None:
    for name, first, second in (
        ("publications", (p.finding for p in forward.publications), (p.finding for p in reference.publications)),
        ("blocked", forward.blocked, reference.blocked),
        ("dispositions", forward.dispositions, reference.dispositions),
    ):
        actual, expected = canonical_rows(first), canonical_rows(second)
        if actual != expected:
            raise AssertionError(f"{name} differ between runners\nforward: {actual}\nreference: {expected}")
    assert (forward.stop_reason, forward.current, forward.authorization_status) == (
        reference.stop_reason, reference.current, reference.authorization_status,
    )


def run_slice(
    slice_: RuleSlice, acts: tuple[dict[str, Any], ...], run_id: str, *,
    subject_id: str | None = None, statement_claims: bool = False,
    check_parity: bool = True,
) -> SliceRun:
    package, material = slice_.package, slice_.material
    state = project(acts, slice_.registry)
    currency = compute_currency(state)
    tax_year = package["scope"].get("tax_year")
    authorization = None
    if subject_id is not None:
        roots = {(root["id"], root["version"]) for root in package["entrypoints"]}
        authorization = resolve_for_composition(
            acts, subject_id=subject_id, tax_year=str(tax_year),
            root_rule_ids={rule["id"] for rule in material.rules if (rule["id"], rule["version"]) in roots},
            corpus={(member["id"], member["version"]): member for member in slice_.members},
            package=package,
        )
    retired = state.fact_state.retired_fact_type_ids
    context = marshal_run_context(
        run_id=run_id, state=state, currency=currency, rules=material.rules,
        parameters=material.parameters, parameter_index=material.parameter_index,
        canon=slice_.canon, adoption_pin={"role": "adoption", "id": package["id"], "version": package["version"]},
        governance_pins=[], family_declarations=material.families, closure_mappings=material.mappings,
        fact_types=[fact for fact in material.fact_types if fact.get("id") not in retired],
        input_bindings=material.bindings, collect_source_names=material.collect_names,
        emission_only_source_names=list(material.emission_only_names),
        companion_presence_pairs=dict(slice_.registry.companion_presence_pairs),
        reporting_year=tax_year, authorization=authorization, authoritative_acts=acts,
        claim_applicability=current_claim_applicability(acts, slice_.registry) if statement_claims else None,
        mortgage_payment_applicability=current_mortgage_payment_comparison_applicability(
            acts, slice_.registry, state=state, currency=currency,
        ),
    )
    forward = run(context, slice_.schemas)
    reference = run_reference(context, slice_.schemas)
    if check_parity:
        assert_run_parity(forward, reference)
    return SliceRun(slice_, acts, len(acts), state, currency, authorization, forward, reference)


def surface(result: RunResult) -> str:
    """Values, pins and blocked rows, without publication order."""
    published = sorted(json.dumps(pub.finding, sort_keys=True) for pub in result.publications)
    blocked = sorted(json.dumps(row, sort_keys=True) for row in result.blocked)
    dispositions = sorted(json.dumps(row, sort_keys=True) for row in result.dispositions)
    return json.dumps([published, blocked, dispositions])


def subject_publications(result: RunResult, symbol: str) -> dict[str, dict[str, Any]]:
    """Keyed publications of one per-subject symbol, by subject fact id."""
    rows: dict[str, dict[str, Any]] = {}
    for pub in result.publications:
        name, _, subject = str(pub.finding["symbol"]).partition("|")
        if name == symbol and subject:
            rows[subject] = pub.finding
    return rows


def blocks(result: RunResult, rule_id: str) -> dict[str, tuple[str, list[str]]]:
    return {str(row.get("subject_fact_id")): (row["code"], list(row["missing"]))
            for row in result.blocked if row["artifact_id"] == rule_id}


def pin_ids(finding: dict[str, Any]) -> set[str]:
    return {pin["id"] for pin in finding["pins"]}
