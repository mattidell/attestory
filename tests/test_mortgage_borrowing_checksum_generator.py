"""The mortgage publication candidate generator's write guard.

The rebuild tests compared a removed v56 base with a removed v57 candidate.
That history is retired; the write guard does not read those files.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.generate_mortgage_borrowing_consumer_successors import (
    GenerationGuardError,
    PACKAGE_REL,
    REGISTRY_REL,
    _write_outputs,
)


class MortgagePackageRebuildTests(unittest.TestCase):
    def test_write_mode_refuses_existing_candidate_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = root / PACKAGE_REL
            first.parent.mkdir(parents=True)
            first.write_bytes(b"sentinel")
            with self.assertRaisesRegex(GenerationGuardError, "refusing to overwrite"):
                _write_outputs(root, {PACKAGE_REL: b"replacement", REGISTRY_REL: b"new"})
            self.assertEqual(first.read_bytes(), b"sentinel")
            self.assertFalse((root / REGISTRY_REL).exists())


if __name__ == "__main__":
    unittest.main()
