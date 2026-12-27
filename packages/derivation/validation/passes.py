"""The ordered passes of `validate_package`."""

from __future__ import annotations

from typing import Callable

from packages.derivation.validation.context import ValidationContext
from packages.derivation.validation.passes_attachment_rows import check_adjustment_rows, check_attachment_row_sets
from packages.derivation.validation.passes_bindings import (
    check_form_field_closure,
    check_input_bindings,
    check_quantities,
    check_same_quantity_aggregation,
)
from packages.derivation.validation.passes_composition import (
    check_composition_obligations,
    check_core_calculations,
)
from packages.derivation.validation.passes_constraints import check_declarative_constraints, check_output_ownership
from packages.derivation.validation.passes_guards import check_attachment_answer_encoding, check_universe_guard
from packages.derivation.validation.passes_layered import check_layered_rules
from packages.derivation.validation.passes_members import check_explanation_members, check_members
from packages.derivation.validation.passes_nominee import check_declared_nominee_contract
from packages.derivation.validation.passes_reachability import check_inbound_reachability
from packages.derivation.validation.passes_references import (
    check_category_literal_pins,
    check_conditional_dependency_domains,
    check_entry_facts,
    check_field_refs,
)
from packages.derivation.validation.passes_surface import (
    apply_migrations,
    compile_fact_surface,
    resolve_members,
)

ValidationPass = Callable[[ValidationContext], None]

# Issues come out in this order: each pass appends as it runs.
PASSES: tuple[ValidationPass, ...] = (
    resolve_members,
    compile_fact_surface,
    apply_migrations,
    check_members,
    check_explanation_members,
    check_declared_nominee_contract,
    check_input_bindings,
    check_form_field_closure,
    check_quantities,
    check_same_quantity_aggregation,
    check_composition_obligations,
    check_core_calculations,
    check_inbound_reachability,
    check_universe_guard,
    check_attachment_answer_encoding,
    check_attachment_row_sets,
    check_adjustment_rows,
    check_conditional_dependency_domains,
    check_category_literal_pins,
    check_field_refs,
    check_entry_facts,
    check_layered_rules,
    check_output_ownership,
    check_declarative_constraints,
)
