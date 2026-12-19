"""The ordered passes of `validate_package`."""

from __future__ import annotations

from typing import Callable

from packages.derivation.validation.context import ValidationContext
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
from packages.derivation.validation.passes_members import check_explanation_members, check_members
from packages.derivation.validation.passes_nominee import check_declared_nominee_contract
from packages.derivation.validation.passes_surface import (
    apply_migrations,
    compile_fact_surface,
    resolve_members,
)

ValidationPass = Callable[[ValidationContext], None]

# Issues come out in this order: each pass appends as it runs.
PASSES_1_TO_7: tuple[ValidationPass, ...] = (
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
)
