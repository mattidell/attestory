# Presentation and Explanations

What the person sees, and how every line explains itself. Serves invariants 1,
8, 9, 10, and 11. Code: `packages/derivation/presentation_projection.py` (facade) and
`packages/derivation/presentation/`, `explanation.py`, `explanation_graph.py`, `packages/presentation/pages/citation-walk.v1.html`.

## The pipeline

1. A live run (`packages/derivation/live.py`) produces publications,
   one disposition per rule, and the projected record state.
2. `build_presentation_model` turns exactly those, plus the resolved package
   members, into a `presentation-model.v3` document, validated against its
   schema before anything is written. If the projector rejects (missing or
   ambiguous join, unknown disposition, untraceable lineage), neither the
   result file nor the presentation file is left behind.
3. The fixed page `citation-walk.v1.html` renders that model. It is repository
   content adopted through `surface-adoption`; the model is read from the live
   workspace.

## The projection has no authority

The projector does no tax arithmetic and invents no value, label, citation,
attachment state, or diagnostic. Every string on the page is either a value
the run published or recorded, or text declared on a resolved citizen: a form
field's label and citation, an attachment's title, an input question's
sentence, a family block explanation, an answer explanation, a citation name,
a rule's `basis` sentences. Derived or diagnostic values shown for context
carry no authority of their own.

## Page rules

- **No fabricated value.** Nothing renders without a source citation; no value
  derived from blocked or invalid input reaches the page.
- **Honest blocking.** A blocked line shows that it is blocked, what is
  missing, and the question that would release it — never a number. One
  rendered state per line: a value, blocked, not applicable, or not required;
  never a state encoded inside a value (form fields as citizens with atomic
  dispositions).
- **Fail loud, contained.** A malformed part raises a visible section error
  showing only a closed reason code's plain text (never the rejected value),
  and it cannot hide or corrupt other lines or sections.
- **Safe DOM.** Nodes are constructed; no `innerHTML` interpolation.
- **Structural citation identity.** A citation is an exact `{id, version}`
  package member; a field has at most one, a rule may have several. Citations
  explain and never change computation. Displayed names come from
  `citation-name.v1` in the executed package.
- **Accessibility baseline.** Contrast thresholds, landmarks, keyboard access.
- **Attachments render in every state**, including blocked and not required,
  with a closed set of renderer-owned codes (`DEPENDENCY_ABSENT`,
  `ITEMIZATION_TIE_OUT_VIOLATION`, `COMPLETENESS_VALUE_VIOLATION`).
- **Authorization travels with the result.** The model and the run's result
  file carry the resolved workspace authorization
  (`workspace-authorization.md`). The page does not yet display it; showing a
  non-admitted result as "not current" is an open gap.
- **Unsupported sources are listed.** Current source amounts the workspace
  recognizes but the adopted package never consumes appear in
  `unsupportedSourceFindings` rather than silently vanishing.

## Explanations

- **Published values** explain by walking their pins (`explanation.py`): the
  rule, input findings (recursing into derived ones), parameters, operation
  semantics, adoption. This is traversal of committed data, never
  re-evaluation.
- **Unpublished values** explain from the run's disposition ledger
  (`npe-walk`): blocked with the missing names, inapplicable with its guard
  result, or an explicit "no disposition recorded" naming the run's closing
  phase. A walk explains one run at one workspace revision; it says so, so a
  later answer is not implied to be reflected.
- **Question walks** follow a blocked line to the facts that would release it
  and show the adopted `input-question.v1` sentence for each. They follow a
  per-subject key to that member's own rows (`memberLabel`), give one reason per
  unanswered statement (`statementLabel`), and disambiguate same-named members
  by entry order (`memberOrdinal`).
- **Content-owned wording.** Plain explanations for a family block
  (`family-block-explanation.v1`, keyed by family and block code) and for a
  recorded answer that holds a line up (`answer-explanation.v1`) are package
  content, not Python strings.
- **Basis.** Where a rule declares `basis`, the explanation shows what the
  person said, what was derived, what was assumed, and what is left with the
  person.

## Wording rules

The page explains; it does not advise (invariant 11). A subtotal is labeled as
a subtotal, not as complete income. A blocked classification explains the
standard and what is unresolved, never which way to answer. No badge or
citation implies IRS acceptance. A value is described as computed from what
the person reported, not as verified.

## Tradeoffs & Rationale

- **One frozen model, one dumb page.** Keeping all joins in the projector and
  none in the page makes the page swappable and testable against saved
  models; the cost is a large projector. Stage 6B split it from one 9,100-line file into
  `packages/derivation/presentation/` (shared helpers, the explanation walk,
  the calculation view, `questions/`, `topics/`, attachments, the model and
  its validation), and `presentation_projection.py` is now a facade of about
  50 lines.
- **Fail-loud over best-effort.** A section that cannot be shown safely is
  replaced by a visible reason, because a partially correct section the person
  trusts is worse than a visible gap.
- **Explanation-only additions are cheap by design.** Labels, ordinals, and
  content-owned sentences change no reads, pins, values, or codes, so they can
  evolve without touching computation.
