# Presentation and Explanations

What the person sees, and how every line explains itself. Serves invariants 1,
8, 9, 10, and 11. Code: `packages/derivation/presentation_projection.py` (facade) and
`packages/derivation/presentation/`, `explanation.py`, `explanation_graph.py`, `packages/presentation/pages/citation-walk.v1.html`.

## The pipeline

1. A live run (`packages/derivation/live.py`) produces publications,
   one disposition per rule, and the projected record state.
2. `build_presentation_model` turns exactly those, plus the resolved package
   members, into a `presentation-model.v1` document, validated against its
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
a rule's `basis` sentences, a layered node's `description` and
`left_with_person`. Derived or diagnostic values shown for context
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
  later answer is not implied to be reflected. `LAYER_CONFLICT` is a walk
  code; the walk's unmet names are the node and the deciding children. The
  assumption tree carries both sides from the recorded `resolution`.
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
  person. The assumption tree also renders those groups, so one projector
  covers both `basis` and layered results. The student loan and mortgage
  topics read no `basis`: the tree is the explanation.
- **Line 21 block.** `line21Explanation` carries only what the tree lacks:
  statement and loan names, box 1 amounts, the route that counted each
  statement (`qualifiedBy`), the borrowing answers a correction can change,
  and the line's worked figures. A statement counted through its loan record
  also states what the qualification node's declaration takes as given. The
  tree's qualification node can be unanswered on a line that computed, so the
  page labels a `DEPENDENCY_ABSENT` node "not answered", not "blocked".

- **Mortgage blocks.** `mortgageBorrowingExplanation` and
  `mortgageInterestExplanation` carry only what the tree lacks: statement and
  borrowing names, box observations, the reason result, the recorded answers
  and claims, payment comparisons and the line 8a record. Effective answers,
  their conflicts and assumed defaults are on the tree. The limits of the
  line 8a calculation are part of the content text for the qualified
  conclusion, which both mortgage cards show, and of a tree node's
  `leftWithPerson` for a linked borrowing. A conflict is shown only for a
  statement affirmed as part of the borrowing.

## The assumption tree

`packages/derivation/presentation/assumptions.py` builds `assumptionTree` on
`presentation-model.v1` from what the run published or recorded: a published
finding's `resolution`, a blocked disposition's `resolution`, input pins,
`closure_basis`, declared `layered` descriptions and `left_with_person`, and
declared rule `basis` groups. It imports nothing from `presentation/topics/`.
`validate_parts.py` and `validate.py` validate the tree and fail loudly:
root and child ids must exist, a node's key must equal its `nodeId`, the
graph must be acyclic, and serialization strings must be safe.

A derived node of `explanationGraph` also carries its finding's `resolution`
when there is one, because the finding id commits to it.

The tree is `{roots, nodes}`. Each node carries:

- `nodeId`, `symbol`, `status` (`published` or `blocked`), and either `rule`
  or `defaultParameter` (a declared default has no producing rule);
- optional `node`, `level` (`shortcut`, `granular`, `standing_default`),
  `findingId`, `value`, `code`, `description`, `subjectKeys`;
- `said`, `derived`, `assumed`, `unresolved`, `missing` — the recorded
  provenance, each item naming its `source` and, when the run recorded one,
  the finding and value;
- `leftWithPerson` from the layered declaration;
- optional `conflict` (both sides) and `conflict.supersedes` (the answers a
  confirmation would retract, by which side the person keeps);
- optional `postureClosedFamilies` from `closure_basis`;
- optional `basis` groups;
- `children`: the nearest tree nodes to drill into, following pins, assumed
  helper children, and blocked missing symbols, without linking unrelated
  subjects.

The tree holds no value the run did not publish or record. A rule that only
declares `basis` has a node with neither `node` nor `level`. A gated
declared default appears with `defaultParameter`, level `standing_default`,
and its posture on the assumed item. When a standing default supplies a
childless or `any_proves` node and no child is `assumed`, the node itself is
recorded under `assumed` with its published value and posture, so the
posture stays visible. Synthesized family member-validation findings that
carry only `closure_basis` are not standalone tree nodes; the consuming
subtotal already lists the same family under `postureClosedFamilies`.

`citation-walk.v1.html` renders the tree from constructed nodes inside
`#assumption-tree-root`, with blast containment. Published lines also show
`resolved.assumedClosures` as a compact disclosure. The page does not yet
render `conflict.supersedes`, and it has no control for turning a posture on or
off. Postures are set through the recorder.

Four limits of the page today:

- `subjectKeys` are recorded identifiers, not names. The statement cards carry
  the names.
- An explicit answer that replaces a declared default is not on the tree. It
  appears only among the line's sources.
- A line that waits on a `LAYER_CONFLICT` further up has no reason sentence of
  its own. The tree shows both answers.
- A blocked line shows its reason sentences only when the walk can explain
  everything the line waits on. If one of those is a fact no question asks, or
  a mortgage borrowing the product does not compute, the line shows no
  sentences at all, not even the ones it could.
  `tests/test_every_wait_has_a_question.py` keeps the facts no question asks to
  a named list.
- A blocked attachment carries the questions for the answers it waits on
  itself. When it waits on a line, that line gives the reason.

On a line 2b overage, the rounded form line stays `blocked` and carries the
field's declared `guard_inapplicable.explain` sentence, so the person sees
the overage rather than a missing-family story.

## Supersession preview

The preview (`rule-language-and-execution.md`) is a response to a recorder,
not a field of the presentation model. A view-model or correction session
that records a layered node's facts returns that preview when confirmation
is required, shows the earlier answer and its question, and records only
after the person confirms.

A question also says, when it is asked, which of its answers would replace an
earlier one. The correction session's card carries this as `replaces`: one row
per such answer, with the earlier answers it would replace, or `can_replace:
false` when the contradicted record cannot be replaced from there. `null` means
it could not be worked out, and the page then says nothing until the save.

The conflict row can still appear on the tree when the record already holds
both answers: an earlier record, an import, or a path that skipped the
preview. An input path that goes through `answer_supersession.py` never
writes that row. The tree then shows both sides and, when each side traces
to retractable answers, what keeping one side would supersede.

## Wording rules

The page explains; it does not advise (invariant 11). A subtotal is labeled as
a subtotal, not as complete income. A blocked classification explains the
standard and what is unresolved, never which way to answer. No badge or
citation implies IRS acceptance. A value is described as computed from what
the person reported, not as verified. An assumed value is shown as assumed,
with the posture that supplied it, never as something the person said.

## Tradeoffs & Rationale

- **One frozen model, one dumb page.** Keeping all joins in the projector and
  none in the page makes the page swappable and testable against saved
  models; the cost is a large projector. Stage 6B split it from one 9,100-line file into
  `packages/derivation/presentation/` (shared helpers, the explanation walk,
  the calculation view, `questions/`, `topics/`, attachments, the model and
  its validation), and `presentation_projection.py` is now a facade of about
  50 lines.
- **One projector for assumptions.** The student loan and mortgage topics no
  longer build their own account of what was assumed. The Form 1099-K statement
  account still lists its defaulted boxes itself. The projector reads recorded
  `resolution` and never re-evaluates a rule.
- **Fail-loud over best-effort.** A section that cannot be shown safely is
  replaced by a visible reason, because a partially correct section the person
  trusts is worse than a visible gap.
- **Explanation-only additions are cheap by design.** Labels, ordinals, and
  content-owned sentences change no reads, pins, values, or codes, so they can
  evolve without touching computation.
