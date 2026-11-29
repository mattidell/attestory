<!-- foreman-context-v1
{
  "version": 1,
  "phase": "Engine Breadth",
  "topic": "sale-amounts-once",
  "status": "Closed 2026-11-29. Core v110 derives every Form 8949 and Schedule D column from the sale; recorded returns migrated.",
  "retrospective": "docs/milestone-retrospectives/2026-11-29-sale-amounts-once.md",
  "scope": [
    "a sale's amounts are captured once: Form 8949 per-column amounts that today are entered as separate scalar facts beside the sale record become findings derived from the sale, or the P0 names the boundary that justifies keeping both",
    "every recorded return keeps its numbers, dispositions and block codes, or each change is named and explained"
  ],
  "non_goals": [
    "no kernel change without the owner's confirmation; no edit to any published file",
    "no change to Form 8949 or Schedule D arithmetic",
    "no general translation layer beyond what the sale shapes need; P0 may describe one"
  ],
  "deep_reads": {
    "planning": [
      "docs/adr/0092-sale-columns-derived-from-the-sale.md",
      "docs/process/planning-and-development.md",
      "docs/adr/0054-covered-ltcg-twin-scalar-collectible-members.md",
      "docs/adr/0061-covered-wash-sale-authority-and-completeness.md",
      "docs/phases/engine-breadth/milestones/sale-amounts-once.md"
    ],
    "implementation": [
      "docs/process/planning-and-development.md",
      "docs/adr/0092-sale-columns-derived-from-the-sale.md",
      "docs/phases/engine-breadth/milestones/sale-amounts-once.md"
    ],
    "review": [
      "docs/process/planning-and-development.md",
      "docs/roles/qualitative-review.md",
      "docs/phases/engine-breadth/milestones/sale-amounts-once.md"
    ],
    "new_milestone": [
      "docs/milestone-retrospectives/2026-11-29-sale-amounts-once.md",
      "docs/phases/engine-breadth/engine-breadth-roadmap.md#Parked work and open questions"
    ]
  }
}
-->

# A Sale's Amounts Are Captured Once (2025)

Milestone key: sale-amounts-once.
Branch: milestone/sale-amounts-once-2025.
Phase: Engine Breadth, bounded return. Opening plan: 2026-11-28.
Starting point: main at `1aa46de4c` (core v109, registry v107, release v107).
Expected target: a successor core and a new ADR superseding the twin
scalar parts of ADR 0054 and ADR 0061, which the owner must accept
before Track 1.

## What we are trying to accomplish

The roadmap's open owner-held question:

- "Capturing sale amounts once (owner, 2026-11-27): a no-1099-B sale
  records its amounts on the sale and again as per-column facts (ADR 0054
  twin scalars, ADR 0061), guarded by an amounts-agree check. The owner
  directed that amounts be captured once and that any second
  representation cross a named boundary with a known flow. The open
  question is whether the per-column facts become findings derived from
  the sale, which first needs a check that attachment collection can sum
  per-subject derived results."

ADR 0054 added the per-column facts because collection then summed only
scalar members. Field reads (`{"op":"ref","field":...}`) and per-subject
results (ADR 0077) came later. If collection can now sum a per-sale
derived amount, the filer answers each amount once, the amounts-agree
check and its question disappear, and the sale record is the one source.

## Stages

1. **P0 (design, no build).** On core v109, inventory every fact type that
   repeats an amount another fact already holds (ADR 0054 twin scalars,
   ADR 0061 twin and triple scalars, and any other), the rules and checks
   that compare them, and the questions the filer is asked for each. Test
   whether attachment collection (`collect_members` and the evaluator's
   `collect`) can total per-subject derived results read by field from the
   sale record; if not, say exactly what substrate change it would need
   and stop. Prove the route on a scratch successor core: per-column
   amounts as derived findings from the sale, the companion facts retired
   for the successor, and a full-surface replay over every recorded and
   synthetic list. The replay must assert that numbers, dispositions and
   codes are unchanged, list every question that disappears, pin the
   baseline outcome census and error set, and carry committed controls for
   every acceptance path. Say how a recorded return that entered both
   forms reads on the successor (migration or older-core pin). Name the
   boundary, if any, where a second representation is deliberate. Draft
   the ADR and stop for the owner.
2. **Tracks 1-3 (build)**, as listed under Tracks, each with a fresh
   review and repair; then closeout, final review, merge.

## P0 result

[P0 evidence and proposed ADR](sale-amounts-once-evidence/p0.md)
inventory 28 duplicate column inputs and 20 adopted prompts tied to
them. A scratch v110 calculation reads two Box C sale fields and
publishes their 5,400 subtotal with both derived pins. The attachment
schema has no positive row declaration for those results.
Using the incumbent scalar name reaches a runner itemization with that
same total, but labels the rows as assertions and fails the saved-page
citation check. The probe checks v108 and v109 independently and shows
that a blocked per-sale result cannot produce a partial total.

