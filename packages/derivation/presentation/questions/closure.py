"""The declared question for every cause a blocked line waits on and a filer can answer."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.questions.closure_walk import _ClosureWalk
from packages.derivation.presentation.questions.groups import _selection_reason_order, _statement_reasons
from packages.derivation.presentation.questions.reasons import _missing_mentions
from packages.derivation.presentation.questions.roster import _RosterMembers
from packages.derivation.presentation.questions.statement import _StatementQuestions
from packages.derivation.shapes import is_group_mapping


def _declared_questions(
    resolved_members: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, str], dict[str, str], dict[tuple[str, str], Mapping[str, Any]]]:
    """The closure, input and family-block sentences the resolved members declare."""
    questions: dict[str, str] = {}
    input_questions: dict[str, str] = {}
    from packages.tax.sale_recording import is_sale_flag_producer, sale_flag_question

    family_block_explanations: dict[tuple[str, str], Mapping[str, Any]] = {}
    for member in resolved_members:
        schema = str(member.get("schema", ""))
        question = member.get("closure_question")
        family = member.get("family")
        if (schema == "source-closure-mapping.v1" and is_group_mapping(member)
                and isinstance(question, str) and question.strip()):
            for family_row in member.get("families") or []:
                listed = family_row.get("family") if isinstance(family_row, Mapping) else None
                if isinstance(listed, Mapping) and listed.get("id"):
                    questions[str(listed.get("id"))] = question
            continue
        if (schema.startswith("source-closure-mapping.")
                and isinstance(question, str) and question.strip() and isinstance(family, Mapping)):
            questions[str(family.get("id"))] = question
        asked = member.get("question")
        fact_type = member.get("fact_type")
        if (schema.startswith("input-question.")
                and isinstance(asked, str) and asked.strip() and isinstance(fact_type, Mapping)):
            target_type = str(fact_type.get("id"))
            producer = {key: member.get(key) for key in ("schema", "id", "version")}
            lookup = str(member["id"]) if is_sale_flag_producer(target_type, producer) else target_type
            input_questions[lookup] = asked
        if (schema.startswith("family-block-explanation.")
                and isinstance(member.get("family_id"), str)
                and isinstance(member.get("block_code"), str)
                and isinstance(member.get("explanation"), str)):
            family_block_explanations[(member["family_id"], member["block_code"])] = member
    return questions, input_questions, family_block_explanations


def _assumed_closures(
    finding_id: str,
    *,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    resolved_members: Sequence[Mapping[str, Any]],
) -> list[dict[str, str]]:
    """The closure questions a published line assumed instead of asking.

    Follows the line's input pins down to every result that recorded a
    source-completeness closure, and names each family's declared question.
    """
    families: set[str] = set()
    pending, seen = [finding_id], set()
    while pending:
        current = pending.pop()
        finding = publications_by_id.get(current)
        if finding is None or current in seen:
            continue
        seen.add(current)
        families.update(row["family"] for row in finding.get("resolution", {}).get("closure_basis", ()))
        pending.extend(pin["id"] for pin in finding.get("pins", ()) if pin.get("role") == "input")
    if not families:
        return []
    questions = _declared_questions(resolved_members)[0]
    return [
        {"family": family, "question": questions[family]}
        for family in sorted(families) if family in questions
    ]


def _explained_reasons(
    walk: _ClosureWalk,
    *,
    statement_questions: _StatementQuestions | None,
    roster_members: _RosterMembers | None,
    withholding_reasons_out: dict[str, list[dict[str, Any]]] | None,
) -> list[dict[str, Any]]:
    """Reasons for a fully explained walk: sorted sentences, then one per roster member."""
    root = walk.root
    paired_rows = walk.paired_rows
    questions = walk.questions
    input_questions = walk.input_questions
    families = walk.families
    facts = walk.facts
    extras = walk.extras
    member_facts = walk.member_facts
    sentences = (
        {questions[family] for family in families}
        | {input_questions[fact] for fact in facts}
        | extras
    )
    labelled = _statement_reasons(
        root, paired_rows, statement_questions, input_questions,
        other_sentences={questions[family] for family in families} | extras,
        withholding_reasons_out=withholding_reasons_out,
    )
    reasons = []
    for text in sorted(sentences):
        reasons.extend(labelled.get(text) or [{"sentence": text}])
    # One reason per member and question (ADR 0087), keyed by the member's
    # subject keys, never by its label: two members may carry the same
    # recorded label, and each is missing its own answer. A shared label
    # within the member's kind carries the member's place in entry order
    # (ADR 0090). Kind separates equal ordinals. When the line has no
    # ordinals, retain the original label, sentence, and subject-key order.
    member_reasons: set[tuple[str, str, int, str, str]] = set()
    for fact, keys in member_facts:
        if roster_members is None:
            continue
        label = roster_members.reason_label(keys)
        if label is not None:
            member_reasons.add((*label, input_questions[fact], keys))
    if any(ordinal for _, _, ordinal, _, _ in member_reasons):
        ordered_members = sorted(member_reasons)
    else:
        ordered_members = sorted(member_reasons, key=lambda reason: (reason[0], reason[3], reason[4]))
    for member_label, _kind, ordinal, member_sentence, _keys in ordered_members:
        member_reason: dict[str, Any] = {"sentence": member_sentence, "memberLabel": member_label}
        if ordinal:
            member_reason["memberOrdinal"] = ordinal
        reasons.append(member_reason)
    return reasons


def _partial_reasons(
    walk: _ClosureWalk,
    *,
    partial_family: str | None,
    partial_leaf: str | None,
    partial_explanation: str | None,
) -> list[dict[str, Any]] | None:
    """The one family question, and its explanation, when exactly one leaf is unexplained."""
    questions = walk.questions
    families = walk.families
    facts = walk.facts
    extras = walk.extras
    member_facts = walk.member_facts
    unexplained_leaves = walk.unexplained_leaves
    unexplained_shapes = walk.unexplained_shapes
    if (
        partial_family is not None
        and partial_family in questions
        and families == {partial_family}
        and not facts
        and not extras
        and not member_facts
        and partial_leaf is not None
        and unexplained_leaves == {partial_leaf}
        and not unexplained_shapes
        and isinstance(partial_explanation, str)
        and partial_explanation
    ):
        question = questions[partial_family]
        reasons = [{"sentence": question}]
        if partial_explanation != question:
            reasons.append({"sentence": partial_explanation})
        return reasons
    return None


def _link_question_references(
    walk: _ClosureWalk,
    reasons: Sequence[dict[str, Any]],
    question_refs_out: list[dict[str, Any]],
    question_refs_by_family: Mapping[str, Sequence[Mapping[str, Any]]] | None,
    question_refs_by_fact_type: Mapping[str, Sequence[Mapping[str, Any]]] | None,
) -> None:
    """Link each question reason to the question groups that ask it."""
    questions = walk.questions
    input_questions = walk.input_questions
    families = walk.families
    facts = walk.facts
    fact_targets = walk.fact_targets
    unbound_fact_types = walk.unbound_fact_types
    reason_indices: dict[str, list[int]] = {}
    for index, reason in enumerate(reasons):
        sentence = reason.get("sentence")
        # A member's question (ADR 0087) is explanation only; it links no group.
        if isinstance(sentence, str) and "memberLabel" not in reason:
            reason_indices.setdefault(sentence, []).append(index)
    for family in sorted(families):
        question = questions.get(family)
        if question is None or question not in reason_indices:
            continue
        references = (question_refs_by_family or {}).get(family, ())
        target_ids = {
            str(reference.get("targetFactId"))
            for reference in references
            if isinstance(reference.get("targetFactId"), str)
        }
        # The family id does not identify a closure fact when several
        # horizon targets are present. Do not link every scope from a
        # type-level family trace unless its answer target is unique.
        if len(target_ids) != 1:
            continue
        for reference in references:
            if reference.get("question") == question:
                question_refs_out.append({
                    "groupId": reference["groupId"],
                    "question": question,
                    "reasonIndices": reason_indices[question],
                    "scope": reference["scope"],
                })
    for fact_type in sorted(facts):
        question = input_questions.get(fact_type)
        if question is None or question not in reason_indices:
            continue
        references = (question_refs_by_fact_type or {}).get(fact_type, ())
        exact_targets = {
            target_id for target_type, target_id in fact_targets
            if target_type == fact_type
        }
        if fact_type in unbound_fact_types:
            available_targets = {
                str(reference.get("targetFactId"))
                for reference in references
                if isinstance(reference.get("targetFactId"), str)
            }
            if len(available_targets) == 1:
                exact_targets |= available_targets
        for reference in references:
            if reference.get("targetFactId") not in exact_targets:
                continue
            if reference.get("question") == question:
                question_refs_out.append({
                    "groupId": reference["groupId"],
                    "question": question,
                    "reasonIndices": reason_indices[question],
                    "scope": reference["scope"],
                })


def _closure_question_reasons(
    row: Mapping[str, Any],
    *,
    resolved_members: Sequence[Mapping[str, Any]],
    by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
    question_refs_out: list[dict[str, Any]] | None = None,
    question_refs_by_family: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    question_refs_by_fact_type: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    symbol_fact_types: Mapping[str, str] | None = None,
    later_any_arm_refs: bool = False,
    refusal_sentence: str | None = None,
    refusal_token: str | None = None,
    constraint_meanings: Mapping[str, str] | None = None,
    partial_family: str | None = None,
    partial_leaf: str | None = None,
    partial_explanation: str | None = None,
    roster_members: _RosterMembers | None = None,
    member_violation_targets: Mapping[tuple[str, str], set[str]] | None = None,
    collision_sentence: str | None = None,
    collision_category_labels: Mapping[str, str] | None = None,
    statement_questions: _StatementQuestions | None = None,
    answer_explanations: Mapping[str, str] | None = None,
    answer_sentences_out: set[str] | None = None,
    withholding_reasons_out: dict[str, list[dict[str, Any]]] | None = None,
    labels_selection_blocks: bool = False,
) -> list[dict[str, Any]]:
    """The declared question for every cause a blocked line waits on and a filer can answer.

    Walks the line's ``missing`` symbols through blocked rows to the roots. A
    ``SOURCE_SET_UNCLOSED`` root's ``missing`` entries are family ids, and each
    family's closure mapping declares its ``closure_question``. A
    ``DEPENDENCY_ABSENT`` root whose missing symbol has no blocked row of its
    own is a fact the filer has not supplied, and an ``input-question`` member
    pinning that fact type declares what to enter. Every sentence is copied
    verbatim, never composed here and never replaced by a family title, claim,
    fact title or id. Nothing is attached unless every root the line reaches is
    one of those with a declared question. By default, a mixed walk stays
    silent because a reason hides the generic blocked text. One narrowly
    scoped mixed trace may name its declared closure question beside the
    field's existing blocked explanation when the only unexplained leaf is
    the exact unresolved fact leaf. The distinct sentences are returned sorted as
    strings for a fully explained walk.

    ``symbol_fact_types`` maps a package input-binding symbol (for example
    ``filing_status``) to the fact type it binds, so a missing binding symbol
    reaches the question declared for that fact type. A symbol it does not
    name is looked up as given.

    ``later_any_arm_refs``, from core v76, lets one blocked row name a family
    id and a later-arm ref together. A count that blocks inside ``any`` keeps
    the row's ``SOURCE_SET_UNCLOSED`` code and appends that ref. A ref that is
    itself an input question is asked beside the closure. A ref that has no
    question does not hide the closure. Off, the walk is the one this
    function had.

    ``refusal_sentence`` and ``constraint_meanings`` are passed only when
    the adopted package names the covered-flag refusal. The refusal token
    then shows that sentence, and a constraint code that would otherwise
    leave the page blank shows the meaning its family declared. Both stay
    unset for every earlier package.

    ``roster_members`` (ADR 0087) lets the walk follow a roster member's
    subject key that a count names. The walk continues to that member's own
    blocked rows and walks their missing names. A name the member has no row
    for, published by a per-subject rule, is that rule's subject fact, which
    the member has not supplied. A fact individuated on the member is asked
    with the member's recorded label as ``memberLabel``, one reason per
    member and question; a label shared within the member's kind adds
    ``memberOrdinal``, its place in entry order (ADR 0090). A member key
    with no blocked rows, or no single recorded label, leaves the line
    without a sentence, as before.

    ``statement_questions`` (ADR 0089) names the statements a per-statement
    Form 1099-B question asks about. Each blocked row that named the
    question's fact type bare is kept; the one sentence becomes one reason
    per statement with ``statementLabel``. If any such row cannot say which
    statements, or a statement has no recorded label, the sentence stays
    unlabelled, as before.
    """
    questions, input_questions, family_block_explanations = _declared_questions(resolved_members)
    walk = _ClosureWalk(
        resolved_members=resolved_members,
        by_symbol=by_symbol,
        questions=questions,
        input_questions=input_questions,
        family_block_explanations=family_block_explanations,
        question_refs_by_fact_type=question_refs_by_fact_type,
        symbol_fact_types=symbol_fact_types,
        later_any_arm_refs=later_any_arm_refs,
        refusal_sentence=refusal_sentence,
        refusal_token=refusal_token,
        constraint_meanings=constraint_meanings,
        partial_family=partial_family,
        roster_members=roster_members,
        member_violation_targets=member_violation_targets,
        collision_sentence=collision_sentence,
        collision_category_labels=collision_category_labels,
        statement_questions=statement_questions,
        answer_explanations=answer_explanations,
        labels_selection_blocks=labels_selection_blocks,
    )
    all_roots_explained = walk.reach(row, frozenset())
    valid_questions = not any(family not in questions for family in walk.families)
    if (
        all_roots_explained
        and (walk.families or walk.facts or walk.extras or walk.member_facts)
        and valid_questions
    ):
        reasons = _explained_reasons(
            walk,
            statement_questions=statement_questions,
            roster_members=roster_members,
            withholding_reasons_out=withholding_reasons_out,
        )
    else:
        reasons = _partial_reasons(
            walk, partial_family=partial_family, partial_leaf=partial_leaf,
            partial_explanation=partial_explanation,
        ) or []
    if (
        refusal_sentence
        and refusal_token
        and _missing_mentions(row, by_symbol, refusal_token)
        and not any(reason.get("sentence") == refusal_sentence and "memberLabel" not in reason
                    for reason in reasons)
    ):
        reasons = [{"sentence": refusal_sentence}, *reasons]
    adds_selection_reasons = all_roots_explained and valid_questions and bool(walk.root.selection_reasons)
    # The newly explained empty block previously stopped this walk. Other
    # question sentences can now be read as reasons, with their existing
    # question groups and line links preserved.
    if question_refs_out is not None and reasons and not adds_selection_reasons:
        _link_question_references(
            walk, reasons, question_refs_out, question_refs_by_family, question_refs_by_fact_type,
        )
    if answer_sentences_out is not None and all_roots_explained and valid_questions:
        answer_sentences_out.update(walk.root.answer_sentences)
    if adds_selection_reasons:
        reasons.extend(reason for _, reason in sorted(
            walk.root.selection_reasons.items(),
            key=_selection_reason_order(statement_questions),
        ))
    return reasons
