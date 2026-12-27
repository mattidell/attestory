"""The memoized walk from a blocked row to the roots a filer can answer."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable, Sequence

from packages.derivation.presentation.questions.reasons import _constraint_meanings, _settling_facts
from packages.derivation.presentation.questions.roster import _RosterMembers
from packages.derivation.presentation.questions.statement import _StatementQuestions
from packages.derivation.presentation.walk import _WalkFrame
from packages.derivation.shapes import has_derived_rows

# Shown beside the question when the answer on record has no explanation of its own.
ANSWER_STOPS_LINE_SENTENCE = (
    "An answer you gave stops this line, because this return does not work that situation out. "
    "If the answer is wrong, change it."
)
# The two answers themselves are shown together, with what changing each one would do.
ANSWERS_DISAGREE_SENTENCE = (
    "Two of your answers can't both be right, so this line waits. "
    "They are shown together under Assumptions and basis. Change the one that is wrong."
)


class _ClosureWalk:
    """The walk of one blocked row to the roots a filer can answer, with its memo.

    Holds what ``_closure_question_reasons`` accumulates while walking: the
    families, fact types and sentences the walk reaches, and the roster
    members and paired rows it records on the way.
    """

    def __init__(
        self,
        *,
        resolved_members: Sequence[Mapping[str, Any]],
        by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
        questions: dict[str, str],
        input_questions: dict[str, str],
        family_block_explanations: dict[tuple[str, str], Mapping[str, Any]],
        question_refs_by_fact_type: Mapping[str, Sequence[Mapping[str, Any]]] | None,
        symbol_fact_types: Mapping[str, str] | None,
        later_any_arm_refs: bool,
        refusal_sentence: str | None,
        refusal_token: str | None,
        constraint_meanings: Mapping[str, str] | None,
        partial_family: str | None,
        roster_members: _RosterMembers | None,
        member_violation_targets: Mapping[tuple[str, str], set[str]] | None,
        collision_sentence: str | None,
        collision_category_labels: Mapping[str, str] | None,
        statement_questions: _StatementQuestions | None,
        answer_explanations: Mapping[str, str] | None,
        labels_selection_blocks: bool,
    ) -> None:
        self.by_symbol = by_symbol
        self.questions = questions
        self.input_questions = input_questions
        self.family_block_explanations = family_block_explanations
        self.symbol_fact_types = symbol_fact_types
        self.later_any_arm_refs = later_any_arm_refs
        self.refusal_sentence = refusal_sentence
        self.refusal_token = refusal_token
        self.partial_family = partial_family
        self.roster_members = roster_members
        self.member_violation_targets = member_violation_targets
        self.collision_sentence = collision_sentence
        self.collision_category_labels = collision_category_labels
        self.statement_questions = statement_questions
        self.answer_explanations = answer_explanations
        self.labels_selection_blocks = labels_selection_blocks
        self.families: set[str] = set()
        self.facts: set[str] = set()
        self.fact_targets: set[tuple[str, str]] = set()
        self.unbound_fact_types: set[str] = set()
        self.extras: set[str] = set()
        self.unexplained_leaves: set[str] = set()
        self.unexplained_shapes: set[str] = set()
        # (missing fact type, member subject keys): one entry per member, not per label.
        self.member_facts: set[tuple[str, str]] = set()
        self.meanings = constraint_meanings or {}

        # Resolved members by id, with each member's own constraint meanings
        # computed at most once, so ``meaning_for`` does not rescan every member.
        self.members_by_id: dict[str, list[Mapping[str, Any]]] = {}
        self.derived_row_reads: dict[tuple[str, str], str] = {}
        for member in resolved_members:
            self.members_by_id.setdefault(str(member.get("id")), []).append(member)
            if has_derived_rows(member):
                for item in member["itemizations"]:
                    for row_set in item["row_sets"]:
                        spec = row_set["rows"]
                        if spec["op"] == "collect_subject_results":
                            self.derived_row_reads[(row_set["subtotal_symbol"], spec["subject"]["id"])] = spec["symbol"]
        self.owned_meanings: dict[int, Mapping[str, str]] = {}

        self.question_target_ids = {
            fact_type: {
                str(reference.get("targetFactId"))
                for reference in references
                if isinstance(reference.get("targetFactId"), str)
            }
            for fact_type, references in (question_refs_by_fact_type or {}).items()
        }

        # Blocked rows by id that named a per-statement fact type bare (ADR 0089).
        self.paired_rows: dict[int, Mapping[str, Any]] = {}

        # The walk memo. A walk of one blocked row is a function of the row and of
        # ``seen`` only through the keys it examines: a key in ``seen`` is skipped,
        # any other is explored. Every walk records, in a frame, what it adds to
        # the three result sets, which keys it examined, and which of those it
        # skipped as already seen. A walk that returned True and skipped nothing
        # it was handed (no hit in its incoming ``seen``) gives the same answer
        # and the same additions under any other ``seen`` that holds none of the
        # keys it examined, so shared rows are walked once. A False walk ends the
        # whole closure, so it is never reused. The memo lives only for this call.
        self.root = _WalkFrame(
            self.families, self.facts, self.extras, self.fact_targets, self.unbound_fact_types,
            member_facts=self.member_facts,
        )
        self.frames: list[_WalkFrame] = [self.root]
        self.memo: dict[tuple[str, int], _WalkFrame] = {}
        self.walk_mixed = self.memoized("mixed", self.reach_mixed)
        self.walk_plain = self.memoized("plain", self.reach_plain)
        self.walk_member = self.memoized("member", self.reach_member)

    def derived_subject_blocks(self, current: Mapping[str, Any], key: str) -> list[Mapping[str, Any]] | None:
        """A subtotal names a subject whose publisher was blocked, absent or ambiguous."""
        subject, separator, _identity = key.partition("|")
        if not self.derived_row_reads or not separator:
            return None
        for member in self.members_by_id.get(str(current.get("artifact_id")), ()):
            subtotal = member.get("publishes")
            if not isinstance(subtotal, str):
                continue
            symbol = self.derived_row_reads.get((subtotal, subject))
            if symbol is not None:
                return [item for item in self.by_symbol.get(f"{symbol}|{key}", ())
                        if item.get("disposition") == "blocked"]
        return None

    def add_answer_explanation(self, key: str, fact_type: str) -> None:
        if not self.answer_explanations:
            return
        if not key.startswith(fact_type + "|"):
            # A bare type can refer to another fact, including an unanswered
            # statement selected by ADR 0089. Use only a single known target
            # of an ordinary type-level question.
            if (self.statement_questions is not None and self.statement_questions.applies(fact_type)
                    and not self.statement_questions.names_one_statement(fact_type)):
                return
            targets = self.question_target_ids.get(fact_type, set())
            if len(targets) != 1 or fact_type not in self.answer_explanations:
                return
            key = next(iter(targets))
        sentence = self.answer_explanations.get(key)
        if sentence:
            self.frames[-1].answer_sentences.add(sentence)

    def record_input_fact(
        self,
        key: str, bound: str, current: Mapping[str, Any] | None = None, *, fixing: bool = False,
    ) -> bool:
        """Record a declared question while retaining any exact answer target."""
        if bound in self.input_questions:
            self.add_answer_explanation(key, bound)
            self.frames[-1].facts.add(bound)
            if self.statement_questions is not None and self.statement_questions.applies(bound):
                if current is not None and key == bound:
                    self.paired_rows[id(current)] = current
                    self.frames[-1].paired.add((bound, id(current)))
                    for target, _ in self.statement_questions.f1099k_targets(current, bound) or ():
                        if target in self.question_target_ids.get(bound, set()):
                            self.frames[-1].fact_targets.add((bound, target))
                else:
                    self.frames[-1].unattributed.add(bound)
            if key in self.question_target_ids.get(bound, set()):
                self.frames[-1].fact_targets.add((bound, key))
            elif key == bound or not key.startswith(bound + "|"):
                # A package binding symbol names only a type. It is safe to
                # attach a group later only if that type has one target.
                self.frames[-1].unbound_fact_types.add(bound)
            return True
        # Some rules record the canonical fact id directly in `missing`
        # instead of a package binding symbol. Recover its type only from the
        # exact known type prefix, then keep the complete fact id for linking.
        for fact_type in sorted(self.input_questions, key=len, reverse=True):
            if key.startswith(fact_type + "|"):
                self.add_answer_explanation(key, fact_type)
                self.frames[-1].facts.add(fact_type)
                if self.statement_questions is not None and self.statement_questions.applies(fact_type):
                    self.frames[-1].unattributed.add(fact_type)
                if key in self.question_target_ids.get(fact_type, set()):
                    self.frames[-1].fact_targets.add((fact_type, key))
                return True
        return False

    def owned_by(self, member: Mapping[str, Any]) -> Mapping[str, str]:
        found = self.owned_meanings.get(id(member))
        if found is None:
            found = _constraint_meanings([member])
            self.owned_meanings[id(member)] = found
        return found

    def meaning_for(self, current: Mapping[str, Any], key: str) -> str | None:
        """The blocking family's own wording when this row is its validation.

        The same block code is declared on more than one family. The global
        map keeps the first meaning it saw, which can be a covered sale's
        long sentence. A noncovered sale's validation row names its family,
        and that family's meaning is the one the page shows.
        """
        artifact = str(current.get("artifact_id") or "")
        marker = ".member-validation.synthesized"
        if artifact.endswith(marker):
            family_id = artifact[: -len(marker)]
            for member in self.members_by_id.get(family_id, ()):
                owned = self.owned_by(member)
                if key in owned:
                    return owned[key]
        return self.meanings.get(key)

    def memoized(self, name: str, walk: Callable[[Mapping[str, Any], frozenset[str]], bool]) -> Callable[[Mapping[str, Any], frozenset[str]], bool]:
        def run(current: Mapping[str, Any], seen: frozenset[str]) -> bool:
            slot = (name, id(current))
            known = self.memo.get(slot)
            if known is not None and seen.isdisjoint(known.examined):
                self.frames[-1].absorb(known)
                return True
            frame = _WalkFrame()
            self.frames.append(frame)
            try:
                if self.labels_selection_blocks and self.statement_questions is not None:
                    frame.selection_reasons.update(self.statement_questions.empty_selection_block(current))
                    frame.selection_reasons.update(self.statement_questions.rejected_sales(current))
                result = bool(frame.selection_reasons) or walk(current, seen)
            finally:
                self.frames.pop()
            self.frames[-1].absorb(frame)
            if result and frame.hits.isdisjoint(seen):
                self.memo[slot] = frame
            return result
        return run

    def exclusivity_pair_sentence(self, family_id: str, excl_id: str) -> str | None:
        """Return a plain pair-specific collision sentence when both families carry labels."""
        if not self.collision_category_labels or family_id not in self.collision_category_labels:
            return None
        for member in self.members_by_id.get(family_id, ()):
            for excl in member.get("identity_exclusivity") or ():
                if isinstance(excl, Mapping) and excl.get("id") == excl_id:
                    incomp = excl.get("incompatible_family")
                    counterpart_id = str(incomp.get("id")) if isinstance(incomp, Mapping) else ""
                    if counterpart_id in self.collision_category_labels:
                        first, second = sorted((
                            self.collision_category_labels[family_id],
                            self.collision_category_labels[counterpart_id],
                        ))
                        return (
                            f"The same sale was entered as both {first} and {second}; "
                            "keep this sale in only one category and remove the duplicate entry."
                        )
        return None

    def explain_exclusivity(self, current: Mapping[str, Any], family_id: str, key: str) -> bool:
        """Explain collision tokens only when IDENTITY_EXCLUSIVITY_COLLISION is present."""
        missing_tokens = current.get("missing") or ()
        if not self.collision_sentence or "IDENTITY_EXCLUSIVITY_COLLISION" not in missing_tokens:
            return False
        if key == "IDENTITY_EXCLUSIVITY_COLLISION":
            excl_keys = [
                str(item).removeprefix("identity_exclusivity:")
                for item in missing_tokens
                if str(item).startswith("identity_exclusivity:")
            ]
            if not excl_keys or any(
                self.exclusivity_pair_sentence(family_id, eid) is None for eid in excl_keys
            ):
                self.frames[-1].extras.add(self.collision_sentence)
            return True
        if key.startswith("identity_exclusivity:"):
            pair_sentence = self.exclusivity_pair_sentence(
                family_id, key.removeprefix("identity_exclusivity:")
            )
            self.frames[-1].extras.add(pair_sentence if pair_sentence is not None else self.collision_sentence)
            return True
        return False

    def explain(self, current: Mapping[str, Any], key: str) -> bool:
        from packages.tax.sale_recording import sale_flag_question

        artifact = str(current.get("artifact_id") or "")
        marker = ".member-validation.synthesized"
        if artifact.endswith(marker):
            family_id = artifact[: -len(marker)]
            if self.explain_exclusivity(current, family_id, key):
                return True
            declared = self.family_block_explanations.get((family_id, key))
            if declared is not None:
                self.frames[-1].extras.add(str(declared["explanation"]))
                fix_ft = declared.get("fact_type")
                if isinstance(fix_ft, Mapping) and isinstance(fix_ft.get("id"), str):
                    fix_ft_id = str(fix_ft["id"])
                    flag_question = sale_flag_question(fix_ft_id) if key == "BOX_1G_AMOUNT_WITHOUT_FLAG" else None
                    lookup = flag_question if flag_question in self.input_questions else fix_ft_id
                    matched_target = False
                    for member_fact_id in sorted((self.member_violation_targets or {}).get((family_id, key), ())):
                        if "|" in member_fact_id:
                            candidate_id = f"{fix_ft_id}|{member_fact_id.partition('|')[2]}"
                            if candidate_id in self.question_target_ids.get(lookup, set()):
                                self.record_input_fact(candidate_id, lookup, fixing=True)
                                matched_target = True
                    if not matched_target:
                        self.record_input_fact(lookup, lookup, fixing=True)
                return True
        sentence = self.meaning_for(current, key)
        if sentence:
            self.frames[-1].extras.add(sentence)
            return True
        if self.refusal_sentence and self.refusal_token and key == self.refusal_token:
            self.frames[-1].extras.add(self.refusal_sentence)
            return True
        return False

    def settled_by_node(self, current: Mapping[str, Any], key: str) -> bool:
        """An absent layered child whose own rule did not apply asks nothing: the node's question settles it."""
        resolution = current.get("resolution")
        if current.get("code") != "DEPENDENCY_ABSENT" or not isinstance(resolution, Mapping):
            return False
        node = resolution.get("node")
        rows = self.child_rows(current, key)
        return (
            key != node and node in self.input_questions and node in (current.get("missing") or ())
            and any(item.get("source") == key for item in resolution.get("items") or ())
            and all(row.get("disposition") == "inapplicable" for row in rows)
            and (bool(rows) or self.reads_recorded_fact(current, key))
        )

    def left_to_node(self, current: Mapping[str, Any], key: str) -> bool:
        """A layered child that is on record and settles nothing leaves the node's own question to ask.

        Two answers that conflict are shown on the tree, and the line says so, so they ask nothing here.
        """
        resolution = current.get("resolution")
        if not isinstance(resolution, Mapping) or "conflict" in resolution:
            return False
        node = resolution.get("node")
        items = {str(item.get("source")): item.get("provenance") for item in resolution.get("items") or ()}
        if node not in self.input_questions or items.get(str(node)) != "missing" or items.get(key) != "unresolved":
            return False
        keys = str(current.get("symbol") or "").rpartition("|")[2]
        self.record_about(str(node), keys if "=" in keys else "", current)
        return True

    def asked_through_child(self, current: Mapping[str, Any], key: str) -> bool:
        """A layered node, or its child, that a fact the child reads would settle.

        While that fact, such as a birth date, is not on record, it is what the
        page asks for, in place of the node's question. While the child's rule
        waits for something else, that is asked for the same way. When the fact and
        a recorded answer disagree, both are shown.
        """
        resolution = current.get("resolution")
        if self.roster_members is None or not isinstance(resolution, Mapping):
            return False
        keys = str(current.get("symbol") or "").rpartition("|")[2]
        keys = keys if "=" in keys else ""
        for rule in self.members_by_id.get(str(current.get("artifact_id")), ()):
            for child in (rule.get("layered") or {}).get("children", ()):
                fact = child.get("asks_first")
                if fact not in self.input_questions or key not in (resolution.get("node"), child.get("symbol")):
                    continue
                if "conflict" in resolution:
                    # The recorded fact and the recorded answer disagree: show both questions.
                    self.record_about(key if key in self.input_questions else fact, keys, current)
                    return True
                if not self.roster_members.recorded(fact, keys):
                    self.record_about(fact, keys, current)
                    return True
                waiting = any(row.get("disposition") == "blocked" for row in self.child_rows(current, str(child["symbol"])))
                if waiting and key == resolution.get("node"):
                    return True
        return False

    def record_about(self, fact: str, keys: str, current: Mapping[str, Any]) -> None:
        """Record a question about the person ``keys`` names, or about the return."""
        if self.roster_members is not None and keys and self.roster_members.keyed_on_member(fact, keys):
            self.frames[-1].member_facts.add((fact, keys))
        else:
            self.record_input_fact(fact, fact, current)

    def ask_unfinished(self, family: str) -> bool:
        """Ask for what each unfinished entry of a list lacks, instead of whether the list is complete."""
        if self.roster_members is None:
            return False
        lacking = [fact_id.partition("|")[::2] for fact_id in self.roster_members.unfinished(family)]
        if not lacking or not all(
            fact in self.input_questions and self.roster_members.label(keys) is not None for fact, keys in lacking
        ):
            return False
        self.frames[-1].member_facts.update(lacking)
        return True

    def reads_recorded_fact(self, current: Mapping[str, Any], symbol: str) -> bool:
        """A layered child with no row of its own, though the fact it asks first is on record."""
        return any(
            child.get("symbol") == symbol and "asks_first" in child
            for rule in self.members_by_id.get(str(current.get("artifact_id")), ())
            for child in (rule.get("layered") or {}).get("children", ())
        )

    def refused_by_answer(self, key: str) -> bool:
        """A result that does not apply because of an answer on record: ask that question again.

        A layered rule says which answers fail its node. Any other answer counts
        only when it has a declared explanation.
        """
        rows = self.by_symbol.get(key, ())
        if self.statement_questions is None or not rows or any(r.get("disposition") != "inapplicable" for r in rows):
            return False
        explained = self.answer_explanations or {}
        asked = [
            fact_type for row in rows for fact_id, fact_type in self.statement_questions.refusing_answers(row)
            if (fact_id == fact_type or fact_id in explained) and self.record_input_fact(fact_id, fact_type)
        ]
        if any(fact_type not in explained for fact_type in asked):
            self.frames[-1].answer_sentences.add(ANSWER_STOPS_LINE_SENTENCE)
        return bool(asked)

    def answers_disagree(self, current: Mapping[str, Any]) -> bool:
        """Say that two answers conflict. A fact that settles one, such as a birth date, is asked with it instead."""
        resolution = current.get("resolution")
        if not isinstance(resolution, Mapping) or "conflict" not in resolution or any(
            "asks_first" in child
            for rule in self.members_by_id.get(str(current.get("artifact_id")), ())
            for child in (rule.get("layered") or {}).get("children", ())
        ):
            return False
        self.frames[-1].extras.add(ANSWERS_DISAGREE_SENTENCE)
        return True

    def child_rows(self, current: Mapping[str, Any], symbol: str) -> list[Mapping[str, Any]]:
        """A layered child's rows, for the same person when the block is about one."""
        keys = str(current.get("symbol") or "").rpartition("|")[2]
        if "=" not in keys:
            return list(self.by_symbol.get(symbol, ()))
        return [row for name, rows in self.by_symbol.items()
                if name.startswith(symbol + "|") and name.rpartition("|")[2] == keys for row in rows]

    def reach_mixed(self, current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        if self.answers_disagree(current):
            return True
        missing = current.get("missing")
        if missing == [] and self.follow_reads(current, seen):
            return True
        if not isinstance(missing, list) or not missing:
            if self.partial_family is not None:
                self.unexplained_shapes.add("missing-list-unavailable")
            return False
        frame = self.frames[-1]
        all_explained = True
        for entry in missing:
            key = str(entry)
            frame.examined.add(key)
            if key in seen:
                frame.hits.add(key)
                if self.partial_family is not None:
                    self.unexplained_shapes.add("dependency-cycle")
                    all_explained = False
                continue
            if key in self.questions:
                if not self.ask_unfinished(key):
                    frame.families.add(key)
                continue
            if self.asked_through_child(current, key) or self.left_to_node(current, key) or self.explain(current, key):
                continue
            subject_blocks = self.derived_subject_blocks(current, key)
            blocked = (
                subject_blocks if subject_blocks is not None
                else [r for r in self.by_symbol.get(key, []) if r.get("disposition") == "blocked"]
            )
            if blocked:
                for blocked_row in blocked:
                    if not self.walk_mixed(blocked_row, seen | {key}):
                        if self.partial_family is None:
                            return False
                        all_explained = False
                continue
            bound = (self.symbol_fact_types or {}).get(key, key)
            if subject_blocks is None and not self.names_person(current, key) and self.record_input_fact(key, bound, current):
                continue
            if current.get("code") != "SOURCE_SET_UNCLOSED" and self.follow_member(current, key, seen):
                continue
            if self.settled_by_node(current, key) or self.refused_by_answer(key):
                continue
            # The later arm of a blocked count is recorded on this same
            # SOURCE_SET_UNCLOSED row. When that ref is not itself a question,
            # the family question is still the filer's answer.
            if current.get("code") == "SOURCE_SET_UNCLOSED":
                continue
            if self.partial_family is None:
                return False
            self.unexplained_leaves.add(key)
            all_explained = False
        return all_explained

    def reach_plain(self, current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        if self.answers_disagree(current):
            return True
        frame = self.frames[-1]
        if current.get("code") == "SOURCE_SET_UNCLOSED":
            missing = current.get("missing")
            if not isinstance(missing, list) or not missing:
                return False
            frame.families.update(str(family) for family in missing)
            return True
        missing = current.get("missing")
        if missing == [] and self.follow_reads(current, seen):
            return True
        if not isinstance(missing, list) or not missing:
            return False
        for symbol in missing:
            key = str(symbol)
            frame.examined.add(key)
            if key in seen:
                frame.hits.add(key)
                continue
            if self.asked_through_child(current, key) or self.left_to_node(current, key) or self.explain(current, key):
                continue
            subject_blocks = self.derived_subject_blocks(current, key)
            blocked = (
                subject_blocks if subject_blocks is not None
                else [r for r in self.by_symbol.get(key, []) if r.get("disposition") == "blocked"]
            )
            if not blocked:
                bound = (self.symbol_fact_types or {}).get(key, key)
                if (subject_blocks is None and current.get("code") == "DEPENDENCY_ABSENT"
                        and not self.names_person(current, key) and self.record_input_fact(key, bound, current)):
                    continue
                if current.get("code") != "SOURCE_SET_UNCLOSED" and self.follow_member(current, key, seen):
                    continue
                if self.settled_by_node(current, key) or self.refused_by_answer(key):
                    continue
                return False
            if not all(self.walk_plain(r, seen | {key}) for r in blocked):
                return False
        return True

    def names_person(self, current: Mapping[str, Any], key: str) -> bool:
        """Whether ``key`` only says which child, relative or statement is blocked.

        A total names the one it waits for by the answer that lists them, or by
        the statement's own amount. That is on record, so its question is never
        the one to ask: the rows about that person or statement say what is missing.
        """
        subject_type, separator, keys = key.partition("|")
        return (
            self.roster_members is not None and bool(separator)
            and (self.roster_members.is_person(keys) or self.roster_members.on_record(key))
            and bool(self.roster_members.reads(current.get("artifact_id"), subject_type))
        )

    def follow_member(self, current: Mapping[str, Any], key: str, seen: frozenset[str]) -> bool:
        """ADR 0087: walk a named roster member's own blocked rows; False when there are none."""
        if self.roster_members is None or "|" not in key:
            return False
        subject_type, _, keys = key.partition("|")
        if "|" in keys or self.roster_members.label(keys) is None:
            return False
        rows = [r for symbol in self.roster_members.reads(current.get("artifact_id"), subject_type)
                for r in self.by_symbol.get(f"{symbol}|{key}", []) if r.get("disposition") == "blocked"]
        # The key names the member, not one of its rows: another total may lead back to the
        # same member for a different row. That total's own symbol ends any cycle.
        return bool(rows) and all(self.walk_member(r, seen) for r in rows)

    def follow_reads(self, current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        """Walk the blocked per-statement results a total reads, when its own row names nothing."""
        if self.roster_members is None:
            return False
        rows = [r for symbol, subject in self.roster_members.all_reads(current.get("artifact_id"))
                for name, found in self.by_symbol.items() if name.startswith(f"{symbol}|{subject}|")
                for r in found if r.get("disposition") == "blocked"]
        return bool(rows) and all(self.walk_member(r, seen) for r in rows)

    def reach_member(self, current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        """One of a member's own blocked rows: what it waits for, or failing that, the answer that settles it."""
        own = _WalkFrame()
        self.frames.append(own)
        try:
            explained = self.reach_member_row(current, seen)
        finally:
            self.frames.pop()
        frame = self.frames[-1]
        if explained:
            frame.absorb(own)
            return True
        frame.examined |= own.examined
        frame.hits |= own.hits
        return self.ask_settling_fact(current)

    def ask_settling_fact(self, current: Mapping[str, Any]) -> bool:
        """Ask for the unanswered fact about this member that the row's rule itself says would settle it.

        When the branches the return could have reached name several, the row doesn't say which one it was.
        """
        assert self.roster_members is not None
        keys = str(current.get("symbol") or "").rpartition("|")[2]
        members = self.roster_members
        named = {
            name for rule in self.members_by_id.get(str(current.get("artifact_id")), ())
            for name in _settling_facts(rule.get("value"), lambda fact, key: members.shares_key(fact, key, keys))
        }
        if len(named) != 1 or "=" not in keys or self.roster_members.label(keys) is None:
            return False
        [name] = named
        if (name not in self.input_questions or not self.roster_members.keyed_on_member(name, keys)
                or self.roster_members.on_record(f"{name}|{keys}")):
            return False
        self.frames[-1].member_facts.add((name, keys))
        return True

    def reach_member_row(self, current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        """One of a member's own blocked rows, recorded under ``<symbol>|<subject fact id>``."""
        assert self.roster_members is not None
        missing = current.get("missing")
        keys = str(current.get("symbol") or "").rpartition("|")[2]
        label = self.roster_members.label(keys) if "=" in keys else None
        if not isinstance(missing, list) or not missing or label is None:
            return False
        frame = self.frames[-1]
        for entry in missing:
            key = str(entry)
            frame.examined.add(key)
            if key in seen:
                frame.hits.add(key)
                continue
            if self.asked_through_child(current, key) or self.left_to_node(current, key) or self.explain(current, key):
                continue
            if self.settled_by_node(current, key):
                continue
            subjects = self.roster_members.subjects(key)
            if subjects:
                own = [r for subject in subjects for r in self.by_symbol.get(f"{key}|{subject}|{keys}", [])]
                blocked = [r for r in own if r.get("disposition") == "blocked"]
                if blocked:
                    if not all(self.walk_member(r, seen | {key}) for r in blocked):
                        return False
                    continue
                # No row of the member's own: the one subject fact it needs is absent.
                if (own or len(subjects) != 1 or current.get("code") != "DEPENDENCY_ABSENT"
                        or subjects[0] not in self.input_questions
                        or not self.roster_members.keyed_on_member(subjects[0], keys)):
                    return False
                frame.member_facts.add((subjects[0], keys))
                continue
            blocked = [r for r in self.by_symbol.get(key, []) if r.get("disposition") == "blocked"]
            if blocked:
                if not all(self.reach(r, seen | {key}) for r in blocked):
                    return False
                continue
            # A rule may name a recorded answer that rules this person out, too.
            if current.get("code") not in ("DEPENDENCY_ABSENT", "DEPENDENCY_INVALID") or key not in self.input_questions:
                return False
            if self.roster_members.keyed_on_member(key, keys):
                frame.member_facts.add((key, keys))
            else:
                frame.facts.add(key)
                if self.statement_questions is not None and self.statement_questions.applies(key):
                    frame.unattributed.add(key)
        return True

    def reach(self, current: Mapping[str, Any], seen: frozenset[str]) -> bool:
        if self.later_any_arm_refs:
            return self.walk_mixed(current, seen)
        return self.walk_plain(current, seen)
