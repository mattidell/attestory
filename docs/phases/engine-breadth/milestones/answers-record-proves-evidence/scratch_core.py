"""Scratch successor core for answers-record-proves P0. Evidence only.

Nothing under packages/ is written. ``build(directory)`` copies the committed
content and release trees into ``directory``, writes the successor rules
there, picks the next unused package, registry and release versions at run
time, builds the successor with ``tools/package_successor.py`` and writes
``core.json`` (the shape ``tools/recorded_replay.resolve_core`` reads) and
``base.json`` (v110 from the same copied tree).

    PYTHONPATH=. python3 <this file> <empty scratch directory outside the repo> [effective|effective-closed|answer-blind|shadow]

Design "effective" (see p0.md): one effective-answer rule per answer. Its
one selection path is active when the person's answer is a current source
(``source_nonempty`` reads presence, raises on nothing) and copies the
answer. Its default runs only when the answer is absent: the record's proof,
or a ``block`` naming the answer (ADR 0086) so the question is still asked.
The proof reads a presence helper, a one-path selection over the record's
rows that needs no closure. "effective-closed" is the same with the proof
read from the closed family (subtotal or count) instead of a helper.
Each consumer becomes a successor that reads the effective answer where it
read the answer; line 12e is copied from v3, so its contradiction check
returns. The effective rules are written beside this file under ``rules/``.

Design "shadow" is a control: a rule publishing the answer's own symbol, left
to the runner's bound-symbol check. It does not run (p0.md, "Shadowing").

Synthetic demo.* data only.
"""
from __future__ import annotations

import contextlib
import copy
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Iterator

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools.package_successor import generate_to_directory  # noqa: E402

P = "tax.us.2025."
PKG = P + "package.core-calculations"
CONTENT = REPO / "packages/content/tax/2025"
RELEASES = REPO / "packages/sample_data/student_loan_worksheet_integration/publication_surface/releases"
RELEASE_STEM = "demo.release.sli-worksheet-integration.2025"
BASE = ("v110", "v108", "v108")  # package, registry, release

INT = P + "line2a-scope.no-f1099int-tax-exempt"
OD = P + "ctc.no-other-dependent"
SCOPE = P + "f1098-scope.no-mortgage-statement"
BOX8 = P + "f1099int.box8-tax-exempt-interest"
B8 = P + "f1099int.b8"
F1098_BOX1 = P + "f1098.box1-mortgage-interest"
F1098 = P + "f1098"
CHILD_BOX = P + "odc.child.other-dependent-box"
REL_BOX = P + "odc.dependent.other-dependent-box"
SCOPE_BLOCK = {"tax_year": 2025, "jurisdiction": "US-federal", "family": "individual-income-tax"}
NOTE = "Scratch evidence for answers-record-proves P0. Not a citizen."

DERIVATIONS = {
    INT: P + "rule.line2a-scope.f1099int-tax-exempt-recorded",
    OD: P + "rule.ctc.other-dependent-marked",
    SCOPE: P + "rule.f1098-scope.statement-recorded",
}
# The effective answer each consumer reads instead of the person's answer.
EFFECTIVE = {
    INT: P + "line2a-scope.f1099int-tax-exempt-effective",
    OD: P + "ctc.other-dependent-effective",
    SCOPE: P + "f1098-scope.mortgage-statement-effective",
}
EFFECTIVE_RULES = {fact: P + "rule." + name[len(P):] for fact, name in EFFECTIVE.items()}
BOX8_SUBTOTAL = P + "interest.b8-tax-exempt-subtotal"
CHILD_ROSTER = P + "odc.child-roster"
REL_ROSTER = P + "odc.relative-roster"
LINE12E = P + "rule.form1040-line12e"
# (consumer id, file it is copied from, predecessor version, successor version, answer it reads)
CONSUMERS = (
    (P + "rule.form1040-line2a", "rule.form1040-line2a.v4.json", "v4", "v5", INT),
    (LINE12E, "rule.form1040-line12e.v3.json", "v4", "v5", SCOPE),
    (P + "rule.ctc-sch8812-line-6", "rule.ctc-sch8812-line-6.v2.json", "v2", "v3", OD),
    (P + "rule.odc-dependent-present", "rule.odc-dependent-present.json", "v1", "v2", OD),
    (P + "rule.odc-child-marked-conflict", "rule.odc-child-marked-conflict.json", "v1", "v2", OD),
    (P + "rule.odc-relative-marked-conflict", "rule.odc-relative-marked-conflict.json", "v1", "v2", OD),
)


