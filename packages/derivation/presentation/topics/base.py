"""The small interface every presentation topic block exposes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Sequence

from packages.kernel.findings import FindingState


@dataclass(frozen=True, slots=True)
class TopicInputs:
    """What ``build_presentation_model`` already holds when the topics run."""

    run_id: str
    workspace_revision: int | None
    resolved_members: Sequence[Mapping[str, Any]]
    state: FindingState
    publications: Sequence[Any]
    publications_by_id: Mapping[str, Mapping[str, Any]]
    dispositions: Sequence[Mapping[str, Any]]
    sections: Sequence[Mapping[str, Any]]


@dataclass(frozen=True, slots=True)
class BlockTopic:
    """One optional top-level block: how to build it and how to validate it.

    ``build`` returns ``None`` when the run carries nothing for the topic, and
    the block is then absent from the model.
    """

    block_key: str
    build: Callable[[TopicInputs], dict[str, Any] | None]
    validate: Callable[[Any], None]
