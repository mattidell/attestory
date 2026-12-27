"""Presentation-model assembly from coordinator-internal run state."""

from __future__ import annotations

import inspect
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from packages.derivation.explanation_graph import GraphBuilder
from packages.derivation.presentation.assumptions import build_assumption_tree
from packages.derivation.presentation.attachments import _resolve_attachment
from packages.derivation.presentation.calculation_view import _calculation_view, _resolve_field_row
from packages.derivation.presentation.citations import (
    _citation_identity,
    _require_declared_field_citation_chain,
    _section_id,
)
from packages.derivation.presentation.labels import (
    _DTB_CHILD_COUNT_SYMBOL,
    _label_f1099k_box4_trace,
    _tie_breaker_decisions,
)
from packages.derivation.presentation.questions.closure import (
    _assumed_closures,
    _closure_question_reasons,
)
from packages.derivation.presentation.questions.groups import (
    _expand_withholding_reasons,
    _finalize_question_references,
    _question_group_catalog,
)
from packages.derivation.presentation.questions.reasons import (
    _NONCOVERED_LT_FAMILY,
    _answer_explanation_sentences,
    _constraint_meanings,
    _line9_mixed_blocker_explanation,
    _selection_blocked_reasons,
)
from packages.derivation.presentation.questions.roster import _RosterMembers
from packages.derivation.presentation.questions.statement import _StatementQuestions
from packages.derivation.presentation.shared import (
    FIELD_SCHEMAS,
    PRESENTATION_MODEL_VERSION,
    PresentationModelError,
    _CATEGORICAL_DISPOSITIONS,
    _NUMERIC_DISPOSITIONS,
    _dispositions_by_symbol,
    _one_row,
    _reject_unsupported_presentation_schemas,
    _rules_by_id,
)
from packages.derivation.presentation.topics import BLOCK_TOPICS, TopicInputs
from packages.derivation.presentation.topics.f1099b import _F8949_ATTACHMENT_ID
from packages.derivation.presentation.validate import validate_presentation_model
from packages.derivation.presentation.walk import _reasons_beside, _store_pin_label
from packages.derivation.shapes import has_derived_rows, is_attachment, takes_subject_selection
from packages.kernel.findings import FindingState
from packages.tax.coverage import untranslated_source_findings

_FORM_2555_AMOUNT_FACT = "tax.us.2025.ctc.sch8812.no-form-2555-line45-or-line50-amount"
_FORM_2555_REVIEW_PROMPT = "Review your recorded answer about Form 2555 amounts."


def _index_citations(
    resolved_members: Sequence[Mapping[str, Any]],
) -> tuple[dict[tuple[str, str], str], dict[tuple[str, str], Mapping[str, Any]]]:
    citation_names = {
        (member["fact_type"]["id"], member["fact_type"]["version"]): member["name"]
        for member in resolved_members if member.get("schema") == "citation-name.v1"
    }
    citations: dict[tuple[str, str], Mapping[str, Any]] = {}
    for member in resolved_members:
        if member.get("schema") == "citation.v1":
            identity = _citation_identity(member, owner="resolved citation citizen")
            if identity in citations:
                raise PresentationModelError(f"duplicate resolved citation identity {identity!r}")
            citations[identity] = member
    return citation_names, citations


def _index_publications(
    publications: Sequence[Any], *, run_id: str,
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Mapping[str, Any]]]:
    publications_by_id: dict[str, Mapping[str, Any]] = {}
    publication_acts: dict[str, Mapping[str, Any]] = {}
    for publication in publications:
        finding = publication.finding
        finding_id = finding.get("id") if isinstance(finding, Mapping) else None
        if not isinstance(finding_id, str) or not finding_id:
            raise PresentationModelError("publication finding is missing a non-empty id")
        if finding_id in publications_by_id:
            raise PresentationModelError(f"duplicate publication finding id {finding_id!r}")
        publications_by_id[finding_id] = finding
        act = getattr(publication, "act", None)
        if isinstance(act, Mapping) and act.get("run_id") == run_id and isinstance(act.get("finding"), Mapping):
            publication_acts[finding_id] = act
    return publications_by_id, publication_acts


