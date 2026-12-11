"""Full-package runner parity for the experimental coordinator witnesses.

``tests/helpers/sli_experimental_live.py`` runs the coordinator and checks
that its publications and dispositions equal this forward-runner snapshot on
the same reopened acts. The slice grids do not call it.
"""

from __future__ import annotations

from typing import Any

from packages.derivation.live import _resolve_run_authorization, _resolved_run_material
from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.marshal import marshal_live_run_context
from packages.derivation.production_resolver import Refusal, resolve_production_package
from packages.derivation.reference_runner import run_reference
from packages.derivation.runner import run
from packages.kernel.currency import compute_currency
from packages.kernel.findings import project
from packages.tax.loader import (
    domain_companion_presence_pairs,
    install_domain_companion_equalities,
    install_domain_companion_presence,
    install_domain_declaration_signal_contradictions,
)
from tests.helpers.sli_reader_surface import generator_surface, snapshot, track6b_generator


def runner_parity(acts: list[dict[str, Any]], surface: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve, admit, marshal and compare both runners on the same acts."""
    generator = track6b_generator()
    schemas = DerivationSchemas()
    install_domain_companion_presence(schemas.registry)
    install_domain_companion_equalities(schemas.registry)
    install_domain_declaration_signal_contradictions(schemas.registry)
    resolved = resolve_production_package(
        acts, run_scope={"jurisdiction": "us", "year": "2025"},
        scope_user=generator.USER, workspace_revision=len(acts),
        surface=generator_surface(surface), schemas=schemas,
    )
    if isinstance(resolved, Refusal):
        raise AssertionError(f"prototype package was not admitted: {resolved!r}")
    state = project(tuple(dict(act) for act in acts), schemas.registry)
    currency = compute_currency(state)
    material = _resolved_run_material(resolved)
    rules, parameters, families, mappings, fact_types, bindings, collect_names = material
    authorization = _resolve_run_authorization(
        acts, run_scope={"jurisdiction": "us", "year": "2025"},
        scope_user=generator.USER, rules=rules,
        corpus={member["id"]: member for member in resolved.resolved_members},
        package=resolved.package,
    )
    context = marshal_live_run_context(
        run_id="demo.track8.relationship.parity", state=state, currency=currency,
        rules=rules, parameters=parameters, canon=load_canon(schemas),
        adoption_pin={"role": "adoption", "id": resolved.package["id"], "version": resolved.package["version"]},
        governance_pins=[], family_declarations=families, closure_mappings=mappings,
        fact_types=fact_types, input_bindings=bindings, collect_source_names=collect_names,
        emission_only_source_names=list(material.emission_only_names),
        companion_presence_pairs=domain_companion_presence_pairs(), authorization=authorization,
        reporting_year=2025, parameter_index=material.parameter_index,
    )
    forward, reference = run(context._context, schemas), run_reference(context._context, schemas)

    return snapshot(forward), snapshot(reference)
