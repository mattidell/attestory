"""ADR 0077 closure edges for the current worksheet selection.

The shared-key count still reaches the fact type it counts. The worksheet
reaches the publishers of its declared subject reads and the fact types its
activity names. Record-schema splits (derivation-record v9 versus v10,
derived-finding v2 versus v3) were removed with the pre-1.0 squash.
"""

from __future__ import annotations

import unittest
from typing import Any

from packages.derivation.authorization_closure import build_dependency_edges, rule_scoped_closure
from tests.derivation import adr0077_worksheet_fixture as fx


class AuthorizationClosureEdges(unittest.TestCase):
    """The closure graph keeps step with package validation (Track 1b open question 3)."""

    def _corpus(self) -> dict[str, dict[str, Any]]:
        return {citizen["id"]: citizen for citizen, _role in fx.parts()}

    def test_shared_key_count_reaches_its_counted_fact_type(self) -> None:
        edges = build_dependency_edges(self._corpus())
        self.assertIn(fx.FIN, edges[fx.COUNT_RULE])
        self.assertIn(fx.FIN, edges[fx.SUPPORT_RULE])

    def test_the_worksheet_reaches_its_declared_publishers_and_activity(self) -> None:
        corpus = self._corpus()
        reached = {member_id for member_id, _version in rule_scoped_closure({fx.WORKSHEET}, corpus)}
        for symbol, _subject in fx.WORKSHEET_READS:
            self.assertIn(fx.read_publisher_id(symbol), reached)
        self.assertIn(fx.BOX1, reached)
        self.assertIn(fx.INERT_FACT, reached)


if __name__ == "__main__":
    unittest.main()