def _collect_member_violation_targets(
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[tuple[str, str], set[str]]:
    member_violation_targets: dict[tuple[str, str], set[str]] = {}
    for pub in publications_by_id.values():
        sym = str(pub.get("symbol") or "")
        marker = ".member-validation.synthesized."
        if marker not in sym:
            continue
        fam_id = sym.split(marker, 1)[0]
        val = pub.get("value")
        if not isinstance(val, Mapping):
            continue
        mfid = val.get("member_fact_id")
        if not isinstance(mfid, str) or not mfid:
            continue
        for viol in val.get("violations") or ():
            if isinstance(viol, Mapping) and isinstance(viol.get("block_code"), str):
                member_violation_targets.setdefault((fam_id, viol["block_code"]), set()).add(mfid)
    return member_violation_targets


def _walk_disposition_predecessors(
    symbol: str,
    *,
    by_symbol: Mapping[str, list[Mapping[str, Any]]],
    producers_by_symbol: Mapping[str, list[Mapping[str, Any]]],
    graph_builder: GraphBuilder,
    disposition_nodes: dict[str, dict[str, Any]],
    disposition_active: set[str],
) -> str:
    if symbol in disposition_active:
        raise PresentationModelError("cyclic disposition explanation")
    if symbol in disposition_nodes:
        return symbol
    disposition_active.add(symbol)
    rows = by_symbol.get(symbol, [])
    published = [r for r in rows if r.get("disposition") == "published"]
    if len(published) > 1:
        raise PresentationModelError("ambiguous published disposition predecessor")
    blocked = [r for r in rows if r.get("disposition") == "blocked"]
    inapplicable = [r for r in rows if r.get("disposition") == "inapplicable"]
    selected = published[:1] or blocked or inapplicable
    node: dict[str, Any] = {"symbol": symbol, "records": [dict(r) for r in selected], "children": []}
    if published:
        try:
            node["findingRoot"] = graph_builder.add_root(str(published[0]["finding_id"]), role="input")
        except (KeyError, TypeError, ValueError) as exc:
            raise PresentationModelError("invalid disposition predecessor") from exc
    elif selected:
        selected_ids = {str(row.get("artifact_id")) for row in selected}
        relevant = [
            rule for rule in producers_by_symbol.get(symbol, [])
            if not blocked or str(rule.get("id")) in selected_ids
        ]
        required = {dep for rule in relevant for dep in rule.get("requires", []) if isinstance(dep, str)}
        for dependency in sorted(required & producers_by_symbol.keys()):
            node["children"].append(
                _walk_disposition_predecessors(
                    dependency,
                    by_symbol=by_symbol,
                    producers_by_symbol=producers_by_symbol,
                    graph_builder=graph_builder,
                    disposition_nodes=disposition_nodes,
                    disposition_active=disposition_active,
                )
            )
    disposition_active.remove(symbol)
    disposition_nodes[symbol] = node
    return symbol


def _store_field_citation_labels(
    sections: Sequence[Mapping[str, Any]], pin_labels: dict[str, str],
) -> None:
    field_citation_labels: dict[str, str | None] = {}
    presented = _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS
    for section in sections:
        if section["resolved"]["disposition"] not in presented:
            continue
        citation = section["field"].get("citation") or {}
        citation_id = citation.get("id")
        field_label = section["field"].get("label")
        if not isinstance(citation_id, str) or not citation_id:
            continue
        if not isinstance(field_label, str) or not field_label:
            continue
        previous = field_citation_labels.get(citation_id, field_label)
        field_citation_labels[citation_id] = field_label if previous == field_label else None
    for citation_id, field_label in field_citation_labels.items():
        _store_pin_label(pin_labels, citation_id, field_label)


def _upstream_guard_inapplicable_reason(
    row: Mapping[str, Any],
    field: Mapping[str, Any],
    producer: Mapping[str, Any] | None,
    by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
) -> str | None:
    """Carry an upstream guard-inapplicable explanation onto a rounding wrapper.

    A pure rounding wrapper (``when: true``, ``value: round(ref(dep))``) has no
    guard of its own, so its field's ``guard_inapplicable`` sentence describes
    the wrapped total's guard (for example Form 1040 line 2b's overage guard).
    Other blocked fields declare ``guard_inapplicable`` for their own guard and
    must never inherit it from an upstream rule.
    """
    if row.get("disposition") != "blocked" or row.get("code") != "DEPENDENCY_ABSENT":
        return None
    if producer is None or producer.get("when") is not True:
        return None
    value = producer.get("value")
    if not isinstance(value, Mapping) or value.get("op") != "round":
        return None
    inner = value.get("value")
    if not isinstance(inner, Mapping) or inner.get("op") != "ref":
        return None
    wrapped = inner.get("name")
    if not isinstance(wrapped, str) or not wrapped or row.get("missing") != [wrapped]:
        return None
    dep_rows = by_symbol.get(wrapped, ())
    if not dep_rows or any(r.get("disposition") in {"published", "blocked"} for r in dep_rows):
        return None
    if not any(r.get("disposition") == "inapplicable" and r.get("guard_result") is False for r in dep_rows):
        return None
    guard_entry = (field.get("dispositions") or {}).get("guard_inapplicable")
    explain = guard_entry.get("explain") if isinstance(guard_entry, Mapping) else None
    return explain if isinstance(explain, str) and explain.strip() else None


def _build_field_sections(
    *,
    fields: Sequence[Mapping[str, Any]],
    resolved_members: Sequence[Mapping[str, Any]],
    rules_by_id: Mapping[str, Mapping[str, Any]],
    citations: Mapping[tuple[str, str], Mapping[str, Any]],
    citation_names: Mapping[tuple[str, str], str],
    by_symbol: Mapping[str, list[Mapping[str, Any]]],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]],
    state: FindingState,
    run_id: str,
    authorization: Mapping[str, Any] | None,
    adopted_package: tuple[str, str] | None,
    symbol_fact_types: Mapping[str, str] | None,
    names_closure_question: bool,
    names_later_refs: bool,
    refusal_sentence: str | None,
    refusal_token: str | None,
    constraint_meanings: Mapping[str, str] | None,
    collision_sentence: str | None,
    collision_category_labels: Mapping[str, str] | None,
    roster_members: _RosterMembers,
    statement_questions: _StatementQuestions | None,
    labels_selection_blocks: bool,
    question_refs_by_family: Mapping[str, list[dict[str, Any]]],
    question_refs_by_fact_type: Mapping[str, list[dict[str, Any]]],
    answer_explanations: Mapping[str, str],
    amount_explanations: Mapping[str, str],
    member_violation_targets: Mapping[tuple[str, str], set[str]],
    pin_labels: dict[str, str],
    graph_builder: GraphBuilder,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    sections: list[dict[str, Any]] = []
    section_roots: dict[str, dict[str, Any]] = {}
    disposition_nodes: dict[str, dict[str, Any]] = {}
    disposition_active: set[str] = set()
    producers_by_symbol: dict[str, list[Mapping[str, Any]]] = {}
    for rule in rules_by_id.values():
        producers_by_symbol.setdefault(str(rule["publishes"]), []).append(rule)

    def field_closure_reasons(
        field: Mapping[str, Any],
        row: Mapping[str, Any],
        row_question_candidates: list[dict[str, Any]],
        withholding_reasons: dict[str, list[dict[str, Any]]],
        answer_sentences: set[str],
    ) -> list[dict[str, Any]]:
        closure_options: dict[str, Any] = {
            "resolved_members": resolved_members,
            "by_symbol": by_symbol,
            "question_refs_out": row_question_candidates,
            "withholding_reasons_out": withholding_reasons,
            "question_refs_by_family": question_refs_by_family,
            "question_refs_by_fact_type": question_refs_by_fact_type,
            "symbol_fact_types": symbol_fact_types,
            "later_any_arm_refs": names_later_refs,
            "refusal_sentence": refusal_sentence,
            "refusal_token": refusal_token,
            "constraint_meanings": constraint_meanings,
            "roster_members": roster_members,
            "member_violation_targets": member_violation_targets,
            "collision_sentence": collision_sentence,
            "collision_category_labels": collision_category_labels,
            "statement_questions": statement_questions,
            "labels_selection_blocks": labels_selection_blocks,
            "answer_explanations": answer_explanations,
            "answer_sentences_out": answer_sentences,
        }
        mixed_blocker = _line9_mixed_blocker_explanation(
            field, row, by_symbol, adopted_package,
        )
        if mixed_blocker is not None:
            explanation, partial_leaf = mixed_blocker
            closure_options.update({
                "partial_family": _NONCOVERED_LT_FAMILY,
                "partial_leaf": partial_leaf,
                "partial_explanation": explanation,
            })
        return _closure_question_reasons(row, **closure_options)

    for field in sorted(fields, key=lambda f: f["id"]):
        symbol = field["binds_symbol"]
        row = _one_row(by_symbol.get(symbol, []), symbol=symbol)
        section_id = _section_id(field)
        resolved, citation_sites = _resolve_field_row(
            row, field, section_id=section_id, publications_by_id=publications_by_id,
            state=state, run_id=run_id, pin_labels=pin_labels, members=resolved_members,
            citation_names=citation_names,
        )
        if resolved["disposition"] in _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS:
            _require_declared_field_citation_chain(field, row, rules_by_id, citations)
        if row["disposition"] == "published":
            assumed = _assumed_closures(
                str(row["finding_id"]), publications_by_id=publications_by_id,
                resolved_members=resolved_members,
            )
            if assumed:
                resolved["assumedClosures"] = assumed
        producer = rules_by_id.get(str(row.get("artifact_id")))
        selection_attached = False
        row_question_candidates: list[dict[str, Any]] = []
        withholding_reasons: dict[str, list[dict[str, Any]]] = {}
        answer_sentences: set[str] = set()
        if (resolved["disposition"] == "blocked" and producer is not None
                and takes_subject_selection(producer) and "selection" in producer):
            reasons = _selection_blocked_reasons(
                row, producer, resolved_members=resolved_members, rules_by_id=rules_by_id, state=state,
                publications_by_id=publications_by_id, dispositions=dispositions,
            )
            if reasons:
                resolved["reasons"] = reasons
                selection_attached = True
        if resolved["disposition"] == "blocked" and "reasons" not in resolved:
            closure_reasons = field_closure_reasons(
                field, row, row_question_candidates, withholding_reasons, answer_sentences,
            )
            if closure_reasons:
                resolved["reasons"] = closure_reasons
            else:
                guard_reason = _upstream_guard_inapplicable_reason(row, field, producer, by_symbol)
                if guard_reason is not None:
                    resolved["reasons"] = [{"sentence": guard_reason}]
        elif selection_attached and names_closure_question and resolved["disposition"] == "blocked":
            # The selection reason is already attached, which used to skip
            # the closure walk. From core v75 the walk still runs, and its
            # question is named beside that reason.
            closure_reasons = field_closure_reasons(
                field, row, row_question_candidates, withholding_reasons, answer_sentences,
            )
            if closure_reasons:
                selection_reasons = resolved["reasons"]
                combined_reasons, closure_reason_indices = _reasons_beside(
                    selection_reasons, closure_reasons,
                )
                resolved["reasons"] = combined_reasons
                for reference in row_question_candidates:
                    reference["reasonIndices"] = closure_reason_indices.get(
                        str(reference.get("question")), [],
                    )
        if row_question_candidates:
            question_refs = _finalize_question_references(
                row_question_candidates, resolved.get("reasons", []),
            )
            if question_refs:
                resolved["questionRefs"] = question_refs
        if withholding_reasons:
            resolved["reasons"] = _expand_withholding_reasons(
                resolved["reasons"], resolved.get("questionRefs", ()), withholding_reasons,
            )
        for reference in resolved.get("questionRefs", ()):
            explanation = amount_explanations.get(reference["groupId"])
            if explanation is not None:
                for index in reference["reasonIndices"]:
                    resolved["reasons"][index]["sentence"] = _FORM_2555_REVIEW_PROMPT
                answer_sentences.add(explanation)
        if answer_sentences:
            # Append the unlinked sentences after assigning existing reason indices.
            reasons = resolved.setdefault("reasons", [])
            existing = {reason["sentence"] for reason in reasons}
            reasons.extend({"sentence": sentence} for sentence in sorted(answer_sentences - existing))
        if row["disposition"] == "published":
            try:
                graph_builder.add_root(str(row["finding_id"]), role="output", authorization=authorization)
            except (KeyError, TypeError, ValueError) as exc:
                raise PresentationModelError("invalid published explanation") from exc
            section_roots[section_id] = {"kind": "published", "root": len(graph_builder.roots) - 1}
        else:
            section_roots[section_id] = {
                "kind": "disposition",
                "root": _walk_disposition_predecessors(
                    str(symbol),
                    by_symbol=by_symbol,
                    producers_by_symbol=producers_by_symbol,
                    graph_builder=graph_builder,
                    disposition_nodes=disposition_nodes,
                    disposition_active=disposition_active,
                ),
            }
        sections.append({
            "id": section_id,
            "field": dict(field),
            "resolved": resolved,
            "citationSites": citation_sites,
        })

    decisions = _tie_breaker_decisions(
        state=state,
        publications_by_id=publications_by_id,
        members=resolved_members,
    )
    if decisions:
        for section in sections:
            if section["field"].get("binds_symbol") == _DTB_CHILD_COUNT_SYMBOL:
                section["tieBreakerDecisions"] = decisions

    _store_field_citation_labels(sections, pin_labels)
    return sections, section_roots, disposition_nodes


