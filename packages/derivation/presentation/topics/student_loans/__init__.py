"""Student loan interest (Schedule 1 line 21) topic."""

from __future__ import annotations

from typing import Any

from packages.derivation.presentation.topics.base import BlockTopic, TopicInputs
from packages.derivation.presentation.topics.student_loans.explanation import _sli_line21_explanation
from packages.derivation.presentation.topics.student_loans.validate import _validate_line21_explanation


def _build(inputs: TopicInputs) -> dict[str, Any] | None:
    return _sli_line21_explanation(
        run_id=inputs.run_id, workspace_revision=inputs.workspace_revision,
        resolved_members=inputs.resolved_members, state=inputs.state,
        publications=inputs.publications, publications_by_id=inputs.publications_by_id,
        sections=inputs.sections,
    )


STUDENT_LOANS = BlockTopic("line21Explanation", _build, _validate_line21_explanation)
