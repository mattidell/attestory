"""Build the public presentation model from the exact inputs of a rule slice."""

from __future__ import annotations

from typing import Any

from packages.derivation.authorization import authorization_provenance
from packages.derivation.presentation_projection import build_presentation_model
from tests.helpers.rule_slice import SliceRun


def build_view_model(result: SliceRun) -> dict[str, Any]:
    package = result.slice.package
    return build_presentation_model(
        run_id=result.forward.run_id,
        resolved_members=result.slice.members,
        state=result.state,
        publications=result.forward.publications,
        dispositions=result.forward.dispositions,
        authorization=authorization_provenance(result.authorization) if result.authorization else None,
        workspace_revision=result.revision,
        symbol_fact_types={binding["symbol"]: binding["fact_type"]["id"]
                           for binding in package["input_bindings"]},
        adopted_package=(package["id"], package["version"]),
        current_finding_ids=result.currency.current_finding_ids,
        authoritative_acts=result.acts,
    )