def _pin(fact: str) -> dict[str, str]:
    return {"id": fact, "version": "v1"}


def _input_pin(name: str) -> dict[str, str]:
    return {"id": name, "origin": "assertion", "role": "input", "version": "v1"}


def _cat(fact: str, value: str) -> dict[str, Any]:
    return {"op": "category_literal", "fact_type": _pin(fact), "value": value}


def _ref(name: str) -> dict[str, Any]:
    return {"op": "ref", "name": name}


def _count_gt0(member: str, family: str) -> dict[str, Any]:
    return {"op": "compare", "cmp": "gt", "left": {"op": "count", "name": member, "source_set": family}, "right": 0}


def _ask(fact: str) -> dict[str, Any]:
    # ADR 0086: the block names the answer, so the question walk asks it.
    return {"op": "block", "code": "DEPENDENCY_ABSENT", "missing": [fact]}


# ---- design "effective": an effective-answer rule per answer --------------------


# A fact type no act writes (the roster rules' inert path uses it). The
# answer-blind control points the answered path at it, so it never runs.
INERT = P + "odc.child.inert-path-unwritten"


def _effective(fact: str, answered_value: Any, default: dict[str, Any], notes: str,
               activity_fact: str | None = None) -> dict[str, Any]:
    """Selection on the answer's presence. Answered: the answer. Unanswered: the proof, or ask."""
    path = {
        "id": "answered",
        "activity": {"kind": "source_nonempty", "member_fact_types": [_pin(activity_fact or fact)]},
        "reads_subject_results": [], "requires": [fact], "pins": [_input_pin(fact)],
        "when": True, "value": answered_value,
    }
    return {
        "schema": "rule-artifact.v17", "id": EFFECTIVE_RULES[fact], "version": "v1", "scope": dict(SCOPE_BLOCK),
        "role": "computation", "requires": [], "pins": [], "when": True,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []}, "citations": [],
        "publishes": EFFECTIVE[fact], "notes": NOTE + " " + notes,
        "selection": {
            "mode": "exclusive_presence", "conflict": "refuse", "paths": [path], "default": default,
            "refusal": {"code": "DEPENDENCY_INVALID", "missing": [EFFECTIVE_RULES[fact] + ".conflict"], "pins": []},
        },
    }


def _categorical_answer(fact: str) -> dict[str, Any]:
    # Typed as the answer's own fact type, so every consumer's comparison is unchanged.
    return {"op": "choose",
            "when": {"op": "categorical_compare", "cmp": "eq", "left": _ref(fact), "right": _cat(fact, "yes")},
            "then": _cat(fact, "yes"), "else": _cat(fact, "no")}


# A current row of the record, read without closure: presence only. Each
# helper publishes the recorded amount (box 8) or 1 for a current row, and 0
# when no current row exists. The 0 is never an answer: it only sends the
# effective answer to the question.
RECORDED = {
    INT: P + "f1099int.b8-recorded-amount",
    OD: P + "odc.other-dependent-marked-rows",
    SCOPE: P + "f1098.statement-recorded-rows",
}


def _recorded(fact: str, activity: dict[str, Any], value: Any, notes: str) -> dict[str, Any]:
    symbol = RECORDED[fact]
    path = {"id": "recorded", "activity": activity, "reads_subject_results": [], "requires": [], "pins": [],
            "when": True, "value": value}
    default = {"id": "neither", "reads_subject_results": [], "requires": [], "pins": [], "when": True, "value": 0}
    return {
        "schema": "rule-artifact.v16", "id": P + "rule." + symbol[len(P):], "version": "v1", "scope": dict(SCOPE_BLOCK),
        "role": "computation", "requires": [], "pins": [], "when": True,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []}, "citations": [],
        "publishes": symbol, "notes": NOTE + " " + notes,
        "selection": {"mode": "exclusive_presence", "conflict": "refuse", "paths": [path], "default": default,
                      "refusal": {"code": "DEPENDENCY_INVALID", "missing": [symbol + ".conflict"], "pins": []}},
    }


