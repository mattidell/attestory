from __future__ import annotations

import unittest

from packages.derivation.presentation_projection import PresentationModelError
from packages.derivation.presentation.shared import _exact_producing_rule


class TestExactProducingRule(unittest.TestCase):
    def test_loads_the_exact_pinned_version(self) -> None:
        older = {"id": "demo.rule", "version": "v1", "publishes": "demo.value"}
        pinned = {"id": "demo.rule", "version": "v2", "publishes": "demo.value"}
        finding = {"id": "demo.finding", "pins": [{"role": "computation", "id": "demo.rule", "version": "v2"}]}
        rule, pin = _exact_producing_rule(finding, resolved_members=[older, pinned])
        self.assertEqual(pin["version"], "v2")
        self.assertIs(rule, pinned)

    def test_missing_or_ambiguous_exact_producer_refuses(self) -> None:
        finding = {"id": "demo.finding", "pins": [{"role": "computation", "id": "demo.rule", "version": "v1"}]}
        with self.assertRaises(PresentationModelError):
            _exact_producing_rule(finding, resolved_members=[])
        duplicated = [
            {"id": "demo.rule", "version": "v1", "publishes": "demo.value"},
            {"id": "demo.rule", "version": "v1", "publishes": "demo.value"},
        ]
        with self.assertRaises(PresentationModelError):
            _exact_producing_rule(finding, resolved_members=duplicated)


if __name__ == "__main__":
    unittest.main()
