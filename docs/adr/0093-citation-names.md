# ADR 0093 — A citation button names its answer from package content

- Status: **accepted** (owner, 2026-12-04)
- Date: 2026-12-04
- Tier: 2. This is a content-citizen, package-admission and
  presentation-projection contract that later packages are written against.
- Evidence: `docs/phases/engine-breadth/milestones/citation-labels-plain-evidence/`
  (`p0.md`; the first build's review history is in the plan).

## Context

A citation button for an answer recorded without an evidence label draws
the naming sentence of the fact type's title (citation-labels). On core
v123, 94 of the 119 title-drawn fact types carry author framing. A fact
type's title is its only definition text (`fact-type.v2` has no other text
field), so it should not be shortened.

The first build of citation-labels-plain put each plain name in front of
the title through 34 title-only bundle successors. The projection reads a
title from the workspace's adopted bundle declaration, so the name became
part of adoption state. Every way of switching a workspace's package then
had to re-adopt bundles in step: upgrade, downgrade, recorded replay, the
sale-only adoption, the Form 1099-K box 4 recorder, generators and
fixtures. Four final reviews each found new switch paths, and a guard
against mixed titles refused valid earlier titles. The owner chose a
redesign on 2026-12-04.

No accepted contract carries a display name for a fact type outside its
title. `answer-explanation.v1` (ADR 0091) is a sentence per (fact type,
value), shown only beside a blocked question.

## Decision

1. **New content citizen `citation-name.v1`, admitted by
   `artifact-package.v48`.** v48 is v47 plus this schema in the closed
   member and admitted-schema sets and the role `citation-name`. Each
   citizen declares:
   - `fact_type` (required `{id, version}` pin);
   - `name` (required non-empty string): plain words that identify the
     answer. For a yes/no fact it is a question that stays true whatever
     the stored answer is.

2. **Package validation** (for packages that adopt the role; earlier
   packages are unchanged): `ROLE_MISMATCH`;
   `CITATION_NAME_FACT_TYPE_NOT_ADMITTED` (the pin is not in the package's
   fact surface); `CITATION_NAME_DUPLICATE` (more than one citizen for one
   pin); `CITATION_NAME_SHARED_LABEL` (the fact type's label also supplies
   a saved Form 8949 description, Decision 3). Authorization-closure
   and reachability edges follow the exact fact-type pin to its
   declaring member at every v48 package version.

3. **Projection.** The projection indexes the citizens of the package the
   run executes by fact-type pin. A citation button that would draw from a
   fact-type title draws the declared name instead. A recorded evidence
   label keeps precedence. Nothing reads the name from workspace
   adoptions, so switching a package needs no other act. A button
   without a declared name keeps the fact type's title naming sentence.
   No other reader of a title changes.
   A pin label that also supplies a saved Form 8949 row's description
   (the sale fact types) is not a citation-name target: package
   validation refuses a citizen for such a fact type
   (`CITATION_NAME_SHARED_LABEL`), and its button keeps the label it
   shares with the row, so the description and its validation are
   unchanged.

4. **Content.** The next core adopts one citizen for each fact type in
   the census whose title reads as author framing, subject to the Form
   8949 sale-type exception in Decision 3. Four author-framed sale types
   account for 2,553 recorded buttons that keep their labels. The
   milestone's Track 1 table records the names reviewed against each
   definition.

5. **What does not change.** No kernel, schema of an existing citizen,
   fact type, bundle, title, rule, question, value, disposition or code
   changes. Earlier cores and `artifact-package.v47` and earlier keep
   their bytes and behavior.

## Consequences

- The new core uses declared names for the covered title-drawn buttons,
  with the Form 8949 sale-type exception above. An ordinary package
  adoption handles upgrade or downgrade.
- The paired census found no other differences in the saved model,
  report or publications after normalizing package pins and generated
  identifiers and accounting for the declared button names.
- A later name fix is a citizen successor in the next core.
- The definition stays whole in the title, where authors and reviewers
  read it.

## Alternatives considered

- **Title-only bundle successors with the name first** (the first build):
  couples display text to adoption state; rejected after four reviews.
- **Replacing titles with names:** loses the only definition text.
- **A `fact-type` schema successor with a name field:** unpins every
  recorded answer.
- **A hard-coded table in the projection:** outside package manifests and
  validation (as ADR 0088 and 0091 rejected).

## Links

- Plan: `docs/phases/engine-breadth/milestones/citation-labels-plain.md`
- ADR 0091 (answer explanations), ADR 0088 (family block explanations)