def recorded_rules() -> list[tuple[str, dict[str, Any]]]:
    return [
        ("rule.f1099int.b8-recorded-amount.json", _recorded(
            INT, {"kind": "source_nonempty", "source_family": _pin(B8), "member_fact_types": [_pin(BOX8)]},
            {"op": "add", "args": [{"op": "collect", "name": BOX8, "source_set": B8}]},
            "The sum of current Form 1099-INT box 8 members, read without closure (ADR 0085); 0 with none. "
            "Presence evidence only; line 2a's amount still reads the closed subtotal.")),
        ("rule.odc.other-dependent-marked-rows.json", _recorded(
            OD, {"kind": "source_nonempty", "member_fact_types": [_pin(CHILD_BOX), _pin(REL_BOX)]}, 1,
            "1 when a current other-dependent box is on either roster (the conflict rules' marked activity), "
            "else 0. Presence evidence only; the counts still need the rosters closed.")),
        ("rule.f1098.statement-recorded-rows.json", _recorded(
            SCOPE, {"kind": "source_nonempty", "source_family": _pin(F1098), "member_fact_types": [_pin(F1098_BOX1)]}, 1,
            "1 when a current Form 1098 box 1 member exists, else 0. Presence evidence only.")),
    ]


def _presence_default(fact: str, proved: Any) -> dict[str, Any]:
    symbol = RECORDED[fact]
    return {
        "id": "neither", "reads_subject_results": [], "requires": [symbol], "pins": [_input_pin(symbol)],
        "when": True,
        "value": {"op": "choose", "when": {"op": "compare", "cmp": "gt", "left": _ref(symbol), "right": 0},
                  "then": proved, "else": _ask(fact)},
    }


def _closed_default(fact: str, proved: Any) -> dict[str, Any]:
    if fact == INT:
        when: Any = {"op": "compare", "cmp": "gt", "left": _ref(BOX8_SUBTOTAL), "right": 0}
        requires = [BOX8_SUBTOTAL]
    elif fact == OD:
        when = {"op": "any", "args": [_count_gt0(CHILD_BOX, CHILD_ROSTER), _count_gt0(REL_BOX, REL_ROSTER)]}
        requires = []
    else:
        when = _count_gt0(F1098_BOX1, F1098)
        requires = []
    return {"id": "neither", "reads_subject_results": [], "requires": requires,
            "pins": [_input_pin(name) for name in requires], "when": True,
            "value": {"op": "choose", "when": when, "then": proved, "else": _ask(fact)}}


PROVED = {INT: _cat(INT, "no"), OD: _cat(OD, "no"), SCOPE: False}
ANSWERED = {INT: _categorical_answer(INT), OD: _categorical_answer(OD), SCOPE: _ref(SCOPE)}
EFFECTIVE_NOTES = {
    INT: "Form 1099-INT box 8 tax-exempt interest: the question's yes records no",
    OD: "an other dependent: the question's yes records no",
    SCOPE: "a Form 1098 statement: the fact records false",
}


def effective_rule(fact: str, proof: str, answer_blind: bool = False) -> dict[str, Any]:
    default = (_presence_default if proof == "presence" else _closed_default)(fact, PROVED[fact])
    basis = ("a current row of the record (no closure)" if proof == "presence"
             else "the record's closed family")
    return _effective(fact, ANSWERED[fact], default,
                      f"The filer's answer when one is current. Otherwise {basis} proves "
                      f"{EFFECTIVE_NOTES[fact]}; when it proves nothing the block names the answer and the "
                      "question is asked. Never derives an absence.",
                      activity_fact=INERT if answer_blind else None)


def _reads_effective(node: Any, fact: str) -> Any:
    if isinstance(node, list):
        return [_reads_effective(item, fact) for item in node]
    if not isinstance(node, dict):
        return node
    out = {key: _reads_effective(value, fact) for key, value in node.items()}
    if out.get("op") == "ref" and out.get("name") == fact:
        out["name"] = EFFECTIVE[fact]
    return out


def consumer(content: Path, filename: str, version: str, fact: str) -> dict[str, Any]:
    """The consumer at a new version, reading the effective answer where it read the answer.

    Only ``ref`` names, ``requires``, pins and ``blocked.missing`` change; a
    category literal keeps the answer's fact type, which the effective answer
    carries. Line 12e is copied from v3, so its contradiction check returns.
    """
    rule = json.loads((content / filename).read_text(encoding="utf-8"))
    swap = lambda names: [EFFECTIVE[fact] if name == fact else name for name in names]  # noqa: E731
    for holder in [rule, *(rule.get("selection", {}).get("paths", [])), rule.get("selection", {}).get("default")]:
        if not isinstance(holder, dict):
            continue
        holder["requires"] = swap(holder.get("requires", []))
        holder["pins"] = [dict(pin, id=EFFECTIVE[fact]) if pin.get("id") == fact else pin for pin in holder.get("pins", [])]
        for key in ("when", "value"):
            if key in holder:
                holder[key] = _reads_effective(holder[key], fact)
    if isinstance(rule.get("blocked", {}).get("missing"), list):
        rule["blocked"]["missing"] = swap(rule["blocked"]["missing"])
    rule["version"] = version
    rule["notes"] = (NOTE + f" The predecessor's expression, reading {EFFECTIVE[fact]} where it read {fact}.")
    return rule


