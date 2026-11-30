"""Track 1: write the successor rules and generate core, registry and release from v110.

Run from the repository root, with a new directory outside the repository:

    PYTHONPATH=. python3 docs/phases/engine-breadth/milestones/answers-record-proves-evidence/track1_build.py <new-dir> [--publish]

The rules are P0's ``effective`` design (``scratch_core.py``) with the
foreman's Decision 9: Form 1098's effective answer uses the closed-family
proof (``effective-closed``), so it reads no presence helper and the Form 1098
helper is not built. That leaves two presence helpers (``rule-artifact.v16``),
three effective-answer rules (``rule-artifact.v17``) and six consumer
successors. Notes are product notes, not scratch notes. The next unused
versions are picked at run time. Without ``--publish`` the rules and the three
generated files are written only under <new-dir> (a copied content tree);
``--publish`` writes them into ``packages/``, refusing to overwrite anything,
and writes ``track1-build.json`` here. Synthetic demo.* data only.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from tools.package_successor import generate_to_directory  # noqa: E402

_spec = importlib.util.spec_from_file_location("arp_scratch_core", HERE / "scratch_core.py")
assert _spec is not None and _spec.loader is not None
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)

P = sc.P
INT, OD, SCOPE = sc.INT, sc.OD, sc.SCOPE

HELPER_NOTES = {
    INT: ("Presence evidence for line 2a: the sum of the current Form 1099-INT box 8 members, read "
          "without closure (ADR 0085), and 0 when none is current. Only the line 2a effective answer reads "
          "it; line 2a's amount still reads the closed box 8 subtotal. Its 0 is never an answer."),
    OD: ("Presence evidence for the other-dependent answer: 1 when a current other-dependent box is on the "
         "child or relative roster (the conflict rules' marked activity), else 0. Only the other-dependent "
         "effective answer reads it; the counts still need the rosters closed. Its 0 is never an answer."),
}
EFFECTIVE_NOTES = {
    INT: ("The line 2a tax-exempt interest answer as the consumers read it. When the filer's answer is "
          "current it is the answer and nothing of the record is read. Otherwise current Form 1099-INT box 8 "
          "members summing above 0 prove tax-exempt interest was received (no); when they prove nothing the "
          "block names the answer and the question is asked. Never derives an absence."),
    OD: ("The other-dependent answer as the consumers read it. When the filer's answer is current it is the "
         "answer and nothing of the record is read. Otherwise a current other-dependent box on either roster "
         "proves an other dependent (no); when none is marked the block names the answer and the question is "
         "asked. Never derives an absence."),
    SCOPE: ("The Form 1098 answer as the consumers read it. When the filer's answer is current it is the "
            "answer and nothing of the record is read, so line 12e's contradiction check sees it. Otherwise "
            "a closed Form 1098 family with a box 1 member proves a statement was received (false); a closed "
            "empty family names the answer and the question is asked, and an open family asks only its "
            "completeness. Never derives an absence."),
}
CONSUMER_NOTES = {
    P + "rule.form1040-line2a": "reads the line 2a effective answer where it read the line 2a answer",
    P + "rule.form1040-line12e": ("is the v3 expression reading the Form 1098 effective answer where v3 read "
                                  "the answer, so an answer contradicting a recorded statement blocks "
                                  "F1098_SCOPE_CONTRADICTION again"),
    P + "rule.ctc-sch8812-line-6": "reads the other-dependent effective answer where it read the answer",
    P + "rule.odc-dependent-present": "reads the other-dependent effective answer where it read the answer",
    P + "rule.odc-child-marked-conflict": "reads the other-dependent effective answer where it read the answer",
    P + "rule.odc-relative-marked-conflict": "reads the other-dependent effective answer where it read the answer",
}


def track1_rules(content: Path) -> list[tuple[str, dict[str, Any]]]:
    """The successor's new rule files: (filename, body)."""
    out: list[tuple[str, dict[str, Any]]] = []
    for filename, rule in sc.recorded_rules():
        fact = next(f for f, symbol in sc.RECORDED.items() if symbol == rule["publishes"])
        if fact == SCOPE:
            continue  # Decision 9: the Form 1098 proof reads the closed family, not a helper.
        rule["notes"] = HELPER_NOTES[fact]
        out.append((filename, rule))
    for fact in (INT, OD, SCOPE):
        rule = sc.effective_rule(fact, "closed" if fact == SCOPE else "presence")
        rule["notes"] = EFFECTIVE_NOTES[fact]
        out.append((f"rule.{sc.EFFECTIVE[fact][len(P):]}.json", rule))
    for rule_id, source, _old, new, fact in sc.CONSUMERS:
        rule = sc.consumer(content, source, new, fact)
        original = json.loads((content / source).read_text(encoding="utf-8"))
        rule["notes"] = (original["notes"] + f" {new} (answers-record-proves): the predecessor's expression; it "
                         + CONSUMER_NOTES[rule_id] + ".")
        out.append((f"{rule_id[len(P):]}.{new}.json", rule))
    return out


