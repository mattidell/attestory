"""Derivation currency: displacement folded over derived findings.

ADR-0010 decision 3 (compose-over): the kernel `currency.py` keeps folding
kernel findings and stays unaware of the derivation family. This layer reads
derived findings from the act log, turns their `input`/`choice` pins into
derivation edges, and runs the kernel's own `displacement_closure` from the
kernel's displaced set. So superseding an input finding displaces every derived
finding that stood on it — the correction cascade, as a consequence of the
record (Article 7), chaining through derived-on-derived.

Derived findings are displacement *targets, never roots* (decision 5): they
carry a `symbol`, not a `fact_id`, and never enter the kernel's correction-root
detection. A stale derived value leaves current state by displacement along the
edge, not by same-fact correction; producing its replacement is re-derivation,
which is out of scope (decision 6).

One root is derived from the record instead of an edge. A result that rests on
the source-completeness posture cannot pin the member or closure answer that
did not yet exist, so its recorded ``resolution.closure_basis`` is compared
with the current horizon and current answers. A declared default about the return
or one person, postures included, is displaced the same way once the person
answers that fact.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from packages.kernel.currency import (
    CurrencyView,
    DisplacementReason,
    compute_currency,
    displacement_closure,
)
from packages.kernel.findings import FindingState, project
from packages.kernel.schema_registry import SchemaRegistry

POSTURES = frozenset({
    "tax.us.2025.posture.ordinary-defaults", "tax.us.2025.posture.source-completeness",
})
_DEPENDENCY_ROLES = frozenset({"input", "choice"})


def derived_findings_from_acts(acts: tuple[dict[str, Any], ...]) -> dict[str, dict[str, Any]]:
    """Index the derived findings carried by derived-publication acts."""
    return {
        act["payload"]["finding"]["id"]: act["payload"]["finding"]
        for act in acts
        if act["kind"] == "derived-publication"
    }


def derivation_edges(derived: dict[str, dict[str, Any]]) -> dict[str, set[str]]:
    """Edges pinned_finding -> derived_finding, from dependency pins only.

    Parameter / operation-semantics / adoption / governance pins are provenance,
    never displacement edges: changing a parameter version is a re-adoption, not
    a correction of a finding this derived value stood on.
    """
    edges: dict[str, set[str]] = {}
    for finding_id, finding in derived.items():
        for pin in finding["pins"]:
            if pin["role"] in _DEPENDENCY_ROLES:
                edges.setdefault(pin["id"], set()).add(finding_id)
    return edges


@dataclass(frozen=True)
class DerivationCurrencyView:
    current_derived_ids: frozenset[str]
    displaced_derived_ids: frozenset[str]
    reasons: dict[str, tuple[DisplacementReason, ...]]


def _outdated_closures(
    kernel_currency: CurrencyView,
    derived: dict[str, dict[str, Any]],
    state: FindingState | None,
) -> dict[str, DisplacementReason]:
    """Derived findings whose posture-closed basis the record has moved past."""
    bases = {
        finding_id: rows
        for finding_id, finding in derived.items()
        if (rows := finding.get("resolution", {}).get("closure_basis"))
    }
    if not bases:
        return {}
    if state is None:
        raise ValueError("a recorded closure basis needs the projected state to judge it")

    horizons: dict[tuple[str, str], set[str]] = {}
    for (family_id, version, _scope), horizon_id in state.horizon_state.current_by_chain.items():
        horizons.setdefault((family_id, version), set()).add(horizon_id)
    answers: dict[str, list[tuple[str, set[str]]]] = {}
    for finding_id in sorted(kernel_currency.current_finding_ids):
        if (answer := state.findings.get(finding_id)) is None:
            continue
        fact_type, _, bound = answer["fact_id"].partition("|")
        answers.setdefault(fact_type, []).append((finding_id, set(bound.split(","))))

    outdated: dict[str, DisplacementReason] = {}
    for finding_id, rows in bases.items():
        for row in rows:
            current = horizons.get((row["family"], row["family_version"]), set())
            seen = row.get("horizon_id")
            if current != ({seen} if seen is not None else set()):
                by = min(current) if current else str(seen)
                outdated[finding_id] = DisplacementReason(kind="closure-horizon", by=by)
                break
            key = row.get("closure_horizon_key")
            # A grouped mapping's answer is not keyed on a horizon.
            explicit = next((
                answer_id for answer_id, bindings in answers.get(row["closure_fact_type"], ())
                if key is None or any(f"{key}={horizon_id}" in bindings for horizon_id in current)
            ), None)
            if explicit is not None:
                outdated[finding_id] = DisplacementReason(kind="closure-answer", by=explicit)
                break
    return outdated


def _replaced_defaults(
    kernel_currency: CurrencyView,
    derived: dict[str, dict[str, Any]],
    state: FindingState | None,
) -> dict[str, DisplacementReason]:
    """Declared defaults, postures included, for a fact the person has since answered.

    A default about one person names that person's fact, so only that answer
    replaces it. A default named by its fact type alone is replaced by an answer
    only when the fact has no entity key, so there is one answer it can mean.
    """
    defaults = {
        finding_id: str(finding["resolved_input"]["fact_id"])
        for finding_id, finding in derived.items() if "resolved_input" in finding
    }
    if not defaults or state is None:
        return {}
    answered: dict[str, str] = {}
    for finding_id in sorted(kernel_currency.current_finding_ids):
        if (finding := state.findings.get(finding_id)) is None:
            continue
        fact_id = str(finding["fact_id"])
        fact_type = fact_id.partition("|")[0]
        answered[fact_id] = finding_id
        declared = state.fact_state.fact_types.get(fact_type)
        if declared is not None and not any(key["kind"] == "entity" for key in declared["identity_keys"]):
            answered[fact_type] = finding_id
    return {
        finding_id: DisplacementReason(kind="answer", by=answered[fact_id])
        for finding_id, fact_id in defaults.items() if fact_id in answered
    }


def compute_derivation_currency(
    kernel_currency: CurrencyView,
    derived: dict[str, dict[str, Any]],
    state: FindingState | None = None,
) -> DerivationCurrencyView:
    """Propagate the kernel's displacement into derived findings."""
    edges = derivation_edges(derived)
    outdated = {
        **_outdated_closures(kernel_currency, derived, state),
        **_replaced_defaults(kernel_currency, derived, state),
    }
    roots = set(kernel_currency.displaced_finding_ids) | set(outdated)
    closure, reasons = displacement_closure(roots, {"derivation": edges})
    for finding_id, reason in outdated.items():
        reasons[finding_id] = (reason, *reasons.get(finding_id, ()))
    derived_ids = set(derived)
    displaced = derived_ids & closure
    return DerivationCurrencyView(
        current_derived_ids=frozenset(derived_ids - displaced),
        displaced_derived_ids=frozenset(displaced),
        reasons={finding_id: reasons.get(finding_id, ()) for finding_id in sorted(displaced)},
    )


def workspace_currency(
    acts: tuple[dict[str, Any], ...],
    registry: SchemaRegistry,
) -> tuple[CurrencyView, DerivationCurrencyView]:
    """Both currency views over one act log: kernel findings and derived findings."""
    state = project(acts, registry)
    kernel_currency = compute_currency(state)
    derived = derived_findings_from_acts(acts)
    return kernel_currency, compute_derivation_currency(kernel_currency, derived, state)