# ---- design "shadow" (control): the derivation publishes the answer's own symbol --


def _neither() -> dict[str, Any]:
    return {"id": "neither", "reads_subject_results": [], "requires": [], "pins": [], "when": False, "value": None}


def _shadow(rule_id: str, publishes: str, path: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "rule-artifact.v16", "id": rule_id, "version": "v1", "scope": dict(SCOPE_BLOCK),
        "role": "computation", "requires": [], "pins": [], "when": True,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []}, "citations": [],
        "publishes": publishes, "notes": NOTE + " Control: publishes the answer's own symbol.",
        "selection": {"mode": "exclusive_presence", "conflict": "refuse", "paths": [path], "default": _neither(),
                      "refusal": {"code": "DEPENDENCY_INVALID", "missing": [path["id"] + "-conflict"], "pins": []}},
    }


def shadow_rules() -> list[tuple[str, dict[str, Any]]]:
    total = {"op": "add", "args": [{"op": "collect", "name": BOX8, "source_set": B8}]}
    common = {"reads_subject_results": [], "requires": [], "pins": []}
    return [
        ("rule.line2a-scope.f1099int-tax-exempt-recorded.json", _shadow(DERIVATIONS[INT], INT, {
            "id": "recorded", **common,
            "activity": {"kind": "source_nonempty", "source_family": _pin(B8), "member_fact_types": [_pin(BOX8)]},
            "when": {"op": "compare", "cmp": "gt", "left": total, "right": 0}, "value": _cat(INT, "no")})),
        ("rule.ctc.other-dependent-marked.json", _shadow(DERIVATIONS[OD], OD, {
            "id": "marked", **common,
            "activity": {"kind": "source_nonempty", "member_fact_types": [_pin(CHILD_BOX), _pin(REL_BOX)]},
            "when": True, "value": _cat(OD, "no")})),
    ]


@contextlib.contextmanager
def scratch_loader(version: str) -> Iterator[None]:
    """For one run on the scratch core, the exact-v110 loader entry the sale-only core has.

    ``recorded_replay`` already copies the companion declaration and the
    covered-flag map (``loader_from``). The retired sale companions are keyed
    to v110 exactly, so the scratch core gets the same set here.
    """
    from packages.derivation import live
    from packages.tax import loader
    original = live.retired_sale_companions

    def retired(package_id: str, package_version: str) -> frozenset[str]:
        if (package_id, package_version) == (PKG, version):
            return loader.retired_sale_companions(PKG, BASE[0])
        return original(package_id, package_version)

    live.retired_sale_companions = retired  # type: ignore[assignment]
    try:
        yield
    finally:
        live.retired_sale_companions = original  # type: ignore[assignment]


def _highest(directory: Path, pattern: str) -> int:
    found = [int(m.group(1)) for p in directory.iterdir() if (m := re.fullmatch(pattern, p.name))]
    return max(found)


def next_versions(content: Path = CONTENT, releases: Path = RELEASES) -> tuple[str, str, str]:
    package = _highest(content, r"package\.core-calculations\.v(\d+)\.json") + 1
    registry = _highest(content, r"published-packages\.v(\d+)\.json") + 1
    release = _highest(releases, re.escape(RELEASE_STEM) + r"\.v(\d+)\.json") + 1
    return f"v{package}", f"v{registry}", f"v{release}"


DESIGNS = ("effective", "effective-closed", "answer-blind", "shadow")


def rules(content: Path, design: str = "effective") -> list[tuple[str, dict[str, Any]]]:
    """``effective``: presence proof. ``effective-closed``: closed-family proof.

    Controls: ``answer-blind`` is ``effective`` with the answered path never
    active, so a recorded answer is ignored; ``shadow`` publishes the answer's
    own symbol.
    """
    if design not in DESIGNS:
        raise SystemExit(f"unknown design {design!r}")
    if design == "shadow":
        return shadow_rules()
    proof = "closed" if design == "effective-closed" else "presence"
    out = recorded_rules() if proof == "presence" else []
    for fact in (INT, OD, SCOPE):
        out.append((f"rule.{EFFECTIVE[fact][len(P):]}.json",
                    effective_rule(fact, proof, answer_blind=design == "answer-blind")))
    for rule_id, source, _old, new, fact in CONSUMERS:
        out.append((f"{rule_id[len(P):]}.{new}.json", consumer(content, source, new, fact)))
    return out


