"""Print the adopted v113 facts, questions, readers and comparison leads."""

from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path

from tools.recorded_replay import resolve_core
from tools.required_versus_read import index_content


def nodes(value):
    yield value
    if isinstance(value, list):
        for child in value:
            yield from nodes(child)
    if isinstance(value, dict):
        for child in value.values():
            yield from nodes(child)


def pointer(value):
    return value["id"], value["version"]


def shape(fact):
    keys = tuple(item["name"] for item in fact["identity_keys"])
    schema = fact["value_schema"]
    return keys, schema.get("type"), tuple(sorted(schema.get("properties", {})))


def scan():
    core = resolve_core("v113")
    package = json.loads(core.package_path.read_bytes())
    index = index_content(core.content)
    adopted = [index[pointer(member)] for member in package["members"]]
    facts, questions, readers, groups, comparisons = {}, {}, defaultdict(set), defaultdict(list), []
    for path, body in adopted:
        label = Path(path).relative_to(core.content).as_posix()
        schema = body["schema"]
        if schema.startswith("bundle."):
            facts.update({pointer(fact): (label, fact) for fact in body["fact_types"]})
        if schema.startswith("input-question."):
            questions[body["id"]] = (label, pointer(body["fact_type"]), body.get("field"), body["question"])
            groups[" ".join(body["question"].casefold().split())].append(body["id"])
        if schema.startswith(("rule-artifact.", "attachment-rule.", "source-family.",
                              "source-closure-mapping.", "checked-conclusion-binding.")):
            for item in nodes(body):
                if isinstance(item, str):
                    readers[item].add(label)
                if isinstance(item, dict) and item.get("op") in {"compare", "categorical_compare", "date_compare"}:
                    sides = [sorted({inner["name"] for inner in nodes(item[side])
                                     if isinstance(inner, dict) and inner.get("op") == "ref"})
                             for side in ("left", "right") if side in item]
                    if len(sides) == 2 and all(sides):
                        comparisons.append((label, item.get("cmp"), sides))
    published = defaultdict(list)
    for label, body in adopted:
        if isinstance(body.get("publishes"), str):
            published[body["publishes"]].append(Path(label).name)
    return {
        "members": dict(Counter(body["schema"] for _, body in adopted)),
        "facts": [{"id": ident, "version": ver, "bundle": bundle, "shape": shape(fact),
                   "title": fact["title"], "readers": sorted(readers[ident]),
                   "producers": sorted(published[ident])}
                  for (ident, ver), (bundle, fact) in sorted(facts.items())],
        "questions": {ident: [*row, sorted(readers[row[1][0]])] for ident, row in sorted(questions.items())},
        "repeated_copy": [sorted(group) for group in groups.values() if len(group) > 1],
        "cross_reference_comparisons": comparisons,
    }


if __name__ == "__main__":
    print(json.dumps(scan(), indent=2, sort_keys=True))