def changes(package: dict[str, Any], built: list[tuple[str, dict[str, Any]]], package_v: str,
            release_v: str) -> dict[str, Any]:
    edits: list[dict[str, Any]] = []
    entrypoints: list[dict[str, Any]] = []
    predecessors = {rule_id: old for rule_id, _source, old, _new, _fact in sc.CONSUMERS}
    for _filename, rule in built:
        new = {"id": rule["id"], "role": "computation", "schema": rule["schema"], "version": rule["version"]}
        if rule["id"] in predecessors:
            old = sc._member(package, rule["id"], predecessors[rule["id"]])
            edits.append({"op": "replace", "old": copy.deepcopy(old), "new": new})
            old_entry = {"id": rule["id"], "version": predecessors[rule["id"]]}
            if old_entry in package.get("entrypoints", []):
                entrypoints.append({"op": "replace", "old": old_entry,
                                    "new": {"id": rule["id"], "version": rule["version"]}})
        else:
            edits.append({"op": "add", "new": new})
    return {"package_version": package_v, "release_version": release_v, "members": edits,
            "entrypoints": entrypoints}


def build(scratch: Path, *, publish: bool) -> dict[str, Any]:
    base_package, base_registry, base_release = sc.BASE
    repo_content, repo_releases = sc.CONTENT, sc.RELEASES
    package_v, registry_v, release_v = sc.next_versions(repo_content, repo_releases)
    # Generate against a copied tree so nothing in packages/ is written unless --publish.
    content, releases = scratch / "content", scratch / "releases"
    shutil.copytree(repo_content, content)
    shutil.copytree(repo_releases, releases)
    built = track1_rules(content)
    rule_texts: dict[str, str] = {}
    for filename, rule in built:
        assert not (content / filename).exists(), filename
        text = json.dumps(rule, indent=2) + "\n"
        (content / filename).write_text(text, encoding="utf-8")
        rule_texts[filename] = text
    package = json.loads((content / f"package.core-calculations.{base_package}.json").read_text(encoding="utf-8"))
    change_set = changes(package, built, package_v, release_v)
    (scratch / "changes.json").write_text(json.dumps(change_set, indent=2) + "\n", encoding="utf-8")
    report = generate_to_directory(
        content / f"package.core-calculations.{base_package}.json",
        content / f"published-packages.{base_registry}.json",
        releases / f"{sc.RELEASE_STEM}.{base_release}.json",
        content, scratch / "changes.json", scratch / "generated")
    targets = {
        "package.json": ("content", f"package.core-calculations.{package_v}.json"),
        "registry.json": ("content", f"published-packages.{registry_v}.json"),
        "release.json": ("releases", f"{sc.RELEASE_STEM}.{release_v}.json"),
    }
    digests = {name: hashlib.sha256((scratch / "generated" / src).read_bytes()).hexdigest()
               for src, (_root, name) in targets.items()}
    record: dict[str, Any] = {
        "from": {"core": base_package, "registry": base_registry, "release": base_release},
        "to": {"core": package_v, "registry": registry_v, "release": release_v},
        "changes": change_set,
        "validation": "tools.package_successor.generate_to_directory validated package, registry and release",
        "inherited_inconsistencies": [list(item) for item in report.get("inherited_inconsistencies", ())],
        "generated_sha256": digests,
        "rule_sha256": {name: hashlib.sha256(text.encode("utf-8")).hexdigest()
                        for name, text in sorted(rule_texts.items())},
    }
    if publish:
        for filename, text in rule_texts.items():
            target = repo_content / filename
            assert not target.exists(), filename
            target.write_text(text, encoding="utf-8")
        for src, (root, name) in targets.items():
            target = (repo_content if root == "content" else repo_releases) / name
            assert not target.exists(), name
            shutil.copyfile(scratch / "generated" / src, target)
        record["published"] = sorted([*rule_texts, *(name for _root, name in targets.values())])
        text = json.dumps(record, indent=2) + "\n"
        for root in ("Users", "private", "tmp", "var"):
            assert "/" + root + "/" not in text, "local path in record"
        (HERE / "track1-build.json").write_text(text, encoding="utf-8")
    return record


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    assert REPO not in scratch.parents and not scratch.exists()
    scratch.mkdir(parents=True)
    record = build(scratch, publish=args.publish)
    print(json.dumps({k: v for k, v in record.items() if k not in ("changes", "rule_sha256")}, indent=2))


if __name__ == "__main__":
    main()
