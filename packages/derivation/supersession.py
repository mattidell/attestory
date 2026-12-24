"""Preview what a staged submission would supersede, by running the record twice.

The forward runner decides what conflicts. This module only compares its
dispositions with and without the submission and follows their pins. Nothing
here is published or held in the workspace.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from packages.derivation.answer_trace import Trace, member_fact_types, trace
from packages.derivation.live import (
    _mortgage_payment_comparison_applicability,
    _statement_inclusion_applicability,
    compile_run_material,
)
from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.marshal import marshal_run_context
from packages.derivation.presentation.questions.closure import _declared_questions
from packages.derivation.runner import RunResult, run
from packages.kernel.currency import compute_currency
from packages.kernel.facts import facts_of
from packages.kernel.findings import (
    FindingModelError,
    FindingState,
    apply_act,
    companion_registry_for_package,
    project,
)
from packages.tax.loader import (
    install_domain_companion_equalities,
    install_domain_companion_presence,
    install_domain_declaration_signal_contradictions,
)

PREVIEW_SCHEMA = "supersession-preview.v1"
_ConflictKey = tuple[str, str]


@dataclass(frozen=True)
class AdoptedPackage:
    """The adopted package, its resolved members and the schemas they load under."""

    package: Mapping[str, Any]
    members: Sequence[dict[str, Any]]
    schemas: DerivationSchemas


@dataclass(frozen=True)
class _Hypothetical:
    state: FindingState
    result: RunResult
    publications: dict[str, Mapping[str, Any]]
    conflicts: dict[_ConflictKey, Mapping[str, Any]]


class _Runs:
    def __init__(self, adopted: AdoptedPackage) -> None:
        self.adopted = adopted
        schemas = adopted.schemas
        # A preview is a question, so the caller's registry keeps its own rules.
        registry = copy.copy(schemas.registry)
        for name, rules in vars(registry).items():
            if not name.startswith("_") and isinstance(rules, (dict, list, set)):
                setattr(registry, name, copy.copy(rules))
        install_domain_companion_presence(registry)
        install_domain_companion_equalities(registry)
        install_domain_declaration_signal_contradictions(registry)
        self.registry = companion_registry_for_package(
            registry, (str(adopted.package["id"]), str(adopted.package["version"])),
        )
        self.material = compile_run_material(
            adopted.members, adopted.package.get("input_bindings") or [],
            dict(self.registry.companion_presence_pairs),
        )
        self.member_types = member_fact_types(adopted.members) | frozenset(
            getattr(self.registry, "family_member_predicates", ())
        )
        self.canon = load_canon(schemas)
        self.rules = {str(m["id"]): m for m in adopted.members if "layered" in m}

    def run(self, acts: tuple[dict[str, Any], ...]) -> _Hypothetical:
        state = project(acts, self.registry)
        currency = compute_currency(state)
        material = self.material
        package = self.adopted.package
        tax_year = package["scope"].get("tax_year")
        retired = state.fact_state.retired_fact_type_ids
        context = marshal_run_context(
            run_id="supersession.preview", state=state, currency=currency, rules=material.rules,
            parameters=material.parameters, parameter_index=material.parameter_index, canon=self.canon,
            adoption_pin={"role": "adoption", "id": package["id"], "version": package["version"]},
            governance_pins=[], family_declarations=material.families, closure_mappings=material.mappings,
            fact_types=[fact for fact in material.fact_types if fact.get("id") not in retired],
            input_bindings=material.bindings, collect_source_names=material.collect_names,
            emission_only_source_names=list(material.emission_only_names),
            companion_presence_pairs=dict(self.registry.companion_presence_pairs),
            reporting_year=int(tax_year) if tax_year else None, authoritative_acts=acts,
            claim_applicability=_statement_inclusion_applicability(acts, self.registry, state, currency),
            mortgage_payment_applicability=_mortgage_payment_comparison_applicability(
                acts, self.registry, state, currency),
        )
        result = run(context, self.adopted.schemas)
        conflicts = {
            (row["artifact_id"], str(row.get("symbol", ""))): row["resolution"]
            for row in result.dispositions if row.get("code") == "LAYER_CONFLICT"
        }
        publications: dict[str, Mapping[str, Any]] = {p.finding["id"]: p.finding for p in result.publications}
        return _Hypothetical(state, result, publications, conflicts)


def retraction_act(index: int, finding_id: str, *, act_id: str, actor: str, at: str) -> dict[str, Any]:
    return {
        "schema": "act.v1", "act_id": act_id, "kind": "finding-retracted", "actor": actor, "at": at,
        "committed_against": index, "payload": {"finding_id": finding_id},
    }


class _Selection:
    """What the conflicts seen so far would supersede, and what cannot be."""

    def __init__(self) -> None:
        self.supersede: dict[str, set[tuple[str, str, str, str]]] = {}
        self.blocked: dict[tuple[str, str, str], set[tuple[str, str, str]]] = {}

    def refuse(self, rule: tuple[str, str], node: str, evidence: Sequence[tuple[str, str, str]]) -> None:
        self.blocked.setdefault((rule[0], rule[1], node), set()).update(evidence)

    def add(self, finding_id: str, rule: tuple[str, str], node: str, level: str) -> None:
        self.supersede.setdefault(finding_id, set()).add((rule[0], rule[1], node, level))


def _select(
    runs: _Runs, after: _Hypothetical, before: _Hypothetical, proposed: frozenset[str],
    versions: Mapping[str, str], selection: _Selection,
) -> None:
    for key, resolution in sorted(after.conflicts.items()):
        prior = before.conflicts.get(key)
        if prior is not None and prior.get("conflict") == resolution["conflict"]:
            continue

        def follow(side: Sequence[Mapping[str, Any]]) -> Trace:
            return trace(
                [str(item["finding_id"]) for item in side], publications=after.publications,
                state=after.state, member_types=runs.member_types, rules=runs.rules,
            )

        conflict = resolution["conflict"]
        shortcut = follow([conflict["shortcut"]])
        children = follow(conflict["children"])
        from_shortcut = bool(shortcut.reached & proposed)
        from_children = bool(children.reached & proposed)
        if not (from_shortcut or from_children):
            continue
        rule = (key[0], versions[key[0]])
        node = str(resolution["node"])
        if from_shortcut and from_children:
            selection.refuse(rule, node, [
                ("submitted_answer", str(after.state.findings[fid]["fact_id"]).partition("|")[0], fid)
                for fid in sorted((shortcut.reached | children.reached) & proposed)
            ])
            continue
        opposite, level = (children, "granular") if from_shortcut else (shortcut, "shortcut")
        if opposite.evidence:
            selection.refuse(rule, node, opposite.evidence)
            continue
        for finding_id in opposite.answers:
            selection.add(finding_id, rule, node, level)


def _refused_retractions(
    runs: _Runs, after: _Hypothetical, finding_ids: Sequence[str],
) -> list[str]:
    """Findings the kernel would refuse to retract on the submitted record."""
    state = after.state
    refused: list[str] = []
    for finding_id in finding_ids:
        act = retraction_act(0, finding_id, act_id=f"supersession.preview.{finding_id}",
                             actor="supersession.preview", at="2000-01-01T00:00:00Z")
        try:
            state = apply_act(state, act, runs.registry)
        except FindingModelError:
            refused.append(finding_id)
    return refused


def preview_supersession(
    record: Sequence[dict[str, Any]], adopted: AdoptedPackage, submission: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Return ``supersession-preview.v1`` for ``submission`` staged on ``record``.

    ``submission`` is the acts a recorder staged but has not committed. A
    standing default is never listed, and postures are never superseded.
    """
    runs = _Runs(adopted)
    recorded = tuple(record)
    staged = tuple(submission)
    before = runs.run(recorded)
    after = runs.run(recorded + staged)
    proposed = frozenset(after.state.findings) - frozenset(before.state.findings)
    if not proposed:
        raise ValueError("the submission asserts no answer")
    versions = {
        str(m["id"]): str(m["version"]) for m in adopted.members if "publishes" in m
    }

    selection = _Selection()
    _select(runs, after, before, proposed, versions, selection)
    # Superseding one conflict can unblock a helper and expose a conflict above it.
    applied: set[str] = set()
    retractions: list[dict[str, Any]] = []
    while True:
        pending = sorted(set(selection.supersede) - applied)
        if not pending or _refused_retractions(runs, after, sorted(selection.supersede)):
            break
        for finding_id in pending:
            index = len(recorded) + len(staged) + len(retractions)
            retractions.append(retraction_act(
                index, finding_id, act_id=f"supersession.preview.{index}",
                actor="supersession.preview", at="2000-01-01T00:00:00Z",
            ))
        applied.update(pending)
        _select(runs, runs.run(recorded + staged + tuple(retractions)), before, proposed, versions, selection)

    lattice = facts_of(after.state.fact_state, include_displaced=True)
    for finding_id in _refused_retractions(runs, after, sorted(selection.supersede)):
        fact_type = str(after.state.findings[finding_id]["fact_id"]).partition("|")[0]
        for rule_id, version, node, _level in sorted(selection.supersede.pop(finding_id)):
            selection.refuse((rule_id, version), node, [("retraction_refused", fact_type, finding_id)])

    def fact_pin(fact_type: str) -> dict[str, str]:
        return {"id": fact_type, "version": str(after.state.fact_state.fact_types[fact_type]["version"])}

    questions = _declared_questions(adopted.members)[1]
    rows = []
    for finding_id, involved in sorted(selection.supersede.items()):
        finding = after.state.findings[finding_id]
        fact = lattice[finding["fact_id"]]
        rows.append({
            "finding_id": finding_id,
            "fact_type": fact_pin(fact.fact_type_id),
            "subject_keys": [{"name": name, "value": value} for name, value in fact.keys],
            "value": finding["value"],
            "involved": [
                {"rule": {"id": rule_id, "version": version}, "level": level}
                for rule_id, version, level in sorted({(r, v, lv) for r, v, _node, lv in involved})
            ],
            "question": questions.get(fact.fact_type_id),
        })
    preview: dict[str, Any] = {
        "schema": PREVIEW_SCHEMA,
        "workspace_revision": len(recorded),
        "proposed": sorted(
            (
                {
                    "fact_id": str(after.state.findings[fid]["fact_id"]),
                    "fact_type": fact_pin(str(after.state.findings[fid]["fact_id"]).partition("|")[0]),
                    "value": after.state.findings[fid]["value"],
                }
                for fid in proposed
            ),
            key=lambda row: str(row["fact_id"]),
        ),
        "supersede": rows,
        "not_retractable": [
            {
                "rule": {"id": rule_id, "version": version}, "node": node,
                "evidence": [
                    {"kind": kind, "source": source, "finding_id": fid}
                    for kind, source, fid in sorted(evidence)
                ],
            }
            for (rule_id, version, node), evidence in sorted(selection.blocked.items())
        ],
    }
    adopted.schemas.registry.validate(PREVIEW_SCHEMA, preview)
    return preview
