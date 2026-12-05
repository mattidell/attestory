<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "citation-labels-plain",
  "status": "Open 2026-12-03. P0 census and design.",
  "scope": [
    "every citation button for an answer without an evidence label reads as plain words a filer would recognize, with no author framing"
  ],
  "non_goals": [
    "no change to any number, disposition, code, question or question group",
    "no change to evidence labels the filer recorded",
    "no kernel change; no edit to any published file"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/citation-labels-plain.md",
      "docs/phases/engine-breadth/milestones/citation-labels.md#Outcome",
      "docs/phases/engine-breadth/milestones/page-plain-words.md#Closeout"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/citation-labels-plain.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/citation-labels-plain.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# Citation Buttons Use Plain Names (2025)

Milestone key: citation-labels-plain.
Branch: milestone/citation-labels-plain-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-03.
Starting point: main after box7-loss-reason (core v123).
Expected target: unknown until P0; a content field on fact types (a new
schema version or an existing optional field) or a projection change.

## What we are trying to accomplish

A citation button for an answer the filer recorded without an evidence
label draws the naming sentence of the fact type's title
(citation-labels). Some titles still carry author framing: "scope
completeness component", "for the bounded class", "Yes means … No
blocks", ids such as `no-qbi-deduction-declared`. A filer who opens the
walk to check where a number came from meets engine vocabulary. The
roadmap parks this: "a filer-facing label written for each fact type is
content; until then the title is the only name the model carries." The
useful outcome is that each such button names the answer in the
filer's words.

## What we know

- citation-labels drew a fact type's title naming sentence on buttons
  without an evidence label.
- page-plain-words, plain-line-texts and blocked-plain-sentences
  rewrote page and line texts a filer reads.

**What we do not know.** How many fact types reach a citation button on
core v123 (recorded lists and demo cases), and which titles read as
author framing; whether fact types already have a field that could carry
a filer label, or whether a new fact-type or bundle schema version is
needed; how a label change reaches saved answers (fact type version
succession keeps saved answers only if the type version is kept); what
the eic-age-title parked note says about title-only successors.

## Actions the team will take

1. **P0: census and design.** On core v123 with synthetic demo.* cases
   and the 775 recorded lists, list every citation button drawn from a
   fact-type title, with its fact type, how often it appears, and its
   text. Classify each as plain or author framing, with a reason. Find
   the smallest route that gives each framed one a plain name: an
   existing optional field, a title-only bundle successor that keeps the
   fact type version (as eic-age-title found), or a new schema field
   with a projection change. Name its version route and say plainly if
   it needs a new schema version or an ADR. Propose the plain names.
   Stop before building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base.
4. **Fresh review, repair, close.**

## P0 result

Core v123 drew 150,193 title-derived buttons on 764 of the 775 recorded
lists and 421 on five demo pages. Eleven lists stopped in the sale-only
migration before a page. The 119 fact types include 94 with author
framing and 25 whose button text already reads plainly.

Use title-only successors for the 34 affected bundles and keep each
fact type at v1. Take the next core, registry and release versions.
Saved workspaces need the successor bundle adoptions to pick up the
titles. This route needs no new schema version or ADR. See the
[P0 census, proposed names and live controls](citation-labels-plain-evidence/p0.md).

## Decisions

Foreman, 2026-12-03; revised 2026-12-04 after the owner chose a redesign.

The first build put each plain name in front of the fact type's title
through 34 title-only bundle successors. Because the projection reads
titles from the workspace's adopted bundles, every package switch had
to re-adopt bundles in step, and four final reviews each found new
switch paths, a guard that refused valid earlier titles, a weakened
Form 8949 check and names that misstated their facts. On 2026-12-04 the
owner chose the redesign below; the first build is not published.

1. **Names live in package content.** A new content citizen
   `citation-name.v1`, admitted by `artifact-package.v48`, declares a
   plain name per fact-type pin (ADR 0093).
   The projection draws a title-drawn button's name from the package the
   run executes; titles, bundles, fact types and adoptions are
   unchanged, so a package switch needs no other act.
2. **Names.** One citizen for each author-framed fact type, using the
   names as reviewed in the first build (its Track 1 table), with the
   seven the fourth review flagged rewritten. A yes/no fact's name is a
   question true whatever the stored answer is, naming exactly the
   definition's test, form, election or checkbox; a test with many parts
   is named by its form-instruction name; amounts and other descriptive
   facts take noun names.
3. **Version route.** Core v124 with registry and release v122,
   `artifact-package.v48` and the new `citation-name.v1` schema (new
   files only). Earlier cores render byte-identically. No kernel change.
4. **Nothing else changes.** No other reader of a fact-type title, no
   Form 8949 description or check, no question, value, code or saved
   answer changes; evidence labels keep precedence. The Form 8949 sale
   fact types share one label between their citation button and the
   saved row description, so they get no citizen and keep today's label
   (ADR 0093 Decision 3); naming those buttons separately is parked.
5. **ADR.** ADR 0093 was proposed with this revision and accepted by
   the owner on 2026-12-04. The build may
   proceed; the PR does not merge until the owner accepts it.
6. **Live controls:** the four demo buttons from P0 show their names on
   v124 and fail on v123; an upgrade and a downgrade are ordinary package
   adoptions that draw the right names with no bundle act; package
   validation refuses an unadmitted pin and a duplicate; the recorded
   corpus replay compares every title-drawn button to its name and
   everything else to v123.

## Contracts

- C1. No citation button drawn from a fact-type title shows author
  framing or an id; each names the answer in words a filer would
  recognize.
- C2. No value, disposition, code, question or saved answer changes;
  earlier cores render byte-identically; no published file is edited;
  no kernel change.
