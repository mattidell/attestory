"""Exercise the package_successor command as a process on core v1."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import (
    load_published_citizen_checksums,
    package_instance_checksum,
    validate_package,
)
from tests import core_v1
from tools.package_successor import load_corpus

ROOT = Path(__file__).resolve().parents[1]


class CommandTests(unittest.TestCase):
    def test_invalid_option_has_concise_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            corpus = root / "corpus"
            corpus.mkdir()
            package, registry, release, changes = [root / name for name in ("package.json", "registry.json", "release.json", "changes.json")]
            for path in (package, registry, release):
                path.write_text("{}")
            changes.write_text('{"package_version":"v2","release_version":"v2","registry_new_key_order":null}')
            target = root / "candidate"
            command = [sys.executable, "-m", "tools.package_successor", "--package", str(package), "--registry", str(registry),
                       "--release", str(release), "--corpus", str(corpus), "--changes", str(changes), "--output", str(target)]
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("invalid registry_new_key_order", completed.stderr)
            self.assertNotIn("Traceback", completed.stderr)
            self.assertFalse(target.exists())

    def test_command_and_existing_destination_refusal(self) -> None:
        sources = [path.read_bytes() for path in (core_v1.PACKAGE, core_v1.REGISTRY, core_v1.RELEASE)]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            changes = root / "changes.json"
            changes.write_text(json.dumps({"package_version": "v2", "release_version": "v2"}))
            target = root / "candidate"
            command = [
                sys.executable, "-m", "tools.package_successor",
                "--package", str(core_v1.PACKAGE),
                "--registry", str(core_v1.REGISTRY),
                "--release", str(core_v1.RELEASE),
                "--corpus", str(core_v1.CONTENT),
                "--changes", str(changes),
                "--output", str(target),
            ]
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
            report = json.loads(completed.stdout)
            self.assertIn("ADR-0082", report["publication_boundary"])
            pkg = json.loads((target / "package.json").read_text(encoding="utf-8"))
            reg_bytes = (target / "registry.json").read_bytes()
            reg = json.loads(reg_bytes)
            rel = json.loads((target / "release.json").read_text(encoding="utf-8"))
            self.assertEqual(pkg["version"], "v2")
            self.assertEqual(pkg["package_checksum"], package_instance_checksum(pkg))
            self.assertIn(
                {"id": pkg["id"], "version": "v2", "checksum": pkg["package_checksum"]},
                reg["packages"],
            )
            self.assertEqual(rel["version"], "v2")
            self.assertEqual(rel["package_registry_sha256"], hashlib.sha256(reg_bytes).hexdigest())
            corpus, _ = load_corpus(core_v1.CONTENT)
            checks = load_published_citizen_checksums(target / "registry.json")
            outcome = validate_package(pkg, corpus, DerivationSchemas(), checks)
            self.assertTrue(outcome.ok, outcome.issues)
            refused = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("destination already exists", refused.stderr)
            self.assertNotIn("Traceback", refused.stderr)
            self.assertEqual([path.read_bytes() for path in (core_v1.PACKAGE, core_v1.REGISTRY, core_v1.RELEASE)], sources)

    def test_invalid_entrypoint_is_refused_by_validator(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            changes = root / "changes.json"
            changes.write_text(json.dumps({
                "package_version": "v2",
                "release_version": "v2",
                "entrypoints": [{"op": "add", "value": {"id": "tax.us.2025.demo.nonexistent-entrypoint", "version": "v1"}}],
            }))
            target = root / "candidate"
            command = [
                sys.executable, "-m", "tools.package_successor",
                "--package", str(core_v1.PACKAGE),
                "--registry", str(core_v1.REGISTRY),
                "--release", str(core_v1.RELEASE),
                "--corpus", str(core_v1.CONTENT),
                "--changes", str(changes),
                "--output", str(target),
            ]
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("invalid package", completed.stderr)
            self.assertIn("ENTRYPOINT_DANGLING", completed.stderr)
            self.assertNotIn("Traceback", completed.stderr)
            self.assertFalse(target.exists())
