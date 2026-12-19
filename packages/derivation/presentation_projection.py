"""Internal presentation projector (Presentation L2 Integration Grounding, Track 1).

Builds the citation-walk renderer's input model from exactly the four things
already available inside a successful ``live_coordinate_run``: the resolved
exclusive graph, the projected record state, ``RunResult.publications``, and
``RunResult.dispositions``. The projector remains an internal zero-authority
implementation (ADR-0046 is unchanged). Historical presentation-model.v1
was an internal shape; the v2 saved serialization has a published schema and
strict runtime validation, including its shared explanation graph.

The model's ``unsupportedSourceFindings`` list is the same two inputs this
projector already holds (``state`` and ``resolved_members``) run through
``packages.tax.coverage.untranslated_source_findings`` (T9, milestone exit
criterion 9): every current source-amount finding whose fact type the
workspace recognizes but the adopted package's own content never genuinely
consumes. This makes the unsupported boundary recoverable from the durable
run's own presentation output, not only from a caller invoking the coverage
helper directly against a separately reconstructed state.

The projector performs no tax arithmetic and invents no display value,
citation, attachment state, diagnostic, or label: every string that reaches
the model is either a value the coordinator itself published/recorded, or
content already declared on a resolved citizen (a form-field's own label/
description/citation, an attachment's own title/itemization label, a raw
finding's own evidence label, or the declaration named by a fact type's
own title). Joins are by declared symbol and exact pin;
any missing or ambiguous join, unknown disposition, or invalid numeric
publication raises :class:`PresentationModelError` (fail closed, ADR-0046
zero-authority) rather than guessing or rendering a fabricated value.

This module is the public facade over ``packages.derivation.presentation``.
"""

from __future__ import annotations

from packages.derivation.presentation.model import build_presentation_model
from packages.derivation.presentation.shared import (
    LEGACY_PRESENTATION_MODEL_VERSION,
    PRESENTATION_MODEL_VERSION,
    PresentationModelError,
)
from packages.derivation.presentation.validate import (
    project_presentation_v1,
    validate_presentation_model,
)

__all__ = [
    "LEGACY_PRESENTATION_MODEL_VERSION",
    "PRESENTATION_MODEL_VERSION",
    "PresentationModelError",
    "build_presentation_model",
    "project_presentation_v1",
    "validate_presentation_model",
]
