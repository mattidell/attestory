"""Track 1: publish P0's safe scratch design as the successor core.

Run from the repository root with PYTHONPATH=. and a new directory outside
the repository:

    python3 docs/phases/engine-breadth/milestones/broad-answers-prove-evidence/track1_build.py NEW_DIR [--publish]

The current safe design in ``probe.py`` builds 17 proof helpers,
14 effective rules and eight consumer successors. Each consumer successor
adds a note naming the effective answers it now reads. The next unused core,
registry and release versions are picked at run time and checked against the
published manifests on ``github/main`` when that ref exists. Without
``--publish`` everything is written only under NEW_DIR. ``--publish`` copies
the rules and the three generated files into ``packages/``, refusing to
overwrite anything, and writes ``track1-build.json`` here. Synthetic demo.*
data only.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any

from tests.evidence_loader import load
from tools import recorded_replay as rr
from tools.package_successor import generate_to_directory

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
OWNER = "broad-answers-prove-track1-build"
probe = load(HERE / "probe.py", "bap_track1_build_probe", owner=OWNER)
P = probe.P
CORE_STEM = "package.core-calculations"
REGISTRY_STEM = "published-packages"
MAIN = "github/main"


def published_on_main(relative: str) -> set[str]:
    """File names under ``relative`` on github/main; empty when the ref is absent."""
    result = subprocess.run(["git", "ls-tree", "--name-only", MAIN, relative + "/"], cwd=REPO,
                            capture_output=True, text=True, timeout=60, check=False)
    return {Path(line).name for line in result.stdout.splitlines()} if result.returncode == 0 else set()


def versions() -> tuple[str, str, str]:
    """The next unused core, registry and release versions, here and on github/main."""
    content, releases = (path.relative_to(REPO).as_posix() for path in (rr.CONTENT, rr.RELEASES))
    on_main = published_on_main(content) | published_on_main(releases)
    picked = (probe.next_version(rr.CONTENT, CORE_STEM), probe.next_version(rr.CONTENT, REGISTRY_STEM),
              probe.next_version(rr.RELEASES, rr.RELEASE_STEM))
    for stem, version in zip((CORE_STEM, REGISTRY_STEM, rr.RELEASE_STEM), picked):
        assert f"{stem}.{version}.json" not in on_main, (stem, version)
    return picked


def consumer_note(consumer: dict[str, Any], narrows: list[Any]) -> str:
    reads = ", ".join(narrow.effective.removeprefix(P) for narrow in narrows)
    return (consumer.get("notes", "").rstrip() + f" {consumer['version']} (broad-answers-prove): the "
            f"predecessor's expression; it reads the effective answers ({reads}) where it read the "
            "recorded answers. A current explicit answer is used as recorded; otherwise a current "
            "broader answer that proves it settles it; otherwise the same question is asked.").strip()


def build(scratch: Path) -> dict[str, Any]:
    package_v, registry_v, release_v = versions()
    content, releases = scratch / "content", scratch / "releases"
    shutil.copytree(rr.CONTENT, content)
    shutil.copytree(rr.RELEASES, releases)
    base = rr.resolve_core(probe.BASE.version)
    package = probe.read(base.package_path)
    adopted = {member["id"]: member for member in package["members"]}
    scope = probe.read(content / "rule.eic.line12a-proves-not-claimable.v1.json")["scope"]
    members: list[dict[str, Any]] = []
    entrypoints: list[dict[str, Any]] = []
    written: dict[str, str] = {}
    redirects: dict[str, Any] = {}

    def add(rule: dict[str, Any], name: str) -> None:
        target = content / name
        assert not target.exists(), name
        probe.write(target, rule)
        written[name] = target.read_text(encoding="utf-8")

    for source in probe.SOURCES.values():
        rule = probe.proof_rule(source, scope, "safe")
        rule["version"] = probe.next_version(content, rule["id"].removeprefix(P))
        add(rule, f"{rule['id'].removeprefix(P)}.{rule['version']}.json")
        members.append({"op": "add", "new": {key: rule[key] for key in ("id", "version", "role", "schema")}})
    for narrow in probe.NARROWS.values():
        rule = probe.effective_rule(narrow, scope, "safe")
        rule["version"] = probe.next_version(content, rule["id"].removeprefix(P))
        add(rule, f"{rule['id'].removeprefix(P)}.{rule['version']}.json")
        members.append({"op": "add", "new": {key: rule[key] for key in ("id", "version", "role", "schema")}})
    for consumer_id in probe.CONSUMERS:
        old = adopted[consumer_id]
        stem = consumer_id.removeprefix(P)
        found = [path for path in content.glob(stem + "*.json")
                 if (body := probe.read(path)).get("id") == consumer_id and body.get("version") == old["version"]]
        assert len(found) == 1, (consumer_id, found)
        consumer = probe.read(found[0])
        consumer["version"] = f"v{max(int(old['version'][1:]) + 1, int(probe.next_version(content, stem)[1:]))}"
        narrows = [narrow for narrow in probe.NARROWS.values() if consumer_id in narrow.consumers]
        for narrow in narrows:
            counts: Counter[str] = Counter()
            consumer = probe.redirect(consumer, narrow.fact, narrow.effective, counts)
            assert counts["ref"] > 0, (narrow.key, consumer_id, counts)
            redirects[f"{narrow.key}@{stem.removeprefix('rule.')}"] = dict(sorted(counts.items()))
        consumer["notes"] = consumer_note(consumer, narrows)
        add(consumer, f"{stem}.{consumer['version']}.json")
        members.append({"op": "replace", "old": old,
                        "new": {key: consumer[key] for key in ("id", "version", "role", "schema")}})
        entry = {"id": consumer_id, "version": old["version"]}
        if entry in package["entrypoints"]:
            entrypoints.append({"op": "replace", "old": entry, "new": {**entry, "version": consumer["version"]}})
    changes = {"package_version": package_v, "release_version": release_v,
               "members": members, "entrypoints": entrypoints}
    probe.write(scratch / "changes.json", changes)
    output = scratch / "generated"
    report = generate_to_directory(base.package_path, base.surface().package_registry_path, base.release_path,
                                   content, scratch / "changes.json", output)
    assert not report["inherited_inconsistencies"], report["inherited_inconsistencies"]
    targets = {
        "package.json": ("content", f"{CORE_STEM}.{package_v}.json"),
        "registry.json": ("content", f"{REGISTRY_STEM}.{registry_v}.json"),
        "release.json": ("releases", f"{rr.RELEASE_STEM}.{release_v}.json"),
    }
    return {
        "from": {"core": base.version, "registry": base.registry, "release": base.release_version},
        "to": {"core": package_v, "registry": registry_v, "release": release_v},
        "added": [member["new"]["id"].removeprefix(P) + "@" + member["new"]["version"]
                  for member in members if member["op"] == "add"],
        "replaced": {member["new"]["id"].removeprefix(P): [member["old"]["version"], member["new"]["version"]]
                     for member in members if member["op"] == "replace"},
        "entrypoints": entrypoints,
        "redirects": redirects,
        "validation": "tools.package_successor.generate_to_directory validated package, registry and release",
        "generated_sha256": {name: hashlib.sha256((output / source).read_bytes()).hexdigest()
                             for source, (_root, name) in targets.items()},
        "rule_sha256": {name: hashlib.sha256(text.encode("utf-8")).hexdigest() for name, text in sorted(written.items())},
        "_written": written, "_targets": targets, "_output": output,
    }


def publish(record: dict[str, Any]) -> None:
    for name, text in record["_written"].items():
        target = rr.CONTENT / name
        assert not target.exists(), name
        target.write_text(text, encoding="utf-8")
    for source, (root, name) in record["_targets"].items():
        target = (rr.CONTENT if root == "content" else rr.RELEASES) / name
        assert not target.exists(), name
        shutil.copyfile(record["_output"] / source, target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    scratch = args.scratch.resolve()
    assert REPO not in scratch.parents and scratch != REPO and not scratch.exists()
    scratch.mkdir(parents=True)
    record = build(scratch)
    if args.publish:
        publish(record)
    public = {key: value for key, value in record.items() if not key.startswith("_")}
    if args.publish:
        public["published"] = sorted([*record["_written"], *(name for _root, name in record["_targets"].values())])
        probe.write(HERE / "track1-build.json", public)
    print(json.dumps({key: value for key, value in public.items() if key not in {"rule_sha256", "redirects"}},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
