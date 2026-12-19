"""Expression evaluation submodules (split from evaluator.py).

``core`` is imported first: it and ``operands`` import each other (the
operations recurse through ``evaluate``), and ``core`` brings ``operands`` in
after its own definitions.
"""

from packages.derivation.evaluation import core as core
