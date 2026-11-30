"""List every v114 pair of return-level answers whose subjects overlap.

Run from the repository root:  PYTHONPATH=. python3 <this file>

Scope: adopted facts keyed only by tax year with a yes/no or boolean value,
each with its adopted question sentence (if any), title and adopted readers.
Facts no adopted rule reads are listed separately and left out.
A pair is reported when both facts mention one subject term below in their
question or title. Facts sharing one question sentence form one node (the projection shows the
sentence once and the answer records each member), so a pair is between two
sentences, or a sentence and a fact asked by title only. For each pair
the output names the rules that read both facts (co-readers) and each fact's
own readers, so a reviewer can confirm whether one return can be asked both.
The classification of each pair is in p0.md; this scan only finds candidates.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
import json
from pathlib import Path
import re

from tools.recorded_replay import resolve_core
from tools.required_versus_read import index_content

P = "tax.us.2025."
# Subject terms that name one circumstance two questions could both cover.
TERMS = {
    "schedule-1-line-24z": r"24z",
    "ira-deduction": r"\bIRA\b",
    "schedule-2-line-17": r"schedule 2|line 17\b",
    "form-4972": r"4972|lump-sum distribution",
    "amt-form-6251": r"6251|alternative minimum",
    "form-2555": r"2555|foreign earned income",
    "form-4563-puerto-rico": r"4563|puerto rico|samoa",
    "ssn-or-tin": r"social security number|\bSSN\b|\bITIN\b|taxpayer identification",
    "age-65": r"January 2, 1961|age 65|65th birthday",
    "claimed-as-dependent": r"claim(?:ing)? you|claimed as a dependent|claimable",
    "qualifying-child-of-another": r"qualifying child of (?:another|any)",
    "state-refund": r"state or local income tax|refund, credit or offset",
    "pension-line-5b": r"pension|annuity|line 5b",
}


def nodes(value):
    yield value
    if isinstance(value, list):
        for child in value:
            yield from nodes(child)
    elif isinstance(value, dict):
        for child in value.values():
            yield from nodes(child)


def scan(core_version: str = "v114") -> dict:
    core = resolve_core(core_version)
    package = json.loads(core.package_path.read_bytes())
    index = index_content(core.content)
    adopted = [index[(member["id"], member["version"])] for member in package["members"]]
    facts, sentence, readers = {}, {}, defaultdict(set)
    for path, body in adopted:
        schema = body["schema"]
        if schema.startswith("bundle."):
            for fact in body["fact_types"]:
                keys = [key["name"] for key in fact["identity_keys"]]
                value = fact["value_schema"]
                if keys == ["tax-year"] and (value.get("type") == "boolean" or value.get("enum") in (["yes", "no"],)):
                    facts[fact["id"]] = fact["title"]
        elif schema.startswith("input-question."):
            sentence[body["fact_type"]["id"]] = body["question"]
        elif schema.startswith(("rule-artifact.", "attachment-rule.")):
            for item in nodes({key: value for key, value in body.items() if key not in {"notes", "citations"}}):
                if isinstance(item, str) and item.startswith(P):
                    readers[item].add(body["id"].removeprefix(P + "rule."))
    # A fact no adopted rule reads is history (an older core's vocabulary), not a v114 question.
    unread = sorted(fact.removeprefix(P) for fact in facts if not readers[fact])
    facts = {fact: title for fact, title in facts.items() if readers[fact]}
    # One node per question sentence (its member facts answer it together), and
    # one node per fact asked without a question citizen (its title is all it has).
    groups = defaultdict(list)
    for fact in facts:
        groups[sentence.get(fact) or "untitled question: " + fact.removeprefix(P)].append(fact)
    node = {members[0] if len(members) == 1 else "group: " + " + ".join(sorted(m.removeprefix(P) for m in members)):
            sorted(members) for members in groups.values()}
    text = {name: " ".join([sentence.get(members[0], ""), *(facts[m] for m in members)])
            for name, members in node.items()}
    by_term = {term: sorted(name for name in node if re.search(pattern, text[name], re.IGNORECASE))
               for term, pattern in TERMS.items()}
    pairs = {}
    for term, names in by_term.items():
        for left, right in combinations(names, 2):
            reads = [set().union(*(readers[m] for m in node[name])) for name in (left, right)]
            key = f"{left.removeprefix(P)} | {right.removeprefix(P)}"
            entry = pairs.setdefault(key, {"terms": [], "co_readers": sorted(reads[0] & reads[1]),
                                           "asked": [node[left][0] in sentence, node[right][0] in sentence]})
            entry["terms"].append(term)
    return {
        "core": core_version,
        "facts": len(facts),
        "unread_facts": unread,
        "questions": sum(fact in facts for fact in sentence),
        "by_term": {term: [name.removeprefix(P) for name in names] for term, names in by_term.items()},
        "grouped_sentences": {question: sorted(fact.removeprefix(P) for fact in members)
                              for question, members in groups.items() if len(members) > 1},
        "pairs": dict(sorted(pairs.items())),
    }


if __name__ == "__main__":
    result = scan()
    print(json.dumps(result, indent=2, sort_keys=True))
    print(len(result["pairs"]), "candidate pairs;", sum(bool(pair["co_readers"]) for pair in result["pairs"].values()),
          "with a co-reader", flush=True)
