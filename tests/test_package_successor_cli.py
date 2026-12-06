"""Exercise the command as a process."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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
