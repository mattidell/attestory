"""Presentation topics: one module (or subpackage) per explanation block.

``BLOCK_TOPICS`` is the ordered tuple ``build_presentation_model`` builds and
``validate_presentation_model`` validates. A new topic is a new module plus one
entry here; the block keys appear in the model in this order.
"""

from __future__ import annotations

from packages.derivation.presentation.topics.base import BlockTopic, TopicInputs
from packages.derivation.presentation.topics.f1099k import F1099K_STATEMENT
from packages.derivation.presentation.topics.mortgage import MORTGAGE_BORROWING, MORTGAGE_INTEREST
from packages.derivation.presentation.topics.student_loans import STUDENT_LOANS

BLOCK_TOPICS: tuple[BlockTopic, ...] = (
    STUDENT_LOANS,
    MORTGAGE_INTEREST,
    MORTGAGE_BORROWING,
    F1099K_STATEMENT,
)

__all__ = ["BLOCK_TOPICS", "BlockTopic", "TopicInputs"]
