<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "citation-labels",
  "status": "Closed 2026-12-01. Projection and page change only; no schema, content bundle or kernel change.",
  "retrospective": "docs/milestone-retrospectives/2026-12-01-citation-labels.md",
  "scope": [
    "every citation button on the saved page names its record in plain words (the source statement, the answer, the rule) instead of a generic fallback or an engine id",
    "the citation detail keeps the exact id and version for audit"
  ],
  "non_goals": [
    "no kernel change; no edit to any published file",
    "no change to any line value, block code, pin or to which returns compute",
    "no change to which citations appear or where"
  ],
  "deep_reads": {
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/citation-labels.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/citation-labels.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-12-01-citation-labels.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# Every Citation Names Its Record (2025)

Milestone key: citation-labels.
Branch: milestone/citation-labels-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-01.
Starting point: main after f1098-contradiction-sentence.
Expected target: a projection change (`pinLabels`) and, if needed, a page
change; a new presentation schema version only if a published one
constrains the field.

## What we are trying to accomplish

The roadmap parks: "Every citation button on the saved page shows
`id@version`; the page takes a readable label only from a source fact's
evidence label. A label for a field citation is a projection or page
change." On current main the button draws `pinLabels[pinId]` or a
fallback ("Supporting record"), with `id@version` in its tooltip and
detail. The filer meets these buttons on every line; a button that says
"Supporting record" or an engine id does not tell them what the line
rests on.

Lesson from f1098-contradiction-sentence: render before designing. The
parked wording may be partly stale.

## Stages

1. **Track 1 (confirm, design, then build).** First, in the evidence:
   render the product page for the synthetic cases and recorded demo
   histories and count every citation button by the text it draws,
   grouped by what it cites (source fact, answer, derived finding, rule,
   parameter). If every button already names its record plainly, stop:
   the milestone closes on evidence. Otherwise: where `pinLabels` comes
   from, which pins get no label, and what plain name each kind already
   has somewhere in the model (fact titles, rule descriptions, line
   names, statement card headings). Recommended: the projection fills
   `pinLabels` for every pin kind from names the model already carries;
   the page is unchanged. Proceed on the recommendation unless the
   evidence shows it is wrong. Live controls that fail on the base; show
   that only button text moved.
2. Fresh review and repair; closeout, final review, merge. Full suite is
   the gate.

## Outcome

The projector fills `pinLabels` from names the model already carries: a
finding's evidence label first, else the naming sentence of its fact
type's title (`_plain_title_clause`: a `{tag} (ADR-…): {sentence}`
title yields the sentence; ADR citations, ids and author notes are cut
at sentence boundaries; a label that would be a bare tag or end
mid-phrase is not stored). A line citation's id gets its field label
when only one line uses it; the page falls back to each line's own
label for a shared id. Tooltips and details keep `id@version`. A
product-page control on four live histories fails on any fallback, ADR
id, engine id, contract marker, tag-only label or cut-off phrase.
Derivation reports and every model field but `pinLabels` are unchanged.
Remaining author framing in some titles is parked as content. See the
[Track 1 evidence](citation-labels-evidence/track1.md).

## Contracts

- C1. Every citation button names its record in plain words; no button
  draws the generic fallback or a bare engine id where the model carries
  a name.
- C2. The detail and tooltip keep the exact id and version; pins,
  citation sites and backlinks are unchanged.
- C3. Only button text (and the field that carries it) changes; no line
  value, block code or other block moves. Any new schema is a new
  version; no published file is edited; no kernel change.
