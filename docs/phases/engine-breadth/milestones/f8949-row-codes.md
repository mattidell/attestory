<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "f8949-row-codes",
  "status": "Closed 2026-12-02. Core v119; projection and page change.",
  "retrospective": "docs/milestone-retrospectives/2026-12-02-f8949-row-codes.md",
  "scope": [
    "each Form 8949 row shows its own column (f) code letters (B, W, BW, or none) as the 2025 instructions require",
    "the letters come from the row's recorded adjustments, not from the part label"
  ],
  "non_goals": [
    "no change to any amount, to column (g), to Schedule D or Form 1040",
    "no new adjustment code beyond B and W (others stay refused by answer)",
    "no kernel change; no edit to any published file",
    "the code L row for a box 7 loss stays an owner-held question"
  ],
  "deep_reads": {
    "planning": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/f8949-row-codes.md",
      "docs/phases/engine-breadth/milestones/f8949-code-b.md#Decisions"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/phases/engine-breadth/milestones/f8949-row-codes.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/f8949-row-codes.md"
    ],
    "new_milestone": [
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions",
      "docs/milestone-retrospectives/2026-12-02-f8949-row-codes.md"
    ]
  }
}
-->

# Each Form 8949 Row Shows Its Own Code Letters (2025)

Milestone key: f8949-row-codes.
Branch: milestone/f8949-row-codes-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-12-02.
Starting point: main after blocked-cause-named (core v118).
Expected target: unknown until P0; content successors and a projection or
page change are both possible.

## What we are trying to accomplish

Form 8949 column (f) carries each row's adjustment code letters. Since
core v81 the engine computes code B (a wrong reported basis) and code W
(a wash sale), and BW where a row has both, but the letters show only in
the part label (f8949-code-b Decision 4). A filer copying the form, or a
reader checking it, cannot tell which row carries which code. The useful
outcome is that each row shows its own letters, in the order the
instructions give, and a row with no adjustment shows none.

## What we know

- Code B and code W rows and their column (g) amounts are computed today
  (f8949-code-b, the covered wash-sale milestones).
- The part label names the codes the part contains.

**What we do not know.** Where a row's codes live today (a derived
symbol, a row field, or only the part label's content); what the page
and the release surface draw for a row; which readers would change.

## Actions the team will take

1. **P0: census and design.** On the synthetic cases and the recorded
   lists on core v118, list every Form 8949 row with an adjustment, its
   box, its codes as computed, and what the page shows for column (f)
   today. Find where the codes could be read per row, and what the 2025
   Form 8949 instructions say about column (f) order and combinations.
   Recommend a design (content successor, projection or page change, or
   a derived per-row code symbol) and the version route. Stop before
   building.
2. **Decide.**
3. **Track 1 build** with live controls that fail on the base: a box A
   code B row shows B, a code W row shows W, a combined row shows BW,
   and a row with no adjustment shows nothing in column (f).
4. **Fresh review, repair, close.** The full suite is the gate if
   `packages/derivation/` changes.

## P0 result

Core v118 has no column (f) on its released attachment rows or saved
page. The synthetic census found 11 adjusted rows across boxes A–F.
The page uses code B and wash-sale part headings, including the same
code B heading for B and BW rows. The local 2025 instructions call for
all applicable letters in alphabetical order with no separator.

The 775 original lists yielded 76 saves and zero adjusted rows. After
the existing sale migration, 764 lists saved with 245 computed adjusted
sale occurrences. Of these, 187 appeared on published attachments
(117 B, 57 W, 13 BW). All 187 lacked column (f).

P0 recommends a successor-core projection and renderer that identify
each published sale by subject and read its own pinned basis and wash
components, using core v119 with registry and release v117. The live
controls cover B, W, BW including a net-zero (g), and an empty (f) cell
beside an adjusted sale. Box B/E records lack the fact needed to identify
a broker basis discrepancy. That scope question goes to Action 2.

[P0 evidence](f8949-row-codes-evidence/p0.md) and
[census summary](f8949-row-codes-evidence/census-summary.json).

## Decisions

Foreman, 2026-12-02, on the P0 evidence.

1. **Projection and renderer successor on core v119.** The projection
   starts from each sale itemized in the attachment's proceeds part,
   joins the same subject's pinned basis-correction and wash components,
   and emits a structured row with its box, citation and column (f)
   letters. A successor renderer draws it. Both are gated on
   core-calculations v119, which republishes v118's members with
   registry and release v117. v118 and earlier keep the current path and
   render byte-identically. No schema or derivation-record change.
2. **Letters from components, not from (g).** B when the sale carries a
   basis correction, W when it carries a positive wash amount, and both
   in alphabetical order with no separator. BW shows even when (g) nets
   to zero. A sale with neither shows an empty cell.
3. **Box B/E code B stays parked.** No recorded B/E fact says the broker
   showed a different basis, so the engine cannot know when B applies
   there. B/E and C/F rows show W from a recorded wash amount and
   otherwise an empty cell. The roadmap's parked item is narrowed to that
   missing fact.
4. **Live controls** (the real coordinator and the rendered page,
   asserted per row by subject): box A code B with no wash shows `B`; a
   covered wash sale shows `W`; box A correction plus wash shows `BW`,
   including a net-zero (g); an unadjusted box B sale next to a W sale
   shows an empty cell. Amounts, subtotals, Schedule D and Form 1040
   match v118.

## Outcome

From core-calculations v119 the projection emits one structured row per
sale itemized in a Form 8949 attachment's proceeds part, and the page
draws it with the sale's description, (d) proceeds, (e) basis, (g)
adjustment and (f) letters. The letters come from the sale's own pinned
components (Decision 2); box B/E rows never show B (Decision 3). The
saved-model boundary refuses a row whose subject, citation, letters or
amounts do not match its pinned sale, including two valid rows swapped,
and a published v119 attachment without its root, without a row for
every itemized sale, or with a part whose heading, subtotal or row set
does not match its pinned itemization. The existing (d), (e) and (g) part sections and subtotals stay. Core
v119 republishes v118's members with registry and release v117. On the
recorded lists 764 save on both cores (11 stop at the sale migration);
371 rows on 310 attachments gained column (f): 117 B, 57 W, 13 BW and
184 blank. All 207,235 publication values match. The v118 demo's saved
model and HTML are byte-identical; the recorded-list replay compares
values. The demonstrated box B pair with one label is told apart by its
amounts. Two box A rows in the demo share a label and all three amounts
while carrying B and BW; nothing on the row tells them apart, and
ordinals stay the parked ADR 0089 question. See
the [Track 1 evidence](f8949-row-codes-evidence/track1.md).

## Contracts

- C1. Each Form 8949 row shows exactly its own column (f) code letters,
  in the instructions' order.
- C2. No amount, column (g), Schedule D or Form 1040 value changes;
  earlier cores render byte-identically; no published file is edited;
  no kernel change.
