"""Plain titles, citation labels, and dependent tie-breaker decision labels."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _statement_label,
)
from packages.derivation.presentation.walk import _evidence_label
from packages.kernel.facts import Fact, facts_of
from packages.kernel.findings import FindingState

# A fact-type title is often a component tag, a citation, and then the
# sentence that names the declaration, followed by author notes. The button
# keeps that naming sentence: words the title already carries. An author note
# is cut only at a sentence boundary or at a clause introducer (a citation
# parenthetical, ": keyed by", " - value domain"), so the label never stops
# on a function word or an open parenthesis.
_AUTHOR_NOTE = re.compile(
    r"""
    (?ix)
    (?<![A-Za-z0-9]) ADR (?: - \s* | \s+ ) \d
    | \b (?: tax\.us | demo ) \. [A-Za-z0-9]
    | \b keyed \s+ (?: by | on ) \b
    | \b (?: value | categorical ) \s+ domain \b
    | \b domain \s* \{
    | \b successor \s+ (?: to | of ) \b
    | \b contributed \s+ categorical \b
    | \b presence-before-value \b
    | \b free \s+ supersession \b
    | \b never \s+ (?: a \s+ )? boolean \b
    | \b never \s+ proves \b
    | \b milestone \s+ plan \b
    | \b fact \s+ type \b
    | \b guard_inapplicable \b
    | \b conditional_dependency (?: _ [A-Za-z0-9]+ )? (?! [A-Za-z0-9] )
    """,
    re.VERBOSE,
)

# Clause introducers. Matching inside a sentence is safe: the words to the
# left are the name, and the introducer is not a function word the name needs.
_SAFE_NOTE_CUT = re.compile(
    r"""
    (?ix)
    \s* \( \s* (?: see \s+ )? ADR (?: - \s* | \s+ ) \d
    | : \s* keyed \s+ (?: by | on ) \b
    | [;,] \s* keyed \s+ (?: by | on ) \b
    | \b keyed \s+ (?: by | on ) \b
    | \b successor \s+ (?: to | of ) \b
    | \s - \s+ (?: value | categorical ) \s+ domain \b
    | (?<![A-Za-z0-9]) ADR (?: - \s* | \s+ ) \d
    | \b (?: tax\.us | demo ) \. [A-Za-z0-9]
    """,
    re.VERBOSE,
)

# "{tag} (ADR-…): {body}". The tag is a component label; the body is the
# declaration when it opens as one. Decided by this shape, not by title list.
_TAG_THEN_CITATION = re.compile(
    r"""
    (?ix)
    ^ (?P<tag> [^(]+? ) \s+ \( \s* ADR (?: - \s* | \s+ ) \d [^)]* \) \s* : \s* (?P<body> \S .* ) $
    """,
    re.VERBOSE | re.DOTALL,
)

_FUNCTION_WORD_END = re.compile(
    r"""
    (?ix)
    (?:
        \b (?:
            a | an | the | of | to | and | or | by | from | with | into | see | uses | whose | that
        )
        | \(
    ) \s* $
    """,
    re.VERBOSE,
)


def _split_sentences(text: str) -> list[str]:
    """Split on .?! only outside parentheses and quotes."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote = False
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            quote = not quote
            buf.append(char)
            index += 1
            continue
        if not quote:
            if char == "(":
                depth += 1
            elif char == ")" and depth:
                depth -= 1
        nxt = text[index + 1 :] if index + 1 < len(text) else ""
        nxt_stripped = nxt.lstrip()
        # A sentence continues through "Pub. 970" and "U.S. citizen". A new
        # sentence in these titles starts with a capital letter.
        starts_sentence = bool(nxt_stripped) and (
            nxt_stripped[0].isupper()
            or nxt_stripped[0] in "\"("
            or _AUTHOR_NOTE.match(nxt_stripped) is not None
        )
        if (
            not quote
            and depth == 0
            and char in ".!?"
            and nxt[:1].isspace()
            and starts_sentence
        ):
            buf.append(char)
            sentence = "".join(buf).strip()
            if sentence:
                parts.append(sentence)
            buf = []
            index += 1
            while index < len(text) and text[index].isspace():
                index += 1
            continue
        buf.append(char)
        index += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _first_sentence(text: str) -> str:
    parts = _split_sentences(text.strip())
    return parts[0] if parts else ""


def _note_cut_start(sentence: str) -> int | None:
    """Index where an author note begins, outside quotes.

    A citation parenthetical that itself carries a note is the start of the
    note, so the cut is the parenthesis and not a token inside it. A note
    token that is already outside parentheses is a cut only there.
    """
    depth = 0
    quote = False
    paren_at: list[int] = []
    earliest: int | None = None

    def consider(index: int) -> None:
        nonlocal earliest
        if earliest is None or index < earliest:
            earliest = index

    index = 0
    while index < len(sentence):
        char = sentence[index]
        if char == '"':
            quote = not quote
            index += 1
            continue
        if quote:
            index += 1
            continue
        if char == "(":
            if depth == 0:
                paren_at.append(index)
            depth += 1
            index += 1
            continue
        if char == ")" and depth:
            depth -= 1
            if depth == 0 and paren_at:
                start = paren_at.pop()
                if _AUTHOR_NOTE.search(sentence[start : index + 1]):
                    consider(start)
            index += 1
            continue
        if depth == 0:
            match = _SAFE_NOTE_CUT.match(sentence, index)
            if match:
                consider(match.start())
                index = match.end()
                continue
        index += 1
    return earliest


_NOTE_STEM = re.compile(r"(?i)^(?:successor|see|keyed|contributed)$")


def _without_dangling_words(text: str) -> str:
    """Drop a cut that stops on a function word, back to the last content word."""
    left = text.strip().rstrip(".;,:").strip()
    while left and _ends_mid_phrase(left):
        shorter = re.sub(r"\s+\S+\s*$", "", left).strip().rstrip(".;,:").strip()
        if shorter == left:
            return ""
        left = shorter
    if _NOTE_STEM.match(left):
        return ""
    return left


def _ends_mid_phrase(text: str) -> bool:
    """A name ends on terminal punctuation, or on a content word. A function word or an open parenthesis is a cut in the middle of the phrase."""
    stripped = text.rstrip()
    if not stripped:
        return True
    if re.search(r"[.?!][\"')\]]*$", stripped):
        return False
    if re.search(r"\([^)]*$", stripped):
        return True
    return _FUNCTION_WORD_END.search(stripped) is not None


def _citation_body_names_the_declaration(body: str) -> bool:
    """The text after '{tag} (ADR-…):' is the declaration, not the author's note."""
    first = _first_sentence(body)
    if not first or _AUTHOR_NOTE.search(first):
        return False
    if re.match(r"(?i)whether\b", first):
        return True
    if re.match(r"No\b", first) and len(first.split()) >= 5:
        return True
    if re.match(
        r"(?i)(?:contributed|successor|domain|keyed|published|true|yes|this|read|identity|decision|absence)\b",
        first,
    ):
        return False
    return bool(re.match(r"[A-Z]", first) and len(first.split()) >= 6)


def _plain_title_clause(title: str) -> str | None:
    """Copy the declaration a fact-type title already names, or nothing.

    When the title is a component tag, a citation parenthetical, and then a
    sentence, the button keeps that sentence and drops the tag, the
    parenthetical, and the notes after it. Any other author note is dropped
    only at a sentence boundary or a clause introducer. A fragment that still
    carries a note, or that stops on a function word, stores no label.
    """
    text = title.strip()
    shaped = _TAG_THEN_CITATION.match(text)
    if shaped and _citation_body_names_the_declaration(shaped.group("body")):
        text = shaped.group("body").strip()
    kept: list[str] = []
    for sentence in _split_sentences(text):
        cut_at = _note_cut_start(sentence)
        if cut_at is not None:
            left = _without_dangling_words(sentence[:cut_at])
            # The note has started, so later sentences are not a separate name.
            if left and _AUTHOR_NOTE.search(left) is None:
                kept.append(left)
            break
        if _AUTHOR_NOTE.search(sentence):
            if kept:
                break
            continue
        piece = sentence.strip()
        if piece:
            kept.append(piece)
    clause = " ".join(kept).strip()
    if not clause or _AUTHOR_NOTE.search(clause) or _ends_mid_phrase(clause):
        return None
    return clause


def _fact_type_title(
    type_id: str,
    state: FindingState,
    members: Sequence[Mapping[str, Any]] | None = None,
) -> str | None:
    declared = state.fact_state.fact_types.get(type_id)
    title = declared.get("title") if isinstance(declared, Mapping) else None
    if isinstance(title, str) and title.strip():
        return title
    for member in members or ():
        if not str(member.get("schema", "")).startswith("bundle."):
            continue
        for fact_type in member.get("fact_types") or ():
            if isinstance(fact_type, Mapping) and fact_type.get("id") == type_id:
                carried = fact_type.get("title")
                if isinstance(carried, str) and carried.strip():
                    return carried
    return None


_DTB_CLEAR_PREFIX = "tax.us.2025.dtb.child.tie-breaker-clear"
_DTB_RULE_ID = "tax.us.2025.rule.dtb-child.tie-breaker-clear"
_DTB_NOT_A_STEP = "tax.us.2025.dtb.child.another-could-claim"
_DTB_CHILD_COUNT_SYMBOL = "tax.us.2025.ctc.sch8812.line-4"
_DTB_FACT_PREFIX = "tax.us.2025.dtb.child."


def _dtb_recorded(answers: Mapping[str, str], short: str) -> str | None:
    value = answers.get(f"{_DTB_FACT_PREFIX}{short}")
    return value if isinstance(value, str) else None


def _dtb_path_key(fact_type: str, answer: str, answers: Mapping[str, str]) -> str:
    """The route on which this fact and answer selected the published 0 or 1.

    A route the adopted value expression does not terminate on is
    ``unrecognized``. The page, not this projection, owns the sentence, and
    an unrecognized route has none.
    """
    filer = _dtb_recorded(answers, "filer-is-parent")
    other = _dtb_recorded(answers, "other-is-parent")
    same_nights = _dtb_recorded(answers, "same-nights")
    will_claim = _dtb_recorded(answers, "other-will-claim")
    fact = fact_type.removeprefix(_DTB_FACT_PREFIX)
    both_parents = filer == "yes" and other == "yes"
    parent_other = filer == "no" and other == "yes"
    neither_parent = filer == "no" and other == "no"

    if fact == "other-is-parent" and answer == "no" and filer == "yes":
        return "only"
    if fact == "more-nights-with-filer" and answer == "yes" and both_parents:
        return "only"
    if fact == "filer-agi-higher" and answer == "yes" and both_parents and same_nights == "yes":
        return "both-parents-equal-nights"
    if fact == "filer-agi-higher" and parent_other and will_claim == "no":
        return "parent-will-not-claim"
    if fact == "filer-agi-higher" and answer == "yes" and neither_parent:
        return "two-nonparents"
    if fact == "other-will-claim" and answer == "yes" and parent_other:
        return "parent-will-claim"
    if fact == "other-will-claim" and answer == "no" and both_parents and same_nights == "yes":
        return "equal-nights"
    if fact == "other-will-claim" and both_parents and same_nights == "no":
        return "fewer-nights"
    if fact == "other-will-claim" and answer == "no" and neither_parent:
        return "two-nonparents"
    if fact == "same-agi" and answer == "no" and both_parents and same_nights == "yes":
        return "both-parents-equal-nights"
    if fact == "same-agi" and answer == "no" and neither_parent:
        return "two-nonparents"
    return "unrecognized"


def _dtb_child_id(symbol: str) -> str | None:
    keyed = symbol.split("|")[-1]
    for part in keyed.split(","):
        name, sep, value = part.partition("=")
        if sep and name == "child" and value:
            return value
    return None


def _dtb_condition_holds(when: Mapping[str, Any], answers: Mapping[str, str]) -> bool | None:
    if when.get("op") != "categorical_compare" or when.get("cmp") != "eq":
        return None
    left = when.get("left")
    right = when.get("right")
    if not isinstance(left, Mapping) or not isinstance(right, Mapping):
        return None
    if left.get("op") != "ref" or right.get("op") != "category_literal":
        return None
    name = left.get("name")
    expected = right.get("value")
    if not isinstance(name, str) or not isinstance(expected, str) or name not in answers:
        return None
    return answers[name] == expected


def _dtb_deciding_fact(expr: Any, answers: Mapping[str, str]) -> tuple[str, int] | None:
    """The fact type whose comparison selected the published 0 or 1, and that number.

    Walks the adopted rule's own ``value`` expression. A terminal selected by
    ``another-could-claim`` is not a tie-breaker step. A block is not a decision.
    """
    if isinstance(expr, bool) or not isinstance(expr, (int, float, Mapping)):
        return None
    if isinstance(expr, (int, float)):
        return ("", int(expr))
    if expr.get("op") == "block":
        return None
    if expr.get("op") != "choose":
        return None
    when = expr.get("when")
    if not isinstance(when, Mapping):
        return None
    holds = _dtb_condition_holds(when, answers)
    if holds is None:
        return None
    left = when.get("left")
    fact = left.get("name") if isinstance(left, Mapping) else None
    if not isinstance(fact, str):
        return None
    chosen = expr.get("then") if holds else expr.get("else")
    inner = _dtb_deciding_fact(chosen, answers)
    if inner is None:
        return None
    inner_fact, number = inner
    return (fact, number) if inner_fact == "" else (inner_fact, number)


def _tie_breaker_decisions(
    *,
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    members: Sequence[Mapping[str, Any]],
) -> list[dict[str, str]]:
    """One deciding key per child a tie-breaker step decided.

    The key is the fact type, the answer, and the route that selected the
    published 0 or 1. The page keeps the sentence for that key. The child
    name is the entity label the workspace recorded. Nothing here is a line
    value, and nothing here is copied from a fact-type title.
    """
    rule = next((member for member in members if member.get("id") == _DTB_RULE_ID), None)
    if not isinstance(rule, Mapping):
        return []
    decisions: list[dict[str, str]] = []
    for finding in publications_by_id.values():
        symbol = finding.get("symbol")
        if not isinstance(symbol, str) or not symbol.startswith(_DTB_CLEAR_PREFIX):
            continue
        answers: dict[str, str] = {}
        for pin in finding.get("pins") or ():
            if not isinstance(pin, Mapping) or pin.get("role") != "input":
                continue
            pin_id = pin.get("id")
            recorded = state.findings.get(pin_id) if isinstance(pin_id, str) else None
            fact_id = recorded.get("fact_id") if isinstance(recorded, Mapping) else None
            value = recorded.get("value") if isinstance(recorded, Mapping) else None
            if not isinstance(fact_id, str) or not isinstance(value, str):
                continue
            fact_type = fact_id.split("|", 1)[0]
            if fact_type.startswith(_DTB_FACT_PREFIX):
                answers[fact_type] = value
        decided = _dtb_deciding_fact(rule.get("value"), answers)
        if decided is None:
            raise PresentationModelError("tie-breaker result has no recorded deciding step")
        fact_type, number = decided
        if fact_type == _DTB_NOT_A_STEP:
            continue
        if number not in (0, 1):
            raise PresentationModelError("tie-breaker result is not a recorded win or loss")
        raw_value = finding.get("value")
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float, str)):
            published: int | None = None
        else:
            try:
                published = int(raw_value)
            except ValueError:
                published = None
        if published != number:
            raise PresentationModelError("tie-breaker sentence disagrees with the published result")
        answer = answers.get(fact_type)
        if not isinstance(answer, str) or not answer:
            raise PresentationModelError("tie-breaker deciding answer is not recorded")
        child_id = _dtb_child_id(symbol)
        lifecycle = state.fact_state.entities.get(child_id) if child_id else None
        label = lifecycle.entity.get("label") if lifecycle is not None else None
        if not isinstance(label, str) or not label:
            raise PresentationModelError("tie-breaker child has no recorded label")
        decisions.append({
            "childLabel": label,
            "factType": fact_type,
            "answer": answer,
            "path": _dtb_path_key(fact_type, answer, answers),
        })
    decisions.sort(key=lambda row: (row["childLabel"], row["factType"], row["answer"], row["path"]))
    return decisions


def _finding_record_label(
    finding_id: str,
    state: FindingState,
    *,
    facts: Mapping[str, Fact] | None = None,
    members: Sequence[Mapping[str, Any]] | None = None,
    citation_names: Mapping[tuple[str, str], str] | None = None,
) -> str | None:
    """Use the record label, or name a title-drawn citation from the package."""
    if finding_id not in state.findings:
        return None
    from packages.tax.f1099k_box4 import BOX4

    fact_id = state.findings[finding_id].get("fact_id")
    if not isinstance(fact_id, str) or not fact_id:
        return None
    fact = None if facts is None else facts.get(fact_id)
    type_id = fact.fact_type_id if fact is not None else fact_id.split("|", 1)[0]
    if type_id == BOX4:
        statement_fact = fact if fact is not None else facts_of(state.fact_state).get(fact_id)
        if statement_fact is not None:
            label = _statement_label(dict(statement_fact.keys), state).get("statement")
            if label is not None:
                return label
    evidence = _evidence_label(finding_id, state)
    if evidence is not None:
        return evidence
    title = _fact_type_title(type_id, state, members)
    if title is None:
        return None
    clause = _plain_title_clause(title)
    if clause is not None and citation_names:
        fact_type: Mapping[str, Any] = state.fact_state.fact_types.get(type_id, {})
        version = fact_type.get("version")
        if isinstance(version, str):
            return citation_names.get((type_id, version), clause)
    return clause


def _label_f1099k_box4_trace(
    graph: dict[str, Any], pin_labels: dict[str, str], state: FindingState,
) -> None:
    """Mark box 4 inputs and qualify colliding statement names with the payer."""
    from packages.tax.f1099k_box4 import BOX4

    sources: dict[str, tuple[str, str]] = {}
    names: Counter[str] = Counter()
    for node in graph["nodes"].values():
        if node["kind"] != "input":
            continue
        finding_id = node["id"]
        finding = state.findings[finding_id]
        if finding["fact_id"].partition("|")[0] != BOX4:
            continue
        if finding_id not in pin_labels:
            continue
        fact = facts_of(state.fact_state).get(finding["fact_id"])
        if fact is None:
            continue
        node["symbol"] = BOX4
        label = _statement_label(dict(fact.keys), state)
        name = label.get("statement")
        if name is None:
            continue
        folded = " ".join(name.split()).casefold()
        names[folded] += 1
        if payer := label.get("lender"):
            sources[finding_id] = (folded, payer)
    for finding_id, (folded, payer) in sources.items():
        if names[folded] > 1:
            pin_labels[finding_id] = f"{pin_labels[finding_id]} ({payer})"


def _citation_site(site_id: str, finding_id: str, version: str, context: str) -> dict[str, Any]:
    return {"siteId": site_id, "pinId": finding_id, "pinVersion": version, "context": context}