P0 stops at this attachment boundary. The proposed capability needs
attachment schema, validation, runner and presentation changes.
Recorded returns should stay on their exact adopted core and release
while the successor and any migration are unproven. The focused
probe changed no prompt or product code. Full-surface replay and its
baseline census remain open.

Before Track 1, the foreman needs the owner's route decision. Either
charter the derived-row capability and review the proposed ADR, or keep
the incumbent read and scope the second representation to an atomic
contribution. Confirm the initial older-core pin policy, the treatment
of missing or disagreeing legacy rows and closures, and the new target
for sale-field corrections.

## Decisions

- **Owner (2026-11-28)** — Route A: Form 8949 columns are derived from the
  sale, and the attachment itemizes derived results. Saved returns migrate
  to the successor. Where a saved return's two copies disagree, the sale
  object wins with no note. A wrong amount is corrected by editing the sale
  record. Recorded in
  [ADR 0092](../../../adr/0092-sale-columns-derived-from-the-sale.md),
  accepted before Track 1.

- **Runner block-code ordering (foreman, 2026-11-29).** Track 3 changed
  how `packages/derivation/runner.py` orders block codes on the v13
  row-collection path so v110 keeps v109's Schedule D codes. It adds no
  evaluator operation, and older cores never reach the path, so it is not
  the charter's evaluator-operation stop.

## Tracks

1. **Track 1 — derived attachment rows.** A new attachment-rule schema
   version for a positive row set over a per-subject derived result, with
   the subtotal's subject coverage; runner pins and blocking; projector
   resolution through the publication act to the sale; one shared
   row-to-publication comparison. Proved on a scratch successor; no sale
   type switched yet.
2. **Track 2 — the successor core.** Core v110 derives every column for
   all ten sale types, retires the companion facts, families, closures,
   amounts-agree checks and questions, and links amount questions to the
   sale's fields. Full-surface replay on new synthetic returns and on the
   recorded returns pinned to v109.
3. **Track 3 — migration.** Move every recorded return to v110. Count the
   returns whose copies disagree, replay every recorded list on the
   successor, and assert that only those named returns change, each by the
   sale object's amount.

Each track gets a fresh review and repair; then closeout, final review,
merge.

## Closeout

Closed 2026-11-29. Retrospective: `docs/milestone-retrospectives/2026-11-29-sale-amounts-once.md`.
ADR 0092 and its 2026-11-29 migration amendments (accepted by the owner) govern.

Track 1 ([evidence](sale-amounts-once-evidence/track1.md)) added
attachment-rule v13 and artifact-package v46, so an attachment itemizes a
positive row set over per-sale derived results, with shared
row-to-publication comparison. Its review repair recomputes the finding
id, rejects an ambiguous join and covers an invalid member.

Track 2 ([evidence](sale-amounts-once-evidence/track2.md)) published core
v110, registry v108 and release v108. For all ten sale types and both
terms, every Form 8949 and direct Schedule D column is a result derived
from the sale. The 28 companion fact types, their families, closures,
amounts-agree checks and 20 questions are retired on v110. Amounts are
recorded and corrected on the sale. A blocked amount question links to the
sale's field. The fresh review (NOT READY) found six gaps: a correction
committed before validating, a companion admitted beside its sale, dropped
eligibility guards, a covered W box 1g gap, a fixing question aimed at the
amount instead of the flag, and missing replay instructions. Repair 1
closed them. 82 synthetic twin pairs match v109, and the recorded replay
on adopted cores shows no difference.

Track 3 ([evidence](sale-amounts-once-evidence/track3.md),
[changes](sale-amounts-once-evidence/track3-changes.md)) migrated all 775
recorded lists to v110 through the product's own adoption path
(`packages/tax/sale_only_adoption.py`), which appends the migration to
the act log. The census found 18 disagreeing, 88 missing-companion and 66
orphaned-companion lists (116 in all), and nine whose result depended on
a retired companion. 125 lists change, each only as its class explains. On v109, 691 lists saved and 84 errored; on v110, 764 save and
11 error. Every resolved error traces to a retired companion. The
migration restored two v110 gaps: a code B transaction recorded in both
terms is blocked rather than counted twice, and the Schedule D attachment
keeps v109's block codes. The fresh review (READY) asked for an
amount-level class check, pytest regressions, signature-checked errors,
and real skipped-return and guard-removal controls. Repair 1 added them.

The final review (NOT READY) found the migration only in the replay tool,
about 124 lists changing number form or gaining zero Form 8949 rows, no CI
regressions for Tracks 1 and 2, and hard-coded scratch versions. The final
repair moved the migration into the product, kept v109's numeric form,
added attachment-rule v14 and artifact-package v47 so column (g) omits
zero rows, added the regressions, and made the probes pick unused
versions. 29 lists whose missing companion summed to 0 now publish the
sale's amount (ADR 0092 second amendment).
