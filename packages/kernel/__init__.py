"""Workspace kernel: the append-only act log and its derived projections.

Contracts: docs/design-invariants.md and docs/specs/act-log-and-currency.md.
"""

# Import findings first: its split modules import it back, so it must finish
# before any of them is the entry point.
from packages.kernel import findings as _findings  # noqa: E402,F401
