"""Exercise publication on a miniature synthetic tree only."""

import hashlib
import json
from pathlib import Path

import pytest

from packages.derivation.package_validation import package_instance_checksum
from tools import republish_core as core


MEMBER = {"version": "v1", "schema": "rule-artifact.v1", "role": "computation", "id": "demo.a"}
BINDING = {"symbol": "demo.a", "mode": "required", "fact_type": {"version": "v1", "id": "demo.fact"}}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    member = {"id": "demo.bundle", "version": "v1"}
    package = {"id": "demo.package", "version": "v1"}
    release = {"id": "demo.release", "version": "v1"}
    bodies: dict[Path, core.Json] = {
        core.PACKAGE: {**package, "members": [member], "input_bindings": [{"symbol": "demo.z"}]},
        core.CONTENT / "demo.json": {**member, "name": "demo.first"},
        core.REGISTRY: {"citizens": [], "packages": [package]},
        core.RELEASE: release,
    }
    for path, body in bodies.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(core.pretty(body))
    for log in core.LOGS:
        (tmp_path / log).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / log).write_text("".join(json.dumps(act) + "\n" for act in [
            {"kind": "bundle-adoption", "payload": {"bundle": member}},
            {"kind": "package-adoption", "payload": {"package": package, "release": release}},
        ]))
    assert core.main([], root=tmp_path) == 0
    return tmp_path


def test_check_is_read_only_and_republication_is_idempotent(tree: Path) -> None:
    before = {path: (tree / path).read_bytes() for path in core.publication(tree)}
    assert core.main(["--check"], root=tree) == core.main([], root=tree) == 0
    citizen = tree / core.CONTENT / "demo.json"
    citizen.write_text(citizen.read_text().replace("demo.first", "demo.second"))
    assert core.main(["--check"], root=tree) == 1
    assert all((tree / path).read_bytes() == data for path, data in before.items())
    assert core.main([], root=tree) == core.main(["--check"], root=tree) == 0
    release = (tree / core.RELEASE).read_bytes()
    assert json.loads(release)["package_registry_sha256"] == hashlib.sha256((tree / core.REGISTRY).read_bytes()).hexdigest()
    for path in core.LOGS:
        bundle, adoption = map(json.loads, (tree / path).read_text().splitlines())
        assert bundle["payload"]["bundle"] == json.loads(citizen.read_bytes())
        assert adoption["payload"]["release"]["checksum"] == hashlib.sha256(release).hexdigest()


@pytest.mark.parametrize(("group", "field"), [("members", "members"), ("bindings", "input_bindings")])
def test_composition_commands_preserve_order(tree: Path, group: str, field: str) -> None:
    package = tree / core.PACKAGE
    original = package.read_bytes()
    item = MEMBER if group == "members" else BINDING
    args = [group, "add", json.dumps(item)]
    core.main(args, root=tree)
    rows = json.loads(package.read_bytes())[field]
    assert rows == [*json.loads(original)[field], item]
    assert list(rows[-1]) == sorted(item)
    if group == "bindings":
        assert list(rows[-1]["fact_type"]) == ["id", "version"]
    with pytest.raises(ValueError, match="duplicate"):
        core.main(args, root=tree)
    core.main([group, "remove", "demo.a"], root=tree)
    assert package.read_bytes() == original


def test_binding_edit_propagates_package_checksum_to_every_log(tree: Path) -> None:
    core.main(["bindings", "add", json.dumps(BINDING)], root=tree)
    assert core.main(["--check"], root=tree) == 1
    assert core.main([], root=tree) == 0
    package = json.loads((tree / core.PACKAGE).read_bytes())
    checksum = package_instance_checksum(package)
    assert package["package_checksum"] == checksum
    assert json.loads((tree / core.REGISTRY).read_bytes())["packages"][0]["checksum"] == checksum
    for path in core.LOGS:
        adoption = json.loads((tree / path).read_text().splitlines()[1])
        assert adoption["payload"]["package"]["checksum"] == checksum


@pytest.mark.parametrize(("group", "item"), [
    ("members", {k: v for k, v in MEMBER.items() if k != field}) for field in MEMBER
] + [
    ("bindings", {k: v for k, v in BINDING.items() if k != field}) for field in BINDING
] + [
    ("members", dict(MEMBER, role=1)),
    ("members", dict(MEMBER, extra=True)),
    ("bindings", dict(BINDING, mode=False)),
    ("bindings", dict(BINDING, extra=True)),
    ("bindings", dict(BINDING, fact_type="demo.fact")),
    ("bindings", dict(BINDING, fact_type={"id": "demo.fact"})),
    ("bindings", dict(BINDING, fact_type={"version": "v1", "id": 1})),
    ("bindings", dict(BINDING, fact_type={"id": "demo.fact", "version": "v1", "extra": True})),
])
def test_invalid_add_leaves_package_untouched(tree: Path, group: str, item: core.Json) -> None:
    original = (tree / core.PACKAGE).read_bytes()
    with pytest.raises(ValueError, match="invalid (members|input_bindings)"):
        core.main([group, "add", json.dumps(item)], root=tree)
    assert (tree / core.PACKAGE).read_bytes() == original
