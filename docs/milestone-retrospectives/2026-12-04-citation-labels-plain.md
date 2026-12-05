# Retrospective: Citation Buttons Use Plain Names

Milestone key: citation-labels-plain. Plan:
`docs/phases/engine-breadth/milestones/citation-labels-plain.md`.
Closed 2026-12-04. Core v124, registry v122, release v122; new
`citation-name.v1` and `artifact-package.v48` schemas (ADR 0093) and
projection change.

## What happened

P0 found 94 of 119 title-drawn fact types read as author framing. The
first build put a plain name in front of each title through title-only
bundle successors. Because the projection reads titles from the
workspace's adopted bundles, every package switch had to re-adopt
bundles in step. Four final reviews each found another switch path, a
guard that refused valid earlier titles, a weakened Form 8949 check, or
names that misstated their facts; patches did not converge. The owner
chose a redesign: names became package content (`citation-name.v1`,
ADR 0093) that the projection reads from the executing package, with
titles and bundles untouched. The redesign build found that the Form
8949 sale fact types share one label between their button and the saved
row description, so those eight are excluded and refused by validation.
Four author-framed sale types account for 2,553 recorded buttons that
keep their labels.
Codex built most of it and hit its limit; grok adopted the uncommitted
work, waited out a capacity error and finished. A fresh review found one
name broader than its fact and the shared-label check keyed by id
without version; both were fixed. The final publication review found
that citation-name reachability needed exact pins, replay needed to
respect the journal's selected adoption and completed handover, and
four names needed tighter scope. The first repair corrected the OID and
Form 1099-G names but changed the amount labels in Form 1099-INT box 8
and Form 1099-DIV box 12 instead of the companion checks. The follow-up
kept the exact declaring member versions through authorization, restored
fixture preparation for lists with adoptions only outside the run's
scope, and named the blank-or-zero checks in boxes 9 and 13.

## What worked

- Moving names out of adopted declarations let the coordinator upgrade
  and downgrade with package adoptions alone. Replay now matches the
  coordinator at each revision of the switched journal.
- Most reviewed names from the first build carried over. Comparing
  names against the exact fact definitions caught four scope errors in
  the final review.
- Stopping to ask the owner after the fourth failed review was cheaper
  than a fifth patch.

## What to change

- When a design needs a second adoption to stay consistent, question
  the coupling before patching callers; after two reviews find new paths
  of the same kind, stop and redesign.
- Before naming a display element, check whether its text is also
  stored elsewhere (the Form 8949 description) and decide that sharing
  in the plan.
- A yes/no name is drafted as a question true whatever the answer and
  read against the definition's exact scope, not a paraphrase of it.