def _attachment_asks(
    row: Mapping[str, Any], by_symbol: Mapping[str, list[Mapping[str, Any]]],
    questions: Mapping[str, str], lines: Collection[str],
) -> list[str]:
    """The facts with a question that a blocked attachment waits on, in the order its rows name them.

    What it waits on itself comes first. When it names none, the rules it waits on are
    followed, and nothing is said unless they lead only to questions. A line of a form
    is never followed: it gives its own reason.
    """
    own = [str(name) for name in row.get("missing") or () if name in questions]
    if own:
        return own
    found: list[str] = []
    pending, seen = [str(name) for name in row.get("missing") or ()], set()
    while pending:
        name = pending.pop(0)
        if name in seen:
            continue
        seen.add(name)
        blocked = [r for r in by_symbol.get(name, ()) if r.get("disposition") == "blocked"]
        if name in questions:
            found.append(name)
        elif name in lines or not blocked:
            return []
        else:
            pending += [str(missing) for r in blocked for missing in r.get("missing") or ("",)]
    return found


def _build_attachment_outputs(
    *,
    attachments: Sequence[Mapping[str, Any]],
    by_symbol: Mapping[str, list[Mapping[str, Any]]],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    publication_acts: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]],
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    pin_labels: dict[str, str],
    citation_names: Mapping[tuple[str, str], str],
    current_finding_ids: frozenset[str] | None,
    run_id: str,
    adopted_package: tuple[str, str] | None,
    authorization: Mapping[str, Any] | None,
    graph_builder: GraphBuilder,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    citation_groups: list[dict[str, Any]] = []
    attachments_out: list[dict[str, Any]] = []
    provenance_groups: list[dict[str, Any]] = []
    questions = {str(m["fact_type"]["id"]): str(m["question"]) for m in resolved_members
                 if m.get("schema") == "input-question.v1"}
    lines = {str(m.get("binds_symbol")) for m in resolved_members if m.get("schema") == "form-field.v1"}
    for attachment in sorted(attachments, key=lambda a: a["id"]):
        resolver_kwargs: dict[str, Any] = {
            "dispositions_by_symbol": by_symbol,
            "publications_by_id": publications_by_id,
            "state": state,
            "pin_labels": pin_labels,
            "dispositions": dispositions,
            "members": resolved_members,
        }
        if citation_names:
            resolver_kwargs["citation_names"] = citation_names
        # The contract-unit prototype installs a temporary resolver wrapper
        # with the pre-carrier signature. Keep that exploratory harness
        # runnable while the production resolver receives the new collector
        # explicitly; no prototype behavior is part of admission.
        if "provenance_out" in inspect.signature(_resolve_attachment).parameters:
            resolver_kwargs["provenance_out"] = provenance_groups
        if has_derived_rows(attachment):
            resolver_kwargs.update(
                publication_acts=publication_acts, current_finding_ids=current_finding_ids, run_id=run_id,
            )
        if attachment["id"] == _F8949_ATTACHMENT_ID and adopted_package is not None:
            resolver_kwargs["show_f8949_row_codes"] = True
        status, group = _resolve_attachment(attachment, **resolver_kwargs)
        if status["resolved"]["disposition"] == "blocked":
            row = _one_row(by_symbol.get(attachment["publishes"], []), symbol=attachment["publishes"])
            asks = [questions[name] for name in _attachment_asks(row, by_symbol, questions, lines)]
            if asks:
                status["resolved"]["reasons"] = [{"sentence": ask} for ask in asks]
        attachments_out.append(status)
        if group is not None:
            citation_groups.append(group)
            if resolver_kwargs.get("show_f8949_row_codes"):
                row = _one_row(by_symbol.get(attachment["publishes"], []), symbol=attachment["publishes"])
                graph_builder.add_root(row["finding_id"], role="output", authorization=authorization)
    return attachments_out, citation_groups, provenance_groups


