"""Track 1: write the successor rules and generate core, registry and release from v112.

Run from the repository root, with a new directory outside the repository:

    PYTHONPATH=. python3 docs/phases/engine-breadth/milestones/eic-claimable-derived-evidence/track1_build.py <new-dir> [--publish]

The rules are P0's safe design (``scratch_core.py``): a line 12a helper
(``rule-artifact.v16``) that emits 1 only for a recorded No, an effective
answer (``rule-artifact.v17``) that keeps a recorded credit answer, and the
consumer successor. Notes are product notes. The next unused versions are
picked at run time. Without ``--publish`` the rules and the three generated
files are written only under <new-dir>. ``--publish`` writes them into
``packages/``, refusing to overwrite anything, and writes ``track1-build.json``
here. Synthetic demo.* data only.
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
from tools.recorded_replay import CONTENT, RELEASE_STEM, RELEASES  # noqa: E402

_spec = importlib.util.spec_from_file_location("eic_claimable_scratch_core", HERE / "scratch_core.py")
assert _spec is not None and _spec.loader is not None
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)

P = sc.P
CONSUMER = sc.CONSUMER
BASE = sc.BASE

HELPER_NOTES = (
    "Presence evidence for the earned income credit: 1 when the current line 12a answer is No, and 0 when "
    "that answer is Yes or when no line 12a answer is current. A recorded Yes proves nothing. Only the "
    "effective not-claimable answer reads this result. Its 0 is never an answer."
)
EFFECTIVE_NOTES = (
    "The earned income credit not-claimable answer as the consumer reads it. When the filer's credit answer "
    "is current it is the answer and the line 12a answer is not read. Otherwise a current line 12a No proves "
    "the favorable answer (yes); a Yes or no line 12a answer names the credit fact and the existing question "
    "is asked. A recorded credit answer wins beside either line 12a answer."
)


def track1_rules(content: Path) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, Any]]:
    """The successor's new rule files and the consumer member they replace."""
    package = json.loads((content / f"package.core-calculations.{BASE}.json").read_text(encoding="utf-8"))
    old = next(member for member in package["members"] if member["id"] == CONSUMER)
    stem = CONSUMER.removeprefix(P)
    source = json.loads((content / f"{stem}.{old['version']}.json").read_text(encoding="utf-8"))
    consumer = copy.deepcopy(source)
    consumer["version"] = f"v{sc.high_version(content, stem) + 1}"
    proof, effective, consumer = sc.rules(consumer, "safe")
    proof["notes"] = HELPER_NOTES
    effective["notes"] = EFFECTIVE_NOTES
    consumer["notes"] = (
        source["notes"] + f" {consumer['version']} (eic-claimable-derived): the predecessor's expression; it "
        "reads the effective not-claimable answer where it read the recorded answer."
    )
    built = [(f"{rule['id'].removeprefix(P)}.{rule['version']}.json", rule) for rule in (proof, effective, consumer)]
    return built, old


def changes(package: dict[str, Any], built: list[tuple[str, dict[str, Any]]], old: dict[str, Any],
            package_v: str, release_v: str) -> dict[str, Any]:
    edits: list[dict[str, Any]] = []
    entrypoints: list[dict[str, Any]] = []
    for _filename, rule in built:
        new = {"id": rule["id"], "role": "computation", "schema": rule["schema"], "version": rule["version"]}
        if rule["id"] == CONSUMER:
            edits.append({"op": "replace", "old": copy.deepcopy(old), "new": new})
            old_entry = {"id": CONSUMER, "version": old["version"]}
            if old_entry in package.get("entrypoints", []):
                entrypoints.append({"op": "replace", "old": old_entry,
                                    "new": {"id": CONSUMER, "version": rule["version"]}})
        else:
            edits.append({"op": "add", "new": new})
    return {"package_version": package_v, "release_version": release_v, "members": edits,
            "entrypoints": entrypoints}


def build(scratch: Path, *, publish: bool) -> dict[str, Any]:
    package_v = f"v{sc.high_version(CONTENT, 'package.core-calculations') + 1}"
    registry_v = f"v{sc.high_version(CONTENT, 'published-packages') + 1}"
    release_v = f"v{sc.high_version(RELEASES, RELEASE_STEM) + 1}"
    content, releases = scratch / "content", scratch / "releases"
    shutil.copytree(CONTENT, content)
    shutil.copytree(RELEASES, releases)
    built, old = track1_rules(content)
    rule_texts: dict[str, str] = {}
    for filename, rule in built:
        assert not (content / filename).exists(), filename
        text = json.dumps(rule, indent=2) + "\n"
        (content / filename).write_text(text, encoding="utf-8")
        rule_texts[filename] = text
    package = json.loads((content / f"package.core-calculations.{BASE}.json").read_text(encoding="utf-8"))
    change_set = changes(package, built, old, package_v, release_v)
    (scratch / "changes.json").write_text(json.dumps(change_set, indent=2) + "\n", encoding="utf-8")
    report = generate_to_directory(
        content / f"package.core-calculations.{BASE}.json",
        content / f"published-packages.{sc.rr.resolve_core(BASE).registry}.json",
        releases / f"{RELEASE_STEM}.{sc.rr.resolve_core(BASE).release_version}.json",
        content, scratch / "changes.json", scratch / "generated")
    targets = {
        "package.json": ("content", f"package.core-calculations.{package_v}.json"),
        "registry.json": ("content", f"published-packages.{registry_v}.json"),
        "release.json": ("releases", f"{RELEASE_STEM}.{release_v}.json"),
    }
    digests = {name: hashlib.sha256((scratch / "generated" / src).read_bytes()).hexdigest()
               for src, (_root, name) in targets.items()}
    record: dict[str, Any] = {
        "from": {"core": BASE, "registry": sc.rr.resolve_core(BASE).registry,
                 "release": sc.rr.resolve_core(BASE).release_version},
        "to": {"core": package_v, "registry": registry_v, "release": release_v},
        "consumer": next(rule["version"] for _name, rule in built if rule["id"] == CONSUMER),
        "citizens": [rule["id"] for _name, rule in built],
        "changes": change_set,
        "validation": "tools.package_successor.generate_to_directory validated package, registry and release",
        "inherited_inconsistencies": [list(item) for item in report.get("inherited_inconsistencies", ())],
        "generated_sha256": digests,
        "rule_sha256": {name: hashlib.sha256(text.encode("utf-8")).hexdigest()
                        for name, text in sorted(rule_texts.items())},
    }
    if publish:
        for filename, text in rule_texts.items():
            target = CONTENT / filename
            assert not target.exists(), filename
            target.write_text(text, encoding="utf-8")
        for src, (root, name) in targets.items():
            target = (CONTENT if root == "content" else RELEASES) / name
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
    assert REPO not in scratch.parents and scratch != REPO and not scratch.exists()
    scratch.mkdir(parents=True)
    record = build(scratch, publish=args.publish)
    print(json.dumps({k: v for k, v in record.items() if k not in ("changes", "rule_sha256")}, indent=2))


if __name__ == "__main__":
    main()
