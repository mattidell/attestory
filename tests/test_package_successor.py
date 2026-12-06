"""Successor input and write-boundary refusals.

The checks that rebuilt removed core packages (v57 through v60) are retired.
The tool's refusal of a bad change set, a bad path and a failed write stays.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from tools.package_successor import SuccessorError, SuccessorResult, build_successor, generate_to_directory, load_corpus

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages/content/tax/2025"


class SuccessorInputTests(unittest.TestCase):
    def test_malformed_change_set_is_refused_before_loading_inputs(self) -> None:
        for changes in ({}, {"package_version": "v2", "release_version": "v2", "members": "invalid"}):
            with self.subTest(changes=changes), self.assertRaises(SuccessorError):
                build_successor({}, b"", {}, {}, changes)

    def test_invalid_optional_values_are_refused(self) -> None:
        base = {"package_version": "v2", "release_version": "v2"}
        for field in ("binding_sort", "registry_sort", "registry_new_key_order", "release_key_order", "registry_tail", "schema"):
            for value in (None, False, "", ["invalid"]):
                with self.subTest(field=field, value=value), self.assertRaises(SuccessorError):
                    build_successor({}, b"", {}, {}, dict(base, **{field: value}))

    def test_malformed_unused_registry_entries_refuse_at_write_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            corpus = root / "corpus"
            corpus.mkdir()
            pkg, reg, rel, changes = [root / name for name in ("package.json", "registry.json", "release.json", "changes.json")]
            pkg.write_text("{}")
            changes.write_text('{"package_version":"v2","release_version":"v2"}')
            invalid_entries: list[Any] = [[{"id": "demo.unused", "version": "v1", "checksum": 17}],
                                          [{"id": "demo.unused", "version": "v1", "checksum": "short"}],
                                          ["invalid"], None, {}]
            for field in ("citizens", "packages"):
                for invalid in invalid_entries:
                    registry: dict[str, Any] = {"citizens": [], "packages": []}
                    registry[field] = invalid
                    raw = json.dumps(registry).encode()
                    reg.write_bytes(raw)
                    rel.write_text(json.dumps({"id": "demo.release", "version": "v1", "schema": "release-registry.v1",
                                               "package_registry_sha256": hashlib.sha256(raw).hexdigest()}))
                    before = [path.read_bytes() for path in (pkg, reg, rel, changes)]
                    destination = root / "candidate"
                    with self.subTest(field=field, invalid=invalid), self.assertRaises(SuccessorError):
                        generate_to_directory(pkg, reg, rel, corpus, changes, destination)
                    self.assertFalse(destination.exists())
                    self.assertEqual([path.read_bytes() for path in (pkg, reg, rel, changes)], before)

    def test_malformed_candidate_registry_refused_at_write_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            corpus = root / "corpus"
            corpus.mkdir()
            pkg, reg, rel, changes = [root / name for name in ("package.json", "registry.json", "release.json", "changes.json")]
            pkg.write_text(json.dumps({"id": "demo.package", "version": "v1", "members": [], "entrypoints": [],
                                       "admitted_schemas": [], "input_bindings": []}))
            raw = json.dumps({"citizens": [], "packages": []}).encode()
            reg.write_bytes(raw)
            rel.write_text(json.dumps({"id": "demo.release", "version": "v1", "schema": "release-registry.v1",
                                       "package_registry_sha256": hashlib.sha256(raw).hexdigest()}))
            changes.write_text('{"package_version":"v2","release_version":"v2"}')
            before = [path.read_bytes() for path in (pkg, reg, rel, changes)]
            from tools.package_successor import _encode
            for field in ("citizens", "packages"):
                def corrupt_registry(value: Any) -> bytes:
                    if isinstance(value, dict) and "citizens" in value and "packages" in value:
                        value = copy.deepcopy(value)
                        value[field].append({"id": "demo.unused", "version": "v1", "checksum": 17})
                    return _encode(value)
                with self.subTest(field=field), patch("tools.package_successor._validate", return_value=()), patch("tools.package_successor._encode", side_effect=corrupt_registry):
                    with self.assertRaisesRegex(SuccessorError, "invalid checksum"):
                        generate_to_directory(pkg, reg, rel, corpus, changes, root / "candidate")
                self.assertFalse((root / "candidate").exists())
                self.assertEqual([path.read_bytes() for path in (pkg, reg, rel, changes)], before)

    def test_member_edit_refusals_with_synthetic_inputs(self) -> None:
        pin = {"id": "demo.rule", "version": "v1", "schema": "rule-artifact.v1", "role": "computation"}
        package = {"id": "demo.package", "version": "v1", "members": [pin], "input_bindings": []}
        registry = json.dumps({"citizens": [], "packages": []}).encode()
        release = {"version": "v1", "package_registry_sha256": hashlib.sha256(registry).hexdigest()}
        corpus = {("demo.rule", "v1"): dict(pin), ("demo.rule", "v2"): dict(pin, version="v2")}
        changes = {"package_version": "v2", "release_version": "v2"}
        edits = [
            [{"op": "remove", "old": dict(pin, version="v99")}],
            # A different schema family is not a successor of the recorded rule.
            [{"op": "replace", "old": pin, "new": dict(pin, version="v2", schema="fact-type.v1")}],
            [{"op": "replace", "old": pin, "new": dict(pin)}],
            [{"op": "remove", "old": pin}, {"op": "remove", "old": pin}],
        ]
        # Real-chain integration exercises _validate; these tests isolate edit refusals.
        with patch("tools.package_successor._validate", return_value=()):
            for member_edits in edits:
                with self.subTest(edits=member_edits), self.assertRaises(SuccessorError):
                    build_successor(package, registry, release, corpus, dict(changes, members=member_edits), MagicMock())

    def test_ambiguous_corpus(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "a.json").write_text('{"id":"demo.rule","version":"v1","value":1}')
            (root / "b.json").write_text('{"id":"demo.rule","version":"v1","value":2}')
            with self.assertRaisesRegex(SuccessorError, "ambiguous corpus"):
                load_corpus(root)

    def test_path_refusals_and_transaction_failures(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            corpus = root / "corpus"
            corpus.mkdir()
            paths = [root / name for name in ("package.json", "registry.json", "release.json", "changes.json")]
            for path in paths:
                path.write_text("{}")
            originals = [path.read_bytes() for path in paths]
            def invoke(destination: Path) -> dict[str, Any]:
                return generate_to_directory(paths[0], paths[1], paths[2], corpus, paths[3], destination)
            with self.assertRaises(SuccessorError):
                invoke(paths[0])
            with self.assertRaises(SuccessorError):
                invoke(corpus / "candidate")
            with self.assertRaises(SuccessorError):
                invoke(CONTENT / "demo-candidate")
            with self.assertRaises(SuccessorError):
                invoke(root / "x" / ".." / "candidate")
            link = root / "alias"
            link.symlink_to(root, target_is_directory=True)
            with self.assertRaises(SuccessorError):
                invoke(link / "candidate")
            result = SuccessorResult(b'{"id":"demo.p","version":"v2","package_checksum":"a"}', b"{}", b'{"id":"demo.r","version":"v2"}', ())
            with patch("tools.package_successor.build_successor", return_value=result):
                with patch("tools.package_successor.os.fsync", side_effect=OSError("injected staging failure")):
                    with self.assertRaises(OSError):
                        invoke(root / "candidate")
                self.assertFalse((root / "candidate").exists())
                self.assertFalse(list(root.glob(".package-successor-*")))
                fsync = os.fsync
                def mutate_source(fd: int) -> None:
                    fsync(fd)
                    paths[3].write_text('{"demo":"changed"}')
                with patch("tools.package_successor.os.fsync", side_effect=mutate_source):
                    with self.assertRaisesRegex(SuccessorError, "input changed"):
                        invoke(root / "candidate")
                self.assertFalse((root / "candidate").exists())
                paths[3].write_bytes(originals[3])
                with patch("tools.package_successor._rename_exclusive", side_effect=OSError("injected failure")):
                    with self.assertRaises(OSError):
                        invoke(root / "candidate")
                self.assertFalse((root / "candidate").exists())
                self.assertFalse(list(root.glob(".package-successor-*")))
                from tools.package_successor import _rename_exclusive
                def collide(parent_fd: int, source: str, destination: str) -> None:
                    (root / destination).mkdir()
                    (root / destination / "owner.txt").write_text("demo competing writer")
                    _rename_exclusive(parent_fd, source, destination)
                with patch("tools.package_successor._rename_exclusive", side_effect=collide):
                    with self.assertRaises(OSError):
                        invoke(root / "candidate")
                self.assertEqual((root / "candidate" / "owner.txt").read_text(), "demo competing writer")
                self.assertFalse(list(root.glob(".package-successor-*")))
                with self.assertRaisesRegex(SuccessorError, "already exists"):
                    invoke(root / "candidate")
            self.assertEqual([path.read_bytes() for path in paths], originals)

