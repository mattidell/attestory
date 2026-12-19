"""Expression evaluation over the closed operation vocabulary.

The evaluator executes the ADR-0006 expression tree against an environment,
deferring the meaning of the three data operations to the operation-semantics
canon (decision 4) rather than baking arithmetic conventions in here. Every
read is recorded in an AccessLog so the runner can build publication pins
from what was actually consumed, never from invented constants (ADR-0007
decision 4).

Blocking is a typed, contained signal (decision 8), not an exception that
escapes the run: an absent dependency, a present-but-invalid value, and an
unclosed empty source set are distinct codes the runner records.
"""

from __future__ import annotations

from packages.derivation.evaluation.collection import (
    CollectedCauses as CollectedCauses,
    collect_decided_causes as collect_decided_causes,
    collect_unconditional_causes as collect_unconditional_causes,
)
from packages.derivation.evaluation.core import (
    evaluate as evaluate,
)
from packages.derivation.evaluation.coverage import (
    PairedCoverage as PairedCoverage,
    paired_coverage as paired_coverage,
)
from packages.derivation.evaluation.environment import (
    AccessLog as AccessLog,
    BLOCK_ABSENT as BLOCK_ABSENT,
    BLOCK_CATEGORICAL_DOMAIN_MISMATCH as BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
    BLOCK_CLOSURE as BLOCK_CLOSURE,
    BLOCK_INVALID as BLOCK_INVALID,
    BLOCK_LOOKUP_MISS as BLOCK_LOOKUP_MISS,
    Environment as Environment,
    EvalBlocked as EvalBlocked,
    KEYS_UNAVAILABLE as KEYS_UNAVAILABLE,
    LINK_COVERAGE_KEYS_UNAVAILABLE as LINK_COVERAGE_KEYS_UNAVAILABLE,
    LINK_COVERAGE_SCOPE_UNBOUND as LINK_COVERAGE_SCOPE_UNBOUND,
    PairedSourceRow as PairedSourceRow,
    SharedKeyScope as SharedKeyScope,
    SubjectResults as SubjectResults,
    categorical_domain_key as categorical_domain_key,
    parameter_exact as parameter_exact,
    parameter_unversioned as parameter_unversioned,
    parameter_version_count as parameter_version_count,
)
from packages.derivation.evaluation.operands import (
    evaluate_args as evaluate_args,
)