def _member(package: dict[str, Any], rule_id: str, version: str) -> dict[str, Any]:
    hits = [m for m in package["members"] if m.get("id") == rule_id and m.get("version") == version]
    if len(hits) != 1:
        raise SystemExit(f"member {rule_id}@{version}: {len(hits)}")
    return hits[0]


def build(scratch: Path, *, design: str = "effective", record: bool = True) -> dict[str, Any]:
    """Build the successor in ``scratch``; return the core.json body.

    ``design`` "shadow" builds the control that publishes the answer's own
    symbol. ``record`` copies the rule bodies beside this file.
    """
    content, releases = scratch / "content", scratch / "releases"
    shutil.copytree(CONTENT, content)
    shutil.copytree(RELEASES, releases)
    package_v, registry_v, release_v = next_versions(content, releases)
    package = json.loads((content / f"package.core-calculations.{BASE[0]}.json").read_text(encoding="utf-8"))
    edits: list[dict[str, Any]] = []
    entrypoints: list[dict[str, Any]] = []
    predecessors = {rule_id: old for rule_id, _source, old, _new, _fact in CONSUMERS}
    for filename, rule in rules(content, design):
        text = json.dumps(rule, indent=2) + "\n"
        (content / filename).write_text(text, encoding="utf-8")
        if record:
            (HERE / "rules" / filename).parent.mkdir(exist_ok=True)
            (HERE / "rules" / filename).write_text(text, encoding="utf-8")
        new = {"id": rule["id"], "role": "computation", "schema": rule["schema"], "version": rule["version"]}
        if rule["id"] in predecessors:
            old = _member(package, rule["id"], predecessors[rule["id"]])
            edits.append({"op": "replace", "old": copy.deepcopy(old), "new": new})
            old_entry = {"id": rule["id"], "version": predecessors[rule["id"]]}
            if old_entry in package.get("entrypoints", []):
                entrypoints.append({"op": "replace", "old": old_entry, "new": {"id": rule["id"], "version": rule["version"]}})
        else:
            edits.append({"op": "add", "new": new})
    changes = {
        "package_version": package_v, "release_version": release_v, "members": edits, "entrypoints": entrypoints,
    }
    (scratch / "changes.json").write_text(json.dumps(changes, indent=2) + "\n", encoding="utf-8")
    report = generate_to_directory(
        content / f"package.core-calculations.{BASE[0]}.json",
        content / f"published-packages.{BASE[1]}.json",
        releases / f"{RELEASE_STEM}.{BASE[2]}.json",
        content, scratch / "changes.json", scratch / "out")
    for name, folder, target in (
        ("package.json", content, f"package.core-calculations.{package_v}.json"),
        ("registry.json", content, f"published-packages.{registry_v}.json"),
        ("release.json", releases, f"{RELEASE_STEM}.{release_v}.json"),
    ):
        shutil.copy(scratch / "out" / name, folder / target)
    core = {
        "version": package_v, "registry": registry_v, "release_version": release_v,
        "content": str(content), "releases": str(releases), "loader_from": BASE[0],
        "inherited_inconsistencies": [list(item) for item in report.get("inherited_inconsistencies", ())],
    }
    (scratch / "core.json").write_text(json.dumps(core, indent=1) + "\n", encoding="utf-8")
    # The predecessor, read from the same copied tree.
    base = {"version": BASE[0], "registry": BASE[1], "release_version": BASE[2],
            "content": str(content), "releases": str(releases)}
    (scratch / "base.json").write_text(json.dumps(base, indent=1) + "\n", encoding="utf-8")
    return core


if __name__ == "__main__":
    design = sys.argv[2] if len(sys.argv) > 2 else "effective"
    target = Path(sys.argv[1])
    if target.exists() and any(target.iterdir()):
        raise SystemExit("scratch directory must be empty")
    target.mkdir(parents=True, exist_ok=True)
    built = build(target, design=design, record=design == "effective")
    print(json.dumps({k: built[k] for k in ("version", "registry", "release_version", "inherited_inconsistencies")}))