def build_presentation_model(
    *,
    run_id: str,
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    publications: Sequence[Any],
    dispositions: Sequence[Mapping[str, Any]],
    authorization: Mapping[str, Any] | None = None,
    workspace_revision: int | None = None,
    symbol_fact_types: Mapping[str, str] | None = None,
    adopted_package: tuple[str, str] | None = None,
    current_finding_ids: frozenset[str] | None = None,
    authoritative_acts: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the presentation-model.v1 payload from coordinator-internal state only.

    ``publications`` is ``RunResult.publications`` (a sequence of objects with
    an ``.act``/``.finding`` pair); ``dispositions`` is ``RunResult.dispositions``.
    Raises :class:`PresentationModelError` on any missing/ambiguous join,
    unknown disposition, invalid numeric publication, or untraceable citation
    lineage — never on a guess.

    ``symbol_fact_types``, when supplied, is the package's input-binding map
    (symbol -> fact type id); it lets a line blocked on a binding symbol name
    the question declared for that fact type. Omitted, behaviour is unchanged.

    ``authorization``, when supplied, is the production
    ``authorization.authorization_provenance(resolution)`` payload for this
    run's resolved standing authorization, so the resolved authorization
    reaches the production presentation/explanation root, not only the
    in-memory ``LiveCoordinatorOutcome``. Optional and omitted entirely from
    the model when ``None``, so existing callers that never resolve an
    authorization are unaffected.

    ``workspace_revision``, when supplied, is the workspace revision
    ``live_coordinate_run`` read for this run. It is the only addition this
    function reads from outside its own four coordinator-internal inputs,
    and only feeds the optional ``line21Explanation`` block (Track 1a); it is
    never read from the workspace log after the run.

    ``adopted_package``, when supplied, is ``(package id, version)`` of the
    package the run adopted. From core v75 a blocked selection line whose
    roots include an unconfirmed family names that family's closure question
    beside its selection reason. Omitted, or any earlier package, the
    selection reason stands alone, as before.
    """
    from packages.tax.f1099k_box4 import CORES as F1099K_BOX4_CORES
    from packages.tax.loader import (
        COVERED_FLAG_REFUSAL_CODE,
        COVERED_FLAG_REFUSAL_SENTENCE,
        IDENTITY_EXCLUSIVITY_COLLISION_SENTENCE,
        SALE_COLLISION_CATEGORY_LABELS,
        STATEMENT_QUESTION_ENTITY_KINDS,
        STATEMENT_QUESTION_NEEDS,
        covered_flag_refusal_map,
        withholding_statement_question_entities,
    )

    names_closure_question = adopted_package is not None
    names_later_refs = adopted_package is not None
    names_covered_flag_refusal = (
        adopted_package is not None
        and covered_flag_refusal_map(adopted_package[0], adopted_package[1]) is not None
    )
    explains_collision = adopted_package is not None
    refusal_sentence = COVERED_FLAG_REFUSAL_SENTENCE if names_covered_flag_refusal else None
    refusal_token = COVERED_FLAG_REFUSAL_CODE if names_covered_flag_refusal else None
    collision_sentence = IDENTITY_EXCLUSIVITY_COLLISION_SENTENCE if explains_collision else None
    collision_category_labels = SALE_COLLISION_CATEGORY_LABELS if explains_collision else None
    constraint_meanings = _constraint_meanings(resolved_members) if names_covered_flag_refusal else None

    _reject_unsupported_presentation_schemas(resolved_members)
    fields = [m for m in resolved_members if m.get("schema") in FIELD_SCHEMAS]
    attachments = [m for m in resolved_members if is_attachment(m)]
    rules_by_id = _rules_by_id(resolved_members)
    citation_names, citations = _index_citations(resolved_members)
    publications_by_id, publication_acts = _index_publications(
        publications, run_id=run_id,
    )
    by_symbol = _dispositions_by_symbol(dispositions, rules_by_id)
    question_groups, question_refs_by_family, question_refs_by_fact_type = _question_group_catalog(
        resolved_members, state, current_finding_ids=current_finding_ids,
        authoritative_acts=authoritative_acts,
    )
    roster_members = _RosterMembers(rules_by_id, state, {
        str(fact["id"]): fact for member in resolved_members for fact in member.get("fact_types") or ()
    }, [member for member in resolved_members if member.get("schema") == "source-family.v1"])
    statement_questions = (
        _StatementQuestions(
            rules_by_id=rules_by_id, state=state, resolved_members=resolved_members,
            publications_by_id=publications_by_id, by_symbol=by_symbol,
            entity_kinds=STATEMENT_QUESTION_ENTITY_KINDS, needs=STATEMENT_QUESTION_NEEDS,
            withholding_entities=withholding_statement_question_entities(*adopted_package),
            current_finding_ids=current_finding_ids,
            adopted_package=adopted_package,
        )
        if adopted_package is not None
        else None
    )
    labels_selection_blocks = adopted_package is not None
    answer_explanations = _answer_explanation_sentences(
        resolved_members, state, current_finding_ids=current_finding_ids,
    )
    # A current Form 2555 amount needs a review link beside its separate
    # answer explanation. The linked target stays the same as when unanswered.
    amount_explanations = {
        group_id: answer_explanations[question_group["answerTarget"]["factId"]]
        for group_id, question_group in question_groups.items()
        if (
            question_group["answerTarget"]["factTypeId"] == _FORM_2555_AMOUNT_FACT
            and question_group["answerTarget"]["factId"] in answer_explanations
        )
    }
    member_violation_targets = _collect_member_violation_targets(publications_by_id)

    pin_labels: dict[str, str] = {}
    graph_builder = GraphBuilder(publications_by_id, state.findings, run_id=run_id)
    sections, section_roots, disposition_nodes = _build_field_sections(
        fields=fields,
        resolved_members=resolved_members,
        rules_by_id=rules_by_id,
        citations=citations,
        citation_names=citation_names,
        by_symbol=by_symbol,
        publications_by_id=publications_by_id,
        dispositions=dispositions,
        state=state,
        run_id=run_id,
        authorization=authorization,
        adopted_package=adopted_package,
        symbol_fact_types=symbol_fact_types,
        names_closure_question=names_closure_question,
        names_later_refs=names_later_refs,
        refusal_sentence=refusal_sentence,
        refusal_token=refusal_token,
        constraint_meanings=constraint_meanings,
        collision_sentence=collision_sentence,
        collision_category_labels=collision_category_labels,
        roster_members=roster_members,
        statement_questions=statement_questions,
        labels_selection_blocks=labels_selection_blocks,
        question_refs_by_family=question_refs_by_family,
        question_refs_by_fact_type=question_refs_by_fact_type,
        answer_explanations=answer_explanations,
        amount_explanations=amount_explanations,
        member_violation_targets=member_violation_targets,
        pin_labels=pin_labels,
        graph_builder=graph_builder,
    )
    attachments_out, citation_groups, provenance_groups = _build_attachment_outputs(
        attachments=attachments,
        by_symbol=by_symbol,
        publications_by_id=publications_by_id,
        publication_acts=publication_acts,
        dispositions=dispositions,
        resolved_members=resolved_members,
        state=state,
        pin_labels=pin_labels,
        citation_names=citation_names,
        current_finding_ids=current_finding_ids,
        run_id=run_id,
        adopted_package=adopted_package,
        authorization=authorization,
        graph_builder=graph_builder,
    )
    unsupported_source_findings = [
        {
            "factTypeId": finding.fact_type_id,
            "factTypeTitle": finding.fact_type_title,
            "findingId": finding.finding_id,
            "factId": finding.fact_id,
            "value": finding.value,
        }
        for finding in untranslated_source_findings(state, resolved_members)
    ]
    used_question_group_ids = {
        reference["groupId"]
        for section in sections
        for reference in section["resolved"].get("questionRefs", [])
    }
    explanation_graph = graph_builder.to_dict()
    if adopted_package in F1099K_BOX4_CORES:
        _label_f1099k_box4_trace(explanation_graph, pin_labels, state)
    model: dict[str, Any] = {
        "schema": PRESENTATION_MODEL_VERSION,
        "runId": run_id,
        "pinLabels": pin_labels,
        "sections": sections,
        "citationGroups": citation_groups,
        "attachments": attachments_out,
        "unsupportedSourceFindings": unsupported_source_findings,
        "explanationGraph": explanation_graph,
        "sectionRoots": section_roots,
        "dispositionNodes": disposition_nodes,
        "questionGroups": [
            {**question_groups[group_id], "question": _FORM_2555_REVIEW_PROMPT}
            if group_id in amount_explanations else question_groups[group_id]
            for group_id in sorted(used_question_group_ids)
        ],
    }
    if provenance_groups:
        model["provenanceGroups"] = provenance_groups
    if authorization is not None:
        model["authorization"] = dict(authorization)
    calculation_view = _calculation_view(
        resolved_members=resolved_members, state=state,
        publications=publications_by_id, dispositions=dispositions,
    )
    if calculation_view is not None:
        model["calculationView"] = calculation_view
    assumption_tree = build_assumption_tree(
        resolved_members=resolved_members,
        state=state,
        publications_by_id=publications_by_id,
        dispositions=dispositions,
    )
    if assumption_tree is not None:
        model["assumptionTree"] = assumption_tree
    topic_inputs = TopicInputs(
        run_id=run_id, workspace_revision=workspace_revision, resolved_members=resolved_members,
        state=state, publications=publications, publications_by_id=publications_by_id,
        dispositions=dispositions, sections=sections,
    )
    for topic in BLOCK_TOPICS:
        block = topic.build(topic_inputs)
        if block is not None:
            model[topic.block_key] = block
    validate_presentation_model(model)
    return model
